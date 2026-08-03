from __future__ import annotations

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from types import SimpleNamespace
import pytest

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.services.temporal_density import (
    measure_temporal_plan,
    validate_storyboard_review,
    validate_storyboard_temporal_plan,
)
from ai_manga_workflow.services.storyboards import validate_storyboard
from ai_manga_workflow.services.stages import (
    STORYBOARD_OUTPUT_CONTRACT,
    STORYBOARD_REVIEW_OUTPUT_CONTRACT,
)


def _segment() -> SimpleNamespace:
    return SimpleNamespace(
        segment_id="seg-001", target_duration_seconds=10.0, panel_count=2,
        story_beats=("发现", "完成"),
        rhythm_plan=(
            {"duration_seconds": 5.0, "narrative_function": "建立", "required_information_points": 1, "result_target_phase": "late", "intentional_hold": None},
            {"duration_seconds": 5.0, "narrative_function": "完成", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
        ),
    )


def _progress_state(
    *, movement_continues: bool = False, changed: tuple[str, ...] = (),
) -> dict:
    return {
        "movement_continues": movement_continues,
        **{
            f"{dimension}_changes": dimension in changed
            for dimension in (
                "distance", "direction", "obstacle", "posture",
                "relationship", "object_state",
            )
        },
    }


def _point(
    point_id: str,
    phase: str,
    start: float,
    end: float,
    change: str = "角色改变位置",
    *,
    progress_state: dict | None = None,
) -> dict:
    return {
        "information_point_id": point_id,
        "phase": phase,
        "start_seconds": start,
        "end_seconds": end,
        "visible_change": change,
        "causal_link": "前一状态导致动作",
        "audio_visual_link": "脚步由落脚可见动作产生",
        "progress_state": progress_state or _progress_state(),
    }


def _panel(start: float, end: float, point: dict, *, hold=None) -> dict:
    return {"start_seconds": start, "end_seconds": end, "information_points": [point], "result_information_point_id": point["information_point_id"], "intentional_hold": hold}


def _plans() -> list[dict]:
    return [
        {"start_seconds": 0.0, "end_seconds": 5.0, "information_points": [_point("p1", "result", 0.0, 4.0), _point("p1-exit", "exit", 4.0, 5.0)], "result_information_point_id": "p1", "intentional_hold": None},
        _panel(5.0, 10.0, _point("p2", "result", 5.0, 10.0)),
    ]


def _review(**changes) -> dict:
    value = {"status": "PASS", "estimated_result_position": 1.0, "longest_no_progress_seconds": 0.0, "last_effective_change_before_end": 0.0, "repeated_motion_risk": False, "audio_visual_causality": "PASS", "upstream_owner": "storyboard", "issues": [], "suggestions": []}
    value.update(changes)
    return value


def test_gapless_half_second_plan_passes_and_measures():
    assert validate_storyboard_temporal_plan(_plans(), _segment()) == ()
    assert measure_temporal_plan(_plans(), 10.0).estimated_result_position == 1.0


def test_early_repetitive_tail_plan_reports_stable_codes():
    plans = [_panel(0.0, 10.0, _point(
        "early", "result", 0.0, 5.0, "持续向前跑",
        progress_state=_progress_state(movement_continues=True),
    ))]
    segment = SimpleNamespace(target_duration_seconds=10.0, panel_count=1, story_beats=("跑",), rhythm_plan=({"duration_seconds": 10.0, "narrative_function": "跑", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},))
    codes = {item.error_code for item in validate_storyboard_temporal_plan(plans, segment)}
    assert {"EARLY_RESULT", "REPEATED_MOTION_RISK", "TAIL_DEAD_ZONE"}.issubset(codes)


def test_temporal_schema_failures_are_controlled():
    plans = _plans()
    plans[1]["start_seconds"] = 5.0
    plans[1]["information_points"][0]["information_point_id"] = "p1"
    plans[1]["information_points"][0]["phase"] = "wrong"
    plans[1]["information_points"][0]["causal_link"] = ""
    codes = {item.error_code for item in validate_storyboard_temporal_plan(plans, _segment())}
    assert "TEMPORAL_PLAN_INVALID" in codes
    assert "AUDIO_VISUAL_CAUSALITY_INVALID" in codes
    wrong_types = _plans()
    wrong_types[0]["information_points"] = {"not": "a list"}
    assert "TEMPORAL_PLAN_INVALID" in {
        item.error_code for item in validate_storyboard_temporal_plan(wrong_types, _segment())
    }


def test_temporal_validator_controls_malformed_scalars_and_containers():
    cases = []
    phase_list = _plans()
    phase_list[0]["information_points"][0]["phase"] = []
    cases.append((phase_list, _segment()))
    bad_end = _plans()
    bad_end[0]["information_points"][0]["end_seconds"] = "bad"
    cases.append((bad_end, _segment()))
    bad_rhythm = _segment()
    bad_rhythm.rhythm_plan = ([], bad_rhythm.rhythm_plan[1])
    cases.append((_plans(), bad_rhythm))
    scalar_rhythm = _segment()
    scalar_rhythm.rhythm_plan = "bad"
    cases.append((_plans(), scalar_rhythm))
    for plans, segment in cases:
        codes = {issue.error_code for issue in validate_storyboard_temporal_plan(plans, segment)}
        assert "TEMPORAL_PLAN_INVALID" in codes


def test_temporal_validator_controls_malformed_rhythm_result_phase():
    segment = _segment()
    segment.rhythm_plan = ({**segment.rhythm_plan[0], "result_target_phase": []}, segment.rhythm_plan[1])
    assert "TEMPORAL_PLAN_INVALID" in {
        issue.error_code for issue in validate_storyboard_temporal_plan(_plans(), segment)
    }


def test_temporal_validator_matrix_covers_ids_counts_holds_and_short_tail_threshold():
    missing_id = _plans(); missing_id[0]["information_points"][0]["information_point_id"] = ""
    too_few = _plans(); strict = _segment(); strict.rhythm_plan = ({**strict.rhythm_plan[0], "required_information_points": 3}, strict.rhythm_plan[1])
    overlong_hold = _plans(); overlong_hold[1]["intentional_hold"] = {"start_seconds": 5.0, "end_seconds": 8.0, "purpose": "hold", "before_state": "a", "after_state": "b"}
    short = SimpleNamespace(target_duration_seconds=4.0, panel_count=1, story_beats=("x",), rhythm_plan=({"duration_seconds": 4.0, "narrative_function": "x", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},))
    short_tail = [_panel(0.0, 4.0, _point("short", "result", 0.0, 2.5))]
    assert "TEMPORAL_PLAN_INVALID" in {i.error_code for i in validate_storyboard_temporal_plan(missing_id, _segment())}
    assert "TEMPORAL_PLAN_INVALID" in {i.error_code for i in validate_storyboard_temporal_plan(too_few, strict)}
    assert "TEMPORAL_PLAN_INVALID" in {i.error_code for i in validate_storyboard_temporal_plan(overlong_hold, _segment())}
    assert "TAIL_DEAD_ZONE" in {i.error_code for i in validate_storyboard_temporal_plan(short_tail, short)}


def test_timing_shape_matrix_returns_controlled_invalid_issues():
    cases = []
    gap = _plans(); gap[1]["start_seconds"] = 5.5; cases.append(gap)
    overlap = _plans(); overlap[1]["start_seconds"] = 4.5; cases.append(overlap)
    nonhalf = _plans(); nonhalf[0]["end_seconds"] = 5.25; cases.append(nonhalf)
    panel_mismatch = _plans(); panel_mismatch[0]["end_seconds"] = 4.5; cases.append(panel_mismatch)
    segment_end = _plans(); segment_end[1]["end_seconds"] = 9.5; segment_end[1]["information_points"][0]["end_seconds"] = 9.5; cases.append(segment_end)
    for plans in cases:
        assert "TEMPORAL_PLAN_INVALID" in {
            issue.error_code for issue in validate_storyboard_temporal_plan(plans, _segment())
        }


def test_result_phase_is_relative_to_its_panel():
    plans = [_panel(0.0, 5.0, _point("p1", "result", 0.0, 4.0)), _panel(5.0, 10.0, _point("p2", "result", 5.0, 9.0))]
    assert "EARLY_RESULT" not in {item.error_code for item in validate_storyboard_temporal_plan(plans, _segment())}


def test_hold_boundaries_and_tail_exemption_are_structurally_validated():
    segment = SimpleNamespace(target_duration_seconds=10.0, panel_count=1, story_beats=("hold",), rhythm_plan=({"duration_seconds": 10.0, "narrative_function": "hold", "required_information_points": 2, "result_target_phase": "middle", "intentional_hold": None},))
    plan = [{"start_seconds": 0.0, "end_seconds": 10.0, "information_points": [_point("result", "result", 0.0, 5.0), _point("exit", "exit", 5.0, 7.5)], "result_information_point_id": "result", "intentional_hold": {"start_seconds": 7.5, "end_seconds": 10.0, "purpose": "维持注意", "before_state": "门已关", "after_state": "锁扣落定"}}]
    assert "TAIL_DEAD_ZONE" not in {issue.error_code for issue in validate_storyboard_temporal_plan(plan, segment)}
    invalid = deepcopy(plan)
    invalid[0]["intentional_hold"]["end_seconds"] = 9.5
    assert "TAIL_DEAD_ZONE" in {issue.error_code for issue in validate_storyboard_temporal_plan(invalid, segment)}
    invalid = deepcopy(plan)
    invalid[0]["intentional_hold"]["before_state"] = "锁扣落定"
    assert "TEMPORAL_PLAN_INVALID" in {issue.error_code for issue in validate_storyboard_temporal_plan(invalid, segment)}


def test_three_second_terminal_hold_is_rejected_without_gap_or_overlap_masking():
    segment = SimpleNamespace(target_duration_seconds=10.0, panel_count=1, story_beats=("hold",), rhythm_plan=({"duration_seconds": 10.0, "narrative_function": "hold", "required_information_points": 2, "result_target_phase": "middle", "intentional_hold": None},))
    plan = [{"start_seconds": 0.0, "end_seconds": 10.0, "information_points": [_point("result", "result", 0.0, 5.0), _point("exit", "exit", 5.0, 7.0)], "result_information_point_id": "result", "intentional_hold": {"start_seconds": 7.0, "end_seconds": 10.0, "purpose": "维持注意", "before_state": "门已关", "after_state": "锁扣落定"}}]
    codes = {issue.error_code for issue in validate_storyboard_temporal_plan(plan, segment)}
    assert "TEMPORAL_PLAN_INVALID" in codes


def test_four_second_tail_lower_bound_accepts_one_second_and_rejects_one_point_five():
    segment = SimpleNamespace(target_duration_seconds=4.0, panel_count=1, story_beats=("tail",), rhythm_plan=({"duration_seconds": 4.0, "narrative_function": "tail", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},))
    exact_one = [_panel(0.0, 4.0, _point("exact", "result", 0.0, 3.0))]
    one_point_five = [_panel(0.0, 4.0, _point("long", "result", 0.0, 2.5))]
    assert "TAIL_DEAD_ZONE" not in {issue.error_code for issue in validate_storyboard_temporal_plan(exact_one, segment)}
    assert "TAIL_DEAD_ZONE" in {issue.error_code for issue in validate_storyboard_temporal_plan(one_point_five, segment)}


def test_repeated_motion_heuristic_has_explicit_negative_boundaries():
    segment = SimpleNamespace(target_duration_seconds=5.0, panel_count=1, story_beats=("move",), rhythm_plan=({"duration_seconds": 5.0, "narrative_function": "move", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},))
    for change, end in (("向前跑", 5.0), ("持续向前跑", 4.0)):
        plans = [_panel(0.0, 5.0, _point("p", "result", 0.0, end, change))]
        if end < 5.0:
            plans[0]["information_points"].append(_point("end", "exit", end, 5.0))
        assert "REPEATED_MOTION_RISK" not in {issue.error_code for issue in validate_storyboard_temporal_plan(plans, segment)}


def test_repeated_motion_is_paraphrase_invariant_and_progress_structured():
    segment = SimpleNamespace(target_duration_seconds=5.0, panel_count=1, story_beats=("move",), rhythm_plan=({"duration_seconds": 5.0, "narrative_function": "move", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},))
    no_progress = _progress_state(movement_continues=True)
    for wording in ("角色沿步道跑动", "人物保持追赶态势"):
        plans = [_panel(
            0.0, 5.0,
            _point("p", "result", 0.0, 5.0, wording, progress_state=no_progress),
        )]
        codes = {
            issue.error_code
            for issue in validate_storyboard_temporal_plan(plans, segment)
        }
        assert "REPEATED_MOTION_RISK" in codes
        assert measure_temporal_plan(plans, 5.0).repeated_motion_risk is True

    changed = [_panel(
        0.0, 5.0,
        _point(
            "p", "result", 0.0, 5.0, "人物保持追赶态势",
            progress_state=_progress_state(
                movement_continues=True, changed=("direction",),
            ),
        ),
    )]
    assert "REPEATED_MOTION_RISK" not in {
        issue.error_code
        for issue in validate_storyboard_temporal_plan(changed, segment)
    }


def test_measure_rejects_invalid_schema_intervals_refs_and_ranges():
    invalids = []
    missing = _plans(); missing[0].pop("end_seconds"); invalids.append(missing)
    reversed_point = _plans(); reversed_point[0]["information_points"][0]["end_seconds"] = 0.0; invalids.append(reversed_point)
    out_of_range = _plans(); out_of_range[1]["information_points"][0]["end_seconds"] = 11.0; invalids.append(out_of_range)
    missing_result = _plans(); missing_result[0]["result_information_point_id"] = "missing"; invalids.append(missing_result)
    malformed_result = _plans(); malformed_result[0]["result_information_point_id"] = []; invalids.append(malformed_result)
    for plans in invalids:
        try:
            measure_temporal_plan(plans, 10.0)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid temporal plan must raise ValueError")
    metrics = measure_temporal_plan(_plans(), 10.0)
    assert 0.0 <= metrics.estimated_result_position <= 1.0
    assert metrics.last_effective_change_before_end >= 0.0


def test_non_repeated_changed_movement_remains_clear_of_repetition_risk():
    segment = SimpleNamespace(target_duration_seconds=5.0, panel_count=1, story_beats=("move",), rhythm_plan=({"duration_seconds": 5.0, "narrative_function": "move", "required_information_points": 2, "result_target_phase": "end", "intentional_hold": None},))
    plans = [{"start_seconds": 0.0, "end_seconds": 5.0, "information_points": [_point("near", "development", 0.0, 2.5, "角色缩短距离"), _point("turn", "result", 2.5, 5.0, "角色绕过障碍改变方向")], "result_information_point_id": "turn", "intentional_hold": None}]
    assert "REPEATED_MOTION_RISK" not in {i.error_code for i in validate_storyboard_temporal_plan(plans, segment)}


def test_review_requires_exactly_two_to_three_suggestions_and_owner():
    issue = {"issue_id": "i", "code": "TAIL_DEAD_ZONE", "evidence": "tail"}
    suggestion = {"suggestion_id": "s", "issue_id": "i", "insertion_stage": "storyboard", "visible_change": "approved reaction", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "none"}
    assert validate_storyboard_review(_review(status="REVISE", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])).ok
    assert not validate_storyboard_review(_review(status="PASS", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])).ok


