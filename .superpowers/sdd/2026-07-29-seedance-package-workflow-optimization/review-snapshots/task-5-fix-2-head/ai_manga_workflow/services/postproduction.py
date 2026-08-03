from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256, json_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    CommandResult,
    EventDraft,
    PreparedFile,
    record_to_dict,
)
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.media import (
    CURRENT_STATUSES,
    _safe_stage,
    _stable_time,
    _uuid,
    probe_media,
)


VIDEO_EVIDENCE_TYPES = {
    "RAW_VIDEO",
    "VIDEO_REVIEW",
    "VIDEO_REVIEW_FIRST_FRAME",
    "VIDEO_REVIEW_LAST_FRAME",
    "VIDEO_REVIEW_NOTES",
}
CAPCUT_REQUIRED_TEXT = {
    "edit_notes.md": (
        "Use this as a local CapCut handoff. Subtitle recognition, editing, "
        "styling, and burn-in happen in CapCut. No CapCut import or edit has "
        "occurred.\n"
    ),
    "import_checklist.md": (
        "Verify every declared SHA-256 and byte size before manually importing "
        "these files into CapCut.\n"
    ),
}
DELIVERY_FILENAMES = {
    "final.mp4",
    "delivery_manifest.json",
    "SHA256SUMS",
}


def _current(
    snapshot: dict[str, Any],
    owner_type: str,
    owner_id: str,
    artifact_type: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == owner_type
        and item.get("owner_id") == owner_id
        and item.get("artifact_type") == artifact_type
        and item.get("status") in CURRENT_STATUSES
    ]


def _passed(
    snapshot: dict[str, Any],
    gate: str,
    scope: str,
    scope_id: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in snapshot["approvals"].values()
        if item.get("gate_type") == gate
        and item.get("scope_type") == scope
        and item.get("scope_id") == scope_id
        and item.get("decision") == "PASS"
        and item.get("status") == "APPROVED"
    ]


def _resolution(project: dict[str, Any]) -> tuple[int, int]:
    try:
        width_text, height_text = str(
            project["default_resolution"]
        ).lower().split("x", 1)
        width, height = int(width_text), int(height_text)
    except (KeyError, ValueError) as exc:
        raise CommandFailure(
            "INVALID_INPUT",
            "project resolution is invalid",
        ) from exc
    if width <= 0 or height <= 0:
        raise CommandFailure(
            "INVALID_INPUT",
            "project resolution must be positive",
        )
    return width, height


def _run(argv: list[str], error: str) -> dict[str, Any]:
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise CommandFailure(
            "FFMPEG_FAILED",
            error,
            {"argv": argv, "launch_error": str(exc)},
        ) from exc
    record = {
        "argv": argv,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
    if result.returncode:
        raise CommandFailure("FFMPEG_FAILED", error, record)
    return record


def _event_log_hash(store: ProjectStore) -> dict[str, str]:
    if not store.event_path.is_file():
        return {}
    return {
        store.event_path.relative_to(store.root).as_posix(): file_sha256(
            store.event_path
        )
    }


def _operation_stage(
    store: ProjectStore,
    category: str,
    command_id: str,
    dry_run: bool,
) -> Path:
    if dry_run:
        return Path(
            tempfile.mkdtemp(prefix=f"ai-manga-{category}-dry-run-")
        )
    return _safe_stage(store, category, command_id)


def _cleanup_operation_stage(
    store: ProjectStore,
    stage_root: Path,
) -> None:
    shutil.rmtree(stage_root, ignore_errors=True)
    staging_root = (store.root / "staging").resolve()
    parent = stage_root.resolve().parent
    while parent != staging_root and parent.is_relative_to(staging_root):
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def _artifact_file(
    store: ProjectStore,
    artifact: dict[str, Any],
) -> Path:
    path = (store.root / artifact["relative_path"]).resolve()
    if (
        not path.is_relative_to(store.root)
        or not path.is_file()
        or file_sha256(path) != artifact["sha256"]
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "registered artifact bytes changed",
            {"artifact_id": artifact.get("artifact_id")},
        )
    return path


def _validate_capcut_package(
    store: ProjectStore,
    package: dict[str, Any],
) -> None:
    snapshot = store.snapshot()
    relative_root = package.get("media_metadata", {}).get("package_root")
    if not isinstance(relative_root, str) or not relative_root:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "CapCut package has no canonical package root",
        )
    root = (store.root / relative_root).resolve()
    if not root.is_relative_to(store.root) or not root.is_dir():
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "CapCut package root is missing or outside the project",
        )
    registered_files = [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "CAPCUT_PACKAGE_FILE"
        and artifact.get("media_metadata", {}).get("package_artifact_id")
        == package["artifact_id"]
    ]
    expected: dict[str, dict[str, Any]] = {}
    for artifact in registered_files:
        path = (store.root / artifact["relative_path"]).resolve()
        if not path.is_relative_to(root):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "registered CapCut payload leaves its package root",
                {"artifact_id": artifact["artifact_id"]},
            )
        relative = path.relative_to(root).as_posix()
        if relative in expected:
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "CapCut package registers a duplicate payload path",
                {"path": relative},
            )
        expected[relative] = artifact
    actual = {
        path.relative_to(root).as_posix(): path
        for path in root.rglob("*")
        if path.is_file()
    }
    nested_directories = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_dir()
    ]
    if any(Path(name).suffix.lower() == ".srt" for name in actual):
        raise CommandFailure(
            "INVALID_INPUT",
            "CapCut package must not contain SRT files",
        )
    if nested_directories or set(actual) != set(expected):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "CapCut package file set differs from its registered allowlist",
            {
                "missing": sorted(set(expected) - set(actual)),
                "extra": sorted(set(actual) - set(expected)),
                "directories": sorted(nested_directories),
            },
        )
    for name, artifact in expected.items():
        path = actual[name]
        if (
            path.stat().st_size != artifact["byte_size"]
            or file_sha256(path) != artifact["sha256"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "CapCut package payload bytes changed",
                {"artifact_id": artifact["artifact_id"], "path": name},
            )
    manifest_path = _artifact_file(store, package)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "CapCut package manifest is unreadable",
        ) from exc
    payload_manifest = package.get("media_metadata", {}).get(
        "payload_manifest"
    )
    expected_payload_names = set(actual) - {"package_manifest.json"}
    if (
        not isinstance(manifest, dict)
        or not isinstance(payload_manifest, dict)
        or manifest.get("files") != payload_manifest
        or set(payload_manifest) != expected_payload_names
        or manifest.get("aggregate_sha256")
        != json_sha256({"files": payload_manifest})
        or package.get("media_metadata", {}).get(
            "payload_aggregate_sha256"
        )
        != manifest.get("aggregate_sha256")
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "CapCut package manifest differs from registered payload facts",
        )


