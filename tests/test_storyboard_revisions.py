from __future__ import annotations

import json

import pytest
from PIL import Image

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256, json_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    EventDraft,
    PreparedFile,
    record_to_dict,
)
from ai_manga_workflow.kernel.projections import reduce_events
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt
from ai_manga_workflow.services.stages import (
    _ordered_segment_characters,
    complete_stage,
    prepare_stage,
)
from ai_manga_workflow.services.storyboard_revisions import (
    build_storyboard_grid,
    prepare_storyboard_redraw,
    reserve_storyboard_redraw,
)
from tests.helpers import (
    WorkflowFixture,
    approved_segment_project,
    approved_visual_project,
    prechecked_storyboard_project,
    prechecked_video_project,
    sequential_storyboard,
    two_segment_project,
    write_valid_png_fixture,
)


def test_grid_is_row_major_without_labels(tmp_path):
    colors = ("red", "green", "blue", "yellow")
    panels = []
    for index, color in enumerate(colors, 1):
        path = tmp_path / f"panel_{index:03d}.png"
        Image.new("RGB", (8, 8), color).save(path)
        panels.append(path)
    output = tmp_path / "多宫格分镜.png"

    build_storyboard_grid(panels, output)

    with Image.open(output) as grid:
        assert grid.size == (16, 16)
        assert grid.getpixel((4, 4)) == (255, 0, 0)
        assert grid.getpixel((12, 4)) == (0, 128, 0)
        assert grid.getpixel((4, 12)) == (0, 0, 255)
        assert grid.getpixel((12, 12)) == (255, 255, 0)


def test_character_resolver_rejects_foreign_project_owner() -> None:
    snapshot = {
        "project": {"project_id": "current-project"},
        "segments": {
            "seg-001": {
                "episode_id": "ep001",
                "character_asset_ids": ["hero"],
            }
        },
    }
    foreign_character = {
        "artifact_id": "foreign-project-hero",
        "artifact_type": "VISUAL_ASSET",
        "owner_type": "project",
        "owner_id": "foreign-project",
        "status": "VALIDATED",
        "media_metadata": {
            "asset_id": "hero",
            "asset_type": "character",
        },
    }

    with pytest.raises(CommandFailure) as failure:
        _ordered_segment_characters(
            snapshot,
            "seg-001",
            [foreign_character],
        )

    assert failure.value.error_code == "TASK_PACKET_STALE"


def test_character_resolver_accepts_current_project_owner() -> None:
    snapshot = {
        "project": {"project_id": "current-project"},
        "segments": {
            "seg-001": {
                "episode_id": "ep001",
                "character_asset_ids": ["hero"],
            }
        },
    }
    current_character = {
        "artifact_id": "current-project-hero",
        "artifact_type": "VISUAL_ASSET",
        "owner_type": "project",
        "owner_id": "current-project",
        "status": "VALIDATED",
        "media_metadata": {
            "asset_id": "hero",
            "asset_type": "character",
        },
    }

    assert _ordered_segment_characters(
        snapshot,
        "seg-001",
        [current_character],
    ) == [current_character]


@pytest.mark.parametrize("panel_id", ("panel-001", "panel-002"))
def test_panel_redraw_auto_budget_requires_fresh_authorization(
    approved_segment_project: WorkflowFixture,
    panel_id: str,
) -> None:
    store = ProjectStore(approved_segment_project.root)
    for index in (1, 2):
        result = reserve_storyboard_redraw(
            store, "seg-001", "panel", panel_id, "fix pose", False,
            f"panel-auto-{panel_id}-{index}", "test",
        )
        assert result.data["panel_auto_redraws_used"][panel_id] == index

    with pytest.raises(CommandFailure, match="automatic storyboard redraw limit") as exc:
        reserve_storyboard_redraw(
            ProjectStore(approved_segment_project.root), "seg-001", "panel",
            panel_id, "fix pose", False, f"panel-auto-{panel_id}-3", "test",
        )
    assert exc.value.error_code == "REDRAW_AUTHORIZATION_REQUIRED"

    reserve_storyboard_redraw(
        ProjectStore(approved_segment_project.root), "seg-001", "panel", panel_id,
        "fix pose", True, f"panel-authorized-{panel_id}-3", "test",
    )
    snapshot = ProjectStore(approved_segment_project.root).snapshot()
    segment = snapshot["segments"]["seg-001"]
    assert segment["panel_auto_redraws_used"][panel_id] == 3
    events = [
        event for event in ProjectStore(approved_segment_project.root)._read_event_dicts()
        if event["event_type"] == "STORYBOARD_REDRAW_RESERVED"
    ]
    assert events[-1]["payload"] == {
        "segment_id": "seg-001", "mode": "panel", "panel_id": panel_id,
        "automatic": False, "user_authorized": True, "reason": "fix pose",
        "full_auto_redraws_used": 0,
        "panel_auto_redraws_used": {panel_id: 3},
    }


