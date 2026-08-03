from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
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
from ai_manga_workflow.kernel.path_safety import (
    validate_seedance_manifest_members,
)
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.seedance import precheck_seedance_package


CURRENT_STATUSES = {"VALIDATED", "APPROVED", "DRAFT"}
VIDEO_EVIDENCE_TYPES = {
    "RAW_VIDEO",
    "VIDEO_REVIEW",
    "VIDEO_REVIEW_FIRST_FRAME",
    "VIDEO_REVIEW_LAST_FRAME",
    "VIDEO_REVIEW_NOTES",
}


@dataclass(frozen=True, slots=True)
class MediaProbe:
    duration_seconds: float
    width: int
    height: int
    frame_rate: str
    video_codec: str
    audio_codec: str
    audio_sample_rate: int
    has_video: bool
    has_audio: bool
    container_format: str


def _failure(code: str, message: str, path: Path, **context: Any) -> CommandFailure:
    return CommandFailure(code, message, {"path": str(path), **context})


def probe_media(path: Path, ffprobe_bin: str = "ffprobe") -> MediaProbe:
    if not path.is_file() or path.stat().st_size <= 0:
        raise _failure("MEDIA_PROBE_FAILED", "media source is missing or empty", path)
    try:
        result = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "ffprobe could not inspect media",
            path,
            executable=ffprobe_bin,
        ) from exc
    if result.returncode != 0:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "ffprobe could not inspect media",
            path,
            executable=ffprobe_bin,
            stderr=result.stderr,
        )
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "ffprobe returned invalid JSON",
            path,
            stderr=result.stderr,
        ) from exc
    streams = data.get("streams") if isinstance(data, dict) else None
    if not isinstance(streams, list):
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "ffprobe response has no streams",
            path,
        )
    videos = [
        item
        for item in streams
        if isinstance(item, dict) and item.get("codec_type") == "video"
    ]
    audios = [
        item
        for item in streams
        if isinstance(item, dict) and item.get("codec_type") == "audio"
    ]
    if len(videos) > 1 or len(audios) > 1:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "media must contain at most one supported video and audio stream",
            path,
        )
    video = videos[0] if videos else {}
    audio = audios[0] if audios else {}
    try:
        duration = float(data.get("format", {}).get("duration"))
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
        sample_rate = int(audio.get("sample_rate") or 0)
    except (TypeError, ValueError) as exc:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "media metadata contains invalid numeric fields",
            path,
        ) from exc
    video_codec = str(video.get("codec_name") or "")
    audio_codec = str(audio.get("codec_name") or "")
    frame_rate = str(video.get("r_frame_rate") or "")
    container_format = str(data.get("format", {}).get("format_name") or "")
    if not math.isfinite(duration) or duration <= 0:
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "media duration must be finite and positive",
            path,
        )
    if videos and (
        width <= 0
        or height <= 0
        or not video_codec
        or not frame_rate
        or frame_rate in {"0/0", "0"}
    ):
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "video stream metadata is not usable",
            path,
        )
    if audios and (sample_rate <= 0 or not audio_codec):
        raise _failure(
            "MEDIA_PROBE_FAILED",
            "audio stream metadata is not usable",
            path,
        )
    return MediaProbe(
        duration,
        width,
        height,
        frame_rate,
        video_codec,
        audio_codec,
        sample_rate,
        bool(videos),
        bool(audios),
        container_format,
    )


def _current(
    snapshot: dict[str, Any],
    segment_id: str,
    artifact_type: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "segment"
        and item.get("owner_id") == segment_id
        and item.get("artifact_type") == artifact_type
        and item.get("status") in CURRENT_STATUSES
    ]


def _uuid(
    store: ProjectStore,
    command_id: str,
    kind: str,
    owner_id: str,
    version: int,
) -> str:
    return f"{kind}-" + uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|task4|{command_id}|{kind}|{owner_id}|{version}",
    ).hex


def _stable_time(store: ProjectStore, command_id: str, operation: str) -> str:
    value = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|task4|{operation}|{command_id}|time",
    ).int
    instant = datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(
        seconds=value % (30 * 365 * 24 * 60 * 60)
    )
    return instant.isoformat(timespec="seconds")


def _safe_stage(store: ProjectStore, category: str, command_id: str) -> Path:
    token = json_sha256({"category": category, "command_id": command_id})
    root = (store.root / "staging" / category / token).resolve()
    expected = (store.root / "staging" / category).resolve()
    if not root.is_relative_to(expected):
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            "derived staging path leaves its category root",
        )
    root.mkdir(parents=True, exist_ok=True)
    return root


