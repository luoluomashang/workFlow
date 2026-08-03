from __future__ import annotations

from copy import deepcopy
import math

import pytest

from ai_manga_workflow.services.seedance_prompts import (
    compile_seedance_prompt,
    validate_prompt_review,
    validate_prompt_source,
)
from tests.helpers import temporal_progress_state


def _segment() -> dict:
    return {
        "segment_id": "seg-001", "target_duration_seconds": 9.0,
        "panel_count": 2, "character_asset_ids": ["phibee"],
    }


def _assets() -> list[dict]:
    return [{
        "artifact_id": "artifact-phibee", "artifact_type": "VISUAL_ASSET",
        "sha256": "character-hash",
        "media_metadata": {
            "asset_id": "phibee", "asset_type": "character",
            "reference_name": "菲比啾比",
            "fixed_traits": [
                "约20厘米高的Q版二维女孩",
                "平面材质、清晰描边",
                "礼貌自信",
            ],
        },
    }]


def _storyboard() -> dict:
    def point(point_id: str, start: float, end: float) -> dict:
        return {
            "information_point_id": point_id, "phase": "development",
            "start_seconds": start, "end_seconds": end,
            "visible_change": "风势逐渐增强，帽檐连续颤动",
            "causal_link": "横风作用于帽檐",
            "audio_visual_link": "风声随帽檐颤动增强",
            "progress_state": temporal_progress_state(changed=("object_state",)),
        }
    return {"segment_id": "seg-001", "panels": [
        {"panel_id": "panel-001", "sequence_index": 1, "temporal_plan": {
            "start_seconds": 0.0, "end_seconds": 3.0,
            "information_points": [point("ip-001", 0.0, 1.5), point("ip-002", 1.5, 3.0)],
            "result_information_point_id": "ip-002", "intentional_hold": None,
        }},
        {"panel_id": "panel-002", "sequence_index": 2, "temporal_plan": {
            "start_seconds": 3.0, "end_seconds": 9.0,
            "information_points": [point("ip-003", 3.0, 5.0), point("ip-004", 5.0, 7.0), point("ip-005", 7.0, 9.0)],
            "result_information_point_id": "ip-005", "intentional_hold": None,
        }},
    ]}


def schema_v3_source() -> dict:
    return {
        "schema_version": "3.0", "segment_id": "seg-001", "duration_seconds": 9.0,
        "scene": "成都竹林步道",
        "atmosphere_and_quality": {"style_core": "真实摄影背景与二维原画角色融合", "visual_tone": "自然光", "color_and_lighting": "温暖低饱和"},
        "characters": [{
            "name": "菲比啾比",
            "visual_asset_id": "artifact-phibee",
            "fixed_traits": [
                "约20厘米高的Q版二维女孩",
                "平面材质、清晰描边",
                "礼貌自信",
            ],
        }],
        "shots": [
            {"shot_number": 1, "panel_id": "panel-001", "start_seconds": 0, "end_seconds": 3, "shot_size": "中景", "composition": "角色位于左侧", "camera": "固定机位", "beats": [
                {"kind": "action", "character": "菲比啾比", "description": "风势逐渐增强，帽檐连续颤动，风声随颤动增强", "information_point_ids": ["ip-001", "ip-002"]},
            ]},
            {"shot_number": 2, "panel_id": "panel-002", "start_seconds": 3, "end_seconds": 9, "shot_size": "近景", "composition": "竹林位于背景", "camera": "轻微推近", "beats": [
                {"kind": "action", "character": "菲比啾比", "description": "一手压住帽子，突来的横风令她身体失衡", "information_point_ids": ["ip-003"]},
                {"kind": "dialogue", "speaker": "菲比啾比", "tone": "礼貌", "text": "请跟我来", "information_point_ids": ["ip-004"]},
                {"kind": "reaction", "character": "菲比啾比", "description": "帽子脱离头顶后，她伸手追近却没有够到", "information_point_ids": ["ip-005"]},
            ]},
        ],
    }


