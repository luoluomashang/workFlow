from __future__ import annotations

# ruff: noqa: F401, F811

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.helpers import (
    approved_segment_project,
    approved_visual_project,
    json_stdout,
    make_av_clip,
    make_segment_av_clip,
    make_silent_clip,
    prechecked_storyboard_project,
    prechecked_video_project,
    run_cli,
    two_segment_project,
)
from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import EventDraft
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.kernel.models import ValidationReport
from ai_manga_workflow.services.media import (
    _task_context,
    import_segment_video,
    probe_media,
)
from ai_manga_workflow.services.postproduction import (
    build_capcut_package,
    build_roughcut,
)


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg required",
)


def _episode_task_snapshot(fixture, segment_id: str) -> tuple[dict, dict, list[str]]:
    snapshot = ProjectStore(fixture.root).snapshot()
    approvals = sorted(
        (
            approval
            for approval in snapshot["approvals"].values()
            if approval.get("gate_type") == "STORYBOARD_GATE"
            and approval.get("scope_type") == "segment"
            and approval.get("status") == "APPROVED"
        ),
        key=lambda approval: approval["scope_id"],
    )
    combined_pairs: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for approval in approvals:
        for artifact_id, digest in zip(
            approval["reviewed_artifact_ids"],
            approval["reviewed_artifact_hashes"],
        ):
            if artifact_id not in seen_ids:
                seen_ids.add(artifact_id)
                combined_pairs.append((artifact_id, digest))
    combined = {
        **approvals[0],
        "approval_id": "approval-episode-task-test",
        "scope_type": "episode",
        "scope_id": "ep001",
        "reviewed_artifact_ids": [pair[0] for pair in combined_pairs],
        "reviewed_artifact_hashes": [pair[1] for pair in combined_pairs],
    }
    snapshot["approvals"][combined["approval_id"]] = combined
    task = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "SEEDANCE_TASK"
        and artifact.get("owner_id") == segment_id
        and artifact.get("status") == "VALIDATED"
    )
    bound_ids = list(task["media_metadata"]["storyboard_gate_artifact_ids"])
    assert set(task["input_artifact_ids"]).issubset(bound_ids)
    assert task["media_metadata"]["storyboard_gate_artifact_hashes"] == [
        snapshot["artifacts"][artifact_id]["sha256"]
        for artifact_id in bound_ids
    ]
    task["media_metadata"]["storyboard_gate_approval_id"] = combined["approval_id"]
    return snapshot, task, bound_ids


def test_media_episode_task_approval_ids_and_hashes_are_exact_zip(
    two_segment_project,
    monkeypatch,
):
    snapshot, _, bound_ids = _episode_task_snapshot(
        two_segment_project,
        "seg-001",
    )
    monkeypatch.setattr(
        "ai_manga_workflow.services.media.precheck_seedance_package",
        lambda store, segment_id: ValidationReport(errors=()),
    )

    _, _, task_fact = _task_context(
        ProjectStore(two_segment_project.root),
        snapshot,
        "seg-001",
    )

    approval_fact = task_fact["storyboard_approvals"][0]
    episode_approval = snapshot["approvals"]["approval-episode-task-test"]
    hash_by_id = dict(
        zip(
            episode_approval["reviewed_artifact_ids"],
            episode_approval["reviewed_artifact_hashes"],
        )
    )
    assert approval_fact["reviewed_artifact_ids"] == bound_ids
    assert approval_fact["reviewed_artifact_hashes"] == [
        hash_by_id[artifact_id] for artifact_id in bound_ids
    ]
    assert len(approval_fact["reviewed_artifact_ids"]) == len(
        approval_fact["reviewed_artifact_hashes"]
    )


def test_media_task_rejects_prompt_grid_or_scope_rebind(
    two_segment_project,
    monkeypatch,
):
    snapshot, task, bound_ids = _episode_task_snapshot(
        two_segment_project,
        "seg-001",
    )
    monkeypatch.setattr(
        "ai_manga_workflow.services.media.precheck_seedance_package",
        lambda store, segment_id: ValidationReport(errors=()),
    )
    other_prompt = next(
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact.get("artifact_type") == "SEEDANCE_PROMPT"
        and artifact.get("owner_id") == "seg-002"
    )
    assert other_prompt not in bound_ids
    task["media_metadata"]["prompt_artifact_id"] = other_prompt

    with pytest.raises(
        CommandFailure,
        match="TASK_PACKET_STALE|GATE_NOT_PASSED|provenance",
    ):
        _task_context(
            ProjectStore(two_segment_project.root),
            snapshot,
            "seg-001",
        )

    task["media_metadata"]["prompt_artifact_id"] = next(
        artifact_id
        for artifact_id in bound_ids
        if snapshot["artifacts"][artifact_id]["artifact_type"]
        == "SEEDANCE_PROMPT"
    )
    snapshot["approvals"]["approval-episode-task-test"]["scope_id"] = "ep-other"
    with pytest.raises(
        CommandFailure,
        match="TASK_PACKET_STALE|GATE_NOT_PASSED|provenance",
    ):
        _task_context(
            ProjectStore(two_segment_project.root),
            snapshot,
            "seg-001",
        )


