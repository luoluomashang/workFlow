from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def initial_snapshot() -> dict[str, Any]:
    return {
        "project": None,
        "episodes": {},
        "segments": {},
        "artifacts": {},
        "approvals": {},
        "repairs": {},
        "agent_runs": {},
        "commands": {},
    }


def _record(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key, payload)
    return dict(value)


_VIDEO_READY_SEGMENT_PHASES = frozenset({
    "VIDEO_TASK_PRECHECKED", "VIDEO_IMPORTED", "VIDEO_APPROVED",
})
_VIDEO_AGGREGATE_EPISODE_PHASES = frozenset({"STORYBOARD_DRAFT", "VIDEO_PRODUCTION"})


def is_video_repair_segment(snapshot: dict[str, Any], segment_id: str) -> bool:
    """Return whether a REPAIRING segment is backed by an open VIDEO_GATE repair."""
    segment = snapshot["segments"].get(segment_id, {})
    if (
        segment.get("current_phase") != "REPAIRING"
        or not segment.get("active_raw_video_artifact_id")
    ):
        return False
    return any(
        repair.get("scope_type") == "segment"
        and repair.get("scope_id") == segment_id
        and repair.get("verification_gate") == "VIDEO_GATE"
        and repair.get("status") in {"OPEN", "IN_PROGRESS", "SUBMITTED"}
        for repair in snapshot["repairs"].values()
    )


def _segment_is_video_ready(snapshot: dict[str, Any], segment_id: str) -> bool:
    segment = snapshot["segments"].get(segment_id)
    if segment is None:
        return False
    return (
        segment.get("current_phase") in _VIDEO_READY_SEGMENT_PHASES
        or is_video_repair_segment(snapshot, segment_id)
    )


def _sync_episode_video_phase(snapshot: dict[str, Any], episode_id: str) -> None:
    """Project the video-production episode phase from its event-backed segments."""
    episode = snapshot["episodes"].get(episode_id)
    if episode is None or episode.get("current_phase") not in _VIDEO_AGGREGATE_EPISODE_PHASES:
        return
    segment_order = episode.get("segment_order", ())
    if not segment_order:
        return
    episode["current_phase"] = (
        "VIDEO_PRODUCTION"
        if all(_segment_is_video_ready(snapshot, segment_id) for segment_id in segment_order)
        else "STORYBOARD_DRAFT"
    )


def _resolved_legacy_input_ids(
    snapshot: dict[str, Any],
    input_hashes: Iterable[str],
) -> set[str]:
    resolved: set[str] = set()
    for input_hash in input_hashes:
        candidates = {
            artifact_id
            for artifact_id, artifact in snapshot["artifacts"].items()
            if artifact.get("sha256") == input_hash
        }
        if len(candidates) == 1:
            resolved.update(candidates)
    return resolved


def dependency_artifact_id_closure(
    snapshot: dict[str, Any],
    source_artifact_ids: Iterable[str],
) -> set[str]:
    affected_ids = set(source_artifact_ids)
    changed = True
    while changed:
        changed = False
        for artifact_id, artifact in snapshot["artifacts"].items():
            if artifact_id in affected_ids:
                continue
            if artifact.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}:
                continue
            input_ids = set(artifact.get("input_artifact_ids", ()))
            if not input_ids:
                input_ids = _resolved_legacy_input_ids(
                    snapshot,
                    artifact.get("input_artifact_hashes", ()),
                )
            if affected_ids.intersection(input_ids):
                affected_ids.add(artifact_id)
                changed = True
    return affected_ids


def current_approval_ids_reviewing_artifacts(
    snapshot: dict[str, Any],
    artifact_ids: Iterable[str],
) -> tuple[str, ...]:
    affected_ids = set(artifact_ids)
    affected_hashes = {
        artifact.get("sha256")
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact_id in affected_ids and artifact.get("sha256")
    }

    def reviews_affected_artifact(approval: dict[str, Any]) -> bool:
        reviewed_ids = set(approval.get("reviewed_artifact_ids", ()))
        if reviewed_ids:
            return bool(affected_ids.intersection(reviewed_ids))
        for reviewed_hash in approval.get("reviewed_artifact_hashes", ()):
            if reviewed_hash not in affected_hashes:
                continue
            candidates = {
                artifact_id
                for artifact_id, artifact in snapshot["artifacts"].items()
                if artifact.get("sha256") == reviewed_hash
            }
            if candidates and candidates.issubset(affected_ids):
                return True
        return False

    return tuple(sorted(
        approval["approval_id"]
        for approval in snapshot["approvals"].values()
        if approval.get("status") == "APPROVED"
        and reviews_affected_artifact(approval)
    ))


