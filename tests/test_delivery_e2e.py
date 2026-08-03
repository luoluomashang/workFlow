from __future__ import annotations

# ruff: noqa: F401, F811

import json
import shutil
from pathlib import Path

import pytest

from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import (
    AgentRunRecord,
    ApprovalRecord,
    ArtifactRecord,
    EventDraft,
    PreparedFile,
    RepairTask,
    SegmentManifest,
    record_to_dict,
)
from ai_manga_workflow.kernel.store import ProjectStore
from tests.helpers import (
    approved_visual_project,
    approve_gate,
    capcut_ready_project,
    execute_complete_two_segment_workflow,
    initialized_episode,
    json_stdout,
    make_av_clip,
    make_episode_av_clip,
    remove_projection_files,
    run_cli,
    two_segment_project,
)


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg required",
)


def test_delivery_requires_imported_hash_bound_final_pass(
    capcut_ready_project,
    tmp_path,
):
    final_dir = capcut_ready_project.episode_root / "10_final"
    final_dir.mkdir(parents=True, exist_ok=True)
    (final_dir / "final.mp4").write_bytes(b"not a video")
    blocked = run_cli(
        "delivery-build",
        "--project",
        str(capcut_ready_project.root),
        "--episode",
        "ep001",
        "--command-id",
        "delivery-early",
        "--json",
    )
    assert blocked.returncode == 3
    assert json_stdout(blocked)["error_code"] == "GATE_NOT_PASSED"

    real_final = make_episode_av_clip(
        capcut_ready_project,
        "ep001",
        tmp_path / "capcut-final.mp4",
        color="blue",
    )
    imported = run_cli(
        "final-import",
        "--project",
        str(capcut_ready_project.root),
        "--episode",
        "ep001",
        "--source",
        str(real_final),
        "--command-id",
        "final-1",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    final_id = json_stdout(imported)["artifact_id"]
    approved = approve_gate(
        capcut_ready_project.root,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "final-pass",
    )
    assert approved.returncode == 0, approved.stderr
    delivered = run_cli(
        "delivery-build",
        "--project",
        str(capcut_ready_project.root),
        "--episode",
        "ep001",
        "--command-id",
        "delivery-1",
        "--json",
    )
    assert delivered.returncode == 0, delivered.stderr
    manifest = Path(json_stdout(delivered)["delivery_manifest"])
    assert manifest.exists()
    assert (manifest.parent / "SHA256SUMS").exists()
    assert {path.name for path in manifest.parent.iterdir()} == {
        "final.mp4",
        "delivery_manifest.json",
        "SHA256SUMS",
    }


def test_complete_workflow_is_truthful_and_rebuildable(tmp_path):
    project = execute_complete_two_segment_workflow(tmp_path)
    assert not [
        path
        for path in (project / "staging").rglob("*")
        if path.is_file()
    ]
    before = json_stdout(
        run_cli(
            "status",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--json",
        )
    )
    assert before["current_phase"] == "DELIVERED"
    assert before["segments"] == {
        "seg-001": "VIDEO_APPROVED",
        "seg-002": "VIDEO_APPROVED",
    }
    remove_projection_files(project)
    rebuilt = run_cli(
        "rebuild-status",
        "--project",
        str(project),
        "--json",
    )
    assert rebuilt.returncode == 0, rebuilt.stderr
    after = json_stdout(
        run_cli(
            "status",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--json",
        )
    )
    assert after == before
    assert (
        run_cli("validate", "--project", str(project), "--json").returncode
        == 0
    )


def test_final_gate_requires_the_exact_current_final_only(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    final_id = _import_final(
        project,
        make_episode_av_clip(
            project,
            "ep001",
            tmp_path / "exact-final.mp4",
            color="orange",
        ),
        "exact-final-import",
    )
    snapshot = ProjectStore(project).snapshot()
    capcut_id = next(
        artifact["artifact_id"]
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "CAPCUT_PACKAGE"
        and artifact["status"] == "VALIDATED"
    )
    before = _file_tree(project)
    for command_id, extra_args in (
        ("final-extra-real", ("--artifact-id", capcut_id)),
        ("final-duplicate-real", ("--artifact-id", final_id)),
        (
            "final-extra-dry",
            ("--artifact-id", capcut_id, "--dry-run"),
        ),
    ):
        rejected = run_cli(
            "approve",
            "--project",
            str(project),
            "--gate",
            "FINAL_GATE",
            "--scope",
            "episode",
            "--scope-id",
            "ep001",
            "--artifact-id",
            final_id,
            *extra_args,
            "--decision",
            "PASS",
            "--note",
            "must be exact",
            "--command-id",
            command_id,
            "--json",
        )
        assert rejected.returncode == 3
        assert json_stdout(rejected)["error_code"] == "GATE_NOT_PASSED"
        assert not [
            event
            for event in ProjectStore(project)._read_event_dicts()
            if event["command_id"] == command_id
        ]
        assert _file_tree(project) == before


def test_replacing_final_pass_invalidates_delivery_and_rolls_phase_back(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    final_id = _import_final(
        project,
        make_episode_av_clip(
            project,
            "ep001",
            tmp_path / "reviewed-final.mp4",
            color="purple",
        ),
        "reviewed-final-import",
    )
    first_pass = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "reviewed-final-pass-1",
    )
    assert first_pass.returncode == 0, first_pass.stderr
    first_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "reviewed-delivery-1",
        "--json",
    )
    assert first_delivery.returncode == 0, first_delivery.stderr
    first_delivery_id = json_stdout(first_delivery)["artifact_id"]

    replacement_pass = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "reviewed-final-pass-2",
    )
    assert replacement_pass.returncode == 0, replacement_pass.stderr
    snapshot = ProjectStore(project).snapshot()
    assert snapshot["artifacts"][first_delivery_id]["status"] == "STALE"
    assert snapshot["episodes"]["ep001"]["current_phase"] == "FINAL_APPROVED"

    second_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "reviewed-delivery-2",
        "--json",
    )
    assert second_delivery.returncode == 0, second_delivery.stderr
    second_delivery_id = json_stdout(second_delivery)["artifact_id"]
    correction = run_cli(
        "approve",
        "--project",
        str(project),
        "--gate",
        "FINAL_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--artifact-id",
        final_id,
        "--decision",
        "MINOR_FIX",
        "--note",
        "adjust the ending",
        "--command-id",
        "reviewed-final-minor",
        "--json",
    )
    assert correction.returncode == 0, correction.stderr
    snapshot = ProjectStore(project).snapshot()
    assert snapshot["artifacts"][second_delivery_id]["status"] == "STALE"
    assert not [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] in {
            "DELIVERY_PACKAGE",
            "DELIVERY_PACKAGE_FILE",
        }
        and artifact["status"] in {"DRAFT", "VALIDATED", "APPROVED"}
    ]
    assert snapshot["episodes"]["ep001"]["current_phase"] == "FINAL_REVIEW"
    action = json_stdout(
        run_cli(
            "next-action",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--json",
        )
    )
    assert action["current_phase"] == "FINAL_REVIEW"
    before_rebuild = json_stdout(
        run_cli(
            "status",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--json",
        )
    )
    remove_projection_files(project)
    rebuilt = run_cli(
        "rebuild-status",
        "--project",
        str(project),
        "--json",
    )
    assert rebuilt.returncode == 0, rebuilt.stderr
    assert json_stdout(
        run_cli(
            "status",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--json",
        )
    ) == before_rebuild


