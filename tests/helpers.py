from __future__ import annotations

import json
import subprocess
import sys
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from pathlib import Path

if TYPE_CHECKING:
    from ai_manga_workflow.kernel.models import SegmentManifest
    from ai_manga_workflow.kernel.store import ProjectStore


@dataclass(frozen=True)
class WorkflowFixture:
    root: Path
    episode_root: Path
    store: "ProjectStore"
    manifest: dict
    segment: "SegmentManifest | None"
    asset_hashes: set[str]


def write_valid_png_fixture(path: Path) -> Path:
    """Write a real, minimal 1×1 PNG suitable for FFmpeg integration tests."""
    path.parent.mkdir(parents=True, exist_ok=True)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    payload = b"\x89PNG\r\n\x1a\n" + chunk(
        b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    )
    color_seed = zlib.crc32(path.name.encode("utf-8"))
    rgb = bytes(
        (
            (color_seed >> 16) & 0xFF,
            (color_seed >> 8) & 0xFF,
            color_seed & 0xFF,
        )
    )
    path.write_bytes(
        payload
        + chunk(b"IDAT", zlib.compress(b"\x00" + rgb))
        + chunk(b"IEND", b"")
    )
    return path


def make_av_clip(path: Path, duration: float = 1.0, color: str = "red") -> Path:
    """Create test-only native audio/video media with local FFmpeg."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            f"color=c={color}:s=160x284:r=24:d={duration}",
            "-f", "lavfi", "-i",
            f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def make_segment_av_clip(
    project: Path | WorkflowFixture,
    segment_id: str,
    path: Path,
    color: str = "red",
) -> Path:
    """Create media at the event-backed segment target duration."""
    from ai_manga_workflow.kernel.store import ProjectStore

    root = project.root if isinstance(project, WorkflowFixture) else Path(project)
    duration = ProjectStore(root).snapshot()["segments"][segment_id][
        "target_duration_seconds"
    ]
    return make_av_clip(path, duration=float(duration), color=color)


def make_episode_av_clip(
    project: Path | WorkflowFixture,
    episode_id: str,
    path: Path,
    color: str = "red",
) -> Path:
    """Create media at the event-backed episode target duration."""
    from ai_manga_workflow.kernel.store import ProjectStore

    root = project.root if isinstance(project, WorkflowFixture) else Path(project)
    duration = ProjectStore(root).snapshot()["episodes"][episode_id][
        "target_duration_seconds"
    ]
    return make_av_clip(path, duration=float(duration), color=color)


def make_silent_clip(path: Path, duration: float = 1.0) -> Path:
    """Create test-only video media without an audio stream."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            f"color=c=black:s=160x284:r=24:d={duration}",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def segment_plan(episode_id: str = "ep001") -> dict:
    return {
        "episode_id": episode_id,
        "segments": [
            {
                "segment_id": "seg-001",
                "order": 1,
                "target_duration_seconds": 15,
                "panel_count": 2,
                "story_beats": ["enter", "look"],
                "rhythm_plan": [
                    {"duration_seconds": 7.5, "narrative_function": "建立可见状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
                    {"duration_seconds": 7.5, "narrative_function": "完成状态变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
                ],
                "dialogue_intent": "警惕",
                "visual_continuity": "雨夜",
                "entry_state": "street",
                "exit_state": "alley",
                "character_asset_ids": ["hero"],
                "location_asset_ids": ["street"],
                "prop_asset_ids": [],
            }
        ],
    }


def segment_review_json() -> dict:
    return {
        "status": "PASS", "estimated_result_position": 0.8,
        "longest_no_progress_seconds": 1.0,
        "last_effective_change_before_end": 0.5,
        "repeated_motion_risk": False,
        "audio_visual_causality": "脚步声对应落脚画面",
        "upstream_owner": "segment_plan", "issues": [], "suggestions": [],
        "dialogue_estimates": [],
    }


def storyboard_review_json() -> dict:
    return {
        "status": "PASS", "estimated_result_position": 1.0,
        "longest_no_progress_seconds": 0.0,
        "last_effective_change_before_end": 0.0,
        "repeated_motion_risk": False, "audio_visual_causality": "PASS",
        "upstream_owner": "storyboard", "issues": [], "suggestions": [],
    }


def temporal_progress_state(
    *,
    movement_continues: bool = False,
    changed: tuple[str, ...] = (),
) -> dict[str, bool]:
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


def sequential_storyboard(
    segment, image_paths: list[str], asset_hashes: set[str]
) -> dict:
    elapsed = 0.0
    panels = []
    for index in range(1, segment.panel_count + 1):
        rhythm = segment.rhythm_plan[index - 1]
        duration = float(rhythm["duration_seconds"])
        end = elapsed + duration
        phase = rhythm["result_target_phase"]
        ratio = {"middle": 0.5, "late": 0.75, "end": 1.0}[phase]
        result_end = elapsed + round(duration * ratio * 2) / 2
        result_end = min(end, max(elapsed + 0.5, result_end))
        points = []
        if result_end > elapsed:
            points.append({"information_point_id": f"p{index}-result", "phase": "result", "start_seconds": elapsed, "end_seconds": result_end, "visible_change": "角色完成可见状态变化", "causal_link": "前一状态引出结果", "audio_visual_link": "落脚动作带来脚步声", "progress_state": temporal_progress_state(changed=("object_state",))})
        if result_end < end:
            points.append({"information_point_id": f"p{index}-exit", "phase": "exit", "start_seconds": result_end, "end_seconds": end, "visible_change": "角色进入下一可见状态", "causal_link": "结果延续到下一状态", "audio_visual_link": "衣物移动对应可见转身", "progress_state": temporal_progress_state(changed=("posture",))})
        panels.append(
            {
                "panel_id": f"panel-{index:03d}",
                "sequence_index": index,
                "story_beat": segment.story_beats[index - 1],
                "composition": "medium",
                "character_positions": "center",
                "action": "act",
                "expression": "focused",
                "camera_intent": "hold",
                "continuity_state": "continuous",
                "visual_asset_hashes": sorted(asset_hashes),
                "image_path": image_paths[index - 1],
                "temporal_plan": {"start_seconds": elapsed, "end_seconds": end, "information_points": points, "result_information_point_id": f"p{index}-result", "intentional_hold": None},
            }
        )
        elapsed = end
    return {
        "panels": panels
    }


@pytest.fixture
def approved_visual_project(tmp_path: Path) -> WorkflowFixture:
    from ai_manga_workflow.kernel.store import ProjectStore
    from ai_manga_workflow.services.approvals import record_approval
    from ai_manga_workflow.services.stages import prepare_stage, complete_stage

    root, review_id = project_with_script_review_artifact(tmp_path)
    store = ProjectStore(root)
    script_id = next(
        key
        for key, item in store.snapshot()["artifacts"].items()
        if item["artifact_type"] == "SCRIPT" and item["status"] == "VALIDATED"
    )
    record_approval(
        store,
        "SCRIPT_GATE",
        "episode",
        "ep001",
        "PASS",
        (script_id, review_id),
        "ok",
        "fixture-script",
        "test",
    )
    run = prepare_stage(
        ProjectStore(root), "visual", "episode", "ep001", "fixture-visual", "test"
    )
    output = root / run.data["allowed_output_root"]
    (output / "assets").mkdir(parents=True)
    write_valid_png_fixture(output / "assets" / "hero.png")
    write_valid_png_fixture(output / "assets" / "street.png")
    (output / "visual_catalog.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "asset_id": "hero",
                        "asset_type": "character",
                        "reference_name": "菲比啾比",
                        "canonical_file": "assets/hero.png",
                        "fixed_traits": ["coat"],
                        "variable_traits": ["pose"],
                        "forbidden_drift": ["hair"],
                        "applicable_segments": ["seg-001"],
                    },
                    {
                        "asset_id": "street",
                        "asset_type": "location",
                        "canonical_file": "assets/street.png",
                        "fixed_traits": ["rain"],
                        "variable_traits": ["camera"],
                        "forbidden_drift": ["day"],
                        "applicable_segments": ["seg-001"],
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    completed = complete_stage(
        ProjectStore(root),
        run.data["run_id"],
        output,
        "fixture-visual-complete",
        "test",
    )
    record_approval(
        ProjectStore(root),
        "VISUAL_GATE",
        "episode",
        "ep001",
        "PASS",
        tuple(completed.data["artifacts"]),
        "ok",
        "fixture-visual-pass",
        "test",
    )
    snapshot = ProjectStore(root).snapshot()
    hashes = {
        item["sha256"]
        for item in snapshot["artifacts"].values()
        if item["artifact_type"] == "VISUAL_ASSET"
    }
    return WorkflowFixture(
        root,
        root / "episodes" / "ep001",
        ProjectStore(root),
        snapshot["project"],
        None,
        hashes,
    )


@pytest.fixture
def approved_segment_project(
    approved_visual_project: WorkflowFixture,
) -> WorkflowFixture:
    from ai_manga_workflow.kernel.store import ProjectStore
    from ai_manga_workflow.services.approvals import record_approval
    from ai_manga_workflow.services.stages import prepare_stage, complete_stage

    root = approved_visual_project.root
    run = prepare_stage(
        ProjectStore(root),
        "segment_plan",
        "episode",
        "ep001",
        "fixture-segments",
        "test",
    )
    output = root / run.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    plan = segment_plan()
    (output / "segments.json").write_text(
        json.dumps(plan, ensure_ascii=False), encoding="utf-8"
    )
    (output / "segment_review.md").write_text("ok\n", encoding="utf-8")
    (output / "segment_review.json").write_text(
        json.dumps(segment_review_json(), ensure_ascii=False), encoding="utf-8"
    )
    completed = complete_stage(
        ProjectStore(root),
        run.data["run_id"],
        output,
        "fixture-segments-complete",
        "test",
    )
    plan_id = next(
        key
        for key, item in completed.data["artifacts"].items()
        if item["artifact_type"] == "SEGMENT_PLAN"
    )
    record_approval(
        ProjectStore(root),
        "SEGMENT_GATE",
        "episode",
        "ep001",
        "PASS",
        (plan_id,),
        "ok",
        "fixture-segments-pass",
        "test",
    )
    snapshot = ProjectStore(root).snapshot()
    from ai_manga_workflow.kernel.models import SegmentManifest

    segment = SegmentManifest(
        **{
            key: snapshot["segments"]["seg-001"][key]
            for key in SegmentManifest.__dataclass_fields__
        }
    )
    return WorkflowFixture(
        root,
        root / "episodes" / "ep001",
        ProjectStore(root),
        snapshot["project"],
        segment,
        approved_visual_project.asset_hashes,
    )


@pytest.fixture
def prechecked_storyboard_project(
    approved_segment_project: WorkflowFixture,
) -> WorkflowFixture:
    from ai_manga_workflow.kernel.store import ProjectStore
    from ai_manga_workflow.services.approvals import record_approval
    from ai_manga_workflow.services.stages import prepare_stage, complete_stage

    root, segment = approved_segment_project.root, approved_segment_project.segment
    run = prepare_stage(
        ProjectStore(root), "storyboard", "segment", "seg-001", "fixture-board", "test"
    )
    output = root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    write_valid_png_fixture(output / "panels" / "panel_001.png")
    write_valid_png_fixture(output / "panels" / "panel_002.png")
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(
                    segment,
                    ["panels/panel_001.png", "panels/panel_002.png"],
                    approved_segment_project.asset_hashes,
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    completed = complete_stage(
        ProjectStore(root), run.data["run_id"], output, "fixture-board-complete", "test"
    )
    board_id = next(
        key
        for key, item in completed.data["artifacts"].items()
        if item["artifact_type"] == "STORYBOARD"
    )
    grid_id = next(
        key for key, item in completed.data["artifacts"].items()
        if item["artifact_type"] == "STORYBOARD_GRID"
    )
    review = prepare_stage(
        ProjectStore(root),
        "storyboard_review",
        "segment",
        "seg-001",
        "fixture-review",
        "test",
    )
    review_root = root / review.data["allowed_output_root"]
    review_root.mkdir(parents=True, exist_ok=True)
    (review_root / "storyboard_review.md").write_text("ok\n", encoding="utf-8")
    (review_root / "storyboard_review.json").write_text(json.dumps(storyboard_review_json()), encoding="utf-8")
    reviewed = complete_stage(
        ProjectStore(root),
        review.data["run_id"],
        review_root,
        "fixture-review-complete",
        "test",
    )
    review_id = next(
        key
        for key, item in reviewed.data["artifacts"].items()
        if item["artifact_type"] == "STORYBOARD_REVIEW"
        and item["relative_path"].endswith(".md")
    )
    review_json_id = next(
        key for key, item in reviewed.data["artifacts"].items()
        if item["artifact_type"] == "STORYBOARD_REVIEW"
        and item["relative_path"].endswith(".json")
    )
    snapshot = ProjectStore(root).snapshot()
    storyboard = snapshot["artifacts"][board_id]
    panels = json.loads((root / storyboard["relative_path"]).read_text(encoding="utf-8"))["panels"]
    character = next(
        item for item in snapshot["artifacts"].values()
        if item["artifact_type"] == "VISUAL_ASSET"
        and item["media_metadata"].get("asset_type") == "character"
    )
    prompt_duration = segment.target_duration_seconds
    prompt_source = {
        "schema_version": "3.0", "segment_id": "seg-001", "duration_seconds": prompt_duration,
        "scene": "雨夜街头",
        "atmosphere_and_quality": {"style_core": "写实背景与二维角色融合", "visual_tone": "自然夜景光与真实景深", "color_and_lighting": "低饱和冷色调，暗部保留细节"},
        "characters": [{
            "name": character["media_metadata"]["reference_name"],
            "visual_asset_id": character["artifact_id"],
            "fixed_traits": character["media_metadata"]["fixed_traits"],
        }],
        "shots": [
            {"shot_number": index, "panel_id": panel["panel_id"], "start_seconds": panel["temporal_plan"]["start_seconds"], "end_seconds": panel["temporal_plan"]["end_seconds"], "shot_size": "中景" if index == 1 else "近景", "composition": "角色从画面左侧进入" if index == 1 else "角色回头，背景保持雨夜街道", "camera": "固定机位" if index == 1 else "轻微推近", "beats": [{"kind": "action", "character": character["media_metadata"]["reference_name"], "description": "走入画面" if index == 1 else "回头观察", "information_point_ids": [point["information_point_id"] for point in panel["temporal_plan"]["information_points"]]}]}
            for index, panel in enumerate(panels, 1)
        ],
    }
    from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt
    prompt_run = prepare_stage(ProjectStore(root), "seedance_prompt", "segment", "seg-001", "fixture-seedance-prompt", "test")
    prompt_root = root / prompt_run.data["allowed_output_root"]
    prompt_root.mkdir(parents=True, exist_ok=True)
    (prompt_root / "prompt_source.json").write_text(json.dumps(prompt_source, ensure_ascii=False), encoding="utf-8")
    (prompt_root / "Seedance提示词.txt").write_bytes(compile_seedance_prompt(prompt_source).encode("utf-8"))
    prompt_result = complete_stage(ProjectStore(root), prompt_run.data["run_id"], prompt_root, "fixture-seedance-prompt-complete", "test")
    prompt_id = next(key for key, item in prompt_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT")
    prompt_source_id = next(key for key, item in prompt_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT_SOURCE")
    prompt_artifact = prompt_result.data["artifacts"][prompt_id]
    review_run = prepare_stage(ProjectStore(root), "seedance_review", "segment", "seg-001", "fixture-seedance-review", "test")
    review_root = root / review_run.data["allowed_output_root"]
    review_root.mkdir(parents=True, exist_ok=True)
    (review_root / "prompt_review.json").write_text(json.dumps({
        "status": "PASS", "prompt_artifact_id": prompt_id, "prompt_sha256": prompt_artifact["sha256"],
        "grid_artifact_id": grid_id, "grid_sha256": completed.data["artifacts"][grid_id]["sha256"],
        "character_hashes": {character["artifact_id"]: character["sha256"]},
        "shot_mappings": prompt_result.data["artifacts"][prompt_source_id]["media_metadata"]["shot_bindings"],
        "estimated_result_position": 0.8, "longest_no_progress_seconds": 0.5,
        "last_effective_change_before_end": 0.5, "repeated_motion_risk": False,
        "audio_visual_causality": "动作与声音有可见因果", "upstream_owner": "seedance_prompt",
        "issues": [], "suggestions": [],
    }, ensure_ascii=False), encoding="utf-8")
    review_result = complete_stage(ProjectStore(root), review_run.data["run_id"], review_root, "fixture-seedance-review-complete", "test")
    prompt_review_id = next(key for key, item in review_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT_REVIEW")
    record_approval(
        ProjectStore(root),
        "STORYBOARD_GATE",
        "segment",
        "seg-001",
        "PASS",
        (board_id, grid_id, review_id, review_json_id, prompt_id, prompt_review_id, character["artifact_id"]),
        "ok",
        "fixture-board-pass",
        "test",
    )
    return WorkflowFixture(
        root,
        root / "episodes" / "ep001",
        ProjectStore(root),
        ProjectStore(root).snapshot()["project"],
        segment,
        approved_segment_project.asset_hashes,
    )


@pytest.fixture
def prechecked_video_project(
    prechecked_storyboard_project: WorkflowFixture,
) -> WorkflowFixture:
    """A segment with a deterministic, current Seedance task and no raw clip."""
    from ai_manga_workflow.kernel.store import ProjectStore

    result = run_cli(
        "seedance-pack-build",
        "--project",
        str(prechecked_storyboard_project.root),
        "--segment-id",
        "seg-001",
        "--command-id",
        "fixture-seedance-pack",
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return WorkflowFixture(
        prechecked_storyboard_project.root,
        prechecked_storyboard_project.episode_root,
        ProjectStore(prechecked_storyboard_project.root),
        ProjectStore(prechecked_storyboard_project.root).snapshot()["project"],
        prechecked_storyboard_project.segment,
        prechecked_storyboard_project.asset_hashes,
    )


@pytest.fixture
def two_segment_project(approved_visual_project: WorkflowFixture) -> WorkflowFixture:
    """Build two prechecked segments through the public Task 3 services."""
    from ai_manga_workflow.kernel.models import SegmentManifest
    from ai_manga_workflow.kernel.store import ProjectStore
    from ai_manga_workflow.services.approvals import record_approval
    from ai_manga_workflow.services.seedance import build_seedance_package
    from ai_manga_workflow.services.stages import complete_stage, prepare_stage

    root = approved_visual_project.root
    visual_snapshot = ProjectStore(root).snapshot()
    current_catalog = next(
        artifact
        for artifact in visual_snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_CATALOG"
        and artifact["status"] == "VALIDATED"
    )
    catalog_data = json.loads(
        (root / current_catalog["relative_path"]).read_text(encoding="utf-8")
    )
    visual_run = prepare_stage(
        ProjectStore(root), "visual", "episode", "ep001",
        "fixture-two-segments-visual", "test",
    )
    visual_root = root / visual_run.data["allowed_output_root"]
    (visual_root / "assets").mkdir(parents=True)
    revised_assets = []
    current_by_logical = {
        artifact["media_metadata"]["asset_id"]: artifact
        for artifact in visual_snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
    }
    for item in catalog_data["assets"]:
        relative = f"assets/{item['asset_id']}.png"
        (visual_root / relative).write_bytes(
            (root / current_by_logical[item["asset_id"]]["relative_path"])
            .read_bytes()
        )
        revised_assets.append(
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key
                    not in {
                        "artifact_id",
                        "sha256",
                        "source_file",
                    }
                },
                "canonical_file": relative,
            }
        )
    write_valid_png_fixture(visual_root / "assets" / "sidekick.png")
    revised_assets.append(
        {
            "asset_id": "sidekick",
            "asset_type": "character",
            "reference_name": "伙伴",
            "canonical_file": "assets/sidekick.png",
            "fixed_traits": ["scarf"],
            "variable_traits": ["pose"],
            "forbidden_drift": ["eyes"],
            "applicable_segments": ["seg-002"],
        }
    )
    (visual_root / "visual_catalog.json").write_text(
        json.dumps({"assets": revised_assets}, ensure_ascii=False),
        encoding="utf-8",
    )
    complete_stage(
        ProjectStore(root), visual_run.data["run_id"], visual_root,
        "fixture-two-segments-visual-complete", "test",
    )
    visual_snapshot = ProjectStore(root).snapshot()
    current_visual_ids = tuple(
        artifact["artifact_id"]
        for artifact in visual_snapshot["artifacts"].values()
        if artifact["artifact_type"] in {"VISUAL_CATALOG", "VISUAL_ASSET"}
        and artifact["status"] == "VALIDATED"
    )
    record_approval(
        ProjectStore(root), "VISUAL_GATE", "episode", "ep001", "PASS",
        current_visual_ids, "ok", "fixture-two-segments-visual-pass", "test",
    )
    plan = segment_plan()
    plan["segments"][0]["target_duration_seconds"] = 4
    plan["segments"][0]["rhythm_plan"] = [
        {"duration_seconds": 2.0, "narrative_function": "建立可见状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": 2.0, "narrative_function": "完成状态变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ]
    second = {
        **plan["segments"][0],
        "segment_id": "seg-002",
        "order": 2,
        "story_beats": ["follow", "stop"],
        "entry_state": "alley",
        "exit_state": "door",
        "character_asset_ids": ["sidekick"],
    }
    second["target_duration_seconds"] = 11
    second["rhythm_plan"] = [
        {"duration_seconds": 5.5, "narrative_function": "建立可见状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": 5.5, "narrative_function": "完成状态变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ]
    plan["segments"].append(second)
    segment_run = prepare_stage(
        ProjectStore(root),
        "segment_plan",
        "episode",
        "ep001",
        "fixture-two-segments",
        "test",
    )
    segment_root = root / segment_run.data["allowed_output_root"]
    segment_root.mkdir(parents=True, exist_ok=True)
    (segment_root / "segments.json").write_text(
        json.dumps(plan, ensure_ascii=False),
        encoding="utf-8",
    )
    (segment_root / "segment_review.md").write_text("ok\n", encoding="utf-8")
    (segment_root / "segment_review.json").write_text(
        json.dumps(segment_review_json(), ensure_ascii=False), encoding="utf-8"
    )
    segment_result = complete_stage(
        ProjectStore(root),
        segment_run.data["run_id"],
        segment_root,
        "fixture-two-segments-complete",
        "test",
    )
    plan_id = next(
        artifact_id
        for artifact_id, artifact in segment_result.data["artifacts"].items()
        if artifact["artifact_type"] == "SEGMENT_PLAN"
    )
    record_approval(
        ProjectStore(root),
        "SEGMENT_GATE",
        "episode",
        "ep001",
        "PASS",
        (plan_id,),
        "ok",
        "fixture-two-segments-pass",
        "test",
    )
    for segment_id in ("seg-001", "seg-002"):
        snapshot = ProjectStore(root).snapshot()
        segment = SegmentManifest(
            **{
                key: snapshot["segments"][segment_id][key]
                for key in SegmentManifest.__dataclass_fields__
            }
        )
        board_run = prepare_stage(
            ProjectStore(root),
            "storyboard",
            "segment",
            segment_id,
            f"fixture-{segment_id}-board",
            "test",
        )
        board_root = root / board_run.data["allowed_output_root"]
        (board_root / "panels").mkdir(parents=True, exist_ok=True)
        panel_paths = []
        for index in range(1, segment.panel_count + 1):
            relative = f"panels/panel_{index:03d}.png"
            write_valid_png_fixture(board_root / relative)
            panel_paths.append(relative)
        (board_root / "storyboard.json").write_text(
            json.dumps(
                {
                    "segment_id": segment_id,
                    **sequential_storyboard(
                        segment,
                        panel_paths,
                        {
                            artifact["sha256"]
                            for artifact in snapshot["artifacts"].values()
                            if artifact["artifact_type"] == "VISUAL_ASSET"
                            and artifact["status"] == "VALIDATED"
                            and artifact["media_metadata"]["asset_id"]
                            in {
                                *snapshot["segments"][segment_id][
                                    "character_asset_ids"
                                ],
                                *snapshot["segments"][segment_id][
                                    "location_asset_ids"
                                ],
                                *snapshot["segments"][segment_id][
                                    "prop_asset_ids"
                                ],
                            }
                        },
                    ),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        board_result = complete_stage(
            ProjectStore(root),
            board_run.data["run_id"],
            board_root,
            f"fixture-{segment_id}-board-complete",
            "test",
        )
        board_id = next(
            artifact_id
            for artifact_id, artifact in board_result.data["artifacts"].items()
            if artifact["artifact_type"] == "STORYBOARD"
        )
        grid_id = next(
            artifact_id for artifact_id, artifact in board_result.data["artifacts"].items()
            if artifact["artifact_type"] == "STORYBOARD_GRID"
        )
        review_run = prepare_stage(
            ProjectStore(root),
            "storyboard_review",
            "segment",
            segment_id,
            f"fixture-{segment_id}-storyboard-review",
            "test",
        )
        review_root = root / review_run.data["allowed_output_root"]
        review_root.mkdir(parents=True, exist_ok=True)
        (review_root / "storyboard_review.md").write_text(
            "ok\n",
            encoding="utf-8",
        )
        (review_root / "storyboard_review.json").write_text(json.dumps(storyboard_review_json()), encoding="utf-8")
        review_result = complete_stage(
            ProjectStore(root),
            review_run.data["run_id"],
            review_root,
            f"fixture-{segment_id}-storyboard-review-complete",
            "test",
        )
        review_id = next(
            artifact_id
            for artifact_id, artifact in review_result.data["artifacts"].items()
            if artifact["artifact_type"] == "STORYBOARD_REVIEW"
            and artifact["relative_path"].endswith(".md")
        )
        review_json_id = next(
            artifact_id
            for artifact_id, artifact in review_result.data["artifacts"].items()
            if artifact["artifact_type"] == "STORYBOARD_REVIEW"
            and artifact["relative_path"].endswith(".json")
        )
        snapshot = ProjectStore(root).snapshot()
        storyboard = snapshot["artifacts"][board_id]
        panels = json.loads((root / storyboard["relative_path"]).read_text(encoding="utf-8"))["panels"]
        character_logical_id = snapshot["segments"][segment_id][
            "character_asset_ids"
        ][0]
        character = next(
            item
            for item in snapshot["artifacts"].values()
            if item["artifact_type"] == "VISUAL_ASSET"
            and item["status"] == "VALIDATED"
            and item["media_metadata"].get("asset_type") == "character"
            and item["media_metadata"].get("asset_id")
            == character_logical_id
        )
        prompt_duration = segment.target_duration_seconds
        source = {"schema_version": "3.0", "segment_id": segment_id, "duration_seconds": prompt_duration, "scene": "雨夜街头", "atmosphere_and_quality": {"style_core": "写实背景与二维角色融合", "visual_tone": "自然夜景光与真实景深", "color_and_lighting": "低饱和冷色调，暗部保留细节"}, "characters": [{"name": character["media_metadata"]["reference_name"], "visual_asset_id": character["artifact_id"], "fixed_traits": character["media_metadata"]["fixed_traits"]}], "shots": [{"shot_number": index, "panel_id": panel["panel_id"], "start_seconds": panel["temporal_plan"]["start_seconds"], "end_seconds": panel["temporal_plan"]["end_seconds"], "shot_size": "中景" if index == 1 else "近景", "composition": "角色从画面左侧进入" if index == 1 else "角色回头，背景保持雨夜街道", "camera": "固定机位" if index == 1 else "轻微推近", "beats": [{"kind": "action", "character": character["media_metadata"]["reference_name"], "description": "走入画面" if index == 1 else "回头观察", "information_point_ids": [point["information_point_id"] for point in panel["temporal_plan"]["information_points"]]}]} for index, panel in enumerate(panels, 1)]}
        from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt
        prompt_run = prepare_stage(ProjectStore(root), "seedance_prompt", "segment", segment_id, f"fixture-{segment_id}-seedance-prompt", "test")
        prompt_root = root / prompt_run.data["allowed_output_root"]
        prompt_root.mkdir(parents=True, exist_ok=True)
        (prompt_root / "prompt_source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
        (prompt_root / "Seedance提示词.txt").write_bytes(compile_seedance_prompt(source).encode("utf-8"))
        prompt_result = complete_stage(ProjectStore(root), prompt_run.data["run_id"], prompt_root, f"fixture-{segment_id}-seedance-prompt-complete", "test")
        prompt_id = next(key for key, item in prompt_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT")
        prompt_source_id = next(key for key, item in prompt_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT_SOURCE")
        review_run = prepare_stage(ProjectStore(root), "seedance_review", "segment", segment_id, f"fixture-{segment_id}-seedance-review", "test")
        review_root = root / review_run.data["allowed_output_root"]
        review_root.mkdir(parents=True, exist_ok=True)
        (review_root / "prompt_review.json").write_text(json.dumps({"status": "PASS", "prompt_artifact_id": prompt_id, "prompt_sha256": prompt_result.data["artifacts"][prompt_id]["sha256"], "grid_artifact_id": grid_id, "grid_sha256": board_result.data["artifacts"][grid_id]["sha256"], "character_hashes": {character["artifact_id"]: character["sha256"]}, "shot_mappings": prompt_result.data["artifacts"][prompt_source_id]["media_metadata"]["shot_bindings"], "estimated_result_position": 0.8, "longest_no_progress_seconds": 0.5, "last_effective_change_before_end": 0.5, "repeated_motion_risk": False, "audio_visual_causality": "动作与声音有可见因果", "upstream_owner": "seedance_prompt", "issues": [], "suggestions": []}, ensure_ascii=False), encoding="utf-8")
        prompt_review_result = complete_stage(ProjectStore(root), review_run.data["run_id"], review_root, f"fixture-{segment_id}-seedance-review-complete", "test")
        prompt_review_id = next(key for key, item in prompt_review_result.data["artifacts"].items() if item["artifact_type"] == "SEEDANCE_PROMPT_REVIEW")
        record_approval(
            ProjectStore(root),
            "STORYBOARD_GATE",
            "segment",
            segment_id,
            "PASS",
            (board_id, grid_id, review_id, review_json_id, prompt_id, prompt_review_id, character["artifact_id"]),
            "ok",
            f"fixture-{segment_id}-storyboard-pass",
            "test",
        )
        build_seedance_package(
            ProjectStore(root),
            segment_id,
            f"fixture-{segment_id}-seedance",
            "test",
        )
    snapshot = ProjectStore(root).snapshot()
    first = SegmentManifest(
        **{
            key: snapshot["segments"]["seg-001"][key]
            for key in SegmentManifest.__dataclass_fields__
        }
    )
    return WorkflowFixture(
        root,
        root / "episodes" / "ep001",
        ProjectStore(root),
        snapshot["project"],
        first,
        approved_visual_project.asset_hashes,
    )


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ai_manga_workflow.cli", *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def json_stdout(result: subprocess.CompletedProcess[str]) -> dict:
    assert result.stdout.strip(), result.stderr
    return json.loads(result.stdout)


def init_project(tmp_path: Path, name: str = "p") -> Path:
    root = tmp_path / "projects"
    result = run_cli(
        "project-init",
        "--root",
        str(root),
        "--name",
        name,
        "--title",
        "测试项目",
        "--command-id",
        f"init-{name}",
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return root / name


def initialized_episode(tmp_path: Path) -> Path:
    project = init_project(tmp_path)
    result = run_cli(
        "episode-init",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--title",
        "第一集",
        "--duration",
        "15",
        "--command-id",
        "episode-1",
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return project


def write_approved_brief_sources(tmp_path: Path) -> tuple[Path, Path]:
    markdown = tmp_path / "brief.md"
    data = tmp_path / "brief.json"
    markdown.write_text(
        "# 第一集\n\n雨夜的清道夫接到一份危险委托。\n", encoding="utf-8"
    )
    data.write_text(
        json.dumps(
            {
                "logline": "雨夜的清道夫接到一份危险委托。",
                "audience": "悬疑短剧观众",
                "genre": "悬疑",
                "visual_style": "黑白漫画",
                "aspect_ratio": "9:16",
                "target_duration_seconds": 15,
                "prohibitions": ["不使用字幕"],
                "open_questions": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return markdown, data


def _approve_project_brief(project: Path, md: Path, data: Path) -> None:
    created = run_cli(
        "brief-create",
        "--project",
        str(project),
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--markdown",
        str(md),
        "--data",
        str(data),
        "--command-id",
        "brief-1",
        "--json",
    )
    assert created.returncode == 0, created.stderr
    args = [
        "approve",
        "--project",
        str(project),
        "--gate",
        "PROJECT_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--decision",
        "PASS",
        "--note",
        "可执行",
        "--command-id",
        "brief-gate",
        "--json",
    ]
    for artifact_id in json_stdout(created)["artifact_ids"]:
        args.extend(["--artifact-id", artifact_id])
    result = run_cli(*args)
    assert result.returncode == 0, result.stderr


def prepared_writer_stage(tmp_path: Path) -> tuple[Path, str, Path]:
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    _approve_project_brief(project, md, data)
    prepared = run_cli(
        "stage-prepare",
        "--project",
        str(project),
        "--stage",
        "writer",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--command-id",
        "writer-prepare",
        "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    body = json_stdout(prepared)
    return project, body["run_id"], project / body["task_packet_path"]


def mutate_registered_brief(project: Path) -> None:
    from ai_manga_workflow.kernel.store import ProjectStore

    artifact = next(
        value
        for value in ProjectStore(project).snapshot()["artifacts"].values()
        if value["artifact_type"] == "EPISODE_BRIEF"
    )
    path = project / artifact["relative_path"]
    path.write_text(
        path.read_text(encoding="utf-8") + "\n已在包外修改。\n", encoding="utf-8"
    )


def project_with_script_review_artifact(tmp_path: Path) -> tuple[Path, str]:
    project, run_id, packet = prepared_writer_stage(tmp_path)
    packet_data = json.loads(packet.read_text(encoding="utf-8"))
    root = project / packet_data["allowed_output_root"]
    root.mkdir(parents=True, exist_ok=True)
    (root / "episode_script.md").write_text("# 剧本\n", encoding="utf-8")
    (root / "script.json").write_text("{}\n", encoding="utf-8")
    completed = run_cli(
        "stage-complete",
        "--project",
        str(project),
        "--run-id",
        run_id,
        "--result-root",
        str(root),
        "--command-id",
        "writer-complete",
        "--json",
    )
    assert completed.returncode == 0, completed.stderr
    review = run_cli(
        "stage-prepare",
        "--project",
        str(project),
        "--stage",
        "script_review",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--command-id",
        "review-prepare",
        "--json",
    )
    assert review.returncode == 0, review.stderr
    review_body = json_stdout(review)
    review_packet = project / review_body["task_packet_path"]
    review_data = json.loads(review_packet.read_text(encoding="utf-8"))
    review_root = project / review_data["allowed_output_root"]
    review_root.mkdir(parents=True, exist_ok=True)
    (review_root / "script_review.md").write_text("# 审核\n", encoding="utf-8")
    (review_root / "verified_script.md").write_text("# 已核验剧本\n", encoding="utf-8")
    (review_root / "verified_script.json").write_text("{}\n", encoding="utf-8")
    done = run_cli(
        "stage-complete",
        "--project",
        str(project),
        "--run-id",
        review_body["run_id"],
        "--result-root",
        str(review_root),
        "--command-id",
        "review-complete",
        "--json",
    )
    assert done.returncode == 0, done.stderr
    artifact_id = next(
        artifact_id
        for artifact_id, value in json_stdout(done)["artifacts"].items()
        if value["artifact_type"] == "SCRIPT_REVIEW"
    )
    return project, artifact_id


def approve_gate(
    project: Path,
    gate: str,
    scope: str,
    scope_id: str,
    artifact_ids: Sequence[str],
    command_id: str,
) -> subprocess.CompletedProcess[str]:
    args = [
        "approve",
        "--project",
        str(project),
        "--gate",
        gate,
        "--scope",
        scope,
        "--scope-id",
        scope_id,
        "--decision",
        "PASS",
        "--note",
        "fixture approval",
        "--command-id",
        command_id,
        "--json",
    ]
    for artifact_id in artifact_ids:
        args.extend(["--artifact-id", artifact_id])
    return run_cli(*args)


def remove_projection_files(project: Path) -> None:
    for name in (
        "artifacts.json",
        "approvals.json",
        "repairs.json",
        "agent_runs.json",
        "status.json",
    ):
        (project / "registry" / name).unlink()


def _current_video_evidence(project: Path, segment_id: str) -> list[str]:
    from ai_manga_workflow.kernel.store import ProjectStore

    snapshot = ProjectStore(project).snapshot()
    raw_id = snapshot["segments"][segment_id]["active_raw_video_artifact_id"]
    return [
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and (
            artifact.get("artifact_id") == raw_id
            or artifact.get("media_metadata", {}).get("raw_video_artifact_id")
            == raw_id
        )
        and artifact.get("artifact_type")
        in {
            "RAW_VIDEO",
            "VIDEO_REVIEW",
            "VIDEO_REVIEW_FIRST_FRAME",
            "VIDEO_REVIEW_LAST_FRAME",
            "VIDEO_REVIEW_NOTES",
        }
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]


def _import_video_and_approve(
    project: Path,
    segment_id: str,
    source: Path,
    command_id: str,
) -> str:
    imported = run_cli(
        "video-import",
        "--project",
        str(project),
        "--segment",
        segment_id,
        "--source",
        str(source),
        "--command-id",
        f"{command_id}-import",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    artifact_id = json_stdout(imported)["artifact_id"]
    approved = approve_gate(
        project,
        "VIDEO_GATE",
        "segment",
        segment_id,
        _current_video_evidence(project, segment_id),
        f"{command_id}-pass",
    )
    assert approved.returncode == 0, approved.stderr
    return artifact_id


def _build_capcut_ready_project(
    workflow: WorkflowFixture,
    media_root: Path,
) -> WorkflowFixture:
    from ai_manga_workflow.kernel.store import ProjectStore

    project = workflow.root
    _import_video_and_approve(
        project,
        "seg-001",
        make_segment_av_clip(project, "seg-001", media_root / "segment-001.mp4", color="red"),
        "fixture-segment-001",
    )
    _import_video_and_approve(
        project,
        "seg-002",
        make_segment_av_clip(project, "seg-002", media_root / "segment-002.mp4", color="blue"),
        "fixture-segment-002",
    )
    rough = run_cli(
        "roughcut-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "fixture-roughcut",
        "--json",
    )
    assert rough.returncode == 0, rough.stderr
    rough_body = json_stdout(rough)
    snapshot = ProjectStore(project).snapshot()
    report_id = next(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT_REPORT"
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    approved = approve_gate(
        project,
        "ROUGH_CUT_GATE",
        "episode",
        "ep001",
        [rough_body["artifact_id"], report_id],
        "fixture-roughcut-pass",
    )
    assert approved.returncode == 0, approved.stderr
    package = run_cli(
        "capcut-package",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "fixture-capcut",
        "--json",
    )
    assert package.returncode == 0, package.stderr
    assert not list(
        (project / json_stdout(package)["package_root"]).rglob("*.srt")
    )
    return WorkflowFixture(
        project,
        workflow.episode_root,
        ProjectStore(project),
        ProjectStore(project).snapshot()["project"],
        workflow.segment,
        workflow.asset_hashes,
    )


@pytest.fixture
def capcut_ready_project(
    two_segment_project: WorkflowFixture,
    tmp_path: Path,
) -> WorkflowFixture:
    return _build_capcut_ready_project(two_segment_project, tmp_path / "media")


def execute_complete_two_segment_workflow(tmp_path: Path) -> Path:
    """Run the public workflow including one isolated segment repair."""
    from ai_manga_workflow.kernel.store import ProjectStore

    visual = approved_visual_project.__wrapped__(tmp_path)
    workflow = two_segment_project.__wrapped__(visual)
    project = workflow.root
    first_source = make_segment_av_clip(
        project,
        "seg-001",
        tmp_path / "workflow-media" / "segment-001-rejected.mp4",
        color="red",
    )
    imported = run_cli(
        "video-import",
        "--project",
        str(project),
        "--segment",
        "seg-001",
        "--source",
        str(first_source),
        "--command-id",
        "workflow-segment-001-import-rejected",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    rejected = run_cli(
        "approve",
        "--project",
        str(project),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "segment",
        "--scope-id",
        "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence(project, "seg-001")
            ),
            [],
        ),
        "--decision",
        "REJECT",
        "--note",
        "replace this segment only",
        "--command-id",
        "workflow-segment-001-reject",
        "--json",
    )
    assert rejected.returncode == 0, rejected.stderr
    second_id = _import_video_and_approve(
        project,
        "seg-002",
        make_segment_av_clip(
            project,
            "seg-002",
            tmp_path / "workflow-media" / "segment-002.mp4",
            color="blue",
        ),
        "workflow-segment-002",
    )
    snapshot = ProjectStore(project).snapshot()
    assert (
        snapshot["segments"]["seg-002"]["active_approved_video_artifact_id"]
        == second_id
    )
    repaired_source = make_segment_av_clip(
        project,
        "seg-001",
        tmp_path / "workflow-media" / "segment-001-repaired.mp4",
        color="green",
    )
    repaired = run_cli(
        "video-import",
        "--project",
        str(project),
        "--segment",
        "seg-001",
        "--source",
        str(repaired_source),
        "--command-id",
        "workflow-segment-001-reimport",
        "--json",
    )
    assert repaired.returncode == 0, repaired.stderr
    repair_id = next(
        repair["repair_id"]
        for repair in ProjectStore(project).snapshot()["repairs"].values()
        if repair["scope_id"] == "seg-001" and repair["status"] == "OPEN"
    )
    evidence = _current_video_evidence(project, "seg-001")
    repair_submission = [
        artifact_id
        for artifact_id in evidence
        if ProjectStore(project).snapshot()["artifacts"][artifact_id][
            "artifact_type"
        ]
        in {"RAW_VIDEO", "VIDEO_REVIEW"}
    ]
    submitted = run_cli(
        "repair-submit",
        "--project",
        str(project),
        "--repair-id",
        repair_id,
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in repair_submission
            ),
            [],
        ),
        "--command-id",
        "workflow-segment-001-repair-submit",
        "--json",
    )
    assert submitted.returncode == 0, submitted.stderr
    approved = approve_gate(
        project,
        "VIDEO_GATE",
        "segment",
        "seg-001",
        evidence,
        "workflow-segment-001-repair-pass",
    )
    assert approved.returncode == 0, approved.stderr
    rough = run_cli(
        "roughcut-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "workflow-roughcut",
        "--json",
    )
    assert rough.returncode == 0, rough.stderr
    rough_body = json_stdout(rough)
    report_id = next(
        artifact["artifact_id"]
        for artifact in ProjectStore(project).snapshot()["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT_REPORT"
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    approved_rough = approve_gate(
        project,
        "ROUGH_CUT_GATE",
        "episode",
        "ep001",
        [rough_body["artifact_id"], report_id],
        "workflow-roughcut-pass",
    )
    assert approved_rough.returncode == 0, approved_rough.stderr
    capcut = run_cli(
        "capcut-package",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "workflow-capcut",
        "--json",
    )
    assert capcut.returncode == 0, capcut.stderr
    final_source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "workflow-media" / "capcut-final.mp4",
        color="purple",
    )
    imported_final = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(final_source),
        "--command-id",
        "workflow-final-import",
        "--json",
    )
    assert imported_final.returncode == 0, imported_final.stderr
    final_id = json_stdout(imported_final)["artifact_id"]
    approved_final = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "workflow-final-pass",
    )
    assert approved_final.returncode == 0, approved_final.stderr
    delivered = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "workflow-delivery",
        "--json",
    )
    assert delivered.returncode == 0, delivered.stderr
    return project