def test_review_matrix_covers_suggestion_counts_binding_types_and_blocked_status():
    issue = {"issue_id": "i", "code": "STORY_CHANGE", "evidence": "需要新事件"}
    suggestion = {"suggestion_id": "s", "issue_id": "i", "insertion_stage": "storyboard", "visible_change": "候选反应", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "changes story"}
    valid = _review(status="BLOCKED_BY_USER_AUTHORIZATION", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])
    assert validate_storyboard_review(valid).ok
    for suggestions in ([suggestion], [suggestion, {**suggestion, "suggestion_id": "s2"}, {**suggestion, "suggestion_id": "s3"}, {**suggestion, "suggestion_id": "s4"}], [{**suggestion, "issue_id": "other"}, {**suggestion, "suggestion_id": "s2", "issue_id": "other"}]):
        assert not validate_storyboard_review(_review(status="REVISE", issues=[issue], suggestions=suggestions)).ok
    invalid = deepcopy(valid); invalid["status"] = "REVISE"; assert not validate_storyboard_review(invalid).ok
    invalid = deepcopy(valid); invalid["estimated_result_position"] = float("inf"); assert not validate_storyboard_review(invalid).ok
    invalid = deepcopy(valid); invalid["upstream_owner"] = []; assert not validate_storyboard_review(invalid).ok
    invalid = deepcopy(valid); invalid["status"] = 1; assert not validate_storyboard_review(invalid).ok
    invalid = deepcopy(valid); invalid["longest_no_progress_seconds"] = float("nan"); assert not validate_storyboard_review(invalid).ok


