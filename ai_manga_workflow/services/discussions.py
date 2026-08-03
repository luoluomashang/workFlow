from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import ArtifactRecord, CommandResult, EventDraft, PreparedFile, record_to_dict
from ai_manga_workflow.kernel.projections import affected_current_approval_ids
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import utc_now


BRIEF_KEYS = {
    "logline", "audience", "genre", "visual_style", "aspect_ratio",
    "target_duration_seconds", "prohibitions", "open_questions",
}


def next_versioned_path(root: Path, directory: str, stem: str, suffix: str, existing_versions: set[int]) -> str:
    version = max(existing_versions, default=0) + 1
    return f"{directory}/{stem}.v{version:02d}{suffix}"


def _scope(
    store: ProjectStore,
    scope_type: str,
    scope_id: str,
    *,
    allow_segment: bool = False,
) -> None:
    snapshot = store.snapshot()
    if scope_type == "project" and snapshot["project"] and scope_id == snapshot["project"]["project_id"]:
        return
    if scope_type == "episode" and scope_id in snapshot["episodes"]:
        return
    if (
        allow_segment
        and scope_type == "segment"
        and scope_id in snapshot["segments"]
    ):
        return
    raise CommandFailure("INVALID_INPUT", "scope does not exist", {"scope_type": scope_type, "scope_id": scope_id})


def _versions(snapshot: dict[str, Any], owner_type: str, owner_id: str, artifact_type: str) -> set[int]:
    return {
        int(item.get("version", 0)) for item in snapshot["artifacts"].values()
        if item.get("owner_type") == owner_type and item.get("owner_id") == owner_id
        and item.get("artifact_type") == artifact_type
    }


def _staged_copy(store: ProjectStore, source: Path, label: str) -> Path:
    if not source.is_file():
        raise CommandFailure("ARTIFACT_MISSING", "source file is missing", {"path": str(source)})
    target = store.root / "staging" / "service-inputs" / f"{label}-{uuid.uuid4().hex}{source.suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


