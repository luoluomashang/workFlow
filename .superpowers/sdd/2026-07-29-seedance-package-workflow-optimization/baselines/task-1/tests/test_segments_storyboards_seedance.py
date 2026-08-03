from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import EventDraft
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.approvals import record_approval
from ai_manga_workflow.services.seedance import (
    PACKAGE_NAMES,
    build_seedance_package,
    precheck_seedance_package,
)
from ai_manga_workflow.services.segments import (
    recommend_panel_count,
    validate_segment_plan,
)
from ai_manga_workflow.services.stages import complete_stage, prepare_stage
from ai_manga_workflow.services.storyboards import build_animatic, validate_storyboard
from tests.helpers import (
    WorkflowFixture,
    approved_segment_project,
    approved_visual_project,
    prechecked_storyboard_project as _prechecked_storyboard_project_builder,
    project_with_script_review_artifact,
    json_stdout,
    run_cli,
    segment_plan,
    sequential_storyboard,
    two_segment_project as _two_segment_project_builder,
    write_valid_png_fixture,
)


@pytest.fixture(name="prechecked_storyboard_project")
def _prechecked_storyboard_project_fixture(
    approved_segment_project: WorkflowFixture,
) -> WorkflowFixture:
    return _prechecked_storyboard_project_builder.__wrapped__(
        approved_segment_project
    )


@pytest.fixture(name="two_segment_project")
def _two_segment_project_fixture(
    approved_visual_project: WorkflowFixture,
) -> WorkflowFixture:
    return _two_segment_project_builder.__wrapped__(
        approved_visual_project
    )


def _project() -> dict:
    return {"seedance_allowed_durations_seconds": [3, 5, 10, 15]}


def _segment(panel_count: int = 2) -> dict:
    return {
        "segment_id": "seg-001",
        "order": 1,
        "target_duration_seconds": 3,
        "panel_count": panel_count,
        "story_beats": [f"beat-{i}" for i in range(panel_count)],
        "dialogue_intent": "短句",
        "audio_intent": {
            "mode": "native_audio_video",
            "dialogue": "一句台词",
            "environment": "雨声",
            "sfx": "脚步",
            "music": "紧张",
        },
        "visual_continuity": "雨夜",
        "entry_state": "街头",
        "exit_state": "巷口",
        "character_asset_ids": ["char-1"],
        "location_asset_ids": ["loc-1"],
        "prop_asset_ids": [],
    }


def _panel(index: int, *, image_index: int | None = None) -> dict:
    return {
        "panel_id": f"p{index}",
        "sequence_index": index,
        "story_beat": f"beat-{index - 1}",
        "composition": "mid",
        "character_positions": "center",
        "action": "move",
        "expression": "alert",
        "camera_intent": "hold",
        "continuity_state": "rain",
        "visual_asset_hashes": ["a"],
        "image_path": f"panels/panel_{image_index or index:03d}.png",
    }