def _extract_frame(
    source: Path,
    output: Path,
    seconds: float,
    ffmpeg_bin: str,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    argv = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{max(seconds, 0):.3f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        str(output),
    ]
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
            "FFmpeg could not launch for review-frame extraction",
            {"argv": argv},
        ) from exc
    if (
        result.returncode != 0
        or not output.is_file()
        or output.stat().st_size <= 0
    ):
        raise CommandFailure(
            "FFMPEG_FAILED",
            "FFmpeg could not extract review frame",
            {
                "argv": argv,
                "returncode": result.returncode,
                "stderr": result.stderr,
            },
        )


def _task_context(
    store: ProjectStore,
    snapshot: dict[str, Any],
    segment_id: str,
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    tasks = _current(snapshot, segment_id, "SEEDANCE_TASK")
    if len(tasks) != 1 or not precheck_seedance_package(store, segment_id).ok:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "a single current prechecked Seedance task is required",
        )
    task = tasks[0]
    metadata = task.get("media_metadata", {})
    manifest = metadata.get("formal_package_manifest")
    package_root = metadata.get("package_root")
    if (
        not isinstance(manifest, dict)
        or not isinstance(manifest.get("files"), dict)
        or not isinstance(package_root, str)
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task omits its formal package manifest",
        )
    root = (store.root / package_root).resolve()
    manifest_files = manifest["files"]
    try:
        manifest_members = validate_seedance_manifest_members(
            list(manifest_files)
        )
    except ValueError as exc:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task package manifest is unsafe",
        ) from exc
    if len(manifest_members) != len(manifest_files):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task package manifest is unsafe",
        )
    if not root.is_relative_to(store.root) or not root.is_dir():
        raise CommandFailure("TASK_PACKET_STALE", "Seedance task package root is invalid")
    actual = {
        path.relative_to(root).as_posix(): path
        for path in root.rglob("*")
        if path.is_file()
    }
    if set(actual) != set(manifest_files):
        raise CommandFailure("TASK_PACKET_STALE", "Seedance task package files are missing or extra")
    for relative, digest in manifest_files.items():
        path = (root / relative).resolve()
        if (
            not isinstance(relative, str)
            or not isinstance(digest, str)
            or Path(relative).is_absolute()
            or any(part in {"", ".", ".."} for part in Path(relative).parts)
            or not path.is_relative_to(root)
            or actual.get(relative) != path
            or file_sha256(path) != digest
        ):
            raise CommandFailure("TASK_PACKET_STALE", "Seedance task package file hash is stale", {"path": relative})
    if metadata.get("package_aggregate_sha256") != json_sha256({"files": manifest_files}):
        raise CommandFailure("TASK_PACKET_STALE", "Seedance task package aggregate hash is stale")
    expected: dict[str, str] = {
        f"{package_root}/{name}": digest
        for name, digest in manifest["files"].items()
    }
    input_facts: list[dict[str, Any]] = []
    input_ids = task.get("input_artifact_ids")
    input_hashes = task.get("input_artifact_hashes")
    if (
        not isinstance(input_ids, list)
        or not isinstance(input_hashes, list)
        or len(input_ids) != len(input_hashes)
        or len(set(input_ids)) != len(input_ids)
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task input provenance is malformed",
        )
    for artifact_id, input_hash in zip(input_ids, input_hashes):
        artifact = snapshot["artifacts"].get(artifact_id)
        if (
            not artifact
            or artifact.get("status") not in CURRENT_STATUSES
            or artifact.get("sha256") != input_hash
        ):
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "Seedance task input artifact is no longer current",
                {"artifact_id": artifact_id},
            )
        expected[artifact["relative_path"]] = artifact["sha256"]
        input_facts.append(
            {
                "artifact_id": artifact_id,
                "artifact_type": artifact["artifact_type"],
                "sha256": artifact["sha256"],
            }
        )
    gate_id = metadata.get("storyboard_gate_approval_id")
    approval = snapshot["approvals"].get(gate_id)
    segment = snapshot["segments"].get(segment_id, {})
    approval_scope_matches = bool(
        approval
        and (
            (
                approval.get("scope_type") == "segment"
                and approval.get("scope_id") == segment_id
            )
            or (
                approval.get("scope_type") == "episode"
                and approval.get("scope_id") == segment.get("episode_id")
            )
        )
    )
    if (
        not isinstance(gate_id, str)
        or not approval
        or approval.get("gate_type") != "STORYBOARD_GATE"
        or approval.get("status") != "APPROVED"
        or not approval_scope_matches
    ):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "task-bound current storyboard approval is required",
        )
    bound_ids = metadata.get("storyboard_gate_artifact_ids")
    bound_hashes = metadata.get("storyboard_gate_artifact_hashes")
    approval_ids = approval.get("reviewed_artifact_ids")
    approval_hashes = approval.get("reviewed_artifact_hashes")
    if (
        not isinstance(bound_ids, list)
        or not isinstance(bound_hashes, list)
        or len(bound_ids) != len(bound_hashes)
        or len(set(bound_ids)) != len(bound_ids)
        or not isinstance(approval_ids, list)
        or not isinstance(approval_hashes, list)
        or len(approval_ids) != len(approval_hashes)
        or len(set(approval_ids)) != len(approval_ids)
        or not set(bound_ids).issubset(set(approval_ids))
        or not set(input_ids).issubset(set(bound_ids))
    ):
        raise CommandFailure("TASK_PACKET_STALE", "Seedance task gate provenance is stale")
    approval_hash_by_id = dict(zip(approval_ids, approval_hashes))
    if any(
        approval_hash_by_id.get(artifact_id) != digest
        for artifact_id, digest in zip(bound_ids, bound_hashes)
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task gate provenance is stale",
        )
    if any(
        snapshot["artifacts"].get(artifact_id, {}).get("sha256")
        != input_hash
        or approval_hash_by_id.get(artifact_id) != input_hash
        for artifact_id, input_hash in zip(input_ids, input_hashes)
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task gate provenance is stale",
        )
    prompt_id = metadata.get("prompt_artifact_id")
    grid_id = metadata.get("grid_artifact_id")
    if (
        not isinstance(prompt_id, str)
        or prompt_id not in input_ids
        or snapshot["artifacts"].get(prompt_id, {}).get("artifact_type")
        != "SEEDANCE_PROMPT"
        or (
            grid_id is not None
            and (
                not isinstance(grid_id, str)
                or grid_id not in input_ids
                or snapshot["artifacts"].get(grid_id, {}).get("artifact_type")
                != "STORYBOARD_GRID"
            )
        )
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "Seedance task prompt or optional grid provenance is stale",
        )
    storyboard_approvals = [{
        "approval_id": approval["approval_id"], "scope_type": approval["scope_type"], "scope_id": approval["scope_id"],
        "reviewed_artifact_ids": bound_ids,
        "reviewed_artifact_hashes": bound_hashes,
    }]
    task_fact = {
        "artifact_id": task["artifact_id"],
        "sha256": task["sha256"],
        "package_aggregate_sha256": metadata.get("package_aggregate_sha256"),
        "formal_package_manifest": manifest,
        "input_artifacts": input_facts,
        "storyboard_approvals": storyboard_approvals,
        "prompt_artifact_id": prompt_id,
        "grid_artifact_id": grid_id,
    }
    return task, expected, task_fact