def test_video_import_requires_real_audio_and_does_not_approve(
    prechecked_video_project, tmp_path
):
    silent = make_silent_clip(tmp_path / "silent.mp4", duration=3.0)
    rejected = run_cli(
        "video-import",
        "--project",
        str(prechecked_video_project.root),
        "--segment",
        "seg-001",
        "--source",
        str(silent),
        "--command-id",
        "raw-1",
        "--json",
    )
    assert rejected.returncode == 4
    assert json_stdout(rejected)["error_code"] == "VIDEO_AUDIO_STREAM_MISSING"

    good = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "good.mp4")
    imported = run_cli(
        "video-import",
        "--project",
        str(prechecked_video_project.root),
        "--segment",
        "seg-001",
        "--source",
        str(good),
        "--command-id",
        "raw-2",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    assert json_stdout(imported)["segment_phase"] == "VIDEO_IMPORTED"


def test_missing_or_unapproved_segment_blocks_roughcut(two_segment_project):
    result = run_cli(
        "roughcut-build",
        "--project",
        str(two_segment_project.root),
        "--episode",
        "ep001",
        "--command-id",
        "rough-1",
        "--json",
    )
    assert result.returncode == 3
    assert json_stdout(result)["error_code"] == "GATE_NOT_PASSED"
    assert not (
        two_segment_project.episode_root / "08_rough_cut" / "rough_cut.mp4"
    ).exists()


def test_video_import_duration_failure_is_atomic_and_same_hash_is_idempotent(
    prechecked_video_project, tmp_path
):
    before = len(prechecked_video_project.store._read_event_dicts())
    wrong_duration = make_av_clip(tmp_path / "wrong.mp4", duration=1.0)
    rejected = run_cli(
        "video-import", "--project", str(prechecked_video_project.root),
        "--segment", "seg-001", "--source", str(wrong_duration),
        "--command-id", "wrong-duration", "--json",
    )
    assert rejected.returncode == 4
    assert json_stdout(rejected)["error_code"] == "VIDEO_DURATION_OUT_OF_TOLERANCE"
    assert len(prechecked_video_project.store._read_event_dicts()) == before

    good = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "good.mp4")
    first = run_cli(
        "video-import", "--project", str(prechecked_video_project.root),
        "--segment", "seg-001", "--source", str(good),
        "--command-id", "same-hash-1", "--json",
    )
    again = run_cli(
        "video-import", "--project", str(prechecked_video_project.root),
        "--segment", "seg-001", "--source", str(good),
        "--command-id", "same-hash-2", "--json",
    )
    assert first.returncode == again.returncode == 0
    assert json_stdout(first)["artifact_id"] == json_stdout(again)["artifact_id"]