def test_full_and_panel_redraw_budgets_are_independent(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    reserve_storyboard_redraw(ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False, "panel-1", "test")
    reserve_storyboard_redraw(ProjectStore(root), "seg-001", "full", None, "rewrite", False, "full-1", "test")
    reserve_storyboard_redraw(ProjectStore(root), "seg-001", "full", None, "rewrite", False, "full-2", "test")
    with pytest.raises(CommandFailure, match="REDRAW_AUTHORIZATION_REQUIRED"):
        reserve_storyboard_redraw(ProjectStore(root), "seg-001", "full", None, "rewrite", False, "full-3", "test")
    snapshot = ProjectStore(root).snapshot()
    assert snapshot["segments"]["seg-001"]["full_auto_redraws_used"] == 2
    assert snapshot["segments"]["seg-001"]["panel_auto_redraws_used"] == {"panel-001": 1}


def test_stale_concurrent_reservation_cannot_lose_a_budget_increment(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    first = reserve_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False,
        "concurrent-panel-1", "test",
    )
    stale_payload = dict(first.data)

    with pytest.raises(CommandFailure, match="redraw counters changed"):
        ProjectStore(root).commit(
            "concurrent-panel-2",
            "test",
            (
                EventDraft(
                    "STORYBOARD_REDRAW_RESERVED",
                    "segment",
                    "seg-001",
                    stale_payload,
                ),
            ),
        )

    assert ProjectStore(root).snapshot()["segments"]["seg-001"][
        "panel_auto_redraws_used"
    ] == {"panel-001": 1}


def test_store_rejects_duplicate_storyboard_version_and_path_even_when_bytes_match(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(
        approved_segment_project, "duplicate-version-initial"
    )
    board = next(
        item for item in initial.values() if item["artifact_type"] == "STORYBOARD"
    )
    duplicate = {
        **board,
        "artifact_id": "artifact-duplicate-storyboard-version-path",
        "producer_run_id": None,
    }

    with pytest.raises(CommandFailure, match="version or path"):
        ProjectStore(root).commit(
            "duplicate-version-path",
            "test",
            (
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    duplicate["artifact_id"],
                    {"artifact": duplicate},
                ),
            ),
        )

    current = _current_segment_artifacts(root, "STORYBOARD")
    assert [item["artifact_id"] for item in current] == [board["artifact_id"]]


def test_store_rejects_a_second_supersede_of_noncurrent_artifact(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(
        approved_segment_project, "duplicate-supersede-initial"
    )
    panel = next(
        item
        for item in initial.values()
        if item["artifact_type"] == "STORYBOARD_PANEL"
    )
    draft = EventDraft(
        "ARTIFACT_SUPERSEDED",
        "artifact",
        panel["artifact_id"],
        {"artifact_id": panel["artifact_id"]},
    )
    ProjectStore(root).commit("supersede-once", "test", (draft,))

    with pytest.raises(CommandFailure, match="no longer current"):
        ProjectStore(root).commit("supersede-twice", "test", (draft,))


def test_two_same_base_completions_have_one_winner_and_one_stale_conflict(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project, "same-base-initial"
    )
    board = _current_segment_artifacts(root, "STORYBOARD")[0]
    data = json.loads((root / board["relative_path"]).read_text(encoding="utf-8"))
    runs = [
        prepare_storyboard_redraw(
            ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False,
            f"same-base-{suffix}", "test",
        )
        for suffix in ("a", "b")
    ]
    outputs = []
    for index, run in enumerate(runs):
        output = root / run.data["allowed_output_root"]
        (output / "panels").mkdir(parents=True)
        (output / "panel_update.json").write_text(
            json.dumps({"segment_id": "seg-001", "panel": data["panels"][0]}),
            encoding="utf-8",
        )
        Image.new("RGB", (8, 8), ("cyan", "magenta")[index]).save(
            output / "panels/panel_001.png"
        )
        outputs.append(output)

    winner = complete_stage(
        ProjectStore(root), runs[0].data["run_id"], outputs[0],
        "same-base-a-complete", "test",
    )
    with pytest.raises(CommandFailure) as exc:
        complete_stage(
            ProjectStore(root), runs[1].data["run_id"], outputs[1],
            "same-base-b-complete", "test",
        )
    assert exc.value.error_code == "TASK_PACKET_STALE"
    winner_panel = next(
        item for item in winner.data["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD_PANEL"
    )
    assert [
        item["artifact_id"]
        for item in _current_segment_artifacts(root, "STORYBOARD_PANEL")
        if item["media_metadata"].get("segment_id") == "seg-001"
        and item["artifact_id"] == winner_panel["artifact_id"]
    ] == [winner_panel["artifact_id"]]


def test_redraw_commit_rechecks_all_locked_artifact_statuses_under_lock(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project, "lock-status-initial"
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False,
        "lock-status-redraw", "test",
    )
    snapshot = ProjectStore(root).snapshot()
    run = snapshot["agent_runs"][prepared.data["run_id"]]
    visual_id = next(
        artifact_id
        for artifact_id in run["locked_input_artifact_ids"].values()
        if snapshot["artifacts"][artifact_id]["artifact_type"] == "VISUAL_ASSET"
    )
    ProjectStore(root).commit(
        "lock-status-visual-supersede",
        "test",
        (
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                visual_id,
                {"artifact_id": visual_id},
            ),
        ),
    )
    completed_run = {
        **run,
        "result_status": "COMPLETED",
        "completed_at": run["started_at"],
    }

    with pytest.raises(CommandFailure, match="locked input artifact is no longer current"):
        ProjectStore(root).commit(
            "lock-status-complete",
            "test",
            (
                EventDraft(
                    "AGENT_RUN_RECORDED",
                    "agent_run",
                    run["run_id"],
                    {"agent_run": completed_run},
                ),
            ),
        )


def test_second_initial_storyboard_preparation_requires_redraw(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    segment = approved_segment_project.segment
    assert segment is not None
    run = prepare_stage(ProjectStore(root), "storyboard", "segment", "seg-001", "initial-board", "test")
    output = root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    paths = []
    for index in range(1, segment.panel_count + 1):
        relative = f"panels/panel_{index:03d}.png"
        write_valid_png_fixture(output / relative)
        paths.append(relative)
    (output / "storyboard.json").write_text(
        json.dumps({"segment_id": "seg-001", **sequential_storyboard(segment, paths, approved_segment_project.asset_hashes)}),
        encoding="utf-8",
    )
    result = complete_stage(ProjectStore(root), run.data["run_id"], output, "initial-board-complete", "test")
    grid = next(item for item in result.data["artifacts"].values() if item["artifact_type"] == "STORYBOARD_GRID")
    assert file_sha256(root / grid["relative_path"]) == grid["sha256"]

    with pytest.raises(CommandFailure, match="REDRAW_REQUIRED"):
        prepare_stage(ProjectStore(root), "storyboard", "segment", "seg-001", "second-initial-board", "test")


def test_storyboard_redraw_prepare_reserves_before_dispatch_and_emits_exact_panel_packet(
    approved_segment_project: WorkflowFixture,
) -> None:
    from ai_manga_workflow.cli import main

    root = approved_segment_project.root
    segment = approved_segment_project.segment
    assert segment is not None
    initial = prepare_stage(ProjectStore(root), "storyboard", "segment", "seg-001", "redraw-initial", "test")
    output = root / initial.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    paths = []
    for index in range(1, segment.panel_count + 1):
        relative = f"panels/panel_{index:03d}.png"
        write_valid_png_fixture(output / relative)
        paths.append(relative)
    (output / "storyboard.json").write_text(json.dumps({"segment_id": "seg-001", **sequential_storyboard(segment, paths, approved_segment_project.asset_hashes)}), encoding="utf-8")
    complete_stage(ProjectStore(root), initial.data["run_id"], output, "redraw-initial-complete", "test")
    code = main((
        "storyboard-redraw-prepare", "--project", str(root), "--segment-id", "seg-001",
        "--mode", "panel", "--panel-id", "panel-001", "--reason", "fix hand",
        "--command-id", "panel-redraw-prepare", "--actor", "test", "--json",
    ))
    assert code == 0
    events = ProjectStore(root)._read_event_dicts()
    assert events[-2]["event_type"] == "STORYBOARD_REDRAW_RESERVED"
    run = events[-1]["payload"]["agent_run"]
    packet = json.loads((root / run["task_packet_path"]).read_text(encoding="utf-8"))
    assert packet["stage"] == "storyboard_redraw"
    assert packet["redraw"]["mode"] == "panel"
    assert packet["redraw"]["panel_id"] == "panel-001"
    assert packet["required_outputs"] == ["panel_update.json", "panels/panel_001.png"]


def test_redraw_packet_freezes_visual_defect_reservation_and_unchanged_inputs(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project,
        "redraw-context-initial",
    )

    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "  fix   hand  ",
        False,
        "redraw-context",
        "test",
    )

    snapshot = ProjectStore(root).snapshot()
    run = snapshot["agent_runs"][prepared.data["run_id"]]
    packet = json.loads(
        (root / prepared.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    expected_redraw = {
        "mode": "panel",
        "panel_id": "panel-001",
        "reason": "fix hand",
        "visual_defect": "fix hand",
        "prompt_only": {
            "can_fix_current_visual_defect": False,
            "explanation": (
                "Prompt-only changes cannot alter the existing storyboard "
                "pixels described by visual_defect."
            ),
        },
        "user_authorized": False,
        "automatic": True,
        "reservation": {
            "command_id": "redraw-context-reserve",
            "attempt_number": 1,
            "resulting_counters": {
                "full_auto_redraws_used": 0,
                "panel_auto_redraws_used": {"panel-001": 1},
            },
        },
        "unchanged_panel_ids": ["panel-002"],
    }
    assert packet["redraw"] == expected_redraw
    assert run["redraw"] == expected_redraw
    locked_artifacts = [
        snapshot["artifacts"][artifact_id]
        for artifact_id in run["locked_input_artifact_ids"].values()
    ]
    locked_types = {
        artifact["artifact_type"] for artifact in locked_artifacts
    }
    assert {
        "STORYBOARD",
        "STORYBOARD_GRID",
        "STORYBOARD_PANEL",
        "VISUAL_ASSET",
    } <= locked_types
    locked_storyboard = next(
        artifact
        for artifact in locked_artifacts
        if artifact["artifact_type"] == "STORYBOARD"
    )
    locked_storyboard_data = json.loads(
        (root / locked_storyboard["relative_path"]).read_text(
            encoding="utf-8"
        )
    )
    unchanged_artifact_id = next(
        panel["image_artifact_id"]
        for panel in locked_storyboard_data["panels"]
        if panel["panel_id"] == "panel-002"
    )
    assert unchanged_artifact_id in run[
        "locked_input_artifact_ids"
    ].values()
    rebuilt = ProjectStore(root).rebuild()
    assert rebuilt["agent_runs"][prepared.data["run_id"]][
        "redraw"
    ] == expected_redraw


@pytest.mark.parametrize(
    ("reason", "user_authorized"),
    (
        ("different defect", False),
        ("fix hand", True),
    ),
)
def test_redraw_prepare_replay_rejects_changed_request_without_consuming_budget(
    approved_segment_project: WorkflowFixture,
    reason: str,
    user_authorized: bool,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project,
        "strict-redraw-replay-initial",
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "fix hand",
        False,
        "strict-redraw-replay",
        "test",
    )
    before_events = ProjectStore(root)._read_event_dicts()
    before_counters = {
        key: ProjectStore(root).snapshot()["segments"]["seg-001"][key]
        for key in (
            "full_auto_redraws_used",
            "panel_auto_redraws_used",
        )
    }
    registry_paths = [
        root / "registry" / filename
        for filename in (
            "artifacts.json",
            "approvals.json",
            "repairs.json",
            "agent_runs.json",
            "status.json",
        )
    ]
    before_registries = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in registry_paths
    }

    with pytest.raises(CommandFailure) as failure:
        prepare_storyboard_redraw(
            ProjectStore(root),
            "seg-001",
            "panel",
            "panel-001",
            reason,
            user_authorized,
            "strict-redraw-replay",
            "test",
        )

    assert failure.value.error_code == "CONFLICT"
    assert ProjectStore(root)._read_event_dicts() == before_events
    assert {
        key: ProjectStore(root).snapshot()["segments"]["seg-001"][key]
        for key in before_counters
    } == before_counters
    assert (root / prepared.data["task_packet_path"]).is_file()
    assert {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in registry_paths
    } == before_registries


def test_identical_redraw_prepare_replay_returns_packet_without_rewrite(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project,
        "identical-redraw-replay-initial",
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "fix hand",
        False,
        "identical-redraw-replay",
        "test",
    )
    packet_path = root / prepared.data["task_packet_path"]
    before_packet = packet_path.read_bytes()
    before_mtime = packet_path.stat().st_mtime_ns
    before_events = ProjectStore(root)._read_event_dicts()
    before_counters = dict(
        ProjectStore(root).snapshot()["segments"]["seg-001"]
        ["panel_auto_redraws_used"]
    )
    registry_paths = [
        root / "registry" / filename
        for filename in (
            "artifacts.json",
            "approvals.json",
            "repairs.json",
            "agent_runs.json",
            "status.json",
        )
    ]
    before_registries = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in registry_paths
    }

    replay = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "fix hand",
        False,
        "identical-redraw-replay",
        "test",
    )

    assert replay.data == prepared.data
    assert packet_path.read_bytes() == before_packet
    assert packet_path.stat().st_mtime_ns == before_mtime
    assert ProjectStore(root)._read_event_dicts() == before_events
    assert ProjectStore(root).snapshot()["segments"]["seg-001"][
        "panel_auto_redraws_used"
    ] == before_counters
    assert {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in registry_paths
    } == before_registries


def test_identical_redraw_prepare_replay_recovers_missing_registry(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(
        approved_segment_project,
        "redraw-registry-recovery-initial",
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "fix hand",
        False,
        "redraw-registry-recovery",
        "test",
    )
    registry_paths = [
        root / "registry" / filename
        for filename in (
            "artifacts.json",
            "approvals.json",
            "repairs.json",
            "agent_runs.json",
            "status.json",
        )
    ]
    expected_registry_bytes = {
        path: path.read_bytes() for path in registry_paths
    }
    (root / "registry" / "agent_runs.json").unlink()
    before_events = ProjectStore(root)._read_event_dicts()

    replay = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-001",
        "fix hand",
        False,
        "redraw-registry-recovery",
        "test",
    )

    assert replay.data == prepared.data
    assert ProjectStore(root)._read_event_dicts() == before_events
    assert {
        path: path.read_bytes() for path in registry_paths
    } == expected_registry_bytes
    assert ProjectStore(root).validate().ok


def _complete_initial_storyboard(
    fixture: WorkflowFixture,
    command_prefix: str,
) -> dict:
    root = fixture.root
    segment = fixture.segment
    assert segment is not None
    run = prepare_stage(
        ProjectStore(root),
        "storyboard",
        "segment",
        "seg-001",
        f"{command_prefix}-prepare",
        "test",
    )
    output = root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    paths = []
    colors = ("red", "green", "blue", "yellow", "purple", "orange", "white", "black", "gray")
    for index in range(1, segment.panel_count + 1):
        relative = f"panels/panel_{index:03d}.png"
        Image.new("RGB", (8, 8), colors[index - 1]).save(output / relative)
        paths.append(relative)
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(segment, paths, fixture.asset_hashes),
            }
        ),
        encoding="utf-8",
    )
    return complete_stage(
        ProjectStore(root),
        run.data["run_id"],
        output,
        f"{command_prefix}-complete",
        "test",
    ).data["artifacts"]