def _event_log_expected(store: ProjectStore) -> dict[str, str]:
    if not store.event_path.is_file():
        return {}
    return {
        store.event_path.relative_to(store.root).as_posix(): file_sha256(
            store.event_path
        )
    }


def _open_video_repairs(
    snapshot: dict[str, Any],
    segment_id: str,
) -> list[dict[str, Any]]:
    return [
        repair
        for repair in snapshot["repairs"].values()
        if repair.get("scope_type") == "segment"
        and repair.get("scope_id") == segment_id
        and repair.get("verification_gate") == "VIDEO_GATE"
        and repair.get("status") in {"OPEN", "IN_PROGRESS", "SUBMITTED"}
    ]


def _artifact_result(
    raw: dict[str, Any],
    review: dict[str, Any],
    first: dict[str, Any],
    last: dict[str, Any],
    segment_phase: str,
) -> dict[str, Any]:
    return {
        "artifact_id": raw["artifact_id"],
        "review_artifact_id": review["artifact_id"],
        "first_frame_artifact_id": first["artifact_id"],
        "last_frame_artifact_id": last["artifact_id"],
        "segment_phase": segment_phase,
    }


def _verify_registered_artifact(
    store: ProjectStore,
    artifact: dict[str, Any],
) -> None:
    path = (store.root / artifact["relative_path"]).resolve()
    if (
        not path.is_relative_to(store.root)
        or not path.is_file()
        or path.stat().st_size != artifact["byte_size"]
        or file_sha256(path) != artifact["sha256"]
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "registered video evidence bytes changed",
            {"artifact_id": artifact.get("artifact_id")},
        )