def _video_inputs(
    store: ProjectStore,
    episode_id: str,
    *,
    ffprobe_bin: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, str]]:
    snapshot = store.snapshot()
    episode = snapshot["episodes"].get(episode_id)
    if not episode:
        raise CommandFailure("INVALID_INPUT", "episode does not exist")
    order = list(episode.get("segment_order") or ())
    if not order or len(order) != len(set(order)):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "episode segment order must be nonempty and unique",
        )
    segments = [snapshot["segments"].get(segment_id) for segment_id in order]
    if (
        any(segment is None for segment in segments)
        or [int(segment["order"]) for segment in segments]
        != list(range(1, len(order) + 1))
    ):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "segment order is missing, duplicated, or not gap-free",
        )
    blocking = [
        item
        for item in snapshot["repairs"].values()
        if item.get("scope_type") == "segment"
        and item.get("scope_id") in order
        and item.get("status") in {"OPEN", "IN_PROGRESS", "SUBMITTED"}
    ]
    if blocking:
        raise CommandFailure(
            "OPEN_BLOCKING_REPAIR",
            "an open segment repair blocks rough cut",
            {"repair_ids": [item["repair_id"] for item in blocking]},
        )
    inputs: list[dict[str, Any]] = []
    expected: dict[str, str] = _event_log_hash(store)
    for segment in segments:
        raw_id = segment.get("active_approved_video_artifact_id")
        raw = snapshot["artifacts"].get(raw_id)
        if (
            segment.get("current_phase") != "VIDEO_APPROVED"
            or not raw
            or raw.get("artifact_type") != "RAW_VIDEO"
            or raw.get("status") not in CURRENT_STATUSES
            or segment.get("active_raw_video_artifact_id") != raw_id
        ):
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "every ordered segment needs exactly one current approved video",
                {"segment_id": segment["segment_id"]},
            )
        current_raws = _current(
            snapshot,
            "segment",
            segment["segment_id"],
            "RAW_VIDEO",
        )
        if len(current_raws) != 1 or current_raws[0]["artifact_id"] != raw_id:
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "segment has duplicate or mismatched current raw videos",
                {"segment_id": segment["segment_id"]},
            )
        evidence = [
            item
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "segment"
            and item.get("owner_id") == segment["segment_id"]
            and item.get("artifact_type") in VIDEO_EVIDENCE_TYPES
            and item.get("status") in CURRENT_STATUSES
            and (
                item.get("artifact_id") == raw_id
                or item.get("media_metadata", {}).get(
                    "raw_video_artifact_id"
                )
                == raw_id
            )
        ]
        by_type: dict[str, list[dict[str, Any]]] = {}
        for item in evidence:
            by_type.setdefault(item["artifact_type"], []).append(item)
        for required in (
            "RAW_VIDEO",
            "VIDEO_REVIEW",
            "VIDEO_REVIEW_FIRST_FRAME",
            "VIDEO_REVIEW_LAST_FRAME",
        ):
            if len(by_type.get(required, ())) != 1:
                raise CommandFailure(
                    "GATE_NOT_PASSED",
                    "approved video evidence is incomplete or duplicated",
                    {
                        "segment_id": segment["segment_id"],
                        "artifact_type": required,
                    },
                )
        approval_candidates = _passed(
            snapshot,
            "VIDEO_GATE",
            "segment",
            segment["segment_id"],
        )
        current_evidence_ids = {
            item["artifact_id"]
            for item in evidence
            if item["artifact_type"] != "VIDEO_REVIEW_NOTES"
        }
        note_ids = {
            item["artifact_id"]
            for item in evidence
            if item["artifact_type"] == "VIDEO_REVIEW_NOTES"
        }
        approvals = [
            approval
            for approval in approval_candidates
            if set(approval.get("reviewed_artifact_ids", ()))
            == current_evidence_ids | note_ids
            and list(approval.get("reviewed_artifact_hashes", ()))
            == [
                snapshot["artifacts"][artifact_id]["sha256"]
                for artifact_id in approval.get("reviewed_artifact_ids", ())
            ]
        ]
        if len(approvals) != 1:
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "segment VIDEO_GATE approval is missing, stale, or not exact",
                {"segment_id": segment["segment_id"]},
            )
        for item in evidence:
            path = _artifact_file(store, item)
            expected[item["relative_path"]] = item["sha256"]
            if item["artifact_type"] == "RAW_VIDEO" and ffprobe_bin is not None:
                media = probe_media(path, ffprobe_bin)
                if not media.has_video or not media.has_audio:
                    raise CommandFailure(
                        "MEDIA_PROBE_FAILED",
                        "approved video is no longer decodable",
                        {"artifact_id": raw_id},
                    )
        approval = approvals[0]
        inputs.append(
            {
                "segment": segment,
                "raw": raw,
                "evidence": sorted(
                    evidence,
                    key=lambda item: (
                        item["artifact_type"],
                        item["artifact_id"],
                    ),
                ),
                "approval": approval,
                "approval_sha256": json_sha256(approval),
            }
        )
    return snapshot, inputs, expected


def _rough_semantic(
    actor: str,
    episode_id: str,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    snapshot: dict[str, Any],
    inputs: list[dict[str, Any]],
    resolution: tuple[int, int],
) -> dict[str, Any]:
    return {
        "operation": "roughcut-build",
        "actor": actor,
        "episode_id": episode_id,
        "ffmpeg_bin": ffmpeg_bin,
        "ffprobe_bin": ffprobe_bin,
        "project_resolution": list(resolution),
        "segment_order": list(snapshot["episodes"][episode_id]["segment_order"]),
        "segments": [
            {
                "segment_id": item["segment"]["segment_id"],
                "order": item["segment"]["order"],
                "time_range": item["segment"]["time_range"],
                "target_duration_seconds": item["segment"][
                    "target_duration_seconds"
                ],
                "phase": item["segment"]["current_phase"],
                "active_raw_video_artifact_id": item["segment"][
                    "active_raw_video_artifact_id"
                ],
                "active_approved_video_artifact_id": item["segment"][
                    "active_approved_video_artifact_id"
                ],
                "evidence": [
                    {
                        "artifact_id": artifact["artifact_id"],
                        "artifact_type": artifact["artifact_type"],
                        "sha256": artifact["sha256"],
                    }
                    for artifact in item["evidence"]
                ],
                "video_gate_approval_id": item["approval"]["approval_id"],
                "video_gate_approval_sha256": item["approval_sha256"],
            }
            for item in inputs
        ],
        "blocking_repair_ids": [],
    }


