from __future__ import annotations

import json
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock, local

import pytest

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.projections import reduce_events
from ai_manga_workflow.kernel.models import (
    ApprovalRecord,
    ArtifactRecord,
    EventDraft,
    PreparedFile,
    ProjectManifest,
    SegmentManifest,
    record_to_dict,
)
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import create_episode
from tests.helpers import (
    approved_segment_project,
    approved_visual_project,
    init_project,
    json_stdout,
    run_cli,
)


def test_project_init_is_neutral_event_backed_and_idempotent(tmp_path):
    project = init_project(tmp_path)
    assert (project / "project.json").exists()
    assert (project / "events" / "workflow.jsonl").exists()
    assert not (project / "production_brief.md").exists()
    assert not list(project.rglob("*.mp4"))
    assert not list(project.rglob("*.srt"))

    events = [json.loads(line) for line in (project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["event_type"] for event in events] == ["PROJECT_INITIALIZED"]
    assert events[0]["event_hash"]

    again = run_cli(
        "project-init", "--root", str(project.parent), "--name", "p", "--title", "测试项目",
        "--command-id", "init-p", "--json",
    )
    assert again.returncode == 0
    assert len((project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_episode_init_status_and_rebuild_are_event_derived(tmp_path):
    project = init_project(tmp_path)
    created = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )
    assert created.returncode == 0, created.stderr
    status = run_cli("status", "--project", str(project), "--episode", "ep001", "--json")
    body = json_stdout(status)
    assert body["episode_id"] == "ep001"
    assert body["current_phase"] == "BRIEF_DRAFT"
    (project / "registry" / "status.json").unlink()
    rebuilt = run_cli("rebuild-status", "--project", str(project), "--json")
    assert rebuilt.returncode == 0, rebuilt.stderr
    assert (project / "registry" / "status.json").exists()


def test_episode_status_aggregates_segment_video_readiness_from_events(tmp_path):
    project = init_project(tmp_path)
    created = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "10", "--command-id", "ep-video-status", "--json",
    )
    assert created.returncode == 0, created.stderr
    first = record_to_dict(replace(make_segment(5.0), segment_id="seg-001", current_phase="STORYBOARD_DRAFT"))
    second = record_to_dict(replace(make_segment(5.0), segment_id="seg-002", current_phase="STORYBOARD_DRAFT"))
    ProjectStore(project).commit(
        "seed-segment-video-status",
        "test",
        (
            EventDraft("SEGMENT_REGISTERED", "segment", "seg-001", {"segment": first}),
            EventDraft("SEGMENT_REGISTERED", "segment", "seg-002", {"segment": second}),
            EventDraft("EPISODE_CONFIGURED", "episode", "ep001", {"episode_id": "ep001", "episode": {"episode_id": "ep001", "segment_order": ["seg-001", "seg-002"]}}),
            EventDraft("EPISODE_PHASE_SET", "episode", "ep001", {"episode_id": "ep001", "current_phase": "STORYBOARD_DRAFT"}),
            EventDraft("VIDEO_TASK_PRECHECKED", "segment", "seg-001", {"segment_id": "seg-001"}),
        ),
    )

    partial = json_stdout(run_cli("status", "--project", str(project), "--episode", "ep001", "--json"))
    assert partial["current_phase"] == "STORYBOARD_DRAFT"

    ProjectStore(project).commit(
        "seed-second-video-status",
        "test",
        (EventDraft("VIDEO_TASK_PRECHECKED", "segment", "seg-002", {"segment_id": "seg-002"}),),
    )
    status = json_stdout(run_cli("status", "--project", str(project), "--episode", "ep001", "--json"))
    action = json_stdout(run_cli("next-action", "--project", str(project), "--episode", "ep001", "--json"))

    assert status["segments"] == {"seg-001": "VIDEO_TASK_PRECHECKED", "seg-002": "VIDEO_TASK_PRECHECKED"}
    assert status["current_phase"] == "VIDEO_PRODUCTION"
    assert action["current_phase"] == "VIDEO_PRODUCTION"
    assert action["next_action"] == "manually import the real Seedance clip for each prechecked segment"
    assert "animatic" not in action["next_action"].lower()


def test_video_phase_projection_distinguishes_video_repairs_from_early_repairs():
    def event(event_type, aggregate_type, aggregate_id, payload):
        return {
            "event_type": event_type,
            "aggregate_type": aggregate_type,
            "aggregate_id": aggregate_id,
            "payload": payload,
        }

    episode = {
        "episode_id": "ep001",
        "current_phase": "STORYBOARD_DRAFT",
        "segment_order": ["seg-001"],
    }
    video_repair_events = (
        event("EPISODE_CREATED", "episode", "ep001", episode),
        event("SEGMENT_REGISTERED", "segment", "seg-001", {"segment": {"segment_id": "seg-001", "episode_id": "ep001", "current_phase": "VIDEO_TASK_PRECHECKED", "active_raw_video_artifact_id": "raw-001"}}),
        event("REPAIR_RECORDED", "repair", "repair-video", {"repair": {"repair_id": "repair-video", "scope_type": "segment", "scope_id": "seg-001", "verification_gate": "VIDEO_GATE", "status": "OPEN"}}),
        event("SEGMENT_VIDEO_SET", "segment", "seg-001", {"segment_id": "seg-001", "current_phase": "REPAIRING"}),
    )
    assert reduce_events(video_repair_events)["episodes"]["ep001"]["current_phase"] == "VIDEO_PRODUCTION"

    early_repair_events = list(video_repair_events)
    early_repair_events[2] = event("REPAIR_RECORDED", "repair", "repair-storyboard", {"repair": {"repair_id": "repair-storyboard", "scope_type": "segment", "scope_id": "seg-001", "verification_gate": "STORYBOARD_GATE", "status": "OPEN"}})
    early_repair_events[1] = event("SEGMENT_REGISTERED", "segment", "seg-001", {"segment": {"segment_id": "seg-001", "episode_id": "ep001", "current_phase": "STORYBOARD_DRAFT", "active_raw_video_artifact_id": None}})
    assert reduce_events(early_repair_events)["episodes"]["ep001"]["current_phase"] == "STORYBOARD_DRAFT"

    lagging_events = list(video_repair_events)
    lagging_events.insert(2, event("SEGMENT_REGISTERED", "segment", "seg-002", {"segment": {"segment_id": "seg-002", "episode_id": "ep001", "current_phase": "STORYBOARD_DRAFT", "active_raw_video_artifact_id": None}}))
    lagging_events[0] = event("EPISODE_CREATED", "episode", "ep001", {**episode, "segment_order": ["seg-001", "seg-002"]})
    assert reduce_events(lagging_events)["episodes"]["ep001"]["current_phase"] == "STORYBOARD_DRAFT"

    post_roughcut_events = list(video_repair_events)
    post_roughcut_events.insert(1, event("EPISODE_PHASE_SET", "episode", "ep001", {"episode_id": "ep001", "current_phase": "ROUGH_CUT"}))
    assert reduce_events(post_roughcut_events)["episodes"]["ep001"]["current_phase"] == "ROUGH_CUT"


def test_event_hash_tampering_is_reported_with_stable_exit_code(tmp_path):
    project = init_project(tmp_path)
    path = project / "events" / "workflow.jsonl"
    event = json.loads(path.read_text(encoding="utf-8"))
    event["payload"]["title"] = "被改写"
    path.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
    result = run_cli("validate", "--project", str(project), "--json")
    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "EVENT_HASH_MISMATCH"


def make_segment(duration: float) -> SegmentManifest:
    return SegmentManifest(
        segment_id="seg001",
        episode_id="ep001",
        order=1,
        time_range="00:00-00:05",
        target_duration_seconds=duration,
        panel_count=1,
        story_beats=("beat",),
        rhythm_plan=({"duration_seconds": duration, "narrative_function": "完成变化", "required_information_points": 1, "result_target_phase": "end", "intentional_hold": None},),
        dialogue_intent="",
        visual_continuity="",
        entry_state="",
        exit_state="",
        active_storyboard_artifact_id=None,
        active_seedance_task_artifact_id=None,
        active_raw_video_artifact_id=None,
        active_approved_video_artifact_id=None,
        current_phase="PLANNED",
    )


@pytest.mark.parametrize("duration", [0.0, -1.0, 15.01])
def test_segment_manifest_rejects_duration_outside_native_limit(duration):
    with pytest.raises(ValueError, match="target duration"):
        make_segment(duration)


def test_approved_approval_requires_pass_decision():
    with pytest.raises(ValueError, match="APPROVED requires PASS"):
        ApprovalRecord(
            approval_id="approval-1",
            gate_type="SCRIPT_GATE",
            scope_type="episode",
            scope_id="ep001",
            decision="MINOR_FIX",
            reviewed_artifact_hashes=(),
            reviewer="director",
            review_notes="",
            status="APPROVED",
            created_at="2026-07-23T00:00:00+00:00",
            superseded_by=None,
        )


def test_validate_reports_tampered_malformed_event_without_internal_error(tmp_path):
    project = init_project(tmp_path)
    path = project / "events" / "workflow.jsonl"
    event = json.loads(path.read_text(encoding="utf-8"))
    event["event_type"] = "EPISODE_CREATED"
    event["payload"] = {}
    path.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")

    result = run_cli("validate", "--project", str(project), "--json")

    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "EVENT_HASH_MISMATCH"


def test_validate_reports_out_of_root_artifact_path_without_throwing(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    artifact = record_to_dict(
        ArtifactRecord(
            "artifact-1",
            "TEST_ASSET",
            "project",
            "p",
            1,
            "../outside.bin",
            "0" * 64,
            0,
            {},
            None,
            (),
            "DRAFT",
            "2026-07-23T00:00:00+00:00",
            (),
        )
    )
    store.commit(
        command_id="bad-artifact-path",
        actor="test",
        drafts=(
            EventDraft(
                event_type="ARTIFACT_REGISTERED",
                aggregate_type="artifact",
                aggregate_id="artifact-1",
                payload={"artifact": artifact},
            ),
        ),
    )

    result = run_cli("validate", "--project", str(project), "--json")

    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "ARTIFACT_MISSING"


def test_rebuild_rejects_uninitialized_path_without_creating_it(tmp_path):
    project = tmp_path / "not-a-project"

    result = run_cli("rebuild-status", "--project", str(project), "--json")

    assert result.returncode == 2
    assert json_stdout(result)["error_code"] == "INVALID_INPUT"
    assert not project.exists()


def test_rebuild_obeys_project_lock(tmp_path):
    project = init_project(tmp_path)
    (project / ".project.lock").write_text("busy\n", encoding="utf-8")

    result = run_cli("rebuild-status", "--project", str(project), "--json")

    assert result.returncode == 5
    assert json_stdout(result)["error_code"] == "PROJECT_LOCKED"


def test_project_dry_run_uses_real_manifest_validation_without_writes(tmp_path):
    root = tmp_path / "projects"

    result = run_cli(
        "project-init", "--root", str(root), "--name", "p", "--title", "项目",
        "--seedance-durations", "0", "--command-id", "init-p", "--dry-run", "--json",
    )

    assert result.returncode == 2
    assert json_stdout(result)["error_code"] == "INVALID_INPUT"
    assert not root.exists()


def test_episode_dry_run_uses_real_validation_and_conflict_checks(tmp_path):
    project = init_project(tmp_path)
    invalid = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "-1", "--command-id", "dry-invalid", "--dry-run", "--json",
    )
    assert invalid.returncode == 2

    created = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )
    assert created.returncode == 0
    duplicate = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "different-command", "--dry-run", "--json",
    )
    assert duplicate.returncode == 5
    assert json_stdout(duplicate)["error_code"] == "CONFLICT"