def test_review_numeric_fields_reject_list_and_string_types_without_exceptions():
    issue = {"issue_id": "i", "code": "TAIL_DEAD_ZONE", "evidence": "tail"}
    suggestion = {"suggestion_id": "s", "issue_id": "i", "insertion_stage": "storyboard", "visible_change": "approved reaction", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "none"}
    review = _review(status="REVISE", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])
    for field, value in (("resolved_gap_seconds", []), ("estimated_time_cost_seconds", "bad")):
        invalid = deepcopy(review)
        invalid["suggestions"][0][field] = value
        report = validate_storyboard_review(invalid)
        assert not report.ok
        assert any(error.error_code == "INVALID_STORYBOARD_REVIEW" for error in report.errors)


def test_formal_storyboard_requires_a_valid_temporal_plan_after_identity_checks():
    panels = []
    for index, plan in enumerate(_plans(), 1):
        panels.append({"panel_id": f"p{index}", "sequence_index": index, "story_beat": _segment().story_beats[index - 1], "composition": "mid", "character_positions": "center", "action": "move", "expression": "alert", "camera_intent": "hold", "continuity_state": "continuous", "visual_asset_hashes": ["a"], "image_path": f"panels/panel_{index:03d}.png", "temporal_plan": plan})
    missing = deepcopy(panels); missing[0].pop("temporal_plan")
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard({"segment_id": "seg-001", "panels": missing}, _segment(), {"a"}, root=Path("storyboard"))
    malformed = deepcopy(panels); malformed[0]["temporal_plan"]["information_points"][0]["phase"] = []
    with pytest.raises(CommandFailure, match="TEMPORAL_PLAN_INVALID"):
        validate_storyboard({"segment_id": "seg-001", "panels": malformed}, _segment(), {"a"}, root=Path("storyboard"))