def _registered_for_command(
    store: ProjectStore,
    command_id: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    events = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    artifacts = {
        event["payload"]["artifact"]["artifact_type"]: event["payload"][
            "artifact"
        ]
        for event in events
        if isinstance(event.get("payload", {}).get("artifact"), dict)
    }
    return events, artifacts


def build_roughcut(
    store: ProjectStore,
    episode_id: str,
    command_id: str,
    actor: str,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    *,
    dry_run: bool = False,
) -> CommandResult:
    snapshot, inputs, expected_hashes = _video_inputs(store, episode_id)
    resolution = _resolution(snapshot["project"])
    semantic = _rough_semantic(
        actor,
        episode_id,
        ffmpeg_bin,
        ffprobe_bin,
        snapshot,
        inputs,
        resolution,
    )
    events, command_artifacts = _registered_for_command(store, command_id)
    if events:
        rough = command_artifacts.get("ROUGH_CUT")
        report = command_artifacts.get("ROUGH_CUT_REPORT")
        if (
            not rough
            or not report
            or events[0].get("actor") != actor
            or rough.get("media_metadata", {}).get("command_payload")
            != semantic
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different semantic payload",
            )
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        data = {
            "artifact_id": rough["artifact_id"],
            "report_artifact_id": report["artifact_id"],
            "roughcut": rough["relative_path"],
        }
        if dry_run:
            data.update(
                {
                    "dry_run": True,
                    "planned_events": [
                        event["event_type"] for event in events
                    ],
                }
            )
        return CommandResult(
            "built FFmpeg rough cut",
            data,
        )
    fingerprint = json_sha256(semantic)
    same = next(
        (
            item
            for item in _current(
                snapshot,
                "episode",
                episode_id,
                "ROUGH_CUT",
            )
            if item.get("media_metadata", {}).get("command_fingerprint")
            == fingerprint
        ),
        None,
    )
    if same:
        report_id = same.get("media_metadata", {}).get(
            "roughcut_report_artifact_id"
        )
        report = snapshot["artifacts"].get(report_id)
        if report and report.get("status") in CURRENT_STATUSES:
            _artifact_file(store, same)
            _artifact_file(store, report)
            data = {
                "artifact_id": same["artifact_id"],
                "report_artifact_id": report_id,
                "roughcut": same["relative_path"],
            }
            if dry_run:
                data.update({"dry_run": True, "planned_events": []})
            return CommandResult(
                "built FFmpeg rough cut",
                data,
            )
    _video_inputs(store, episode_id, ffprobe_bin=ffprobe_bin)

    version = 1 + max(
        (
            int(item["version"])
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "episode"
            and item.get("owner_id") == episode_id
            and item.get("artifact_type") == "ROUGH_CUT"
        ),
        default=0,
    )
    stage = _operation_stage(
        store,
        "roughcuts",
        command_id,
        dry_run,
    )
    output = stage / f"rough_cut.v{version:02d}.mp4"
    report_path = stage / f"roughcut_run.v{version:02d}.json"
    relative = (
        f"episodes/{episode_id}/08_rough_cut/rough_cut.v{version:02d}.mp4"
    )
    report_relative = (
        f"episodes/{episode_id}/08_rough_cut/"
        f"roughcut_run.v{version:02d}.json"
    )
    formal_output = store.root / relative
    formal_report = store.root / report_relative
    pending = store.pending_transaction(command_id)
    if pending is not None:
        recovery_output = output if output.is_file() else formal_output
        recovery_report = (
            report_path if report_path.is_file() else formal_report
        )
        if not recovery_output.is_file() or not recovery_report.is_file():
            raise CommandFailure(
                "CONFLICT",
                "pending rough-cut output is incomplete",
            )
        try:
            report_data = json.loads(
                recovery_report.read_text(encoding="utf-8")
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "CONFLICT",
                "pending rough-cut report is invalid",
            ) from exc
        if (
            report_data.get("command_payload") != semantic
            or report_data.get("output_sha256")
            != file_sha256(recovery_output)
        ):
            raise CommandFailure(
                "CONFLICT",
                "pending rough-cut files do not match current facts",
            )
        if recovery_output != output:
            shutil.copy2(recovery_output, output)
        if recovery_report != report_path:
            shutil.copy2(recovery_report, report_path)
        output_probe = probe_media(output, ffprobe_bin)
    else:
        records: list[dict[str, Any]] = []
        normalized: list[Path] = []
        width, height = resolution
        for index, item in enumerate(inputs, 1):
            target = stage / f"normalized-{index:03d}.mp4"
            source = store.root / item["raw"]["relative_path"]
            argv = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(source),
                "-vf",
                (
                    f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                    "fps=24,format=yuv420p"
                ),
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(target),
            ]
            records.append(_run(argv, "FFmpeg normalization failed"))
            normalized.append(target)
        concat_list = stage / "concat.txt"
        concat_list.write_text(
            "".join(
                f"file '{path.as_posix()}'\n" for path in normalized
            ),
            encoding="utf-8",
        )
        records.append(
            _run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_list),
                    "-c",
                    "copy",
                    str(output),
                ],
                "FFmpeg concat failed",
            )
        )
        output_probe = probe_media(output, ffprobe_bin)
        if (
            not output_probe.has_video
            or not output_probe.has_audio
            or output.stat().st_size <= 0
        ):
            raise CommandFailure(
                "FFMPEG_FAILED",
                "rough cut output is not playable audio/video",
            )
        report_data = {
            "command_payload": semantic,
            "ordered_inputs": semantic["segments"],
            "commands": records,
            "probe": asdict(output_probe),
            "output_sha256": file_sha256(output),
        }
        report_path.write_text(
            json.dumps(
                report_data,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    output_hash = file_sha256(output)
    report_hash = file_sha256(report_path)
    created_at = _stable_time(store, command_id, "roughcut-build")
    evidence = [
        artifact
        for item in inputs
        for artifact in item["evidence"]
    ]
    evidence_ids = tuple(item["artifact_id"] for item in evidence)
    evidence_hashes = tuple(item["sha256"] for item in evidence)
    rough_id = _uuid(
        store,
        command_id,
        "artifact-rough-cut",
        episode_id,
        version,
    )
    report_id = _uuid(
        store,
        command_id,
        "artifact-roughcut-report",
        episode_id,
        version,
    )
    rough = record_to_dict(
        ArtifactRecord(
            rough_id,
            "ROUGH_CUT",
            "episode",
            episode_id,
            version,
            relative,
            output_hash,
            output.stat().st_size,
            {
                "probe": asdict(output_probe),
                "command_payload": semantic,
                "command_fingerprint": fingerprint,
                "roughcut_report_artifact_id": report_id,
                "roughcut_report_sha256": report_hash,
                "video_gate_facts": [
                    {
                        "approval_id": item["approval"]["approval_id"],
                        "approval_sha256": item["approval_sha256"],
                    }
                    for item in inputs
                ],
            },
            None,
            evidence_hashes,
            "VALIDATED",
            created_at,
            evidence_ids,
        )
    )
    report = record_to_dict(
        ArtifactRecord(
            report_id,
            "ROUGH_CUT_REPORT",
            "episode",
            episode_id,
            version,
            report_relative,
            report_hash,
            report_path.stat().st_size,
            {
                "rough_cut_artifact_id": rough_id,
                "rough_cut_sha256": output_hash,
                "command_fingerprint": fingerprint,
            },
            None,
            evidence_hashes,
            "VALIDATED",
            created_at,
            evidence_ids,
        )
    )
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "episode"
        and item.get("owner_id") == episode_id
        and item.get("artifact_type")
        in {"ROUGH_CUT", "ROUGH_CUT_REPORT"}
        and item.get("status") in CURRENT_STATUSES
    ]
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            rough["artifact_id"],
            {"artifact": rough},
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            report["artifact_id"],
            {"artifact": report},
        ),
        EventDraft(
            "EPISODE_PHASE_SET",
            "episode",
            episode_id,
            {"episode_id": episode_id, "current_phase": "ROUGH_CUT"},
        ),
    )
    if dry_run:
        shutil.rmtree(stage, ignore_errors=True)
        return CommandResult(
            "validated FFmpeg rough cut dry run",
            {
                "artifact_id": rough["artifact_id"],
                "report_artifact_id": report["artifact_id"],
                "roughcut": relative,
                "dry_run": True,
                "planned_events": [draft.event_type for draft in drafts],
            },
        )
    store.commit(
        command_id,
        actor,
        drafts,
        (
            PreparedFile(output, relative),
            PreparedFile(report_path, report_relative),
        ),
        expected_hashes=expected_hashes,
    )
    shutil.rmtree(stage, ignore_errors=True)
    return CommandResult(
        "built FFmpeg rough cut",
        {
            "artifact_id": rough["artifact_id"],
            "report_artifact_id": report["artifact_id"],
            "roughcut": relative,
        },
    )