def test_episode_idempotency_requires_matching_creation_event_and_payload(tmp_path):
    project = init_project(tmp_path)
    created = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )
    assert created.returncode == 0

    unrelated = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "init-p", "--json",
    )
    changed_payload = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "被改名",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )
    exact_retry = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )

    assert unrelated.returncode == 5
    assert json_stdout(unrelated)["error_code"] == "CONFLICT"
    assert changed_payload.returncode == 5
    assert json_stdout(changed_payload)["error_code"] == "CONFLICT"
    assert exact_retry.returncode == 0


def episode_payload(episode_id: str, episode_number: int) -> dict:
    return {
        "episode_id": episode_id,
        "project_id": "p",
        "episode_number": episode_number,
        "title": episode_id,
        "logline": "",
        "target_duration_seconds": 90.0,
        "current_phase": "BRIEF_DRAFT",
        "active_script_artifact_id": None,
        "segment_order": [],
        "created_at": "2026-07-23T00:00:00+00:00",
        "updated_at": "2026-07-23T00:00:00+00:00",
    }


@pytest.mark.parametrize("racing_episode_id", ["ep001", "ep-racer"])
def test_episode_creation_rechecks_identity_and_number_under_lock(tmp_path, monkeypatch, racing_episode_id):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    original_commit = store.commit

    def racing_commit(*args, **kwargs):
        ProjectStore(project).commit(
            command_id=f"race-{racing_episode_id}",
            actor="racer",
            drafts=(
                EventDraft(
                    event_type="EPISODE_CREATED",
                    aggregate_type="episode",
                    aggregate_id=racing_episode_id,
                    payload=episode_payload(racing_episode_id, 1),
                ),
            ),
        )
        return original_commit(*args, **kwargs)

    monkeypatch.setattr(store, "commit", racing_commit)

    with pytest.raises(CommandFailure) as failure:
        create_episode(store, "ep001", "ep001", 90.0, "ep-main", "test")

    assert failure.value.error_code == "CONFLICT"
    assert "ep-main" not in store.snapshot()["commands"]


