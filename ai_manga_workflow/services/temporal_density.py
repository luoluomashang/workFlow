from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from ai_manga_workflow.kernel.models import SegmentManifest, ValidationIssue, ValidationReport


DELIVERY_CHARS_PER_SECOND = {
    "neutral": 4.0,
    "slow": 3.0,
    "fast": 5.0,
}

RESULT_PHASE_RANGES = {
    "middle": (0.40, 0.65),
    "late": (0.60, 0.85),
    "end": (0.80, 1.00),
}

_HAN = re.compile(r"[\u4e00-\u9fff]")
_RHYTHM_FIELDS = {
    "duration_seconds", "narrative_function", "required_information_points",
    "result_target_phase", "intentional_hold",
}
_HOLD_FIELDS = {"purpose", "duration_seconds", "before_state", "after_state"}
_REVIEW_FIELDS = {
    "status", "estimated_result_position", "longest_no_progress_seconds",
    "last_effective_change_before_end", "repeated_motion_risk",
    "audio_visual_causality", "upstream_owner", "issues", "suggestions",
    "dialogue_estimates",
}
_ISSUE_FIELDS = {"issue_id", "code", "evidence"}
_SUGGESTION_FIELDS = {
    "suggestion_id", "issue_id", "insertion_stage", "visible_change",
    "resolved_gap_seconds", "estimated_time_cost_seconds", "continuity_impact",
    "story_impact",
}
_DIALOGUE_FIELDS = {
    "text", "delivery", "estimated_speech_seconds", "visible_reaction_seconds",
    "allocated_seconds",
}
_TEMPORAL_PLAN_FIELDS = {
    "start_seconds", "end_seconds", "information_points",
    "result_information_point_id", "intentional_hold",
}
_INFORMATION_POINT_FIELDS = {
    "information_point_id", "phase", "start_seconds", "end_seconds",
    "visible_change", "causal_link", "audio_visual_link", "progress_state",
}
_PROGRESS_STATE_FIELDS = {
    "movement_continues",
    "distance_changes",
    "direction_changes",
    "obstacle_changes",
    "posture_changes",
    "relationship_changes",
    "object_state_changes",
}
_TEMPORAL_HOLD_FIELDS = {
    "start_seconds", "end_seconds", "purpose", "before_state", "after_state",
}
_STORYBOARD_REVIEW_FIELDS = _REVIEW_FIELDS - {"dialogue_estimates"}
_PHASES = {"setup", "development", "obstacle", "result", "exit"}


@dataclass(frozen=True, slots=True)
class TemporalPlanMetrics:
    estimated_result_position: float
    longest_no_progress_seconds: float
    last_effective_change_before_end: float
    repeated_motion_risk: bool
    audio_visual_causality: str


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _half_second(value: Any) -> bool:
    return _finite_number(value) and abs(float(value) * 2 - round(float(value) * 2)) < 1e-9


def is_half_second(value: Any) -> bool:
    return _half_second(value)


def tail_limit(duration_seconds: float) -> float:
    return max(1.0, float(duration_seconds) * 0.15)


def _temporal_issue(code: str, message: str, path: str) -> ValidationIssue:
    return ValidationIssue(code, message, path)


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_progress_state(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == _PROGRESS_STATE_FIELDS
        and all(isinstance(value[field], bool) for field in _PROGRESS_STATE_FIELDS)
    )


def _repeated_motion(point: dict[str, Any]) -> bool:
    progress = point.get("progress_state")
    return (
        _finite_number(point.get("start_seconds"))
        and _finite_number(point.get("end_seconds"))
        and float(point["end_seconds"]) - float(point["start_seconds"]) > 4.0
        and _valid_progress_state(progress)
        and progress["movement_continues"]
        and not any(
            progress[field]
            for field in _PROGRESS_STATE_FIELDS - {"movement_continues"}
        )
    )


def _intervals_cover(
    intervals: list[tuple[float, float]], start: float, end: float,
) -> bool:
    if not intervals:
        return False
    current = start
    for interval_start, interval_end in sorted(intervals):
        if abs(interval_start - current) > 1e-9 or interval_end <= interval_start:
            return False
        current = interval_end
    return abs(current - end) <= 1e-9


