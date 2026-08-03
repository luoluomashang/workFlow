from __future__ import annotations

import json

import pytest
from PIL import Image

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import EventDraft
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.stages import complete_stage, prepare_stage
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
    sequential_storyboard,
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
    assert packet["redraw"] == {"mode": "panel", "panel_id": "panel-001"}
    assert packet["required_outputs"] == ["panel_update.json", "panels/panel_001.png"]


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
    assert packet["redraw"] == {"mode": "full", "panel_id": None}
    assert packet["required_outputs"] == [
        "storyboard.json",
        "panels/panel_001.png",
        "panels/panel_002.png",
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

    replay = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "full-merge-complete", "test",
    )

    assert set(replay.data["artifacts"]) == set(new_artifacts)
    assert len(ProjectStore(root)._read_event_dicts()) == before_event_count
    assert set(ProjectStore(root).snapshot()["artifacts"]) == before_ids

    content_replay = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "full-merge-content-replay", "test",
    )
    assert set(content_replay.data["artifacts"]) == set(new_artifacts)
    assert len(ProjectStore(root)._read_event_dicts()) == before_event_count
    assert set(ProjectStore(root).snapshot()["artifacts"]) == before_ids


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
