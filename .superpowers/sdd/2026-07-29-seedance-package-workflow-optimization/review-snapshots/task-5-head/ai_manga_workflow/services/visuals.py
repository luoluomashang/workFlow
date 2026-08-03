from __future__ import annotations

import re
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    CommandResult,
    EventDraft,
    PreparedFile,
    record_to_dict,
)
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.media import probe_media
from ai_manga_workflow.services.project import utc_now


REFERENCE_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
VIDEO_SUFFIXES = {".m4v", ".mov", ".mp4"}
ALLOWED_PHASES = {"SCRIPT_REVIEW", "VISUAL_DRAFT"}


def _scope(store: ProjectStore, episode_id: str) -> dict[str, Any]:
    snapshot = store.snapshot()
    episode = snapshot["episodes"].get(episode_id)
    if episode is None:
        raise CommandFailure(
            "INVALID_INPUT",
            "episode does not exist",
            {"episode_id": episode_id},
        )
    if episode.get("current_phase") not in ALLOWED_PHASES:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "visual references can only be imported before VISUAL_GATE",
            {
                "episode_id": episode_id,
                "current_phase": episode.get("current_phase"),
            },
        )
    return snapshot


def _image_metadata(source: Path) -> dict[str, Any]:
    payload = source.read_bytes()
    suffix = source.suffix.lower()
    width = height = 0
    image_format = ""
    if suffix == ".png" and payload.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(payload) >= 24 and payload[12:16] == b"IHDR":
            width = int.from_bytes(payload[16:20], "big")
            height = int.from_bytes(payload[20:24], "big")
            image_format = "png"
    elif suffix in {".jpg", ".jpeg"} and payload.startswith(b"\xff\xd8\xff"):
        position = 2
        start_of_frame = {
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        }
        while position + 4 <= len(payload):
            if payload[position] != 0xFF:
                position += 1
                continue
            marker = payload[position + 1]
            position += 2
            if marker in {0x01, *range(0xD0, 0xD9)}:
                continue
            if position + 2 > len(payload):
                break
            segment_length = int.from_bytes(
                payload[position : position + 2], "big"
            )
            if segment_length < 2 or position + segment_length > len(payload):
                break
            if marker in start_of_frame and segment_length >= 7:
                height = int.from_bytes(
                    payload[position + 3 : position + 5], "big"
                )
                width = int.from_bytes(
                    payload[position + 5 : position + 7], "big"
                )
                image_format = "jpeg"
                break
            position += segment_length
    if width <= 0 or height <= 0 or not image_format:
        raise CommandFailure(
            "MEDIA_PROBE_FAILED",
            "visual reference is not a valid supported image",
            {"path": str(source)},
        )
    return {
        "media_kind": "image",
        "image_format": image_format,
        "width": width,
        "height": height,
    }


def _reference_metadata(
    source: Path,
    reference_id: str,
    reference_kind: str,
    ffprobe_bin: str,
) -> dict[str, Any]:
    if not source.is_file() or source.stat().st_size <= 0:
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "visual reference source is missing or empty",
            {"path": str(source)},
        )
    suffix = source.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        media = _image_metadata(source)
    elif suffix in VIDEO_SUFFIXES:
        probe = probe_media(source, ffprobe_bin)
        if not probe.has_video:
            raise CommandFailure(
                "MEDIA_PROBE_FAILED",
                "visual reference video has no video stream",
                {"path": str(source)},
            )
        media = {"media_kind": "video", "probe": asdict(probe)}
    else:
        raise CommandFailure(
            "INVALID_INPUT",
            "visual reference must be JPEG, PNG, MP4, MOV, or M4V",
            {"path": str(source), "suffix": suffix},
        )
    return {
        "reference_id": reference_id,
        "reference_kind": reference_kind,
        "source_name": source.name,
        **media,
    }


def _version(snapshot: dict[str, Any], episode_id: str) -> int:
    return (
        max(
            (
                int(item.get("version", 0))
                for item in snapshot["artifacts"].values()
                if item.get("owner_type") == "episode"
                and item.get("owner_id") == episode_id
                and item.get("artifact_type") == "VISUAL_REFERENCE"
            ),
            default=0,
        )
        + 1
    )


def _relative_path(
    episode_id: str,
    reference_id: str,
    version: int,
    suffix: str,
) -> str:
    return (
        f"episodes/{episode_id}/03_visual_assets/references/"
        f"{reference_id}.v{version:02d}{suffix.lower()}"
    )


def _registered_artifact(
    events: list[dict[str, Any]],
) -> dict[str, Any] | None:
    registered = [
        event.get("payload", {}).get("artifact")
        for event in events
        if event.get("event_type") == "ARTIFACT_REGISTERED"
    ]
    return registered[0] if len(registered) == 1 else None