def _approve_script_for_visual(tmp_path: Path) -> tuple[Path, ProjectStore]:
    root, review_id = project_with_script_review_artifact(tmp_path)
    store = ProjectStore(root)
    script_id = next(
        artifact_id
        for artifact_id, artifact in store.snapshot()["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT"
        and artifact["status"] == "VALIDATED"
    )
    record_approval(
        store,
        "SCRIPT_GATE",
        "episode",
        "ep001",
        "PASS",
        (script_id, review_id),
        "ok",
        "review-red-script",
        "test",
    )
    return root, store


def _write_visual_outputs(
    root: Path,
    *,
    entries: list[dict] | None = None,
) -> None:
    (root / "assets").mkdir(parents=True, exist_ok=True)
    write_valid_png_fixture(root / "assets" / "hero.png")
    write_valid_png_fixture(root / "assets" / "street.png")
    if entries is None:
        entries = [
            {
                "asset_id": "hero",
                "asset_type": "character",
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
    (root / "visual_catalog.json").write_text(
        json.dumps({"assets": entries}, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_segment_outputs(
    root: Path,
    *,
    episode_id: str = "ep001",
    segment_id: str = "seg-001",
) -> None:
    data = segment_plan(episode_id)
    data["segments"][0]["segment_id"] = segment_id
    root.mkdir(parents=True, exist_ok=True)
    (root / "segments.json").write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "segment_review.md").write_text("ok\n", encoding="utf-8")


def _events_for(root: Path, command_id: str) -> list[dict]:
    return [
        event
        for event in ProjectStore(root)._read_event_dicts()
        if event.get("command_id") == command_id
    ]


def _interrupt_event_publication_once(monkeypatch, message: str) -> None:
    import ai_manga_workflow.kernel.store as store_module

    original = store_module.os.replace
    interrupted = False

    def fail_once(source, destination):
        nonlocal interrupted
        source_path = Path(source)
        destination_path = Path(destination)
        if (
            not interrupted
            and source_path.name.startswith(".workflow.")
            and destination_path.name == "workflow.jsonl"
        ):
            interrupted = True
            raise OSError(message)
        return original(source, destination)

    monkeypatch.setattr(store_module.os, "replace", fail_once)


def _complete_storyboard_stage(
    fixture: WorkflowFixture,
    *,
    command_prefix: str,
) -> dict:
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        f"{command_prefix}-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    write_valid_png_fixture(output / "panels" / "panel_001.png")
    write_valid_png_fixture(output / "panels" / "panel_002.png")
    write_valid_png_fixture(output / "contact_sheet.png")
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(
                    fixture.segment,
                    ["panels/panel_001.png", "panels/panel_002.png"],
                    fixture.asset_hashes,
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return complete_stage(
        fixture.store,
        run.data["run_id"],
        output,
        f"{command_prefix}-complete",
        "test",
    ).data


def _complete_storyboard_review(
    fixture: WorkflowFixture,
    *,
    command_prefix: str,
) -> str:
    run = prepare_stage(
        fixture.store,
        "storyboard_review",
        "segment",
        "seg-001",
        f"{command_prefix}-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "storyboard_review.md").write_text("ok\n", encoding="utf-8")
    completed = complete_stage(
        fixture.store,
        run.data["run_id"],
        output,
        f"{command_prefix}-complete",
        "test",
    )
    return next(
        artifact_id
        for artifact_id, artifact in completed.data["artifacts"].items()
        if artifact["artifact_type"] == "STORYBOARD_REVIEW"
    )


@pytest.mark.parametrize("count", [1, 2, 3, 4, 6, 9])
def test_validate_segment_plan_accepts_each_legal_panel_count(count: int):
    plan = {"episode_id": "ep001", "segments": [_segment(count)]}
    project = {**_project(), "approved_visual_assets": {"char-1", "loc-1"}}
    result = validate_segment_plan(plan, project)
    assert result[0].panel_count == count


@pytest.mark.parametrize("count", [0, 5, 7, 8, 10])
def test_validate_segment_plan_rejects_illegal_panel_counts(count: int):
    with pytest.raises(CommandFailure, match="INVALID_PANEL_COUNT"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [_segment(count)]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        )


def test_segment_plan_requires_contiguous_states_and_orders():
    second = _segment(1)
    second.update({"segment_id": "seg-002", "order": 2, "entry_state": "different"})
    with pytest.raises(CommandFailure, match="CONTINUITY"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [_segment(1), second]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        )


def test_storyboard_rejects_candidate_label_independently():
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
    )[0]
    panels = [_panel(1), _panel(2)]
    panels[0]["candidate_label"] = "A"
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard(
            {"panels": panels, "root": str(Path("storyboard"))},
            segment,
            {"a"},
        )


def test_storyboard_rejects_duplicate_sequence_independently():
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
    )[0]
    panels = [_panel(1), _panel(2)]
    panels[1]["sequence_index"] = 1
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard(
            {"panels": panels, "root": str(Path("storyboard"))},
            segment,
            {"a"},
        )


def test_recommend_panel_count_splits_more_than_nine_beats():
    assert recommend_panel_count(5) == 6
    with pytest.raises(CommandFailure, match="More than nine beats"):
        recommend_panel_count(10)


@pytest.mark.parametrize("duration", [0, -1, 4, 16])
def test_segment_plan_rejects_nonpositive_unlisted_or_overlong_duration(duration):
    data = _segment()
    data["target_duration_seconds"] = duration
    with pytest.raises(CommandFailure, match="INVALID_SEGMENT_DURATION"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [data]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        )


def test_segment_plan_rejects_unknown_canonical_asset():
    data = _segment()
    data["prop_asset_ids"] = ["unknown"]
    with pytest.raises(CommandFailure, match="UNAPPROVED_VISUAL_ASSET"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [data]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        )


def test_segment_plan_task_packet_includes_machine_readable_output_contract(
    approved_visual_project: WorkflowFixture,
):
    fixture = approved_visual_project
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-segment-contract-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / run.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )

    contract = packet["output_contract"]
    assert set(contract) == {"segments.json", "segment_review.md"}
    assert set(contract["segments.json"]["required_root_fields"]) == {
        "episode_id",
        "segments",
    }
    assert set(contract["segments.json"]["required_segment_fields"]) == {
        "segment_id",
        "order",
        "target_duration_seconds",
        "panel_count",
        "story_beats",
        "dialogue_intent",
        "audio_intent",
        "visual_continuity",
        "entry_state",
        "exit_state",
        "character_asset_ids",
        "location_asset_ids",
        "prop_asset_ids",
    }
    assert contract["segments.json"]["constraints"][
        "adjacent_continuity"
    ] == "next.entry_state must exactly equal previous.exit_state"
    assert contract["segment_review.md"]["required_checks"] == [
        "duration",
        "continuity",
        "approved_asset_ids",
        "dialogue",
        "audio",
        "location_specificity",
    ]


def test_storyboard_task_packet_binds_segment_assets_and_output_contract(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        "red-storyboard-contract-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / run.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    snapshot = ProjectStore(fixture.root).snapshot()

    assert packet["required_output_globs"] == ["panels/panel_*.png"]
    contract = packet["output_contract"]
    assert set(contract) == {
        "storyboard.json",
        "contact_sheet.png",
        "panels",
    }
    assert contract["storyboard.json"]["required_root_fields"] == [
        "segment_id",
        "panels",
    ]
    assert set(contract["storyboard.json"]["required_panel_fields"]) == {
        "panel_id",
        "sequence_index",
        "story_beat",
        "composition",
        "character_positions",
        "action",
        "expression",
        "camera_intent",
        "continuity_state",
        "visual_asset_hashes",
        "image_path",
    }
    assert contract["panels"]["exact_count_source"] == "segment.panel_count"
    assert contract["panels"]["filename_pattern"] == "panels/panel_NNN.png"

    input_artifacts = {
        snapshot["artifacts"][artifact_id]["media_metadata"].get("asset_id")
        for artifact_id in packet["locked_input_artifact_ids"].values()
        if snapshot["artifacts"][artifact_id]["artifact_type"]
        == "VISUAL_ASSET"
    }
    expected_asset_ids = {
        *snapshot["segments"]["seg-001"]["character_asset_ids"],
        *snapshot["segments"]["seg-001"]["location_asset_ids"],
        *snapshot["segments"]["seg-001"]["prop_asset_ids"],
    }
    assert input_artifacts == expected_asset_ids


def test_later_storyboard_task_binds_previous_segment_last_panel(
    two_segment_project: WorkflowFixture,
):
    fixture = two_segment_project
    snapshot = fixture.store.snapshot()
    previous = snapshot["segments"]["seg-001"]
    expected_name = f"panel_{previous['panel_count']:03d}"
    expected = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD_PANEL"
        and artifact["owner_id"] == "seg-001"
        and Path(artifact["relative_path"]).name.split(".v", 1)[0]
        == expected_name
        and artifact["status"]
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    )

    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-002",
        "red-storyboard-continuity-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / run.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )

    assert packet["continuity_reference"] == {
        "previous_segment_id": "seg-001",
        "artifact_id": expected["artifact_id"],
        "relative_path": expected["relative_path"],
        "sha256": expected["sha256"],
        "usage": (
            "preserve spatial layout, character pose, prop state, "
            "camera direction and lighting across the segment boundary"
        ),
    }
    assert expected["relative_path"] in packet["allowed_input_paths"]
    assert (
        packet["locked_input_artifact_ids"][expected["relative_path"]]
        == expected["artifact_id"]
    )
    assert (
        packet["locked_input_hashes"][expected["relative_path"]]
        == expected["sha256"]
    )


def test_storyboard_review_task_binds_all_visual_evidence(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    run = prepare_stage(
        fixture.store,
        "storyboard_review",
        "segment",
        "seg-001",
        "red-storyboard-review-contract-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / run.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    snapshot = ProjectStore(fixture.root).snapshot()
    artifact_types = {
        snapshot["artifacts"][artifact_id]["artifact_type"]
        for artifact_id in packet["locked_input_artifact_ids"].values()
    }

    assert {
        "SEGMENT_PLAN",
        "STORYBOARD",
        "STORYBOARD_CONTACT_SHEET",
        "STORYBOARD_PANEL",
    }.issubset(artifact_types)
    assert packet["output_contract"]["storyboard_review.md"][
        "required_checks"
    ] == [
        "sequential_story_beats",
        "character_identity",
        "spatial_and_prop_continuity",
        "approved_visual_assets",
        "text_logo_watermark_absence",
        "safe_16_9_crop",
    ]


def test_stage_complete_rejects_wrong_episode_before_formal_state(
    approved_visual_project: WorkflowFixture,
):
    fixture = approved_visual_project
    before = fixture.store.snapshot()
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-wrong-episode-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output, episode_id="ep999", segment_id="seg-wrong")

    with pytest.raises(CommandFailure, match="episode"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "red-wrong-episode-complete",
            "test",
        )

    after = ProjectStore(fixture.root).snapshot()
    assert not _events_for(fixture.root, "red-wrong-episode-complete")
    assert after["episodes"]["ep001"].get("segment_order", []) == before["episodes"][
        "ep001"
    ].get("segment_order", [])
    assert "seg-wrong" not in after["segments"]
    assert not list(
        (fixture.episode_root / "02_segments").glob("segments.v*.json")
    )


def test_stage_complete_cli_rejects_wrong_episode_atomically(
    approved_visual_project: WorkflowFixture,
):
    fixture = approved_visual_project
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-cli-wrong-episode-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output, episode_id="ep999", segment_id="seg-cli-wrong")
    result = run_cli(
        "stage-complete",
        "--project",
        str(fixture.root),
        "--run-id",
        run.data["run_id"],
        "--result-root",
        str(output),
        "--command-id",
        "red-cli-wrong-episode-complete",
        "--actor",
        "test",
        "--json",
    )
    assert result.returncode != 0
    assert not _events_for(fixture.root, "red-cli-wrong-episode-complete")
    snapshot = ProjectStore(fixture.root).snapshot()
    assert "seg-cli-wrong" not in snapshot["segments"]
    assert not list(
        (fixture.episode_root / "02_segments").glob("segments.v*.json")
    )


def test_stage_complete_rejects_segment_id_owned_by_another_episode(
    approved_visual_project: WorkflowFixture,
):
    from ai_manga_workflow.kernel.models import EventDraft

    fixture = approved_visual_project
    other = _segment(2)
    manifest = validate_segment_plan(
        {"episode_id": "ep999", "segments": [other]},
        {
            **_project(),
            "approved_visual_assets": {"char-1", "loc-1"},
        },
    )[0]
    value = {
        **manifest.__dict__
    } if hasattr(manifest, "__dict__") else {
        field: getattr(manifest, field)
        for field in manifest.__dataclass_fields__
    }
    fixture.store.commit(
        "red-other-owner",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": value},
            ),
        ),
    )
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-cross-owner-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)

    with pytest.raises(CommandFailure, match="CONFLICT|episode"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "red-cross-owner-complete",
            "test",
        )

    assert not _events_for(fixture.root, "red-cross-owner-complete")
    assert ProjectStore(fixture.root).snapshot()["segments"]["seg-001"][
        "episode_id"
    ] == "ep999"
    assert not list(
        (fixture.episode_root / "02_segments").glob("segments.v*.json")
    )


