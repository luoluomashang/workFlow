from __future__ import annotations

import json
import uuid
from typing import Any, Sequence

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import ApprovalRecord, CommandResult, EventDraft, RepairTask, record_to_dict
from ai_manga_workflow.kernel.projections import current_approval_ids_reviewing_artifacts
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import utc_now


GATE_RULES = {
    "PROJECT_GATE": {"required_type_sets": (frozenset({"PROJECT_BRIEF", "PROJECT_BRIEF_DATA"}), frozenset({"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"})), "pass_phase": "SCRIPT_DRAFT"},
    "SCRIPT_GATE": {"required_type_sets": (frozenset({"SCRIPT", "SCRIPT_REVIEW"}),), "pass_phase": "VISUAL_DRAFT"},
    "VISUAL_GATE": {"required_type_sets": (frozenset({"VISUAL_CATALOG", "VISUAL_ASSET"}),), "pass_phase": "SEGMENT_DRAFT"},
    "SEGMENT_GATE": {"required_type_sets": (frozenset({"SEGMENT_PLAN"}),), "pass_phase": "STORYBOARD_DRAFT"},
    "STORYBOARD_GATE": {
        "required_type_sets": (frozenset({
            "STORYBOARD",
            "STORYBOARD_GRID",
            "STORYBOARD_REVIEW",
            "SEEDANCE_PROMPT",
            "SEEDANCE_PROMPT_REVIEW",
        }),),
        "pass_phase": "VIDEO_PRODUCTION",
    },
    "VIDEO_GATE": {"required_type_sets": (frozenset({"RAW_VIDEO", "VIDEO_REVIEW"}),), "pass_phase": "VIDEO_PRODUCTION"},
    "ROUGH_CUT_GATE": {"required_type_sets": (frozenset({"ROUGH_CUT", "ROUGH_CUT_REPORT"}),), "pass_phase": "CAPCUT"},
    "FINAL_GATE": {"required_type_sets": (frozenset({"FINAL_VIDEO"}),), "pass_phase": "FINAL_APPROVED"},
}


def _required_type_sets(gate_type: str, scope_type: str) -> tuple[frozenset[str], ...]:
    if gate_type == "PROJECT_GATE":
        if scope_type == "project":
            return (frozenset({"PROJECT_BRIEF", "PROJECT_BRIEF_DATA"}),)
        if scope_type == "episode":
            return (frozenset({"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"}),)
        return ()
    return GATE_RULES[gate_type]["required_type_sets"]


def _matching_gates(types: set[str], scope_type: str) -> tuple[str, ...]:
    return tuple(
        gate_type
        for gate_type in GATE_RULES
        if any(
            required.issubset(types)
            for required in _required_type_sets(gate_type, scope_type)
        )
    )


def _scope(snapshot: dict[str, Any], scope_type: str, scope_id: str) -> None:
    if scope_type == "project" and snapshot["project"] and snapshot["project"]["project_id"] == scope_id:
        return
    if scope_type == "episode" and scope_id in snapshot["episodes"]:
        return
    if scope_type == "segment" and scope_id in snapshot["segments"]:
        return
    raise CommandFailure("INVALID_INPUT", "scope does not exist")


def _approval(approval_id: str, gate_type: str, scope_type: str, scope_id: str, decision: str, hashes: tuple[str, ...], artifact_ids: tuple[str, ...], actor: str, note: str) -> dict[str, Any]:
    status = "APPROVED" if decision == "PASS" else ("REJECTED" if decision == "REJECT" else "REVIEWED_NOT_APPROVED")
    return record_to_dict(ApprovalRecord(
        approval_id, gate_type, scope_type, scope_id, decision, hashes,
        actor, note, status, utc_now(), None, artifact_ids,
    ))


def _open_repairs(snapshot: dict[str, Any], scope_type: str, scope_id: str) -> list[dict[str, Any]]:
    return [item for item in snapshot["repairs"].values() if item["scope_type"] == scope_type and item["scope_id"] == scope_id and item["status"] in {"OPEN", "IN_PROGRESS"}]