def _artifact(
    artifact_type: str, scope_type: str, scope_id: str, version: int, relative_path: str,
    source: Path, inputs: tuple[str, ...] = (), producer_run_id: str | None = None,
    input_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    return record_to_dict(ArtifactRecord(
        artifact_id=f"artifact-{uuid.uuid4().hex}", artifact_type=artifact_type,
        owner_type=scope_type, owner_id=scope_id, version=version, relative_path=relative_path,
        sha256=file_sha256(source), byte_size=source.stat().st_size, media_metadata={},
        producer_run_id=producer_run_id, input_artifact_hashes=inputs, status="VALIDATED", created_at=utc_now(),
        input_artifact_ids=input_ids,
    ))


def _pending_artifact(
    artifact: Any,
    *,
    artifact_type: str,
    scope_type: str,
    scope_id: str,
    version: int,
    relative_path: str,
    source: Path,
    input_hashes: tuple[str, ...] = (),
    input_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    if (
        not isinstance(artifact, dict)
        or not isinstance(artifact.get("artifact_id"), str)
        or not artifact["artifact_id"].startswith("artifact-")
        or not isinstance(artifact.get("created_at"), str)
    ):
        raise CommandFailure("CONFLICT", "pending command intent has an invalid artifact")
    expected = record_to_dict(
        ArtifactRecord(
            artifact_id=artifact["artifact_id"],
            artifact_type=artifact_type,
            owner_type=scope_type,
            owner_id=scope_id,
            version=version,
            relative_path=relative_path,
            sha256=file_sha256(source),
            byte_size=source.stat().st_size,
            media_metadata={},
            producer_run_id=None,
            input_artifact_hashes=input_hashes,
            status="VALIDATED",
            created_at=artifact["created_at"],
            input_artifact_ids=input_ids,
        )
    )
    if artifact != expected:
        raise CommandFailure("CONFLICT", "pending command intent has a changed artifact")
    return expected


def _pending_file(
    store: ProjectStore,
    file_spec: Any,
    *,
    destination: str,
    sha256: str,
    source_prefix: str,
) -> PreparedFile:
    if (
        not isinstance(file_spec, dict)
        or set(file_spec) != {"source", "destination", "sha256"}
        or file_spec.get("destination") != destination
        or file_spec.get("sha256") != sha256
        or not isinstance(file_spec.get("source"), str)
    ):
        raise CommandFailure("CONFLICT", "pending command intent has a changed file")
    source_relative = Path(file_spec["source"])
    expected_parent = Path("staging") / "service-inputs"
    if (
        source_relative.is_absolute()
        or source_relative.parent != expected_parent
        or not source_relative.name.startswith(f"{source_prefix}-")
    ):
        raise CommandFailure("CONFLICT", "pending command intent has an invalid staged source")
    source = (store.root / source_relative).resolve()
    if not source.is_relative_to((store.root / expected_parent).resolve()):
        raise CommandFailure("CONFLICT", "pending command intent staged source leaves staging")
    return PreparedFile(source, destination)


def _record_source(
    store: ProjectStore, scope_type: str, scope_id: str, source: Path, command_id: str, actor: str,
    *, artifact_type: str, directory: str, stem: str,
    allow_segment: bool = False,
) -> CommandResult:
    _scope(
        store, scope_type, scope_id, allow_segment=allow_segment,
    )
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        event = next((item for item in existing if item.get("event_type") == "ARTIFACT_REGISTERED"), None)
        if not event or event.get("actor") != actor:
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        artifact = event["payload"]["artifact"]
        if artifact["artifact_type"] != artifact_type or artifact["owner_type"] != scope_type or artifact["owner_id"] != scope_id or not Path(source).is_file() or file_sha256(Path(source)) != artifact["sha256"]:
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        store.restore_committed_command(command_id, actor)
        return CommandResult("recorded local discussion evidence", {"artifact_id": artifact["artifact_id"], "artifact": artifact})
    pending = store.pending_transaction(command_id)
    if pending is not None:
        source = Path(source)
        snapshot = store.snapshot()
        version = max(
            _versions(snapshot, scope_type, scope_id, artifact_type),
            default=0,
        ) + 1
        relative = next_versioned_path(
            store.root,
            directory,
            stem,
            source.suffix or ".md",
            {version - 1},
        )
        registrations = [
            draft.get("payload", {}).get("artifact")
            for draft in pending["drafts"]
            if draft.get("event_type") == "ARTIFACT_REGISTERED"
        ]
        artifact = registrations[0] if len(registrations) == 1 else None
        if (
            pending.get("actor") != actor
            or len(pending["drafts"]) != 1
            or len(pending["files"]) != 1
            or not isinstance(artifact, dict)
            or not source.is_file()
        ):
            raise CommandFailure("CONFLICT", "pending command intent does not match discussion input")
        artifact = _pending_artifact(
            artifact,
            artifact_type=artifact_type,
            scope_type=scope_type,
            scope_id=scope_id,
            version=version,
            relative_path=relative,
            source=source,
        )
        draft = EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            artifact["artifact_id"],
            {"artifact": artifact},
        )
        prepared = _pending_file(
            store,
            pending["files"][0],
            destination=relative,
            sha256=artifact["sha256"],
            source_prefix=artifact_type.lower(),
        )
        store.recover_pending_transaction(
            command_id,
            actor,
            (draft,),
            (prepared,),
            expected_hashes={},
        )
        return CommandResult(
            "recorded local discussion evidence",
            {"artifact_id": artifact["artifact_id"], "artifact": artifact},
        )
    snapshot = store.snapshot()
    version = max(_versions(snapshot, scope_type, scope_id, artifact_type), default=0) + 1
    staged = _staged_copy(store, source, artifact_type.lower())
    relative = next_versioned_path(store.root, directory, stem, staged.suffix or ".md", {version - 1})
    artifact = _artifact(artifact_type, scope_type, scope_id, version, relative, staged)
    store.commit(command_id, actor, (EventDraft("ARTIFACT_REGISTERED", "artifact", artifact["artifact_id"], {"artifact": artifact}),), (PreparedFile(staged, relative),))
    return CommandResult("recorded local discussion evidence", {"artifact_id": artifact["artifact_id"], "artifact": artifact})


def record_discussion(store: ProjectStore, scope_type: str, scope_id: str, source: str | Path, command_id: str, actor: str) -> CommandResult:
    return _record_source(store, scope_type, scope_id, Path(source), command_id, actor,
        artifact_type="DISCUSSION", directory=f"discussions/{scope_type}/{scope_id}", stem="discussion")


def record_decision(store: ProjectStore, scope_type: str, scope_id: str, source: str | Path, command_id: str, actor: str) -> CommandResult:
    return _record_source(store, scope_type, scope_id, Path(source), command_id, actor,
        artifact_type="DECISION", directory="discussions/decisions", stem=f"{scope_type}_{scope_id}_decision",
        allow_segment=True)


def create_brief(store: ProjectStore, scope_type: str, scope_id: str, markdown_source: str | Path, json_source: str | Path, command_id: str, actor: str) -> CommandResult:
    _scope(store, scope_type, scope_id)
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        artifacts = [event.get("payload", {}).get("artifact") for event in existing if event.get("event_type") == "ARTIFACT_REGISTERED"]
        if len(artifacts) != 2 or any(not item for item in artifacts) or existing[0].get("actor") != actor:
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        markdown_artifact = next(
            (item for item in artifacts if item["artifact_type"].endswith("_BRIEF")),
            None,
        )
        data_artifact = next(
            (item for item in artifacts if item["artifact_type"].endswith("_BRIEF_DATA")),
            None,
        )
        if (
            {item["owner_type"] for item in artifacts} != {scope_type}
            or {item["owner_id"] for item in artifacts} != {scope_id}
            or markdown_artifact is None
            or data_artifact is None
            or not Path(markdown_source).is_file()
            or not Path(json_source).is_file()
            or file_sha256(Path(markdown_source)) != markdown_artifact["sha256"]
            or file_sha256(Path(json_source)) != data_artifact["sha256"]
        ):
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        store.restore_committed_command(command_id, actor)
        return CommandResult("created versioned brief", {"artifact_ids": [item["artifact_id"] for item in artifacts], "artifacts": {item["artifact_id"]: item for item in artifacts}})
    pending = store.pending_transaction(command_id)
    if pending is not None:
        markdown_source, json_source = Path(markdown_source), Path(json_source)
        if not markdown_source.is_file() or not json_source.is_file():
            raise CommandFailure("CONFLICT", "pending command intent does not match brief input")
        snapshot = store.snapshot()
        prefix = "PROJECT" if scope_type == "project" else "EPISODE"
        directory = (
            "discussions/project"
            if scope_type == "project"
            else f"episodes/{scope_id}/00_brief"
        )
        stem = "project_brief" if scope_type == "project" else "episode_brief"
        md_type, data_type = f"{prefix}_BRIEF", f"{prefix}_BRIEF_DATA"
        version = max(
            _versions(snapshot, scope_type, scope_id, md_type)
            | _versions(snapshot, scope_type, scope_id, data_type),
            default=0,
        ) + 1
        md_relative = next_versioned_path(
            store.root, directory, stem, ".md", {version - 1}
        )
        data_relative = next_versioned_path(
            store.root, directory, stem, ".json", {version - 1}
        )
        input_artifacts = [
            item
            for item in snapshot["artifacts"].values()
            if item["owner_type"] == scope_type
            and item["owner_id"] == scope_id
            and item["artifact_type"] in {"DISCUSSION", "DECISION"}
            and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        ]
        input_hashes = tuple(item["sha256"] for item in input_artifacts)
        input_ids = tuple(item["artifact_id"] for item in input_artifacts)
        artifacts = [
            draft.get("payload", {}).get("artifact")
            for draft in pending["drafts"]
            if draft.get("event_type") == "ARTIFACT_REGISTERED"
        ]
        markdown_artifact = next(
            (
                item for item in artifacts
                if isinstance(item, dict) and item.get("artifact_type", "").endswith("_BRIEF")
            ),
            None,
        )
        data_artifact = next(
            (
                item for item in artifacts
                if isinstance(item, dict) and item.get("artifact_type", "").endswith("_BRIEF_DATA")
            ),
            None,
        )
        if (
            pending.get("actor") != actor
            or len(artifacts) != 2
            or len(pending["files"]) != 2
            or markdown_artifact is None
            or data_artifact is None
        ):
            raise CommandFailure("CONFLICT", "pending command intent does not match brief input")
        markdown_artifact = _pending_artifact(
            markdown_artifact,
            artifact_type=md_type,
            scope_type=scope_type,
            scope_id=scope_id,
            version=version,
            relative_path=md_relative,
            source=markdown_source,
            input_hashes=input_hashes,
            input_ids=input_ids,
        )
        data_artifact = _pending_artifact(
            data_artifact,
            artifact_type=data_type,
            scope_type=scope_type,
            scope_id=scope_id,
            version=version,
            relative_path=data_relative,
            source=json_source,
            input_hashes=input_hashes,
            input_ids=input_ids,
        )
        expected_artifacts = (markdown_artifact, data_artifact)
        replaced = [
            item
            for item in snapshot["artifacts"].values()
            if item["owner_type"] == scope_type
            and item["owner_id"] == scope_id
            and item["artifact_type"] in {md_type, data_type}
            and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        ]
        affected_approvals = affected_current_approval_ids(
            snapshot,
            (item["artifact_id"] for item in replaced),
        )
        drafts = [
            *(
                EventDraft(
                    "ARTIFACT_SUPERSEDED",
                    "artifact",
                    item["artifact_id"],
                    {"artifact_id": item["artifact_id"]},
                )
                for item in replaced
            ),
            *(
                EventDraft(
                    "APPROVAL_STALE",
                    "approval",
                    approval_id,
                    {"approval_id": approval_id},
                )
                for approval_id in affected_approvals
            ),
            *(
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    item["artifact_id"],
                    {"artifact": item},
                )
                for item in expected_artifacts
            ),
        ]
        prepared = (
            _pending_file(
                store,
                pending["files"][0],
                destination=md_relative,
                sha256=markdown_artifact["sha256"],
                source_prefix="brief",
            ),
            _pending_file(
                store,
                pending["files"][1],
                destination=data_relative,
                sha256=data_artifact["sha256"],
                source_prefix="brief-data",
            ),
        )
        store.recover_pending_transaction(
            command_id,
            actor,
            tuple(drafts),
            prepared,
            expected_hashes={},
        )
        return CommandResult(
            "created versioned brief",
            {
                "artifact_ids": [item["artifact_id"] for item in expected_artifacts],
                "artifacts": {
                    item["artifact_id"]: item for item in expected_artifacts
                },
            },
        )
    markdown_source, json_source = Path(markdown_source), Path(json_source)
    if not markdown_source.is_file() or not markdown_source.read_text(encoding="utf-8").strip():
        raise CommandFailure("INVALID_INPUT", "brief markdown must be non-empty")
    try:
        data = json.loads(json_source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("INVALID_INPUT", "brief data must be valid JSON") from exc
    if not isinstance(data, dict) or not BRIEF_KEYS.issubset(data) or not isinstance(data["open_questions"], list):
        raise CommandFailure("INVALID_INPUT", "brief data is missing required keys")
    if data["open_questions"]:
        raise CommandFailure("INVALID_INPUT", "open_questions must be empty before PROJECT_GATE PASS")
    snapshot = store.snapshot()
    prefix = "PROJECT" if scope_type == "project" else "EPISODE"
    directory = "discussions/project" if scope_type == "project" else f"episodes/{scope_id}/00_brief"
    stem = "project_brief" if scope_type == "project" else "episode_brief"
    md_type, data_type = f"{prefix}_BRIEF", f"{prefix}_BRIEF_DATA"
    version = max(_versions(snapshot, scope_type, scope_id, md_type) | _versions(snapshot, scope_type, scope_id, data_type), default=0) + 1
    staged_md, staged_data = _staged_copy(store, markdown_source, "brief"), _staged_copy(store, json_source, "brief-data")
    md_relative = next_versioned_path(store.root, directory, stem, ".md", {version - 1})
    data_relative = next_versioned_path(store.root, directory, stem, ".json", {version - 1})
    input_artifacts = [
        item for item in snapshot["artifacts"].values()
        if item["owner_type"] == scope_type
        and item["owner_id"] == scope_id
        and item["artifact_type"] in {"DISCUSSION", "DECISION"}
        and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    input_hashes = tuple(item["sha256"] for item in input_artifacts)
    input_ids = tuple(item["artifact_id"] for item in input_artifacts)
    artifacts = (
        _artifact(md_type, scope_type, scope_id, version, md_relative, staged_md, input_hashes, input_ids=input_ids),
        _artifact(data_type, scope_type, scope_id, version, data_relative, staged_data, input_hashes, input_ids=input_ids),
    )
    replaced = [item for item in snapshot["artifacts"].values() if item["owner_type"] == scope_type and item["owner_id"] == scope_id and item["artifact_type"] in {md_type, data_type} and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}]
    affected_approvals = affected_current_approval_ids(
        snapshot,
        (item["artifact_id"] for item in replaced),
    )
    drafts = [
        *(EventDraft("ARTIFACT_SUPERSEDED", "artifact", item["artifact_id"], {"artifact_id": item["artifact_id"]}) for item in replaced),
        *(EventDraft("APPROVAL_STALE", "approval", approval_id, {"approval_id": approval_id}) for approval_id in affected_approvals),
        *(EventDraft("ARTIFACT_REGISTERED", "artifact", item["artifact_id"], {"artifact": item}) for item in artifacts),
    ]
    store.commit(command_id, actor, tuple(drafts), (PreparedFile(staged_md, md_relative), PreparedFile(staged_data, data_relative)))
    return CommandResult("created versioned brief", {"artifact_ids": [item["artifact_id"] for item in artifacts], "artifacts": {item["artifact_id"]: item for item in artifacts}})