@pytest.mark.parametrize(
    "canonical_file",
    [
        "assets/../hero.png",
        "../hero.png",
        "assets/*.png",
        "assets\\hero.png",
    ],
)
def test_visual_catalog_rejects_noncanonical_or_glob_path(
    tmp_path: Path,
    canonical_file: str,
):
    root, store = _approve_script_for_visual(tmp_path)
    run = prepare_stage(
        store, "visual", "episode", "ep001", "red-visual-path-prepare", "test"
    )
    output = root / run.data["allowed_output_root"]
    entry = {
        "asset_id": "hero",
        "asset_type": "character",
        "canonical_file": canonical_file,
        "fixed_traits": [],
        "variable_traits": [],
        "forbidden_drift": [],
        "applicable_segments": [],
    }
    _write_visual_outputs(output, entries=[entry])
    if canonical_file == "assets/../hero.png":
        write_valid_png_fixture(output / "hero.png")

    with pytest.raises(CommandFailure):
        complete_stage(
            store,
            run.data["run_id"],
            output,
            f"red-visual-path-{abs(hash(canonical_file))}",
            "test",
        )


@pytest.mark.parametrize("duplicate", ["asset_id", "canonical_file"])
def test_visual_catalog_rejects_duplicate_bijection_key(
    tmp_path: Path,
    duplicate: str,
):
    root, store = _approve_script_for_visual(tmp_path)
    run = prepare_stage(
        store, "visual", "episode", "ep001", f"red-visual-{duplicate}", "test"
    )
    output = root / run.data["allowed_output_root"]
    entries = [
        {
            "asset_id": "hero",
            "asset_type": "character",
            "canonical_file": "assets/hero.png",
            "fixed_traits": [],
            "variable_traits": [],
            "forbidden_drift": [],
            "applicable_segments": [],
        },
        {
            "asset_id": "hero" if duplicate == "asset_id" else "street",
            "asset_type": "location",
            "canonical_file": (
                "assets/hero.png"
                if duplicate == "canonical_file"
                else "assets/street.png"
            ),
            "fixed_traits": [],
            "variable_traits": [],
            "forbidden_drift": [],
            "applicable_segments": [],
        },
    ]
    _write_visual_outputs(output, entries=entries)
    with pytest.raises(CommandFailure):
        complete_stage(
            store,
            run.data["run_id"],
            output,
            f"red-visual-{duplicate}-complete",
            "test",
        )