def _current_artifacts(snapshot: dict[str, Any], artifact_ids: Sequence[str], scope_type: str, scope_id: str, *, allow_storyboard_visual_assets: bool = False, allow_project_visual_assets: bool = False) -> list[dict[str, Any]]:
    if not artifact_ids:
        raise CommandFailure("INVALID_INPUT", "at least one artifact_id is required")
    results: list[dict[str, Any]] = []
    for artifact_id in artifact_ids:
        artifact = snapshot["artifacts"].get(artifact_id)
        allowed_episode_segment = (
            scope_type == "episode"
            and artifact
            and artifact.get("owner_type") == "segment"
            and snapshot["segments"].get(artifact.get("owner_id"), {}).get("episode_id") == scope_id
        )
        segment = snapshot["segments"].get(scope_id, {})
        allowed_storyboard_visual = (
            allow_storyboard_visual_assets
            and artifact
            and artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("owner_type") in {"episode", "project"}
            and (
                artifact.get("owner_type") == "project"
                or artifact.get("owner_id") == segment.get("episode_id")
                or (scope_type == "episode" and artifact.get("owner_id") == scope_id)
            )
        )
        allowed_project_visual = bool(
            allow_project_visual_assets and artifact and artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("owner_type") == "project"
        )
        if not artifact or (artifact["owner_type"] != scope_type or artifact["owner_id"] != scope_id) and not allowed_episode_segment and not allowed_storyboard_visual and not allowed_project_visual:
            raise CommandFailure("INVALID_INPUT", "artifact does not belong to review scope", {"artifact_id": artifact_id})
        if artifact["status"] in {"STALE", "SUPERSEDED", "REJECTED"}:
            raise CommandFailure("APPROVAL_STALE", "artifact is not a current registered version", {"artifact_id": artifact_id})
        results.append(artifact)
    return results


def _validate_visual_gate_catalog(
    store: ProjectStore,
    artifacts: Sequence[dict[str, Any]],
) -> None:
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
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "VISUAL_GATE requires exactly one canonical catalog",
        )
    try:
        data = json.loads(
            (store.root / catalogs[0]["relative_path"]).read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "GATE_NOT_PASSED", "VISUAL_GATE catalog is unreadable"
        ) from exc
    entries = data.get("assets") if isinstance(data, dict) else None
    if not isinstance(entries, list) or len(entries) != len(assets):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "VISUAL_GATE must review every catalog asset one-to-one",
        )
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    matched_ids: set[str] = set()
    metadata_fields = (
        "asset_id",
        "asset_type",
        "reference_name",
        "fixed_traits",
        "variable_traits",
        "forbidden_drift",
        "applicable_segments",
    )
    for entry in entries:
        if not isinstance(entry, dict):
            raise CommandFailure(
                "GATE_NOT_PASSED", "VISUAL_GATE catalog entry is invalid"
            )
        artifact = assets.get(entry.get("artifact_id"))
        asset_id = entry.get("asset_id")
        relative = entry.get("canonical_file")
        if (
            artifact is None
            or not isinstance(asset_id, str)
            or not asset_id
            or asset_id in seen_ids
            or not isinstance(relative, str)
            or not relative
            or relative in seen_paths
            or relative != artifact["relative_path"]
            or entry.get("sha256") != artifact["sha256"]
            or any(
                entry.get(field) != artifact.get("media_metadata", {}).get(field)
                for field in metadata_fields
            )
        ):
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "VISUAL_GATE catalog does not match reviewed canonical assets",
            )
        path = (store.root / relative).resolve()
        if (
            not path.is_relative_to(store.root)
            or not path.is_file()
            or file_sha256(path) != artifact["sha256"]
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "VISUAL_GATE canonical asset bytes changed",
            )
        seen_ids.add(asset_id)
        seen_paths.add(relative)
        matched_ids.add(artifact["artifact_id"])
    if matched_ids != set(assets):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "VISUAL_GATE contains unreviewed or unused canonical assets",
        )