def affected_current_approval_ids(
    snapshot: dict[str, Any],
    source_artifact_ids: Iterable[str],
) -> tuple[str, ...]:
    affected_ids = dependency_artifact_id_closure(snapshot, source_artifact_ids)
    return current_approval_ids_reviewing_artifacts(snapshot, affected_ids)


def _invalidate_dependents(snapshot: dict[str, Any], source_artifact_id: str) -> None:
    affected_ids = dependency_artifact_id_closure(
        snapshot,
        (source_artifact_id,),
    )
    for artifact_id, artifact in snapshot["artifacts"].items():
        if (
            artifact_id != source_artifact_id
            and artifact_id in affected_ids
            and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
        ):
            artifact["status"] = "STALE"
    affected_approvals = set(
        current_approval_ids_reviewing_artifacts(snapshot, affected_ids)
    )
    for approval_id, approval in snapshot["approvals"].items():
        if approval_id in affected_approvals:
            approval["status"] = "STALE"


def _invalidate_approval_dependents(
    snapshot: dict[str, Any],
    approval_id: str,
) -> None:
    seedance_task_ids = {
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact.get("artifact_type") == "SEEDANCE_TASK"
        and artifact.get("media_metadata", {}).get(
            "storyboard_gate_approval_id"
        )
        == approval_id
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    }
    package_ids = {
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact.get("artifact_type") == "DELIVERY_PACKAGE"
        and (
            artifact.get("media_metadata", {}).get(
                "final_gate_approval_id"
            )
            == approval_id
            or artifact.get("media_metadata", {})
            .get("command_payload", {})
            .get("approval", {})
            .get("approval_id")
            == approval_id
        )
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    }
    for artifact_id, artifact in snapshot["artifacts"].items():
        if (
            artifact_id in seedance_task_ids
            or artifact_id in package_ids
            or artifact.get("media_metadata", {}).get(
                "package_artifact_id"
            )
            in package_ids
        ) and artifact.get("status") not in {
            "STALE",
            "SUPERSEDED",
            "REJECTED",
        }:
            artifact["status"] = "STALE"