def import_visual_reference(
    store: ProjectStore,
    episode_id: str,
    reference_id: str,
    reference_kind: str,
    source: str | Path,
    command_id: str,
    actor: str,
    ffprobe_bin: str = "ffprobe",
    *,
    dry_run: bool = False,
) -> CommandResult:
    if REFERENCE_ID_PATTERN.fullmatch(reference_id) is None:
        raise CommandFailure(
            "INVALID_INPUT",
            "reference_id must use lowercase letters, digits, hyphen, or underscore",
        )
    if reference_kind not in {"character", "style"}:
        raise CommandFailure(
            "INVALID_INPUT",
            "reference_kind must be character or style",
        )
    source = Path(source)
    metadata = _reference_metadata(
        source, reference_id, reference_kind, ffprobe_bin
    )
    source_hash = file_sha256(source)

    existing = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing:
        artifact = _registered_artifact(existing)
        if (
            artifact is None
            or existing[0].get("actor") != actor
            or artifact.get("artifact_type") != "VISUAL_REFERENCE"
            or artifact.get("owner_type") != "episode"
            or artifact.get("owner_id") != episode_id
            or artifact.get("sha256") != source_hash
            or artifact.get("media_metadata", {}).get("reference_id")
            != reference_id
            or artifact.get("media_metadata", {}).get("reference_kind")
            != reference_kind
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different visual reference",
            )
        if dry_run:
            raise CommandFailure(
                "CONFLICT",
                "dry-run command_id is already committed",
            )
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "imported local visual reference",
            {"artifact_id": artifact["artifact_id"], "artifact": artifact},
        )

    snapshot = _scope(store, episode_id)
    version = _version(snapshot, episode_id)
    relative_path = _relative_path(
        episode_id, reference_id, version, source.suffix
    )
    if dry_run:
        return CommandResult(
            "visual reference import dry run",
            {
                "dry_run": True,
                "planned_artifact": {
                    "artifact_type": "VISUAL_REFERENCE",
                    "owner_type": "episode",
                    "owner_id": episode_id,
                    "version": version,
                    "relative_path": relative_path,
                    "sha256": source_hash,
                    "byte_size": source.stat().st_size,
                    "media_metadata": metadata,
                },
            },
        )

    pending = store.pending_transaction(command_id)
    if pending is not None:
        artifact = _registered_artifact(pending.get("drafts", []))
        files = pending.get("files", [])
        if (
            pending.get("actor") != actor
            or artifact is None
            or len(files) != 1
            or artifact.get("artifact_type") != "VISUAL_REFERENCE"
            or artifact.get("owner_type") != "episode"
            or artifact.get("owner_id") != episode_id
            or artifact.get("sha256") != source_hash
            or artifact.get("media_metadata", {}).get("reference_id")
            != reference_id
            or artifact.get("media_metadata", {}).get("reference_kind")
            != reference_kind
        ):
            raise CommandFailure(
                "CONFLICT",
                "pending command does not match visual reference input",
            )
        file_spec = files[0]
        staged = (store.root / file_spec["source"]).resolve()
        staging_root = (store.root / "staging" / "service-inputs").resolve()
        if (
            not staged.is_relative_to(staging_root)
            or not staged.is_file()
            or file_sha256(staged) != source_hash
        ):
            raise CommandFailure(
                "CONFLICT",
                "pending visual reference source is invalid",
            )
        drafts = tuple(
            EventDraft(
                draft["event_type"],
                draft["aggregate_type"],
                draft["aggregate_id"],
                draft["payload"],
            )
            for draft in pending["drafts"]
        )
        store.recover_pending_transaction(
            command_id,
            actor,
            drafts,
            (PreparedFile(staged, file_spec["destination"]),),
            expected_hashes={},
        )
        return CommandResult(
            "imported local visual reference",
            {"artifact_id": artifact["artifact_id"], "artifact": artifact},
        )

    staged = (
        store.root
        / "staging"
        / "service-inputs"
        / f"visual-reference-{uuid.uuid4().hex}{source.suffix.lower()}"
    )
    staged.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, staged)
    artifact = record_to_dict(
        ArtifactRecord(
            artifact_id=f"artifact-{uuid.uuid4().hex}",
            artifact_type="VISUAL_REFERENCE",
            owner_type="episode",
            owner_id=episode_id,
            version=version,
            relative_path=relative_path,
            sha256=file_sha256(staged),
            byte_size=staged.stat().st_size,
            media_metadata=metadata,
            producer_run_id=None,
            input_artifact_hashes=(),
            status="VALIDATED",
            created_at=utc_now(),
        )
    )
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("artifact_type") == "VISUAL_REFERENCE"
        and item.get("owner_type") == "episode"
        and item.get("owner_id") == episode_id
        and item.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
        and item.get("media_metadata", {}).get("reference_id")
        == reference_id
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
            artifact["artifact_id"],
            {"artifact": artifact},
        ),
    )
    store.commit(
        command_id,
        actor,
        drafts,
        (PreparedFile(staged, relative_path),),
    )
    return CommandResult(
        "imported local visual reference",
        {"artifact_id": artifact["artifact_id"], "artifact": artifact},
    )
