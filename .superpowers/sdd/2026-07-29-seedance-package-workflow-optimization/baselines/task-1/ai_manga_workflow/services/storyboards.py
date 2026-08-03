from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    CommandResult,
    EventDraft,
    PreparedFile,
    SegmentManifest,
    record_to_dict,
)
from ai_manga_workflow.kernel.projections import affected_current_approval_ids
from ai_manga_workflow.kernel.store import ProjectStore


PANEL_FIELDS = (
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
)


def validate_storyboard(
    data: dict, segment: SegmentManifest, approved_asset_hashes: set[str]
) -> None:
    if not isinstance(data, dict) or not isinstance(data.get("panels"), list):
        raise CommandFailure("INVALID_INPUT", "storyboard.json requires panels")
    panels = data["panels"]
    if len(panels) != segment.panel_count:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard must have exactly one panel for each segment beat",
        )
    root = Path(data.get("root", ".")).resolve()
    indices: set[int] = set()
    panel_ids: set[str] = set()
    image_paths: set[str] = set()
    for expected, panel in enumerate(panels, 1):
        if (
            not isinstance(panel, dict)
            or "candidate_label" in panel
            or any(key not in panel for key in PANEL_FIELDS)
        ):
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "panels are sequential beats and may not be candidates",
            )
        index = panel["sequence_index"]
        if not isinstance(index, int) or index != expected or index in indices:
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "panel sequence indices must be consecutive and unique",
            )
        panel_id = panel["panel_id"]
        expected_image_path = f"panels/panel_{expected:03d}.png"
        if (
            not isinstance(panel_id, str)
            or not panel_id.strip()
            or panel_id in panel_ids
            or panel.get("image_path") != expected_image_path
            or panel["image_path"] in image_paths
        ):
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "each unique panel id must map to its exact ordered panel_NNN.png",
            )
        if panel["story_beat"] != segment.story_beats[expected - 1]:
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "panel story beats must follow the segment",
            )
        path = (root / panel["image_path"]).resolve()
        if not path.is_relative_to(root):
            raise CommandFailure(
                "INVALID_STORYBOARD_PATH", "panel image path leaves storyboard root"
            )
        hashes = panel["visual_asset_hashes"]
        if (
            not isinstance(hashes, list)
            or not hashes
            or not set(hashes).issubset(approved_asset_hashes)
        ):
            raise CommandFailure(
                "UNAPPROVED_VISUAL_ASSET",
                "storyboard references an unapproved visual hash",
            )
        indices.add(index)
        panel_ids.add(panel_id)
        image_paths.add(panel["image_path"])


def _segment(store: ProjectStore, segment_id: str) -> SegmentManifest:
    value = store.snapshot()["segments"].get(segment_id)
    if not value:
        raise CommandFailure(
            "INVALID_INPUT", "segment does not exist", {"segment_id": segment_id}
        )
    keys = (
        "segment_id",
        "episode_id",
        "order",
        "time_range",
        "target_duration_seconds",
        "panel_count",
        "story_beats",
        "dialogue_intent",
        "audio_intent",
        "visual_continuity",
        "entry_state",
        "exit_state",
        "active_storyboard_artifact_id",
        "active_seedance_task_artifact_id",
        "active_raw_video_artifact_id",
        "active_approved_video_artifact_id",
        "current_phase",
    )
    return SegmentManifest(**{key: value[key] for key in keys})


def _find_storyboard(snapshot: dict[str, Any], segment_id: str) -> dict[str, Any]:
    matches = [
        a
        for a in snapshot["artifacts"].values()
        if a.get("artifact_type") == "STORYBOARD"
        and a.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
        and (
            a.get("owner_id") == segment_id
            or a.get("media_metadata", {}).get("segment_id") == segment_id
        )
    ]
    if len(matches) != 1:
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "exactly one current storyboard is required",
            {"segment_id": segment_id},
        )
    return matches[0]