def test_commit_rechecks_prepared_destination_under_lock(tmp_path, monkeypatch):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")
    destination = project / "reports" / "asset.v01.bin"

    @contextmanager
    def racing_lock():
        destination.write_bytes(b"intruder")
        yield

    monkeypatch.setattr(store, "_lock", racing_lock)

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="destination-race",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, "reports/asset.v01.bin"),),
        )

    assert failure.value.error_code == "CONFLICT"
    assert destination.read_bytes() == b"intruder"
    assert source.exists()


def test_identical_destination_drain_rechecks_hash_after_intent_fsync(
    tmp_path,
    monkeypatch,
):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    destination_relative = "reports/asset.v01.bin"
    destination = project / destination_relative
    initial_source = project / "staging" / "initial-asset.bin"
    initial_source.write_bytes(b"registered")
    artifact = record_to_dict(
        ArtifactRecord(
            "registered-identical-destination",
            "TEST_ASSET",
            "project",
            "p",
            1,
            destination_relative,
            file_sha256(initial_source),
            initial_source.stat().st_size,
            {},
            None,
            (),
            "VALIDATED",
            "2026-01-01T00:00:00+00:00",
            (),
        )
    )
    store.commit(
        command_id="register-identical-destination",
        actor="test",
        drafts=(
            EventDraft(
                "ARTIFACT_REGISTERED",
                "artifact",
                artifact["artifact_id"],
                {"artifact": artifact},
            ),
        ),
        files=(PreparedFile(initial_source, destination_relative),),
    )
    duplicate_source = project / "staging" / "duplicate-asset.bin"
    duplicate_source.write_bytes(b"registered")
    before_events = store.event_path.read_bytes()
    command_id = "drain-identical-destination"
    intent_path = store._intent_path(command_id)
    write_json_atomic = store._write_json_atomic

    def replace_destination_after_intent_fsync(path, payload):
        write_json_atomic(path, payload)
        if path.resolve() == intent_path.resolve():
            destination.write_bytes(b"changed-after-preflight")

    monkeypatch.setattr(
        store,
        "_write_json_atomic",
        replace_destination_after_intent_fsync,
    )

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id=command_id,
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(
                PreparedFile(duplicate_source, destination_relative),
            ),
        )

    assert failure.value.error_code == "CONFLICT"
    assert store.event_path.read_bytes() == before_events
    assert command_id not in store.snapshot()["commands"]
    assert duplicate_source.read_bytes() == b"registered"
    assert intent_path.is_file()
    assert destination.read_bytes() == b"changed-after-preflight"