def _rhythm_row(segment: Any, index: int) -> dict[str, Any] | None:
    rhythm_plan = getattr(segment, "rhythm_plan", None)
    if not isinstance(rhythm_plan, (list, tuple)) or index >= len(rhythm_plan):
        return None
    row = rhythm_plan[index]
    return row if isinstance(row, dict) else None


def validate_storyboard_temporal_plan(
    panels: list[dict[str, Any]], segment: SegmentManifest,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if not isinstance(panels, list):
        return (_temporal_issue("TEMPORAL_PLAN_INVALID", "temporal panels must be a list", "panels"),)
    if panels and all(isinstance(panel, dict) and "temporal_plan" in panel for panel in panels):
        panels = [panel["temporal_plan"] for panel in panels]
    panel_count = getattr(segment, "panel_count", None)
    duration = getattr(segment, "target_duration_seconds", None)
    if not isinstance(panel_count, int) or isinstance(panel_count, bool) or not _finite_number(duration) or float(duration) <= 0:
        return (_temporal_issue("TEMPORAL_PLAN_INVALID", "segment temporal metadata is invalid", "segment"),)
    if len(panels) != panel_count:
        issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "temporal plans must match panel count", "panels"))
    segment_end = float(duration)
    seen_ids: set[str] = set()
    last_panel_end = 0.0
    all_points: list[dict[str, Any]] = []
    valid_tail_hold = False
    for index, plan in enumerate(panels):
        path = f"panels[{index}].temporal_plan"
        if not isinstance(plan, dict) or set(plan) != _TEMPORAL_PLAN_FIELDS:
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "temporal_plan must contain exactly required fields", path))
            continue
        start, end = plan["start_seconds"], plan["end_seconds"]
        if not (_half_second(start) and _half_second(end) and float(end) > float(start)):
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "panel temporal range must be positive half-second points", path))
            continue
        start_f, end_f = float(start), float(end)
        rhythm_row = _rhythm_row(segment, index)
        expected_duration = rhythm_row.get("duration_seconds") if rhythm_row else None
        if abs(start_f - last_panel_end) > 1e-9 or (not _finite_number(expected_duration) or abs(end_f - start_f - float(expected_duration)) > 1e-9):
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "panel temporal range must be consecutive and match rhythm duration", path))
        last_panel_end = end_f
        points = plan["information_points"]
        if not isinstance(points, list):
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information_points must be a list", f"{path}.information_points"))
            points = []
        required = expected_duration = None
        if rhythm_row:
            required = rhythm_row.get("required_information_points")
        if not isinstance(required, int) or isinstance(required, bool) or len(points) < required:
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "panel has fewer than required information points", f"{path}.information_points"))
        intervals: list[tuple[float, float]] = []
        local_ids: set[str] = set()
        local_points: dict[str, dict[str, Any]] = {}
        for point_index, point in enumerate(points):
            point_path = f"{path}.information_points[{point_index}]"
            if not isinstance(point, dict) or set(point) != _INFORMATION_POINT_FIELDS:
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information point must contain exactly required fields", point_path))
                continue
            point_id = point["information_point_id"]
            if not _is_nonempty_string(point_id) or point_id in seen_ids or point_id in local_ids:
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information_point_id must be unique and non-empty", f"{point_path}.information_point_id"))
            else:
                seen_ids.add(point_id)
                local_ids.add(point_id)
                local_points[point_id] = point
            point_start, point_end = point["start_seconds"], point["end_seconds"]
            if not (_half_second(point_start) and _half_second(point_end) and float(point_end) > float(point_start) and start_f <= float(point_start) and float(point_end) <= end_f):
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information point interval must be within panel on half-second points", point_path))
            else:
                intervals.append((float(point_start), float(point_end)))
            if not isinstance(point["phase"], str) or point["phase"] not in _PHASES:
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information point phase is invalid", f"{point_path}.phase"))
            if not _is_nonempty_string(point["visible_change"]):
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "visible_change must be non-empty", f"{point_path}.visible_change"))
            if not _valid_progress_state(point["progress_state"]):
                issues.append(_temporal_issue(
                    "TEMPORAL_PLAN_INVALID",
                    "progress_state must contain exactly the structured movement/progress booleans",
                    f"{point_path}.progress_state",
                ))
            if not _is_nonempty_string(point["causal_link"]) or not _is_nonempty_string(point["audio_visual_link"]):
                issues.append(_temporal_issue("AUDIO_VISUAL_CAUSALITY_INVALID", "causal and audiovisual links must be non-empty", point_path))
            all_points.append(point)
            if _repeated_motion(point):
                issues.append(_temporal_issue("REPEATED_MOTION_RISK", "repeated motion exceeds four seconds without explicit progress", point_path))
        hold = plan["intentional_hold"]
        if hold is not None:
            hold_path = f"{path}.intentional_hold"
            valid_hold = isinstance(hold, dict) and set(hold) == _TEMPORAL_HOLD_FIELDS
            if not valid_hold:
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "intentional_hold must contain exactly required fields", hold_path))
            else:
                hs, he = hold["start_seconds"], hold["end_seconds"]
                valid_hold = (
                    _half_second(hs) and _half_second(he) and start_f <= float(hs) < float(he) <= end_f
                    and 0.5 <= float(he) - float(hs) <= 2.5
                    and all(_is_nonempty_string(hold[name]) for name in ("purpose", "before_state", "after_state"))
                    and hold["before_state"] != hold["after_state"]
                )
                if not valid_hold:
                    issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "intentional hold must be 0.5–2.5 seconds with distinct non-empty states", hold_path))
                else:
                    intervals.append((float(hs), float(he)))
                    valid_tail_hold = valid_tail_hold or (abs(end_f - segment_end) <= 1e-9 and abs(float(he) - segment_end) <= 1e-9)
        if not _intervals_cover(intervals, start_f, end_f):
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "information points and hold must cover panel without gaps or overlap", path))
        result_id = plan["result_information_point_id"]
        result = local_points.get(result_id) if isinstance(result_id, str) else None
        if result is None:
            issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "result_information_point_id must reference a panel point", f"{path}.result_information_point_id"))
        elif rhythm_row:
            phase = rhythm_row.get("result_target_phase")
            if not isinstance(phase, str) or phase not in RESULT_PHASE_RANGES:
                issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "result_target_phase must be a valid planning phase", f"{path}.result_information_point_id"))
            else:
                result_range = RESULT_PHASE_RANGES[phase]
                if _finite_number(result.get("end_seconds")):
                    position = (float(result["end_seconds"]) - start_f) / (end_f - start_f)
                    if not result_range[0] <= position <= result_range[1]:
                        issues.append(_temporal_issue("EARLY_RESULT", "result point falls outside its panel result target phase", f"{path}.result_information_point_id"))
    if abs(last_panel_end - segment_end) > 1e-9:
        issues.append(_temporal_issue("TEMPORAL_PLAN_INVALID", "panel temporal plans must end at segment duration", "panels"))
    # A long, explicitly unchanged repeated motion starts a no-progress interval;
    # its interval end is not a new effective visual change.
    point_ends = [
        float(point["start_seconds"] if _repeated_motion(point) else point["end_seconds"])
        for point in all_points
        if _finite_number(point.get("start_seconds"))
        and _finite_number(point.get("end_seconds"))
    ]
    if point_ends and segment_end - max(point_ends) > tail_limit(segment_end) and not valid_tail_hold:
        issues.append(_temporal_issue("TAIL_DEAD_ZONE", "final effective change leaves a tail dead zone", "panels"))
    return tuple(issues)


