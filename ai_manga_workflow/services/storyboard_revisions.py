from __future__ import annotations

import json
import math
import unicodedata
import uuid
from pathlib import Path
from typing import Sequence

from PIL import Image

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import AgentRunRecord, CommandResult, EventDraft, PreparedFile, record_to_dict
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import utc_now


GRID_LAYOUTS = {
    1: (1, 1),
    2: (2, 1),
    3: (3, 1),
    4: (2, 2),
    6: (3, 2),
    9: (3, 3),
}

_PROMPT_ONLY_EXPLANATION = (
    "Prompt-only changes cannot alter the existing storyboard pixels "
    "described by visual_defect."
)

_DECISION_FIELDS = {
    "review_artifact_id",
    "review_sha256",
    "selection_type",
    "suggestion_id",
    "custom_content",
    "allowed_stage",
    "allowed_duration_range_seconds",
    "locked_entry_state",
    "locked_exit_state",
    "locked_story_result",
}
_NONCURRENT = {"STALE", "SUPERSEDED", "REJECTED"}
_REVISION_KINDS = {"generic", "suggestion", "custom"}
_GENERIC_SEMANTIC_FIELDS = (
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
    "temporal_plan",
)


def _nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _ordinary_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _read_current_json_artifact(
    store: ProjectStore,
    artifact: dict,
    *,
    changed_code: str = "ARTIFACT_HASH_MISMATCH",
) -> dict:
    path = store.root / artifact.get("relative_path", "")
    if not path.is_file() or file_sha256(path) != artifact.get("sha256"):
        raise CommandFailure(changed_code, "artifact bytes changed before revision authorization")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("USER_DECISION_REQUIRED", "revision authorization must be valid JSON") from exc
    if not isinstance(body, dict):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision authorization must be a JSON object")
    return body


def _revision_scope_constraints(
    snapshot: dict,
    scope_type: str,
    scope_id: str,
) -> tuple[float, str, str, str]:
    if scope_type != "segment":
        raise CommandFailure(
            "USER_DECISION_REQUIRED",
            "revision decisions currently require an existing segment scope",
        )
    segment = snapshot["segments"].get(scope_id)
    if not isinstance(segment, dict):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision segment is not current")
    story_beats = segment.get("story_beats")
    if not isinstance(story_beats, (list, tuple)) or not story_beats or not _nonempty_string(story_beats[-1]):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision segment has no locked story result")
    duration = segment.get("target_duration_seconds")
    if not _ordinary_number(duration):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision segment duration is invalid")
    entry = segment.get("entry_state")
    exit_state = segment.get("exit_state")
    if not _nonempty_string(entry) or not _nonempty_string(exit_state):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision continuity locks are unavailable")
    return float(duration), entry, exit_state, story_beats[-1]


def _decision_matches_revision(
    body: dict,
    review_artifact_id: str,
    review: dict,
    review_body: dict,
    constraints: tuple[float, str, str, str],
) -> bool:
    if set(body) != _DECISION_FIELDS:
        return False
    if (
        body.get("review_artifact_id") != review_artifact_id
        or body.get("review_sha256") != review.get("sha256")
    ):
        return False
    suggestions = review_body.get("suggestions")
    if not isinstance(suggestions, list):
        return False
    suggestion_by_id = {
        item.get("suggestion_id"): item
        for item in suggestions
        if isinstance(item, dict) and _nonempty_string(item.get("suggestion_id"))
    }
    selection_type = body.get("selection_type")
    if selection_type == "suggestion":
        selected = suggestion_by_id.get(body.get("suggestion_id"))
        if selected is None or body.get("custom_content") is not None:
            return False
    elif selection_type == "custom":
        selected = None
        if body.get("suggestion_id") is not None or not _nonempty_string(body.get("custom_content")):
            return False
    else:
        return False
    allowed_stage = body.get("allowed_stage")
    if not _nonempty_string(allowed_stage) or allowed_stage != review_body.get("upstream_owner"):
        return False
    if selected is not None and selected.get("insertion_stage") != allowed_stage:
        return False
    duration_range = body.get("allowed_duration_range_seconds")
    if (
        not isinstance(duration_range, list)
        or len(duration_range) != 2
        or not all(_ordinary_number(item) for item in duration_range)
        or float(duration_range[0]) > float(duration_range[1])
    ):
        return False
    duration, entry, exit_state, result = constraints
    if not float(duration_range[0]) <= duration <= float(duration_range[1]):
        return False
    return (
        body.get("locked_entry_state") == entry
        and body.get("locked_exit_state") == exit_state
        and body.get("locked_story_result") == result
    )


