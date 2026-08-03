from __future__ import annotations

import json
import uuid
from pathlib import Path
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
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import utc_now


def recommend_panel_count(beat_count: int) -> int:
    for allowed in (1, 2, 3, 4, 6, 9):
        if beat_count <= allowed:
            return allowed
    raise CommandFailure(
        "INVALID_INPUT", "More than nine beats must be split into multiple segments"
    )


def _fail(code: str, message: str, **data: Any) -> None:
    raise CommandFailure(code, message, data or None)


def _approved_asset_ids(project: dict[str, Any]) -> set[str]:
    values = project.get(
        "approved_visual_assets", project.get("approved_asset_ids", ())
    )
    if isinstance(values, dict):
        return set(values)
    return set(values)


def _nonempty_string_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(item, str) and item.strip() for item in value)
    )


def _structured_audio_intent(audio: dict[str, Any]) -> bool:
    vocalizations = audio.get("allowed_character_vocalizations")
    return (
        _nonempty_string_list(audio.get("environment_sound"))
        and _nonempty_string_list(audio.get("action_sound"))
        and isinstance(vocalizations, dict)
        and bool(vocalizations)
        and all(
            isinstance(character, str)
            and character.strip()
            and _nonempty_string_list(lines)
            for character, lines in vocalizations.items()
        )
        and isinstance(audio.get("prohibited_sound"), list)
        and all(
            isinstance(item, str) and item.strip()
            for item in audio["prohibited_sound"]
        )
        and audio.get("generated_background_music") is False
        and audio.get("subtitles") is False
        and audio.get("narration") is False
    )


def validate_audio_intent(
    value: Any,
    *,
    allow_safe_legacy_mode_inference: bool = False,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("INVALID_AUDIO_INTENT", "audio_intent must be an object")
    audio = dict(value)
    mode = audio.get("mode")
    if mode is None and allow_safe_legacy_mode_inference:
        if not _structured_audio_intent(audio):
            _fail(
                "INVALID_AUDIO_INTENT",
                "legacy audio_intent can infer native mode only from a complete "
                "no-music, no-subtitles structured contract",
            )
        audio["mode"] = "native_audio_video"
        return audio
    if mode != "native_audio_video":
        _fail(
            "INVALID_AUDIO_INTENT",
            "audio_intent mode must be native_audio_video",
        )
    flat_fields = ("dialogue", "environment", "sfx", "music")
    if all(
        isinstance(audio.get(field), str) and audio[field].strip()
        for field in flat_fields
    ):
        return audio
    if _structured_audio_intent(audio):
        return audio
    _fail(
        "INVALID_AUDIO_INTENT",
        "audio_intent must provide either dialogue/environment/sfx/music "
        "strings or a complete structured no-music, no-subtitles contract",
    )


def validate_segment_plan(data: dict, project: dict) -> tuple[SegmentManifest, ...]:
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("episode_id"), str)
        or not data["episode_id"].strip()
    ):
        _fail("INVALID_INPUT", "segments.json requires episode_id")
    rows = data.get("segments")
    if not isinstance(rows, list) or not rows:
        _fail("INVALID_INPUT", "segments.json requires ordered segments")
    allowed_durations = {
        float(v) for v in project.get("seedance_allowed_durations_seconds", ())
    }
    approved = _approved_asset_ids(project)
    results: list[SegmentManifest] = []
    seen_ids: set[str] = set()
    seen_orders: set[int] = set()
    previous_exit: str | None = None
    required = (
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
    )
    for position, row in enumerate(rows, 1):
        if not isinstance(row, dict) or any(key not in row for key in required):
            _fail("INVALID_INPUT", "segment is missing required fields", index=position)
        segment_id = row["segment_id"]
        order = row["order"]
        if (
            not isinstance(segment_id, str)
            or not segment_id.strip()
            or segment_id in seen_ids
        ):
            _fail("INVALID_INPUT", "segment_id must be unique", segment_id=segment_id)
        if (
            not isinstance(order, int)
            or order < 1
            or order in seen_orders
            or order != position
        ):
            _fail(
                "INVALID_SEGMENT_ORDER",
                "segment orders must be unique and gap-free",
                order=order,
            )
        duration = row["target_duration_seconds"]
        if (
            not isinstance(duration, (int, float))
            or isinstance(duration, bool)
            or duration <= 0
            or duration > 15
            or float(duration) not in allowed_durations
        ):
            _fail(
                "INVALID_SEGMENT_DURATION",
                "segment duration must be permitted and at most 15 seconds",
                duration=duration,
            )
        count = row["panel_count"]
        if count not in {1, 2, 3, 4, 6, 9}:
            _fail(
                "INVALID_PANEL_COUNT",
                "panel_count must be one of 1, 2, 3, 4, 6, 9",
                panel_count=count,
            )
        beats = row["story_beats"]
        if (
            not isinstance(beats, list)
            or len(beats) != count
            or any(not isinstance(beat, str) or not beat.strip() for beat in beats)
        ):
            _fail(
                "INVALID_BEAT_COUNT",
                "story_beats must exactly match panel_count",
                segment_id=segment_id,
            )
        audio_intent = validate_audio_intent(row["audio_intent"])
        asset_ids: list[str] = []
        for key in ("character_asset_ids", "location_asset_ids", "prop_asset_ids"):
            values = row[key]
            if not isinstance(values, list) or any(
                not isinstance(value, str) or not value for value in values
            ):
                _fail("INVALID_INPUT", f"{key} must be a list of asset ids")
            asset_ids.extend(values)
        if not set(asset_ids).issubset(approved):
            _fail(
                "UNAPPROVED_VISUAL_ASSET",
                "segment references an unknown or unapproved canonical asset",
                unknown=sorted(set(asset_ids) - approved),
            )
        if previous_exit is not None and row["entry_state"] != previous_exit:
            _fail(
                "CONTINUITY_MISMATCH",
                "adjacent exit_state and entry_state must match",
                segment_id=segment_id,
            )
        now = utc_now()
        manifest = SegmentManifest(
            segment_id,
            data["episode_id"],
            order,
            f"{order}",
            float(duration),
            count,
            tuple(beats),
            row["dialogue_intent"],
            audio_intent,
            row["visual_continuity"],
            row["entry_state"],
            row["exit_state"],
            None,
            None,
            None,
            None,
            "PLANNED",
        )
        value = record_to_dict(manifest)
        value.update(
            {
                "character_asset_ids": row["character_asset_ids"],
                "location_asset_ids": row["location_asset_ids"],
                "prop_asset_ids": row["prop_asset_ids"],
                "created_at": now,
                "updated_at": now,
            }
        )
        results.append(manifest)
        seen_ids.add(segment_id)
        seen_orders.add(order)
        previous_exit = row["exit_state"]
    return tuple(results)