def _current_segment_artifacts(root, artifact_type: str) -> list[dict]:
    return [
        artifact
        for artifact in ProjectStore(root).snapshot()["artifacts"].values()
        if artifact["owner_id"] == "seg-001"
        and artifact["artifact_type"] == artifact_type
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]


def _complete_targeted_redraw(
    fixture: WorkflowFixture,
    panel_id: str,
    command_prefix: str,
    color: str,
) -> dict:
    root = fixture.root
    board = _current_segment_artifacts(root, "STORYBOARD")[0]
    data = json.loads((root / board["relative_path"]).read_text(encoding="utf-8"))
    panel = next(item for item in data["panels"] if item["panel_id"] == panel_id)
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", panel_id, "fix", False,
        f"{command_prefix}-prepare", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    output_path = output / f"panels/panel_{panel['sequence_index']:03d}.png"
    output_path.parent.mkdir(parents=True)
    source_artifact = ProjectStore(root).snapshot()["artifacts"][
        panel["image_artifact_id"]
    ]
    with Image.open(root / source_artifact["relative_path"]) as source:
        Image.new(source.mode, source.size, color).save(output_path)
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": panel}),
        encoding="utf-8",
    )
    return complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        f"{command_prefix}-complete", "test",
    ).data["artifacts"]


