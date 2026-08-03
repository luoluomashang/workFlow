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


def _source() -> dict:
    return {
        "schema_version": "3.0",
        "segment_id": "seg-001",
        "duration_seconds": 9.0,
        "scene": "真实世界的成都大熊猫繁育研究基地竹林步道",
        "atmosphere_and_quality": {
            "style_core": "真实摄影背景与二维原画角色融合",
            "visual_tone": "自然光、真实景深与接触阴影",
            "color_and_lighting": "温暖低饱和，高光不过曝",
        },
        "characters": [{
            "name": "菲比啾比",
            "visual_asset_id": "artifact-phibee",
            "fixed_traits": [
                "约20—30厘米高的Q版2D女孩",
                "平面材质、清晰描边",
                "礼貌而自信",
            ],
        }],
        "shots": [
            {
                "shot_number": 1,
                "panel_id": "panel-001",
                "start_seconds": 0.0,
                "end_seconds": 3.0,
                "shot_size": "中景",
                "composition": "菲比啾比位于画面左侧",
                "camera": "固定机位",
                "beats": [{
                    "kind": "action",
                    "character": "菲比啾比",
                    "description": "戴着帽子礼貌地点头",
                    "information_point_ids": ["ip-001"],
                }],
            },
            {
                "shot_number": 2,
                "panel_id": "panel-002",
                "start_seconds": 3.0,
                "end_seconds": 9.0,
                "shot_size": "近景",
                "composition": "背景可见竹林",
                "camera": "轻微推近",
                "beats": [
                    {
                        "kind": "action",
                        "character": "菲比啾比",
                        "description": "右手轻触帽檐",
                        "information_point_ids": ["ip-002"],
                    },
                    {
                        "kind": "dialogue",
                        "speaker": "菲比啾比",
                        "tone": "礼貌而自信",
                        "text": "菲比啾比",
                        "information_point_ids": ["ip-003"],
                    },
                    {
                        "kind": "sound",
                        "description": "帽檐发出轻微布料摩擦声",
                        "information_point_ids": ["ip-004"],
                    },
                ],
            },
        ],
    }


def _segment() -> dict:
    return {
        "segment_id": "seg-001",
        "target_duration_seconds": 9.0,
        "panel_count": 2,
        "character_asset_ids": ["phibee"],
    }


def _storyboard() -> dict:
    def point(point_id: str, start: float, end: float) -> dict:
        return {"information_point_id": point_id, "phase": "development", "start_seconds": start, "end_seconds": end, "visible_change": "可见状态变化", "causal_link": "前一状态引发变化", "audio_visual_link": "动作带来同步声音", "progress_state": temporal_progress_state(changed=("object_state",))}
    return {"segment_id": "seg-001", "panels": [
        {"panel_id": "panel-001", "sequence_index": 1, "temporal_plan": {"start_seconds": 0.0, "end_seconds": 3.0, "information_points": [point("ip-001", 0.0, 3.0)], "result_information_point_id": "ip-001", "intentional_hold": None}},
        {"panel_id": "panel-002", "sequence_index": 2, "temporal_plan": {"start_seconds": 3.0, "end_seconds": 9.0, "information_points": [point("ip-002", 3.0, 5.0), point("ip-003", 5.0, 7.0), point("ip-004", 7.0, 9.0)], "result_information_point_id": "ip-004", "intentional_hold": None}},
    ]}


def _assets() -> list[dict]:
    return [{
        "artifact_id": "artifact-phibee",
        "artifact_type": "VISUAL_ASSET",
        "sha256": "character-hash",
        "media_metadata": {
            "asset_id": "phibee",
            "asset_type": "character",
            "reference_name": "菲比啾比",
            "fixed_traits": [
                "约20—30厘米高的Q版2D女孩",
                "平面材质、清晰描边",
                "礼貌而自信",
            ],
        },
    }]


def _review_evidence() -> dict:
    return {
        "estimated_result_position": 0.8,
        "longest_no_progress_seconds": 0.5,
        "last_effective_change_before_end": 0.5,
        "repeated_motion_risk": False,
        "audio_visual_causality": "声音与可见动作同步",
        "upstream_owner": "seedance_prompt",
        "issues": [],
        "suggestions": [],
    }