def measure_temporal_plan(panels: list[dict[str, Any]], duration_seconds: float) -> TemporalPlanMetrics:
    if not isinstance(panels, list) or not panels or not _finite_number(duration_seconds) or float(duration_seconds) <= 0:
        raise ValueError("panels and positive finite duration_seconds are required")
    if all(isinstance(panel, dict) and "temporal_plan" in panel for panel in panels):
        panels = [panel["temporal_plan"] for panel in panels]
    points: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    duration = float(duration_seconds)
    last_panel_end = 0.0
    seen_ids: set[str] = set()
    for panel in panels:
        if not isinstance(panel, dict) or set(panel) != _TEMPORAL_PLAN_FIELDS:
            raise ValueError("each temporal panel requires exactly the temporal_plan fields")
        panel_start, panel_end = panel["start_seconds"], panel["end_seconds"]
        if not (_half_second(panel_start) and _half_second(panel_end) and float(panel_start) == last_panel_end and float(panel_start) < float(panel_end) <= duration):
            raise ValueError("panel intervals must be positive, in range, and consecutive")
        start, end = float(panel_start), float(panel_end)
        intervals: list[tuple[float, float]] = []
        local: dict[str, dict[str, Any]] = {}
        if not isinstance(panel["information_points"], list):
            raise ValueError("information_points must be a list")
        for point in panel["information_points"]:
            if not isinstance(point, dict) or set(point) != _INFORMATION_POINT_FIELDS:
                raise ValueError("information points require exactly the required fields")
            point_id = point["information_point_id"]
            point_start, point_end = point["start_seconds"], point["end_seconds"]
            if (
                not _is_nonempty_string(point_id) or point_id in seen_ids
                or not isinstance(point["phase"], str) or point["phase"] not in _PHASES
                or not (_half_second(point_start) and _half_second(point_end) and start <= float(point_start) < float(point_end) <= end)
            ):
                raise ValueError("information points require unique ids, phases, and in-range positive intervals")
            if not _valid_progress_state(point["progress_state"]):
                raise ValueError(
                    "information points require structured progress_state booleans"
                )
            seen_ids.add(point_id)
            local[point_id] = point
            intervals.append((float(point_start), float(point_end)))
            points.append(point)
        hold = panel["intentional_hold"]
        if hold is not None:
            if not isinstance(hold, dict) or set(hold) != _TEMPORAL_HOLD_FIELDS:
                raise ValueError("intentional_hold requires exactly the required fields")
            hold_start, hold_end = hold["start_seconds"], hold["end_seconds"]
            if not (_half_second(hold_start) and _half_second(hold_end) and start <= float(hold_start) < float(hold_end) <= end and 0.5 <= float(hold_end) - float(hold_start) <= 2.5 and all(_is_nonempty_string(hold[name]) for name in ("purpose", "before_state", "after_state")) and hold["before_state"] != hold["after_state"]):
                raise ValueError("intentional hold must be valid and within its panel")
            intervals.append((float(hold_start), float(hold_end)))
        if not _intervals_cover(intervals, start, end):
            raise ValueError("information points and hold must cover each panel")
        result_id = panel["result_information_point_id"]
        if not _is_nonempty_string(result_id):
            raise ValueError("result_information_point_id must be a non-empty string")
        result = local.get(result_id)
        if result is None:
            raise ValueError("result_information_point_id must reference a panel point")
        results.append(result)
        last_panel_end = end
    if not points or not results:
        raise ValueError("temporal plan requires information points and results")
    if last_panel_end != duration:
        raise ValueError("panel intervals must end at duration_seconds")
    repeated = any(_repeated_motion(point) for point in points)
    point_ends = [
        float(point["start_seconds"] if _repeated_motion(point) else point["end_seconds"])
        for point in points
    ]
    result_end = max(float(point["end_seconds"]) for point in results)
    causal = all(_is_nonempty_string(point.get("causal_link")) and _is_nonempty_string(point.get("audio_visual_link")) for point in points)
    estimated_result_position = result_end / duration
    last_effective_change_before_end = duration - max(point_ends)
    if not 0 <= estimated_result_position <= 1 or last_effective_change_before_end < 0:
        raise ValueError("temporal metric range is invalid")
    return TemporalPlanMetrics(
        estimated_result_position,
        max((float(point["end_seconds"]) - float(point["start_seconds"]) for point in points if _repeated_motion(point)), default=0.0),
        last_effective_change_before_end, repeated, "PASS" if causal else "FAIL",
    )