def _file_tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): file_sha256(path)
        for path in root.rglob("*")
        if path.is_file()
    }


def _directory_tree(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_dir()
    }


def _import_final(project: Path, source: Path, command_id: str) -> str:
    result = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(source),
        "--command-id",
        command_id,
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return json_stdout(result)["artifact_id"]


def test_final_approval_and_delivery_dry_runs_leave_no_files_or_events(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "dry-final.mp4",
        color="yellow",
    )
    before_import = _file_tree(project)
    before_import_directories = _directory_tree(project)
    dry_import = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(source),
        "--command-id",
        "dry-final-import",
        "--dry-run",
        "--json",
    )
    assert dry_import.returncode == 0, dry_import.stderr
    assert json_stdout(dry_import)["dry_run"] is True
    assert _file_tree(project) == before_import
    assert _directory_tree(project) == before_import_directories

    final_id = _import_final(project, source, "real-final-import")
    before_approval = _file_tree(project)
    dry_approval = run_cli(
        "approve",
        "--project",
        str(project),
        "--gate",
        "FINAL_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--artifact-id",
        final_id,
        "--decision",
        "PASS",
        "--note",
        "fixture approval",
        "--command-id",
        "dry-final-pass",
        "--dry-run",
        "--json",
    )
    assert dry_approval.returncode == 0, dry_approval.stderr
    assert json_stdout(dry_approval)["dry_run"] is True
    repeated_dry_approval = run_cli(
        "approve",
        "--project",
        str(project),
        "--gate",
        "FINAL_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--artifact-id",
        final_id,
        "--decision",
        "PASS",
        "--note",
        "fixture approval",
        "--command-id",
        "dry-final-pass",
        "--dry-run",
        "--json",
    )
    assert repeated_dry_approval.returncode == 0
    assert json_stdout(repeated_dry_approval) == json_stdout(dry_approval)
    assert _file_tree(project) == before_approval
    approved = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "real-final-pass",
    )
    assert approved.returncode == 0, approved.stderr

    before_delivery = _file_tree(project)
    before_delivery_directories = _directory_tree(project)
    dry_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "dry-delivery",
        "--dry-run",
        "--json",
    )
    assert dry_delivery.returncode == 0, dry_delivery.stderr
    assert json_stdout(dry_delivery)["dry_run"] is True
    assert _file_tree(project) == before_delivery
    assert _directory_tree(project) == before_delivery_directories