def import_segment_video(
    store: ProjectStore,
    segment_id: str,
    source: Path,
    command_id: str,
    actor: str,
    ffprobe_bin: str = "ffprobe",
    ffmpeg_bin: str = "ffmpeg",
    *,
    dry_run: bool = False,
) -> CommandResult:
    source = Path(source)
    stage = (
        Path(tempfile.mkdtemp(prefix="ai-manga-video-dry-run-"))
        if dry_run
        else _safe_stage(store, "imports", command_id)
    )
    suffix = source.suffix.lower() or ".mp4"
    staged_raw = stage / f"source{suffix}"
    try:
        shutil.copy2(source, staged_raw)
    except OSError as exc:
        raise CommandFailure(
            "MEDIA_PROBE_FAILED",
            "media source could not be copied into safe staging",
            {"path": str(source)},
        ) from exc
    staged_hash = file_sha256(staged_raw)
    media = probe_media(staged_raw, ffprobe_bin)
    if not media.has_video:
        raise CommandFailure(
            "MEDIA_PROBE_FAILED",
            "imported media has no video stream",
        )
    if not media.has_audio:
        raise CommandFailure(
            "VIDEO_AUDIO_STREAM_MISSING",
            "imported segment video must contain an audio stream",
        )

    snapshot = store.snapshot()
    segment = snapshot["segments"].get(segment_id)
    if not segment:
        raise CommandFailure(
            "INVALID_INPUT",
            "segment does not exist",
            {"segment_id": segment_id},
        )
    task, task_hashes, task_fact = _task_context(
        store,
        snapshot,
        segment_id,
    )
    if (
        abs(
            media.duration_seconds
            - float(segment["target_duration_seconds"])
        )
        > float(snapshot["project"]["video_duration_tolerance_seconds"])
    ):
        raise CommandFailure(
            "VIDEO_DURATION_OUT_OF_TOLERANCE",
            "media duration does not match segment target",
        )
    raw_current = _current(snapshot, segment_id, "RAW_VIDEO")
    same = next(
        (item for item in raw_current if item["sha256"] == staged_hash),
        None,
    )
    repairs = _open_video_repairs(snapshot, segment_id)
    repair_facts = [
        {
            "repair_id": item["repair_id"],
            "status": item["status"],
            "rejected_raw_artifact_id": item.get(
                "rejected_raw_artifact_id"
            ),
            "rejected_raw_sha256": item.get("rejected_raw_sha256"),
            "rejected_raw_version": item.get("rejected_raw_version"),
        }
        for item in repairs
    ]
    semantic = {
        "operation": "video-import",
        "actor": actor,
        "segment_id": segment_id,
        "episode_id": segment["episode_id"],
        "source_sha256": staged_hash,
        "source_suffix": suffix,
        "ffprobe_bin": ffprobe_bin,
        "ffmpeg_bin": ffmpeg_bin,
        "target_duration_seconds": segment["target_duration_seconds"],
        "video_duration_tolerance_seconds": snapshot["project"][
            "video_duration_tolerance_seconds"
        ],
        "seedance_task": task_fact,
        "repair_facts": repair_facts,
    }
    existing_events = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing_events:
        raw = next(
            (
                event.get("payload", {}).get("artifact")
                for event in existing_events
                if event.get("payload", {})
                .get("artifact", {})
                .get("artifact_type")
                == "RAW_VIDEO"
            ),
            None,
        )
        if (
            not raw
            or existing_events[0].get("actor") != actor
            or raw.get("media_metadata", {}).get("command_payload")
            != semantic
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different semantic payload",
            )
        by_type = {
            event["payload"]["artifact"]["artifact_type"]: event["payload"][
                "artifact"
            ]
            for event in existing_events
            if isinstance(event.get("payload", {}).get("artifact"), dict)
        }
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        else:
            shutil.rmtree(stage, ignore_errors=True)
        result = _artifact_result(
            raw,
            by_type["VIDEO_REVIEW"],
            by_type["VIDEO_REVIEW_FIRST_FRAME"],
            by_type["VIDEO_REVIEW_LAST_FRAME"],
            "VIDEO_IMPORTED",
        )
        if dry_run:
            result.update(
                {
                    "dry_run": True,
                    "planned_events": [
                        event["event_type"] for event in existing_events
                    ],
                }
            )
        return CommandResult(
            "imported native-audio segment video",
            result,
        )
    if same:
        def bound_current(artifact_type: str) -> list[dict[str, Any]]:
            return [
                item
                for item in _current(snapshot, segment_id, artifact_type)
                if item.get("media_metadata", {}).get(
                    "raw_video_artifact_id"
                )
                == same["artifact_id"]
            ]

        reviews = bound_current("VIDEO_REVIEW")
        first_frames = bound_current("VIDEO_REVIEW_FIRST_FRAME")
        last_frames = bound_current("VIDEO_REVIEW_LAST_FRAME")
        notes = bound_current("VIDEO_REVIEW_NOTES")
        if (
            len(reviews) != 1
            or len(first_frames) != 1
            or len(last_frames) != 1
        ):
            raise CommandFailure(
                "ARTIFACT_MISSING",
                "current video import has incomplete review evidence",
                {"artifact_id": same["artifact_id"]},
            )
        review, first, last = (
            reviews[0],
            first_frames[0],
            last_frames[0],
        )
        if (
            review.get("media_metadata", {}).get(
                "first_frame_artifact_id"
            )
            != first["artifact_id"]
            or review.get("media_metadata", {}).get(
                "last_frame_artifact_id"
            )
            != last["artifact_id"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "current video review no longer binds its exact frames",
                {"artifact_id": review["artifact_id"]},
            )
        for artifact in (same, review, first, last, *notes):
            _verify_registered_artifact(store, artifact)
        result = _artifact_result(
            same,
            review,
            first,
            last,
            segment["current_phase"],
        )
        if dry_run:
            shutil.rmtree(stage, ignore_errors=True)
            result.update({"dry_run": True, "planned_events": []})
        return CommandResult(
            "imported native-audio segment video",
            result,
        )
    if raw_current and not repairs:
        raise CommandFailure(
            "SEGMENT_MAPPING_CONFLICT",
            "a different current segment import requires a repair",
        )
    if repairs and any(
        item.get("rejected_raw_sha256") == staged_hash for item in repairs
    ):
        raise CommandFailure(
            "SEGMENT_MAPPING_CONFLICT",
            "repair import must contain changed video bytes",
        )

    version = 1 + max(
        (
            int(item["version"])
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "segment"
            and item.get("owner_id") == segment_id
            and item.get("artifact_type") == "RAW_VIDEO"
        ),
        default=0,
    )
    created_at = _stable_time(store, command_id, "video-import")
    raw_relative = (
        f"episodes/{segment['episode_id']}/06_videos_raw/{segment_id}/"
        f"{segment_id}.v{version:02d}{suffix}"
    )
    raw_id = _uuid(store, command_id, "artifact-raw", segment_id, version)
    first_path = stage / f"{segment_id}.v{version:02d}.first.jpg"
    last_path = stage / f"{segment_id}.v{version:02d}.last.jpg"
    _extract_frame(staged_raw, first_path, 0, ffmpeg_bin)
    _extract_frame(
        staged_raw,
        last_path,
        max(media.duration_seconds - 0.05, 0),
        ffmpeg_bin,
    )
    first_hash = file_sha256(first_path)
    last_hash = file_sha256(last_path)
    first_relative = (
        f"episodes/{segment['episode_id']}/06_videos_raw/{segment_id}/"
        f"{first_path.name}"
    )
    last_relative = (
        f"episodes/{segment['episode_id']}/06_videos_raw/{segment_id}/"
        f"{last_path.name}"
    )
    first_id = _uuid(
        store,
        command_id,
        "artifact-first-frame",
        segment_id,
        version,
    )
    last_id = _uuid(
        store,
        command_id,
        "artifact-last-frame",
        segment_id,
        version,
    )
    review_id = _uuid(
        store,
        command_id,
        "artifact-video-review",
        segment_id,
        version,
    )
    review_path = stage / f"{segment_id}.v{version:02d}.video_review.json"
    review_relative = (
        f"episodes/{segment['episode_id']}/06_videos_raw/{segment_id}/"
        f"{review_path.name}"
    )
    review_data = {
        "segment_id": segment_id,
        "raw_video_artifact_id": raw_id,
        "raw_video_sha256": staged_hash,
        "media": asdict(media),
        "seedance_task_id": task["artifact_id"],
        "seedance_package_sha256": task_fact["package_aggregate_sha256"],
        "storyboard_artifact_ids": [
            item["artifact_id"]
            for item in task_fact["input_artifacts"]
            if item["artifact_type"] in {"STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_REVIEW"}
        ],
        "storyboard_approval_ids": [
            item["approval_id"]
            for item in task_fact["storyboard_approvals"]
        ],
        "first_frame": {
            "artifact_id": first_id,
            "relative_path": first_relative,
            "sha256": first_hash,
        },
        "last_frame": {
            "artifact_id": last_id,
            "relative_path": last_relative,
            "sha256": last_hash,
        },
        "issues": [],
    }
    review_path.write_text(
        json.dumps(
            review_data,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    raw = record_to_dict(
        ArtifactRecord(
            raw_id,
            "RAW_VIDEO",
            "segment",
            segment_id,
            version,
            raw_relative,
            staged_hash,
            staged_raw.stat().st_size,
            {
                "probe": asdict(media),
                "command_payload": semantic,
                "command_fingerprint": json_sha256(semantic),
            },
            None,
            (task["sha256"],),
            "VALIDATED",
            created_at,
            (task["artifact_id"],),
        )
    )
    first = record_to_dict(
        ArtifactRecord(
            first_id,
            "VIDEO_REVIEW_FIRST_FRAME",
            "segment",
            segment_id,
            version,
            first_relative,
            first_hash,
            first_path.stat().st_size,
            {"raw_video_artifact_id": raw_id, "position": "first"},
            None,
            (staged_hash,),
            "VALIDATED",
            created_at,
            (raw_id,),
        )
    )
    last = record_to_dict(
        ArtifactRecord(
            last_id,
            "VIDEO_REVIEW_LAST_FRAME",
            "segment",
            segment_id,
            version,
            last_relative,
            last_hash,
            last_path.stat().st_size,
            {"raw_video_artifact_id": raw_id, "position": "last"},
            None,
            (staged_hash,),
            "VALIDATED",
            created_at,
            (raw_id,),
        )
    )
    review = record_to_dict(
        ArtifactRecord(
            review_id,
            "VIDEO_REVIEW",
            "segment",
            segment_id,
            version,
            review_relative,
            file_sha256(review_path),
            review_path.stat().st_size,
            {
                "raw_video_artifact_id": raw_id,
                "first_frame_artifact_id": first_id,
                "last_frame_artifact_id": last_id,
                "seedance_task_artifact_id": task["artifact_id"],
            },
            None,
            (staged_hash, first_hash, last_hash, task["sha256"]),
            "VALIDATED",
            created_at,
            (raw_id, first_id, last_id, task["artifact_id"]),
        )
    )
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "segment"
        and item.get("owner_id") == segment_id
        and item.get("artifact_type") in VIDEO_EVIDENCE_TYPES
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
            raw["artifact_id"],
            {"artifact": raw},
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            first["artifact_id"],
            {"artifact": first},
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            last["artifact_id"],
            {"artifact": last},
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            review["artifact_id"],
            {"artifact": review},
        ),
        EventDraft(
            "SEGMENT_VIDEO_SET",
            "segment",
            segment_id,
            {
                "segment_id": segment_id,
                "active_raw_video_artifact_id": raw["artifact_id"],
                "current_phase": "VIDEO_IMPORTED",
            },
        ),
    )
    files = (
        PreparedFile(staged_raw, raw_relative),
        PreparedFile(first_path, first_relative),
        PreparedFile(last_path, last_relative),
        PreparedFile(review_path, review_relative),
    )
    expected_hashes = {
        **_event_log_expected(store),
        **task_hashes,
        **{
            item["relative_path"]: item["sha256"]
            for item in replaced
            if (store.root / item["relative_path"]).is_file()
        },
    }
    if dry_run:
        shutil.rmtree(stage, ignore_errors=True)
        result = _artifact_result(
            raw,
            review,
            first,
            last,
            "VIDEO_IMPORTED",
        )
        result.update(
            {
                "dry_run": True,
                "planned_events": [draft.event_type for draft in drafts],
            }
        )
        return CommandResult(
            "validated native-audio segment video import dry run",
            result,
        )
    store.commit(
        command_id,
        actor,
        drafts,
        files,
        expected_hashes=expected_hashes,
    )
    return CommandResult(
        "imported native-audio segment video",
        _artifact_result(raw, review, first, last, "VIDEO_IMPORTED"),
    )