def test_storyboard_contracts_publish_complete_temporal_and_review_invariants():
    temporal = STORYBOARD_OUTPUT_CONTRACT["storyboard.json"]["constraints"]["temporal_plan"]
    assert temporal["information_point_id"] == "globally_unique_within_segment"
    assert temporal["minimum_information_points"] == "match rhythm_plan.required_information_points"
    assert temporal["progress_state_fields"] == [
        "movement_continues",
        "distance_changes",
        "direction_changes",
        "obstacle_changes",
        "posture_changes",
        "relationship_changes",
        "object_state_changes",
    ]
    assert temporal["repeated_motion_risk"] == (
        "an information point over 4.0 seconds with movement_continues=true "
        "and no structured progress dimension change"
    )
    assert temporal["representative_frame"] == "PNG is the representative formal frame; temporal_plan is approved dynamic process; neither is a candidate variant"
    review = STORYBOARD_REVIEW_OUTPUT_CONTRACT["storyboard_review.json"]
    assert review["pass_invariant"] == "PASS has empty issues and suggestions"
    assert review["non_pass_invariant"] == "non-PASS has issues and two or three bound suggestions per issue"
    assert review["story_change_routing"] == "story-changing suggestions remain unapplied and require BLOCKED_BY_USER_AUTHORIZATION"
    assert "BLOCKED_BY_USER_AUTHORIZATION" in STORYBOARD_REVIEW_OUTPUT_CONTRACT["storyboard_review.md"]["decision_values"]