def test_existing_video_roughcut_and_capcut_dry_runs_are_read_only(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    before_files = _file_tree(project)
    before_directories = _directory_tree(project)
    commands = (
        (
            "video-import",
            "--project",
            str(project),
            "--segment",
            "seg-001",
            "--source",
            str(tmp_path / "media" / "segment-001.mp4"),
            "--command-id",
            "dry-existing-video",
            "--dry-run",
            "--json",
        ),
        (
            "roughcut-build",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--command-id",
            "dry-existing-roughcut",
            "--dry-run",
            "--json",
        ),
        (
            "capcut-package",
            "--project",
            str(project),
            "--episode",
            "ep001",
            "--command-id",
            "dry-existing-capcut",
            "--dry-run",
            "--json",
        ),
    )
    for command in commands:
        result = run_cli(*command)
        assert result.returncode == 0, result.stderr
        assert json_stdout(result)["dry_run"] is True
        assert _file_tree(project) == before_files
        assert _directory_tree(project) == before_directories


def test_final_import_revalidates_exact_capcut_package(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    snapshot = ProjectStore(project).snapshot()
    package = next(
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["artifact_type"] == "CAPCUT_PACKAGE"
        and artifact["status"] == "VALIDATED"
    )
    package_root = project / package["media_metadata"]["package_root"]
    (package_root / "subtitles.srt").write_text("1\n", encoding="utf-8")
    source = make_av_clip(
        tmp_path / "blocked-final.mp4",
        duration=2.0,
        color="black",
    )
    blocked = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(source),
        "--command-id",
        "blocked-final",
        "--json",
    )
    assert blocked.returncode == 2
    assert json_stdout(blocked)["error_code"] == "INVALID_INPUT"
    assert not list(
        (capcut_ready_project.episode_root / "10_final").glob("final.v*.mp4")
    )


def test_failed_final_import_cleans_staging_and_staging_orphans_are_errors(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    before = _file_tree(project)
    before_directories = _directory_tree(project)
    invalid = tmp_path / "invalid-final.mp4"
    invalid.write_bytes(b"not media")
    failed = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(invalid),
        "--command-id",
        "invalid-final-import",
        "--json",
    )
    assert failed.returncode == 4
    assert json_stdout(failed)["error_code"] == "MEDIA_PROBE_FAILED"
    assert _file_tree(project) == before
    assert _directory_tree(project) == before_directories

    orphan = project / "staging" / "orphan-check" / "payload.bin"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"orphan")
    report = ProjectStore(project).validate()
    assert any(
        issue.error_code == "ARTIFACT_ORPHAN"
        and issue.path == "staging/orphan-check/payload.bin"
        for issue in report.errors
    )
    invalid = run_cli(
        "validate",
        "--project",
        str(project),
        "--json",
    )
    assert invalid.returncode == 4
    assert json_stdout(invalid)["error_code"] == "ARTIFACT_ORPHAN"