def create_repair(store: ProjectStore, scope_type: str, scope_id: str, severity: str, problem_statement: str, required_changes: Sequence[str], locked_unaffected_artifact_ids: Sequence[str], source_approval_id: str | None, command_id: str, actor: str) -> CommandResult:
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        repair = next((event.get("payload", {}).get("repair") for event in existing if event.get("event_type") == "REPAIR_RECORDED"), None)
        if (
            not repair
            or existing[0].get("actor") != actor
            or repair["scope_type"] != scope_type
            or repair["scope_id"] != scope_id
            or repair["severity"] != severity
            or repair["problem_statement"] != problem_statement
            or repair["required_changes"] != list(required_changes)
            or repair["locked_unaffected_artifacts"] != list(locked_unaffected_artifact_ids)
            or repair["source_approval_id"] != source_approval_id
        ):
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        store.restore_committed_command(command_id, actor)
        return CommandResult("created blocking repair", {"repair_id": repair["repair_id"], "repair_status": repair["status"], "repair": repair})
    snapshot = store.snapshot()
    _scope(snapshot, scope_type, scope_id)
    if not problem_statement.strip() or not required_changes:
        raise CommandFailure("INVALID_INPUT", "repair problem and required changes are required")
    if source_approval_id is not None:
        source_approval = snapshot["approvals"].get(source_approval_id)
        if not source_approval:
            raise CommandFailure("INVALID_INPUT", "source approval does not exist")
        if (
            source_approval["scope_type"] != scope_type
            or source_approval["scope_id"] != scope_id
        ):
            raise CommandFailure("INVALID_INPUT", "source approval does not belong to repair scope")
    locked: list[str] = []
    for artifact_id in locked_unaffected_artifact_ids:
        artifact = snapshot["artifacts"].get(artifact_id)
        if not artifact or artifact["owner_type"] != scope_type or artifact["owner_id"] != scope_id:
            raise CommandFailure("INVALID_INPUT", "locked artifact does not belong to repair scope")
        locked.append(artifact_id)
    repair_id, now = f"repair-{uuid.uuid4().hex}", utc_now()
    repair = record_to_dict(RepairTask(repair_id, scope_type, scope_id, source_approval_id, severity, problem_statement, tuple(required_changes), tuple(locked), "OPEN", (), now, now))
    repair["verification_gate"] = (
        snapshot["approvals"][source_approval_id]["gate_type"]
        if source_approval_id is not None
        else None
    )
    store.commit(command_id, actor, (EventDraft("REPAIR_RECORDED", "repair", repair_id, {"repair": repair}),))
    return CommandResult("created blocking repair", {"repair_id": repair_id, "repair_status": "OPEN", "repair": repair})


def submit_repair(store: ProjectStore, repair_id: str, artifact_ids: Sequence[str], command_id: str, actor: str) -> CommandResult:
    snapshot = store.snapshot()
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        update = next((event for event in existing if event.get("event_type") == "REPAIR_UPDATED" and event.get("aggregate_id") == repair_id), None)
        if (
            update
            and update.get("actor") == actor
            and update.get("payload", {}).get("status") == "SUBMITTED"
            and update.get("payload", {}).get("submitted_artifact_ids") == list(artifact_ids)
        ):
            store.restore_committed_command(command_id, actor)
            return CommandResult("submitted repair for human review", {"repair_id": repair_id, "repair_status": "SUBMITTED"})
        raise CommandFailure("CONFLICT", "command_id is already used by another mutation")
    repair = snapshot["repairs"].get(repair_id)
    if not repair:
        raise CommandFailure("INVALID_INPUT", "repair_id does not exist")
    if repair["status"] not in {"OPEN", "IN_PROGRESS"}:
        raise CommandFailure("CONFLICT", "repair cannot be submitted in its current state")
    artifacts = _current_artifacts(
        snapshot, artifact_ids, repair["scope_type"], repair["scope_id"]
    )
    verification_gate = repair.get("verification_gate")
    if verification_gate == "VIDEO_GATE":
        raw = [
            artifact
            for artifact in artifacts
            if artifact["artifact_type"] == "RAW_VIDEO"
        ]
        review = [
            artifact
            for artifact in artifacts
            if artifact["artifact_type"] == "VIDEO_REVIEW"
        ]
        if len(artifacts) != 2 or len(raw) != 1 or len(review) != 1:
            raise CommandFailure(
                "INVALID_INPUT",
                "video repair submission requires exactly one new RAW_VIDEO and its VIDEO_REVIEW",
            )
        rejected_id = repair.get("rejected_raw_artifact_id")
        rejected_hash = repair.get("rejected_raw_sha256")
        rejected_version = repair.get("rejected_raw_version")
        if (
            not isinstance(rejected_id, str)
            or not isinstance(rejected_hash, str)
            or not isinstance(rejected_version, int)
            or raw[0]["artifact_id"] == rejected_id
            or raw[0]["sha256"] == rejected_hash
            or int(raw[0]["version"]) <= rejected_version
            or snapshot["segments"][repair["scope_id"]].get(
                "active_raw_video_artifact_id"
            )
            != raw[0]["artifact_id"]
            or review[0].get("media_metadata", {}).get(
                "raw_video_artifact_id"
            )
            != raw[0]["artifact_id"]
            or int(review[0]["version"]) != int(raw[0]["version"])
        ):
            raise CommandFailure(
                "CONFLICT",
                "video repair must submit the current higher-version changed raw and exact review",
            )
    if verification_gate is None:
        matching_gates = _matching_gates(
            {artifact["artifact_type"] for artifact in artifacts},
            repair["scope_type"],
        )
        if len(matching_gates) != 1:
            raise CommandFailure(
                "INVALID_INPUT",
                "source-less repair artifacts must identify exactly one verification gate",
                {"matching_gates": list(matching_gates)},
            )
        verification_gate = matching_gates[0]
    update = {
        "repair_id": repair_id,
        "status": "SUBMITTED",
        "submitted_artifact_ids": list(artifact_ids),
        "verification_gate": verification_gate,
        "updated_at": utc_now(),
    }
    store.commit(command_id, actor, (EventDraft("REPAIR_UPDATED", "repair", repair_id, update),))
    return CommandResult("submitted repair for human review", {"repair_id": repair_id, "repair_status": "SUBMITTED"})