def _rough_gate_context(
    store: ProjectStore,
    snapshot: dict[str, Any],
    episode_id: str,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, str],
]:
    cuts = _current(snapshot, "episode", episode_id, "ROUGH_CUT")
    reports = _current(
        snapshot,
        "episode",
        episode_id,
        "ROUGH_CUT_REPORT",
    )
    if len(cuts) != 1 or len(reports) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "exactly one current rough cut and run report are required",
        )
    rough, report = cuts[0], reports[0]
    if (
        rough.get("media_metadata", {}).get(
            "roughcut_report_artifact_id"
        )
        != report["artifact_id"]
        or rough.get("media_metadata", {}).get("roughcut_report_sha256")
        != report["sha256"]
        or report.get("media_metadata", {}).get("rough_cut_artifact_id")
        != rough["artifact_id"]
    ):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "rough cut and run report bindings differ",
        )
    approvals = [
        approval
        for approval in _passed(
            snapshot,
            "ROUGH_CUT_GATE",
            "episode",
            episode_id,
        )
        if approval.get("reviewed_artifact_ids")
        == [rough["artifact_id"], report["artifact_id"]]
        and approval.get("reviewed_artifact_hashes")
        == [rough["sha256"], report["sha256"]]
    ]
    if len(approvals) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "current ROUGH_CUT_GATE PASS must review the exact rough and report",
        )
    expected = _event_log_hash(store)
    for artifact in (rough, report):
        _artifact_file(store, artifact)
        expected[artifact["relative_path"]] = artifact["sha256"]
    return rough, report, approvals[0], expected


def _copy_locked(source: Path, destination: Path, expected_hash: str) -> None:
    shutil.copy2(source, destination)
    if file_sha256(destination) != expected_hash:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "copied package file differs from its locked source",
            {"source": str(source), "destination": str(destination)},
        )


def _episode_open_repairs(
    snapshot: dict[str, Any],
    episode_id: str,
) -> list[dict[str, Any]]:
    segment_ids = set(
        snapshot["episodes"].get(episode_id, {}).get("segment_order", ())
    )
    return [
        repair
        for repair in snapshot["repairs"].values()
        if repair.get("status") in {"OPEN", "IN_PROGRESS", "SUBMITTED"}
        and (
            (
                repair.get("scope_type") == "episode"
                and repair.get("scope_id") == episode_id
            )
            or (
                repair.get("scope_type") == "segment"
                and repair.get("scope_id") in segment_ids
            )
        )
    ]


def _capcut_context(
    store: ProjectStore,
    snapshot: dict[str, Any],
    episode_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, str]]:
    packages = _current(
        snapshot,
        "episode",
        episode_id,
        "CAPCUT_PACKAGE",
    )
    if len(packages) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "exactly one current CapCut package is required",
        )
    package = packages[0]
    _validate_capcut_package(store, package)
    files = sorted(
        (
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("artifact_type") == "CAPCUT_PACKAGE_FILE"
            and artifact.get("media_metadata", {}).get(
                "package_artifact_id"
            )
            == package["artifact_id"]
        ),
        key=lambda item: item["relative_path"],
    )
    expected = {
        package["relative_path"]: package["sha256"],
        **{item["relative_path"]: item["sha256"] for item in files},
    }
    return package, files, expected


def _final_preflight(
    store: ProjectStore,
    episode_id: str,
    staged_final: Path,
    actor: str,
    ffprobe_bin: str,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    list[dict[str, Any]],
    dict[str, str],
    dict[str, Any],
]:
    snapshot = store.snapshot()
    episode = snapshot["episodes"].get(episode_id)
    if not episode:
        raise CommandFailure("INVALID_INPUT", "episode does not exist")
    rough, report, rough_approval, expected = _rough_gate_context(
        store,
        snapshot,
        episode_id,
    )
    package, package_files, package_expected = _capcut_context(
        store,
        snapshot,
        episode_id,
    )
    expected.update(package_expected)
    repairs = _episode_open_repairs(snapshot, episode_id)
    if repairs:
        raise CommandFailure(
            "OPEN_BLOCKING_REPAIR",
            "open blocking repair prevents final import",
            {"repair_ids": sorted(item["repair_id"] for item in repairs)},
        )
    media = probe_media(staged_final, ffprobe_bin)
    if not media.has_video or not media.has_audio:
        raise CommandFailure(
            "VIDEO_AUDIO_STREAM_MISSING",
            "final video must contain usable video and audio streams",
        )
    if "mp4" not in {
        item.strip().lower()
        for item in media.container_format.split(",")
        if item.strip()
    }:
        raise CommandFailure(
            "MEDIA_PROBE_FAILED",
            "final video container must be MP4",
            {"container_format": media.container_format},
        )
    expected.update(_event_log_hash(store))
    package_fact = {
        "artifact_id": package["artifact_id"],
        "sha256": package["sha256"],
        "payload_aggregate_sha256": package.get("media_metadata", {}).get(
            "payload_aggregate_sha256"
        ),
        "files": [
            {
                "artifact_id": item["artifact_id"],
                "relative_path": item["relative_path"],
                "sha256": item["sha256"],
                "byte_size": item["byte_size"],
            }
            for item in package_files
        ],
    }
    rough_fact = {
        "artifact_id": rough["artifact_id"],
        "sha256": rough["sha256"],
        "report_artifact_id": report["artifact_id"],
        "report_sha256": report["sha256"],
        "approval_id": rough_approval["approval_id"],
        "approval_sha256": json_sha256(rough_approval),
    }
    context = {
        "actor": actor,
        "episode_id": episode_id,
        "rough_cut": rough_fact,
        "capcut_package": package_fact,
        "project_settings": {
            "default_aspect_ratio": snapshot["project"][
                "default_aspect_ratio"
            ],
            "default_resolution": snapshot["project"]["default_resolution"],
            "video_duration_tolerance_seconds": snapshot["project"][
                "video_duration_tolerance_seconds"
            ],
        },
        "repair_facts": [],
    }
    return (
        snapshot,
        rough,
        report,
        package,
        package_files,
        expected,
        {"media": media, "context": context},
    )