def _snapshot_project(snapshot: dict[str, Any], episode_id: str) -> dict[str, Any]:
    project = dict(snapshot.get("project") or {})
    approved: set[str] = set()
    root = Path(snapshot.get("_root", "")).resolve()
    for approval in snapshot["approvals"].values():
        if not (
            approval.get("gate_type") == "VISUAL_GATE"
            and approval.get("scope_type") == "episode"
            and approval.get("scope_id") == episode_id
            and approval.get("status") == "APPROVED"
        ):
            continue
        artifact_ids = approval.get("reviewed_artifact_ids")
        hashes = approval.get("reviewed_artifact_hashes")
        if (
            not isinstance(artifact_ids, list)
            or not isinstance(hashes, list)
            or len(artifact_ids) != len(hashes)
        ):
            continue
        artifacts = [
            snapshot["artifacts"].get(artifact_id)
            for artifact_id in artifact_ids
        ]
        if (
            any(artifact is None for artifact in artifacts)
            or [artifact["sha256"] for artifact in artifacts] != hashes
        ):
            continue
        catalogs = [
            artifact
            for artifact in artifacts
            if artifact["artifact_type"] == "VISUAL_CATALOG"
        ]
        assets = {
            artifact["artifact_id"]: artifact
            for artifact in artifacts
            if artifact["artifact_type"] == "VISUAL_ASSET"
        }
        if len(catalogs) != 1:
            continue
        try:
            catalog = json.loads(
                (root / catalogs[0]["relative_path"]).read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            continue
        entries = catalog.get("assets") if isinstance(catalog, dict) else None
        if not isinstance(entries, list) or len(entries) != len(assets):
            continue
        resolved: set[str] = set()
        matched_ids: set[str] = set()
        valid = True
        for item in entries:
            artifact = (
                assets.get(item.get("artifact_id"))
                if isinstance(item, dict)
                else None
            )
            path = (
                root / artifact["relative_path"]
                if artifact is not None
                else root
            )
            if (
                artifact is None
                or item.get("canonical_file") != artifact["relative_path"]
                or item.get("sha256") != artifact["sha256"]
                or item.get("asset_id")
                != artifact.get("media_metadata", {}).get("asset_id")
                or not path.is_file()
                or file_sha256(path) != artifact["sha256"]
            ):
                valid = False
                break
            resolved.add(item["asset_id"])
            matched_ids.add(artifact["artifact_id"])
        if valid and matched_ids == set(assets):
            approved.update(resolved)
    project["approved_visual_assets"] = approved
    return project


def register_segment_plan(
    store: ProjectStore,
    source: str | Path,
    episode_id: str,
    command_id: str,
    actor: str,
) -> CommandResult:
    source_path = Path(source).resolve()
    if not source_path.is_file():
        _fail("ARTIFACT_MISSING", "segment plan source is missing", path=str(source))
    try:
        data = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommandFailure(
            "INVALID_INPUT", "segments.json must be valid JSON"
        ) from exc
    snapshot = store.snapshot()
    if episode_id not in snapshot["episodes"] or data.get("episode_id") != episode_id:
        _fail("INVALID_INPUT", "segment plan episode does not match project")
    project = _snapshot_project({**snapshot, "_root": str(store.root)}, episode_id)
    if not project["approved_visual_assets"]:
        _fail(
            "GATE_NOT_PASSED",
            "a hash-bound approved visual catalog is required before segment registration",
        )
    manifests = validate_segment_plan(data, project)
    for manifest in manifests:
        current = snapshot["segments"].get(manifest.segment_id)
        if current and current.get("episode_id") != episode_id:
            _fail(
                "CONFLICT",
                "segment_id is already owned by another episode",
                segment_id=manifest.segment_id,
            )
    existing = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing:
        plan = next(
            (
                event.get("payload", {}).get("artifact")
                for event in existing
                if event.get("event_type") == "ARTIFACT_REGISTERED"
            ),
            None,
        )
        if (
            not plan
            or existing[0].get("actor") != actor
            or plan.get("sha256") != file_sha256(source_path)
        ):
            _fail("CONFLICT", "command_id is already used with a different payload")
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "registered validated segment plan",
            {
                "artifact_id": plan["artifact_id"],
                "segment_ids": [item.segment_id for item in manifests],
            },
        )
    version = 1 + max(
        (
            int(a["version"])
            for a in snapshot["artifacts"].values()
            if a.get("owner_id") == episode_id
            and a.get("artifact_type") == "SEGMENT_PLAN"
        ),
        default=0,
    )
    relative = f"episodes/{episode_id}/02_segments/segments.v{version:02d}.json"
    now = utc_now()
    artifact = record_to_dict(
        ArtifactRecord(
            f"artifact-{uuid.uuid4().hex}",
            "SEGMENT_PLAN",
            "episode",
            episode_id,
            version,
            relative,
            file_sha256(source_path),
            source_path.stat().st_size,
            {},
            None,
            (),
            "VALIDATED",
            now,
        )
    )
    records = []
    for manifest, raw in zip(manifests, data["segments"]):
        value = record_to_dict(manifest)
        value.update(
            {
                key: raw[key]
                for key in (
                    "character_asset_ids",
                    "location_asset_ids",
                    "prop_asset_ids",
                )
            }
        )
        records.append(
            EventDraft(
                "SEGMENT_REGISTERED", "segment", manifest.segment_id, {"segment": value}
            )
        )
    episode = {
        "episode_id": episode_id,
        "segment_order": [item.segment_id for item in manifests],
        "updated_at": now,
    }
    drafts = (
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            artifact["artifact_id"],
            {"artifact": artifact},
        ),
        *records,
        EventDraft(
            "EPISODE_CONFIGURED",
            "episode",
            episode_id,
            {"episode": episode, "episode_id": episode_id},
        ),
    )
    store.commit(command_id, actor, drafts, (PreparedFile(source_path, relative),))
    return CommandResult(
        "registered validated segment plan",
        {
            "artifact_id": artifact["artifact_id"],
            "segment_ids": episode["segment_order"],
        },
    )