def estimate_dialogue_seconds(text: str, delivery: str) -> float:
    if not isinstance(delivery, str) or delivery not in DELIVERY_CHARS_PER_SECOND:
        raise ValueError("delivery must be neutral, slow, or fast")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("dialogue text must be a non-empty string")
    han_count = len(_HAN.findall(text))
    if not han_count:
        raise ValueError("dialogue text must contain a Han character")
    seconds = han_count / DELIVERY_CHARS_PER_SECOND[delivery]
    seconds += text.count("，") * 0.25
    seconds += sum(text.count(mark) for mark in "。？！") * 0.5
    return math.ceil(seconds * 4 - 1e-9) / 4


def validate_rhythm_plan(
    rhythm_plan: Any,
    duration_seconds: float,
    panel_count: int,
    path: str,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if not isinstance(rhythm_plan, list):
        return (ValidationIssue("INVALID_RHYTHM_PLAN", "rhythm_plan must be a list", path),)
    if len(rhythm_plan) != panel_count:
        issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "rhythm_plan row count must equal panel_count", path))
    total = 0.0
    for index, row in enumerate(rhythm_plan):
        row_path = f"{path}[{index}]"
        if not isinstance(row, dict) or set(row) != _RHYTHM_FIELDS:
            issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "rhythm row must contain exactly the required fields", row_path))
            continue
        value = row["duration_seconds"]
        if not _half_second(value) or float(value) <= 0:
            issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "rhythm duration must be positive and in 0.5-second increments", f"{row_path}.duration_seconds"))
        else:
            total += float(value)
        if not isinstance(row["narrative_function"], str) or not row["narrative_function"].strip():
            issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "narrative_function must be a non-empty planning string", f"{row_path}.narrative_function"))
        points = row["required_information_points"]
        if not isinstance(points, int) or isinstance(points, bool) or points < 1:
            issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "required_information_points must be an integer at least 1", f"{row_path}.required_information_points"))
        elif _finite_number(value) and float(value) < points * 0.5:
            issues.append(ValidationIssue(
                "INVALID_RHYTHM_PLAN",
                "rhythm duration cannot fit required information points at half-second granularity",
                f"{row_path}.required_information_points",
            ))
        phase = row["result_target_phase"]
        if not isinstance(phase, str) or phase not in RESULT_PHASE_RANGES:
            issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "result_target_phase must be middle, late, or end", f"{row_path}.result_target_phase"))
        elif _half_second(value) and float(value) > 0:
            lower, upper = RESULT_PHASE_RANGES[phase]
            duration = float(value)
            legal_endpoint = any(
                lower <= (step * 0.5) / duration <= upper
                for step in range(1, int(round(duration * 2)) + 1)
            )
            if not legal_endpoint:
                issues.append(ValidationIssue(
                    "INVALID_RHYTHM_PLAN",
                    "result target phase has no legal half-second result endpoint",
                    f"{row_path}.result_target_phase",
                ))
        hold = row["intentional_hold"]
        if hold is not None:
            hold_path = f"{row_path}.intentional_hold"
            if not isinstance(hold, dict) or set(hold) != _HOLD_FIELDS:
                issues.append(ValidationIssue("INVALID_RHYTHM_HOLD", "intentional_hold must contain exactly the required fields", hold_path))
            else:
                if not _half_second(hold["duration_seconds"]) or not 0.5 <= float(hold["duration_seconds"]) <= 2.5:
                    issues.append(ValidationIssue("INVALID_RHYTHM_HOLD", "hold duration must be 0.5 through 2.5 seconds in 0.5-second increments", f"{hold_path}.duration_seconds"))
                for name in ("purpose", "before_state", "after_state"):
                    if not isinstance(hold[name], str) or not hold[name].strip():
                        issues.append(ValidationIssue("INVALID_RHYTHM_HOLD", f"hold {name} must be a non-empty string", f"{hold_path}.{name}"))
                if hold["before_state"] == hold["after_state"]:
                    issues.append(ValidationIssue("INVALID_RHYTHM_HOLD", "hold before_state and after_state must differ", hold_path))
    if _finite_number(duration_seconds) and abs(total - float(duration_seconds)) > 1e-9:
        issues.append(ValidationIssue("INVALID_RHYTHM_PLAN", "rhythm durations must sum exactly to segment duration", path))
    return tuple(issues)