def import_final_video(
    store: ProjectStore,
    episode_id: str,
    source: Path,
    command_id: str,
    actor: str,
    ffprobe_bin: str = "ffprobe",
    *,
    dry_run: bool = False,
) -> CommandResult:
    source = Path(source)
    suffix = source.suffix.lower()
    if suffix != ".mp4":
        raise CommandFailure(
            "INVALID_INPUT",
            "final source must use the .mp4 suffix",
            {"path": str(source)},
        )
    pending = None if dry_run else store.pending_transaction(command_id)
    if pending is not None:
        token = json_sha256(
            {
                "category": "final-imports",
                "command_id": command_id,
            }
        )
        stage_root = (
            store.root / "staging" / "final-imports" / token
        ).resolve()
        staged_final = stage_root / "source.mp4"
        if (
            len(pending["files"]) != 1
            or pending["files"][0]["source"]
            != staged_final.relative_to(store.root).as_posix()
        ):
            raise CommandFailure(
                "CONFLICT",
                "pending final import does not match its canonical stage",
            )
        destination = store._destination(
            pending["files"][0]["destination"]
        )
        inspected_final = (
            staged_final if staged_final.is_file() else destination
        )
        try:
            return _import_final_video_from_stage(
                store,
                episode_id,
                staged_final,
                inspected_final,
                stage_root,
                suffix,
                command_id,
                actor,
                ffprobe_bin,
                dry_run=False,
            )
        finally:
            if not store._intent_path(command_id).is_file():
                _cleanup_operation_stage(store, stage_root)
    stage_root = _operation_stage(
        store,
        "final-imports",
        command_id,
        dry_run,
    )
    staged_final = stage_root / f"source{suffix}"
    try:
        shutil.copy2(source, staged_final)
    except OSError as exc:
        _cleanup_operation_stage(store, stage_root)
        raise CommandFailure(
            "MEDIA_PROBE_FAILED",
            "final source could not be copied into safe staging",
            {"path": str(source)},
        ) from exc
    try:
        return _import_final_video_from_stage(
            store,
            episode_id,
            staged_final,
            staged_final,
            stage_root,
            suffix,
            command_id,
            actor,
            ffprobe_bin,
            dry_run=dry_run,
        )
    finally:
        if dry_run or not store._intent_path(command_id).is_file():
            _cleanup_operation_stage(store, stage_root)


def _import_final_video_from_stage(
    store: ProjectStore,
    episode_id: str,
    staged_final: Path,
    inspected_final: Path,
    stage_root: Path,
    suffix: str,
    command_id: str,
    actor: str,
    ffprobe_bin: str,
    *,
    dry_run: bool,
) -> CommandResult:
    source_hash = file_sha256(inspected_final)
    (
        snapshot,
        rough,
        report,
        package,
        package_files,
        expected_hashes,
        preflight,
    ) = _final_preflight(
        store,
        episode_id,
        inspected_final,
        actor,
        ffprobe_bin,
    )
    media = preflight["media"]
    semantic = {
        "operation": "final-import",
        **preflight["context"],
        "source_sha256": source_hash,
        "source_suffix": suffix,
        "ffprobe_bin": ffprobe_bin,
    }
    events, command_artifacts = _registered_for_command(store, command_id)
    if events:
        final = command_artifacts.get("FINAL_VIDEO")
        if (
            not final
            or events[0].get("actor") != actor
            or final.get("media_metadata", {}).get("command_payload")
            != semantic
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different semantic payload",
            )
        _artifact_file(store, final)
        _rough_gate_context(store, snapshot, episode_id)
        _capcut_context(store, snapshot, episode_id)
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "imported final native-audio video",
            {
                "artifact_id": final["artifact_id"],
                "final_video": final["relative_path"],
                "episode_phase": snapshot["episodes"][episode_id][
                    "current_phase"
                ],
            },
        )
    fingerprint = json_sha256(semantic)
    same = next(
        (
            item
            for item in _current(
                snapshot,
                "episode",
                episode_id,
                "FINAL_VIDEO",
            )
            if item["sha256"] == source_hash
            and item.get("media_metadata", {}).get("command_fingerprint")
            == fingerprint
        ),
        None,
    )
    if same:
        _artifact_file(store, same)
        return CommandResult(
            "imported final native-audio video",
            {
                "artifact_id": same["artifact_id"],
                "final_video": same["relative_path"],
                "episode_phase": snapshot["episodes"][episode_id][
                    "current_phase"
                ],
            },
        )
    version = 1 + max(
        (
            int(item["version"])
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "episode"
            and item.get("owner_id") == episode_id
            and item.get("artifact_type") == "FINAL_VIDEO"
        ),
        default=0,
    )
    relative = f"episodes/{episode_id}/10_final/final.v{version:02d}.mp4"
    created_at = _stable_time(store, command_id, "final-import")
    final_id = _uuid(
        store,
        command_id,
        "artifact-final-video",
        episode_id,
        version,
    )
    inputs = [rough, report, package, *package_files]
    final = record_to_dict(
        ArtifactRecord(
            final_id,
            "FINAL_VIDEO",
            "episode",
            episode_id,
            version,
            relative,
            source_hash,
            inspected_final.stat().st_size,
            {
                "probe": asdict(media),
                "command_payload": semantic,
                "command_fingerprint": fingerprint,
            },
            None,
            tuple(item["sha256"] for item in inputs),
            "VALIDATED",
            created_at,
            tuple(item["artifact_id"] for item in inputs),
        )
    )
    replaced = _current(
        snapshot,
        "episode",
        episode_id,
        "FINAL_VIDEO",
    )
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            final_id,
            {"artifact": final},
        ),
        EventDraft(
            "EPISODE_PHASE_SET",
            "episode",
            episode_id,
            {"episode_id": episode_id, "current_phase": "FINAL_REVIEW"},
        ),
    )
    if dry_run:
        staged_final.unlink(missing_ok=True)
        try:
            stage_root.rmdir()
        except OSError:
            pass
        return CommandResult(
            "validated final import dry run",
            {
                "artifact_id": final_id,
                "final_video": relative,
                "episode_phase": "FINAL_REVIEW",
                "planned_events": [draft.event_type for draft in drafts],
                "dry_run": True,
            },
        )
    for item in replaced:
        expected_hashes[item["relative_path"]] = item["sha256"]
    store.commit(
        command_id,
        actor,
        drafts,
        (PreparedFile(staged_final, relative),),
        expected_hashes=expected_hashes,
    )
    return CommandResult(
        "imported final native-audio video",
        {
            "artifact_id": final_id,
            "final_video": relative,
            "episode_phase": "FINAL_REVIEW",
        },
    )