def apply_event(snapshot: dict[str, Any], event: dict[str, Any]) -> None:
    event_type = event["event_type"]
    payload = event.get("payload", {})

    if event_type == "PROJECT_INITIALIZED":
        snapshot["project"] = _record(payload, "project")
    elif event_type == "PROJECT_CONFIGURED":
        if snapshot["project"] is None:
            snapshot["project"] = {}
        snapshot["project"].update(_record(payload, "project"))
    elif event_type == "EPISODE_CREATED":
        episode = _record(payload, "episode")
        snapshot["episodes"][episode["episode_id"]] = episode
    elif event_type == "EPISODE_CONFIGURED":
        episode_id = payload.get("episode_id", event["aggregate_id"])
        if episode_id in snapshot["episodes"]:
            update = _record(payload, "episode")
            snapshot["episodes"][episode_id].update(update)
            _sync_episode_video_phase(snapshot, episode_id)
    elif event_type == "SEGMENT_REGISTERED":
        segment = _record(payload, "segment")
        snapshot["segments"][segment["segment_id"]] = segment
        _sync_episode_video_phase(snapshot, segment["episode_id"])
    elif event_type == "SEGMENT_PHASE_SET":
        segment_id = payload.get("segment_id", event["aggregate_id"])
        if segment_id in snapshot["segments"]:
            snapshot["segments"][segment_id]["current_phase"] = payload.get("current_phase", payload.get("phase"))
            _sync_episode_video_phase(snapshot, snapshot["segments"][segment_id]["episode_id"])
    elif event_type == "STORYBOARD_REDRAW_RESERVED":
        segment_id = payload.get("segment_id", event["aggregate_id"])
        if segment_id in snapshot["segments"]:
            segment = snapshot["segments"][segment_id]
            segment["full_auto_redraws_used"] = payload["full_auto_redraws_used"]
            segment["panel_auto_redraws_used"] = dict(
                payload["panel_auto_redraws_used"]
            )
    elif event_type == "VIDEO_TASK_PRECHECKED":
        segment_id = payload.get("segment_id", event["aggregate_id"])
        if segment_id in snapshot["segments"]:
            snapshot["segments"][segment_id]["current_phase"] = "VIDEO_TASK_PRECHECKED"
            _sync_episode_video_phase(snapshot, snapshot["segments"][segment_id]["episode_id"])
    elif event_type == "SEGMENT_VIDEO_SET":
        segment_id = payload.get("segment_id", event["aggregate_id"])
        if segment_id in snapshot["segments"]:
            segment = snapshot["segments"][segment_id]
            for key in ("active_raw_video_artifact_id", "active_approved_video_artifact_id", "current_phase"):
                if key in payload:
                    segment[key] = payload[key]
            _sync_episode_video_phase(snapshot, segment["episode_id"])
    elif event_type == "ARTIFACT_REGISTERED":
        artifact = _record(payload, "artifact")
        snapshot["artifacts"][artifact["artifact_id"]] = artifact
    elif event_type == "ARTIFACT_SUPERSEDED":
        artifact_id = payload.get("artifact_id", payload.get("superseded_artifact_id", event["aggregate_id"]))
        artifact = snapshot["artifacts"].get(artifact_id)
        if artifact is not None:
            artifact["status"] = "SUPERSEDED"
            if artifact.get("sha256"):
                _invalidate_dependents(snapshot, artifact_id)
    elif event_type == "ARTIFACT_REJECTED":
        artifact_id = payload.get("artifact_id", event["aggregate_id"])
        artifact = snapshot["artifacts"].get(artifact_id)
        if artifact is not None:
            artifact["status"] = "REJECTED"
            if artifact.get("sha256"):
                _invalidate_dependents(snapshot, artifact_id)
    elif event_type == "APPROVAL_RECORDED":
        approval = _record(payload, "approval")
        snapshot["approvals"][approval["approval_id"]] = approval
    elif event_type == "APPROVAL_STALE":
        approval_id = payload.get("approval_id", event["aggregate_id"])
        if approval_id in snapshot["approvals"]:
            snapshot["approvals"][approval_id]["status"] = "STALE"
            _invalidate_approval_dependents(snapshot, approval_id)
            if payload.get("superseded_by"):
                snapshot["approvals"][approval_id]["superseded_by"] = payload[
                    "superseded_by"
                ]
    elif event_type == "REPAIR_RECORDED":
        repair = _record(payload, "repair")
        snapshot["repairs"][repair["repair_id"]] = repair
    elif event_type == "REPAIR_UPDATED":
        repair_id = payload.get("repair_id", event["aggregate_id"])
        if repair_id in snapshot["repairs"]:
            update = dict(payload)
            update.pop("repair_id", None)
            snapshot["repairs"][repair_id].update(update)
    elif event_type == "AGENT_RUN_RECORDED":
        agent_run = _record(payload, "agent_run")
        snapshot["agent_runs"][agent_run["run_id"]] = agent_run
    elif event_type == "EPISODE_PHASE_SET":
        episode_id = payload.get("episode_id", event["aggregate_id"])
        if episode_id in snapshot["episodes"]:
            snapshot["episodes"][episode_id]["current_phase"] = payload.get("current_phase", payload.get("phase"))
            _sync_episode_video_phase(snapshot, episode_id)

    command_id = event.get("command_id")
    if command_id:
        snapshot["commands"].setdefault(command_id, []).append(event["event_id"])


def reduce_events(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    snapshot = initial_snapshot()
    for event in events:
        apply_event(snapshot, event)
    return snapshot