def test_compiler_emits_v3_blocks_and_preserves_action_dialogue_sound_order():
    source = _source()

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())
    prompt = compile_seedance_prompt(source)

    assert report.ok
    assert "分镜2｜00:03-00:09" in prompt
    assert "景别：近景" in prompt
    assert "构图：背景可见竹林" in prompt
    assert "运镜手法：轻微推近" in prompt
    assert "画面内容：菲比啾比戴着帽子礼貌地点头。" in prompt
    ordered = (
        "画面内容：菲比啾比右手轻触帽檐。"
        "菲比啾比以礼貌而自信的语气说“菲比啾比”。"
        "帽檐发出轻微布料摩擦声。"
    )
    assert ordered in prompt
    assert "声音：" not in prompt
    assert "镜头功能：" not in prompt
    assert "风格核心：真实摄影背景与二维原画角色融合" in prompt
    assert "视觉基调：自然光、真实景深与接触阴影" in prompt
    assert "色彩与影调：温暖低饱和，高光不过曝" in prompt
    assert "说：{" not in prompt
    assert "@图片" not in prompt
    assert "对白列表" not in prompt


def test_compiler_hardcodes_every_approved_generation_limit():
    prompt = compile_seedance_prompt(_source())

    assert "不生成背景音乐" in prompt
    assert "只生成角色对白，以及与画面动作同步的自然环境声和动作声" in prompt
    assert "保持角色约20—30厘米的体型尺度及与真实环境的空间关系" in prompt
    assert "不得生成角色复制体、双胞胎或无关人物" in prompt
    assert "字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印" in prompt
    assert "保持角色身份、比例和服装连续" in prompt
    assert "动作自然，镜头稳定，无闪烁、畸形或跳变" in prompt


def test_source_validator_requires_complete_ordered_segment_character_bindings():
    source = _source()
    segment = {
        **_segment(),
        "character_asset_ids": ["phibee", "nuonuo"],
    }
    assets = [
        *_assets(),
        {
            "artifact_id": "artifact-nuonuo",
            "artifact_type": "VISUAL_ASSET",
            "sha256": "nuonuo-hash",
            "media_metadata": {
                "asset_id": "nuonuo",
                "asset_type": "character",
                "reference_name": "糯糯",
                "fixed_traits": [
                    "青绿色长发的Q版2D女孩",
                    "温柔、安静且感性",
                ],
            },
        },
    ]
    source["characters"].append({
        "name": "糯糯",
        "visual_asset_id": "artifact-nuonuo",
        "fixed_traits": [
            "青绿色长发的Q版2D女孩",
            "温柔、安静且感性",
        ],
    })

    assert validate_prompt_source(source, segment, _storyboard(), assets).ok

    mutations = []
    omitted = deepcopy(source)
    omitted["characters"] = omitted["characters"][:1]
    mutations.append(omitted)
    duplicated = deepcopy(source)
    duplicated["characters"][1] = deepcopy(duplicated["characters"][0])
    mutations.append(duplicated)
    extra = deepcopy(source)
    extra["characters"].append({
        "name": "额外角色",
        "visual_asset_id": "artifact-extra",
        "fixed_traits": ["不应出现"],
    })
    mutations.append(extra)
    reordered = deepcopy(source)
    reordered["characters"].reverse()
    mutations.append(reordered)
    wrong_name = deepcopy(source)
    wrong_name["characters"][0]["name"] = "错误名称"
    mutations.append(wrong_name)
    wrong_artifact = deepcopy(source)
    wrong_artifact["characters"][0]["visual_asset_id"] = "artifact-nuonuo"
    mutations.append(wrong_artifact)

    for invalid in mutations:
        assert not validate_prompt_source(invalid, segment, _storyboard(), assets).ok


def test_source_validator_rejects_invalid_shot_and_dialogue_contracts():
    cases = []
    too_few = _source()
    too_few["shots"] = too_few["shots"][:1]
    cases.append(too_few)
    unordered = _source()
    unordered["shots"][1]["shot_number"] = 3
    cases.append(unordered)
    backwards = _source()
    backwards["shots"][0]["end_seconds"] = 0.0
    cases.append(backwards)
    over_duration = _source()
    over_duration["shots"][1]["end_seconds"] = 9.1
    cases.append(over_duration)
    negative_start = _source()
    negative_start["shots"][0]["start_seconds"] = -1
    cases.append(negative_start)
    fractional_start = _source()
    fractional_start["shots"][0]["start_seconds"] = 0.5
    cases.append(fractional_start)
    fractional_end = _source()
    fractional_end["shots"][0]["end_seconds"] = 1.5
    cases.append(fractional_end)
    non_finite_start = _source()
    non_finite_start["shots"][0]["start_seconds"] = math.nan
    cases.append(non_finite_start)
    non_finite_end = _source()
    non_finite_end["shots"][0]["end_seconds"] = math.inf
    cases.append(non_finite_end)
    gap = _source()
    gap["shots"][1]["start_seconds"] = 4
    cases.append(gap)
    legacy_field = _source()
    legacy_field["look_and_feel"] = "旧模板字段"
    cases.append(legacy_field)
    forbidden_shot_function = _source()
    forbidden_shot_function["shots"][0]["shot_function"] = "establish"
    cases.append(forbidden_shot_function)
    incomplete_dialogue = _source()
    del incomplete_dialogue["shots"][1]["beats"][1]["tone"]
    cases.append(incomplete_dialogue)
    braces = _source()
    braces["scene"] = "{forbidden}"
    cases.append(braces)
    image_tag = _source()
    image_tag["shots"][0]["camera"] = "参考@图片1"
    cases.append(image_tag)

    for source in cases:
        assert not validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok


def test_compiler_rejects_non_half_second_timepoints_without_rounding():
    source = _source()
    source["shots"][0]["start_seconds"] = 0.25

    assert not validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok
    with pytest.raises(ValueError, match="validated half-second"):
        compile_seedance_prompt(source)


def test_prompt_review_pass_requires_current_hashes_and_one_mapping_per_shot():
    source_artifact = {
        "artifact_id": "source",
        "sha256": "source-hash",
        "media_metadata": {
            "character_asset_ids": ["artifact-phibee"],
            "shot_bindings": [
                {"shot_number": 1, "panel_id": "panel-001"},
                {"shot_number": 2, "panel_id": "panel-002"},
            ],
        },
    }
    prompt_artifact = {"artifact_id": "prompt", "sha256": "prompt-hash"}
    grid_artifact = {"artifact_id": "grid", "sha256": "grid-hash"}
    review = {
        "status": "PASS",
        "prompt_artifact_id": "prompt",
        "prompt_sha256": "prompt-hash",
        "grid_artifact_id": "grid",
        "grid_sha256": "grid-hash",
        "character_hashes": {"artifact-phibee": "character-hash"},
        "shot_mappings": [
            {"shot_number": 1, "panel_id": "panel-001"},
            {"shot_number": 2, "panel_id": "panel-002"},
        ],
        **_review_evidence(),
    }

    assert validate_prompt_review(
        review, source_artifact, prompt_artifact, grid_artifact, _assets()
    ).ok
    stale = deepcopy(review)
    stale["grid_sha256"] = "old-grid-hash"
    assert not validate_prompt_review(
        stale, source_artifact, prompt_artifact, grid_artifact, _assets()
    ).ok


def test_prompt_review_pass_requires_source_to_bind_the_exact_current_character_order():
    source_artifact = {
        "artifact_id": "source",
        "sha256": "source-hash",
        "media_metadata": {
            "character_asset_ids": ["artifact-phibee", "artifact-nuonuo"],
            "shot_bindings": [],
        },
    }
    prompt_artifact = {"artifact_id": "prompt", "sha256": "prompt-hash"}
    grid_artifact = {"artifact_id": "grid", "sha256": "grid-hash"}
    assets = [
        *_assets(),
        {
            "artifact_id": "artifact-nuonuo",
            "artifact_type": "VISUAL_ASSET",
            "sha256": "nuonuo-hash",
            "media_metadata": {
                "asset_id": "nuonuo",
                "asset_type": "character",
                "reference_name": "糯糯",
                "fixed_traits": [
                    "青绿色长发的Q版2D女孩",
                    "温柔、安静且感性",
                ],
            },
        },
    ]
    review = {
        "status": "PASS",
        "prompt_artifact_id": "prompt",
        "prompt_sha256": "prompt-hash",
        "grid_artifact_id": "grid",
        "grid_sha256": "grid-hash",
        "character_hashes": {
            "artifact-phibee": "character-hash",
            "artifact-nuonuo": "nuonuo-hash",
        },
        "shot_mappings": [],
        **_review_evidence(),
    }

    assert validate_prompt_review(
        review, source_artifact, prompt_artifact, grid_artifact, assets
    ).ok

    for ids in (
        ["artifact-phibee"],
        ["artifact-phibee", "artifact-phibee"],
        ["artifact-phibee", "artifact-nuonuo", "artifact-extra"],
        ["artifact-nuonuo", "artifact-phibee"],
    ):
        invalid_source = deepcopy(source_artifact)
        invalid_source["media_metadata"]["character_asset_ids"] = ids
        assert not validate_prompt_review(
            review, invalid_source, prompt_artifact, grid_artifact, assets
        ).ok

    incomplete_review = deepcopy(review)
    del incomplete_review["character_hashes"]["artifact-nuonuo"]
    assert not validate_prompt_review(
        incomplete_review, source_artifact, prompt_artifact, grid_artifact, assets
    ).ok