def test_commit_serializes_all_drafts_before_moving_or_appending(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")
    before = store.event_path.read_bytes()

    with pytest.raises(TypeError):
        store.commit(
            command_id="bad-multi",
            actor="test",
            drafts=(
                EventDraft("NOOP_ONE", "project", "p", {"value": 1}),
                EventDraft("NOOP_TWO", "project", "p", {"bad": object()}),
            ),
            files=(PreparedFile(source, "reports/asset.v01.bin"),),
        )

    assert store.event_path.read_bytes() == before
    assert source.exists()
    assert not (project / "reports" / "asset.v01.bin").exists()


def test_commit_rejects_files_without_an_event(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="empty-drafts",
            actor="test",
            drafts=(),
            files=(PreparedFile(source, "reports/asset.v01.bin"),),
        )

    assert failure.value.error_code == "INVALID_INPUT"
    assert source.exists()
    assert not (project / "reports" / "asset.v01.bin").exists()


def test_retry_completes_a_matching_partial_multi_draft_command(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    first = EventDraft("NOOP_ONE", "project", "p", {"value": 1})
    second = EventDraft("NOOP_TWO", "project", "p", {"value": 2})
    store.commit(command_id="partial", actor="test", drafts=(first,))

    events = store.commit(command_id="partial", actor="test", drafts=(first, second))

    assert [event.event_type for event in events] == ["NOOP_ONE", "NOOP_TWO"]
    assert len(store.snapshot()["commands"]["partial"]) == 2


def test_failed_initialization_scaffold_is_retryable(tmp_path, monkeypatch):
    root = tmp_path / "projects" / "p"
    manifest = ProjectManifest(
        project_id="p",
        title="项目",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=tuple(float(value) for value in range(1, 16)),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    original_commit = ProjectStore.commit

    def fail_commit(self, *args, **kwargs):
        raise OSError("simulated pre-event failure")

    monkeypatch.setattr(ProjectStore, "commit", fail_commit)
    with pytest.raises(OSError, match="simulated"):
        ProjectStore.initialize(root, manifest, "init-p", "test")

    monkeypatch.setattr(ProjectStore, "commit", original_commit)
    ProjectStore.initialize(root, manifest, "init-p", "test")

    assert len((root / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_initialization_retry_reuses_persisted_payload_after_move_failure(tmp_path, monkeypatch):
    root = tmp_path / "projects" / "p"
    manifest = ProjectManifest(
        project_id="p",
        title="项目",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=tuple(float(value) for value in range(1, 16)),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    event_path = root / "events" / "workflow.jsonl"
    real_replace = __import__("os").replace
    failed = False

    def fail_event_replace_once(source_path, destination_path):
        nonlocal failed
        if not failed and destination_path == event_path:
            failed = True
            raise OSError("simulated init event replace failure")
        return real_replace(source_path, destination_path)

    monkeypatch.setattr("ai_manga_workflow.kernel.store.os.replace", fail_event_replace_once)
    with pytest.raises(OSError, match="simulated"):
        ProjectStore.initialize(root, manifest, "init-p", "test")
    assert (root / "project.json").exists()
    assert not event_path.exists()

    monkeypatch.setattr("ai_manga_workflow.kernel.store.os.replace", real_replace)
    regenerated = replace(
        manifest,
        created_at="2026-07-23T00:01:00+00:00",
        updated_at="2026-07-23T00:01:00+00:00",
    )
    ProjectStore.initialize(root, regenerated, "init-p", "test")

    event = json.loads(event_path.read_text(encoding="utf-8"))
    assert event["payload"]["created_at"] == manifest.created_at


def test_commit_recovers_files_moved_before_event_log_replace(tmp_path, monkeypatch):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    destination = project / "reports" / "asset.v01.bin"
    source.write_bytes(b"prepared")
    artifact = record_to_dict(
        ArtifactRecord(
            "recover-move-asset",
            "TEST_ASSET",
            "project",
            "p",
            1,
            "reports/asset.v01.bin",
            file_sha256(source),
            source.stat().st_size,
            {},
            None,
            (),
            "VALIDATED",
            "2026-01-01T00:00:00+00:00",
            (),
        )
    )
    draft = EventDraft(
        "ARTIFACT_REGISTERED",
        "artifact",
        artifact["artifact_id"],
        {"artifact": artifact},
    )
    real_replace = __import__("os").replace
    failed = False

    def fail_event_replace_once(source_path, destination_path):
        nonlocal failed
        if not failed and destination_path == store.event_path:
            failed = True
            raise OSError("simulated event replace failure")
        return real_replace(source_path, destination_path)

    monkeypatch.setattr("ai_manga_workflow.kernel.store.os.replace", fail_event_replace_once)
    with pytest.raises(OSError, match="simulated"):
        store.commit(
            command_id="recover-move",
            actor="test",
            drafts=(draft,),
            files=(PreparedFile(source, "reports/asset.v01.bin"),),
        )
    assert not source.exists()
    assert destination.read_bytes() == b"prepared"
    assert "recover-move" not in store.snapshot()["commands"]

    monkeypatch.setattr("ai_manga_workflow.kernel.store.os.replace", real_replace)
    events = store.commit(
        command_id="recover-move",
        actor="test",
        drafts=(draft,),
        files=(PreparedFile(source, "reports/asset.v01.bin"),),
    )

    assert [event.command_id for event in events] == ["recover-move"]
    assert store.snapshot()["commands"]["recover-move"]


def test_prepared_source_must_be_under_project_staging(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    external = tmp_path / "external.bin"
    external.write_bytes(b"external")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="external-source",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(external, "reports/external.v01.bin"),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert external.exists()


def test_prepared_destination_must_be_versioned(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="stable-destination",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, "reports/current.bin"),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert source.exists()


def test_project_manifest_destination_is_reserved_for_initialization(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "replacement.json"
    source.write_text("{}\n", encoding="utf-8")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="overwrite-project",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, "project.json"),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert json.loads((project / "project.json").read_text(encoding="utf-8"))["project_id"] == "p"


def test_validate_reports_orphans_across_all_formal_roots(tmp_path):
    project = init_project(tmp_path)
    orphan_paths = (
        "orphan.v01.bin",
        "discussions/orphan.v01.md",
        "task_packets/orphan.v01.json",
        "reports/orphan.v01.txt",
        "registry/orphan.v01.json",
    )
    for relative in orphan_paths:
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("orphan", encoding="utf-8")

    report = ProjectStore(project).validate()

    reported = {warning.path for warning in report.warnings if warning.error_code == "ARTIFACT_ORPHAN"}
    assert set(orphan_paths) <= reported


def test_expected_hashes_are_rechecked_under_lock(tmp_path, monkeypatch):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    original_hash = file_sha256(project / "project.json")

    @contextmanager
    def changing_lock():
        (project / "project.json").write_text("{}\n", encoding="utf-8")
        yield

    monkeypatch.setattr(store, "_lock", changing_lock)

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="stale-input",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            expected_hashes={"project.json": original_hash},
        )

    assert failure.value.error_code == "CONFLICT"
    assert "stale-input" not in store.snapshot()["commands"]


def test_superseding_artifact_invalidates_only_transitive_dependents(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)

    def artifact(artifact_id: str, sha256: str, inputs: list[str]) -> EventDraft:
        payload = record_to_dict(
            ArtifactRecord(
                artifact_id,
                "TEST_ASSET",
                "project",
                "p",
                1,
                f"reports/{artifact_id}.v01.bin",
                sha256,
                0,
                {},
                None,
                tuple(inputs),
                "APPROVED",
                "2026-07-23T00:00:00+00:00",
                (),
            )
        )
        return EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            artifact_id,
            {"artifact": payload},
        )

    store.commit(
        command_id="dependency-graph",
        actor="test",
        drafts=(
            artifact("source", "a" * 64, []),
            artifact("dependent", "b" * 64, ["a" * 64]),
            artifact("unrelated", "c" * 64, []),
            EventDraft(
                "APPROVAL_RECORDED",
                "approval",
                "approval-dependent",
                {
                    "approval_id": "approval-dependent",
                    "status": "APPROVED",
                    "reviewed_artifact_hashes": ["b" * 64],
                },
            ),
            EventDraft(
                "APPROVAL_RECORDED",
                "approval",
                "approval-unrelated",
                {
                    "approval_id": "approval-unrelated",
                    "status": "APPROVED",
                    "reviewed_artifact_hashes": ["c" * 64],
                },
            ),
        ),
    )
    store.commit(
        command_id="supersede-source",
        actor="test",
        drafts=(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                "source",
                {"artifact_id": "source"},
            ),
        ),
    )

    snapshot = store.snapshot()
    assert snapshot["artifacts"]["source"]["status"] == "SUPERSEDED"
    assert snapshot["artifacts"]["dependent"]["status"] == "STALE"
    assert snapshot["artifacts"]["unrelated"]["status"] == "APPROVED"
    assert snapshot["approvals"]["approval-dependent"]["status"] == "STALE"
    assert snapshot["approvals"]["approval-unrelated"]["status"] == "APPROVED"


def test_commit_rejects_malformed_artifact_registration_payload(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    before = len(store._read_event_dicts())

    with pytest.raises(CommandFailure, match="artifact registration"):
        store.commit(
            command_id="malformed-artifact",
            actor="test",
            drafts=(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    "artifact-malformed",
                    {
                        "artifact_id": "artifact-malformed",
                        "relative_path": "reports/malformed.v01.bin",
                        "sha256": "0" * 64,
                        "status": "DRAFT",
                        "input_artifact_hashes": [],
                    },
                ),
            ),
        )

    assert len(store._read_event_dicts()) == before
    assert "artifact-malformed" not in store.snapshot()["artifacts"]


@pytest.mark.parametrize(
    "leaf",
    ("CON.png", "bad\x01.png", "nested／escape.png", "unsafe.exe"),
)
def test_commit_rejects_unsafe_seedance_character_destination(tmp_path, leaf):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "unsafe-character.bin"
    source.write_bytes(b"unsafe")
    with pytest.raises(CommandFailure, match="destination|Seedance"):
        store._prepared_paths(
            (
                PreparedFile(
                    source,
                    (
                        "episodes/ep001/05_seedance_tasks/seg-001/"
                        f"v01/角色图/{leaf}"
                    ),
                ),
            )
        )

    assert source.is_file()


@pytest.mark.parametrize(
    "destination",
    (
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "foo.v1.bar/角色图/safe.png"
        ),
        "episodes/ep001/05_seedance_tasks/task.v1.json",
        (
            "archive/ep001/05_seedance_tasks/seg-001/"
            "foo.v1.bar/角色图/safe.png"
        ),
        (
            "episodes/ep001/05_seedance_tasks/"
            "foo.v1.bar/角色图/safe.png"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "version.v1/角色图/safe.png"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "v01/角色图/nested/safe.png"
        ),
        (
            "archive/episodes/ep001/05_seedance_tasks/seg-001/"
            "foo.v1.bar/角色图/safe.png"
        ),
        "episodes/ep001/０５_seedance_tasks/task.v1.json",
    ),
)
def test_prepared_paths_reject_every_noncanonical_seedance_namespace_shape(
    tmp_path,
    destination,
):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "seedance-probe.bin"
    source.write_bytes(b"probe")

    with pytest.raises(CommandFailure, match="Seedance|destination"):
        store._prepared_paths((PreparedFile(source, destination),))

    assert source.is_file()


@pytest.mark.parametrize(
    "destination",
    (
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "v01/Seedance提示词.txt"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "v01/多宫格分镜.png"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "v01/角色图/safe.png"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "prompt_source.v01.json"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "Seedance提示词.v01.txt"
        ),
        (
            "episodes/ep001/05_seedance_tasks/seg-001/"
            "prompt_review.v01.json"
        ),
        "reports/ordinary.v01.bin",
    ),
)
def test_prepared_paths_accept_canonical_seedance_and_nonseedance_shapes(
    tmp_path,
    destination,
):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "canonical-probe.bin"
    source.write_bytes(b"probe")

    prepared = store._prepared_paths((PreparedFile(source, destination),))

    assert len(prepared) == 1
    assert prepared[0][0].relative_destination == destination
    assert source.is_file()


@pytest.mark.parametrize(
    "leaf",
    ("CON.png", "bad\x01.png", "nested／escape.png", "unsafe.exe"),
)
def test_seedance_manifest_precondition_rejects_unsafe_character_leaf(
    approved_segment_project,
    leaf,
):
    store = approved_segment_project.store
    package_root = "episodes/ep001/05_seedance_tasks/seg-001/v01"
    artifact = record_to_dict(
        ArtifactRecord(
            f"unsafe-manifest-{leaf.encode('unicode_escape').decode()}",
            "SEEDANCE_TASK",
            "segment",
            "seg-001",
            1,
            f"{package_root}/Seedance提示词.txt",
            "0" * 64,
            0,
            {
                "package_root": package_root,
                "formal_package_manifest": {
                    "files": {
                        "Seedance提示词.txt": "0" * 64,
                        "多宫格分镜.png": "1" * 64,
                        f"角色图/{leaf}": "2" * 64,
                    },
                    "aggregate_sha256": "3" * 64,
                },
            },
            None,
            (),
            "VALIDATED",
            "2026-07-23T00:00:00+00:00",
            (),
        )
    )

    with pytest.raises(CommandFailure, match="Seedance"):
        store.commit(
            command_id=f"unsafe-manifest-{leaf.encode('unicode_escape').decode()}",
            actor="test",
            drafts=(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    artifact["artifact_id"],
                    {"artifact": artifact},
                ),
            ),
        )


def test_seedance_manifest_precondition_rejects_casefold_aliases(
    approved_segment_project,
):
    store = approved_segment_project.store
    package_root = "episodes/ep001/05_seedance_tasks/seg-001/v01"
    artifact = record_to_dict(
        ArtifactRecord(
            "unsafe-manifest-alias",
            "SEEDANCE_TASK",
            "segment",
            "seg-001",
            1,
            f"{package_root}/Seedance提示词.txt",
            "0" * 64,
            0,
            {
                "package_root": package_root,
                "formal_package_manifest": {
                    "files": {
                        "Seedance提示词.txt": "0" * 64,
                        "多宫格分镜.png": "1" * 64,
                        "角色图/Hero.png": "2" * 64,
                        "角色图/hero.PNG": "3" * 64,
                    },
                    "aggregate_sha256": "4" * 64,
                },
            },
            None,
            (),
            "VALIDATED",
            "2026-07-23T00:00:00+00:00",
            (),
        )
    )

    with pytest.raises(CommandFailure, match="Seedance"):
        store.commit(
            command_id="unsafe-manifest-alias",
            actor="test",
            drafts=(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    artifact["artifact_id"],
                    {"artifact": artifact},
                ),
            ),
        )