def _import_and_approve(project, segment_id: str, source: Path, command: str) -> dict:
    imported = run_cli(
        "video-import",
        "--project",
        str(project.root),
        "--segment",
        segment_id,
        "--source",
        str(source),
        "--command-id",
        f"{command}-import",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    data = json_stdout(imported)
    snapshot = ProjectStore(project.root).snapshot()
    evidence = [
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("version")
        == snapshot["artifacts"][data["artifact_id"]]["version"]
        and artifact.get("artifact_type")
        in {
            "RAW_VIDEO",
            "VIDEO_REVIEW",
            "VIDEO_REVIEW_FIRST_FRAME",
            "VIDEO_REVIEW_LAST_FRAME",
        }
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    approved = run_cli(
        "approve",
        "--project",
        str(project.root),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "segment",
        "--scope-id",
        segment_id,
        *sum((["--artifact-id", artifact_id] for artifact_id in evidence), []),
        "--decision",
        "PASS",
        "--note",
        "ok",
        "--command-id",
        f"{command}-pass",
        "--json",
    )
    assert approved.returncode == 0, approved.stderr
    return data


def _current_video_evidence_ids(project, segment_id: str) -> list[str]:
    snapshot = ProjectStore(project.root).snapshot()
    raw_id = snapshot["segments"][segment_id]["active_raw_video_artifact_id"]
    return [
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and (
            artifact.get("artifact_id") == raw_id
            or artifact.get("media_metadata", {}).get(
                "raw_video_artifact_id"
            )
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


def _approve_current_rough(project, rough: dict, command: str) -> str:
    snapshot = ProjectStore(project.root).snapshot()
    report_id = next(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT_REPORT"
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    result = run_cli(
        "approve", "--project", str(project.root),
        "--gate", "ROUGH_CUT_GATE", "--scope", "episode", "--scope-id", "ep001",
        "--artifact-id", rough["artifact_id"], "--artifact-id", report_id,
        "--decision", "PASS", "--note", "ok", "--command-id", command,
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return report_id


def test_two_native_audio_clips_make_playable_roughcut_and_capcut_handoff(
    two_segment_project, tmp_path
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "first.mp4", color="red"),
        "first",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "second.mp4", color="blue"),
        "second",
    )
    repeated_video_pass = run_cli(
        "approve",
        "--project",
        str(two_segment_project.root),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "segment",
        "--scope-id",
        "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    two_segment_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision",
        "PASS",
        "--note",
        "ok",
        "--command-id",
        "first-pass-repeated",
        "--json",
    )
    assert repeated_video_pass.returncode == 0, repeated_video_pass.stderr
    current_video_approvals = [
        approval
        for approval in ProjectStore(two_segment_project.root)
        .snapshot()["approvals"].values()
        if approval.get("gate_type") == "VIDEO_GATE"
        and approval.get("scope_type") == "segment"
        and approval.get("scope_id") == "seg-001"
        and approval.get("status") == "APPROVED"
    ]
    assert len(current_video_approvals) == 1
    rough = run_cli("roughcut-build", "--project", str(two_segment_project.root), "--episode", "ep001", "--command-id", "real-rough", "--json")
    assert rough.returncode == 0, rough.stderr
    rough_id = json_stdout(rough)["artifact_id"]
    rough_path = two_segment_project.root / json_stdout(rough)["roughcut"]
    assert rough_path.stat().st_size > 0
    snapshot = ProjectStore(two_segment_project.root).snapshot()
    report_id = next(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT_REPORT"
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    passed = run_cli("approve", "--project", str(two_segment_project.root), "--gate", "ROUGH_CUT_GATE", "--scope", "episode", "--scope-id", "ep001", "--artifact-id", rough_id, "--artifact-id", report_id, "--decision", "PASS", "--note", "ok", "--command-id", "rough-pass", "--json")
    assert passed.returncode == 0, passed.stderr
    repeated_rough_pass = run_cli(
        "approve",
        "--project",
        str(two_segment_project.root),
        "--gate",
        "ROUGH_CUT_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--artifact-id",
        rough_id,
        "--artifact-id",
        report_id,
        "--decision",
        "PASS",
        "--note",
        "ok",
        "--command-id",
        "rough-pass-repeated",
        "--json",
    )
    assert repeated_rough_pass.returncode == 0, repeated_rough_pass.stderr
    current_rough_approvals = [
        approval
        for approval in ProjectStore(two_segment_project.root)
        .snapshot()["approvals"].values()
        if approval.get("gate_type") == "ROUGH_CUT_GATE"
        and approval.get("scope_type") == "episode"
        and approval.get("scope_id") == "ep001"
        and approval.get("status") == "APPROVED"
    ]
    assert len(current_rough_approvals) == 1
    package = run_cli("capcut-package", "--project", str(two_segment_project.root), "--episode", "ep001", "--command-id", "capcut-1", "--json")
    assert package.returncode == 0, package.stderr
    package_root = two_segment_project.root / json_stdout(package)["package_root"]
    assert {"segment_order.json", "edit_notes.md", "locked_hashes.json", "import_checklist.md", "rough_cut_reference.mp4"}.issubset({item.name for item in package_root.iterdir()})
    assert not list(package_root.rglob("*.srt"))


def test_video_repair_requires_new_import_then_exact_segment_gate_pass(
    prechecked_video_project, tmp_path
):
    initial = run_cli("video-import", "--project", str(prechecked_video_project.root), "--segment", "seg-001", "--source", str(make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "old.mp4")), "--command-id", "repair-old", "--json")
    json_stdout(initial)
    rejected = run_cli(
        "approve", "--project", str(prechecked_video_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    prechecked_video_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "MINOR_FIX", "--note", "audio transition",
        "--command-id", "repair-reject", "--json",
    )
    assert rejected.returncode == 0, rejected.stderr
    repairing_status = json_stdout(
        run_cli(
            "status", "--project", str(prechecked_video_project.root),
            "--episode", "ep001", "--json",
        )
    )
    repairing_action = json_stdout(
        run_cli(
            "next-action", "--project", str(prechecked_video_project.root),
            "--episode", "ep001", "--json",
        )
    )
    assert repairing_status["segments"]["seg-001"] == "REPAIRING"
    assert repairing_status["current_phase"] == "VIDEO_PRODUCTION"
    assert "repair or reimport the real Seedance clip" in repairing_action["next_action"]
    repair_id = next(iter(prechecked_video_project.store.snapshot()["repairs"]))
    changed = run_cli("video-import", "--project", str(prechecked_video_project.root), "--segment", "seg-001", "--source", str(make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "new.mp4", color="blue")), "--command-id", "repair-new", "--json")
    assert changed.returncode == 0, changed.stderr
    new = json_stdout(changed)
    submitted = run_cli("repair-submit", "--project", str(prechecked_video_project.root), "--repair-id", repair_id, "--artifact-id", new["artifact_id"], "--artifact-id", new["review_artifact_id"], "--command-id", "repair-submit-1", "--json")
    assert submitted.returncode == 0, submitted.stderr
    passed = run_cli(
        "approve", "--project", str(prechecked_video_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    prechecked_video_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "PASS", "--note", "fixed",
        "--command-id", "repair-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr
    current = prechecked_video_project.store.snapshot()
    assert current["segments"]["seg-001"]["current_phase"] == "VIDEO_APPROVED"
    assert current["repairs"][repair_id]["status"] == "VERIFIED"


def test_review_critical_1_semantic_replay_conflicts_on_changed_payload(
    prechecked_video_project, tmp_path
):
    red = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "red.mp4", color="red")
    blue = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "blue.mp4", color="blue")
    first = import_segment_video(
        ProjectStore(prechecked_video_project.root),
        "seg-001",
        red,
        "review-replay-import",
        "test",
    )
    with pytest.raises(CommandFailure) as exc:
        import_segment_video(
            ProjectStore(prechecked_video_project.root),
            "seg-001",
            blue,
            "review-replay-import",
            "test",
        )
    assert exc.value.error_code == "CONFLICT"
    replay = import_segment_video(
        ProjectStore(prechecked_video_project.root),
        "seg-001",
        red,
        "review-replay-import",
        "test",
    )
    assert replay.data == first.data


def test_review_critical_2_import_copies_before_probe_and_locks_package(
    prechecked_video_project, tmp_path, monkeypatch
):
    source = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "race.mp4", color="red")
    replacement = make_segment_av_clip(
        prechecked_video_project,
        "seg-001",
        tmp_path / "replacement.mp4",
        color="blue",
    )
    original_copy = shutil.copy2
    mutated = False

    def racing_copy(src, dst, *args, **kwargs):
        nonlocal mutated
        if Path(src) == source and not mutated:
            mutated = True
            source.write_bytes(replacement.read_bytes())
        return original_copy(src, dst, *args, **kwargs)

    monkeypatch.setattr("ai_manga_workflow.services.media.shutil.copy2", racing_copy)
    result = import_segment_video(
        ProjectStore(prechecked_video_project.root),
        "seg-001",
        source,
        "review-source-race",
        "test",
    )
    artifact = ProjectStore(prechecked_video_project.root).snapshot()["artifacts"][
        result.data["artifact_id"]
    ]
    assert file_sha256(prechecked_video_project.root / artifact["relative_path"]) == artifact["sha256"]


def test_review_critical_3_video_gate_scope_stage_and_new_version_repair(
    prechecked_video_project, tmp_path
):
    initial = _import_and_approve(
        prechecked_video_project,
        "seg-001",
        make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "old-review.mp4"),
        "scope-old",
    )
    episode_gate = run_cli(
        "approve", "--project", str(prechecked_video_project.root),
        "--gate", "VIDEO_GATE", "--scope", "episode", "--scope-id", "ep001",
        "--artifact-id", initial["artifact_id"],
        "--artifact-id", initial["review_artifact_id"],
        "--decision", "PASS", "--note", "no", "--command-id", "episode-video-gate",
        "--json",
    )
    assert episode_gate.returncode == 2
    review_stage = run_cli(
        "stage-prepare", "--project", str(prechecked_video_project.root),
        "--stage", "video_review", "--scope", "segment", "--scope-id", "seg-001",
        "--command-id", "video-review-stage", "--json",
    )
    assert review_stage.returncode == 0, review_stage.stderr
    snapshot = ProjectStore(prechecked_video_project.root).snapshot()
    raw = snapshot["artifacts"][initial["artifact_id"]]
    rejected = run_cli(
        "approve", "--project", str(prechecked_video_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    prechecked_video_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "MINOR_FIX", "--note", "redo",
        "--command-id", "old-version-rejected", "--json",
    )
    assert rejected.returncode == 0, rejected.stderr
    repair_id = next(
        repair_id
        for repair_id, repair in ProjectStore(prechecked_video_project.root)
        .snapshot()["repairs"].items()
        if repair.get("source_approval_id") == json_stdout(rejected)["approval_id"]
    )
    unchanged = run_cli(
        "repair-submit", "--project", str(prechecked_video_project.root),
        "--repair-id", repair_id, "--artifact-id", raw["artifact_id"],
        "--artifact-id", initial["review_artifact_id"],
        "--command-id", "unchanged-repair-submit", "--json",
    )
    assert unchanged.returncode != 0


def test_review_critical_4_roughcut_rechecks_raw_at_commit(
    two_segment_project, tmp_path, monkeypatch
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "lock-red.mp4", color="red"),
        "lock-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "lock-blue.mp4", color="blue"),
        "lock-blue",
    )
    original_commit = ProjectStore.commit
    changed = False

    def tampering_commit(self, command_id, actor, drafts, files=(), expected_hashes=None):
        nonlocal changed
        if command_id == "rough-lock-review" and not changed:
            changed = True
            snapshot = self.snapshot()
            raw_id = snapshot["segments"]["seg-001"]["active_approved_video_artifact_id"]
            raw_path = self.root / snapshot["artifacts"][raw_id]["relative_path"]
            raw_path.write_bytes(raw_path.read_bytes() + b"tamper")
        return original_commit(self, command_id, actor, drafts, files, expected_hashes)

    monkeypatch.setattr(ProjectStore, "commit", tampering_commit)
    with pytest.raises(CommandFailure) as exc:
        build_roughcut(
            ProjectStore(two_segment_project.root),
            "ep001",
            "rough-lock-review",
            "test",
        )
    assert exc.value.error_code in {"CONFLICT", "ARTIFACT_HASH_MISMATCH"}


def test_review_important_1_frames_report_and_package_files_are_registered(
    two_segment_project, tmp_path
):
    red_source = make_segment_av_clip(
        two_segment_project,
        "seg-001",
        tmp_path / "evidence-red.mp4",
        color="red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-001",
        red_source,
        "evidence-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "evidence-blue.mp4", color="blue"),
        "evidence-blue",
    )
    snapshot = ProjectStore(two_segment_project.root).snapshot()
    first_frame = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "VIDEO_REVIEW_FIRST_FRAME"
        and artifact.get("owner_id") == "seg-001"
    )
    frame_path = two_segment_project.root / first_frame["relative_path"]
    frame_path.write_bytes(b"tampered")
    evidence_ids = _current_video_evidence_ids(
        two_segment_project, "seg-001"
    )
    gate = run_cli(
        "approve", "--project", str(two_segment_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in evidence_ids
            ),
            [],
        ),
        "--decision", "PASS", "--note", "bad", "--command-id", "tampered-frame-gate",
        "--json",
    )
    assert gate.returncode == 4
    with pytest.raises(CommandFailure) as exc:
        import_segment_video(
            ProjectStore(two_segment_project.root),
            "seg-001",
            red_source,
            "tampered-frame-reuse",
            "test",
        )
    assert exc.value.error_code in {
        "ARTIFACT_HASH_MISMATCH",
        "ARTIFACT_MISSING",
    }