def _storyboard_bundle(
    store: ProjectStore,
    segment_id: str,
) -> tuple[
    SegmentManifest,
    dict[str, Any],
    dict[str, Any],
    tuple[dict[str, Any], ...],
    tuple[dict[str, Any], ...],
]:
    snapshot = store.snapshot()
    segment = _segment(store, segment_id)
    storyboard = _find_storyboard(snapshot, segment_id)
    source = (store.root / storyboard["relative_path"]).resolve()
    if not source.is_file() or file_sha256(source) != storyboard["sha256"]:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "storyboard bytes changed before use",
        )
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommandFailure(
            "INVALID_INPUT", "registered storyboard is invalid JSON"
        ) from exc
    if data.get("segment_id") != segment_id:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "registered storyboard does not bind the segment",
        )
    from ai_manga_workflow.services.stages import _passed_gate_artifacts

    gate_artifacts = (
        *_passed_gate_artifacts(
            snapshot, "SEGMENT_GATE", "segment", segment_id
        ),
        *_passed_gate_artifacts(
            snapshot, "VISUAL_GATE", "segment", segment_id
        ),
    )
    for artifact in gate_artifacts:
        path = (store.root / artifact["relative_path"]).resolve()
        if (
            not path.is_relative_to(store.root)
            or not path.is_file()
            or file_sha256(path) != artifact["sha256"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "approved gate artifact bytes changed before storyboard use",
            )
    approved_visual_hashes = {
        artifact["sha256"]
        for artifact in gate_artifacts
        if artifact["artifact_type"] == "VISUAL_ASSET"
    }
    panels = data.get("panels")
    if not isinstance(panels, list) or len(panels) != segment.panel_count:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard must have exactly one panel for each segment beat",
        )
    panel_artifacts: list[dict[str, Any]] = []
    seen_panel_ids: set[str] = set()
    seen_artifact_ids: set[str] = set()
    for expected, panel in enumerate(panels, 1):
        if (
            not isinstance(panel, dict)
            or "candidate_label" in panel
            or any(key not in panel for key in PANEL_FIELDS)
            or panel.get("sequence_index") != expected
            or panel.get("story_beat") != segment.story_beats[expected - 1]
            or not isinstance(panel.get("panel_id"), str)
            or not panel["panel_id"].strip()
            or panel["panel_id"] in seen_panel_ids
        ):
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "formal storyboard panel sequence is invalid",
            )
        artifact_id = panel.get("image_artifact_id")
        artifact = snapshot["artifacts"].get(artifact_id)
        relative_image = panel.get("image_path")
        image = (
            (source.parent / relative_image).resolve()
            if isinstance(relative_image, str)
            else source.parent
        )
        if (
            artifact is None
            or artifact_id in seen_artifact_ids
            or artifact.get("artifact_type") != "STORYBOARD_PANEL"
            or artifact.get("owner_type") != "segment"
            or artifact.get("owner_id") != segment_id
            or artifact.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}
            or image != (store.root / artifact["relative_path"]).resolve()
            or image.name.split(".v", 1)[0] != f"panel_{expected:03d}"
            or panel.get("image_sha256") != artifact["sha256"]
            or not image.is_file()
            or file_sha256(image) != artifact["sha256"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "formal storyboard panel identity or bytes changed",
            )
        visual_hashes = panel.get("visual_asset_hashes")
        if (
            not isinstance(visual_hashes, list)
            or not visual_hashes
            or not set(visual_hashes).issubset(approved_visual_hashes)
        ):
            raise CommandFailure(
                "UNAPPROVED_VISUAL_ASSET",
                "formal storyboard uses an unapproved visual hash",
            )
        panel_artifacts.append(artifact)
        seen_panel_ids.add(panel["panel_id"])
        seen_artifact_ids.add(artifact_id)
    return (
        segment,
        storyboard,
        data,
        tuple(panel_artifacts),
        tuple(gate_artifacts),
    )


def _animatic_id(
    store: ProjectStore,
    command_id: str,
    artifact_type: str,
) -> str:
    return "artifact-" + uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|{command_id}|{artifact_type}",
    ).hex


def _next_artifact_version(
    snapshot: dict[str, Any],
    segment_id: str,
    artifact_type: str,
) -> int:
    return 1 + max(
        (
            int(artifact["version"])
            for artifact in snapshot["artifacts"].values()
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") == artifact_type
        ),
        default=0,
    )


