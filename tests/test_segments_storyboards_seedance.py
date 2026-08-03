from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import EventDraft
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.approvals import record_approval
from ai_manga_workflow.services.seedance import (
    PACKAGE_NAMES,
    _safe_reference_name,
    build_seedance_package,
    precheck_seedance_package,
)
from ai_manga_workflow.services.segments import (
    register_segment_plan,
    recommend_panel_count,
    validate_segment_plan,
)
from ai_manga_workflow.services.stages import complete_stage, prepare_stage
from ai_manga_workflow.services.storyboards import validate_storyboard
from tests.helpers import (
    WorkflowFixture,
    approved_segment_project,
    approved_visual_project,
    prechecked_storyboard_project as _prechecked_storyboard_project_builder,
    project_with_script_review_artifact,
    json_stdout,
    run_cli,
    segment_plan,
    segment_review_json,
    storyboard_review_json,
    sequential_storyboard,
    temporal_progress_state,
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
    return {"seedance_allowed_durations_seconds": list(range(4, 16))}


def _segment(panel_count: int = 2) -> dict:
    return {
        "segment_id": "seg-001",
        "order": 1,
        "target_duration_seconds": max(4, panel_count),
        "panel_count": panel_count,
        "story_beats": [f"beat-{i}" for i in range(panel_count)],
        "rhythm_plan": [
            {"duration_seconds": 0.5 if index < panel_count else max(4, panel_count) - 0.5 * (panel_count - 1), "narrative_function": "完成变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None}
            for index in range(1, panel_count + 1)
        ],
        "dialogue_intent": "短句",
        "visual_continuity": "雨夜",
        "entry_state": "街头",
        "exit_state": "巷口",
        "character_asset_ids": ["char-1"],
        "location_asset_ids": ["loc-1"],
        "prop_asset_ids": [],
    }


def test_segment_plan_needs_no_audio_plan_and_accepts_variable_duration():
    project = {
        "seedance_allowed_durations_seconds": [9.0],
        "approved_visual_assets": {"character-phibee", "location-panda"},
    }
    data = {
        "episode_id": "ep001",
        "segments": [{
            "segment_id": "seg-001",
            "order": 1,
            "target_duration_seconds": 9,
            "panel_count": 2,
            "story_beats": ["建立场景", "角色反应"],
            "dialogue_intent": "菲比啾比只说自己的名字",
            "visual_continuity": "真实熊猫基地，二维角色保持原画风",
            "entry_state": "戴帽",
            "exit_state": "摘帽",
            "character_asset_ids": ["character-phibee"],
            "location_asset_ids": ["location-panda"],
            "prop_asset_ids": [],
        }],
    }

    data["segments"][0]["rhythm_plan"] = [
        {"duration_seconds": 4.5, "narrative_function": "建立状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": 4.5, "narrative_function": "完成变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ]
    (segment,) = validate_segment_plan(data, project, 9)

    assert segment.target_duration_seconds == 9.0
    assert not hasattr(segment, "audio_" + "intent")
    assert segment.full_auto_redraws_used == 0
    assert segment.panel_auto_redraws_used == {}


def _panel(index: int, *, image_index: int | None = None) -> dict:
    start = float((index - 1) * 2)
    end = start + 2.0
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
        "temporal_plan": {"start_seconds": start, "end_seconds": end, "information_points": [{"information_point_id": f"point-{index}", "phase": "result", "start_seconds": start, "end_seconds": end, "visible_change": "角色完成可见状态变化", "causal_link": "前一状态导致动作", "audio_visual_link": "落脚对应脚步声", "progress_state": temporal_progress_state(changed=("object_state",))}], "result_information_point_id": f"point-{index}", "intentional_hold": None},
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
    (root / "segment_review.json").write_text(
        json.dumps(segment_review_json(), ensure_ascii=False), encoding="utf-8"
    )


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
    (output / "storyboard_review.json").write_text(
        json.dumps(storyboard_review_json()), encoding="utf-8"
    )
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
    result = validate_segment_plan(plan, project, max(4, count))
    assert result[0].panel_count == count


@pytest.mark.parametrize("count", [0, 5, 7, 8, 10])
def test_validate_segment_plan_rejects_illegal_panel_counts(count: int):
    with pytest.raises(CommandFailure, match="INVALID_PANEL_COUNT"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [_segment(count)]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
            max(4, count),
        )


def test_segment_plan_requires_contiguous_states_and_orders():
    second = _segment(1)
    second.update({"segment_id": "seg-002", "order": 2, "entry_state": "different"})
    with pytest.raises(CommandFailure, match="CONTINUITY"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [_segment(1), second]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
            8,
        )


def test_storyboard_rejects_candidate_label_independently():
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        4,
    )[0]
    panels = [_panel(1), _panel(2)]
    panels[0]["candidate_label"] = "A"
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard(
            {"segment_id": "seg-001", "panels": panels},
            segment,
            {"a"},
            root=Path("storyboard"),
        )


def test_storyboard_rejects_duplicate_sequence_independently():
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        4,
    )[0]
    panels = [_panel(1), _panel(2)]
    panels[1]["sequence_index"] = 1
    with pytest.raises(CommandFailure, match="INVALID_STORYBOARD_SEQUENCE"):
        validate_storyboard(
            {"segment_id": "seg-001", "panels": panels},
            segment,
            {"a"},
            root=Path("storyboard"),
        )


@pytest.mark.parametrize("unknown_location", ["root", "panel"])
def test_storyboard_validator_rejects_unknown_fields(unknown_location: str):
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        4,
    )[0]
    data = {"segment_id": "seg-001", "panels": [_panel(1), _panel(2)]}
    if unknown_location == "root":
        data["unapproved_extension"] = "smuggled"
    else:
        data["panels"][0]["unapproved_extension"] = "smuggled"

    with pytest.raises(CommandFailure) as error:
        validate_storyboard(data, segment, {"a"}, root=Path("storyboard"))
    assert error.value.error_code == "INVALID_STORYBOARD_SEQUENCE"


def test_recommend_panel_count_splits_more_than_nine_beats():
    assert recommend_panel_count(5) == 6
    with pytest.raises(CommandFailure, match="More than nine beats"):
        recommend_panel_count(10)


@pytest.mark.parametrize("duration", [0, -1, 3, 16])
def test_segment_plan_rejects_nonpositive_unlisted_or_overlong_duration(duration):
    data = _segment()
    data["target_duration_seconds"] = duration
    with pytest.raises(CommandFailure, match="INVALID_SEGMENT_DURATION"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [data]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
            4,
        )


def test_segment_plan_rejects_unknown_canonical_asset():
    data = _segment()
    data["prop_asset_ids"] = ["unknown"]
    with pytest.raises(CommandFailure, match="UNAPPROVED_VISUAL_ASSET"):
        validate_segment_plan(
            {"episode_id": "ep001", "segments": [data]},
            {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
            4,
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
    assert set(contract) == {"segments.json", "segment_review.md", "segment_review.json"}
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
        "rhythm_plan",
        "dialogue_intent",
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
    assert packet["episode_target_duration_seconds"] == 15.0
    assert contract["segments.json"]["constraints"]["allowed_durations_seconds"]
    assert "dynamic" in contract["segments.json"]["constraints"]["episode_duration_allocation"]
    rhythm = contract["segments.json"]["rhythm_plan_contract"]
    assert rhythm["duration_seconds"] == {
        "positive": True, "increment_seconds": 0.5,
        "sum_equals": "target_duration_seconds",
    }
    assert rhythm["required_information_points"] == {"type": "integer", "minimum": 1}
    assert rhythm["result_target_phase"] == ["middle", "late", "end"]
    assert set(rhythm["intentional_hold"]["required_fields"]) == {
        "purpose", "duration_seconds", "before_state", "after_state"
    }
    review_contract = contract["segment_review.json"]
    assert set(review_contract["issue_contract"]["required_fields"]) == {
        "issue_id", "code", "evidence"
    }
    assert review_contract["suggestion_contract"]["count_per_issue"] == [2, 3]
    assert review_contract["dialogue_estimate_contract"]["visible_reaction_seconds"] == {"minimum": 0.3, "maximum": 1.0}
    assert review_contract["dialogue_estimate_contract"]["allocated_seconds"] == "at_least_estimated_speech_plus_visible_reaction"
    assert review_contract["special_issue_routing"] == {
        "codes": ["EPISODE_UNDERWRITTEN", "EPISODE_OVERLOADED"],
        "upstream_owner": "script",
        "status": "BLOCKED_BY_USER_AUTHORIZATION",
    }
    assert packet["professional_identity"] == "短篇叙事节奏导演兼剪辑师"
    assert packet["skill_input_hashes"]
    assert contract["segment_review.md"]["required_checks"] == [
        "duration",
        "continuity",
        "approved_asset_ids",
        "dialogue",
        "dialogue_feasibility",
        "location_specificity",
    ]


def test_segment_stage_rejects_invalid_machine_readable_review_before_registration(
    approved_visual_project: WorkflowFixture,
):
    run = prepare_stage(
        approved_visual_project.store,
        "segment_plan",
        "episode",
        "ep001",
        "red-invalid-segment-review-prepare",
        "test",
    )
    output = approved_visual_project.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)
    (output / "segment_review.json").write_text(
        json.dumps({"status": "PASS"}, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(CommandFailure, match="INVALID_SEGMENT_REVIEW"):
        complete_stage(
            approved_visual_project.store,
            run.data["run_id"],
            output,
            "red-invalid-segment-review-complete",
            "test",
        )
    assert not _events_for(
        approved_visual_project.root, "red-invalid-segment-review-complete"
    )


def test_direct_segment_registration_passes_approved_episode_target(
    approved_visual_project: WorkflowFixture,
    tmp_path: Path,
    monkeypatch,
):
    import ai_manga_workflow.services.segments as segments_service

    source = approved_visual_project.root / "staging" / "direct-target" / "segments.json"
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps(segment_plan(), ensure_ascii=False), encoding="utf-8")
    observed: list[float] = []
    original = segments_service.validate_segment_plan

    def capture(data, project, target):
        observed.append(target)
        return original(data, project, target)

    monkeypatch.setattr(segments_service, "validate_segment_plan", capture)
    register_segment_plan(
        approved_visual_project.store,
        source,
        "ep001",
        "red-direct-target",
        "test",
    )
    assert observed == [15.0]
    snapshot = approved_visual_project.store.snapshot()
    assert snapshot["segments"]["seg-001"]["rhythm_plan"] == segment_plan()["segments"][0]["rhythm_plan"]


def test_normal_segment_completion_passes_approved_episode_target(
    approved_visual_project: WorkflowFixture,
    monkeypatch,
):
    import ai_manga_workflow.services.segments as segments_service

    observed: list[float] = []
    original = segments_service.validate_segment_plan

    def capture(data, project, target):
        observed.append(target)
        return original(data, project, target)

    monkeypatch.setattr(segments_service, "validate_segment_plan", capture)
    run = prepare_stage(
        approved_visual_project.store, "segment_plan", "episode", "ep001",
        "red-normal-target-prepare", "test",
    )
    output = approved_visual_project.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)
    complete_stage(
        approved_visual_project.store, run.data["run_id"], output,
        "red-normal-target-complete", "test",
    )
    assert observed == [15.0]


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
        "temporal_plan",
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

    run = next(
        run
        for run in snapshot["agent_runs"].values()
        if run["task_type"] == "storyboard"
        and run.get("scope") == {"type": "segment", "id": "seg-002"}
    )
    packet = json.loads(
        (fixture.root / run["task_packet_path"]).read_text(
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
        "STORYBOARD_GRID",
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
        4,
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
        "reference_name": "菲比啾比",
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
            "reference_name": "菲比啾比",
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
        if item["asset_type"] == "character":
            assert artifact["media_metadata"]["reference_name"] == item["reference_name"]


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


def test_seedance_prompt_and_review_use_exact_local_prompt_artifacts(
    prechecked_storyboard_project: WorkflowFixture,
    monkeypatch,
):
    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    storyboard = next(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "STORYBOARD"
    )
    panels = json.loads(
        (fixture.root / storyboard["relative_path"]).read_text(encoding="utf-8")
    )["panels"]
    hero = next(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["media_metadata"]["asset_type"] == "character"
    )
    source = {
        "schema_version": "3.0",
        "segment_id": "seg-001",
        "duration_seconds": fixture.segment.target_duration_seconds,
        "scene": "雨夜街头",
        "atmosphere_and_quality": {
            "style_core": "写实背景与二维角色融合",
            "visual_tone": "自然夜景光与真实景深",
            "color_and_lighting": "低饱和冷色调，暗部保留细节",
        },
        "characters": [{
            "name": hero["media_metadata"]["reference_name"],
            "visual_asset_id": hero["artifact_id"],
            "fixed_traits": hero["media_metadata"]["fixed_traits"],
        }],
        "shots": [
            {"shot_number": index, "panel_id": panel["panel_id"], "start_seconds": panel["temporal_plan"]["start_seconds"], "end_seconds": panel["temporal_plan"]["end_seconds"], "shot_size": "中景" if index == 1 else "近景", "composition": "角色从画面左侧进入" if index == 1 else "角色回头，背景保持雨夜街道", "camera": "固定机位" if index == 1 else "轻微推近", "beats": [{"kind": "action", "character": "菲比啾比", "description": "走入画面" if index == 1 else "回头观察", "information_point_ids": [point["information_point_id"] for point in panel["temporal_plan"]["information_points"]]}]}
            for index, panel in enumerate(panels, 1)
        ],
    }
    prepared = prepare_stage(
        fixture.store,
        "seedance_prompt",
        "segment",
        "seg-001",
        "seedance-prompt-prepare",
        "test",
    )
    packet = json.loads((fixture.root / prepared.data["task_packet_path"]).read_text(encoding="utf-8"))
    assert "Path(task_json).parents[2]" in packet["path_resolution"]
    assert packet["professional_identity"] == "Seedance视听提示词导演"
    assert packet["skill_version"] == "1.2.0"
    assert packet["character_bindings"] == [{
        "artifact_id": hero["artifact_id"],
        "logical_asset_id": hero["media_metadata"]["asset_id"],
        "reference_name": hero["media_metadata"]["reference_name"],
        "fixed_traits": hero["media_metadata"]["fixed_traits"],
        "relative_path": hero["relative_path"],
        "sha256": hero["sha256"],
    }]
    assert set(packet["skill_inputs"]) == set(packet["skill_input_hashes"])
    assert packet["output_contract"]["prompt_source.json"]["schema_version"] == "3.0"
    assert packet["output_contract"]["prompt_source.json"]["required_atmosphere_fields"] == [
        "style_core", "visual_tone", "color_and_lighting",
    ]
    assert packet["output_contract"]["prompt_source.json"]["required_character_fields"] == [
        "name", "visual_asset_id", "fixed_traits",
    ]
    assert packet["output_contract"]["prompt_source.json"]["character_contract"] == {
        "fixed_traits_type": "ordered list of non-empty strings",
        "binding": "exact equality with bound approved VISUAL_ASSET.media_metadata.fixed_traits",
        "empty_compile": "外观以当前批准角色图为唯一依据",
    }
    assert packet["output_contract"]["Seedance提示词.txt"]["required_shot_labels"] == [
        "景别", "构图", "运镜手法", "画面内容",
    ]
    assert {fixture.store.snapshot()["artifacts"][artifact_id]["artifact_type"] for artifact_id in packet["locked_input_artifact_ids"].values()} >= {
        "SEGMENT_PLAN", "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_PANEL", "VISUAL_ASSET",
    }
    output = fixture.root / prepared.data["allowed_output_root"]
    output.mkdir(parents=True)
    (output / "prompt_source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt
    (output / "Seedance提示词.txt").write_bytes(compile_seedance_prompt(source).encode("utf-8"))
    prompt_completed = complete_stage(
        fixture.store, prepared.data["run_id"], output, "seedance-prompt-complete", "test"
    )
    artifacts = prompt_completed.data["artifacts"]
    source_artifact = next(value for value in artifacts.values() if value["artifact_type"] == "SEEDANCE_PROMPT_SOURCE")
    prompt_artifact = next(value for value in artifacts.values() if value["artifact_type"] == "SEEDANCE_PROMPT")
    assert (fixture.root / prompt_artifact["relative_path"]).read_bytes() == compile_seedance_prompt(source).encode("utf-8")

    review_prepared = prepare_stage(
        fixture.store, "seedance_review", "segment", "seg-001", "seedance-review-prepare", "test"
    )
    review_packet = json.loads((fixture.root / review_prepared.data["task_packet_path"]).read_text(encoding="utf-8"))
    assert review_packet["professional_identity"] == "独立成片节奏审查导演兼生成可行性审查员"
    assert review_packet["skill_version"] == "1.2.0"
    assert set(review_packet["skill_inputs"]) == set(review_packet["skill_input_hashes"])
    assert review_packet["output_contract"]["prompt_review.json"]["upstream_gate_routing"] == {
        "script": "SCRIPT_GATE", "segment_plan": "SEGMENT_GATE",
        "storyboard": "STORYBOARD_GATE", "seedance_prompt": "STORYBOARD_GATE",
    }
    locked = review_packet["locked_input_artifact_ids"]
    assert {fixture.store.snapshot()["artifacts"][artifact_id]["artifact_type"] for artifact_id in locked.values()} >= {
        "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_PANEL", "VISUAL_ASSET",
        "SEEDANCE_PROMPT_SOURCE", "SEEDANCE_PROMPT",
    }
    grid = next(
        fixture.store.snapshot()["artifacts"][artifact_id]
        for artifact_id in locked.values()
        if fixture.store.snapshot()["artifacts"][artifact_id]["artifact_type"] == "STORYBOARD_GRID"
    )
    review = {
        "status": "PASS",
        "prompt_artifact_id": prompt_artifact["artifact_id"], "prompt_sha256": prompt_artifact["sha256"],
        "grid_artifact_id": grid["artifact_id"], "grid_sha256": grid["sha256"],
        "character_hashes": {hero["artifact_id"]: hero["sha256"]},
        "shot_mappings": source_artifact["media_metadata"]["shot_bindings"],
        "estimated_result_position": 0.8, "longest_no_progress_seconds": 0.5,
        "last_effective_change_before_end": 0.5, "repeated_motion_risk": False,
        "audio_visual_causality": "动作与声音有可见因果", "upstream_owner": "seedance_prompt",
        "issues": [], "suggestions": [],
    }
    review_output = fixture.root / review_prepared.data["allowed_output_root"]
    review_output.mkdir(parents=True)
    (review_output / "prompt_review.json").write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    completed_review = complete_stage(
        fixture.store, review_prepared.data["run_id"], review_output, "seedance-review-complete", "test"
    )
    assert any(value["artifact_type"] == "SEEDANCE_PROMPT_REVIEW" for value in completed_review.data["artifacts"].values())
    replay = complete_stage(
        fixture.store, prepared.data["run_id"], output, "seedance-prompt-complete", "test"
    )
    assert replay.data["artifacts"] == prompt_completed.data["artifacts"]

    non_pass_prepared = prepare_stage(
        fixture.store, "seedance_review", "segment", "seg-001", "seedance-review-nonpass-prepare", "test"
    )
    non_pass_output = fixture.root / non_pass_prepared.data["allowed_output_root"]
    non_pass_output.mkdir(parents=True)
    non_pass_review = {
        **review, "status": "NEEDS_PANEL_REDRAW", "upstream_owner": "storyboard",
        "issues": [{"issue_id": "issue-001", "code": "TAIL_DEAD_ZONE", "evidence": "尾部重复追跑"}],
        "suggestions": [
            {"suggestion_id": "s-001", "issue_id": "issue-001", "insertion_stage": "storyboard", "visible_change": "帽子擦过水洼改变方向", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "保持出口", "story_impact": "不改变结果"},
            {"suggestion_id": "s-002", "issue_id": "issue-001", "insertion_stage": "storyboard", "visible_change": "角色伸手追近", "resolved_gap_seconds": 1.0, "estimated_time_cost_seconds": 1.0, "continuity_impact": "保持入口", "story_impact": "不改变结果"},
        ],
    }
    (non_pass_output / "prompt_review.json").write_text(
        json.dumps(non_pass_review, ensure_ascii=False), encoding="utf-8"
    )
    non_pass = complete_stage(
        fixture.store, non_pass_prepared.data["run_id"], non_pass_output,
        "seedance-review-nonpass-complete", "test",
    )
    non_pass_metadata = next(iter(non_pass.data["artifacts"].values()))["media_metadata"]
    assert non_pass_metadata["review_status"] == "NEEDS_PANEL_REDRAW"
    assert non_pass_metadata["upstream_owner"] == "storyboard"
    assert non_pass_metadata["upstream_gate"] == "STORYBOARD_GATE"

    recovery_prepared = prepare_stage(
        fixture.store, "seedance_prompt", "segment", "seg-001", "seedance-prompt-recovery-prepare", "test"
    )
    recovery_output = fixture.root / recovery_prepared.data["allowed_output_root"]
    recovery_output.mkdir(parents=True)
    (recovery_output / "prompt_source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    (recovery_output / "Seedance提示词.txt").write_bytes(compile_seedance_prompt(source).encode("utf-8"))
    _interrupt_event_publication_once(monkeypatch, "seedance prompt publication gap")
    with pytest.raises(OSError, match="seedance prompt publication gap"):
        complete_stage(
            fixture.store, recovery_prepared.data["run_id"], recovery_output,
            "seedance-prompt-recovery-complete", "test",
        )
    import ai_manga_workflow.services.seedance_prompts as prompts_service
    from ai_manga_workflow.kernel.models import ValidationIssue, ValidationReport
    original_source_validator = prompts_service.validate_prompt_source
    monkeypatch.setattr(
        prompts_service, "validate_prompt_source",
        lambda *_args: ValidationReport((ValidationIssue("INVALID_INPUT", "forced prompt recovery failure", "scene"),)),
    )
    with pytest.raises(CommandFailure, match="forced prompt recovery failure"):
        complete_stage(
            ProjectStore(fixture.root), recovery_prepared.data["run_id"], recovery_output,
            "seedance-prompt-recovery-complete", "test",
        )
    assert not _events_for(fixture.root, "seedance-prompt-recovery-complete")
    monkeypatch.setattr(prompts_service, "validate_prompt_source", original_source_validator)
    recovered = complete_stage(
        ProjectStore(fixture.root), recovery_prepared.data["run_id"], recovery_output,
        "seedance-prompt-recovery-complete", "test",
    )
    assert recovered.data["artifacts"]

    recovered_source = next(
        value for value in recovered.data["artifacts"].values()
        if value["artifact_type"] == "SEEDANCE_PROMPT_SOURCE"
    )
    recovered_prompt = next(
        value for value in recovered.data["artifacts"].values()
        if value["artifact_type"] == "SEEDANCE_PROMPT"
    )
    review_recovery_prepared = prepare_stage(
        ProjectStore(fixture.root), "seedance_review", "segment", "seg-001",
        "seedance-review-recovery-prepare", "test",
    )
    review_recovery_output = fixture.root / review_recovery_prepared.data["allowed_output_root"]
    review_recovery_output.mkdir(parents=True)
    review_recovery = {
        **review,
        "prompt_artifact_id": recovered_prompt["artifact_id"],
        "prompt_sha256": recovered_prompt["sha256"],
        "shot_mappings": recovered_source["media_metadata"]["shot_bindings"],
    }
    (review_recovery_output / "prompt_review.json").write_text(
        json.dumps(review_recovery, ensure_ascii=False), encoding="utf-8"
    )
    _interrupt_event_publication_once(monkeypatch, "seedance review publication gap")
    with pytest.raises(OSError, match="seedance review publication gap"):
        complete_stage(
            ProjectStore(fixture.root), review_recovery_prepared.data["run_id"], review_recovery_output,
            "seedance-review-recovery-complete", "test",
        )
    original_review_validator = prompts_service.validate_prompt_review
    monkeypatch.setattr(
        prompts_service, "validate_prompt_review",
        lambda *_args: ValidationReport((ValidationIssue("INVALID_INPUT", "forced review recovery failure", "upstream_owner"),)),
    )
    with pytest.raises(CommandFailure, match="forced review recovery failure"):
        complete_stage(
            ProjectStore(fixture.root), review_recovery_prepared.data["run_id"], review_recovery_output,
            "seedance-review-recovery-complete", "test",
        )
    assert not _events_for(fixture.root, "seedance-review-recovery-complete")
    monkeypatch.setattr(prompts_service, "validate_prompt_review", original_review_validator)
    recovered_review = complete_stage(
        ProjectStore(fixture.root), review_recovery_prepared.data["run_id"], review_recovery_output,
        "seedance-review-recovery-complete", "test",
    )
    assert recovered_review.data["artifacts"]

    stale_prepared = prepare_stage(
        fixture.store, "seedance_prompt", "segment", "seg-001", "seedance-prompt-stale-prepare", "test"
    )
    stale_output = fixture.root / stale_prepared.data["allowed_output_root"]
    stale_output.mkdir(parents=True)
    (stale_output / "prompt_source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    (stale_output / "Seedance提示词.txt").write_bytes(compile_seedance_prompt(source).encode("utf-8"))
    storyboard_path = fixture.root / storyboard["relative_path"]
    storyboard_path.write_bytes(storyboard_path.read_bytes() + b"tampered")
    with pytest.raises(CommandFailure, match="TASK_PACKET_STALE"):
        complete_stage(
            fixture.store, stale_prepared.data["run_id"], stale_output,
            "seedance-prompt-stale-complete", "test",
        )
    assert not _events_for(fixture.root, "seedance-prompt-stale-complete")


def test_prompt_preflight_runs_before_storyboard_but_cannot_satisfy_storyboard_gate(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    prepared = prepare_stage(
        fixture.store,
        "seedance_prompt_preflight",
        "segment",
        "seg-001",
        "prompt-preflight-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / prepared.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    snapshot = fixture.store.snapshot()
    locked_types = {
        snapshot["artifacts"][artifact_id]["artifact_type"]
        for artifact_id in packet["locked_input_artifact_ids"].values()
    }
    assert {"SEGMENT_PLAN", "VISUAL_ASSET"}.issubset(locked_types)
    assert not {
        "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_PANEL"
    }.intersection(locked_types)
    assert packet["professional_identity"] == "Seedance视听提示词导演"
    assert packet["skill_version"] == "1.2.0"
    assert packet["prompt_preflight_bindings"] == [
        {
            "panel_id": "preflight-beat-001",
            "story_beat": "enter",
            "start_seconds": 0.0,
            "end_seconds": 7.5,
            "information_point_ids": ["preflight-beat-001-info-01"],
        },
        {
            "panel_id": "preflight-beat-002",
            "story_beat": "look",
            "start_seconds": 7.5,
            "end_seconds": 15.0,
            "information_point_ids": ["preflight-beat-002-info-01"],
        },
    ]

    hero = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["media_metadata"]["asset_type"] == "character"
    )
    assert packet["character_bindings"] == [{
        "artifact_id": hero["artifact_id"],
        "logical_asset_id": hero["media_metadata"]["asset_id"],
        "reference_name": hero["media_metadata"]["reference_name"],
        "fixed_traits": hero["media_metadata"]["fixed_traits"],
        "relative_path": hero["relative_path"],
        "sha256": hero["sha256"],
    }]
    source = {
        "schema_version": "3.0",
        "segment_id": "seg-001",
        "duration_seconds": 15,
        "scene": "雨夜街头",
        "atmosphere_and_quality": {
            "style_core": "写实背景与二维角色融合",
            "visual_tone": "自然夜景光与真实景深",
            "color_and_lighting": "低饱和冷色调，暗部保留细节",
        },
        "characters": [{
            "name": hero["media_metadata"]["reference_name"],
            "visual_asset_id": hero["artifact_id"],
            "fixed_traits": hero["media_metadata"]["fixed_traits"],
        }],
        "shots": [
            {
                "shot_number": index,
                "panel_id": binding["panel_id"],
                "start_seconds": binding["start_seconds"],
                "end_seconds": binding["end_seconds"],
                "shot_size": "中景",
                "composition": "角色保持在安全构图内",
                "camera": "稳定跟随",
                "beats": [{
                    "kind": "action",
                    "character": "菲比啾比",
                    "description": "走入画面" if index == 1 else "回头观察",
                    "information_point_ids": binding["information_point_ids"],
                }],
            }
            for index, binding in enumerate(
                packet["prompt_preflight_bindings"], 1
            )
        ],
    }
    from ai_manga_workflow.services.seedance_prompts import (
        compile_seedance_prompt,
        validate_prompt_preflight_source,
    )

    report = validate_prompt_preflight_source(
        source,
        snapshot["segments"]["seg-001"],
        [hero],
    )
    assert report.ok
    invalid = json.loads(json.dumps(source))
    invalid["shots"][0]["panel_id"] = "panel-001"
    assert not validate_prompt_preflight_source(
        invalid,
        snapshot["segments"]["seg-001"],
        [hero],
    ).ok

    output = fixture.root / prepared.data["allowed_output_root"]
    output.mkdir(parents=True)
    (output / "prompt_source.json").write_text(
        json.dumps(source, ensure_ascii=False), encoding="utf-8"
    )
    (output / "Seedance提示词.txt").write_bytes(
        compile_seedance_prompt(source).encode("utf-8")
    )
    completed = complete_stage(
        fixture.store,
        prepared.data["run_id"],
        output,
        "prompt-preflight-complete",
        "test",
    )
    assert {
        artifact["artifact_type"]
        for artifact in completed.data["artifacts"].values()
    } == {
        "SEEDANCE_PROMPT_PREFLIGHT_SOURCE",
        "SEEDANCE_PROMPT_PREFLIGHT",
    }
    assert fixture.store.validate().ok

    with pytest.raises(CommandFailure):
        prepare_stage(
            fixture.store,
            "seedance_prompt",
            "segment",
            "seg-001",
            "formal-prompt-still-needs-board",
            "test",
        )
    with pytest.raises(CommandFailure):
        record_approval(
            fixture.store,
            "STORYBOARD_GATE",
            "segment",
            "seg-001",
            "PASS",
            tuple(completed.data["artifacts"]),
            "drafts are not gate evidence",
            "preflight-cannot-pass-gate",
            "test",
        )

    storyboard = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        "storyboard-consumes-preflight",
        "test",
    )
    storyboard_packet = json.loads(
        (fixture.root / storyboard.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    storyboard_types = {
        fixture.store.snapshot()["artifacts"][artifact_id]["artifact_type"]
        for artifact_id in storyboard_packet["locked_input_artifact_ids"].values()
    }
    assert {
        "SEEDANCE_PROMPT_PREFLIGHT_SOURCE",
        "SEEDANCE_PROMPT_PREFLIGHT",
    }.issubset(storyboard_types)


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
    (output / "storyboard_review.json").write_text(
        json.dumps(storyboard_review_json()), encoding="utf-8"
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
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    artifact_ids = tuple(
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact.get("status") in {"DRAFT", "VALIDATED", "APPROVED"}
        and (
            artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == "seg-001"
            and artifact.get("artifact_type") in {
                "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_REVIEW",
                "SEEDANCE_PROMPT", "SEEDANCE_PROMPT_REVIEW",
            }
            or artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("media_metadata", {}).get("asset_id") in fixture.store.snapshot()["segments"]["seg-001"]["character_asset_ids"]
        )
    )
    record_approval(
        fixture.store,
        "STORYBOARD_GATE",
        "episode",
        "ep001",
        "PASS",
        artifact_ids,
        "all active segments approved",
        "red-episode-board-pass",
        "test",
    )

    package = build_seedance_package(
        fixture.store,
        "seg-001",
        "red-episode-package",
        "test",
    )

    assert (fixture.root / package.data["package_root"]).is_dir()
    assert precheck_seedance_package(fixture.store, "seg-001").ok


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
    plan["segments"][0]["target_duration_seconds"] = 4
    plan["segments"][0]["rhythm_plan"] = [
        {"duration_seconds": 2.0, "narrative_function": "建立状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": 2.0, "narrative_function": "完成变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ]
    second = {
        **plan["segments"][0],
        "segment_id": "seg-002",
        "order": 2,
        "entry_state": plan["segments"][0]["exit_state"],
        "exit_state": "roof",
    }
    plan["segments"].append(second)
    second["target_duration_seconds"] = 11
    second["rhythm_plan"] = [
        {"duration_seconds": 5.5, "narrative_function": "建立状态", "required_information_points": 1, "result_target_phase": "middle", "intentional_hold": None},
        {"duration_seconds": 5.5, "narrative_function": "完成变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},
    ]
    output.mkdir(parents=True, exist_ok=True)
    (output / "segments.json").write_text(
        json.dumps(plan, ensure_ascii=False),
        encoding="utf-8",
    )
    (output / "segment_review.md").write_text("ok\n", encoding="utf-8")
    (output / "segment_review.json").write_text(
        json.dumps(segment_review_json(), ensure_ascii=False), encoding="utf-8"
    )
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
    grid_id = next(
        artifact_id for artifact_id, artifact in board["artifacts"].items()
        if artifact["artifact_type"] == "STORYBOARD_GRID"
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
            (board_id, grid_id, review_id),
            "seg-002 is missing",
            "red-incomplete-episode-pass",
            "test",
        )
    assert not _events_for(fixture.root, "red-incomplete-episode-pass")


@pytest.mark.parametrize(
    "mutation",
    ["duplicate_panel_id", "duplicate_path", "swapped_paths"],
)
def test_storyboard_requires_unique_ids_and_exact_ordered_file_mapping(mutation):
    segment = validate_segment_plan(
        {"episode_id": "ep001", "segments": [_segment(2)]},
        {**_project(), "approved_visual_assets": {"char-1", "loc-1"}},
        4,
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
            {"segment_id": "seg-001", "panels": panels},
            segment,
            {"a"},
            root=Path("storyboard"),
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


def test_seedance_package_manifest_binds_exact_lean_operator_files(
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
    assert {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    } == {
        "Seedance提示词.txt",
        "多宫格分镜.png",
        "角色图/菲比啾比.png",
    }
    assert not any(
        path.suffix in {".json", ".csv", ".srt", ".mp4"}
        or path.name in {
            "segment.json",
            "prompt.md",
            "continuity" + ".md",
            "operator_" + "guide.md",
            "precheck" + ".json",
        }
        for path in root.rglob("*")
        if path.is_file()
    )
    assert result.data["package_root"].endswith("/v01")
    task = next(
        artifact
        for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_TASK"
    )
    durable_manifest = task["media_metadata"]["formal_package_manifest"]
    assert set(durable_manifest["files"]) == {
        "Seedance提示词.txt",
        "多宫格分镜.png",
        "角色图/菲比啾比.png",
    }
    for name in durable_manifest["files"]:
        assert durable_manifest["files"][name] == file_sha256(root / name)
    assert durable_manifest["aggregate_sha256"]
    assert precheck_seedance_package(fixture.store, "seg-001").ok


def test_storyboard_grid_is_optional_gate_evidence_and_package_member(
    prechecked_storyboard_project: WorkflowFixture,
):
    fixture = prechecked_storyboard_project
    snapshot = fixture.store.snapshot()
    old_prompt_review = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_PROMPT_REVIEW"
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    )
    old_approval = next(
        approval
        for approval in snapshot["approvals"].values()
        if approval["gate_type"] == "STORYBOARD_GATE"
        and approval["status"] == "APPROVED"
    )
    fixture.store.commit(
        "optional-grid-retire-old-evidence",
        "test",
        (
            EventDraft(
                "ARTIFACT_SUPERSEDED", "artifact",
                old_prompt_review["artifact_id"],
                {"artifact_id": old_prompt_review["artifact_id"]},
            ),
            EventDraft(
                "APPROVAL_STALE", "approval", old_approval["approval_id"],
                {"approval_id": old_approval["approval_id"]},
            ),
        ),
    )

    review_run = prepare_stage(
        fixture.store,
        "seedance_review",
        "segment",
        "seg-001",
        "optional-grid-review-prepare",
        "test",
    )
    packet = json.loads(
        (fixture.root / review_run.data["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    snapshot = fixture.store.snapshot()
    assert "STORYBOARD_GRID" in {
        snapshot["artifacts"][artifact_id]["artifact_type"]
        for artifact_id in packet["locked_input_artifact_ids"].values()
    }
    prompt = next(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_PROMPT"
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    )
    source = next(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_PROMPT_SOURCE"
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    )
    characters = [
        artifact for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact.get("media_metadata", {}).get("asset_id")
        in snapshot["segments"]["seg-001"]["character_asset_ids"]
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    ]
    review_root = fixture.root / review_run.data["allowed_output_root"]
    review_root.mkdir(parents=True)
    (review_root / "prompt_review.json").write_text(
        json.dumps({
            "status": "PASS",
            "prompt_artifact_id": prompt["artifact_id"],
            "prompt_sha256": prompt["sha256"],
            "grid_artifact_id": None,
            "grid_sha256": None,
            "character_hashes": {
                character["artifact_id"]: character["sha256"]
                for character in characters
            },
            "shot_mappings": source["media_metadata"]["shot_bindings"],
            "estimated_result_position": 0.8,
            "longest_no_progress_seconds": 0.5,
            "last_effective_change_before_end": 0.5,
            "repeated_motion_risk": False,
            "audio_visual_causality": "动作与声音有可见因果",
            "upstream_owner": "seedance_prompt",
            "issues": [],
            "suggestions": [],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    reviewed = complete_stage(
        fixture.store,
        review_run.data["run_id"],
        review_root,
        "optional-grid-review-complete",
        "test",
    )
    prompt_review_id = next(iter(reviewed.data["artifacts"]))
    snapshot = fixture.store.snapshot()
    gate_ids = tuple(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
        and (
            artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == "seg-001"
            and artifact.get("artifact_type") in {
                "STORYBOARD", "STORYBOARD_REVIEW", "SEEDANCE_PROMPT",
                "SEEDANCE_PROMPT_REVIEW",
            }
            or artifact["artifact_id"] in {
                character["artifact_id"] for character in characters
            }
        )
    )
    assert prompt_review_id in gate_ids
    record_approval(
        fixture.store,
        "STORYBOARD_GATE",
        "segment",
        "seg-001",
        "PASS",
        gate_ids,
        "prompt and character assets are sufficient; grid omitted",
        "optional-grid-gate-pass",
        "test",
    )
    result = build_seedance_package(
        fixture.store, "seg-001", "optional-grid-package", "test"
    )
    root = fixture.root / result.data["package_root"]
    assert {
        path.relative_to(root).as_posix()
        for path in root.rglob("*") if path.is_file()
    } == {"Seedance提示词.txt", "角色图/菲比啾比.png"}
    task = next(
        artifact for artifact in fixture.store.snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "SEEDANCE_TASK"
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    )
    assert task["media_metadata"]["grid_artifact_id"] is None
    from ai_manga_workflow.services.media import _task_context

    _, _, task_fact = _task_context(
        fixture.store, fixture.store.snapshot(), "seg-001"
    )
    assert task_fact["grid_artifact_id"] is None
    assert precheck_seedance_package(fixture.store, "seg-001").ok
    assert fixture.store.validate().ok


def test_seedance_rejects_nfkc_unsafe_reference_names_before_copy(
    prechecked_storyboard_project: WorkflowFixture,
    monkeypatch,
):
    fixture = prechecked_storyboard_project
    real_snapshot = fixture.store.snapshot
    copied: list[tuple[object, object]] = []

    def snapshot_with_reference_name(reference_name: str):
        snapshot = real_snapshot()
        character = next(
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("media_metadata", {}).get("asset_type") == "character"
        )
        character["media_metadata"]["reference_name"] = reference_name
        return snapshot

    def reject_copy(source, destination):
        copied.append((source, destination))
        raise CommandFailure("COPY_CALLED", "copy started before validation")

    monkeypatch.setattr(
        "ai_manga_workflow.services.seedance.shutil.copyfile",
        reject_copy,
    )
    for index, reference_name in enumerate(
        ("..／..／events／workflow", "bad：stream", "．", "．．"),
        1,
    ):
        monkeypatch.setattr(
            fixture.store,
            "snapshot",
            lambda value=reference_name: snapshot_with_reference_name(value),
        )
        with pytest.raises(CommandFailure, match="unsafe") as failure:
            build_seedance_package(
                fixture.store,
                "seg-001",
                f"red-nfkc-reference-{index}",
                "test",
            )
        assert failure.value.error_code == "INVALID_INPUT"

    assert copied == []
    assert not (fixture.root / "staging" / "seedance").exists()


def test_seedance_reference_names_reject_nfkc_casefold_collision():
    seen: set[str] = set()

    assert _safe_reference_name("Ａ", seen) == "A"
    with pytest.raises(CommandFailure, match="unique"):
        _safe_reference_name("a", seen)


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
        (root / ("precheck" + ".json")).write_text("not-json", encoding="utf-8")
    elif tamper == "references":
        (root / ("references" + ".csv")).write_text(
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
    import ai_manga_workflow.services.segments as segments_service

    fixture = approved_visual_project
    observed: list[float] = []
    original = segments_service.validate_segment_plan

    def capture(data, project, target):
        observed.append(target)
        return original(data, project, target)

    monkeypatch.setattr(segments_service, "validate_segment_plan", capture)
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
    assert len(_events_for(fixture.root, "red-segment-recovery-complete")) == 7
    assert observed == [15.0, 15.0]


def test_segment_plan_recovery_revalidation_failure_does_not_commit_pending_drafts(
    approved_visual_project: WorkflowFixture,
    monkeypatch,
):
    fixture = approved_visual_project
    run = prepare_stage(
        fixture.store, "segment_plan", "episode", "ep001",
        "red-recovery-plan-tamper-prepare", "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    _write_segment_outputs(output)
    _interrupt_event_publication_once(monkeypatch, "segment recovery tamper")
    with pytest.raises(OSError, match="segment recovery tamper"):
        complete_stage(
            fixture.store, run.data["run_id"], output,
            "red-recovery-plan-tamper-complete", "test",
        )
    import ai_manga_workflow.services.segments as segments_service

    def reject_recovery(*args, **kwargs):
        raise CommandFailure("INVALID_SEGMENT_DURATION", "tampered pending plan")

    monkeypatch.setattr(segments_service, "validate_segment_plan", reject_recovery)
    with pytest.raises(CommandFailure, match="tampered pending plan"):
        complete_stage(
            ProjectStore(fixture.root), run.data["run_id"], output,
            "red-recovery-plan-tamper-complete", "test",
        )
    assert not _events_for(fixture.root, "red-recovery-plan-tamper-complete")


def test_storyboard_review_recovery_rejects_invalid_json_before_registration(
    approved_segment_project: WorkflowFixture,
    monkeypatch,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(fixture, command_prefix="red-review-recovery-board")
    run = prepare_stage(
        fixture.store, "storyboard_review", "segment", "seg-001",
        "red-review-recovery-prepare", "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "storyboard_review.md").write_text("Decision: PASS\n", encoding="utf-8")
    (output / "storyboard_review.json").write_text(
        json.dumps(storyboard_review_json()), encoding="utf-8"
    )
    _interrupt_event_publication_once(monkeypatch, "review recovery publication gap")
    with pytest.raises(OSError, match="review recovery publication gap"):
        complete_stage(
            fixture.store, run.data["run_id"], output,
            "red-review-recovery-complete", "test",
        )
    (output / "storyboard_review.json").write_text("{invalid", encoding="utf-8")
    with pytest.raises(CommandFailure, match="formal storyboard review is invalid"):
        complete_stage(
            ProjectStore(fixture.root), run.data["run_id"], output,
            "red-review-recovery-complete", "test",
        )
    assert not _events_for(fixture.root, "red-review-recovery-complete")
    assert not [
        artifact for artifact in ProjectStore(fixture.root).snapshot()["artifacts"].values()
        if artifact.get("producer_run_id") == run.data["run_id"]
    ]


def test_storyboard_review_normal_completion_rejects_invalid_json(
    approved_segment_project: WorkflowFixture,
):
    fixture = approved_segment_project
    _complete_storyboard_stage(fixture, command_prefix="red-review-normal-board")
    run = prepare_stage(
        fixture.store, "storyboard_review", "segment", "seg-001",
        "red-review-normal-prepare", "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "storyboard_review.md").write_text("Decision: PASS\n", encoding="utf-8")
    (output / "storyboard_review.json").write_text("{invalid", encoding="utf-8")
    with pytest.raises(CommandFailure, match="storyboard_review.json must be valid JSON"):
        complete_stage(
            fixture.store, run.data["run_id"], output,
            "red-review-normal-complete", "test",
        )
    assert not _events_for(fixture.root, "red-review-normal-complete")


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


@pytest.mark.parametrize("unknown_location", ["root", "panel"])
def test_storyboard_completion_rejects_unknown_fields(
    approved_segment_project: WorkflowFixture,
    unknown_location: str,
):
    fixture = approved_segment_project
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        f"strict-storyboard-{unknown_location}-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    for number in (1, 2):
        write_valid_png_fixture(output / "panels" / f"panel_{number:03d}.png")
    body = {
        "segment_id": "seg-001",
        **sequential_storyboard(
            fixture.segment,
            ["panels/panel_001.png", "panels/panel_002.png"],
            fixture.asset_hashes,
        ),
    }
    if unknown_location == "root":
        body["unapproved_extension"] = "smuggled"
    else:
        body["panels"][0]["unapproved_extension"] = "smuggled"
    (output / "storyboard.json").write_text(
        json.dumps(body, ensure_ascii=False), encoding="utf-8"
    )

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            f"strict-storyboard-{unknown_location}-complete",
            "test",
        )
    assert error.value.error_code == "INVALID_STORYBOARD_SEQUENCE"
    assert not _events_for(
        fixture.root, f"strict-storyboard-{unknown_location}-complete"
    )


def test_storyboard_pending_recovery_rejects_unknown_formal_schema(
    approved_segment_project: WorkflowFixture,
    monkeypatch,
):
    import ai_manga_workflow.services.storyboards as storyboards_service

    fixture = approved_segment_project
    run = prepare_stage(
        fixture.store,
        "storyboard",
        "segment",
        "seg-001",
        "strict-storyboard-pending-prepare",
        "test",
    )
    output = fixture.root / run.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True)
    for number in (1, 2):
        write_valid_png_fixture(output / "panels" / f"panel_{number:03d}.png")
    body = {
        "segment_id": "seg-001",
        **sequential_storyboard(
            fixture.segment,
            ["panels/panel_001.png", "panels/panel_002.png"],
            fixture.asset_hashes,
        ),
        "unapproved_extension": "smuggled",
    }
    (output / "storyboard.json").write_text(
        json.dumps(body, ensure_ascii=False), encoding="utf-8"
    )
    original_validator = storyboards_service.validate_storyboard
    monkeypatch.setattr(
        storyboards_service, "validate_storyboard", lambda *_args, **_kwargs: None
    )
    _interrupt_event_publication_once(monkeypatch, "strict storyboard publication gap")
    with pytest.raises(OSError, match="strict storyboard publication gap"):
        complete_stage(
            fixture.store,
            run.data["run_id"],
            output,
            "strict-storyboard-pending-complete",
            "test",
        )
    monkeypatch.setattr(
        storyboards_service, "validate_storyboard", original_validator
    )

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            ProjectStore(fixture.root),
            run.data["run_id"],
            output,
            "strict-storyboard-pending-complete",
            "test",
        )
    assert error.value.error_code == "INVALID_STORYBOARD_SEQUENCE"
    assert not _events_for(fixture.root, "strict-storyboard-pending-complete")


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