def test_final_import_rejects_non_mp4_suffix_and_non_mp4_container(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    mp4 = make_av_clip(
        tmp_path / "real-final.mp4",
        duration=2.0,
        color="cyan",
    )
    renamed = tmp_path / "renamed-final.mkv"
    shutil.copy2(mp4, renamed)
    wrong_suffix = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(renamed),
        "--command-id",
        "wrong-final-suffix",
        "--json",
    )
    assert wrong_suffix.returncode == 2
    assert json_stdout(wrong_suffix)["error_code"] == "INVALID_INPUT"

    matroska = make_av_clip(
        tmp_path / "matroska-final.mkv",
        duration=2.0,
        color="cyan",
    )
    disguised = tmp_path / "matroska-disguised.mp4"
    shutil.copy2(matroska, disguised)
    wrong_container = run_cli(
        "final-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--source",
        str(disguised),
        "--command-id",
        "wrong-final-container",
        "--json",
    )
    assert wrong_container.returncode == 4
    assert json_stdout(wrong_container)["error_code"] == "MEDIA_PROBE_FAILED"
    assert not list(
        (capcut_ready_project.episode_root / "10_final").glob("final.v*")
    )


def test_final_import_pending_transaction_is_recoverable_and_not_orphaned(
    capcut_ready_project,
    tmp_path,
    monkeypatch,
):
    import ai_manga_workflow.kernel.store as store_module
    from ai_manga_workflow.services.postproduction import import_final_video

    project = capcut_ready_project.root
    source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "pending-final.mp4",
        color="white",
    )
    original_replace = store_module.os.replace
    should_fail = True

    def fail_event_publication(source_path, destination_path):
        nonlocal should_fail
        if (
            should_fail
            and Path(destination_path).name == "workflow.jsonl"
            and ProjectStore(project).pending_transaction(
                "pending-final-import"
            )
            is not None
        ):
            should_fail = False
            raise OSError("injected final publication gap")
        return original_replace(source_path, destination_path)

    monkeypatch.setattr(
        store_module.os,
        "replace",
        fail_event_publication,
    )
    with pytest.raises(OSError, match="publication gap"):
        import_final_video(
            ProjectStore(project),
            "ep001",
            source,
            "pending-final-import",
            "test",
        )
    assert ProjectStore(project).pending_transaction(
        "pending-final-import"
    )
    assert not [
        issue
        for issue in ProjectStore(project).validate().errors
        if issue.error_code == "ARTIFACT_ORPHAN"
    ]

    recovered = import_final_video(
        ProjectStore(project),
        "ep001",
        source,
        "pending-final-import",
        "test",
    )
    assert recovered.data["final_video"].endswith("final.v01.mp4")
    assert ProjectStore(project).pending_transaction(
        "pending-final-import"
    ) is None
    assert not [
        path
        for path in (project / "staging").rglob("*")
        if path.is_file()
    ]