def _validate_delivery_package(
    store: ProjectStore,
    package: dict[str, Any],
) -> None:
    snapshot = store.snapshot()
    relative_root = package.get("media_metadata", {}).get("package_root")
    if not isinstance(relative_root, str) or not relative_root:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "delivery package has no canonical package root",
        )
    root = (store.root / relative_root).resolve()
    if not root.is_relative_to(store.root) or not root.is_dir():
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "delivery package root is missing or outside the project",
        )
    file_artifacts = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("artifact_type") == "DELIVERY_PACKAGE_FILE"
        and item.get("media_metadata", {}).get("package_artifact_id")
        == package["artifact_id"]
    ]
    expected = {
        Path(package["relative_path"]).name: package,
        **{
            Path(item["relative_path"]).name: item
            for item in file_artifacts
        },
    }
    actual = {
        path.relative_to(root).as_posix(): path
        for path in root.rglob("*")
        if path.is_file()
    }
    directories = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_dir()
    ]
    if (
        set(actual) != DELIVERY_FILENAMES
        or set(expected) != DELIVERY_FILENAMES
        or directories
        or any(path.suffix.lower() == ".srt" for path in actual.values())
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "delivery package differs from its exact registered allowlist",
        )
    for name, artifact in expected.items():
        path = actual[name]
        if (
            path.stat().st_size != artifact["byte_size"]
            or file_sha256(path) != artifact["sha256"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "delivery package payload bytes changed",
                {"path": name},
            )
    manifest = json.loads(
        actual["delivery_manifest.json"].read_text(encoding="utf-8")
    )
    payload = package.get("media_metadata", {}).get("payload_manifest")
    if (
        not isinstance(payload, dict)
        or manifest != package.get("media_metadata", {}).get(
            "serialized_manifest"
        )
        or payload
        != {
            name: {
                "sha256": file_sha256(path),
                "byte_size": path.stat().st_size,
            }
            for name, path in actual.items()
        }
        or package.get("media_metadata", {}).get(
            "payload_aggregate_sha256"
        )
        != json_sha256({"files": payload})
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "delivery manifest differs from registered payload facts",
        )
    checksum_lines = actual["SHA256SUMS"].read_text(
        encoding="utf-8"
    ).splitlines()
    expected_lines = [
        f"{payload[name]['sha256']}  {name}"
        for name in ("final.mp4", "delivery_manifest.json")
    ]
    if checksum_lines != expected_lines:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "delivery checksum file is not deterministic or valid",
        )


def build_delivery(
    store: ProjectStore,
    episode_id: str,
    command_id: str,
    actor: str,
    *,
    dry_run: bool = False,
) -> CommandResult:
    snapshot = store.snapshot()
    episode = snapshot["episodes"].get(episode_id)
    if not episode:
        raise CommandFailure("INVALID_INPUT", "episode does not exist")
    finals = _current(snapshot, "episode", episode_id, "FINAL_VIDEO")
    if len(finals) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "exactly one current final video is required",
        )
    final = finals[0]
    approvals = [
        approval
        for approval in _passed(
            snapshot,
            "FINAL_GATE",
            "episode",
            episode_id,
        )
        if approval.get("reviewed_artifact_ids")
        == [final["artifact_id"]]
        and approval.get("reviewed_artifact_hashes") == [final["sha256"]]
    ]
    if len(approvals) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "current FINAL_GATE PASS must review the exact final video",
        )
    approval = approvals[0]
    if _episode_open_repairs(snapshot, episode_id):
        raise CommandFailure(
            "OPEN_BLOCKING_REPAIR",
            "open blocking repair prevents delivery",
        )
    final_path = _artifact_file(store, final)
    media = probe_media(final_path)
    if not media.has_video or not media.has_audio:
        raise CommandFailure(
            "VIDEO_AUDIO_STREAM_MISSING",
            "delivery final must contain usable video and audio streams",
        )
    semantic = {
        "operation": "delivery-build",
        "actor": actor,
        "episode_id": episode_id,
        "final": {
            "artifact_id": final["artifact_id"],
            "sha256": final["sha256"],
            "byte_size": final["byte_size"],
            "media": final.get("media_metadata", {}).get("probe"),
        },
        "approval": {
            "approval_id": approval["approval_id"],
            "sha256": json_sha256(approval),
        },
        "repair_facts": [],
    }
    events, command_artifacts = _registered_for_command(store, command_id)
    if events:
        package = command_artifacts.get("DELIVERY_PACKAGE")
        if (
            not package
            or events[0].get("actor") != actor
            or package.get("media_metadata", {}).get("command_payload")
            != semantic
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different semantic payload",
            )
        _validate_delivery_package(store, package)
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "built versioned local delivery",
            {
                "artifact_id": package["artifact_id"],
                "delivery_manifest": str(
                    store.root / package["relative_path"]
                ),
                "delivery_root": package["media_metadata"]["package_root"],
                "episode_phase": "DELIVERED",
            },
        )
    fingerprint = json_sha256(semantic)
    same = next(
        (
            item
            for item in _current(
                snapshot,
                "episode",
                episode_id,
                "DELIVERY_PACKAGE",
            )
            if item.get("media_metadata", {}).get("command_fingerprint")
            == fingerprint
        ),
        None,
    )
    if same:
        _validate_delivery_package(store, same)
        return CommandResult(
            "built versioned local delivery",
            {
                "artifact_id": same["artifact_id"],
                "delivery_manifest": str(
                    store.root / same["relative_path"]
                ),
                "delivery_root": same["media_metadata"]["package_root"],
                "episode_phase": "DELIVERED",
            },
        )
    version = 1 + max(
        (
            int(item["version"])
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "episode"
            and item.get("owner_id") == episode_id
            and item.get("artifact_type") == "DELIVERY_PACKAGE"
        ),
        default=0,
    )
    stage_root = _operation_stage(
        store,
        "delivery",
        command_id,
        dry_run,
    )
    stage = stage_root / f"delivery.v{version:02d}"
    if stage.exists():
        for child in stage.iterdir():
            if child.is_file():
                child.unlink()
            else:
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "delivery staging contains an undeclared directory",
                )
    else:
        stage.mkdir(parents=True)
    final_copy = stage / "final.mp4"
    _copy_locked(final_path, final_copy, final["sha256"])
    created_at = _stable_time(store, command_id, "delivery-build")
    relative_root = (
        f"episodes/{episode_id}/12_delivery/delivery.v{version:02d}"
    )
    manifest = {
        "project_id": snapshot["project"]["project_id"],
        "episode_id": episode_id,
        "source_final": {
            "artifact_id": final["artifact_id"],
            "sha256": final["sha256"],
            "byte_size": final["byte_size"],
            "media": asdict(media),
        },
        "final_gate": {
            "approval_id": approval["approval_id"],
            "approval_sha256": json_sha256(approval),
        },
        "build_command_id": command_id,
        "created_at": created_at,
        "files": {
            "final": {
                "relative_filename": "final.mp4",
                "sha256": file_sha256(final_copy),
                "byte_size": final_copy.stat().st_size,
            },
            "checksums": {
                "relative_filename": "SHA256SUMS",
            },
            "manifest": {
                "relative_filename": "delivery_manifest.json",
            },
        },
    }
    manifest_path = stage / "delivery_manifest.json"
    manifest_path.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    checksum_path = stage / "SHA256SUMS"
    checksum_path.write_text(
        "\n".join(
            (
                f"{file_sha256(final_copy)}  final.mp4",
                f"{file_sha256(manifest_path)}  delivery_manifest.json",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    payload_manifest = {
        path.name: {
            "sha256": file_sha256(path),
            "byte_size": path.stat().st_size,
        }
        for path in sorted(stage.iterdir(), key=lambda item: item.name)
        if path.is_file()
    }
    if set(payload_manifest) != DELIVERY_FILENAMES:
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            "delivery staging contains an undeclared payload",
        )
    package_id = _uuid(
        store,
        command_id,
        "artifact-delivery-package",
        episode_id,
        version,
    )
    package = record_to_dict(
        ArtifactRecord(
            package_id,
            "DELIVERY_PACKAGE",
            "episode",
            episode_id,
            version,
            f"{relative_root}/delivery_manifest.json",
            file_sha256(manifest_path),
            manifest_path.stat().st_size,
            {
                "package_root": relative_root,
                "final_gate_approval_id": approval["approval_id"],
                "serialized_manifest": manifest,
                "payload_manifest": payload_manifest,
                "payload_aggregate_sha256": json_sha256(
                    {"files": payload_manifest}
                ),
                "command_payload": semantic,
                "command_fingerprint": fingerprint,
            },
            None,
            (final["sha256"],),
            "VALIDATED",
            created_at,
            (final["artifact_id"],),
        )
    )
    file_artifacts = []
    for path in (final_copy, checksum_path):
        file_artifacts.append(
            record_to_dict(
                ArtifactRecord(
                    _uuid(
                        store,
                        command_id,
                        f"artifact-delivery-file-{path.name}",
                        episode_id,
                        version,
                    ),
                    "DELIVERY_PACKAGE_FILE",
                    "episode",
                    episode_id,
                    version,
                    f"{relative_root}/{path.name}",
                    file_sha256(path),
                    path.stat().st_size,
                    {
                        "package_artifact_id": package_id,
                        "package_version": version,
                        "filename": path.name,
                        "final_gate_approval_id": approval["approval_id"],
                    },
                    None,
                    (final["sha256"],),
                    "VALIDATED",
                    created_at,
                    (final["artifact_id"],),
                )
            )
        )
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "episode"
        and item.get("owner_id") == episode_id
        and item.get("artifact_type")
        in {"DELIVERY_PACKAGE", "DELIVERY_PACKAGE_FILE"}
        and item.get("status") in CURRENT_STATUSES
    ]
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            package_id,
            {"artifact": package},
        ),
        *(
            EventDraft(
                "ARTIFACT_REGISTERED",
                "artifact",
                item["artifact_id"],
                {"artifact": item},
            )
            for item in file_artifacts
        ),
        EventDraft(
            "EPISODE_PHASE_SET",
            "episode",
            episode_id,
            {"episode_id": episode_id, "current_phase": "DELIVERED"},
        ),
    )
    if dry_run:
        shutil.rmtree(stage)
        try:
            stage_root.rmdir()
        except OSError:
            pass
        return CommandResult(
            "validated delivery dry run",
            {
                "artifact_id": package_id,
                "delivery_manifest": str(
                    store.root
                    / relative_root
                    / "delivery_manifest.json"
                ),
                "delivery_root": relative_root,
                "episode_phase": "DELIVERED",
                "planned_events": [draft.event_type for draft in drafts],
                "dry_run": True,
            },
        )
    expected_hashes = {
        **_event_log_hash(store),
        final["relative_path"]: final["sha256"],
        **{
            item["relative_path"]: item["sha256"]
            for item in replaced
            if (store.root / item["relative_path"]).is_file()
        },
    }
    store.commit(
        command_id,
        actor,
        drafts,
        tuple(
            PreparedFile(
                path,
                f"{relative_root}/{path.name}",
            )
            for path in stage.iterdir()
            if path.is_file()
        ),
        expected_hashes=expected_hashes,
    )
    return CommandResult(
        "built versioned local delivery",
        {
            "artifact_id": package_id,
            "delivery_manifest": str(
                store.root / relative_root / "delivery_manifest.json"
            ),
            "delivery_root": relative_root,
            "episode_phase": "DELIVERED",
        },
    )


