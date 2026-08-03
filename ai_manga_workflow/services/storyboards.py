from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import SegmentManifest
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.temporal_density import validate_storyboard_temporal_plan


PANEL_FIELDS = (
    "panel_id", "sequence_index", "story_beat", "composition",
    "character_positions", "action", "expression", "camera_intent",
    "continuity_state", "visual_asset_hashes", "image_path",
    "temporal_plan",
)
STORYBOARD_FIELDS = ("segment_id", "panels")
REGISTERED_PANEL_FIELDS = ("image_artifact_id", "image_sha256")


def validate_storyboard(
    data: dict,
    segment: SegmentManifest,
    approved_asset_hashes: set[str],
    *,
    root: str | Path,
    registered: bool = False,
) -> None:
    if not isinstance(data, dict):
        raise CommandFailure("INVALID_INPUT", "storyboard.json must be an object")
    if set(data) != set(STORYBOARD_FIELDS):
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard.json must contain exactly segment_id and panels",
        )
    if data.get("segment_id") != segment.segment_id:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard must bind the prepared segment",
        )
    if not isinstance(data.get("panels"), list):
        raise CommandFailure("INVALID_INPUT", "storyboard.json requires panels")
    panels = data["panels"]
    if len(panels) != segment.panel_count:
        raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "storyboard must have exactly one panel for each segment beat")
    storyboard_root = Path(root).resolve()
    allowed_panel_fields = set(PANEL_FIELDS)
    if registered:
        allowed_panel_fields.update(REGISTERED_PANEL_FIELDS)
    panel_ids: set[str] = set()
    image_paths: set[str] = set()
    for expected, panel in enumerate(panels, 1):
        if not isinstance(panel, dict) or set(panel) != allowed_panel_fields:
            raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "panels are sequential beats and may not be candidates")
        panel_id = panel["panel_id"]
        expected_path = f"panels/panel_{expected:03d}.png"
        if (
            panel.get("sequence_index") != expected
            or not isinstance(panel_id, str) or not panel_id.strip()
            or panel_id in panel_ids
            or not isinstance(panel.get("image_path"), str)
            or (not registered and panel.get("image_path") != expected_path)
            or panel["image_path"] in image_paths
        ):
            raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "each unique panel id must map to its exact ordered panel_NNN.png")
        if panel["story_beat"] != segment.story_beats[expected - 1]:
            raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "panel story beats must follow the segment")
        if not (storyboard_root / panel["image_path"]).resolve().is_relative_to(storyboard_root):
            raise CommandFailure("INVALID_STORYBOARD_PATH", "panel image path leaves storyboard root")
        hashes = panel["visual_asset_hashes"]
        if not isinstance(hashes, list) or not hashes or not set(hashes).issubset(approved_asset_hashes):
            raise CommandFailure("UNAPPROVED_VISUAL_ASSET", "storyboard references an unapproved visual hash")
        panel_ids.add(panel_id)
        image_paths.add(panel["image_path"])
    temporal_issues = validate_storyboard_temporal_plan(panels, segment)
    if temporal_issues:
        issue = temporal_issues[0]
        raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})


def _segment(store: ProjectStore, segment_id: str) -> SegmentManifest:
    value = store.snapshot()["segments"].get(segment_id)
    if not value:
        raise CommandFailure("INVALID_INPUT", "segment does not exist", {"segment_id": segment_id})
    keys = tuple(SegmentManifest.__dataclass_fields__)
    return SegmentManifest(**{key: value[key] for key in keys if key in value})


def _find_storyboard(snapshot: dict[str, Any], segment_id: str) -> dict[str, Any]:
    matches = [
        artifact for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "STORYBOARD"
        and artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    if len(matches) != 1:
        raise CommandFailure("ARTIFACT_MISSING", "exactly one current storyboard is required", {"segment_id": segment_id})
    return matches[0]


def _storyboard_bundle(store: ProjectStore, segment_id: str) -> tuple[SegmentManifest, dict[str, Any], dict[str, Any], tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    snapshot = store.snapshot()
    segment = _segment(store, segment_id)
    storyboard = _find_storyboard(snapshot, segment_id)
    source = (store.root / storyboard["relative_path"]).resolve()
    if not source.is_file() or file_sha256(source) != storyboard["sha256"]:
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "storyboard bytes changed before use")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommandFailure("INVALID_INPUT", "registered storyboard is invalid JSON") from exc
    if data.get("segment_id") != segment_id:
        raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "registered storyboard does not bind the segment")
    from ai_manga_workflow.services.stages import _passed_gate_artifacts
    gate_artifacts = (*_passed_gate_artifacts(snapshot, "SEGMENT_GATE", "segment", segment_id), *_passed_gate_artifacts(snapshot, "VISUAL_GATE", "segment", segment_id))
    approved_visual_hashes = {artifact["sha256"] for artifact in gate_artifacts if artifact["artifact_type"] == "VISUAL_ASSET"}
    validate_storyboard(
        data,
        segment,
        approved_visual_hashes,
        root=source.parent,
        registered=True,
    )
    panels = data.get("panels")
    if not isinstance(panels, list) or len(panels) != segment.panel_count:
        raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "storyboard must have exactly one panel for each segment beat")
    panel_artifacts: list[dict[str, Any]] = []
    for expected, panel in enumerate(panels, 1):
        artifact = snapshot["artifacts"].get(panel.get("image_artifact_id"))
        image = (source.parent / panel.get("image_path", "")).resolve()
        if (
            not isinstance(panel, dict)
            or artifact is None
            or artifact.get("artifact_type") != "STORYBOARD_PANEL"
            or artifact.get("owner_id") != segment_id
            or artifact.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}
            or panel.get("sequence_index") != expected
            or panel.get("story_beat") != segment.story_beats[expected - 1]
            or panel.get("image_sha256") != artifact.get("sha256")
            or image != (store.root / artifact["relative_path"]).resolve()
            or not image.is_file() or file_sha256(image) != artifact["sha256"]
            or not set(panel.get("visual_asset_hashes", ())).issubset(approved_visual_hashes)
        ):
            raise CommandFailure("ARTIFACT_HASH_MISMATCH", "formal storyboard panel identity or bytes changed")
        panel_artifacts.append(artifact)
    return segment, storyboard, data, tuple(panel_artifacts), tuple(gate_artifacts)