@pytest.mark.parametrize("external_source_change", ["missing", "changed"])
def test_final_import_file_gap_recovers_without_touching_pending_payload(
    capcut_ready_project,
    tmp_path,
    monkeypatch,
    external_source_change,
):
    import ai_manga_workflow.kernel.store as store_module
    from ai_manga_workflow.services.postproduction import import_final_video

    project = capcut_ready_project.root
    source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "file-gap-final.mp4",
        color="white",
    )
    original_replace = store_module.os.replace
    should_fail = True

    def fail_final_publication(source_path, destination_path):
        nonlocal should_fail
        if (
            should_fail
            and Path(destination_path).name == "final.v01.mp4"
            and ProjectStore(project).pending_transaction(
                "file-gap-final-import"
            )
            is not None
        ):
            should_fail = False
            raise OSError("injected final file publication gap")
        return original_replace(source_path, destination_path)

    monkeypatch.setattr(
        store_module.os,
        "replace",
        fail_final_publication,
    )
    with pytest.raises(OSError, match="file publication gap"):
        import_final_video(
            ProjectStore(project),
            "ep001",
            source,
            "file-gap-final-import",
            "test",
        )

    pending_before = ProjectStore(project).pending_transaction(
        "file-gap-final-import"
    )
    assert pending_before is not None
    staged = project / pending_before["files"][0]["source"]
    staged_hash = file_sha256(staged)
    if external_source_change == "missing":
        source.unlink()
    else:
        source.write_bytes(b"changed external source")

    recovered = import_final_video(
        ProjectStore(project),
        "ep001",
        source,
        "file-gap-final-import",
        "test",
    )
    final_path = project / recovered.data["final_video"]
    assert file_sha256(final_path) == staged_hash
    assert ProjectStore(project).pending_transaction(
        "file-gap-final-import"
    ) is None
    assert ProjectStore(project).validate().ok