def validate_episode_duration_allocation(
    segments: list[dict[str, Any]],
    episode_target_duration_seconds: float,
    allowed_durations: set[float],
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    total = 0
    for index, row in enumerate(segments):
        value = row.get("target_duration_seconds") if isinstance(row, dict) else None
        if (
            not isinstance(value, int) or isinstance(value, bool)
            or not 4 <= value <= 15 or float(value) not in allowed_durations
        ):
            issues.append(ValidationIssue("INVALID_SEGMENT_DURATION", "segment duration must be an allowed integer from 4 through 15 seconds", f"segments[{index}].target_duration_seconds"))
        else:
            total += value
    if issues:
        return tuple(issues)
    if not _finite_number(episode_target_duration_seconds) or total != episode_target_duration_seconds:
        return (ValidationIssue("DURATION_ALLOCATION_INVALID", "segment duration total must equal approved episode target", "segments"),)
    return ()


def _schema_issue(issues: list[ValidationIssue], value: Any, required: set[str], path: str, message: str) -> bool:
    if not isinstance(value, dict) or set(value) != required:
        issues.append(ValidationIssue("INVALID_SEGMENT_REVIEW", message, path))
        return True
    return False


def validate_segment_review(review: Any) -> ValidationReport:
    errors: list[ValidationIssue] = []
    if _schema_issue(errors, review, _REVIEW_FIELDS, "segment_review.json", "segment review must contain exactly the required root fields"):
        return ValidationReport(tuple(errors))
    assert isinstance(review, dict)
    status = review["status"]
    owner = review["upstream_owner"]
    if not isinstance(status, str) or status not in {"PASS", "REVISE", "BLOCKED_BY_USER_AUTHORIZATION"}:
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "invalid review status", "status"))
    if not isinstance(owner, str) or owner not in {"script", "segment_plan"}:
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "upstream_owner must be script or segment_plan", "upstream_owner"))
    for key in ("estimated_result_position", "longest_no_progress_seconds", "last_effective_change_before_end"):
        value = review[key]
        valid = _finite_number(value) and float(value) >= 0
        if key == "estimated_result_position":
            valid = valid and float(value) <= 1
        if not valid:
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", f"{key} must be finite and non-negative", key))
    if not isinstance(review["repeated_motion_risk"], bool):
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "repeated_motion_risk must be boolean", "repeated_motion_risk"))
    if not isinstance(review["audio_visual_causality"], str) or not review["audio_visual_causality"].strip():
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "audio_visual_causality must be non-empty", "audio_visual_causality"))
    issues = review["issues"]
    suggestions = review["suggestions"]
    if not isinstance(issues, list) or not isinstance(suggestions, list):
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "issues and suggestions must be lists", "issues"))
        issues, suggestions = [], []
    issue_ids: set[str] = set()
    special_issue = False
    for index, issue in enumerate(issues):
        path = f"issues[{index}]"
        if _schema_issue(errors, issue, _ISSUE_FIELDS, path, "issue must contain exactly required fields"):
            continue
        assert isinstance(issue, dict)
        issue_id = issue["issue_id"]
        valid_issue_id = isinstance(issue_id, str) and bool(issue_id.strip())
        if not valid_issue_id or issue_id in issue_ids:
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "issue_id must be unique and non-empty", f"{path}.issue_id"))
        else:
            issue_ids.add(issue_id)
        code = issue["code"]
        valid_code = isinstance(code, str) and bool(code.strip())
        if not valid_code or not isinstance(issue["evidence"], str) or not issue["evidence"].strip():
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "issue code and evidence must be non-empty", path))
        special_issue = special_issue or (
            valid_code and code in {"EPISODE_UNDERWRITTEN", "EPISODE_OVERLOADED"}
        )
    by_issue: dict[str, int] = {}
    suggestion_ids: set[str] = set()
    for index, suggestion in enumerate(suggestions):
        path = f"suggestions[{index}]"
        if _schema_issue(errors, suggestion, _SUGGESTION_FIELDS, path, "suggestion must contain exactly required fields"):
            continue
        assert isinstance(suggestion, dict)
        suggestion_id = suggestion["suggestion_id"]
        valid_suggestion_id = isinstance(suggestion_id, str) and bool(suggestion_id.strip())
        if not valid_suggestion_id or suggestion_id in suggestion_ids:
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "suggestion_id must be unique and non-empty", f"{path}.suggestion_id"))
        else:
            suggestion_ids.add(suggestion_id)
        issue_id = suggestion["issue_id"]
        if not isinstance(issue_id, str) or issue_id not in issue_ids:
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "suggestion must reference an existing issue", f"{path}.issue_id"))
        else:
            by_issue[issue_id] = by_issue.get(issue_id, 0) + 1
        for key in ("resolved_gap_seconds", "estimated_time_cost_seconds"):
            if not _finite_number(suggestion[key]) or float(suggestion[key]) < 0:
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", f"{key} must be finite and non-negative", f"{path}.{key}"))
        for key in ("insertion_stage", "visible_change", "continuity_impact", "story_impact"):
            if not isinstance(suggestion[key], str) or not suggestion[key].strip():
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", f"{key} must be non-empty", f"{path}.{key}"))
    if status == "PASS" and (issues or suggestions):
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "PASS review must have no issues or suggestions", "status"))
    if status != "PASS":
        for issue_id in issue_ids:
            if by_issue.get(issue_id, 0) not in {2, 3}:
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "each non-PASS issue needs two or three suggestions", "suggestions"))
        if not issues:
            errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "non-PASS review requires issues", "issues"))
    if special_issue and (status != "BLOCKED_BY_USER_AUTHORIZATION" or owner != "script"):
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "episode underwritten or overloaded issues require script owner and user-authorization block", "status"))
    dialogue = review["dialogue_estimates"]
    if not isinstance(dialogue, list):
        errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "dialogue_estimates must be a list", "dialogue_estimates"))
    else:
        for index, estimate in enumerate(dialogue):
            path = f"dialogue_estimates[{index}]"
            if _schema_issue(errors, estimate, _DIALOGUE_FIELDS, path, "dialogue estimate must contain exactly required fields"):
                continue
            assert isinstance(estimate, dict)
            try:
                expected = estimate_dialogue_seconds(estimate["text"], estimate["delivery"])
            except ValueError as exc:
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", str(exc), path))
                continue
            if not _finite_number(estimate["estimated_speech_seconds"]) or float(estimate["estimated_speech_seconds"]) != expected:
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "estimated speech seconds must equal deterministic estimate", f"{path}.estimated_speech_seconds"))
            reaction = estimate["visible_reaction_seconds"]
            allocation = estimate["allocated_seconds"]
            if not _finite_number(reaction) or not 0.3 <= float(reaction) <= 1.0:
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "visible reaction seconds must be from 0.3 through 1.0", f"{path}.visible_reaction_seconds"))
            if not _finite_number(allocation) or float(allocation) < expected + (float(reaction) if _finite_number(reaction) else 0):
                errors.append(ValidationIssue("INVALID_SEGMENT_REVIEW", "allocated seconds must cover speech plus visible reaction", f"{path}.allocated_seconds"))
    return ValidationReport(tuple(errors))