def test_full_redraw_prepare_emits_exact_full_output_contract(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(approved_segment_project, "full-packet-initial")

    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "full",
        None,
        "replace full set",
        False,
        "full-packet-redraw",
        "test",
    )

    packet = json.loads(
        (root / prepared.data["task_packet_path"]).read_text(encoding="utf-8")
    )
    assert packet["redraw"]["mode"] == "full"
    assert packet["redraw"]["panel_id"] is None
    assert packet["redraw"]["unchanged_panel_ids"] == []
    assert packet["redraw"]["reservation"] == {
        "command_id": "full-packet-redraw-reserve",
        "attempt_number": 1,
        "resulting_counters": {
            "full_auto_redraws_used": 1,
            "panel_auto_redraws_used": {},
        },
    }
    assert packet["required_outputs"] == [
        "storyboard.json",
        "panels/panel_001.png",
        "panels/panel_002.png",
    ]


@pytest.mark.parametrize(
    ("tamper_target", "expected_code"),
    (
        ("storyboard", "ARTIFACT_HASH_MISMATCH"),
        ("panel", "ARTIFACT_HASH_MISMATCH"),
        ("visual", "APPROVAL_STALE"),
    ),
)
def test_redraw_prepare_validates_formal_bundle_before_reservation(
    approved_segment_project: WorkflowFixture,
    tamper_target: str,
    expected_code: str,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(
        approved_segment_project, "tampered-bundle-initial"
    )
    board = next(
        item for item in initial.values() if item["artifact_type"] == "STORYBOARD"
    )
    board_data = json.loads(
        (root / board["relative_path"]).read_text(encoding="utf-8")
    )
    snapshot = ProjectStore(root).snapshot()
    if tamper_target == "storyboard":
        artifact = board
    elif tamper_target == "panel":
        artifact = snapshot["artifacts"][
            board_data["panels"][0]["image_artifact_id"]
        ]
    else:
        visual_hash = board_data["panels"][0]["visual_asset_hashes"][0]
        artifact = next(
            item
            for item in snapshot["artifacts"].values()
            if item["artifact_type"] == "VISUAL_ASSET"
            and item["sha256"] == visual_hash
            and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        )
    path = root / artifact["relative_path"]
    path.write_bytes(path.read_bytes() + b"tampered")
    before = [
        event
        for event in ProjectStore(root)._read_event_dicts()
        if event["event_type"] == "STORYBOARD_REDRAW_RESERVED"
    ]

    with pytest.raises(CommandFailure) as exc:
        prepare_storyboard_redraw(
            ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False,
            "tampered-bundle-redraw", "test",
        )
    assert exc.value.error_code == expected_code

    after = [
        event
        for event in ProjectStore(root)._read_event_dicts()
        if event["event_type"] == "STORYBOARD_REDRAW_RESERVED"
    ]
    assert after == before


def test_targeted_panel_binds_exact_visual_inputs_and_visual_replacement_stales_it(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(approved_segment_project, "visual-bind-initial")
    board = _current_segment_artifacts(root, "STORYBOARD")[0]
    board_data = json.loads(
        (root / board["relative_path"]).read_text(encoding="utf-8")
    )
    referenced_hashes = set(board_data["panels"][0]["visual_asset_hashes"])
    before = ProjectStore(root).snapshot()
    expected_visuals = {
        artifact["artifact_id"]: artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["sha256"] in referenced_hashes
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    }
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-001", "fix", False,
        "visual-bind-redraw", "test",
    )
    run = ProjectStore(root).snapshot()["agent_runs"][prepared.data["run_id"]]
    run_visual_ids = {
        artifact_id
        for artifact_id in run["locked_input_artifact_ids"].values()
        if before["artifacts"][artifact_id]["artifact_type"] == "VISUAL_ASSET"
    }
    assert run_visual_ids == set(expected_visuals)
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": board_data["panels"][0]}),
        encoding="utf-8",
    )
    Image.new("RGB", (8, 8), "cyan").save(output / "panels/panel_001.png")
    completed = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "visual-bind-complete", "test",
    )
    replacement = next(
        item for item in completed.data["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD_PANEL"
    )
    assert set(replacement["input_artifact_ids"]) == set(expected_visuals)
    assert set(replacement["input_artifact_hashes"]) == {
        item["sha256"] for item in expected_visuals.values()
    }

    visual_id = next(iter(expected_visuals))
    ProjectStore(root).commit(
        "visual-bind-supersede",
        "test",
        (
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                visual_id,
                {"artifact_id": visual_id},
            ),
        ),
    )
    assert ProjectStore(root).snapshot()["artifacts"][
        replacement["artifact_id"]
    ]["status"] == "STALE"