@pytest.mark.parametrize(
    "fabricated_drafts",
    ["empty", "minimal-artifact", "version-mismatch"],
)
def test_validate_rejects_non_committable_fabricated_intent(
    tmp_path,
    fabricated_drafts,
):
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    staged = (
        project
        / "staging"
        / f"fake-{fabricated_drafts}"
        / "payload.bin"
    )
    formal = (
        project
        / "episodes"
        / "ep001"
        / "10_final"
        / f"unregistered-{fabricated_drafts}.v01.bin"
    )
    staged.parent.mkdir(parents=True, exist_ok=True)
    formal.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(b"fabricated")
    formal.write_bytes(b"fabricated")
    command_id = f"fabricated-intent-{fabricated_drafts}"
    drafts = []
    if fabricated_drafts == "minimal-artifact":
        drafts = [
            {
                "event_type": "ARTIFACT_REGISTERED",
                "aggregate_type": "artifact",
                "aggregate_id": "evil-artifact",
                "payload": {
                    "artifact": {
                        "artifact_id": "evil-artifact",
                        "relative_path": formal.relative_to(
                            project
                        ).as_posix(),
                        "sha256": file_sha256(formal),
                    }
                },
            }
        ]
    elif fabricated_drafts == "version-mismatch":
        artifact = record_to_dict(
            ArtifactRecord(
                "version-mismatch-artifact",
                "FINAL_VIDEO",
                "episode",
                "ep001",
                99,
                formal.relative_to(project).as_posix(),
                file_sha256(formal),
                formal.stat().st_size,
                {},
                None,
                (),
                "VALIDATED",
                "2026-01-01T00:00:00+00:00",
                (),
            )
        )
        drafts = [
            {
                "event_type": "ARTIFACT_REGISTERED",
                "aggregate_type": "artifact",
                "aggregate_id": artifact["artifact_id"],
                "payload": {"artifact": artifact},
            }
        ]
    intent_path = store._intent_path(command_id)
    intent_path.parent.mkdir(parents=True, exist_ok=True)
    intent_path.write_text(
        json.dumps(
            {
                "command_id": command_id,
                "actor": "attacker",
                "drafts": drafts,
                "files": [
                    {
                        "source": staged.relative_to(project).as_posix(),
                        "destination": formal.relative_to(project).as_posix(),
                        "sha256": file_sha256(staged),
                    }
                ],
                "expected_hashes": {},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    report = store.validate()
    orphan_paths = {
        issue.path
        for issue in report.errors
        if issue.error_code == "ARTIFACT_ORPHAN"
    }
    assert staged.relative_to(project).as_posix() in orphan_paths
    assert formal.relative_to(project).as_posix() in orphan_paths
    assert intent_path.relative_to(project).as_posix() in orphan_paths


def test_final_and_delivery_replay_version_and_invalidation(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    first_source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "final-v1.mp4",
        color="red",
    )
    first_id = _import_final(project, first_source, "final-v1-import")
    replay = _import_final(project, first_source, "final-v1-import")
    reused = _import_final(project, first_source, "final-v1-reuse")
    assert replay == reused == first_id
    first_path = project / ProjectStore(project).snapshot()["artifacts"][
        first_id
    ]["relative_path"]
    first_bytes = first_path.read_bytes()
    first_pass = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [first_id],
        "final-v1-pass",
    )
    assert first_pass.returncode == 0, first_pass.stderr
    first_approval_id = json_stdout(first_pass)["approval_id"]
    first_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "delivery-v1",
        "--json",
    )
    assert first_delivery.returncode == 0, first_delivery.stderr
    first_delivery_id = json_stdout(first_delivery)["artifact_id"]
    reused_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "delivery-v1-reuse",
        "--json",
    )
    assert reused_delivery.returncode == 0, reused_delivery.stderr
    assert json_stdout(reused_delivery)["artifact_id"] == first_delivery_id

    second_source = make_episode_av_clip(
        project,
        "ep001",
        tmp_path / "final-v2.mp4",
        color="blue",
    )
    second_id = _import_final(project, second_source, "final-v2-import")
    snapshot = ProjectStore(project).snapshot()
    assert second_id != first_id
    assert snapshot["artifacts"][first_id]["status"] == "SUPERSEDED"
    assert snapshot["approvals"][first_approval_id]["status"] == "STALE"
    assert snapshot["artifacts"][first_delivery_id]["status"] == "STALE"
    assert first_path.read_bytes() == first_bytes
    assert snapshot["artifacts"][second_id]["relative_path"].endswith(
        "final.v02.mp4"
    )
    second_pass = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [second_id],
        "final-v2-pass",
    )
    assert second_pass.returncode == 0, second_pass.stderr
    second_delivery = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "delivery-v2",
        "--json",
    )
    assert second_delivery.returncode == 0, second_delivery.stderr
    assert json_stdout(second_delivery)["delivery_root"].endswith(
        "delivery.v02"
    )


def test_delivery_exact_payload_tamper_fails_validation(
    capcut_ready_project,
    tmp_path,
):
    project = capcut_ready_project.root
    final_id = _import_final(
        project,
        make_episode_av_clip(
            project,
            "ep001",
            tmp_path / "tamper-final.mp4",
            color="green",
        ),
        "tamper-final-import",
    )
    approved = approve_gate(
        project,
        "FINAL_GATE",
        "episode",
        "ep001",
        [final_id],
        "tamper-final-pass",
    )
    assert approved.returncode == 0, approved.stderr
    built = run_cli(
        "delivery-build",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--command-id",
        "tamper-delivery",
        "--json",
    )
    assert built.returncode == 0, built.stderr
    delivery_root = project / json_stdout(built)["delivery_root"]
    (delivery_root / "extra.txt").write_text("undeclared\n", encoding="utf-8")
    invalid = run_cli(
        "validate",
        "--project",
        str(project),
        "--json",
    )
    assert invalid.returncode == 4
    assert json_stdout(invalid)["error_code"] == "ARTIFACT_HASH_MISMATCH"


