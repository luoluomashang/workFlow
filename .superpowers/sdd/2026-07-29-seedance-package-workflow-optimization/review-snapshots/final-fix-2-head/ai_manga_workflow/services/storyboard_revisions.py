from __future__ import annotations

import json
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
    ):
        locked[artifact["relative_path"]] = artifact["sha256"]
        ids[artifact["relative_path"]] = artifact["artifact_id"]
    packet = {"run_id": run_id, "stage": "storyboard_redraw", "role": "storyboard_designer", "scope": {"type": "segment", "id": segment_id}, "allowed_output_root": output_root, "allowed_input_paths": sorted(locked), "locked_input_hashes": locked, "locked_input_artifact_ids": ids, "required_outputs": required, "redraw": redraw}
    staged = store.root / "staging" / "task-packets" / run_id / "task.json"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    now = utc_now()
    run = record_to_dict(AgentRunRecord(run_id, "storyboard_designer", "storyboard_redraw", packet_relative, tuple(sorted(locked)), output_root, locked, tuple(required), now, None, "PREPARED", (), None, "Local task packet; no remote identity claim."))
    run.update({"scope": packet["scope"], "locked_input_artifact_ids": ids, "redraw": packet["redraw"], "packet_sha256": file_sha256(staged)})
    store.commit(command_id, actor, (EventDraft("AGENT_RUN_RECORDED", "agent_run", run_id, {"agent_run": run}),), (PreparedFile(staged, packet_relative),), expected_hashes=locked)
    return CommandResult("prepared storyboard redraw task packet", {"run_id": run_id, "task_packet_path": packet_relative, "allowed_output_root": output_root})


def _storyboard_data(store: ProjectStore, segment_id: str) -> dict:
    boards = [a for a in store.snapshot()["artifacts"].values() if a.get("artifact_type") == "STORYBOARD" and a.get("owner_id") == segment_id and a.get("status") == "VALIDATED"]
    if len(boards) != 1:
        raise CommandFailure("ARTIFACT_MISSING", "exactly one current storyboard is required")
    return json.loads((store.root / boards[0]["relative_path"]).read_text(encoding="utf-8"))