def test_commit_rejects_duplicate_prepared_source(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "shared.bin"
    source.write_bytes(b"shared")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="duplicate-source",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(
                PreparedFile(source, "reports/first.v01.bin"),
                PreparedFile(source, "reports/second.v01.bin"),
            ),
        )

    assert failure.value.error_code == "INVALID_INPUT"
    assert source.exists()
    assert not (project / "reports" / "first.v01.bin").exists()
    assert not (project / "reports" / "second.v01.bin").exists()


def test_commit_rejects_duplicate_normalized_destination(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    first = project / "staging" / "first.bin"
    second = project / "staging" / "second.bin"
    first.write_bytes(b"first")
    second.write_bytes(b"second")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="duplicate-destination",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(
                PreparedFile(first, "reports/shared.v01.bin"),
                PreparedFile(second, "reports/shared.v01.bin"),
            ),
        )

    assert failure.value.error_code == "INVALID_INPUT"
    assert first.exists()
    assert second.exists()
    assert not (project / "reports" / "shared.v01.bin").exists()


@pytest.mark.parametrize(
    "destination",
    [
        "episodes/foo.v1/../../registry/artifacts.json",
        "episodes/foo.v1/../../project.json",
        "reports/./asset.v01.bin",
    ],
)
def test_prepared_destination_rejects_noncanonical_or_protected_paths(tmp_path, destination):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="path-policy",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, destination),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert source.exists()