def test_linter_is_thin_production_wrapper(tmp_path: Path):
    board = tmp_path / "storyboard.json"
    segment = tmp_path / "segment.json"
    board.write_text(json.dumps({"panels": _plans()}), encoding="utf-8")
    from ai_manga_workflow.services.segments import validate_segment_plan
    manifest = validate_segment_plan({"episode_id": "ep001", "segments": [{"segment_id": "seg-001", "order": 1, "target_duration_seconds": 10, "panel_count": 2, "story_beats": ["发现", "完成"], "rhythm_plan": list(_segment().rhythm_plan), "dialogue_intent": "x", "visual_continuity": "x", "entry_state": "x", "exit_state": "y", "character_asset_ids": [], "location_asset_ids": [], "prop_asset_ids": []}]}, {"seedance_allowed_durations_seconds": [10.0], "approved_visual_assets": set()}, 10)[0]
    segment.write_text(json.dumps({name: getattr(manifest, name) for name in manifest.__dataclass_fields__}, default=list), encoding="utf-8")
    script = Path("skills/seedance-motion-directing/scripts/lint_temporal_plan.py")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 0
    assert json.loads(result.stdout)["ok"] is True
    invalid = {"panels": [{"temporal_plan": {**_plans()[0], "start_seconds": 0.25}}, {"temporal_plan": _plans()[1]}]}
    board.write_text(json.dumps(invalid), encoding="utf-8")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 1
    assert json.loads(result.stdout)["ok"] is False
    malformed = _plans()
    malformed[0]["information_points"][0]["phase"] = []
    board.write_text(json.dumps({"panels": malformed}), encoding="utf-8")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 1
    assert json.loads(result.stdout)["issues"][0]["error_code"] == "TEMPORAL_PLAN_INVALID"
    assert not result.stderr
    segment_data = json.loads(segment.read_text(encoding="utf-8"))
    segment_data["rhythm_plan"][0]["result_target_phase"] = []
    segment.write_text(json.dumps(segment_data), encoding="utf-8")
    board.write_text(json.dumps({"panels": _plans()}), encoding="utf-8")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 1
    assert json.loads(result.stdout)["issues"][0]["error_code"] == "TEMPORAL_PLAN_INVALID"
    assert not result.stderr
    board.write_text("not json", encoding="utf-8")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 2
    segment.write_text("{}", encoding="utf-8")
    board.write_text(json.dumps({"panels": _plans()}), encoding="utf-8")
    result = subprocess.run([sys.executable, str(script), str(board), str(segment)], text=True, capture_output=True, check=False)
    assert result.returncode == 2
    assert set(json.loads(result.stdout)) == {"ok", "issues"}