def load_revision_decision(
    store: ProjectStore,
    scope_type: str,
    scope_id: str,
    review_artifact_id: str,
) -> dict:
    """Resolve exactly one current, immutable user decision for a review."""
    snapshot = store.snapshot()
    review = snapshot["artifacts"].get(review_artifact_id)
    if (
        not isinstance(review, dict)
        or review.get("owner_type") != scope_type
        or review.get("owner_id") != scope_id
        or review.get("status") in _NONCURRENT
        or review.get("artifact_type")
        not in {"SEGMENT_REVIEW", "STORYBOARD_REVIEW", "SEEDANCE_PROMPT_REVIEW"}
    ):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision review is not current for this scope")
    review_body = _read_current_json_artifact(store, review)
    if review_body.get("status") == "PASS":
        raise CommandFailure("USER_DECISION_REQUIRED", "a PASS review does not authorize a revision")
    constraints = _revision_scope_constraints(snapshot, scope_type, scope_id)
    matches: list[dict] = []
    for artifact in snapshot["artifacts"].values():
        if (
            artifact.get("artifact_type") != "DECISION"
            or artifact.get("owner_type") != scope_type
            or artifact.get("owner_id") != scope_id
            or artifact.get("status") in _NONCURRENT
        ):
            continue
        path = store.root / artifact.get("relative_path", "")
        if not path.is_file() or file_sha256(path) != artifact.get("sha256"):
            continue
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(body, dict) and _decision_matches_revision(
            body, review_artifact_id, review, review_body, constraints,
        ):
            matches.append({
                "artifact": artifact,
                "body": body,
                "review": review,
                "review_body": review_body,
            })
    if len(matches) != 1:
        raise CommandFailure(
            "USER_DECISION_REQUIRED",
            "exactly one current decision must bind the review ID and hash",
        )
    return matches[0]


def _selected_revision_decision(
    store: ProjectStore,
    scope_type: str,
    scope_id: str,
    decision_artifact_id: str,
) -> dict:
    snapshot = store.snapshot()
    artifact = snapshot["artifacts"].get(decision_artifact_id)
    if (
        not isinstance(artifact, dict)
        or artifact.get("artifact_type") != "DECISION"
        or artifact.get("owner_type") != scope_type
        or artifact.get("owner_id") != scope_id
        or artifact.get("status") in _NONCURRENT
    ):
        raise CommandFailure("USER_DECISION_REQUIRED", "selected decision is not current for this scope")
    body = _read_current_json_artifact(store, artifact)
    review_id = body.get("review_artifact_id")
    if not _nonempty_string(review_id):
        raise CommandFailure("USER_DECISION_REQUIRED", "selected decision does not bind a review")
    resolved = load_revision_decision(store, scope_type, scope_id, review_id)
    if resolved["artifact"]["artifact_id"] != decision_artifact_id:
        raise CommandFailure("USER_DECISION_REQUIRED", "selected decision is not the unique current match")
    return resolved