def test_real_redraw_storyboard_stales_after_real_segment_plan_replacement(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    redrawn = _complete_targeted_redraw(
        prechecked_storyboard_project,
        "panel-001",
        "segment-plan-dependent-redraw",
        "cyan",
    )
    redrawn_board = next(
        item for item in redrawn.values()
        if item["artifact_type"] == "STORYBOARD"
    )
    before = ProjectStore(root).snapshot()
    current_plan = next(
        item for item in before["artifacts"].values()
        if item["artifact_type"] == "SEGMENT_PLAN"
        and item["owner_id"] == "ep001"
        and item["status"] == "VALIDATED"
    )
    assert current_plan["artifact_id"] in redrawn_board["input_artifact_ids"]
    assert current_plan["sha256"] in redrawn_board["input_artifact_hashes"]

    prepared = prepare_stage(
        ProjectStore(root), "segment_plan", "episode", "ep001",
        "replace-segment-plan-after-redraw", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    current_inputs = [
        item for item in before["artifacts"].values()
        if item["owner_id"] == "ep001"
        and item["status"] == "VALIDATED"
        and item["artifact_type"] in {"SEGMENT_PLAN", "SEGMENT_REVIEW"}
    ]
    (output / "segments.json").write_bytes(
        (root / current_plan["relative_path"]).read_bytes()
    )
    for review in current_inputs:
        if review["artifact_type"] != "SEGMENT_REVIEW":
            continue
        source = root / review["relative_path"]
        destination = (
            output / "segment_review.json"
            if source.suffix == ".json"
            else output / "segment_review.md"
        )
        destination.write_bytes(source.read_bytes())
    complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "replace-segment-plan-after-redraw-complete", "test",
    )

    assert ProjectStore(root).snapshot()["artifacts"][
        redrawn_board["artifact_id"]
    ]["status"] == "STALE"


def test_consecutive_targeted_redraws_keep_earlier_replacement_current(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(approved_segment_project, "stable-sibling-initial")
    first = _complete_targeted_redraw(
        approved_segment_project, "panel-001", "stable-sibling-first", "cyan"
    )
    first_panel = next(
        item for item in first.values() if item["artifact_type"] == "STORYBOARD_PANEL"
    )

    _complete_targeted_redraw(
        approved_segment_project, "panel-002", "stable-sibling-second", "magenta"
    )

    assert ProjectStore(root).snapshot()["artifacts"][
        first_panel["artifact_id"]
    ]["status"] == "VALIDATED"


def test_storyboard_grids_bind_only_exact_ordered_panel_inputs(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(
        approved_segment_project, "grid-input-initial"
    )
    initial_board = next(
        item for item in initial.values() if item["artifact_type"] == "STORYBOARD"
    )
    initial_data = json.loads(
        (root / initial_board["relative_path"]).read_text(encoding="utf-8")
    )
    initial_grid = next(
        item for item in initial.values() if item["artifact_type"] == "STORYBOARD_GRID"
    )
    assert initial_grid["input_artifact_ids"] == [
        panel["image_artifact_id"] for panel in initial_data["panels"]
    ]
    assert initial_grid["input_artifact_hashes"] == [
        panel["image_sha256"] for panel in initial_data["panels"]
    ]

    revised = _complete_targeted_redraw(
        approved_segment_project, "panel-001", "grid-input-redraw", "cyan"
    )
    revised_board = next(
        item for item in revised.values() if item["artifact_type"] == "STORYBOARD"
    )
    revised_data = json.loads(
        (root / revised_board["relative_path"]).read_text(encoding="utf-8")
    )
    revised_grid = next(
        item for item in revised.values() if item["artifact_type"] == "STORYBOARD_GRID"
    )
    assert revised_grid["input_artifact_ids"] == [
        panel["image_artifact_id"] for panel in revised_data["panels"]
    ]
    assert revised_grid["input_artifact_hashes"] == [
        panel["image_sha256"] for panel in revised_data["panels"]
    ]


def test_targeted_redraw_reuses_unaffected_artifacts_and_supersedes_exact_replaced_set(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(approved_segment_project, "panel-merge-initial")
    old_board = next(item for item in initial.values() if item["artifact_type"] == "STORYBOARD")
    old_grid = next(item for item in initial.values() if item["artifact_type"] == "STORYBOARD_GRID")
    old_panels = {
        json.loads((root / old_board["relative_path"]).read_text(encoding="utf-8"))["panels"][index]["panel_id"]: item
        for index, item in enumerate(
            sorted(
                (item for item in initial.values() if item["artifact_type"] == "STORYBOARD_PANEL"),
                key=lambda item: item["relative_path"],
            )
        )
    }
    old_board_data = json.loads(
        (root / old_board["relative_path"]).read_text(encoding="utf-8")
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root),
        "seg-001",
        "panel",
        "panel-002",
        "fix hand",
        False,
        "panel-merge-redraw",
        "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    replacement = dict(old_board_data["panels"][1])
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": replacement}),
        encoding="utf-8",
    )
    Image.new("RGB", (8, 8), "cyan").save(output / "panels/panel_002.png")

    result = complete_stage(
        ProjectStore(root),
        prepared.data["run_id"],
        output,
        "panel-merge-complete",
        "test",
    )

    assert len(result.data["artifacts"]) == 3
    current_panels = _current_segment_artifacts(root, "STORYBOARD_PANEL")
    assert len(current_panels) == 2
    current_board = _current_segment_artifacts(root, "STORYBOARD")[0]
    current_grid = _current_segment_artifacts(root, "STORYBOARD_GRID")[0]
    current_data = json.loads(
        (root / current_board["relative_path"]).read_text(encoding="utf-8")
    )
    current_by_id = {
        panel["panel_id"]: (panel["image_artifact_id"], panel["image_sha256"])
        for panel in current_data["panels"]
    }
    for panel_id in ("panel-001",):
        assert current_by_id[panel_id] == (
            old_panels[panel_id]["artifact_id"],
            old_panels[panel_id]["sha256"],
        )
        assert ProjectStore(root).snapshot()["artifacts"][old_panels[panel_id]["artifact_id"]]["status"] == "VALIDATED"
    assert current_by_id["panel-002"][0] != old_panels["panel-002"]["artifact_id"]
    assert current_by_id["panel-002"][1] != old_panels["panel-002"]["sha256"]
    snapshot = ProjectStore(root).snapshot()
    assert snapshot["artifacts"][old_panels["panel-002"]["artifact_id"]]["status"] == "SUPERSEDED"
    assert snapshot["artifacts"][old_board["artifact_id"]]["status"] == "SUPERSEDED"
    assert snapshot["artifacts"][old_grid["artifact_id"]]["status"] == "SUPERSEDED"
    assert current_board["artifact_id"] != old_board["artifact_id"]
    assert current_grid["artifact_id"] != old_grid["artifact_id"]


def test_targeted_redraw_rejects_changed_identity_atomically(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(approved_segment_project, "panel-invalid-initial")
    old_board = next(item for item in initial.values() if item["artifact_type"] == "STORYBOARD")
    old_data = json.loads((root / old_board["relative_path"]).read_text(encoding="utf-8"))
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-002", "fix", False,
        "panel-invalid-redraw", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    changed = {**old_data["panels"][1], "story_beat": "changed locked beat"}
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": changed}), encoding="utf-8"
    )
    Image.new("RGB", (8, 8), "cyan").save(output / "panels/panel_002.png")
    before_events = len(ProjectStore(root)._read_event_dicts())
    before_artifacts = dict(ProjectStore(root).snapshot()["artifacts"])

    with pytest.raises(CommandFailure, match="story_beat"):
        complete_stage(
            ProjectStore(root), prepared.data["run_id"], output,
            "panel-invalid-complete", "test",
        )

    assert len(ProjectStore(root)._read_event_dicts()) == before_events
    assert ProjectStore(root).snapshot()["artifacts"] == before_artifacts


def test_targeted_redraw_invalidates_only_artifacts_depending_on_replaced_set(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    before = ProjectStore(root).snapshot()
    old_board = _current_segment_artifacts(root, "STORYBOARD")[0]
    old_data = json.loads((root / old_board["relative_path"]).read_text(encoding="utf-8"))
    old_panel_ids = [
        panel["image_artifact_id"] for panel in old_data["panels"]
    ]
    old_review = _current_segment_artifacts(root, "STORYBOARD_REVIEW")[0]
    old_approval = next(
        approval
        for approval in before["approvals"].values()
        if approval["gate_type"] == "STORYBOARD_GATE"
        and approval["status"] == "APPROVED"
    )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-002", "fix", False,
        "panel-invalidation-redraw", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": old_data["panels"][1]}),
        encoding="utf-8",
    )
    Image.new("RGB", (1, 1), "cyan").save(output / "panels/panel_002.png")

    complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "panel-invalidation-complete", "test",
    )

    after = ProjectStore(root).snapshot()
    assert after["artifacts"][old_panel_ids[0]]["status"] == "VALIDATED"
    assert after["artifacts"][old_panel_ids[1]]["status"] == "SUPERSEDED"
    assert after["artifacts"][old_review["artifact_id"]]["status"] == "STALE"
    assert after["approvals"][old_approval["approval_id"]]["status"] == "STALE"


def test_seedance_artifacts_bind_only_their_exact_dependency_sets(
    prechecked_video_project: WorkflowFixture,
) -> None:
    snapshot = ProjectStore(prechecked_video_project.root).snapshot()
    current = [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]

    def one(artifact_type: str) -> dict:
        matches = [
            artifact
            for artifact in current
            if artifact["artifact_type"] == artifact_type
            and (
                artifact["owner_id"] == "seg-001"
                or artifact_type in {"SEGMENT_PLAN", "VISUAL_ASSET"}
            )
        ]
        assert len(matches) == 1
        return matches[0]

    storyboard = one("STORYBOARD")
    grid = one("STORYBOARD_GRID")
    segment_plan = one("SEGMENT_PLAN")
    prompt_source = one("SEEDANCE_PROMPT_SOURCE")
    prompt = one("SEEDANCE_PROMPT")
    prompt_review = one("SEEDANCE_PROMPT_REVIEW")
    task = one("SEEDANCE_TASK")
    storyboard_data = json.loads(
        (
            prechecked_video_project.root / storyboard["relative_path"]
        ).read_text(encoding="utf-8")
    )
    panels = [
        snapshot["artifacts"][panel["image_artifact_id"]]
        for panel in storyboard_data["panels"]
    ]
    character_ids = set(
        snapshot["segments"]["seg-001"]["character_asset_ids"]
    )
    characters = [
        artifact
        for artifact in current
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact.get("media_metadata", {}).get("asset_id")
        in character_ids
    ]

    expected_prompt = [
        prompt_source["artifact_id"],
        storyboard["artifact_id"],
        grid["artifact_id"],
        *(panel["artifact_id"] for panel in panels),
        segment_plan["artifact_id"],
        *(character["artifact_id"] for character in characters),
    ]
    expected_review = [
        prompt_source["artifact_id"],
        prompt["artifact_id"],
        grid["artifact_id"],
        *(character["artifact_id"] for character in characters),
    ]
    expected_task = [
        prompt["artifact_id"],
        grid["artifact_id"],
        *(character["artifact_id"] for character in characters),
    ]

    for artifact, expected_ids in (
        (prompt, expected_prompt),
        (prompt_review, expected_review),
        (task, expected_task),
    ):
        assert artifact["input_artifact_ids"] == expected_ids
        assert artifact["input_artifact_hashes"] == [
            snapshot["artifacts"][artifact_id]["sha256"]
            for artifact_id in expected_ids
        ]


def test_prompt_only_revision_keeps_storyboard_images_current(
    prechecked_video_project: WorkflowFixture,
) -> None:
    root = prechecked_video_project.root
    old_grid = _current_segment_artifacts(root, "STORYBOARD_GRID")[0]
    old_storyboard = _current_segment_artifacts(root, "STORYBOARD")[0]
    storyboard_data = json.loads(
        (root / old_storyboard["relative_path"]).read_text(encoding="utf-8")
    )
    before_panels = {
        panel["panel_id"]: (
            panel["image_artifact_id"],
            panel["image_sha256"],
        )
        for panel in storyboard_data["panels"]
    }
    old_source = _current_segment_artifacts(
        root, "SEEDANCE_PROMPT_SOURCE"
    )[0]
    source_data = json.loads(
        (root / old_source["relative_path"]).read_text(encoding="utf-8")
    )
    source_data["scene"] = "同一雨夜街头，增加远处霓虹反光"

    prompt_run = prepare_stage(
        ProjectStore(root), "seedance_prompt", "segment", "seg-001",
        "prompt-only-revision", "test",
    )
    prompt_root = root / prompt_run.data["allowed_output_root"]
    prompt_root.mkdir(parents=True, exist_ok=True)
    (prompt_root / "prompt_source.json").write_text(
        json.dumps(source_data, ensure_ascii=False),
        encoding="utf-8",
    )
    (prompt_root / "Seedance提示词.txt").write_bytes(
        compile_seedance_prompt(source_data).encode("utf-8")
    )
    prompt_result = complete_stage(
        ProjectStore(root), prompt_run.data["run_id"], prompt_root,
        "prompt-only-revision-complete", "test",
    )
    new_prompt = next(
        artifact
        for artifact in prompt_result.data["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_PROMPT"
    )
    new_source = next(
        artifact
        for artifact in prompt_result.data["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_PROMPT_SOURCE"
    )
    current = ProjectStore(root).snapshot()
    current_grid = _current_segment_artifacts(root, "STORYBOARD_GRID")[0]
    character_ids = set(
        current["segments"]["seg-001"]["character_asset_ids"]
    )
    characters = [
        artifact
        for artifact in current["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        and artifact.get("media_metadata", {}).get("asset_id")
        in character_ids
    ]
    review_run = prepare_stage(
        ProjectStore(root), "seedance_review", "segment", "seg-001",
        "prompt-only-review", "test",
    )
    review_root = root / review_run.data["allowed_output_root"]
    review_root.mkdir(parents=True, exist_ok=True)
    (review_root / "prompt_review.json").write_text(
        json.dumps(
            {
                "status": "PASS",
                "prompt_artifact_id": new_prompt["artifact_id"],
                "prompt_sha256": new_prompt["sha256"],
                "grid_artifact_id": current_grid["artifact_id"],
                "grid_sha256": current_grid["sha256"],
                "character_hashes": {
                    artifact["artifact_id"]: artifact["sha256"]
                    for artifact in characters
                },
                    "shot_mappings": new_source["media_metadata"][
                        "shot_bindings"
                    ],
                    "estimated_result_position": 0.8,
                    "longest_no_progress_seconds": 0.5,
                    "last_effective_change_before_end": 0.5,
                    "repeated_motion_risk": False,
                    "audio_visual_causality": "动作与声音有可见因果",
                    "upstream_owner": "seedance_prompt",
                    "issues": [],
                    "suggestions": [],
                },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    complete_stage(
        ProjectStore(root), review_run.data["run_id"], review_root,
        "prompt-only-review-complete", "test",
    )

    after = ProjectStore(root).snapshot()
    current_storyboard = _current_segment_artifacts(root, "STORYBOARD")[0]
    current_storyboard_data = json.loads(
        (root / current_storyboard["relative_path"]).read_text(
            encoding="utf-8"
        )
    )
    after_panels = {
        panel["panel_id"]: (
            panel["image_artifact_id"],
            panel["image_sha256"],
        )
        for panel in current_storyboard_data["panels"]
    }
    assert after_panels == before_panels
    assert after["artifacts"][old_grid["artifact_id"]]["status"] == "VALIDATED"
    assert not _current_segment_artifacts(root, "SEEDANCE_TASK")
    assert not [
        approval
        for approval in after["approvals"].values()
        if approval["gate_type"] == "STORYBOARD_GATE"
        and approval["scope_id"] == "seg-001"
        and approval["status"] == "APPROVED"
    ]
    assert any(
        artifact["artifact_type"] == "SEEDANCE_TASK"
        and artifact["status"] == "STALE"
        for artifact in after["artifacts"].values()
    )


def test_prompt_review_replacement_stales_task_bound_to_storyboard_gate(
    prechecked_video_project: WorkflowFixture,
) -> None:
    root = prechecked_video_project.root
    old_review = _current_segment_artifacts(
        root, "SEEDANCE_PROMPT_REVIEW"
    )[0]
    review_data = (root / old_review["relative_path"]).read_bytes()
    prepared = prepare_stage(
        ProjectStore(root), "seedance_review", "segment", "seg-001",
        "same-review-replacement", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "prompt_review.json").write_bytes(review_data)

    complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "same-review-replacement-complete", "test",
    )

    assert not _current_segment_artifacts(root, "SEEDANCE_TASK")
    assert any(
        artifact["artifact_type"] == "SEEDANCE_TASK"
        and artifact["status"] == "STALE"
        for artifact in ProjectStore(root).snapshot()["artifacts"].values()
    )


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        ("owner", "SEEDANCE_TASK_INVALID"),
        ("segment", "SEEDANCE_TASK_INVALID"),
        ("root", "SEEDANCE_TASK_INVALID"),
        ("path", "SEEDANCE_TASK_INVALID"),
        ("version", "SEEDANCE_TASK_INVALID"),
        ("sha", "ARTIFACT_HASH_MISMATCH"),
        ("manifest", "ARTIFACT_HASH_MISMATCH"),
    ],
)
def test_validate_rejects_forged_seedance_task_structure(
    prechecked_video_project: WorkflowFixture,
    mutation: str,
    expected_code: str,
) -> None:
    store = ProjectStore(prechecked_video_project.root)
    events = store._read_event_dicts()
    for event in events:
        artifact = event.get("payload", {}).get("artifact")
        if (
            event.get("event_type") == "ARTIFACT_REGISTERED"
            and artifact
            and artifact.get("artifact_type") == "SEEDANCE_TASK"
        ):
            metadata = artifact["media_metadata"]
            files = metadata["formal_package_manifest"]["files"]
            if mutation == "owner":
                artifact["owner_type"] = "episode"
            elif mutation == "segment":
                metadata["segment_id"] = "seg-forged"
            elif mutation == "root":
                metadata["package_root"] = (
                    "episodes/ep001/05_seedance_tasks/"
                    "seg-001/v99"
                )
            elif mutation == "path":
                artifact["relative_path"] = (
                    f"{metadata['package_root']}/多宫格分镜.png"
                )
            elif mutation == "version":
                artifact["version"] = 2
            elif mutation == "sha":
                artifact["sha256"] = files["多宫格分镜.png"]
            elif mutation == "manifest":
                files["Seedance提示词.txt"] = "0" * 64
            break
    else:
        raise AssertionError("fixture omitted SEEDANCE_TASK event")
    previous = ""
    for event in events:
        event["previous_event_hash"] = previous
        event.pop("event_hash", None)
        event["event_hash"] = json_sha256(event)
        previous = event["event_hash"]
    store.event_path.write_text(
        "".join(
            json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n"
            for event in events
        ),
        encoding="utf-8",
    )
    store._write_projections(reduce_events(events))

    codes = {issue.error_code for issue in store.validate().errors}
    assert expected_code in codes


def test_prompt_review_validation_ignores_same_logical_asset_in_other_episode(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    store = ProjectStore(root)
    snapshot = store.snapshot()
    source_character = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact.get("media_metadata", {}).get("asset_type")
        == "character"
    )
    episode = {
        **snapshot["episodes"]["ep001"],
        "episode_id": "ep002",
        "episode_number": 2,
        "title": "Other",
        "segment_order": [],
    }
    staged = root / "staging" / "other-episode-character.png"
    write_valid_png_fixture(staged)
    artifact = record_to_dict(
        ArtifactRecord(
            artifact_id="other-episode-same-logical-character",
            artifact_type="VISUAL_ASSET",
            owner_type="episode",
            owner_id="ep002",
            version=1,
            relative_path=(
                "episodes/ep002/03_visual_assets/"
                "other_character.v01.png"
            ),
            sha256=file_sha256(staged),
            byte_size=staged.stat().st_size,
            media_metadata=dict(source_character["media_metadata"]),
            producer_run_id=None,
            input_artifact_hashes=(),
            status="VALIDATED",
            created_at=source_character["created_at"],
            input_artifact_ids=(),
        )
    )
    store.commit(
        "other-episode-same-logical-character",
        "test",
        (
            EventDraft(
                "EPISODE_CREATED", "episode", "ep002",
                episode,
            ),
            EventDraft(
                "ARTIFACT_REGISTERED", "artifact",
                artifact["artifact_id"], {"artifact": artifact},
            ),
        ),
        (PreparedFile(staged, artifact["relative_path"]),),
    )

    assert "PROMPT_REVIEW_STALE" not in {
        issue.error_code for issue in store.validate().errors
    }


@pytest.mark.parametrize("asset_type", ["character", "location"])
def test_prompt_review_validation_rejects_ambiguous_or_wrong_type_character(
    prechecked_storyboard_project: WorkflowFixture,
    asset_type: str,
) -> None:
    root = prechecked_storyboard_project.root
    store = ProjectStore(root)
    source_character = next(
        artifact
        for artifact in store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact.get("media_metadata", {}).get("asset_type")
        == "character"
    )
    staged = root / "staging" / f"bad-{asset_type}-character.png"
    write_valid_png_fixture(staged)
    metadata = {
        **source_character["media_metadata"],
        "asset_type": asset_type,
    }
    if asset_type != "character":
        metadata.pop("reference_name", None)
    artifact = record_to_dict(
        ArtifactRecord(
            artifact_id=f"bad-{asset_type}-same-logical-character",
            artifact_type="VISUAL_ASSET",
            owner_type="episode",
            owner_id="ep001",
            version=99,
            relative_path=(
                "episodes/ep001/03_visual_assets/"
                f"bad_{asset_type}.v99.png"
            ),
            sha256=file_sha256(staged),
            byte_size=staged.stat().st_size,
            media_metadata=metadata,
            producer_run_id=None,
            input_artifact_hashes=(),
            status="VALIDATED",
            created_at=source_character["created_at"],
            input_artifact_ids=(),
        )
    )
    store.commit(
        f"bad-{asset_type}-same-logical-character",
        "test",
        (
            EventDraft(
                "ARTIFACT_REGISTERED", "artifact",
                artifact["artifact_id"], {"artifact": artifact},
            ),
        ),
        (PreparedFile(staged, artifact["relative_path"]),),
    )

    assert "PROMPT_REVIEW_STALE" in {
        issue.error_code for issue in store.validate().errors
    }


def test_character_replacement_invalidates_only_referencing_segment(
    two_segment_project: WorkflowFixture,
) -> None:
    root = two_segment_project.root
    before = ProjectStore(root).snapshot()
    current_assets = {
        artifact["media_metadata"]["asset_id"]: artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
    }
    seg2_before = {
        artifact["artifact_id"]: artifact["sha256"]
        for artifact in before["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == "seg-002"
        and artifact["status"] == "VALIDATED"
        and artifact["artifact_type"]
        in {
            "STORYBOARD",
            "STORYBOARD_PANEL",
            "STORYBOARD_GRID",
            "STORYBOARD_REVIEW",
            "SEEDANCE_PROMPT_SOURCE",
            "SEEDANCE_PROMPT",
            "SEEDANCE_PROMPT_REVIEW",
            "SEEDANCE_TASK",
        }
    }
    catalog = next(
        artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_CATALOG"
        and artifact["status"] == "VALIDATED"
    )
    catalog_data = json.loads(
        (root / catalog["relative_path"]).read_text(encoding="utf-8")
    )
    prepared = prepare_stage(
        ProjectStore(root), "visual", "episode", "ep001",
        "two-segment-hero-replacement", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "assets").mkdir(parents=True)
    revised = []
    for item in catalog_data["assets"]:
        relative = f"assets/{item['asset_id']}.png"
        if item["asset_id"] == "hero":
            Image.new("RGB", (8, 8), "orange").save(output / relative)
        else:
            (output / relative).write_bytes(
                (root / item["canonical_file"]).read_bytes()
            )
        revised.append(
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
    (output / "visual_catalog.json").write_text(
        json.dumps({"assets": revised}, ensure_ascii=False),
        encoding="utf-8",
    )

    complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "two-segment-hero-replacement-complete", "test",
    )

    after = ProjectStore(root).snapshot()
    assert after["artifacts"][current_assets["street"]["artifact_id"]][
        "status"
    ] == "VALIDATED"
    assert after["artifacts"][current_assets["sidekick"]["artifact_id"]][
        "status"
    ] == "VALIDATED"
    assert after["artifacts"][current_assets["hero"]["artifact_id"]][
        "status"
    ] == "SUPERSEDED"
    assert all(
        after["artifacts"][artifact_id]["status"] == "VALIDATED"
        and after["artifacts"][artifact_id]["sha256"] == digest
        for artifact_id, digest in seg2_before.items()
    )
    assert any(
        artifact.get("owner_id") == "seg-001"
        and artifact["artifact_type"]
        in {
            "STORYBOARD_PANEL",
            "STORYBOARD_GRID",
            "SEEDANCE_PROMPT",
            "SEEDANCE_PROMPT_REVIEW",
            "SEEDANCE_TASK",
        }
        and artifact["status"] == "STALE"
        for artifact in after["artifacts"].values()
    )
    assert any(
        approval["gate_type"] == "STORYBOARD_GATE"
        and approval["scope_id"] == "seg-002"
        and approval["status"] == "APPROVED"
        for approval in after["approvals"].values()
    )


def test_full_redraw_registers_complete_new_set_and_replay_is_content_idempotent(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    initial = _complete_initial_storyboard(approved_segment_project, "full-merge-initial")
    old_ids = set(initial)
    segment = approved_segment_project.segment
    assert segment is not None
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "full", None, "new composition", False,
        "full-merge-redraw", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    paths = []
    for index in range(1, segment.panel_count + 1):
        relative = f"panels/panel_{index:03d}.png"
        Image.new("RGB", (8, 8), (index * 20, index * 30, index * 40)).save(
            output / relative
        )
        paths.append(relative)
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(segment, paths, approved_segment_project.asset_hashes),
            }
        ),
        encoding="utf-8",
    )
    completed = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "full-merge-complete", "test",
    )
    new_artifacts = completed.data["artifacts"]
    assert len(new_artifacts) == segment.panel_count + 2
    assert {item["artifact_type"] for item in new_artifacts.values()} == {
        "STORYBOARD", "STORYBOARD_PANEL", "STORYBOARD_GRID",
    }
    snapshot = ProjectStore(root).snapshot()
    assert all(snapshot["artifacts"][artifact_id]["status"] == "SUPERSEDED" for artifact_id in old_ids)
    assert not [
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "ANIMATIC"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    before_event_count = len(ProjectStore(root)._read_event_dicts())
    before_ids = set(snapshot["artifacts"])
    before_counters = {
        key: snapshot["segments"]["seg-001"][key]
        for key in (
            "full_auto_redraws_used",
            "panel_auto_redraws_used",
        )
    }

    replay = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "full-merge-complete", "test",
    )

    assert set(replay.data["artifacts"]) == set(new_artifacts)
    assert len(ProjectStore(root)._read_event_dicts()) == before_event_count
    assert set(ProjectStore(root).snapshot()["artifacts"]) == before_ids
    assert {
        key: ProjectStore(root).snapshot()["segments"]["seg-001"][key]
        for key in before_counters
    } == before_counters

    content_replay = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "full-merge-content-replay", "test",
    )
    assert set(content_replay.data["artifacts"]) == set(new_artifacts)
    assert len(ProjectStore(root)._read_event_dicts()) == before_event_count
    assert set(ProjectStore(root).snapshot()["artifacts"]) == before_ids
    assert {
        key: ProjectStore(root).snapshot()["segments"]["seg-001"][key]
        for key in before_counters
    } == before_counters


def test_invalid_panel_prepare_writes_no_reservation_or_packet(
    approved_segment_project: WorkflowFixture,
) -> None:
    root = approved_segment_project.root
    _complete_initial_storyboard(approved_segment_project, "invalid-prepare-initial")
    before_events = len(ProjectStore(root)._read_event_dicts())
    before_packets = set((root / "task_packets").rglob("*"))

    with pytest.raises(CommandFailure, match="panel_id is not in current storyboard"):
        prepare_storyboard_redraw(
            ProjectStore(root), "seg-001", "panel", "panel-999", "fix", False,
            "invalid-panel-prepare", "test",
        )

    assert len(ProjectStore(root)._read_event_dicts()) == before_events
    assert set((root / "task_packets").rglob("*")) == before_packets