def _review(status: str = "PASS") -> dict:
    review = {
        "status": status, "prompt_artifact_id": "prompt", "prompt_sha256": "prompt-hash",
        "grid_artifact_id": "grid", "grid_sha256": "grid-hash",
        "character_hashes": {"artifact-phibee": "character-hash"},
        "shot_mappings": [{"shot_number": 1, "panel_id": "panel-001"}, {"shot_number": 2, "panel_id": "panel-002"}],
        "estimated_result_position": 0.75, "longest_no_progress_seconds": 1.0,
        "last_effective_change_before_end": 0.5, "repeated_motion_risk": False,
        "audio_visual_causality": "风声与帽檐颤动相连", "upstream_owner": "seedance_prompt",
        "issues": [], "suggestions": [],
    }
    if status != "PASS":
        review["issues"] = [{"issue_id": "issue-001", "code": "TAIL_DEAD_ZONE", "evidence": "尾部只有重复追跑"}]
        review["suggestions"] = [
            {"suggestion_id": "s-001", "issue_id": "issue-001", "insertion_stage": "storyboard", "visible_change": "帽子擦过水洼改变方向", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "保持出口方向", "story_impact": "不改变结果"},
            {"suggestion_id": "s-002", "issue_id": "issue-001", "insertion_stage": "storyboard", "visible_change": "糯糯加入追赶", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "保持人物位置", "story_impact": "不改变结果"},
        ]
    return review


def _artifacts() -> tuple[dict, dict, dict]:
    return (
        {"artifact_id": "source", "sha256": "source-hash", "media_metadata": {"character_asset_ids": ["artifact-phibee"], "shot_bindings": [{"shot_number": 1, "panel_id": "panel-001"}, {"shot_number": 2, "panel_id": "panel-002"}]}},
        {"artifact_id": "prompt", "sha256": "prompt-hash"},
        {"artifact_id": "grid", "sha256": "grid-hash"},
    )


def test_prompt_source_binds_every_storyboard_information_point_once_or_more():
    source = schema_v3_source()
    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())
    assert report.ok
    bound = {point_id for shot in source["shots"] for beat in shot["beats"] for point_id in beat["information_point_ids"]}
    assert bound == {"ip-001", "ip-002", "ip-003", "ip-004", "ip-005"}


@pytest.mark.parametrize("mutation, code", [
    (lambda source: source["shots"][0]["beats"][0].__setitem__("information_point_ids", []), "INFORMATION_POINT_UNBOUND"),
    (lambda source: source["shots"][0]["beats"][0].__setitem__("information_point_ids", ["ip-999"]), "UNAUTHORIZED_STORY_CHANGE"),
    (lambda source: source["shots"][0]["beats"][0].__setitem__("information_point_ids", ["ip-003"]), "UNAUTHORIZED_STORY_CHANGE"),
    (lambda source: source["shots"][1]["beats"].pop(), "INFORMATION_POINT_UNBOUND"),
])
def test_prompt_source_rejects_empty_missing_unknown_or_cross_panel_information_point(mutation, code):
    source = schema_v3_source()
    mutation(source)
    assert code in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