def test_validate_reports_task5_domain_divergence_codes(tmp_path):
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    first = record_to_dict(
        SegmentManifest(
            segment_id="seg-001",
            episode_id="ep001",
            order=1,
            time_range="0-3",
            target_duration_seconds=3,
                panel_count=1,
                story_beats=("enter",),
                rhythm_plan=({
                    "duration_seconds": 3.0,
                    "narrative_function": "domain divergence fixture",
                    "required_information_points": 1,
                    "result_target_phase": "end",
                    "intentional_hold": None,
                },),
            dialogue_intent="",
            visual_continuity="",
            entry_state="street",
            exit_state="alley",
            active_storyboard_artifact_id=None,
            active_seedance_task_artifact_id=None,
            active_raw_video_artifact_id=None,
            active_approved_video_artifact_id=None,
            current_phase="PLANNED",
        )
    )
    second = record_to_dict(
        SegmentManifest(
            segment_id="seg-002",
            episode_id="ep001",
            order=2,
            time_range="3-6",
            target_duration_seconds=3,
            panel_count=1,
            story_beats=("leave",),
            rhythm_plan=({
                    "duration_seconds": 3.0,
                    "narrative_function": "continuity divergence fixture",
                    "required_information_points": 1,
                    "result_target_phase": "end",
                    "intentional_hold": None,
            },),
            dialogue_intent="",
            visual_continuity="",
            entry_state="different-entry",
            exit_state="door",
            active_storyboard_artifact_id=None,
            active_seedance_task_artifact_id=None,
            active_raw_video_artifact_id=None,
            active_approved_video_artifact_id=None,
            current_phase="PLANNED",
        )
    )
    staged_a = project / "staging" / "invalid-domain" / "invalid-final-a.mp4"
    staged_b = project / "staging" / "invalid-domain" / "invalid-final-b.mp4"
    staged_a.parent.mkdir(parents=True, exist_ok=True)
    staged_a.write_bytes(b"a")
    staged_b.write_bytes(b"b")
    artifacts = [
        record_to_dict(
            ArtifactRecord(
                f"final-{index}",
                "FINAL_VIDEO",
                "episode",
                "ep001",
                1,
                f"episodes/ep001/10_final/invalid-{index}.v01.mp4",
                file_sha256(path),
                path.stat().st_size,
                {
                    "probe": {
                        "duration_seconds": -1,
                        "width": 0,
                        "height": 0,
                        "has_video": True,
                        "has_audio": True,
                    }
                },
                None,
                (),
                "VALIDATED",
                "2026-01-01T00:00:00+00:00",
                (),
            )
        )
        for index, path in enumerate((staged_a, staged_b), 1)
    ]
    approval = record_to_dict(
        ApprovalRecord(
            "approval-invalid",
            "FINAL_GATE",
            "episode",
            "ep001",
            "PASS",
            ("wrong-hash",),
            "test",
            "invalid fixture",
            "APPROVED",
            "2026-01-01T00:00:00+00:00",
            None,
            (artifacts[0]["artifact_id"],),
        )
    )
    repair = record_to_dict(
        RepairTask(
            "repair-open",
            "episode",
            "ep001",
            "approval-invalid",
            "BLOCKER",
            "blocking",
            ("fix",),
            (),
            "OPEN",
            (),
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
        )
    )
    run = record_to_dict(
        AgentRunRecord(
            "run-stale",
            "writer",
            "writer",
            "task_packets/missing/task.json",
            ("project.json",),
            "staging/agents/run-stale",
            {"project.json": "wrong-hash"},
            ("episode_script.md",),
            "2026-01-01T00:00:00+00:00",
            None,
            "PREPARED",
            (),
            None,
            "",
        )
    )
    store.commit(
        "invalid-domain-fixture",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": first},
            ),
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-002",
                {"segment": second},
            ),
            EventDraft(
                "EPISODE_CONFIGURED",
                "episode",
                "ep001",
                {
                    "episode_id": "ep001",
                    "episode": {
                        "segment_order": ["seg-001", "seg-002"],
                    },
                },
            ),
            *(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    artifact["artifact_id"],
                    {"artifact": artifact},
                )
                for artifact in artifacts
            ),
            EventDraft(
                "APPROVAL_RECORDED",
                "approval",
                approval["approval_id"],
                {"approval": approval},
            ),
            EventDraft(
                "REPAIR_RECORDED",
                "repair",
                repair["repair_id"],
                {"repair": repair},
            ),
            EventDraft(
                "AGENT_RUN_RECORDED",
                "agent_run",
                run["run_id"],
                {"agent_run": run},
            ),
        ),
        (
            PreparedFile(
                staged_a,
                artifacts[0]["relative_path"],
            ),
            PreparedFile(
                staged_b,
                artifacts[1]["relative_path"],
            ),
        ),
    )
    codes = {
        issue.error_code for issue in ProjectStore(project).validate().errors
    }
    assert {
        "APPROVAL_HASH_MISMATCH",
        "DUPLICATE_ACTIVE_ARTIFACT_VERSION",
        "TASK_PACKET_STALE",
        "SEGMENT_CONTINUITY_INVALID",
        "MEDIA_METADATA_INVALID",
        "OPEN_BLOCKING_REPAIR",
    } <= codes