def test_prepared_destination_rejects_absolute_path_even_inside_project(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    source = project / "staging" / "asset.bin"
    source.write_bytes(b"prepared")
    destination = str((project / "reports" / "absolute.v01.bin").resolve())

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="absolute-path",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, destination),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert source.exists()


def test_initialization_recovery_rejects_changed_substantive_manifest(tmp_path, monkeypatch):
    root = tmp_path / "projects" / "p"
    manifest = ProjectManifest(
        project_id="p",
        title="原项目",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=tuple(float(value) for value in range(1, 16)),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    original_commit = ProjectStore.commit

    def fail_commit(self, *args, **kwargs):
        raise OSError("simulated pre-event failure")

    monkeypatch.setattr(ProjectStore, "commit", fail_commit)
    with pytest.raises(OSError, match="simulated"):
        ProjectStore.initialize(root, manifest, "init-p", "test")
    monkeypatch.setattr(ProjectStore, "commit", original_commit)

    with pytest.raises(CommandFailure) as failure:
        ProjectStore.initialize(root, replace(manifest, title="被更改"), "init-p", "test")

    assert failure.value.error_code == "CONFLICT"
    assert not (root / "events" / "workflow.jsonl").exists()


def test_initialization_recovery_rejects_different_command_with_stale_stage(tmp_path, monkeypatch):
    root = tmp_path / "projects" / "p"
    manifest = ProjectManifest(
        project_id="p",
        title="项目",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=tuple(float(value) for value in range(1, 16)),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    original_commit = ProjectStore.commit

    def fail_commit(self, *args, **kwargs):
        raise OSError("simulated pre-event failure")

    monkeypatch.setattr(ProjectStore, "commit", fail_commit)
    with pytest.raises(OSError, match="simulated"):
        ProjectStore.initialize(root, manifest, "init-first", "test")
    monkeypatch.setattr(ProjectStore, "commit", original_commit)

    with pytest.raises(CommandFailure) as failure:
        ProjectStore.initialize(root, manifest, "init-second", "test")

    assert failure.value.error_code == "CONFLICT"
    assert not (root / "events" / "workflow.jsonl").exists()


def test_episode_event_rejects_aggregate_payload_identity_mismatch(tmp_path):
    project = init_project(tmp_path)
    store = ProjectStore(project)
    create_episode(store, "ep001", "Original", 90.0, "ep-1", "test")
    mismatched = episode_payload("ep001", 2)
    mismatched["title"] = "Overwrite"

    with pytest.raises(CommandFailure) as failure:
        store.commit(
            command_id="mismatched-episode",
            actor="test",
            drafts=(
                EventDraft(
                    "EPISODE_CREATED",
                    "episode",
                    "ep002",
                    mismatched,
                ),
            ),
        )

    assert failure.value.error_code == "INVALID_INPUT"
    assert store.snapshot()["episodes"]["ep001"]["title"] == "Original"
    assert "mismatched-episode" not in store.snapshot()["commands"]


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), float("-inf")])
def test_project_manifest_rejects_nonfinite_allowed_duration(duration):
    with pytest.raises(ValueError, match="finite"):
        ProjectManifest(
            project_id="p",
            title="项目",
            format="ai_manga_drama",
            target_audience="",
            genre="",
            visual_style="",
            default_aspect_ratio="9:16",
            default_resolution="1080x1920",
            seedance_allowed_durations_seconds=(duration,),
            video_duration_tolerance_seconds=1.0,
            created_at="2026-07-23T00:00:00+00:00",
            updated_at="2026-07-23T00:00:00+00:00",
        )