def test_review_important_2_repeated_builds_keep_one_current(
    two_segment_project, tmp_path
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "single-red.mp4", color="red"),
        "single-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "single-blue.mp4", color="blue"),
        "single-blue",
    )
    first = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "rough-current-a",
        "test",
    )
    second = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "rough-current-b",
        "test",
    )
    current = [
        artifact
        for artifact in ProjectStore(two_segment_project.root)
        .snapshot()["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT"
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    assert first.data["artifact_id"] == second.data["artifact_id"]
    assert len(current) == 1


def test_review_important_3_media_tool_parameters_and_errors_are_stable(
    prechecked_video_project, tmp_path
):
    source = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "tool-path.mp4")
    with pytest.raises(CommandFailure) as exc:
        import_segment_video(
            ProjectStore(prechecked_video_project.root),
            "seg-001",
            source,
            "missing-frame-tool",
            "test",
            ffmpeg_bin="definitely-not-ffmpeg",
        )
    assert exc.value.error_code == "FFMPEG_FAILED"


def test_review_important_4_two_segment_fixture_uses_public_services(
    two_segment_project,
):
    snapshot = ProjectStore(two_segment_project.root).snapshot()
    assert snapshot["episodes"]["ep001"]["segment_order"] == ["seg-001", "seg-002"]
    for segment_id in ("seg-001", "seg-002"):
        segment = snapshot["segments"][segment_id]
        assert segment["current_phase"] == "VIDEO_TASK_PRECHECKED"
        assert any(
            artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") == "STORYBOARD"
            and artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
            for artifact in snapshot["artifacts"].values()
        )
        assert any(
            artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") == "SEEDANCE_TASK"
            and artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
            for artifact in snapshot["artifacts"].values()
        )
    assert ProjectStore(two_segment_project.root).validate().ok


@pytest.mark.parametrize(
    "command_id",
    [
        "../escape",
        r"..\escape",
        "/absolute/escape",
        r"C:\absolute\escape",
        "CON",
    ],
)
def test_review_important_5_command_id_is_never_a_path(
    prechecked_video_project, tmp_path, command_id
):
    source = make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / f"safe-{abs(hash(command_id))}.mp4")
    before = {path.resolve() for path in prechecked_video_project.root.rglob("*")}
    import_segment_video(
        ProjectStore(prechecked_video_project.root),
        "seg-001",
        source,
        command_id,
        "test",
    )
    after = {path.resolve() for path in prechecked_video_project.root.rglob("*")}
    created = after - before
    safe_root = (
        prechecked_video_project.root / "staging" / "imports"
    ).resolve()
    assert all(
        path.is_relative_to(prechecked_video_project.root.resolve())
        and (
            "staging" not in path.parts
            or path.is_relative_to(safe_root)
            or ".transactions" in path.parts
        )
        for path in created
    )