def test_validate_reports_redraw_counter_and_duplicate_current_errors(
    tmp_path,
):
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    segment = record_to_dict(
        SegmentManifest(
            segment_id="seg-001",
            episode_id="ep001",
            order=1,
            time_range="0-3",
            target_duration_seconds=3,
                panel_count=1,
                story_beats=("enter",),
                rhythm_plan=({
                    "duration_seconds": 3.0,
                    "narrative_function": "redraw divergence fixture",
                    "required_information_points": 1,
                    "result_target_phase": "end",
                    "intentional_hold": None,
                },),
            dialogue_intent="",
            visual_continuity="",
            entry_state="street",
            exit_state="alley",
            active_storyboard_artifact_id=None,
            active_seedance_task_artifact_id=None,
            active_raw_video_artifact_id=None,
            active_approved_video_artifact_id=None,
            current_phase="PLANNED",
            full_auto_redraws_used=-1,
            panel_auto_redraws_used={"panel-001": -2},
        )
    )
    staged = project / "staging" / "task5-validate"
    staged.mkdir(parents=True)
    files = []
    artifacts = []
    for version in (1, 2):
        source = staged / f"grid-{version}.png"
        source.write_bytes(f"grid-{version}".encode())
        artifact = record_to_dict(
            ArtifactRecord(
                artifact_id=f"grid-{version}",
                artifact_type="STORYBOARD_GRID",
                owner_type="segment",
                owner_id="seg-001",
                version=version,
                relative_path=(
                    "episodes/ep001/04_storyboards/"
                    f"storyboard_grid.v{version:02d}.png"
                ),
                sha256=file_sha256(source),
                byte_size=source.stat().st_size,
                media_metadata={"segment_id": "seg-001"},
                producer_run_id=None,
                input_artifact_hashes=(),
                status="VALIDATED",
                created_at="2026-01-01T00:00:00+00:00",
                input_artifact_ids=(),
            )
        )
        artifacts.append(artifact)
        files.append(PreparedFile(source, artifact["relative_path"]))
    store.commit(
        "task5-invalid-counters-and-current",
        "test",
        (
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                "seg-001",
                {"segment": segment},
            ),
            *(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    artifact["artifact_id"],
                    {"artifact": artifact},
                )
                for artifact in artifacts
            ),
        ),
        tuple(files),
    )

    codes = {issue.error_code for issue in store.validate().errors}
    assert "REDRAW_COUNTER_INVALID" in codes
    assert "DUPLICATE_CURRENT_ARTIFACT" in codes