def _validate_animatic_report(
    report: Path,
    output: Path,
    command: list[str],
    images: list[Path],
) -> None:
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "CONFLICT", "animatic recovery report is missing or invalid"
        ) from exc
    expected_inputs = {str(image): file_sha256(image) for image in images}
    if (
        data.get("argv") != command
        or data.get("return_code") != 0
        or data.get("input_hashes") != expected_inputs
        or not output.is_file()
        or data.get("output_hash") != file_sha256(output)
    ):
        raise CommandFailure(
            "CONFLICT",
            "animatic output/report does not match the semantic command",
        )


def _animatic_commit_plan(
    store: ProjectStore,
    segment: SegmentManifest,
    storyboard: dict[str, Any],
    panel_artifacts: tuple[dict[str, Any], ...],
    gate_artifacts: tuple[dict[str, Any], ...],
    command_id: str,
    ffmpeg_bin: str,
    output_source: Path,
    report_source: Path,
    animatic_relative: str,
    report_relative: str,
) -> tuple[
    dict[str, Any],
    tuple[EventDraft, ...],
    tuple[PreparedFile, ...],
    dict[str, str],
]:
    snapshot = store.snapshot()

    output_current = (
        output_source
        if output_source.is_file()
        else store.root / animatic_relative
    )
    report_current = (
        report_source
        if report_source.is_file()
        else store.root / report_relative
    )
    input_artifacts = (
        storyboard,
        *panel_artifacts,
        *gate_artifacts,
    )
    input_ids = tuple(item["artifact_id"] for item in input_artifacts)
    input_hashes = tuple(item["sha256"] for item in input_artifacts)
    command_payload = {
        "segment_id": segment.segment_id,
        "ffmpeg_bin": ffmpeg_bin,
    }
    created_at = storyboard["created_at"]
    animatic = record_to_dict(
        ArtifactRecord(
            _animatic_id(store, command_id, "ANIMATIC"),
            "ANIMATIC",
            "segment",
            segment.segment_id,
            _next_artifact_version(
                snapshot, segment.segment_id, "ANIMATIC"
            ),
            animatic_relative,
            file_sha256(output_current),
            output_current.stat().st_size,
            {
                "segment_id": segment.segment_id,
                "silent": True,
                "command_payload": command_payload,
            },
            None,
            input_hashes,
            "VALIDATED",
            created_at,
            input_ids,
        )
    )
    log = record_to_dict(
        ArtifactRecord(
            _animatic_id(store, command_id, "FFMPEG_REPORT"),
            "FFMPEG_REPORT",
            "segment",
            segment.segment_id,
            _next_artifact_version(
                snapshot, segment.segment_id, "FFMPEG_REPORT"
            ),
            report_relative,
            file_sha256(report_current),
            report_current.stat().st_size,
            {
                "segment_id": segment.segment_id,
                "command_payload": command_payload,
            },
            None,
            input_hashes,
            "VALIDATED",
            created_at,
            input_ids,
        )
    )
    replaced = [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment.segment_id
        and artifact.get("artifact_type") in {"ANIMATIC", "FFMPEG_REPORT"}
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    affected_approvals = affected_current_approval_ids(
        snapshot,
        (artifact["artifact_id"] for artifact in replaced),
    )
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                artifact["artifact_id"],
                {"artifact_id": artifact["artifact_id"]},
            )
            for artifact in replaced
        ),
        *(
            EventDraft(
                "APPROVAL_STALE",
                "approval",
                approval_id,
                {"approval_id": approval_id},
            )
            for approval_id in affected_approvals
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            animatic["artifact_id"],
            {"artifact": animatic},
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            log["artifact_id"],
            {"artifact": log},
        ),
        EventDraft(
            "SEGMENT_PHASE_SET",
            "segment",
            segment.segment_id,
            {
                "segment_id": segment.segment_id,
                "current_phase": "STORYBOARD_DRAFT",
            },
        ),
    )
    files = (
        PreparedFile(output_source, animatic_relative),
        PreparedFile(report_source, report_relative),
    )
    expected_hashes = {
        artifact["relative_path"]: artifact["sha256"]
        for artifact in input_artifacts
    }
    return animatic, drafts, files, expected_hashes