def test_review_minor_1_probe_rejects_nonfinite_or_unusable_metadata(
    tmp_path, monkeypatch
):
    source = tmp_path / "fake.mp4"
    source.write_bytes(b"x")
    payload = {
        "format": {"duration": "NaN"},
        "streams": [
            {
                "codec_type": "video",
                "width": 0,
                "height": 0,
                "codec_name": "",
                "r_frame_rate": "0/0",
            },
            {
                "codec_type": "audio",
                "codec_name": "",
                "sample_rate": "0",
            },
        ],
    }
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0],
            0,
            json.dumps(payload),
            "",
        ),
    )
    with pytest.raises(CommandFailure) as exc:
        probe_media(source)
    assert exc.value.error_code == "MEDIA_PROBE_FAILED"


def test_review_minor_2_capcut_order_includes_locked_timing(
    two_segment_project, tmp_path
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "timing-red.mp4", color="red"),
        "timing-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "timing-blue.mp4", color="blue"),
        "timing-blue",
    )
    rough = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "timing-rough",
        "test",
    )
    snapshot = ProjectStore(two_segment_project.root).snapshot()
    report_id = next(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "ROUGH_CUT_REPORT"
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    )
    approved = run_cli(
        "approve", "--project", str(two_segment_project.root),
        "--gate", "ROUGH_CUT_GATE", "--scope", "episode", "--scope-id", "ep001",
        "--artifact-id", rough.data["artifact_id"], "--artifact-id", report_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "timing-rough-pass",
        "--json",
    )
    assert approved.returncode == 0, approved.stderr
    package = build_capcut_package(
        ProjectStore(two_segment_project.root),
        "ep001",
        "timing-capcut",
        "test",
    )
    order = json.loads(
        (two_segment_project.root / package.data["package_root"] / "segment_order.json")
        .read_text(encoding="utf-8")
    )
    assert all(
        {"time_range", "target_duration_seconds", "probed_duration_seconds"}
        <= set(item)
        for item in order
    )