def revision_authorization(
    store: ProjectStore,
    scope_type: str,
    scope_id: str,
    revision_kind: str,
    decision_artifact_id: str | None,
) -> tuple[dict, dict | None]:
    """Build the immutable, explicit revision instruction contract."""
    if revision_kind not in _REVISION_KINDS:
        raise CommandFailure(
            "INVALID_INPUT",
            "revision_kind must be generic, suggestion, or custom",
        )
    if revision_kind == "generic":
        if decision_artifact_id is not None:
            raise CommandFailure(
                "INVALID_INPUT",
                "generic redraw cannot consume a review decision",
            )
        return ({
            "revision_kind": "generic",
            "effective_instruction": (
                "Regenerate storyboard pixels for the recorded visual defect "
                "without changing any locked semantic field."
            ),
            "locked_semantic_fields": list(_GENERIC_SEMANTIC_FIELDS),
        }, None)
    if decision_artifact_id is None:
        raise CommandFailure(
            "USER_DECISION_REQUIRED",
            "suggestion/custom redraw requires an explicit current decision",
        )
    resolved = _selected_revision_decision(
        store, scope_type, scope_id, decision_artifact_id,
    )
    body = resolved["body"]
    if body["selection_type"] != revision_kind:
        raise CommandFailure(
            "USER_DECISION_REQUIRED",
            "revision_kind does not match the selected decision",
        )
    selected_suggestion = None
    custom_content = None
    if revision_kind == "suggestion":
        selected = [
            item
            for item in resolved["review_body"]["suggestions"]
            if item.get("suggestion_id") == body["suggestion_id"]
        ]
        if len(selected) != 1:
            raise CommandFailure(
                "USER_DECISION_REQUIRED",
                "selected suggestion is no longer uniquely available",
            )
        selected_suggestion = json.loads(json.dumps(selected[0]))
        effective_instruction = selected_suggestion["visible_change"]
    else:
        custom_content = body["custom_content"].strip()
        effective_instruction = custom_content
    return ({
        "revision_kind": revision_kind,
        "decision_artifact_id": resolved["artifact"]["artifact_id"],
        "decision_sha256": resolved["artifact"]["sha256"],
        "review_artifact_id": resolved["review"]["artifact_id"],
        "review_sha256": resolved["review"]["sha256"],
        "selected_suggestion": selected_suggestion,
        "custom_content": custom_content,
        "effective_instruction": effective_instruction,
    }, resolved)


def _normalized_redraw_reason(reason: str) -> str:
    if not isinstance(reason, str):
        raise CommandFailure(
            "INVALID_INPUT",
            "storyboard redraw requires a reason",
        )
    normalized = " ".join(
        unicodedata.normalize("NFKC", reason).split()
    )
    if not normalized:
        raise CommandFailure(
            "INVALID_INPUT",
            "storyboard redraw requires a reason",
        )
    return normalized


def _redraw_context(
    mode: str,
    panel_id: str | None,
    reason: str,
    user_authorized: bool,
    reservation_command_id: str,
    reservation_payload: dict,
    unchanged_panel_ids: list[str],
) -> dict:
    if (
        reservation_payload.get("segment_id") is None
        or reservation_payload.get("mode") != mode
        or reservation_payload.get("panel_id") != panel_id
        or reservation_payload.get("reason") != reason
        or reservation_payload.get("user_authorized")
        is not user_authorized
        or reservation_payload.get("automatic")
        is not (not user_authorized)
    ):
        raise CommandFailure(
            "CONFLICT",
            "redraw reservation does not match the prepared task",
        )
    full_used = reservation_payload.get("full_auto_redraws_used")
    panel_used = reservation_payload.get("panel_auto_redraws_used")
    attempt_number = (
        full_used
        if mode == "full"
        else (
            panel_used.get(panel_id)
            if isinstance(panel_used, dict)
            else None
        )
    )
    if (
        not isinstance(full_used, int)
        or isinstance(full_used, bool)
        or not isinstance(panel_used, dict)
        or not isinstance(attempt_number, int)
        or isinstance(attempt_number, bool)
        or attempt_number < 1
    ):
        raise CommandFailure(
            "CONFLICT",
            "redraw reservation attempt context is invalid",
        )
    return {
        "mode": mode,
        "panel_id": panel_id,
        "reason": reason,
        "visual_defect": reason,
        "prompt_only": {
            "can_fix_current_visual_defect": False,
            "explanation": _PROMPT_ONLY_EXPLANATION,
        },
        "user_authorized": user_authorized,
        "automatic": not user_authorized,
        "reservation": {
            "command_id": reservation_command_id,
            "attempt_number": attempt_number,
            "resulting_counters": {
                "full_auto_redraws_used": full_used,
                "panel_auto_redraws_used": panel_used,
            },
        },
        "unchanged_panel_ids": unchanged_panel_ids,
    }