@pytest.mark.parametrize("tolerance", [float("nan"), float("inf"), float("-inf")])
def test_project_manifest_rejects_nonfinite_tolerance(tolerance):
    with pytest.raises(ValueError, match="finite"):
        ProjectManifest(
            project_id="p",
            title="项目",
            format="ai_manga_drama",
            target_audience="",
            genre="",
            visual_style="",
            default_aspect_ratio="9:16",
            default_resolution="1080x1920",
            seedance_allowed_durations_seconds=(1.0,),
            video_duration_tolerance_seconds=tolerance,
            created_at="2026-07-23T00:00:00+00:00",
            updated_at="2026-07-23T00:00:00+00:00",
        )


@pytest.mark.parametrize("duration", ["nan", "inf", "-inf"])
def test_episode_init_rejects_nonfinite_duration(tmp_path, duration):
    project = init_project(tmp_path)

    result = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", duration, "--command-id", "ep-nonfinite", "--json",
    )

    assert result.returncode == 2
    assert json_stdout(result)["error_code"] == "INVALID_INPUT"


def test_concurrent_initialization_binds_manifest_file_to_winning_event(tmp_path, monkeypatch):
    race_timeout_seconds = 15
    root = tmp_path / "projects" / "p"
    base = ProjectManifest(
        project_id="p",
        title="A",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=(1.0, 2.0),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    manifest_a = base
    manifest_b = replace(base, title="B")
    preflight_barrier = Barrier(2)
    stage_selection_barrier = Barrier(2)
    stage_check_lock = Lock()
    stage_check_count = 0
    thread_state = local()
    a_wrote_stage = Event()
    b_wrote_stage = Event()
    a_finished = Event()
    original_check = ProjectStore.check_initialize.__func__
    original_commit = ProjectStore.commit
    original_is_file = Path.is_file
    original_write_text = Path.write_text

    def racing_check(cls, checked_root, project, command_id):
        original_check(cls, checked_root, project, command_id)
        preflight_barrier.wait(timeout=race_timeout_seconds)

    def racing_is_file(path):
        nonlocal stage_check_count
        if (
            path.parent.name == "staging"
            and path.name.startswith("project-init-")
            and path.suffix == ".json"
        ):
            with stage_check_lock:
                intercept = stage_check_count < 2
                stage_check_count += 1
            if intercept:
                stage_selection_barrier.wait(timeout=race_timeout_seconds)
                return False
        return original_is_file(path)

    def racing_write_text(path, data, *args, **kwargs):
        if path.name.startswith("project-init-"):
            if thread_state.label == "A":
                result = original_write_text(path, data, *args, **kwargs)
                a_wrote_stage.set()
                assert b_wrote_stage.wait(timeout=race_timeout_seconds)
                return result
            assert a_wrote_stage.wait(timeout=race_timeout_seconds)
            result = original_write_text(path, data, *args, **kwargs)
            b_wrote_stage.set()
            return result
        return original_write_text(path, data, *args, **kwargs)

    def racing_commit(self, *args, **kwargs):
        if thread_state.label == "A":
            try:
                return original_commit(self, *args, **kwargs)
            finally:
                a_finished.set()
        assert a_finished.wait(timeout=race_timeout_seconds)
        return original_commit(self, *args, **kwargs)

    monkeypatch.setattr(ProjectStore, "check_initialize", classmethod(racing_check))
    monkeypatch.setattr(ProjectStore, "commit", racing_commit)
    monkeypatch.setattr(Path, "is_file", racing_is_file)
    monkeypatch.setattr(Path, "write_text", racing_write_text)

    def initialize(manifest, label):
        thread_state.label = label
        try:
            ProjectStore.initialize(root, manifest, "init-race", "test")
            return "ok"
        except CommandFailure as exc:
            return exc.error_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = (
            executor.submit(initialize, manifest_a, "A"),
            executor.submit(initialize, manifest_b, "B"),
        )
        results = [future.result() for future in futures]

    assert sorted(results) == ["CONFLICT", "ok"]
    event = json.loads((root / "events" / "workflow.jsonl").read_text(encoding="utf-8"))
    manifest_file = json.loads((root / "project.json").read_text(encoding="utf-8"))
    assert manifest_file == event["payload"]


def test_project_manifest_source_must_match_initialization_draft(tmp_path):
    root = tmp_path / "projects" / "p"
    for relative in ("registry", "events", "discussions", "task_packets", "staging", "reports"):
        (root / relative).mkdir(parents=True, exist_ok=True)
    requested = ProjectManifest(
        project_id="p",
        title="Requested",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=(1.0,),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    staged_payload = {**record_to_dict(requested), "title": "Different"}
    source = root / "staging" / "project-init.json"
    source.write_text(json.dumps(staged_payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(CommandFailure) as failure:
        ProjectStore(root).commit(
            command_id="init-mismatch",
            actor="test",
            drafts=(
                EventDraft(
                    "PROJECT_INITIALIZED",
                    "project",
                    "p",
                    record_to_dict(requested),
                ),
            ),
            files=(PreparedFile(source, "project.json"),),
        )

    assert failure.value.error_code == "CONFLICT"
    assert source.exists()
    assert not (root / "project.json").exists()
    assert not (root / "events" / "workflow.jsonl").exists()


@pytest.mark.parametrize(
    "destination",
    [
        "Registry/orphan.v01.json",
        "EVENTS/orphan.v01.json",
        "StAgInG/orphan.v01.json",
        "Project.JSON",
    ],
)
def test_protected_destinations_are_case_insensitive(tmp_path, destination):
    project = init_project(tmp_path)
    source = project / "staging" / "case.bin"
    source.write_bytes(b"prepared")

    with pytest.raises(CommandFailure) as failure:
        ProjectStore(project).commit(
            command_id=f"case-{destination}",
            actor="test",
            drafts=(EventDraft("NOOP", "project", "p", {}),),
            files=(PreparedFile(source, destination),),
        )

    assert failure.value.error_code == "OUTPUT_SCOPE_VIOLATION"
    assert source.exists()


def test_validate_and_rebuild_reject_substantive_project_manifest_divergence(tmp_path):
    project = init_project(tmp_path)
    manifest_path = project / "project.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["title"] = "Changed outside event log"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8")

    report = ProjectStore(project).validate()
    rebuild = run_cli("rebuild-status", "--project", str(project), "--json")

    assert any(
        issue.error_code == "EVENT_REGISTRY_DIVERGED" and issue.path == "project.json"
        for issue in report.errors
    )
    assert rebuild.returncode == 4
    assert json_stdout(rebuild)["error_code"] == "EVENT_REGISTRY_DIVERGED"


def test_concurrent_initializer_never_adopts_another_requested_payload(tmp_path, monkeypatch):
    root = tmp_path / "projects" / "p"
    base = ProjectManifest(
        project_id="p",
        title="A",
        format="ai_manga_drama",
        target_audience="",
        genre="",
        visual_style="",
        default_aspect_ratio="9:16",
        default_resolution="1080x1920",
        seedance_allowed_durations_seconds=(1.0,),
        video_duration_tolerance_seconds=1.0,
        created_at="2026-07-23T00:00:00+00:00",
        updated_at="2026-07-23T00:00:00+00:00",
    )
    manifest_a = base
    manifest_b = replace(base, title="B")
    thread_state = local()
    b_finished_preflight = Event()
    a_staged = Event()
    b_finished = Event()
    original_check = ProjectStore.check_initialize.__func__
    original_glob = Path.glob
    original_write_text = Path.write_text
    original_commit = ProjectStore.commit

    def interleaved_check(cls, checked_root, project, command_id):
        original_check(cls, checked_root, project, command_id)
        if thread_state.label == "B":
            b_finished_preflight.set()

    def interleaved_glob(path, pattern):
        if thread_state.label == "B" and path.name == "staging":
            assert a_staged.wait(timeout=5)
        return original_glob(path, pattern)

    def interleaved_write_text(path, data, *args, **kwargs):
        result = original_write_text(path, data, *args, **kwargs)
        if thread_state.label == "A" and path.name.startswith("project-init-"):
            a_staged.set()
        return result

    def interleaved_commit(self, *args, **kwargs):
        if thread_state.label == "A":
            assert b_finished.wait(timeout=5)
        return original_commit(self, *args, **kwargs)

    monkeypatch.setattr(ProjectStore, "check_initialize", classmethod(interleaved_check))
    monkeypatch.setattr(ProjectStore, "commit", interleaved_commit)
    monkeypatch.setattr(Path, "glob", interleaved_glob)
    monkeypatch.setattr(Path, "write_text", interleaved_write_text)

    def initialize(manifest, label):
        thread_state.label = label
        try:
            ProjectStore.initialize(root, manifest, "init-adoption", "test")
            return "ok"
        except CommandFailure as exc:
            return exc.error_code
        finally:
            if label == "B":
                b_finished.set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_b = executor.submit(initialize, manifest_b, "B")
        assert b_finished_preflight.wait(timeout=5)
        future_a = executor.submit(initialize, manifest_a, "A")
        result_b = future_b.result()
        result_a = future_a.result()

    event = json.loads((root / "events" / "workflow.jsonl").read_text(encoding="utf-8"))
    assert result_a == "ok"
    assert result_b == "CONFLICT" or (
        result_b == "ok" and event["payload"]["title"] == "B"
    )
    assert len((root / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_project_init_retry_rejects_missing_manifest_without_duplicate_event(tmp_path):
    project = init_project(tmp_path)
    (project / "project.json").unlink()

    result = run_cli(
        "project-init", "--root", str(project.parent), "--name", "p", "--title", "测试项目",
        "--command-id", "init-p", "--json",
    )

    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "EVENT_REGISTRY_DIVERGED"
    assert len((project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_project_init_retry_rejects_changed_manifest_without_duplicate_event(tmp_path):
    project = init_project(tmp_path)
    manifest_path = project / "project.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["title"] = "Changed"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8")

    result = run_cli(
        "project-init", "--root", str(project.parent), "--name", "p", "--title", "测试项目",
        "--command-id", "init-p", "--json",
    )

    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "EVENT_REGISTRY_DIVERGED"
    assert len((project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1