def test_three_writers_recover_publication_gap_and_replay_exactly(
    two_segment_project, tmp_path, monkeypatch
):
    import ai_manga_workflow.kernel.store as store_module

    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "recover-red.mp4", color="red"),
        "recover-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "recover-blue.mp4", color="blue"),
        "recover-blue",
    )

    original_replace = store_module.os.replace
    fail_commands = {
        "recover-import": True,
        "recover-rough": True,
        "recover-capcut": True,
    }

    def fail_event_publication(source, destination):
        destination_path = Path(destination)
        if destination_path.name == "workflow.jsonl":
            pending = [
                command_id
                for command_id, should_fail in fail_commands.items()
                if should_fail
                and ProjectStore(two_segment_project.root).pending_transaction(
                    command_id
                )
                is not None
            ]
            if pending:
                fail_commands[pending[0]] = False
                raise OSError("injected publication gap")
        return original_replace(source, destination)

    monkeypatch.setattr(store_module.os, "replace", fail_event_publication)

    repair_review = run_cli(
        "approve", "--project", str(two_segment_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    two_segment_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "MINOR_FIX", "--note", "recover",
        "--command-id", "recover-reject", "--json",
    )
    assert repair_review.returncode == 0, repair_review.stderr
    repaired_source = make_segment_av_clip(
        two_segment_project,
        "seg-001",
        tmp_path / "recover-new.mp4",
        color="green",
    )
    with pytest.raises(OSError):
        import_segment_video(
            ProjectStore(two_segment_project.root),
            "seg-001",
            repaired_source,
            "recover-import",
            "test",
        )
    imported = import_segment_video(
        ProjectStore(two_segment_project.root),
        "seg-001",
        repaired_source,
        "recover-import",
        "test",
    )
    assert (
        import_segment_video(
            ProjectStore(two_segment_project.root),
            "seg-001",
            repaired_source,
            "recover-import",
            "test",
        ).data
        == imported.data
    )
    repair_id = next(
        repair_id
        for repair_id, repair in ProjectStore(two_segment_project.root)
        .snapshot()["repairs"].items()
        if repair.get("source_approval_id")
        == json_stdout(repair_review)["approval_id"]
    )
    submitted = run_cli(
        "repair-submit", "--project", str(two_segment_project.root),
        "--repair-id", repair_id,
        "--artifact-id", imported.data["artifact_id"],
        "--artifact-id", imported.data["review_artifact_id"],
        "--command-id", "recover-submit", "--json",
    )
    assert submitted.returncode == 0, submitted.stderr
    repaired_gate = run_cli(
        "approve", "--project", str(two_segment_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    two_segment_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "PASS", "--note", "recovered",
        "--command-id", "recover-video-pass", "--json",
    )
    assert repaired_gate.returncode == 0, repaired_gate.stderr

    with pytest.raises(OSError):
        build_roughcut(
            ProjectStore(two_segment_project.root),
            "ep001",
            "recover-rough",
            "test",
        )
    rough = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "recover-rough",
        "test",
    )
    assert (
        build_roughcut(
            ProjectStore(two_segment_project.root),
            "ep001",
            "recover-rough",
            "test",
        ).data
        == rough.data
    )
    _approve_current_rough(
        two_segment_project,
        rough.data,
        "recover-rough-pass",
    )
    with pytest.raises(OSError):
        build_capcut_package(
            ProjectStore(two_segment_project.root),
            "ep001",
            "recover-capcut",
            "test",
        )
    package = build_capcut_package(
        ProjectStore(two_segment_project.root),
        "ep001",
        "recover-capcut",
        "test",
    )
    assert (
        build_capcut_package(
            ProjectStore(two_segment_project.root),
            "ep001",
            "recover-capcut",
            "test",
        ).data
        == package.data
    )
    assert not any(fail_commands.values())


def test_rough_and_capcut_changed_semantics_conflict(
    two_segment_project, tmp_path
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "semantic-red.mp4", color="red"),
        "semantic-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "semantic-blue.mp4", color="blue"),
        "semantic-blue",
    )
    rough = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "semantic-rough",
        "test",
    )
    with pytest.raises(CommandFailure) as rough_conflict:
        build_roughcut(
            ProjectStore(two_segment_project.root),
            "ep001",
            "semantic-rough",
            "test",
            ffmpeg_bin="different-ffmpeg",
        )
    assert rough_conflict.value.error_code == "CONFLICT"
    _approve_current_rough(
        two_segment_project,
        rough.data,
        "semantic-rough-pass",
    )
    package = build_capcut_package(
        ProjectStore(two_segment_project.root),
        "ep001",
        "semantic-capcut",
        "test",
    )
    assert (
        build_capcut_package(
            ProjectStore(two_segment_project.root),
            "ep001",
            "semantic-capcut",
            "test",
        ).data
        == package.data
    )
    events_before = len(ProjectStore(two_segment_project.root)._read_event_dicts())
    assert (
        build_capcut_package(
            ProjectStore(two_segment_project.root),
            "ep001",
            "semantic-capcut",
            "test",
        ).data
        == package.data
    )
    assert len(ProjectStore(two_segment_project.root)._read_event_dicts()) == events_before