def build_capcut_package(
    store: ProjectStore,
    episode_id: str,
    command_id: str,
    actor: str,
    *,
    dry_run: bool = False,
) -> CommandResult:
    snapshot, inputs, expected_hashes = _video_inputs(store, episode_id)
    rough, rough_report, rough_approval, rough_expected = _rough_gate_context(
        store,
        snapshot,
        episode_id,
    )
    expected_hashes.update(rough_expected)
    semantic = {
        "operation": "capcut-package",
        "actor": actor,
        "episode_id": episode_id,
        "rough_cut": {
            "artifact_id": rough["artifact_id"],
            "sha256": rough["sha256"],
            "report_artifact_id": rough_report["artifact_id"],
            "report_sha256": rough_report["sha256"],
            "approval_id": rough_approval["approval_id"],
            "approval_sha256": json_sha256(rough_approval),
        },
        "segments": [
            {
                "segment_id": item["segment"]["segment_id"],
                "order": item["segment"]["order"],
                "time_range": item["segment"]["time_range"],
                "target_duration_seconds": item["segment"][
                    "target_duration_seconds"
                ],
                "raw_artifact_id": item["raw"]["artifact_id"],
                "raw_sha256": item["raw"]["sha256"],
                "review_artifact_ids": [
                    artifact["artifact_id"]
                    for artifact in item["evidence"]
                    if artifact["artifact_type"] != "RAW_VIDEO"
                ],
                "video_gate_approval_id": item["approval"]["approval_id"],
                "video_gate_approval_sha256": item["approval_sha256"],
            }
            for item in inputs
        ],
    }
    events, command_artifacts = _registered_for_command(store, command_id)
    if events:
        package = command_artifacts.get("CAPCUT_PACKAGE")
        if (
            not package
            or events[0].get("actor") != actor
            or package.get("media_metadata", {}).get("command_payload")
            != semantic
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different semantic payload",
            )
        _validate_capcut_package(store, package)
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        data = {
            "artifact_id": package["artifact_id"],
            "package_root": package["media_metadata"]["package_root"],
        }
        if dry_run:
            data.update(
                {
                    "dry_run": True,
                    "planned_events": [
                        event["event_type"] for event in events
                    ],
                }
            )
        return CommandResult(
            "built deterministic CapCut handoff",
            data,
        )
    fingerprint = json_sha256(semantic)
    same = next(
        (
            item
            for item in _current(
                snapshot,
                "episode",
                episode_id,
                "CAPCUT_PACKAGE",
            )
            if item.get("media_metadata", {}).get("command_fingerprint")
            == fingerprint
        ),
        None,
    )
    if same:
        _validate_capcut_package(store, same)
        data = {
            "artifact_id": same["artifact_id"],
            "package_root": same["media_metadata"]["package_root"],
        }
        if dry_run:
            data.update({"dry_run": True, "planned_events": []})
        return CommandResult(
            "built deterministic CapCut handoff",
            data,
        )
    version = 1 + max(
        (
            int(item["version"])
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "episode"
            and item.get("owner_id") == episode_id
            and item.get("artifact_type") == "CAPCUT_PACKAGE"
        ),
        default=0,
    )
    stage_root = _operation_stage(
        store,
        "capcut",
        command_id,
        dry_run,
    )
    stage = stage_root / f"package.v{version:02d}"
    if stage.exists():
        for child in stage.iterdir():
            if child.is_file():
                child.unlink()
            else:
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "CapCut staging contains an undeclared directory",
                    {"path": str(child)},
                )
    else:
        stage.mkdir(parents=True)
    declared_sources: dict[str, dict[str, Any]] = {}
    for item in inputs:
        segment, raw = item["segment"], item["raw"]
        name = f"{segment['segment_id']}{Path(raw['relative_path']).suffix}"
        destination = stage / name
        _copy_locked(
            store.root / raw["relative_path"],
            destination,
            raw["sha256"],
        )
        declared_sources[name] = {
            "sha256": raw["sha256"],
            "byte_size": destination.stat().st_size,
            "source_artifact_id": raw["artifact_id"],
        }
    rough_name = "rough_cut_reference.mp4"
    _copy_locked(
        store.root / rough["relative_path"],
        stage / rough_name,
        rough["sha256"],
    )
    declared_sources[rough_name] = {
        "sha256": rough["sha256"],
        "byte_size": (stage / rough_name).stat().st_size,
        "source_artifact_id": rough["artifact_id"],
    }
    order_data = [
        {
            "segment_id": item["segment"]["segment_id"],
            "order": item["segment"]["order"],
            "time_range": item["segment"]["time_range"],
            "target_duration_seconds": item["segment"][
                "target_duration_seconds"
            ],
            "probed_duration_seconds": item["raw"]
            .get("media_metadata", {})
            .get("probe", {})
            .get("duration_seconds"),
        }
        for item in inputs
    ]
    (stage / "segment_order.json").write_text(
        json.dumps(
            order_data,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    for name, text in CAPCUT_REQUIRED_TEXT.items():
        (stage / name).write_text(text, encoding="utf-8")
    base_allowlist = {
        path.name: {
            "sha256": file_sha256(path),
            "byte_size": path.stat().st_size,
            **(
                {
                    "source_artifact_id": declared_sources[path.name][
                        "source_artifact_id"
                    ]
                }
                if path.name in declared_sources
                else {}
            ),
        }
        for path in sorted(stage.iterdir())
        if path.is_file()
    }
    (stage / "locked_hashes.json").write_text(
        json.dumps(
            {"files": base_allowlist},
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest_files = {
        path.name: {
            "sha256": file_sha256(path),
            "byte_size": path.stat().st_size,
        }
        for path in sorted(stage.iterdir())
        if path.is_file()
    }
    manifest_data = {
        "version": version,
        "command_payload": semantic,
        "files": manifest_files,
        "aggregate_sha256": json_sha256({"files": manifest_files}),
    }
    manifest_path = stage / "package_manifest.json"
    manifest_path.write_text(
        json.dumps(
            manifest_data,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    actual_names = {
        path.relative_to(stage).as_posix()
        for path in stage.rglob("*")
        if path.is_file()
    }
    allowed_names = set(manifest_files) | {"package_manifest.json"}
    if actual_names != allowed_names:
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            "CapCut package contains undeclared files",
            {"extra": sorted(actual_names - allowed_names)},
        )
    if any(
        path.suffix.lower() == ".srt"
        for path in stage.rglob("*")
        if path.is_file()
    ):
        raise CommandFailure(
            "INVALID_INPUT",
            "CapCut package must not contain SRT files",
        )
    relative_root = f"episodes/{episode_id}/09_capcut/package.v{version:02d}"
    created_at = _stable_time(store, command_id, "capcut-package")
    package_id = _uuid(
        store,
        command_id,
        "artifact-capcut-package",
        episode_id,
        version,
    )
    input_artifacts = [
        rough,
        rough_report,
        *(
            artifact
            for item in inputs
            for artifact in item["evidence"]
        ),
    ]
    package = record_to_dict(
        ArtifactRecord(
            package_id,
            "CAPCUT_PACKAGE",
            "episode",
            episode_id,
            version,
            f"{relative_root}/package_manifest.json",
            file_sha256(manifest_path),
            manifest_path.stat().st_size,
            {
                "package_root": relative_root,
                "command_payload": semantic,
                "command_fingerprint": fingerprint,
                "payload_manifest": manifest_files,
                "payload_aggregate_sha256": manifest_data[
                    "aggregate_sha256"
                ],
            },
            None,
            tuple(item["sha256"] for item in input_artifacts),
            "VALIDATED",
            created_at,
            tuple(item["artifact_id"] for item in input_artifacts),
        )
    )
    file_artifacts: list[dict[str, Any]] = []
    for path in sorted(
        (path for path in stage.iterdir() if path.is_file()),
        key=lambda item: item.name,
    ):
        relative_path = f"{relative_root}/{path.name}"
        file_artifacts.append(
            record_to_dict(
                ArtifactRecord(
                    _uuid(
                        store,
                        command_id,
                        f"artifact-capcut-file-{path.name}",
                        episode_id,
                        version,
                    ),
                    "CAPCUT_PACKAGE_FILE",
                    "episode",
                    episode_id,
                    version,
                    relative_path,
                    file_sha256(path),
                    path.stat().st_size,
                    {
                        "package_artifact_id": package_id,
                        "package_version": version,
                        "filename": path.name,
                    },
                    None,
                    tuple(item["sha256"] for item in input_artifacts),
                    "VALIDATED",
                    created_at,
                    tuple(item["artifact_id"] for item in input_artifacts),
                )
            )
        )
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "episode"
        and item.get("owner_id") == episode_id
        and item.get("artifact_type")
        in {"CAPCUT_PACKAGE", "CAPCUT_PACKAGE_FILE"}
        and item.get("status") in CURRENT_STATUSES
    ]
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            package["artifact_id"],
            {"artifact": package},
        ),
        *(
            EventDraft(
                "ARTIFACT_REGISTERED",
                "artifact",
                item["artifact_id"],
                {"artifact": item},
            )
            for item in file_artifacts
        ),
    )
    files = tuple(
        PreparedFile(
            path,
            f"{relative_root}/{path.relative_to(stage).as_posix()}",
        )
        for path in stage.iterdir()
        if path.is_file()
    )
    if dry_run:
        shutil.rmtree(stage_root, ignore_errors=True)
        return CommandResult(
            "validated CapCut handoff dry run",
            {
                "artifact_id": package_id,
                "package_root": relative_root,
                "dry_run": True,
                "planned_events": [draft.event_type for draft in drafts],
            },
        )
    store.commit(
        command_id,
        actor,
        drafts,
        files,
        expected_hashes=expected_hashes,
    )
    return CommandResult(
        "built deterministic CapCut handoff",
        {"artifact_id": package_id, "package_root": relative_root},
    )