def _replay_storyboard_redraw_prepare(
    store: ProjectStore,
    snapshot: dict,
    existing_run: dict,
    segment_id: str,
    mode: str,
    panel_id: str | None,
    reason: str,
    user_authorized: bool,
    command_id: str,
    actor: str,
    decision_artifact_id: str | None,
    revision_kind: str,
) -> CommandResult:
    events = store._read_event_dicts()
    command_events = [
        event for event in events
        if event.get("command_id") == command_id
    ]
    reservation_command_id = f"{command_id}-reserve"
    reservation_events = [
        event for event in events
        if event.get("command_id") == reservation_command_id
    ]
    locked_ids = existing_run.get("locked_input_artifact_ids")
    locked_hashes = existing_run.get("locked_input_hashes")
    locked_artifacts = [
        snapshot["artifacts"].get(artifact_id)
        for artifact_id in (
            locked_ids.values()
            if isinstance(locked_ids, dict)
            else ()
        )
    ]
    if (
        not isinstance(locked_ids, dict)
        or not isinstance(locked_hashes, dict)
        or len(locked_artifacts) != len(locked_ids)
        or any(not isinstance(artifact, dict) for artifact in locked_artifacts)
    ):
        raise CommandFailure(
            "CONFLICT",
            "redraw replay locked inputs are invalid",
        )
    for relative_path, artifact_id in locked_ids.items():
        artifact = snapshot["artifacts"].get(artifact_id, {})
        path = store.root / relative_path
        if (
            artifact.get("relative_path") != relative_path
            or artifact.get("sha256") != locked_hashes.get(relative_path)
            or not path.is_file()
            or file_sha256(path) != artifact.get("sha256")
        ):
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "redraw replay locked input is missing or changed",
                {"artifact_id": artifact_id, "path": relative_path},
            )
    storyboards = [
        artifact for artifact in locked_artifacts
        if isinstance(artifact, dict)
        and artifact.get("artifact_type") == "STORYBOARD"
    ]
    grids = [
        artifact for artifact in locked_artifacts
        if isinstance(artifact, dict)
        and artifact.get("artifact_type") == "STORYBOARD_GRID"
    ]
    panel_artifacts = {
        artifact["artifact_id"]: artifact
        for artifact in locked_artifacts
        if isinstance(artifact, dict)
        and artifact.get("artifact_type") == "STORYBOARD_PANEL"
    }
    if (
        len(command_events) != 1
        or command_events[0].get("actor") != actor
        or command_events[0].get("event_type") != "AGENT_RUN_RECORDED"
        or command_events[0].get("payload", {}).get("agent_run")
        != existing_run
        or len(reservation_events) != 1
        or reservation_events[0].get("actor") != actor
        or reservation_events[0].get("event_type")
        != "STORYBOARD_REDRAW_RESERVED"
        or reservation_events[0].get("aggregate_id") != segment_id
        or reservation_events[0].get("payload", {}).get("segment_id")
        != segment_id
        or existing_run.get("task_type") != "storyboard_redraw"
        or existing_run.get("scope")
        != {"type": "segment", "id": segment_id}
        or len(storyboards) != 1
        or len(grids) != 1
    ):
        raise CommandFailure(
            "CONFLICT",
            "command_id is already used by another mutation",
        )
    storyboard = storyboards[0]
    storyboard_path = store.root / storyboard["relative_path"]
    if (
        locked_hashes.get(storyboard["relative_path"])
        != storyboard["sha256"]
        or not storyboard_path.is_file()
        or file_sha256(storyboard_path) != storyboard["sha256"]
    ):
        raise CommandFailure(
            "CONFLICT",
            "redraw replay original storyboard input is unavailable",
        )
    try:
        storyboard_data = json.loads(
            storyboard_path.read_text(encoding="utf-8")
        )
    except json.JSONDecodeError as exc:
        raise CommandFailure(
            "CONFLICT",
            "redraw replay original storyboard input is invalid",
        ) from exc
    panels = storyboard_data.get("panels")
    if not isinstance(panels, list):
        raise CommandFailure(
            "CONFLICT",
            "redraw replay original panel sequence is invalid",
        )
    ordered_ids = [
        panel.get("image_artifact_id")
        for panel in panels
        if isinstance(panel, dict)
    ]
    if (
        len(ordered_ids) != len(panels)
        or len(ordered_ids) != len(set(ordered_ids))
        or set(ordered_ids) != set(panel_artifacts)
    ):
        raise CommandFailure(
            "CONFLICT",
            "redraw replay original panel inputs differ",
        )
    referenced_visual_hashes = {
        digest
        for panel in panels
        for digest in panel.get("visual_asset_hashes", ())
    }
    locked_visual_hashes = {
        artifact["sha256"]
        for artifact in locked_artifacts
        if artifact.get("artifact_type") == "VISUAL_ASSET"
    }
    if referenced_visual_hashes != locked_visual_hashes:
        raise CommandFailure(
            "CONFLICT",
            "redraw replay original visual inputs differ",
        )
    if mode == "panel":
        matching = [
            index for index, panel in enumerate(panels, 1)
            if panel.get("panel_id") == panel_id
        ]
        if len(matching) != 1:
            raise CommandFailure(
                "CONFLICT",
                "redraw replay panel identity differs",
            )
        required = [
            "panel_update.json",
            f"panels/panel_{matching[0]:03d}.png",
        ]
        unchanged_panel_ids = [
            panel["panel_id"]
            for panel in panels
            if panel.get("panel_id") != panel_id
        ]
    else:
        required = [
            "storyboard.json",
            *(
                f"panels/panel_{index:03d}.png"
                for index in range(1, len(panels) + 1)
            ),
        ]
        unchanged_panel_ids = []
    expected_redraw = _redraw_context(
        mode,
        panel_id,
        reason,
        user_authorized,
        reservation_command_id,
        reservation_events[0].get("payload", {}),
        unchanged_panel_ids,
    )
    expected_authorization, resolved_decision = revision_authorization(
        store, "segment", segment_id, revision_kind, decision_artifact_id,
    )
    expected_revision_decision = None
    if resolved_decision is not None:
        expected_revision_decision = {
            "artifact_id": resolved_decision["artifact"]["artifact_id"],
            "sha256": resolved_decision["artifact"]["sha256"],
        }
    packet_path = store.root / existing_run["task_packet_path"]
    try:
        packet = json.loads(packet_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "redraw task packet is missing or invalid during replay",
        ) from exc
    if (
        existing_run.get("redraw") != expected_redraw
        or list(existing_run.get("required_outputs", ())) != required
        or packet.get("redraw") != expected_redraw
        or packet.get("stage") != "storyboard_redraw"
        or packet.get("scope")
        != {"type": "segment", "id": segment_id}
        or packet.get("required_outputs") != required
        or packet.get("locked_input_artifact_ids") != locked_ids
        or packet.get("locked_input_hashes") != locked_hashes
        or existing_run.get("revision_decision") != expected_revision_decision
        or packet.get("revision_decision") != expected_revision_decision
        or existing_run.get("revision_authorization")
        != expected_authorization
        or packet.get("revision_authorization")
        != expected_authorization
    ):
        raise CommandFailure(
            "CONFLICT",
            "command_id is already used by another mutation",
        )
    if not store._projections_match(snapshot):
        store.restore_committed_command(command_id, actor)
    return CommandResult(
        "prepared storyboard redraw task packet",
        {
            "run_id": existing_run["run_id"],
            "task_packet_path": existing_run["task_packet_path"],
            "allowed_output_root": existing_run["allowed_output_root"],
        },
    )