@pytest.mark.parametrize("text", ["本镜前2秒压住帽子", "随后2秒开始跑", "最后1秒出画", "第5秒帽子飞走", "2-3秒持续追跑", "2秒至3秒持续追跑"])
def test_prompt_source_rejects_intra_shot_timing_language(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    assert "INTERNAL_TIMING_LEAKED" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


@pytest.mark.parametrize("text", ["00:01-00:02持续追跑", "00:01.5—00:02.5持续追跑"])
def test_prompt_source_rejects_source_side_timecode_ranges(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    assert "INTERNAL_TIMING_LEAKED" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


@pytest.mark.parametrize("text", ["ip-001", "temporal_plan", "result phase", "结果比例为80%", "关键道具：帽子", "本段状态：追赶", "变化描述：失衡"])
def test_prompt_source_rejects_internal_planning_and_unstable_setting_prose(text):
    source = schema_v3_source()
    source["scene"] = text
    assert "INVALID_PROMPT" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


def test_prompt_source_rejects_any_approved_information_point_id_in_compiled_prose():
    source = schema_v3_source()
    storyboard = _storyboard()
    custom_id = "approved-hat-release"
    storyboard["panels"][0]["temporal_plan"]["information_points"][0]["information_point_id"] = custom_id
    source["shots"][0]["beats"][0]["information_point_ids"][0] = custom_id
    source["shots"][0]["beats"][0]["description"] = f"{custom_id} 发生后帽檐颤动"
    report = validate_prompt_source(source, _segment(), storyboard, _assets())
    assert "INVALID_PROMPT" in {issue.error_code for issue in report.errors}


def test_prompt_source_rejects_mixed_phase_planning_but_allows_story_action_beats():
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = "setup阶段转为result阶段"
    assert "INVALID_PROMPT" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = "当前戴帽，稍后帽子被吹走"
    assert validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok


@pytest.mark.parametrize("text", [
    "setup阶段转为result", "setup to result阶段", "setup phase to result",
])
def test_prompt_source_rejects_phase_transition_when_either_side_has_planning_context(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    assert "INVALID_PROMPT" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


def test_prompt_source_allows_natural_action_that_uses_phase_words_without_planning_context():
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = "She keeps her hold to exit the narrow passage."
    assert validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok


@pytest.mark.parametrize("text", [
    "setup阶段", "development阶段推进", "complication阶段", "result阶段",
    "aftermath阶段", "hold阶段",
])
def test_prompt_source_rejects_isolated_repository_phase_planning_terms(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    assert "INVALID_PROMPT" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


@pytest.mark.parametrize("text", [
    "结果位置为0.8", "结果比例0.8", "result position 0.8", "result ratio 0.8",
    "结果位置为80%", "result ratio 80%",
])
def test_prompt_source_rejects_result_position_or_ratio_values_with_or_without_percent(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    assert "INVALID_PROMPT" in {issue.error_code for issue in validate_prompt_source(source, _segment(), _storyboard(), _assets()).errors}


def test_prompt_source_rejects_legacy_character_design_shape():
    source = schema_v3_source()
    source["characters"][0].pop("fixed_traits")
    source["characters"][0]["character_design"] = "约20厘米高的Q版二维女孩"

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())

    assert "INVALID_INPUT" in {issue.error_code for issue in report.errors}


def test_exact_canonical_fixed_traits_pass_and_compile_in_source_order():
    source = schema_v3_source()

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())
    prompt = compile_seedance_prompt(source)

    assert report.ok
    assert "- 菲比啾比：约20厘米高的Q版二维女孩；平面材质、清晰描边；礼貌自信" in prompt


@pytest.mark.parametrize("mutation", [
    lambda traits: [*traits, "开场戴帽，收尾时摘帽"],
    lambda traits: traits[:-1],
    lambda traits: list(reversed(traits)),
    lambda traits: ["约20厘米高的Q版三维女孩", *traits[1:]],
])
def test_prompt_source_rejects_added_removed_reordered_or_changed_traits(mutation):
    source = schema_v3_source()
    source["characters"][0]["fixed_traits"] = mutation(
        source["characters"][0]["fixed_traits"]
    )

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())

    assert "UNAPPROVED_VISUAL_ASSET" in {
        issue.error_code for issue in report.errors
    }


@pytest.mark.parametrize("value", ["稳定外观", {}, ["稳定外观", 1]])
def test_prompt_source_malformed_fixed_traits_returns_controlled_report(value):
    source = schema_v3_source()
    source["characters"][0]["fixed_traits"] = value

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())

    assert not report.ok
    assert "INVALID_INPUT" in {issue.error_code for issue in report.errors}


@pytest.mark.parametrize("value", ["稳定外观", {}, ["稳定外观", None]])
def test_visual_asset_malformed_fixed_traits_returns_controlled_report(value):
    assets = _assets()
    assets[0]["media_metadata"]["fixed_traits"] = value

    report = validate_prompt_source(
        schema_v3_source(), _segment(), _storyboard(), assets
    )

    assert not report.ok
    assert "UNAPPROVED_VISUAL_ASSET" in {
        issue.error_code for issue in report.errors
    }


def test_empty_canonical_fixed_traits_compile_to_role_image_fallback():
    source = schema_v3_source()
    source["characters"][0]["fixed_traits"] = []
    assets = _assets()
    assets[0]["media_metadata"]["fixed_traits"] = []

    assert validate_prompt_source(
        source, _segment(), _storyboard(), assets
    ).ok
    assert (
        "- 菲比啾比：外观以当前批准角色图为唯一依据"
        in compile_seedance_prompt(source)
    )


@pytest.mark.parametrize("trait", [
    "先天性白发",
    "先锋派风格",
    "最终幻想风格的剑士",
    "披风从肩部开始垂至脚踝",
])
def test_canonical_stable_phrases_pass_without_lexical_guessing(trait):
    source = schema_v3_source()
    source["characters"][0]["fixed_traits"] = [trait]
    assets = _assets()
    assets[0]["media_metadata"]["fixed_traits"] = [trait]

    assert validate_prompt_source(
        source, _segment(), _storyboard(), assets
    ).ok


def test_story_actions_remain_in_beats_and_compile_normally():
    source = schema_v3_source()
    action = "开场戴帽，收尾时帽子被风吹落"
    source["shots"][0]["beats"][0]["description"] = action

    assert validate_prompt_source(
        source, _segment(), _storyboard(), _assets()
    ).ok
    assert action in compile_seedance_prompt(source)


def test_prompt_source_accepts_composition_and_color_percentages():
    source = schema_v3_source()
    source["shots"][0]["composition"] = "角色占画面30%，留出右侧步道"
    source["atmosphere_and_quality"]["color_and_lighting"] = "色彩饱和度降低20%，保留自然肤色"
    assert validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok


@pytest.mark.parametrize("mutation", [
    lambda source: source.__setitem__("scene", []),
    lambda source: source["shots"][0].__setitem__("panel_id", []),
    lambda source: source["shots"][0]["beats"][0].__setitem__("kind", []),
    lambda source: source["shots"][0]["beats"][0].__setitem__("information_point_ids", [["ip-001"]]),
])
def test_prompt_source_malformed_json_types_return_report_not_exception(mutation):
    source = schema_v3_source()
    mutation(source)
    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())
    assert not report.ok