def test_formal_visual_catalog_is_exact_versioned_bijection(
    approved_visual_project: WorkflowFixture,
):
    snapshot = approved_visual_project.store.snapshot()
    catalog = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_CATALOG"
        and artifact["status"] == "VALIDATED"
    )
    data = json.loads(
        (approved_visual_project.root / catalog["relative_path"]).read_text(
            encoding="utf-8"
        )
    )
    assets = {
        artifact["artifact_id"]: artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
    }
    assert len(data["assets"]) == len(assets)
    assert len({item["asset_id"] for item in data["assets"]}) == len(assets)
    assert len({item["canonical_file"] for item in data["assets"]}) == len(assets)
    for item in data["assets"]:
        artifact = assets[item["artifact_id"]]
        assert item["canonical_file"] == artifact["relative_path"]
        assert item["sha256"] == artifact["sha256"]
        assert file_sha256(approved_visual_project.root / item["canonical_file"]) == item[
            "sha256"
        ]
        for field in (
            "asset_id",
            "asset_type",
            "fixed_traits",
            "variable_traits",
            "forbidden_drift",
            "applicable_segments",
        ):
            assert artifact["media_metadata"][field] == item[field]


def test_visual_gate_rejects_partial_catalog_review(tmp_path: Path):
    root, store = _approve_script_for_visual(tmp_path)
    run = prepare_stage(
        store, "visual", "episode", "ep001", "red-partial-visual-prepare", "test"
    )
    output = root / run.data["allowed_output_root"]
    _write_visual_outputs(output)
    completed = complete_stage(
        store,
        run.data["run_id"],
        output,
        "red-partial-visual-complete",
        "test",
    )
    catalog_id = next(
        artifact_id
        for artifact_id, artifact in completed.data["artifacts"].items()
        if artifact["artifact_type"] == "VISUAL_CATALOG"
    )
    one_asset_id = next(
        artifact_id
        for artifact_id, artifact in completed.data["artifacts"].items()
        if artifact["artifact_type"] == "VISUAL_ASSET"
    )
    with pytest.raises(CommandFailure, match="GATE_NOT_PASSED"):
        record_approval(
            store,
            "VISUAL_GATE",
            "episode",
            "ep001",
            "PASS",
            (catalog_id, one_asset_id),
            "partial",
            "red-partial-visual-pass",
            "test",
        )


def test_seedance_review_consumes_segment_storyboard_gate(
    prechecked_storyboard_project: WorkflowFixture,
):
    prepared = prepare_stage(
        prechecked_storyboard_project.store,
        "seedance_review",
        "segment",
        "seg-001",
        "red-seedance-review-prepare",
        "test",
    )
    assert prepared.data["run_id"]


def test_segment_plan_rejects_visual_tamper_after_prepare_atomically(
    approved_visual_project: WorkflowFixture,
):
    fixture = approved_visual_project
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-visual-lock-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)
    visual = next(
        artifact
        for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
    )
    visual_path = fixture.root / visual["relative_path"]
    visual_path.write_bytes(visual_path.read_bytes() + b"tampered")

    with pytest.raises(CommandFailure, match="TASK_PACKET_STALE"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "red-visual-lock-complete",
            "test",
        )

    snapshot = ProjectStore(fixture.root).snapshot()
    assert not _events_for(fixture.root, "red-visual-lock-complete")
    assert snapshot["episodes"]["ep001"]["segment_order"] == []
    assert not snapshot["segments"]
    assert not [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "SEGMENT_PLAN"
    ]
    assert not list(
        (fixture.episode_root / "02_segments").glob("segments.v*.json")
    )


def test_stage_completion_rejects_superseded_locked_input_atomically(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(
        fixture,
        command_prefix="superseded-input-board",
    )
    run = prepare_stage(
        fixture.store,
        "storyboard_review",
        "segment",
        "seg-001",
        "superseded-input-review-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "storyboard_review.md").write_text(
        "Decision: PASS\n",
        encoding="utf-8",
    )
    packet = json.loads(
        (
            fixture.root / run.data["task_packet_path"]
        ).read_text(encoding="utf-8")
    )
    snapshot = fixture.store.snapshot()
    storyboard_id = next(
        artifact_id
        for artifact_id in packet["locked_input_artifact_ids"].values()
        if snapshot["artifacts"][artifact_id]["artifact_type"] == "STORYBOARD"
    )
    fixture.store.commit(
        "superseded-input-upstream-revision",
        "test",
        (
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                storyboard_id,
                {"artifact_id": storyboard_id},
            ),
        ),
    )

    with pytest.raises(CommandFailure, match="TASK_PACKET_STALE"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "superseded-input-review-complete",
            "test",
        )
    assert not _events_for(
        fixture.root,
        "superseded-input-review-complete",
    )


def test_episode_storyboard_gate_authorizes_segment_consumers(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    board = _complete_storyboard_stage(
        fixture,
        command_prefix="red-episode-board",
    )
    board_id = next(
        artifact_id
        for artifact_id, artifact in board["artifacts"].items()
        if artifact["artifact_type"] == "STORYBOARD"
    )
    animatic = build_animatic(
        fixture.store,
        "seg-001",
        "red-episode-animatic",
        "test",
    )
    review_id = _complete_storyboard_review(
        fixture,
        command_prefix="red-episode-review",
    )
    record_approval(
        fixture.store,
        "STORYBOARD_GATE",
        "episode",
        "ep001",
        "PASS",
        (board_id, animatic.data["artifact_id"], review_id),
        "all active segments approved",
        "red-episode-board-pass",
        "test",
    )

    prepared = prepare_stage(
        fixture.store,
        "seedance_review",
        "segment",
        "seg-001",
        "red-episode-seedance-review",
        "test",
    )
    package = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-episode-package",
        "test",
    )

    assert prepared.data["run_id"]
    assert (fixture.root / package.data["package_root"]).is_dir()
    assert precheck_seedance_package(fixture.store, "seg-001").ok


