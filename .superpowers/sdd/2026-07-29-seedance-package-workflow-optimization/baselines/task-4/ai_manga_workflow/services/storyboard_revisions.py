from __future__ import annotations

import json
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
    if not isinstance(reason, str) or not reason.strip():
        raise CommandFailure("INVALID_INPUT", "storyboard redraw requires a reason")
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
    if not isinstance(reason, str) or not reason.strip():
        raise CommandFailure("INVALID_INPUT", "storyboard redraw requires a reason")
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
    else:
        required = ["storyboard.json", *(f"panels/panel_{i:03d}.png" for i in range(1, len(current_storyboard["panels"]) + 1))]
    run_id = "run-" + uuid.uuid5(uuid.NAMESPACE_URL, f"{store.root}|{command_id}|storyboard_redraw|{segment_id}").hex
    existing_run = snapshot["agent_runs"].get(run_id)
    if existing_run is not None:
        existing = [
            event for event in store._read_event_dicts()
            if event.get("command_id") == command_id
        ]
        if (
            len(existing) != 1
            or existing[0].get("actor") != actor
            or existing_run.get("task_type") != "storyboard_redraw"
            or existing_run.get("scope") != {"type": "segment", "id": segment_id}
            or existing_run.get("redraw") != {"mode": mode, "panel_id": panel_id}
            or list(existing_run.get("required_outputs", ())) != required
        ):
            raise CommandFailure("CONFLICT", "command_id is already used by another mutation")
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "prepared storyboard redraw task packet",
            {
                "run_id": run_id,
                "task_packet_path": existing_run["task_packet_path"],
                "allowed_output_root": existing_run["allowed_output_root"],
            },
        )
    reserve_storyboard_redraw(store, segment_id, mode, panel_id, reason, user_authorized, command_id + "-reserve", actor)
    snapshot = store.snapshot()
    output_root = f"staging/agent-runs/{run_id}"
    packet_relative = f"task_packets/{run_id}/task.json"
    locked: dict[str, str] = {}
    ids: dict[str, str] = {}
    for artifact in (
        current_storyboard_artifact,
        *current_panel_artifacts,
        *approved_visual_artifacts,
    ):
        locked[artifact["relative_path"]] = artifact["sha256"]
        ids[artifact["relative_path"]] = artifact["artifact_id"]
    packet = {"run_id": run_id, "stage": "storyboard_redraw", "role": "storyboard_designer", "scope": {"type": "segment", "id": segment_id}, "allowed_output_root": output_root, "allowed_input_paths": sorted(locked), "locked_input_hashes": locked, "locked_input_artifact_ids": ids, "required_outputs": required, "redraw": {"mode": mode, "panel_id": panel_id}}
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