def test_import_rechecks_every_seedance_package_file_at_commit(
    prechecked_video_project, tmp_path, monkeypatch
):
    original_commit = ProjectStore.commit
    changed = False

    def mutate_prompt(self, command_id, actor, drafts, files=(), expected_hashes=None):
        nonlocal changed
        if command_id == "package-lock-import" and not changed:
            changed = True
            task = next(
                artifact
                for artifact in self.snapshot()["artifacts"].values()
                if artifact.get("artifact_type") == "SEEDANCE_TASK"
                and artifact.get("status")
                not in {"STALE", "SUPERSEDED", "REJECTED"}
            )
            prompt = (
                self.root
                / task["media_metadata"]["package_root"]
                    / "Seedance提示词.txt"
            )
            prompt.write_text("changed\n", encoding="utf-8")
        return original_commit(
            self, command_id, actor, drafts, files, expected_hashes
        )

    monkeypatch.setattr(ProjectStore, "commit", mutate_prompt)
    before = len(ProjectStore(prechecked_video_project.root)._read_event_dicts())
    with pytest.raises(CommandFailure) as exc:
        import_segment_video(
            ProjectStore(prechecked_video_project.root),
            "seg-001",
            make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "package-lock.mp4"),
            "package-lock-import",
            "test",
        )
    assert exc.value.error_code == "CONFLICT"
    assert len(ProjectStore(prechecked_video_project.root)._read_event_dicts()) == before


def test_capcut_rechecks_rough_and_payload_at_commit(
    two_segment_project, tmp_path, monkeypatch
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "cap-lock-red.mp4", color="red"),
        "cap-lock-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "cap-lock-blue.mp4", color="blue"),
        "cap-lock-blue",
    )
    rough = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "cap-lock-rough",
        "test",
    )
    _approve_current_rough(
        two_segment_project,
        rough.data,
        "cap-lock-rough-pass",
    )
    original_commit = ProjectStore.commit
    changed = False

    def tamper_rough(self, command_id, actor, drafts, files=(), expected_hashes=None):
        nonlocal changed
        if command_id == "cap-lock-package" and not changed:
            changed = True
            current = next(
                artifact
                for artifact in self.snapshot()["artifacts"].values()
                if artifact.get("artifact_type") == "ROUGH_CUT"
                and artifact.get("status")
                not in {"STALE", "SUPERSEDED", "REJECTED"}
            )
            path = self.root / current["relative_path"]
            path.write_bytes(path.read_bytes() + b"tamper")
        return original_commit(
            self, command_id, actor, drafts, files, expected_hashes
        )

    monkeypatch.setattr(ProjectStore, "commit", tamper_rough)
    with pytest.raises(CommandFailure) as exc:
        build_capcut_package(
            ProjectStore(two_segment_project.root),
            "ep001",
            "cap-lock-package",
            "test",
        )
    assert exc.value.error_code == "CONFLICT"


