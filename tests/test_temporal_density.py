from __future__ import annotations

import math

import pytest

from ai_manga_workflow.services.temporal_density import (
    estimate_dialogue_seconds,
    validate_episode_duration_allocation,
    validate_rhythm_plan,
    validate_segment_review,
)
from ai_manga_workflow.services.segments import validate_segment_plan


def _rhythm(duration: float, count: int = 2) -> list[dict]:
    first = duration / 2
    return [
        {"duration_seconds": first, "narrative_function": "建立可见状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": duration - first, "narrative_function": "完成状态变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ] if count == 2 else [
        {"duration_seconds": duration, "narrative_function": "完成状态变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None}
    ]


def test_estimate_dialogue_seconds_counts_han_and_punctuation():
    assert estimate_dialogue_seconds("等等！", "neutral") == 1.0
    assert estimate_dialogue_seconds("等等！", "slow") == 1.25
    assert estimate_dialogue_seconds("等等！", "fast") == 1.0
    assert estimate_dialogue_seconds("你，好。", "neutral") == 1.25


@pytest.mark.parametrize("text,delivery", [("", "neutral"), ("hello", "neutral"), ("你好", "unknown")])
def test_estimate_dialogue_seconds_rejects_invalid_inputs(text, delivery):
    with pytest.raises(ValueError):
        estimate_dialogue_seconds(text, delivery)


def test_allocation_accepts_dynamic_mixed_six_segments():
    rows = [{"target_duration_seconds": value} for value in [9, 12, 15, 15, 12, 12]]
    assert validate_episode_duration_allocation(rows, 75, {9.0, 12.0, 15.0}) == ()


def test_segment_plan_uses_episode_target_and_persists_rhythm_plan():
    rows = []
    for index, duration in enumerate([9, 12, 15, 15, 12, 12], 1):
        rows.append({
            "segment_id": f"seg-{index:03d}", "order": index,
            "target_duration_seconds": duration, "panel_count": 2,
            "story_beats": ["状态建立", "状态改变"],
            "rhythm_plan": _rhythm(duration), "dialogue_intent": "无",
            "visual_continuity": "连续", "entry_state": "同一状态" if index > 1 else "开始",
            "exit_state": "同一状态", "character_asset_ids": ["hero"],
            "location_asset_ids": ["street"], "prop_asset_ids": [],
        })
    manifests = validate_segment_plan(
        {"episode_id": "ep001", "segments": rows},
        {"seedance_allowed_durations_seconds": [9, 12, 15], "approved_visual_assets": {"hero", "street"}},
        75,
    )
    assert len(manifests) == 6
    assert manifests[0].rhythm_plan == tuple(rows[0]["rhythm_plan"])


@pytest.mark.parametrize("values,target", [([15, 15, 15, 15], 75), ([15] * 5, 79)])
def test_allocation_rejects_total_mismatch(values, target):
    issues = validate_episode_duration_allocation(
        [{"target_duration_seconds": value} for value in values], target, {15.0}
    )
    assert issues[0].error_code == "DURATION_ALLOCATION_INVALID"


@pytest.mark.parametrize("value", [3, 4.5, 16, True, math.nan, 9])
def test_allocation_rejects_invalid_member_before_total(value):
    issues = validate_episode_duration_allocation(
        [{"target_duration_seconds": value}], 99, {4.0, 15.0}
    )
    assert issues[0].error_code == "INVALID_SEGMENT_DURATION"


def test_rhythm_plan_accepts_exact_budget_and_rejects_contract_violations():
    assert validate_rhythm_plan(_rhythm(4), 4, 2, "segments[0].rhythm_plan") == ()
    malformed = _rhythm(4)
    malformed[0]["narrative_function"] = ""
    malformed[1]["duration_seconds"] = 2.25
    malformed[1]["required_information_points"] = 0
    malformed[1]["result_target_phase"] = "start"
    malformed[0]["intentional_hold"] = {"purpose": "看", "duration_seconds": 0.25, "before_state": "a", "after_state": "a"}
    codes = {issue.error_code for issue in validate_rhythm_plan(malformed, 4, 2, "row")}
    assert {"INVALID_RHYTHM_PLAN", "INVALID_RHYTHM_HOLD"} <= codes


def test_rhythm_plan_rejects_impossible_half_second_information_density():
    rhythm = [{
        "duration_seconds": 0.5,
        "narrative_function": "同时塞入过多变化",
        "required_information_points": 2,
        "result_target_phase": "end",
        "intentional_hold": None,
    }]
    issues = validate_rhythm_plan(rhythm, 0.5, 1, "rhythm_plan")
    assert any(
        issue.path == "rhythm_plan[0].required_information_points"
        for issue in issues
    )


def test_rhythm_plan_rejects_phase_without_legal_half_second_endpoint():
    rhythm = [{
        "duration_seconds": 1.5,
        "narrative_function": "结果要求落在中段",
        "required_information_points": 3,
        "result_target_phase": "middle",
        "intentional_hold": None,
    }]
    issues = validate_rhythm_plan(rhythm, 1.5, 1, "rhythm_plan")
    assert any(
        issue.path == "rhythm_plan[0].result_target_phase"
        for issue in issues
    )


def _review(*, status: str = "PASS", issues: list[dict] | None = None, suggestions: list[dict] | None = None) -> dict:
    return {
        "status": status,
        "estimated_result_position": 0.8,
        "longest_no_progress_seconds": 1.0,
        "last_effective_change_before_end": 0.5,
        "repeated_motion_risk": False,
        "audio_visual_causality": "脚步声对应落脚画面",
        "upstream_owner": "script" if status != "PASS" else "segment_plan",
        "issues": issues or [],
        "suggestions": suggestions or [],
        "dialogue_estimates": [{"text": "等等！", "delivery": "neutral", "estimated_speech_seconds": 1.0, "visible_reaction_seconds": 0.5, "allocated_seconds": 1.5}],
    }


def test_segment_review_validates_pass_and_underwritten_evidence():
    assert validate_segment_review(_review()).ok
    issue = {"issue_id": "i1", "code": "EPISODE_UNDERWRITTEN", "evidence": "缺少可见变化"}
    suggestions = [
        {"suggestion_id": f"s{n}", "issue_id": "i1", "insertion_stage": "script", "visible_change": "候选", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "无", "story_impact": "待用户决定"}
        for n in range(2)
    ]
    assert validate_segment_review(_review(status="BLOCKED_BY_USER_AUTHORIZATION", issues=[issue], suggestions=suggestions)).ok


def test_segment_review_collects_schema_and_evidence_errors():
    review = _review(status="REVISE", issues=[{"issue_id": "i", "code": "OTHER", "evidence": "x"}], suggestions=[])
    review["estimated_result_position"] = math.inf
    review["dialogue_estimates"][0]["visible_reaction_seconds"] = 0.2
    report = validate_segment_review(review)
    assert not report.ok
    assert len(report.errors) >= 3
    review["extra"] = True
    assert not validate_segment_review(review).ok


@pytest.mark.parametrize("delivery", [[], {}, 1])
def test_estimator_rejects_wrong_delivery_type_with_value_error(delivery):
    with pytest.raises(ValueError):
        estimate_dialogue_seconds("你好", delivery)


@pytest.mark.parametrize("phase", [[], {}, 1])
def test_rhythm_plan_rejects_wrong_phase_type_without_type_error(phase):
    rhythm = _rhythm(4)
    rhythm[0]["result_target_phase"] = phase
    issues = validate_rhythm_plan(rhythm, 4, 2, "rhythm_plan")
    assert issues and issues[0].error_code == "INVALID_RHYTHM_PLAN"


def test_segment_review_rejects_wrong_identifier_and_code_types_without_type_error():
    issue = {"issue_id": [], "code": [], "evidence": "evidence"}
    suggestion = {
        "suggestion_id": {}, "issue_id": [], "insertion_stage": "script",
        "visible_change": "change", "resolved_gap_seconds": 1.0,
        "estimated_time_cost_seconds": 1.0, "continuity_impact": "none",
        "story_impact": "none",
    }
    report = validate_segment_review(
        _review(status="REVISE", issues=[issue], suggestions=[suggestion, suggestion])
    )
    assert not report.ok
    assert all(error.error_code == "INVALID_SEGMENT_REVIEW" for error in report.errors)


@pytest.mark.parametrize("count", [1, 4])
def test_segment_review_requires_two_or_three_suggestions_per_issue(count):
    issue = {"issue_id": "i1", "code": "OTHER", "evidence": "evidence"}
    suggestions = [
        {"suggestion_id": f"s{index}", "issue_id": "i1", "insertion_stage": "segment_plan", "visible_change": "change", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "none"}
        for index in range(count)
    ]
    assert not validate_segment_review(_review(status="REVISE", issues=[issue], suggestions=suggestions)).ok


def test_segment_review_rejects_unbound_suggestion_and_dialogue_under_allocation():
    issue = {"issue_id": "i1", "code": "OTHER", "evidence": "evidence"}
    suggestion = {"suggestion_id": "s1", "issue_id": "other", "insertion_stage": "segment_plan", "visible_change": "change", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "none"}
    review = _review(status="REVISE", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])
    review["dialogue_estimates"][0]["allocated_seconds"] = 1.49
    assert not validate_segment_review(review).ok


def test_segment_review_accepts_overloaded_and_rejects_wrong_special_owner_status():
    issue = {"issue_id": "i1", "code": "EPISODE_OVERLOADED", "evidence": "too much approved material"}
    suggestions = [
        {"suggestion_id": f"s{index}", "issue_id": "i1", "insertion_stage": "script", "visible_change": "candidate", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "await decision"}
        for index in range(2)
    ]
    valid = _review(status="BLOCKED_BY_USER_AUTHORIZATION", issues=[issue], suggestions=suggestions)
    assert validate_segment_review(valid).ok
    invalid = {**valid, "status": "REVISE"}
    assert not validate_segment_review(invalid).ok
    invalid_owner = {**valid, "upstream_owner": "segment_plan"}
    assert not validate_segment_review(invalid_owner).ok


@pytest.mark.parametrize("non_finite", [math.nan, math.inf, -math.inf])
def test_segment_review_rejects_non_finite_nested_evidence(non_finite):
    issue = {"issue_id": "i1", "code": "OTHER", "evidence": "evidence"}
    suggestion = {"suggestion_id": "s1", "issue_id": "i1", "insertion_stage": "segment_plan", "visible_change": "change", "resolved_gap_seconds": non_finite, "estimated_time_cost_seconds": 1.0, "continuity_impact": "none", "story_impact": "none"}
    review = _review(status="REVISE", issues=[issue], suggestions=[suggestion, {**suggestion, "suggestion_id": "s2"}])
    assert not validate_segment_review(review).ok