def record_approval(store: ProjectStore, gate_type: str, scope_type: str, scope_id: str, decision: str, artifact_ids: Sequence[str], note: str, command_id: str, actor: str, dry_run: bool = False) -> CommandResult:
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        approval = next((event.get("payload", {}).get("approval") for event in existing if event.get("event_type") == "APPROVAL_RECORDED"), None)
        snapshot = store.snapshot()
        supplied = [snapshot["artifacts"].get(artifact_id) for artifact_id in artifact_ids]
        supplied_hashes = [item.get("sha256") for item in supplied if item is not None]
        if (
            not approval
            or existing[0].get("actor") != actor
            or approval["gate_type"] != gate_type
            or approval["scope_type"] != scope_type
            or approval["scope_id"] != scope_id
            or approval["decision"] != decision
            or approval["review_notes"] != note
            or len(supplied_hashes) != len(artifact_ids)
            or supplied_hashes != approval["reviewed_artifact_hashes"]
            or list(artifact_ids) != approval.get("reviewed_artifact_ids", [])
        ):
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        for artifact in supplied:
            path = (store.root / artifact["relative_path"]).resolve()
            if (
                not path.is_relative_to(store.root)
                or not path.is_file()
                or file_sha256(path) != artifact["sha256"]
            ):
                raise CommandFailure(
                    "ARTIFACT_HASH_MISMATCH",
                    "reviewed artifact bytes changed during approval replay",
                    {"artifact_id": artifact["artifact_id"]},
                )
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        current_phase = snapshot["episodes"].get(scope_id, {}).get("current_phase")
        result = {"approval_id": approval["approval_id"], "approval_status": approval["status"], "artifact_hashes": approval["reviewed_artifact_hashes"], "current_phase": current_phase}
        repair = next((item for item in snapshot["repairs"].values() if item.get("source_approval_id") == approval["approval_id"]), None)
        if repair:
            result["repair_status"] = repair["status"]
        if dry_run:
            result["dry_run"] = True
            result["planned_events"] = [
                event["event_type"] for event in existing
            ]
        return CommandResult("recorded human gate decision", result)
    if gate_type not in GATE_RULES or decision not in {"PASS", "MINOR_FIX", "MAJOR_FIX", "REJECT"}:
        raise CommandFailure("INVALID_INPUT", "invalid gate or decision")
    if gate_type == "VIDEO_GATE" and scope_type != "segment":
        raise CommandFailure(
            "INVALID_INPUT",
            "VIDEO_GATE is available only for one segment",
        )
    if decision != "PASS" and not note.strip():
        raise CommandFailure("INVALID_INPUT", "note is required for non-PASS decisions")
    snapshot = store.snapshot()
    _scope(snapshot, scope_type, scope_id)
    if gate_type == "FINAL_GATE":
        current_finals = [
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("owner_type") == "episode"
            and artifact.get("owner_id") == scope_id
            and artifact.get("artifact_type") == "FINAL_VIDEO"
            and artifact.get("status") in {"DRAFT", "VALIDATED", "APPROVED"}
        ]
        if (
            scope_type != "episode"
            or len(current_finals) != 1
            or list(artifact_ids)
            != [current_finals[0]["artifact_id"]]
        ):
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "FINAL_GATE requires exactly the sole current final video",
            )
    artifacts = _current_artifacts(
        snapshot,
        artifact_ids,
        scope_type,
        scope_id,
        allow_storyboard_visual_assets=gate_type == "STORYBOARD_GATE",
        allow_project_visual_assets=gate_type == "VISUAL_GATE",
    )
    for artifact in artifacts:
        path = (store.root / artifact["relative_path"]).resolve()
        if not path.is_relative_to(store.root) or not path.is_file() or file_sha256(path) != artifact["sha256"]:
            raise CommandFailure("ARTIFACT_HASH_MISMATCH", "registered artifact bytes changed", {"artifact_id": artifact["artifact_id"]})
    types = {item["artifact_type"] for item in artifacts}
    if not any(required.issubset(types) for required in _required_type_sets(gate_type, scope_type)):
        raise CommandFailure("GATE_NOT_PASSED", "reviewed artifacts do not meet gate prerequisites", {"artifact_types": sorted(types)})
    if gate_type == "VIDEO_GATE":
        raw = [item for item in artifacts if item["artifact_type"] == "RAW_VIDEO"]
        reviews = [item for item in artifacts if item["artifact_type"] == "VIDEO_REVIEW"]
        first_frames = [
            item
            for item in artifacts
            if item["artifact_type"] == "VIDEO_REVIEW_FIRST_FRAME"
        ]
        last_frames = [
            item
            for item in artifacts
            if item["artifact_type"] == "VIDEO_REVIEW_LAST_FRAME"
        ]
        notes = [
            item
            for item in artifacts
            if item["artifact_type"] == "VIDEO_REVIEW_NOTES"
        ]
        current_notes = [
            item
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == "segment"
            and item.get("owner_id") == scope_id
            and item.get("artifact_type") == "VIDEO_REVIEW_NOTES"
            and item.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        ]
        if (
            len(raw) != 1
            or len(reviews) != 1
            or len(first_frames) != 1
            or len(last_frames) != 1
            or {item["artifact_id"] for item in notes}
            != {item["artifact_id"] for item in current_notes}
            or any(
                item.get("media_metadata", {}).get(
                    "raw_video_artifact_id"
                )
                != raw[0]["artifact_id"]
                for item in [reviews[0], first_frames[0], last_frames[0], *notes]
            )
            or reviews[0].get("media_metadata", {}).get(
                "first_frame_artifact_id"
            )
            != first_frames[0]["artifact_id"]
            or reviews[0].get("media_metadata", {}).get(
                "last_frame_artifact_id"
            )
            != last_frames[0]["artifact_id"]
        ):
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "VIDEO_GATE requires the exact current raw, machine review, both frames, and current specialist note",
            )
        if snapshot["segments"][scope_id].get("active_raw_video_artifact_id") != raw[0]["artifact_id"]:
            raise CommandFailure("APPROVAL_STALE", "VIDEO_GATE video is not the current import")
    if decision == "PASS" and gate_type == "VISUAL_GATE":
        _validate_visual_gate_catalog(store, artifacts)
    if decision == "PASS" and gate_type == "STORYBOARD_GATE":
        from ai_manga_workflow.services.seedance import _exact_gate_artifacts, _segment_evidence

        if scope_type == "episode":
            selected = {
                segment_id: _segment_evidence(snapshot, tuple(artifacts), segment_id)
                for segment_id in snapshot["episodes"][scope_id].get("segment_order", ())
            }
            for segment_id, evidence in selected.items():
                _exact_gate_artifacts(store, snapshot, evidence, segment_id)
            if {item["artifact_id"] for evidence in selected.values() for item in evidence} != {item["artifact_id"] for item in artifacts}:
                raise CommandFailure("GATE_NOT_PASSED", "episode storyboard PASS must contain only exact active segment evidence")
        elif scope_type == "segment":
            _exact_gate_artifacts(store, snapshot, tuple(artifacts), scope_id)
    submitted_repairs = [item for item in snapshot["repairs"].values() if item["scope_type"] == scope_type and item["scope_id"] == scope_id and item["status"] == "SUBMITTED"]
    if decision == "PASS" and _open_repairs(snapshot, scope_type, scope_id):
        raise CommandFailure("OPEN_BLOCKING_REPAIR", "open repair blocks gate PASS")
    reviewed_ids = set(artifact_ids)
    relevant_submitted: list[dict[str, Any]] = []
    for repair in submitted_repairs:
        source_approval = snapshot["approvals"].get(repair.get("source_approval_id"))
        submitted_ids = set(repair["submitted_artifact_ids"])
        verification_gate = repair.get("verification_gate")
        if verification_gate is None and source_approval:
            verification_gate = source_approval["gate_type"]
        if (
            verification_gate == gate_type
            and (
                source_approval is None
                or (
                    source_approval["scope_type"] == scope_type
                    and source_approval["scope_id"] == scope_id
                )
            )
            and submitted_ids.issubset(reviewed_ids)
        ):
            relevant_submitted.append(repair)
    if decision == "PASS" and len(relevant_submitted) != len(submitted_repairs):
        raise CommandFailure(
            "OPEN_BLOCKING_REPAIR",
            "submitted repair must be reviewed at its source gate with all submitted artifacts",
        )
    hashes = tuple(item["sha256"] for item in artifacts)
    approval_id = (
        "approval-"
        + uuid.uuid5(
            uuid.NAMESPACE_URL,
            (
                f"{store.root}|task5|approval-dry-run|{command_id}|"
                f"{actor}|{gate_type}|{scope_type}|{scope_id}|"
                f"{decision}|{list(artifact_ids)!r}|{list(hashes)!r}|"
                f"{note}"
            ),
        ).hex
        if dry_run
        else f"approval-{uuid.uuid4().hex}"
    )
    reviewed_artifact_ids = tuple(item["artifact_id"] for item in artifacts)
    approval = _approval(
        approval_id, gate_type, scope_type, scope_id, decision, hashes,
        reviewed_artifact_ids, actor, note,
    )
    prior_scope_approval_ids = {
        item["approval_id"]
        for item in snapshot["approvals"].values()
        if item.get("gate_type") == gate_type
        and item.get("scope_type") == scope_type
        and item.get("scope_id") == scope_id
        and item.get("status") != "STALE"
    }
    drafts: list[EventDraft] = [
        *(
            EventDraft(
                "APPROVAL_STALE",
                "approval",
                prior_approval_id,
                {
                    "approval_id": prior_approval_id,
                    "superseded_by": approval_id,
                },
            )
            for prior_approval_id in sorted(prior_scope_approval_ids)
        ),
        EventDraft(
            "APPROVAL_RECORDED",
            "approval",
            approval_id,
            {"approval": approval},
        ),
    ]
    affected_approval_ids = current_approval_ids_reviewing_artifacts(
        snapshot,
        reviewed_artifact_ids,
    )
    if decision != "PASS":
        for prior_approval_id in affected_approval_ids:
            if prior_approval_id not in prior_scope_approval_ids:
                drafts.append(EventDraft("APPROVAL_STALE", "approval", prior_approval_id, {"approval_id": prior_approval_id, "superseded_by": approval_id}))
        if decision in {"MAJOR_FIX", "REJECT"} and gate_type != "VIDEO_GATE":
            for artifact in artifacts:
                drafts.append(EventDraft("ARTIFACT_SUPERSEDED", "artifact", artifact["artifact_id"], {"artifact_id": artifact["artifact_id"]}))
        severity = "MINOR" if decision == "MINOR_FIX" else "MAJOR" if decision == "MAJOR_FIX" else "BLOCKER"
        now = utc_now()
        repair_id = f"repair-{uuid.uuid4().hex}"
        repair = record_to_dict(RepairTask(repair_id, scope_type, scope_id, approval_id, severity, note, (note,), (), "OPEN", (), now, now))
        repair["verification_gate"] = gate_type
        if gate_type == "VIDEO_GATE":
            rejected_raw = next(
                item
                for item in artifacts
                if item["artifact_type"] == "RAW_VIDEO"
            )
            rejected_review = next(
                item
                for item in artifacts
                if item["artifact_type"] == "VIDEO_REVIEW"
            )
            repair.update(
                {
                    "rejected_raw_artifact_id": rejected_raw["artifact_id"],
                    "rejected_raw_sha256": rejected_raw["sha256"],
                    "rejected_raw_version": int(rejected_raw["version"]),
                    "rejected_review_artifact_id": rejected_review[
                        "artifact_id"
                    ],
                }
            )
        drafts.append(EventDraft("REPAIR_RECORDED", "repair", repair_id, {"repair": repair}))
        if gate_type == "VIDEO_GATE" and scope_type == "segment":
            drafts.append(EventDraft("SEGMENT_VIDEO_SET", "segment", scope_id, {"segment_id": scope_id, "current_phase": "REPAIRING"}))
        elif gate_type == "FINAL_GATE" and scope_type == "episode":
            drafts.append(
                EventDraft(
                    "EPISODE_PHASE_SET",
                    "episode",
                    scope_id,
                    {
                        "episode_id": scope_id,
                        "current_phase": "FINAL_REVIEW",
                    },
                )
            )
    else:
        for repair in relevant_submitted:
            drafts.append(EventDraft("REPAIR_UPDATED", "repair", repair["repair_id"], {"repair_id": repair["repair_id"], "status": "VERIFIED", "updated_at": utc_now()}))
        if gate_type == "PROJECT_GATE" and scope_type == "project":
            structured = next((item for item in artifacts if item["artifact_type"] == "PROJECT_BRIEF_DATA"), None)
            if structured:
                import json
                data = json.loads((store.root / structured["relative_path"]).read_text(encoding="utf-8"))
                project = {**snapshot["project"], "target_audience": data["audience"], "genre": data["genre"], "visual_style": data["visual_style"], "updated_at": utc_now()}
                drafts.append(EventDraft("PROJECT_CONFIGURED", "project", scope_id, {"project": project}))
        if scope_type == "episode":
            if gate_type == "PROJECT_GATE":
                structured = next((item for item in artifacts if item["artifact_type"] == "EPISODE_BRIEF_DATA"), None)
                if structured:
                    import json
                    data = json.loads((store.root / structured["relative_path"]).read_text(encoding="utf-8"))
                    episode = {"episode_id": scope_id, "logline": data["logline"], "target_duration_seconds": data["target_duration_seconds"], "updated_at": utc_now()}
                    drafts.append(EventDraft("EPISODE_CONFIGURED", "episode", scope_id, {"episode": episode, "episode_id": scope_id}))
            drafts.append(EventDraft("EPISODE_PHASE_SET", "episode", scope_id, {"episode_id": scope_id, "current_phase": GATE_RULES[gate_type]["pass_phase"]}))
        elif scope_type == "segment" and gate_type == "STORYBOARD_GATE":
            drafts.append(EventDraft("SEGMENT_PHASE_SET", "segment", scope_id, {"segment_id": scope_id, "current_phase": "STORYBOARD_APPROVED"}))
        elif scope_type == "segment" and gate_type == "VIDEO_GATE":
            raw = next(item for item in artifacts if item["artifact_type"] == "RAW_VIDEO")
            drafts.append(EventDraft("SEGMENT_VIDEO_SET", "segment", scope_id, {"segment_id": scope_id, "active_approved_video_artifact_id": raw["artifact_id"], "current_phase": "VIDEO_APPROVED"}))
    if dry_run:
        return CommandResult(
            "validated human gate decision dry run",
            {
                "approval_id": approval_id,
                "approval_status": approval["status"],
                "artifact_hashes": list(hashes),
                "current_phase": (
                    GATE_RULES[gate_type]["pass_phase"]
                    if decision == "PASS" and scope_type == "episode"
                    else snapshot["episodes"]
                    .get(scope_id, {})
                    .get("current_phase")
                ),
                "planned_events": [draft.event_type for draft in drafts],
                "dry_run": True,
            },
        )
    store.commit(command_id, actor, tuple(drafts))
    current_phase = snapshot["episodes"].get(scope_id, {}).get("current_phase")
    if decision == "PASS" and scope_type == "episode":
        current_phase = GATE_RULES[gate_type]["pass_phase"]
    result = {"approval_id": approval_id, "approval_status": approval["status"], "artifact_hashes": list(hashes), "current_phase": current_phase}
    if decision != "PASS":
        result["repair_status"] = "OPEN"
    return CommandResult("recorded human gate decision", result)