def test_video_review_stage_completion_is_bound_and_required_by_gate(
    prechecked_video_project, tmp_path
):
    imported = import_segment_video(
        ProjectStore(prechecked_video_project.root),
        "seg-001",
        make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "specialist-review.mp4"),
        "specialist-import",
        "test",
    )
    prepared = run_cli(
        "stage-prepare", "--project", str(prechecked_video_project.root),
        "--stage", "video_review", "--scope", "segment", "--scope-id", "seg-001",
        "--command-id", "specialist-review-prepare", "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    body = json_stdout(prepared)
    output = prechecked_video_project.root / body["allowed_output_root"]
    output.mkdir(parents=True, exist_ok=True)
    (output / "video_review.md").write_text(
        "Human specialist review evidence.\n",
        encoding="utf-8",
    )
    completed = run_cli(
        "stage-complete", "--project", str(prechecked_video_project.root),
        "--run-id", body["run_id"], "--result-root", str(output),
        "--command-id", "specialist-review-complete", "--json",
    )
    assert completed.returncode == 0, completed.stderr
    note_id = next(
        artifact_id
        for artifact_id, artifact in json_stdout(completed)["artifacts"].items()
        if artifact["artifact_type"] == "VIDEO_REVIEW_NOTES"
    )
    gate = run_cli(
        "approve", "--project", str(prechecked_video_project.root),
        "--gate", "VIDEO_GATE", "--scope", "segment", "--scope-id", "seg-001",
        *sum(
            (
                ["--artifact-id", artifact_id]
                for artifact_id in _current_video_evidence_ids(
                    prechecked_video_project, "seg-001"
                )
            ),
            [],
        ),
        "--decision", "PASS", "--note", "reviewed",
        "--command-id", "specialist-video-pass", "--json",
    )
    assert gate.returncode == 0, gate.stderr
    assert note_id in _current_video_evidence_ids(
        prechecked_video_project, "seg-001"
    )
    assert imported.data["artifact_id"] in _current_video_evidence_ids(
        prechecked_video_project, "seg-001"
    )
    snapshot = ProjectStore(prechecked_video_project.root).snapshot()
    review = snapshot["artifacts"][imported.data["review_artifact_id"]]
    review_data = json.loads(
        (prechecked_video_project.root / review["relative_path"]).read_text(
            encoding="utf-8"
        )
    )
    assert review_data["storyboard_artifact_ids"]
    assert all(
        snapshot["artifacts"][artifact_id]["artifact_type"].startswith(
            "STORYBOARD"
        )
        for artifact_id in review_data["storyboard_artifact_ids"]
    )


def test_capcut_payload_manifest_detects_tamper_add_remove(
    two_segment_project, tmp_path
):
    _import_and_approve(
        two_segment_project,
        "seg-001",
        make_segment_av_clip(two_segment_project, "seg-001", tmp_path / "manifest-red.mp4", color="red"),
        "manifest-red",
    )
    _import_and_approve(
        two_segment_project,
        "seg-002",
        make_segment_av_clip(two_segment_project, "seg-002", tmp_path / "manifest-blue.mp4", color="blue"),
        "manifest-blue",
    )
    rough = build_roughcut(
        ProjectStore(two_segment_project.root),
        "ep001",
        "manifest-rough",
        "test",
    )
    _approve_current_rough(
        two_segment_project,
        rough.data,
        "manifest-rough-pass",
    )
    package = build_capcut_package(
        ProjectStore(two_segment_project.root),
        "ep001",
        "manifest-capcut",
        "test",
    )
    package_root = two_segment_project.root / package.data["package_root"]
    manifest = json.loads(
        (package_root / "package_manifest.json").read_text(encoding="utf-8")
    )
    declared = manifest["files"]
    assert set(declared) == {
        path.name
        for path in package_root.iterdir()
        if path.is_file() and path.name != "package_manifest.json"
    }
    assert all(
        file_sha256(package_root / name) == facts["sha256"]
        and (package_root / name).stat().st_size == facts["byte_size"]
        for name, facts in declared.items()
    )
    (package_root / "subtitles.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nforbidden\n",
        encoding="utf-8",
    )
    assert not ProjectStore(two_segment_project.root).validate().ok
    for command_id in ("manifest-capcut", "manifest-capcut-reuse"):
        with pytest.raises(CommandFailure) as exc:
            build_capcut_package(
                ProjectStore(two_segment_project.root),
                "ep001",
                command_id,
                "test",
            )
        assert exc.value.error_code in {
            "ARTIFACT_HASH_MISMATCH",
            "INVALID_INPUT",
        }
    (package_root / "subtitles.srt").unlink()
    assert ProjectStore(two_segment_project.root).validate().ok
    (package_root / "edit_notes.md").write_text("tampered\n", encoding="utf-8")
    report = ProjectStore(two_segment_project.root).validate()
    assert not report.ok
