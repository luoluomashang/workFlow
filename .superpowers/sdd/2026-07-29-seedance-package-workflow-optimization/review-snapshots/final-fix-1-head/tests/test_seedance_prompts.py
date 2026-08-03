from __future__ import annotations

from copy import deepcopy
import math

import pytest

from ai_manga_workflow.services.seedance_prompts import (
    compile_seedance_prompt,
    validate_prompt_review,
    validate_prompt_source,
)


def _source() -> dict:
    return {
        "schema_version": "1.0",
        "segment_id": "seg-001",
        "duration_seconds": 9.0,
        "scene": "真实世界的成都大熊猫繁育研究基地竹林步道",
        "look_and_feel": "真实摄影背景，二维角色保持原画风",
        "characters": [{
            "name": "菲比啾比",
            "visual_asset_id": "artifact-phibee",
            "persistent_rule": "约20—30厘米高，戴帽时礼貌、自信、行动派",
        }],
        "shots": [
            {
                "shot_number": 1,
                "panel_id": "panel-001",
                "start_seconds": 0.0,
                "end_seconds": 3.0,
                "framing_and_composition": "中景，菲比啾比位于画面左侧",
                "camera": "固定机位",
                "beats": [{
                    "kind": "action",
                    "character": "菲比啾比",
                    "description": "戴着帽子礼貌地点头",
                }],
            },
            {
                "shot_number": 2,
                "panel_id": "panel-002",
                "start_seconds": 5.0,
                "end_seconds": 8.0,
                "framing_and_composition": "近景，背景可见竹林",
                "camera": "轻微推近",
                "beats": [{
                    "kind": "dialogue",
                    "speaker": "菲比啾比",
                    "tone": "礼貌而自信",
                    "text": "菲比啾比",
                    "synchronous_action": "右手轻触帽檐",
                }],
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
    return {"segment_id": "seg-001", "panels": [
        {"panel_id": "panel-001", "sequence_index": 1},
        {"panel_id": "panel-002", "sequence_index": 2},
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
        },
    }]


def test_compiler_accepts_non_contiguous_shots_and_embeds_dialogue_in_shot_content():
    source = _source()

    report = validate_prompt_source(source, _segment(), _storyboard(), _assets())
    prompt = compile_seedance_prompt(source)

    assert report.ok
    assert "分镜2｜00:05-00:08" in prompt
    assert "菲比啾比以礼貌而自信说：{菲比啾比}，说话时右手轻触帽檐" in prompt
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
            },
        },
    ]
    source["characters"].append({
        "name": "糯糯",
        "visual_asset_id": "artifact-nuonuo",
        "persistent_rule": "温柔、安静且感性",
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
        "persistent_rule": "不应出现",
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
    incomplete_dialogue = _source()
    del incomplete_dialogue["shots"][1]["beats"][0]["tone"]
    cases.append(incomplete_dialogue)
    braces = _source()
    braces["scene"] = "{forbidden}"
    cases.append(braces)
    image_tag = _source()
    image_tag["shots"][0]["camera"] = "参考@图片1"
    cases.append(image_tag)

    for source in cases:
        assert not validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok


def test_compiler_rejects_unvalidated_fractional_timepoints_without_truncating():
    source = _source()
    source["shots"][0]["start_seconds"] = 0.5

    assert not validate_prompt_source(source, _segment(), _storyboard(), _assets()).ok
    with pytest.raises(ValueError, match="validated whole-second"):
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