def test_animatic_cli_dry_run_is_deterministic_and_read_only(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(
        fixture,
        command_prefix="animatic-dry-board",
    )
    before_files = {
        path.relative_to(fixture.root).as_posix(): file_sha256(path)
        for path in fixture.root.rglob("*")
        if path.is_file()
    }
    before_directories = {
        path.relative_to(fixture.root).as_posix()
        for path in fixture.root.rglob("*")
        if path.is_dir()
    }
    command = (
        "storyboard-animatic-build",
        "--project",
        str(fixture.root),
        "--segment-id",
        "seg-001",
        "--command-id",
        "animatic-dry-run",
        "--dry-run",
        "--json",
    )
    first = run_cli(*command)
    second = run_cli(*command)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert json_stdout(first) == json_stdout(second)
    assert json_stdout(first)["dry_run"] is True
    assert {
        path.relative_to(fixture.root).as_posix(): file_sha256(path)
        for path in fixture.root.rglob("*")
        if path.is_file()
    } == before_files
    assert {
        path.relative_to(fixture.root).as_posix()
        for path in fixture.root.rglob("*")
        if path.is_dir()
    } == before_directories


def test_episode_storyboard_gate_rejects_missing_active_segment(
    approved_visual_project: WorkflowFixture,
):
    from ai_manga_workflow.kernel.models import SegmentManifest

    visual = approved_visual_project
    run = prepare_stage(
        visual.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-multi-segment-prepare",
        "test",
    )
    output = visual.root / run.data["allowed_output_root"]
    plan = segment_plan()
    second = {
        **plan["segments"][0],
        "segment_id": "seg-002",
        "order": 2,
        "entry_state": plan["segments"][0]["exit_state"],
        "exit_state": "roof",
    }
    plan["segments"].append(second)
    output.mkdir(parents=True, exist_ok=True)
    (output / "segments.json").write_text(
        json.dumps(plan, ensure_ascii=False),
        encoding="utf-8",
    )
    (output / "segment_review.md").write_text("ok\n", encoding="utf-8")
    completed = complete_stage(
        visual.store,
        run.data["run_id"],
        output,
        "red-multi-segment-complete",
        "test",
    )
    plan_id = next(
        artifact_id
        for artifact_id, artifact in completed.data["artifacts"].items()
        if artifact["artifact_type"] == "SEGMENT_PLAN"
    )
    record_approval(
        visual.store,
        "SEGMENT_GATE",
        "episode",
        "ep001",
        "PASS",
        (plan_id,),
        "ok",
        "red-multi-segment-pass",
        "test",
    )
    snapshot = visual.store.snapshot()
    segment = SegmentManifest(
        **{
            key: snapshot["segments"]["seg-001"][key]
            for key in SegmentManifest.__dataclass_fields__
        }
    )
    fixture = WorkflowFixture(
        visual.root,
        visual.episode_root,
        visual.store,
        snapshot["project"],
        segment,
        visual.asset_hashes,
    )
    board = _complete_storyboard_stage(
        fixture,
        command_prefix="red-incomplete-episode-board",
    )
    board_id = next(
        artifact_id
        for artifact_id, artifact in board["artifacts"].items()
        if artifact["artifact_type"] == "STORYBOARD"
    )
    animatic = build_animatic(
        fixture.store,
        "seg-001",
        "red-incomplete-episode-animatic",
        "test",
    )
    review_id = _complete_storyboard_review(
        fixture,
        command_prefix="red-incomplete-episode-review",
    )

    with pytest.raises(CommandFailure, match="GATE_NOT_PASSED"):
        record_approval(
            fixture.store,
            "STORYBOARD_GATE",
            "episode",
            "ep001",
            "PASS",
            (board_id, animatic.data["artifact_id"], review_id),
            "seg-002 is missing",
            "red-incomplete-episode-pass",
            "test",
        )
    assert not _events_for(fixture.root, "red-incomplete-episode-pass")


def test_storyboard_revision_builds_versioned_animatic_and_seedance_package(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    first_package = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-revision-package-v1",
        "test",
    )
    before = fixture.store.snapshot()
    old_animatic = next(
        artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "ANIMATIC"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    old_animatic_path = fixture.root / old_animatic["relative_path"]
    old_animatic_hash = file_sha256(old_animatic_path)
    old_package_root = fixture.root / first_package.data["package_root"]
    old_package_hashes = {
        path.name: file_sha256(path)
        for path in old_package_root.iterdir()
        if path.is_file()
    }

    board = _complete_storyboard_stage(
        fixture,
        command_prefix="red-revision-board-v2",
    )
    board_id = next(
        artifact_id
        for artifact_id, artifact in board["artifacts"].items()
        if artifact["artifact_type"] == "STORYBOARD"
    )
    animatic = build_animatic(
        fixture.store,
        "seg-001",
        "red-revision-animatic-v2",
        "test",
    )
    review_id = _complete_storyboard_review(
        fixture,
        command_prefix="red-revision-review-v2",
    )
    record_approval(
        fixture.store,
        "STORYBOARD_GATE",
        "segment",
        "seg-001",
        "PASS",
        (board_id, animatic.data["artifact_id"], review_id),
        "revision approved",
        "red-revision-board-pass-v2",
        "test",
    )
    second_package = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-revision-package-v2",
        "test",
    )

    after = fixture.store.snapshot()
    new_animatic = after["artifacts"][animatic.data["artifact_id"]]
    new_package = next(
        artifact
        for artifact in after["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_TASK"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    assert after["artifacts"][old_animatic["artifact_id"]]["status"] == "STALE"
    assert new_animatic["status"] == "VALIDATED"
    assert new_animatic["version"] == 2
    assert new_animatic["relative_path"].endswith("animatic.v02.mp4")
    assert new_package["version"] == 2
    assert second_package.data["package_root"].endswith("/v02")
    assert second_package.data["package_root"] != first_package.data["package_root"]
    assert file_sha256(old_animatic_path) == old_animatic_hash
    assert {
        path.name: file_sha256(path)
        for path in old_package_root.iterdir()
        if path.is_file()
    } == old_package_hashes
    assert precheck_seedance_package(fixture.store, "seg-001").ok
    assert fixture.store.validate().ok


@pytest.mark.parametrize(
    "mutation",
    ["duplicate_panel_id", "duplicate_path", "swapped_paths"],
)
def test_storyboard_requires_unique_ids_and_exact_ordered_file_mapping(mutation):
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
    )[0]
    panels = [_panel(1), _panel(2)]
    if mutation == "duplicate_panel_id":
        panels[1]["panel_id"] = panels[0]["panel_id"]
    elif mutation == "duplicate_path":
        panels[1]["image_path"] = panels[0]["image_path"]
    else:
        panels[0]["image_path"], panels[1]["image_path"] = (
            panels[1]["image_path"],
            panels[0]["image_path"],
        )
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard(
            {"panels": panels, "root": str(Path("storyboard"))},
            segment,
            {"a"},
        )


def test_storyboard_rewrite_binds_every_panel_artifact(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        "red-panel-bind-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    write_valid_png_fixture(output / "panels" / "panel_001.png")
    write_valid_png_fixture(output / "panels" / "panel_002.png")
    write_valid_png_fixture(output / "contact_sheet.png")
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(
                    fixture.segment,
                    ["panels/panel_001.png", "panels/panel_002.png"],
                    fixture.asset_hashes,
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    completed = complete_stage(
        fixture.store,
        run.data["run_id"],
        output,
        "red-panel-bind-complete",
        "test",
    )
    board = next(
        artifact
        for artifact in completed.data["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD"
    )
    panels = {
        artifact["artifact_id"]: artifact
        for artifact in completed.data["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD_PANEL"
    }
    data = json.loads(
        (fixture.root / board["relative_path"]).read_text(encoding="utf-8")
    )
    assert {panel["image_artifact_id"] for panel in data["panels"]} == set(panels)
    for panel in data["panels"]:
        artifact = panels[panel["image_artifact_id"]]
        assert panel["image_sha256"] == artifact["sha256"]
        assert file_sha256(fixture.root / artifact["relative_path"]) == artifact[
            "sha256"
        ]


def test_animatic_rejects_registered_panel_tampering(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    panel = next(
        artifact
        for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD_PANEL"
    )
    path = fixture.root / panel["relative_path"]
    original_hash = file_sha256(path)
    write_valid_png_fixture(path.with_name("different.png"))
    path.write_bytes(path.with_name("different.png").read_bytes())
    assert file_sha256(path) != original_hash

    with pytest.raises(CommandFailure, match="ARTIFACT_HASH_MISMATCH"):
        build_animatic(
            fixture.store,
            "seg-001",
            "red-panel-tamper-animatic",
            "test",
        )
    assert not _events_for(fixture.root, "red-panel-tamper-animatic")


def test_animatic_replay_rejects_changed_segment_or_ffmpeg(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    with pytest.raises(CommandFailure, match="CONFLICT"):
        build_animatic(
            fixture.store,
            "different-segment",
            "fixture-animatic",
            "test",
        )
    with pytest.raises(CommandFailure, match="CONFLICT"):
        build_animatic(
            fixture.store,
            "seg-001",
            "fixture-animatic",
            "test",
            ffmpeg_bin="different-ffmpeg",
        )


def test_animatic_new_command_supersedes_prior_derivative(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    before = fixture.store.snapshot()
    prior = {
        artifact_type: next(
            artifact
            for artifact in before["artifacts"].values()
            if artifact["artifact_type"] == artifact_type
            and artifact["owner_id"] == "seg-001"
            and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        )
        for artifact_type in ("ANIMATIC", "FFMPEG_REPORT")
    }

    rebuilt = build_animatic(
        fixture.store,
        "seg-001",
        "replacement-animatic",
        "test",
    )

    after = fixture.store.snapshot()
    current = [
        artifact
        for artifact in after["artifacts"].values()
        if artifact["artifact_type"] in {"ANIMATIC", "FFMPEG_REPORT"}
        and artifact["owner_id"] == "seg-001"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    assert len(current) == 2
    assert {artifact["artifact_type"] for artifact in current} == {
        "ANIMATIC",
        "FFMPEG_REPORT",
    }
    assert all(
        after["artifacts"][artifact["artifact_id"]]["status"] == "SUPERSEDED"
        for artifact in prior.values()
    )
    assert rebuilt.data["path"].endswith("/animatic.v02.mp4")


def test_animatic_ffmpeg_failure_is_atomic(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(fixture, command_prefix="red-ffmpeg-failure-board")
    with pytest.raises(CommandFailure, match="FFMPEG_FAILED"):
        build_animatic(
            fixture.store,
            "seg-001",
            "red-ffmpeg-failure",
            "test",
            ffmpeg_bin="definitely-not-a-real-ffmpeg-binary",
        )
    assert not _events_for(fixture.root, "red-ffmpeg-failure")
    assert not (
        fixture.episode_root / "04_storyboards" / "seg-001" / "animatic.mp4"
    ).exists()
    assert not [
        artifact
        for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] in {"ANIMATIC", "FFMPEG_REPORT"}
    ]


@pytest.mark.parametrize("dry_run", [False, True])
def test_seedance_invalid_audio_precheck_is_atomic(
    prechecked_storyboard_project: WorkflowFixture,
    dry_run: bool,
):
    from ai_manga_workflow.kernel.models import EventDraft

    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    segment = dict(snapshot["segments"]["seg-001"])
    segment["audio_intent"] = {
        "mode": "separate_tts",
        "dialogue": "",
        "environment": "雨",
        "sfx": "脚步",
        "music": "紧张",
    }
    fixture.store.commit(
        f"red-invalid-audio-segment-{dry_run}",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": segment},
            ),
        ),
    )
    before = fixture.store.snapshot()
    command_id = f"red-invalid-audio-package-{dry_run}"
    with pytest.raises(CommandFailure, match="INVALID_AUDIO_INTENT|INVALID_INPUT"):
        build_seedance_package(
            fixture.store,
            "seg-001",
            command_id,
            "test",
            dry_run=dry_run,
        )
    after = ProjectStore(fixture.root).snapshot()
    assert not _events_for(fixture.root, command_id)
    assert not (
        fixture.episode_root / "05_seedance_tasks" / "seg-001"
    ).exists()
    assert after["segments"]["seg-001"]["current_phase"] == before["segments"][
        "seg-001"
    ]["current_phase"]
    assert not [
        artifact
        for artifact in after["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_TASK"
    ]


def test_segment_plan_rejects_missing_native_audio_mode():
    row = _segment()
    row["audio_intent"].pop("mode")
    with pytest.raises(CommandFailure, match="INVALID_AUDIO_INTENT"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [row]},
            {
                **_project(),
                "approved_asset_ids": ["char-1", "loc-1"],
            },
        )


def test_seedance_package_safely_infers_legacy_structured_native_audio(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    segment = dict(snapshot["segments"]["seg-001"])
    segment["audio_intent"] = {
        "environment_sound": ["雨声"],
        "action_sound": ["脚步"],
        "allowed_character_vocalizations": {"hero": ["嗯"]},
        "prohibited_sound": ["额外对白"],
        "generated_background_music": False,
        "subtitles": False,
        "narration": False,
    }
    fixture.store.commit(
        "red-legacy-structured-audio-segment",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": segment},
            ),
        ),
    )

    result = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-legacy-structured-audio-package",
        "test",
    )

    package = json.loads(
        (
            fixture.root
            / result.data["package_root"]
            / "segment.json"
        ).read_text(encoding="utf-8")
    )
    assert package["audio_intent"]["mode"] == "native_audio_video"
    assert package["audio_intent"]["generated_background_music"] is False
    assert package["audio_intent"]["subtitles"] is False
    assert package["audio_intent"]["narration"] is False
    prompt = (
        fixture.root
        / result.data["package_root"]
        / "prompt.md"
    ).read_text(encoding="utf-8")
    operator_guide = (
        fixture.root
        / result.data["package_root"]
        / "operator_guide.md"
    ).read_text(encoding="utf-8")
    for text in (prompt, operator_guide):
        assert "不生成背景音乐" in text
        assert "不生成字幕" in text
        assert "不生成旁白" in text
        assert "仅生成 audio_intent 中声明的环境音、动作音效和限定角色发声" in text


def test_seedance_package_rejects_incomplete_legacy_audio_intent(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    segment = dict(snapshot["segments"]["seg-001"])
    segment["audio_intent"] = {
        "environment_sound": ["雨声"],
        "action_sound": ["脚步"],
        "allowed_character_vocalizations": {"hero": ["嗯"]},
        "prohibited_sound": ["额外对白"],
        "generated_background_music": False,
        "subtitles": False,
    }
    fixture.store.commit(
        "red-incomplete-legacy-audio-segment",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": segment},
            ),
        ),
    )

    with pytest.raises(CommandFailure, match="INVALID_AUDIO_INTENT"):
        build_seedance_package(
            fixture.store,
            "seg-001",
            "red-incomplete-legacy-audio-package",
            "test",
        )


def test_seedance_package_manifest_binds_exact_six_files_and_all_inputs(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    result = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-package-manifest",
        "test",
    )
    root = fixture.root / result.data["package_root"]
    assert {path.name for path in root.iterdir() if path.is_file()} == {
        "segment.json",
        "prompt.md",
        "references.csv",
        "continuity.md",
        "operator_guide.md",
        "precheck.json",
    }
    precheck = json.loads((root / "precheck.json").read_text(encoding="utf-8"))
    assert precheck["status"] == "PASS"
    assert set(precheck["package_manifest"]["files"]) == {
        "segment.json",
        "prompt.md",
        "references.csv",
        "continuity.md",
        "operator_guide.md",
        "precheck.json",
    }
    assert precheck["package_manifest"]["aggregate_sha256"]
    bindings = precheck["bindings"]
    assert bindings["segment_plan"]["artifact_id"]
    assert bindings["segment_plan"]["sha256"]
    assert bindings["segment_manifest_sha256"]
    assert bindings["storyboard"]["artifact_id"]
    assert bindings["storyboard"]["sha256"]
    assert len(bindings["panels"]) == fixture.segment.panel_count
    assert bindings["storyboard_approval"]["approval_id"]
    task = next(
        artifact
        for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_TASK"
    )
    durable_manifest = task["media_metadata"]["formal_package_manifest"]
    assert set(durable_manifest["files"]) == set(PACKAGE_NAMES)
    for name in PACKAGE_NAMES:
        assert durable_manifest["files"][name] == file_sha256(root / name)
    assert durable_manifest["aggregate_sha256"]
    assert precheck_seedance_package(fixture.store, "seg-001").ok


def test_seedance_new_command_supersedes_prior_derivative(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    first = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-package-rebuild-v1",
        "test",
    )
    first_root = fixture.root / first.data["package_root"]
    first_hashes = {
        path.name: file_sha256(path)
        for path in first_root.iterdir()
        if path.is_file()
    }

    second = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-package-rebuild-v2",
        "test",
    )

    snapshot = fixture.store.snapshot()
    assert snapshot["artifacts"][first.data["artifact_id"]]["status"] == (
        "SUPERSEDED"
    )
    assert snapshot["artifacts"][second.data["artifact_id"]]["status"] == (
        "VALIDATED"
    )
    assert second.data["package_root"].endswith("/v02")
    assert {
        path.name: file_sha256(path)
        for path in first_root.iterdir()
        if path.is_file()
    } == first_hashes
    assert precheck_seedance_package(fixture.store, "seg-001").ok
    assert fixture.store.validate().ok


@pytest.mark.parametrize(
    "tamper",
    ["precheck", "references", "extra", "srt"],
)
def test_seedance_precheck_and_replay_reject_every_package_tamper(
    prechecked_storyboard_project: WorkflowFixture,
    tamper: str,
):
    fixture = prechecked_storyboard_project
    result = build_seedance_package(
        fixture.store,
        "seg-001",
        f"red-package-tamper-{tamper}",
        "test",
    )
    root = fixture.root / result.data["package_root"]
    if tamper == "precheck":
        (root / "precheck.json").write_text("not-json", encoding="utf-8")
    elif tamper == "references":
        (root / "references.csv").write_text(
            "panel_id,path,sha256\npanel-001,project.json,"
            f"{file_sha256(fixture.root / 'project.json')}\n",
            encoding="utf-8",
        )
    elif tamper == "extra":
        (root / "extra.txt").write_text("extra", encoding="utf-8")
    else:
        (root / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n")

    assert not precheck_seedance_package(fixture.store, "seg-001").ok
    with pytest.raises(CommandFailure, match="HASH|CONFLICT|changed"):
        build_seedance_package(
            fixture.store,
            "seg-001",
            f"red-package-tamper-{tamper}",
            "test",
        )


def test_seedance_replay_rejects_changed_segment_actor_or_dry_run(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    build_seedance_package(
        fixture.store,
        "seg-001",
        "red-package-payload",
        "test",
    )
    for segment_id, actor, dry_run in (
        ("different-segment", "test", False),
        ("seg-001", "other", False),
        ("seg-001", "test", True),
    ):
        with pytest.raises(CommandFailure, match="CONFLICT"):
            build_seedance_package(
                fixture.store,
                segment_id,
                "red-package-payload",
                actor,
                dry_run=dry_run,
            )


def test_segment_plan_completion_recovers_publication_gap(
    approved_visual_project: WorkflowFixture,
    monkeypatch,
):
    fixture = approved_visual_project
    run = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-segment-recovery-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)
    _interrupt_event_publication_once(monkeypatch, "segment publication gap")
    with pytest.raises(OSError, match="segment publication gap"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "red-segment-recovery-complete",
            "test",
        )
    assert not _events_for(fixture.root, "red-segment-recovery-complete")

    recovered = complete_stage(
        ProjectStore(fixture.root),
        run.data["run_id"],
        output,
        "red-segment-recovery-complete",
        "test",
    )
    assert recovered.data["artifacts"]
    assert ProjectStore(fixture.root).snapshot()["episodes"]["ep001"][
        "segment_order"
    ] == ["seg-001"]
    assert len(_events_for(fixture.root, "red-segment-recovery-complete")) == 6


def test_storyboard_completion_recovers_rewritten_publication_gap(
    approved_segment_project: WorkflowFixture,
    monkeypatch,
):
    fixture = approved_segment_project
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        "red-storyboard-recovery-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    for number in (1, 2):
        write_valid_png_fixture(output / "panels" / f"panel_{number:03d}.png")
    write_valid_png_fixture(output / "contact_sheet.png")
    (output / "storyboard.json").write_text(
        json.dumps(
            {
                "segment_id": "seg-001",
                **sequential_storyboard(
                    fixture.segment,
                    ["panels/panel_001.png", "panels/panel_002.png"],
                    fixture.asset_hashes,
                ),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _interrupt_event_publication_once(monkeypatch, "storyboard publication gap")
    with pytest.raises(OSError, match="storyboard publication gap"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "red-storyboard-recovery-complete",
            "test",
        )
    assert not _events_for(fixture.root, "red-storyboard-recovery-complete")

    recovered = complete_stage(
        ProjectStore(fixture.root),
        run.data["run_id"],
        output,
        "red-storyboard-recovery-complete",
        "test",
    )
    panels = [
        artifact
        for artifact in recovered.data["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD_PANEL"
    ]
    assert len(panels) == fixture.segment.panel_count
    assert len(_events_for(fixture.root, "red-storyboard-recovery-complete")) == 6


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="real FFmpeg fixture unavailable"
)
def test_animatic_recovers_publication_gap(
    approved_segment_project: WorkflowFixture,
    monkeypatch,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(fixture, command_prefix="red-animatic-board")
    _interrupt_event_publication_once(monkeypatch, "animatic publication gap")
    with pytest.raises(OSError, match="animatic publication gap"):
        build_animatic(
            fixture.store,
            "seg-001",
            "red-animatic-recovery",
            "test",
        )
    assert not _events_for(fixture.root, "red-animatic-recovery")
    pending_report = ProjectStore(fixture.root).validate()
    assert pending_report.ok, pending_report.errors
    assert not [
        path
        for path in (fixture.root / "staging" / "ffmpeg").rglob("*")
        if path.is_file() and path.name == "inputs.txt"
    ]

    recovered = build_animatic(
        ProjectStore(fixture.root),
        "seg-001",
        "red-animatic-recovery",
        "test",
    )
    assert (fixture.root / recovered.data["path"]).is_file()
    assert len(_events_for(fixture.root, "red-animatic-recovery")) == 3


def test_seedance_package_recovers_publication_gap(
    prechecked_storyboard_project: WorkflowFixture,
    monkeypatch,
):
    fixture = prechecked_storyboard_project
    _interrupt_event_publication_once(monkeypatch, "package publication gap")
    with pytest.raises(OSError, match="package publication gap"):
        build_seedance_package(
            fixture.store,
            "seg-001",
            "red-package-recovery",
            "test",
        )
    assert not _events_for(fixture.root, "red-package-recovery")

    recovered = build_seedance_package(
        ProjectStore(fixture.root),
        "seg-001",
        "red-package-recovery",
        "test",
    )
    assert precheck_seedance_package(fixture.store, "seg-001").ok
    assert len(_events_for(fixture.root, "red-package-recovery")) == 2
    assert (fixture.root / recovered.data["package_root"]).is_dir()


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="real FFmpeg fixture unavailable",
)
def test_build_animatic_uses_real_pngs_and_has_no_audio_stream(tmp_path):
    fixture = approved_segment_project.__wrapped__(
        approved_visual_project.__wrapped__(tmp_path)
    )
    _complete_storyboard_stage(fixture, command_prefix="real-ffmpeg-board")
    result = build_animatic(
        fixture.store,
        "seg-001",
        "real-ffmpeg-animatic",
        "test",
    )
    output = fixture.root / result.data["path"]
    assert output.is_file()
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert probe.returncode == 0 and not probe.stdout.strip()
    duration_probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    expected_duration = fixture.store.snapshot()["segments"]["seg-001"][
        "target_duration_seconds"
    ]
    assert duration_probe.returncode == 0
    assert abs(float(duration_probe.stdout.strip()) - expected_duration) <= 0.05


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="real FFmpeg fixture unavailable"
)
def test_stage_complete_canonical_pipeline_is_directly_seedance_precheckable(tmp_path):
    from tests.helpers import (
        approved_visual_project,
        approved_segment_project,
        prechecked_storyboard_project as fixture_builder,
    )
    from ai_manga_workflow.services.seedance import (
        build_seedance_package,
        precheck_seedance_package,
    )

    visual = approved_visual_project.__wrapped__(tmp_path)
    planned = approved_segment_project.__wrapped__(visual)
    fixture = fixture_builder.__wrapped__(planned)
    package = build_seedance_package(
        fixture.store, "seg-001", "fixture-seedance", "test"
    )
    assert precheck_seedance_package(fixture.store, "seg-001").ok
    assert not list((fixture.root / package.data["package_root"]).rglob("*.srt"))