def build_storyboard_grid(panel_paths: Sequence[Path], output: Path) -> None:
    layout = GRID_LAYOUTS.get(len(panel_paths))
    if layout is None:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard grid requires an allowed panel count",
        )
    images: list[Image.Image] = []
    try:
        for path in panel_paths:
            with Image.open(path) as source:
                source.verify()
            with Image.open(path) as source:
                images.append(source.copy())
    except (OSError, Image.UnidentifiedImageError) as exc:
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE", "storyboard panel is not a valid image"
        ) from exc
    first = images[0]
    if any(image.size != first.size or image.mode != first.mode for image in images):
        raise CommandFailure(
            "INVALID_STORYBOARD_SEQUENCE",
            "storyboard panels must have matching dimensions and mode",
        )
    columns, rows = layout
    width, height = first.size
    canvas = Image.new(first.mode, (columns * width, rows * height))
    for index, image in enumerate(images):
        canvas.paste(image, ((index % columns) * width, (index // columns) * height))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=False, compress_level=9)


def reserve_storyboard_redraw(
    store: ProjectStore,
    segment_id: str,
    mode: str,
    panel_id: str | None,
    reason: str,
    user_authorized: bool,
    command_id: str,
    actor: str,
) -> CommandResult:
    if mode not in {"panel", "full"}:
        raise CommandFailure("INVALID_INPUT", "redraw mode must be panel or full")
    if (mode == "panel") != bool(panel_id and panel_id.strip()):
        raise CommandFailure(
            "INVALID_INPUT", "panel_id is required only for a panel redraw"
        )
    reason = _normalized_redraw_reason(reason)
    snapshot = store.snapshot()
    segment = snapshot["segments"].get(segment_id)
    if segment is None:
        raise CommandFailure("INVALID_INPUT", "segment does not exist", {"segment_id": segment_id})
    existing = [
        event for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing:
        event = existing[0] if len(existing) == 1 else None
        payload = event.get("payload", {}) if event else {}
        if (
            event is None
            or event.get("actor") != actor
            or event.get("event_type") != "STORYBOARD_REDRAW_RESERVED"
            or payload.get("segment_id") != segment_id
            or payload.get("mode") != mode
            or payload.get("panel_id") != panel_id
            or payload.get("user_authorized") is not user_authorized
            or payload.get("reason") != reason
        ):
            raise CommandFailure("CONFLICT", "command_id is already used with a different redraw reservation")
        store.restore_committed_command(command_id, actor)
        return CommandResult("reserved storyboard redraw", payload)
    if mode == "panel":
        assert panel_id is not None
        used = int(segment.get("panel_auto_redraws_used", {}).get(panel_id, 0))
    else:
        used = int(segment.get("full_auto_redraws_used", 0))
    if used >= 2 and not user_authorized:
        raise CommandFailure(
            "REDRAW_AUTHORIZATION_REQUIRED",
            "automatic storyboard redraw limit reached",
            {"mode": mode, "panel_id": panel_id, "used": used},
        )
    full_used = int(segment.get("full_auto_redraws_used", 0))
    panel_used = dict(segment.get("panel_auto_redraws_used", {}))
    if mode == "full":
        full_used += 1
    else:
        panel_used[panel_id] = used + 1
    payload = {
        "segment_id": segment_id,
        "mode": mode,
        "panel_id": panel_id,
        "automatic": not user_authorized,
        "user_authorized": user_authorized,
        "reason": reason,
        "full_auto_redraws_used": full_used,
        "panel_auto_redraws_used": panel_used,
    }
    store.commit(
        command_id,
        actor,
        (EventDraft("STORYBOARD_REDRAW_RESERVED", "segment", segment_id, payload),),
    )
    return CommandResult("reserved storyboard redraw", payload)


def prepare_storyboard_redraw(
    store: ProjectStore, segment_id: str, mode: str, panel_id: str | None,
    reason: str, user_authorized: bool, command_id: str, actor: str,
    decision_artifact_id: str | None = None,
    revision_kind: str = "generic",
) -> CommandResult:
    """Reserve first, then issue a bounded local redraw task packet."""
    if mode not in {"panel", "full"}:
        raise CommandFailure("INVALID_INPUT", "redraw mode must be panel or full")
    if (mode == "panel") != bool(panel_id and panel_id.strip()):
        raise CommandFailure(
            "INVALID_INPUT", "panel_id is required only for a panel redraw"
        )
    reason = _normalized_redraw_reason(reason)
    run_id = "run-" + uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|{command_id}|storyboard_redraw|{segment_id}",
    ).hex
    snapshot = store.snapshot()
    existing_run = snapshot["agent_runs"].get(run_id)
    if existing_run is not None:
        return _replay_storyboard_redraw_prepare(
            store,
            snapshot,
            existing_run,
            segment_id,
            mode,
            panel_id,
            reason,
            user_authorized,
            command_id,
            actor,
            decision_artifact_id,
            revision_kind,
        )
    from ai_manga_workflow.services.storyboards import _storyboard_bundle

    (
        _,
        current_storyboard_artifact,
        current_storyboard,
        current_panel_artifacts,
        gate_artifacts,
    ) = _storyboard_bundle(store, segment_id)
    referenced_visual_hashes = {
        visual_hash
        for panel in current_storyboard["panels"]
        for visual_hash in panel["visual_asset_hashes"]
    }
    approved_visual_artifacts = tuple(
        artifact
        for artifact in gate_artifacts
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["sha256"] in referenced_visual_hashes
    )
    if {
        artifact["sha256"] for artifact in approved_visual_artifacts
    } != referenced_visual_hashes:
        raise CommandFailure(
            "APPROVAL_STALE",
            "storyboard visual inputs are not exactly approved",
        )
    segment_plan_artifacts = tuple(
        artifact
        for artifact in gate_artifacts
        if artifact.get("artifact_type") == "SEGMENT_PLAN"
        and artifact.get("status") not in _NONCURRENT
    )
    if len(segment_plan_artifacts) != 1:
        raise CommandFailure(
            "APPROVAL_STALE",
            "redraw requires the exact current approved segment plan",
        )
    segment_plan_artifact = segment_plan_artifacts[0]
    revision_authorization_data, resolved_decision = revision_authorization(
        store, "segment", segment_id, revision_kind, decision_artifact_id,
    )
    revision_decision = None
    if resolved_decision is not None:
        revision_decision = {
            "artifact_id": resolved_decision["artifact"]["artifact_id"],
            "sha256": resolved_decision["artifact"]["sha256"],
        }
    for artifact in approved_visual_artifacts:
        path = store.root / artifact["relative_path"]
        if not path.is_file() or file_sha256(path) != artifact["sha256"]:
            raise CommandFailure(
                "APPROVAL_STALE",
                "approved visual artifact bytes changed",
                {"artifact_id": artifact["artifact_id"]},
            )
    snapshot = store.snapshot()
    segment = snapshot["segments"].get(segment_id)
    if segment is None:
        raise CommandFailure("INVALID_INPUT", "segment does not exist")
    if mode == "panel":
        try:
            index = next(i for i, panel in enumerate(current_storyboard["panels"], 1) if panel["panel_id"] == panel_id)
        except StopIteration as exc:
            raise CommandFailure("INVALID_INPUT", "panel_id is not in current storyboard") from exc
        required = ["panel_update.json", f"panels/panel_{index:03d}.png"]
        unchanged_panel_ids = [
            panel["panel_id"]
            for panel in current_storyboard["panels"]
            if panel["panel_id"] != panel_id
        ]
    else:
        required = ["storyboard.json", *(f"panels/panel_{i:03d}.png" for i in range(1, len(current_storyboard["panels"]) + 1))]
        unchanged_panel_ids = []
    grids = [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "STORYBOARD_GRID"
        and artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    if len(grids) != 1:
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "exactly one current storyboard grid is required",
        )
    current_grid_artifact = grids[0]
    current_grid_path = (
        store.root / current_grid_artifact["relative_path"]
    )
    if (
        not current_grid_path.is_file()
        or file_sha256(current_grid_path)
        != current_grid_artifact["sha256"]
    ):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "storyboard grid bytes changed before redraw",
        )
    reservation_command_id = f"{command_id}-reserve"
    reservation = reserve_storyboard_redraw(
        store,
        segment_id,
        mode,
        panel_id,
        reason,
        user_authorized,
        reservation_command_id,
        actor,
    )
    redraw = _redraw_context(
        mode,
        panel_id,
        reason,
        user_authorized,
        reservation_command_id,
        reservation.data,
        unchanged_panel_ids,
    )
    snapshot = store.snapshot()
    output_root = f"staging/agent-runs/{run_id}"
    packet_relative = f"task_packets/{run_id}/task.json"
    locked: dict[str, str] = {}
    ids: dict[str, str] = {}
    for artifact in (
        current_storyboard_artifact,
        current_grid_artifact,
        *current_panel_artifacts,
        *approved_visual_artifacts,
        segment_plan_artifact,
    ):
        locked[artifact["relative_path"]] = artifact["sha256"]
        ids[artifact["relative_path"]] = artifact["artifact_id"]
    if resolved_decision is not None:
        for authorization_artifact in (
            resolved_decision["review"], resolved_decision["artifact"],
        ):
            locked[authorization_artifact["relative_path"]] = (
                authorization_artifact["sha256"]
            )
            ids[authorization_artifact["relative_path"]] = (
                authorization_artifact["artifact_id"]
            )
    packet = {"run_id": run_id, "stage": "storyboard_redraw", "role": "storyboard_designer", "scope": {"type": "segment", "id": segment_id}, "allowed_output_root": output_root, "allowed_input_paths": sorted(locked), "locked_input_hashes": locked, "locked_input_artifact_ids": ids, "required_outputs": required, "redraw": redraw, "revision_authorization": revision_authorization_data}
    if revision_decision is not None:
        packet["revision_decision"] = revision_decision
    staged = store.root / "staging" / "task-packets" / run_id / "task.json"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    now = utc_now()
    run = record_to_dict(AgentRunRecord(run_id, "storyboard_designer", "storyboard_redraw", packet_relative, tuple(sorted(locked)), output_root, locked, tuple(required), now, None, "PREPARED", (), None, "Local task packet; no remote identity claim."))
    run.update({"scope": packet["scope"], "locked_input_artifact_ids": ids, "redraw": packet["redraw"], "revision_authorization": revision_authorization_data, "packet_sha256": file_sha256(staged)})
    if revision_decision is not None:
        run["revision_decision"] = revision_decision
    store.commit(command_id, actor, (EventDraft("AGENT_RUN_RECORDED", "agent_run", run_id, {"agent_run": run}),), (PreparedFile(staged, packet_relative),), expected_hashes=locked)
    return CommandResult("prepared storyboard redraw task packet", {"run_id": run_id, "task_packet_path": packet_relative, "allowed_output_root": output_root})


def _storyboard_data(store: ProjectStore, segment_id: str) -> dict:
    boards = [a for a in store.snapshot()["artifacts"].values() if a.get("artifact_type") == "STORYBOARD" and a.get("owner_id") == segment_id and a.get("status") == "VALIDATED"]
    if len(boards) != 1:
        raise CommandFailure("ARTIFACT_MISSING", "exactly one current storyboard is required")
    return json.loads((store.root / boards[0]["relative_path"]).read_text(encoding="utf-8"))