def validate_storyboard_review(review: Any) -> ValidationReport:
    """Validate the machine-readable sidecar for a storyboard review."""
    errors: list[ValidationIssue] = []
    code = "INVALID_STORYBOARD_REVIEW"
    if not isinstance(review, dict) or set(review) != _STORYBOARD_REVIEW_FIELDS:
        return ValidationReport((_temporal_issue(code, "storyboard review must contain exactly the required root fields", "storyboard_review.json"),))
    status, owner = review["status"], review["upstream_owner"]
    if not isinstance(status, str) or status not in {"PASS", "REVISE", "BLOCKED_BY_USER_AUTHORIZATION"}:
        errors.append(_temporal_issue(code, "invalid review status", "status"))
    if not isinstance(owner, str) or owner not in {"segment_plan", "storyboard"}:
        errors.append(_temporal_issue(code, "upstream_owner must be segment_plan or storyboard", "upstream_owner"))
    for key in ("estimated_result_position", "longest_no_progress_seconds", "last_effective_change_before_end"):
        value = review[key]
        if not _finite_number(value) or float(value) < 0 or (key == "estimated_result_position" and float(value) > 1):
            errors.append(_temporal_issue(code, f"{key} must be finite and non-negative", key))
    if not isinstance(review["repeated_motion_risk"], bool):
        errors.append(_temporal_issue(code, "repeated_motion_risk must be boolean", "repeated_motion_risk"))
    if not isinstance(review["audio_visual_causality"], str) or not review["audio_visual_causality"].strip():
        errors.append(_temporal_issue(code, "audio_visual_causality must be non-empty", "audio_visual_causality"))
    issues, suggestions = review["issues"], review["suggestions"]
    if not isinstance(issues, list) or not isinstance(suggestions, list):
        return ValidationReport(tuple(errors + [_temporal_issue(code, "issues and suggestions must be lists", "issues")]))
    issue_ids: set[str] = set()
    for index, issue in enumerate(issues):
        path = f"issues[{index}]"
        if not isinstance(issue, dict) or set(issue) != _ISSUE_FIELDS:
            errors.append(_temporal_issue(code, "issue must contain exactly required fields", path))
            continue
        issue_id = issue["issue_id"]
        if not _is_nonempty_string(issue_id) or issue_id in issue_ids:
            errors.append(_temporal_issue(code, "issue_id must be unique and non-empty", f"{path}.issue_id"))
        else:
            issue_ids.add(issue_id)
        if not _is_nonempty_string(issue["code"]) or not _is_nonempty_string(issue["evidence"]):
            errors.append(_temporal_issue(code, "issue code and evidence must be non-empty", path))
    suggestion_ids: set[str] = set()
    per_issue: dict[str, int] = {}
    for index, suggestion in enumerate(suggestions):
        path = f"suggestions[{index}]"
        if not isinstance(suggestion, dict) or set(suggestion) != _SUGGESTION_FIELDS:
            errors.append(_temporal_issue(code, "suggestion must contain exactly required fields", path))
            continue
        suggestion_id, issue_id = suggestion["suggestion_id"], suggestion["issue_id"]
        if not _is_nonempty_string(suggestion_id) or suggestion_id in suggestion_ids:
            errors.append(_temporal_issue(code, "suggestion_id must be unique and non-empty", f"{path}.suggestion_id"))
        else:
            suggestion_ids.add(suggestion_id)
        if not isinstance(issue_id, str) or issue_id not in issue_ids:
            errors.append(_temporal_issue(code, "suggestion must reference an existing issue", f"{path}.issue_id"))
        else:
            per_issue[issue_id] = per_issue.get(issue_id, 0) + 1
        for key in ("resolved_gap_seconds", "estimated_time_cost_seconds"):
            if not _finite_number(suggestion[key]) or float(suggestion[key]) < 0:
                errors.append(_temporal_issue(code, f"{key} must be finite and non-negative", f"{path}.{key}"))
        for key in ("insertion_stage", "visible_change", "continuity_impact", "story_impact"):
            if not _is_nonempty_string(suggestion[key]):
                errors.append(_temporal_issue(code, f"{key} must be non-empty", f"{path}.{key}"))
    if status == "PASS" and (issues or suggestions):
        errors.append(_temporal_issue(code, "PASS review must have no issues or suggestions", "status"))
    if status != "PASS":
        if not issue_ids:
            errors.append(_temporal_issue(code, "non-PASS review requires issues", "issues"))
        for issue_id in issue_ids:
            if per_issue.get(issue_id, 0) not in {2, 3}:
                errors.append(_temporal_issue(code, "each non-PASS issue needs two or three suggestions", "suggestions"))
    if any(isinstance(issue, dict) and issue.get("code") in {"STORY_CHANGE", "UNAPPROVED_STORY_CHANGE"} for issue in issues):
        if status != "BLOCKED_BY_USER_AUTHORIZATION":
            errors.append(_temporal_issue(code, "story-changing suggestions require user authorization block", "status"))
    return ValidationReport(tuple(errors))