def _cleanup_animatic_stage(
    store: ProjectStore,
    stage: Path,
    concat: Path,
    command_id: str,
) -> None:
    concat.unlink(missing_ok=True)
    if not store._intent_path(command_id).is_file():
        shutil.rmtree(stage, ignore_errors=True)
        return
    try:
        stage.rmdir()
    except OSError:
        pass


def build_animatic(
    store: ProjectStore,
    segment_id: str,
    command_id: str,
    actor: str,
    ffmpeg_bin: str = "ffmpeg",
    *,
    dry_run: bool = False,
) -> CommandResult:
    existing = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing:
        registered = [
            e.get("payload", {}).get("artifact")
            for e in existing
            if e.get("event_type") == "ARTIFACT_REGISTERED"
        ]
        animatic = next(
            (
                artifact
                for artifact in registered
                if artifact and artifact.get("artifact_type") == "ANIMATIC"
            ),
            None,
        )
        if (
            existing[0].get("actor") != actor
            or animatic is None
            or animatic.get("owner_id") != segment_id
            or animatic.get("media_metadata", {})
            .get("command_payload", {})
            .get("ffmpeg_bin")
            != ffmpeg_bin
        ):
            raise CommandFailure(
                "CONFLICT", "command_id is already used with a different payload"
            )
        (
            _,
            storyboard,
            _,
            panel_artifacts,
            gate_artifacts,
        ) = _storyboard_bundle(store, segment_id)
        expected_ids = [
            storyboard["artifact_id"],
            *(artifact["artifact_id"] for artifact in panel_artifacts),
            *(artifact["artifact_id"] for artifact in gate_artifacts),
        ]
        expected_hashes = [
            storyboard["sha256"],
            *(artifact["sha256"] for artifact in panel_artifacts),
            *(artifact["sha256"] for artifact in gate_artifacts),
        ]
        if (
            animatic.get("input_artifact_ids") != expected_ids
            or animatic.get("input_artifact_hashes") != expected_hashes
        ):
            raise CommandFailure(
                "CONFLICT",
                "animatic replay inputs differ from the committed command",
            )
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        data = {
            "artifact_id": animatic["artifact_id"],
            "path": animatic["relative_path"],
        }
        if dry_run:
            data.update(
                {
                    "dry_run": True,
                    "planned_events": [
                        event["event_type"] for event in existing
                    ],
                }
            )
        return CommandResult(
            "built silent ffmpeg animatic",
            data,
        )
    (
        segment,
        storyboard,
        data,
        panel_artifacts,
        gate_artifacts,
    ) = _storyboard_bundle(store, segment_id)
    snapshot = store.snapshot()
    animatic_version = _next_artifact_version(
        snapshot, segment_id, "ANIMATIC"
    )
    source = (store.root / storyboard["relative_path"]).resolve()
    root = source.parent.resolve()
    panels = data["panels"]
    images = [(root / panel["image_path"]).resolve() for panel in panels]
    run_id = f"animatic-{uuid.uuid5(uuid.NAMESPACE_URL, f'{store.root}|{command_id}|{segment_id}').hex}"
    stage = (
        Path(tempfile.mkdtemp(prefix="ai-manga-animatic-dry-run-"))
        if dry_run
        else store.root / "staging" / "ffmpeg" / run_id
    )
    stage.mkdir(parents=True, exist_ok=True)
    concat = stage / "inputs.txt"
    duration = segment.target_duration_seconds / len(images)
    concat.write_text(
        "\n".join(image.as_posix() for image in images) + "\n",
        encoding="utf-8",
    )
    width, height = (1080, 1920)
    resolution = snapshot.get("project", {}).get("default_resolution", "1080x1920")
    try:
        width, height = (int(v) for v in resolution.lower().split("x", 1))
    except (ValueError, AttributeError):
        pass
    output = stage / "animatic.mp4"
    report = stage / "report.json"
    command = [ffmpeg_bin, "-y"]
    for image in images:
        command.extend(
            (
                "-loop",
                "1",
                "-framerate",
                "24",
                "-t",
                f"{duration:.9f}",
                "-i",
                str(image),
            )
        )
    panel_filters = [
        (
            f"[{index}:v]scale={width}:{height}:"
            "force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            f"setsar=1,format=yuv420p[v{index}]"
        )
        for index in range(len(images))
    ]
    panel_labels = "".join(
        f"[v{index}]" for index in range(len(images))
    )
    filter_complex = ";".join(
        (
            *panel_filters,
            f"{panel_labels}concat=n={len(images)}:v=1:a=0[outv]",
        )
    )
    command.extend(
        (
        "-filter_complex",
        filter_complex,
        "-map",
        "[outv]",
        "-r",
        "24",
        "-t",
        f"{segment.target_duration_seconds:.9f}",
        "-an",
        "-c:v",
        "libx264",
        str(output),
        )
    )
    animatic_name = (
        "animatic.mp4"
        if animatic_version == 1
        else f"animatic.v{animatic_version:02d}.mp4"
    )
    animatic_relative = (
        f"episodes/{segment.episode_id}/04_storyboards/"
        f"{segment_id}/{animatic_name}"
    )
    report_relative = f"reports/ffmpeg/{run_id}.json"
    pending = None if dry_run else store.pending_transaction(command_id)
    if pending is not None:
        final_output = store.root / animatic_relative
        final_report = store.root / report_relative
        _validate_animatic_report(
            final_report,
            final_output,
            command,
            images,
        )
        animatic, drafts, files, expected_hashes = _animatic_commit_plan(
            store,
            segment,
            storyboard,
            panel_artifacts,
            gate_artifacts,
            command_id,
            ffmpeg_bin,
            output,
            report,
            animatic_relative,
            report_relative,
        )
        try:
            store.recover_pending_transaction(
                command_id,
                actor,
                drafts,
                files,
                expected_hashes=expected_hashes,
            )
        finally:
            _cleanup_animatic_stage(
                store,
                stage,
                concat,
                command_id,
            )
        return CommandResult(
            "built silent ffmpeg animatic",
            {
                "artifact_id": animatic["artifact_id"],
                "path": animatic_relative,
            },
        )
    if (store.root / animatic_relative).exists():
        raise CommandFailure(
            "CONFLICT", "the next animatic destination already exists"
        )
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        result = SimpleNamespace(
            returncode=-1,
            stdout="",
            stderr=str(exc),
        )
    report.write_text(
        json.dumps(
            {
                "argv": command,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "input_hashes": {str(image): file_sha256(image) for image in images},
                "output_hash": file_sha256(output) if output.is_file() else "",
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if result.returncode != 0 or not output.is_file():
        shutil.rmtree(stage, ignore_errors=True)
        raise CommandFailure(
            "FFMPEG_FAILED",
            "ffmpeg could not build animatic",
            {"return_code": result.returncode, "report": str(report)},
        )
    animatic, drafts, files, expected_hashes = _animatic_commit_plan(
        store,
        segment,
        storyboard,
        panel_artifacts,
        gate_artifacts,
        command_id,
        ffmpeg_bin,
        output,
        report,
        animatic_relative,
        report_relative,
    )
    if dry_run:
        shutil.rmtree(stage, ignore_errors=True)
        return CommandResult(
            "validated silent FFmpeg animatic dry run",
            {
                "artifact_id": animatic["artifact_id"],
                "path": animatic_relative,
                "planned_events": [
                    draft.event_type for draft in drafts
                ],
                "dry_run": True,
            },
        )
    try:
        store.commit(
            command_id,
            actor,
            drafts,
            files,
            expected_hashes=expected_hashes,
        )
    finally:
        _cleanup_animatic_stage(
            store,
            stage,
            concat,
            command_id,
        )
    return CommandResult(
        "built silent ffmpeg animatic",
        {"artifact_id": animatic["artifact_id"], "path": animatic_relative},
    )