def test_compiler_omits_internal_ids_and_preserves_natural_audiovisual_causality():
    prompt = compile_seedance_prompt(schema_v3_source())
    assert "ip-" not in prompt and "temporal_plan" not in prompt and "结果阶段" not in prompt
    for internal_name in (
        "character_design", "fixed_traits", "visual_asset_id", "artifact-phibee",
        "关键道具", "本段状态", "入口状态", "出口状态",
    ):
        assert internal_name not in prompt
    assert "风势逐渐增强，帽檐连续颤动，风声随颤动增强。" in prompt
    assert "分镜1｜00:00-00:03" in prompt
    assert "声音：" not in prompt


def test_review_requires_evidence_and_two_or_three_suggestions_per_issue():
    source, prompt, grid = _artifacts()
    review = _review("NEEDS_PANEL_REDRAW")
    assert validate_prompt_review(review, source, prompt, grid, _assets()).ok
    for count in (0, 1, 4):
        invalid = deepcopy(review)
        invalid["suggestions"] = invalid["suggestions"][:count] if count < 3 else invalid["suggestions"] * 2
        assert not validate_prompt_review(invalid, source, prompt, grid, _assets()).ok


@pytest.mark.parametrize("mutation", [
    lambda review: review.__setitem__("status", []),
    lambda review: review.__setitem__("upstream_owner", []),
    lambda review: review["suggestions"][0].__setitem__("insertion_stage", []),
    lambda review: review["issues"][0].__setitem__("issue_id", []),
])
def test_review_malformed_json_types_return_report_not_exception(mutation):
    source, prompt, grid = _artifacts()
    review = _review("NEEDS_PANEL_REDRAW")
    mutation(review)
    assert not validate_prompt_review(review, source, prompt, grid, _assets()).ok


def test_review_suggestion_issue_id_wrong_type_returns_report_not_exception():
    source, prompt, grid = _artifacts()
    review = _review("NEEDS_PANEL_REDRAW")
    review["suggestions"][0]["issue_id"] = []
    assert not validate_prompt_review(review, source, prompt, grid, _assets()).ok


@pytest.mark.parametrize("field, value", [
    ("estimated_result_position", "bad"), ("longest_no_progress_seconds", math.inf),
    ("upstream_owner", "video"), ("status", "REVISE"),
])
def test_review_scalar_mutations_each_start_from_clean_fixture(field, value):
    source, prompt, grid = _artifacts()
    review = _review("NEEDS_PANEL_REDRAW")
    review[field] = value
    assert not validate_prompt_review(review, source, prompt, grid, _assets()).ok


def test_review_rejects_duplicate_or_unbound_issues_and_suggestions():
    source, prompt, grid = _artifacts()
    review = _review("NEEDS_PANEL_REDRAW")
    duplicate_issue = deepcopy(review)
    duplicate_issue["issues"].append(deepcopy(duplicate_issue["issues"][0]))
    assert not validate_prompt_review(duplicate_issue, source, prompt, grid, _assets()).ok
    duplicate_suggestion = deepcopy(review)
    duplicate_suggestion["suggestions"].append(deepcopy(duplicate_suggestion["suggestions"][0]))
    assert not validate_prompt_review(duplicate_suggestion, source, prompt, grid, _assets()).ok
    unbound = deepcopy(review)
    unbound["suggestions"][0]["issue_id"] = "missing-issue"
    assert not validate_prompt_review(unbound, source, prompt, grid, _assets()).ok


def test_review_pass_still_requires_evidence_and_exact_hashes():
    source, prompt, grid = _artifacts()
    assert validate_prompt_review(_review(), source, prompt, grid, _assets()).ok
    invalid = _review()
    invalid["grid_sha256"] = "stale"
    assert not validate_prompt_review(invalid, source, prompt, grid, _assets()).ok
