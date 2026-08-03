from __future__ import annotations

import json
import math
import os
import re
import uuid
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256, json_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    EventDraft,
    PreparedFile,
    ProjectManifest,
    ValidationIssue,
    ValidationReport,
    WorkflowEvent,
    record_to_dict,
)
from ai_manga_workflow.kernel.path_safety import (
    canonical_seedance_destination,
    canonical_seedance_protected_destination,
    contains_seedance_namespace,
    validate_seedance_manifest_members,
)
from ai_manga_workflow.kernel.projections import reduce_events


REGISTRY_FILES = {
    "artifacts.json": "artifacts",
    "approvals.json": "approvals",
    "repairs.json": "repairs",
    "agent_runs.json": "agent_runs",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _substantive_project(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: item
        for key, item in value.items()
        if key not in {"created_at", "updated_at"}
    }


def _initialization_stage_prefix(command_id: str) -> str:
    return f"project-init-{json_sha256(command_id)[:16]}-"


def _initialization_stage_name(command_id: str, payload: Mapping[str, Any]) -> str:
    return f"{_initialization_stage_prefix(command_id)}{json_sha256(payload)[:16]}.json"


def _manifest_matches_initialization(
    events: Sequence[Mapping[str, Any]],
    manifest: object,
) -> bool:
    initialized = [
        event.get("payload")
        for event in events
        if event.get("event_type") == "PROJECT_INITIALIZED"
    ]
    return (
        len(initialized) == 1
        and isinstance(initialized[0], dict)
        and isinstance(manifest, dict)
        and _substantive_project(manifest) == _substantive_project(initialized[0])
    )


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root.resolve()

    @property
    def event_path(self) -> Path:
        return self.root / "events" / "workflow.jsonl"

    @classmethod
    def check_initialize(
        cls,
        root: Path,
        project: ProjectManifest,
        command_id: str,
    ) -> None:
        store = cls(root)
        if not store.root.exists() or not any(store.root.iterdir()):
            return
        events = store._read_event_dicts()
        expected = record_to_dict(project)
        matching = [
            event
            for event in events
            if event.get("command_id") == command_id
            and event.get("event_type") == "PROJECT_INITIALIZED"
            and event.get("aggregate_id") == project.project_id
        ]
        if matching:
            if len(matching) != 1:
                raise CommandFailure("CONFLICT", "initialization command is incomplete or duplicated")
            actual = matching[0].get("payload", {})
            compared_keys = tuple(key for key in expected if key not in {"created_at", "updated_at"})
            if any(actual.get(key) != expected[key] for key in compared_keys):
                raise CommandFailure("CONFLICT", "command_id payload does not match initialized project")
            try:
                manifest = json.loads((store.root / "project.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise CommandFailure(
                    "EVENT_REGISTRY_DIVERGED",
                    "project manifest is missing or invalid",
                    {"path": "project.json"},
                ) from exc
            if not _manifest_matches_initialization(events, manifest):
                raise CommandFailure(
                    "EVENT_REGISTRY_DIVERGED",
                    "project manifest differs from initialized event",
                    {"path": "project.json"},
                )
            return
        if events:
            raise CommandFailure("CONFLICT", "project directory contains another event stream")

        allowed_roots = {"registry", "events", "discussions", "task_packets", "staging", "reports"}
        expected_stage_prefix = _initialization_stage_prefix(command_id)
        expected_intent_name = f"{json_sha256(command_id)}.json"
        staged_manifest_count = 0
        for child in store.root.iterdir():
            if child.name == "project.json":
                try:
                    actual = json.loads(child.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise CommandFailure("CONFLICT", "recoverable project manifest is invalid") from exc
                compared_keys = tuple(key for key in expected if key not in {"created_at", "updated_at"})
                if any(actual.get(key) != expected[key] for key in compared_keys):
                    raise CommandFailure("CONFLICT", "recoverable project manifest differs")
            elif child.name not in allowed_roots:
                raise CommandFailure("CONFLICT", "project directory is not a recoverable scaffold")
        for path in store.root.rglob("*"):
            if not path.is_file() or path == store.root / "project.json":
                continue
            relative = path.relative_to(store.root)
            if relative.parts[0] == "staging" and path.name.startswith("project-init-"):
                if not path.name.startswith(expected_stage_prefix):
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable scaffold belongs to a different initialization command",
                    )
                try:
                    staged = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise CommandFailure("CONFLICT", "recoverable staged manifest is invalid") from exc
                if not isinstance(staged, dict) or _substantive_project(staged) != _substantive_project(expected):
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable staged manifest differs from requested project",
                    )
                staged_manifest_count += 1
                if staged_manifest_count > 1:
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable scaffold contains multiple initialization attempts",
                    )
                continue
            if ".transactions" in relative.parts:
                if path.name != expected_intent_name:
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable scaffold contains a different transaction intent",
                    )
                continue
            if path == store.event_path and path.stat().st_size == 0:
                continue
            raise CommandFailure(
                "CONFLICT",
                "project directory is not a recoverable scaffold",
                {"path": relative.as_posix()},
            )

    @classmethod
    def initialize(
        cls,
        root: Path,
        project: ProjectManifest,
        command_id: str,
        actor: str,
    ) -> ProjectStore:
        store = cls(root)
        cls.check_initialize(root, project, command_id)
        if store.root.exists():
            events = store._read_event_dicts()
            matching = [
                event
                for event in events
                if (
                event.get("command_id") == command_id
                and event.get("event_type") == "PROJECT_INITIALIZED"
                )
            ]
            if matching:
                event = matching[0]
                store.commit(
                    command_id=command_id,
                    actor=actor,
                    drafts=(
                        EventDraft(
                            event_type=event["event_type"],
                            aggregate_type=event["aggregate_type"],
                            aggregate_id=event["aggregate_id"],
                            payload=event["payload"],
                        ),
                    ),
                )
                return store

        store.root.mkdir(parents=True, exist_ok=True)
        for relative in ("registry", "events", "discussions", "task_packets", "staging", "reports"):
            (store.root / relative).mkdir(exist_ok=True)

        project_payload = record_to_dict(project)
        persisted_path = store.root / "project.json"
        if persisted_path.is_file():
            project_payload = json.loads(persisted_path.read_text(encoding="utf-8"))
        else:
            staged_candidates = list(
                (store.root / "staging").glob(f"{_initialization_stage_prefix(command_id)}*.json")
            )
            if staged_candidates:
                if len(staged_candidates) != 1:
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable scaffold contains multiple initialization attempts",
                    )
                try:
                    candidate_payload = json.loads(
                        staged_candidates[0].read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError) as exc:
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable staged manifest is invalid",
                    ) from exc
                if (
                    not isinstance(candidate_payload, dict)
                    or _substantive_project(candidate_payload)
                    != _substantive_project(project_payload)
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "recoverable staged manifest differs from requested project",
                    )
                project_payload = candidate_payload
        staged_manifest = (
            store.root
            / "staging"
            / _initialization_stage_name(command_id, project_payload)
        )
        if not staged_manifest.is_file():
            staged_manifest.write_text(
                json.dumps(project_payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        store.commit(
            command_id=command_id,
            actor=actor,
            drafts=(
                EventDraft(
                    event_type="PROJECT_INITIALIZED",
                    aggregate_type="project",
                    aggregate_id=project.project_id,
                    payload=project_payload,
                ),
            ),
            files=(PreparedFile(staged_manifest, "project.json"),),
        )
        return store

    def _read_event_dicts(self) -> list[dict[str, Any]]:
        if not self.event_path.exists():
            return []
        events: list[dict[str, Any]] = []
        try:
            with self.event_path.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if not line.strip():
                        continue
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise ValueError(f"line {line_number} is not an object")
                    events.append(value)
        except (json.JSONDecodeError, ValueError) as exc:
            raise CommandFailure(
                "EVENT_HASH_MISMATCH",
                "event log contains invalid JSON",
                {"path": str(self.event_path), "detail": str(exc)},
            ) from exc
        return events

    @staticmethod
    def _as_event(value: dict[str, Any]) -> WorkflowEvent:
        return WorkflowEvent(**value)

    def _destination(self, relative_destination: str) -> Path:
        destination = (self.root / relative_destination).resolve()
        if not destination.is_relative_to(self.root) or destination == self.root:
            raise CommandFailure(
                "OUTPUT_SCOPE_VIOLATION",
                "destination must be beneath the project root",
                {"destination": relative_destination},
            )
        return destination

    def _prepared_paths(self, files: Sequence[PreparedFile]) -> list[tuple[PreparedFile, Path, Path]]:
        staging_root = (self.root / "staging").resolve()
        prepared_paths: list[tuple[PreparedFile, Path, Path]] = []
        seen_sources: set[Path] = set()
        seen_destinations: set[Path] = set()
        for prepared in files:
            source = prepared.source.resolve()
            if not source.is_relative_to(staging_root) or source == staging_root:
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "prepared source must be beneath project staging",
                    {"path": str(prepared.source)},
                )
            raw_destination = prepared.relative_destination
            raw_parts = raw_destination.replace("\\", "/").split("/")
            if (
                not raw_destination
                or Path(raw_destination).is_absolute()
                or any(part in {"", ".", ".."} for part in raw_parts)
            ):
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "destination must be a canonical relative path",
                    {"destination": raw_destination},
                )
            destination = self._destination(prepared.relative_destination)
            relative = destination.relative_to(self.root)
            if raw_destination != relative.as_posix():
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "destination must be a canonical relative path",
                    {"destination": raw_destination},
                )
            is_project_manifest = relative.as_posix().casefold() == "project.json"
            if is_project_manifest and raw_destination != "project.json":
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "project.json must use its reserved canonical spelling",
                    {"destination": raw_destination},
                )
            is_task_packet = (
                relative.parts[:1] == ("task_packets",)
                and relative.name == "task.json"
            )
            is_task_packet_skill_snapshot = (
                len(relative.parts) >= 4
                and relative.parts[0] == "task_packets"
                and relative.parts[2] == "skill"
            )
            try:
                is_seedance_package = (
                    canonical_seedance_destination(relative.as_posix())
                    == relative.as_posix()
                )
            except ValueError:
                is_seedance_package = False
            claims_seedance_namespace = contains_seedance_namespace(
                relative.as_posix()
            )
            try:
                is_seedance_protected_destination = (
                    canonical_seedance_protected_destination(
                        relative.as_posix()
                    )
                    == relative.as_posix()
                )
            except ValueError:
                is_seedance_protected_destination = False
            if claims_seedance_namespace and not is_seedance_protected_destination:
                raise CommandFailure(
                    "OUTPUT_SCOPE_VIOLATION",
                    "Seedance destination is unsafe or non-canonical",
                    {"destination": prepared.relative_destination},
                )
            if not is_project_manifest and not is_task_packet and not is_task_packet_skill_snapshot and not is_seedance_package:
                if relative.parts[0].casefold() in {"events", "registry", "staging"} or not any(
                    re.search(r"\.v\d+(?:\.|$)", part) for part in relative.parts
                ):
                    raise CommandFailure(
                        "OUTPUT_SCOPE_VIOLATION",
                        "formal destination must be versioned",
                        {"destination": prepared.relative_destination},
                    )
            if source in seen_sources:
                raise CommandFailure(
                    "INVALID_INPUT",
                    "prepared source is duplicated",
                    {"path": str(prepared.source)},
                )
            if destination in seen_destinations:
                raise CommandFailure(
                    "INVALID_INPUT",
                    "prepared destination is duplicated",
                    {"destination": prepared.relative_destination},
                )
            seen_sources.add(source)
            seen_destinations.add(destination)
            prepared_paths.append((prepared, source, destination))
        return prepared_paths

    def _command_events(
        self,
        events: Sequence[dict[str, Any]],
        command_id: str,
    ) -> list[WorkflowEvent]:
        return [self._as_event(event) for event in events if event.get("command_id") == command_id]

    @staticmethod
    def _draft_matches_event(draft: EventDraft, event: dict[str, Any]) -> bool:
        return (
            event.get("event_type") == draft.event_type
            and event.get("aggregate_type") == draft.aggregate_type
            and event.get("aggregate_id") == draft.aggregate_id
            and event.get("payload") == draft.payload
        )

    def _intent_path(self, command_id: str) -> Path:
        return self.root / "staging" / ".transactions" / f"{json_sha256(command_id)}.json"

    @staticmethod
    def _intent_drafts(intent: dict[str, Any]) -> tuple[EventDraft, ...]:
        raw_drafts = intent.get("drafts")
        if not isinstance(raw_drafts, list) or not raw_drafts:
            raise CommandFailure("CONFLICT", "transaction intent is invalid")
        drafts: list[EventDraft] = []
        for raw in raw_drafts:
            if (
                not isinstance(raw, dict)
                or set(raw)
                != {
                    "event_type",
                    "aggregate_type",
                    "aggregate_id",
                    "payload",
                }
                or not all(
                    isinstance(raw.get(key), str) and raw[key]
                    for key in (
                        "event_type",
                        "aggregate_type",
                        "aggregate_id",
                    )
                )
                or not isinstance(raw.get("payload"), dict)
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "transaction intent is invalid",
                )
            json_sha256(raw)
            drafts.append(EventDraft(**raw))
        return tuple(drafts)

    @staticmethod
    def _artifact_from_draft(
        draft: EventDraft,
    ) -> dict[str, Any] | None:
        if draft.event_type != "ARTIFACT_REGISTERED":
            return None
        artifact = draft.payload.get("artifact")
        if (
            draft.aggregate_type != "artifact"
            or not isinstance(artifact, dict)
            or set(artifact) != set(ArtifactRecord.__dataclass_fields__)
        ):
            raise CommandFailure(
                "CONFLICT",
                "artifact registration draft is invalid",
            )
        try:
            record = ArtifactRecord(**artifact)
        except (TypeError, ValueError) as exc:
            raise CommandFailure(
                "CONFLICT",
                "artifact registration draft is invalid",
            ) from exc
        path_versions = {
            int(match.group(1))
            for part in Path(record.relative_path).parts
            for match in re.finditer(
                r"(?:^|[._-])v(\d+)(?=$|[._-])",
                part,
                flags=re.IGNORECASE,
            )
        }
        if (
            draft.aggregate_id != record.artifact_id
            or not record.artifact_id
            or re.fullmatch(r"[A-Z][A-Z0-9_]*", record.artifact_type)
            is None
            or record.owner_type not in {"project", "episode", "segment"}
            or not record.owner_id
            or type(record.version) is not int
            or record.version < 1
            or not record.relative_path
            or (
                path_versions
                and path_versions != {record.version}
            )
            or re.fullmatch(r"[0-9a-f]{64}", record.sha256) is None
            or type(record.byte_size) is not int
            or record.byte_size < 0
            or not isinstance(record.media_metadata, dict)
            or (
                record.producer_run_id is not None
                and not isinstance(record.producer_run_id, str)
            )
            or not isinstance(
                record.input_artifact_hashes,
                (list, tuple),
            )
            or any(
                re.fullmatch(r"[0-9a-f]{64}", value) is None
                for value in record.input_artifact_hashes
                if isinstance(value, str)
            )
            or any(
                not isinstance(value, str)
                for value in record.input_artifact_hashes
            )
            or not isinstance(record.created_at, str)
            or not record.created_at
            or not isinstance(
                record.input_artifact_ids,
                (list, tuple),
            )
            or any(
                not isinstance(value, str)
                for value in record.input_artifact_ids
            )
        ):
            raise CommandFailure(
                "CONFLICT",
                "artifact registration draft is invalid",
            )
        return artifact

    @staticmethod
    def _intent_artifact_bindings(
        drafts: Sequence[EventDraft],
    ) -> dict[tuple[str, str], int | None]:
        bindings: dict[tuple[str, str], int | None] = {}
        for draft in drafts:
            if draft.event_type == "AGENT_RUN_RECORDED":
                run = draft.payload.get("agent_run")
                if isinstance(run, dict):
                    task_packet_path = run.get("task_packet_path")
                    packet_hash = run.get("packet_sha256")
                    if isinstance(
                        task_packet_path,
                        str,
                    ) and isinstance(packet_hash, str):
                        bindings[
                            (task_packet_path, packet_hash)
                        ] = None
                    skill_inputs = run.get("skill_inputs", ())
                    skill_hashes = run.get("skill_input_hashes", {})
                    if isinstance(skill_inputs, list) and isinstance(skill_hashes, dict):
                        for relative_path in skill_inputs:
                            skill_hash = skill_hashes.get(relative_path)
                            if isinstance(relative_path, str) and isinstance(skill_hash, str):
                                bindings[(relative_path, skill_hash)] = None
            artifact = ProjectStore._artifact_from_draft(draft)
            if artifact is None:
                continue
            relative_path = artifact.get("relative_path")
            artifact_hash = artifact.get("sha256")
            if isinstance(relative_path, str) and isinstance(
                artifact_hash,
                str,
            ):
                bindings[(relative_path, artifact_hash)] = artifact[
                    "byte_size"
                ]
            metadata = artifact.get("media_metadata", {})
            package_root = metadata.get("package_root")
            formal_files = metadata.get(
                "formal_package_manifest",
                {},
            ).get("files")
            if not isinstance(package_root, str) or not isinstance(
                formal_files,
                dict,
            ):
                continue
            try:
                members = validate_seedance_manifest_members(
                    list(formal_files)
                )
            except ValueError:
                continue
            for filename in members:
                expected_hash = formal_files[filename]
                if (
                    isinstance(expected_hash, str)
                ):
                    bindings[
                        (
                            f"{package_root.rstrip('/')}/{filename}",
                            expected_hash,
                        )
                    ] = None
        return bindings

    def _validated_intent(
        self,
        intent_path: Path,
        *,
        current_events: Sequence[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        try:
            intent = json.loads(intent_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandFailure(
                "CONFLICT",
                "transaction intent is invalid",
            ) from exc
        if (
            not isinstance(intent, dict)
            or set(intent)
            != {
                "command_id",
                "actor",
                "drafts",
                "files",
                "expected_hashes",
            }
            or not isinstance(intent.get("command_id"), str)
            or not intent["command_id"]
            or not isinstance(intent.get("actor"), str)
            or not intent["actor"]
            or not isinstance(intent.get("files"), list)
            or not intent["files"]
            or not isinstance(intent.get("expected_hashes"), dict)
            or intent_path.resolve()
            != self._intent_path(intent["command_id"]).resolve()
        ):
            raise CommandFailure(
                "CONFLICT",
                "transaction intent is invalid",
            )
        drafts = self._intent_drafts(intent)
        prepared: list[PreparedFile] = []
        file_specs: list[tuple[dict[str, Any], Path, Path]] = []
        for spec in intent["files"]:
            if (
                not isinstance(spec, dict)
                or set(spec) != {"source", "destination", "sha256"}
                or not isinstance(spec.get("source"), str)
                or not isinstance(spec.get("destination"), str)
                or not isinstance(spec.get("sha256"), str)
                or re.fullmatch(r"[0-9a-f]{64}", spec["sha256"]) is None
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "transaction intent is invalid",
                )
            source = self._destination(spec["source"])
            destination = self._destination(spec["destination"])
            prepared.append(
                PreparedFile(source, spec["destination"])
            )
            file_specs.append((spec, source, destination))
        prepared_paths = self._prepared_paths(prepared)
        if any(
            source != expected_source
            or destination != expected_destination
            for (
                (_, source, destination),
                (_, expected_source, expected_destination),
            ) in zip(file_specs, prepared_paths, strict=True)
        ):
            raise CommandFailure(
                "CONFLICT",
                "transaction intent is invalid",
            )
        bindings = self._intent_artifact_bindings(drafts)
        current_artifact_bindings = {
            (artifact["relative_path"], artifact["sha256"])
            for artifact in reduce_events(current_events or ())[
                "artifacts"
            ].values()
            if artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        }
        initialized = any(
            draft.event_type == "PROJECT_INITIALIZED"
            and draft.aggregate_type == "project"
            for draft in drafts
        )
        for spec, source, destination in file_specs:
            source_valid = (
                source.is_file()
                and file_sha256(source) == spec["sha256"]
            )
            destination_valid = (
                destination.is_file()
                and file_sha256(destination) == spec["sha256"]
            )
            if not source_valid and not destination_valid:
                raise CommandFailure(
                    "CONFLICT",
                    "transaction intent payload is unavailable or changed",
                )
            binding_key = (
                spec["destination"],
                spec["sha256"],
            )
            if (
                binding_key not in bindings
                and binding_key not in current_artifact_bindings
            ):
                if not (
                    spec["destination"] == "project.json"
                    and initialized
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "transaction file is not bound to an event artifact",
                    )
                manifest_path = source if source_valid else destination
                try:
                    manifest = json.loads(
                        manifest_path.read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError) as exc:
                    raise CommandFailure(
                        "CONFLICT",
                        "transaction project manifest is invalid",
                    ) from exc
                initialization = next(
                    draft
                    for draft in drafts
                    if draft.event_type == "PROJECT_INITIALIZED"
                    and draft.aggregate_type == "project"
                )
                if json_sha256(manifest) != json_sha256(
                    initialization.payload
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "transaction project manifest differs from its event",
                    )
            expected_size = bindings.get(binding_key)
            bound_path = source if source_valid else destination
            if (
                expected_size is not None
                and bound_path.stat().st_size != expected_size
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "transaction file size differs from its event artifact",
                )
        for relative_path, expected_hash in intent[
            "expected_hashes"
        ].items():
            if (
                not isinstance(relative_path, str)
                or not isinstance(expected_hash, str)
                or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "transaction expected hashes are invalid",
                )
            current_path = self._destination(relative_path)
            if (
                not current_path.is_file()
                or file_sha256(current_path) != expected_hash
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "transaction expected input changed",
                )
        events = list(
            current_events
            if current_events is not None
            else self._read_event_dicts()
        )
        snapshot = reduce_events(events)
        known_artifact_ids = set(snapshot["artifacts"])
        for draft in drafts:
            artifact = self._artifact_from_draft(draft)
            if artifact is None:
                continue
            artifact_id = artifact["artifact_id"]
            if artifact_id in known_artifact_ids:
                raise CommandFailure(
                    "CONFLICT",
                    "artifact_id already exists",
                    {"artifact_id": artifact_id},
                )
            owner_type = artifact["owner_type"]
            owner_id = artifact["owner_id"]
            if (
                owner_type == "project"
                and (
                    snapshot["project"] is None
                    or snapshot["project"].get("project_id")
                    != owner_id
                )
            ) or (
                owner_type == "episode"
                and owner_id not in snapshot["episodes"]
            ) or (
                owner_type == "segment"
                and owner_id not in snapshot["segments"]
            ):
                raise CommandFailure(
                    "INVALID_INPUT",
                    "artifact owner does not exist",
                    {
                        "owner_type": owner_type,
                        "owner_id": owner_id,
                    },
                )
            known_artifact_ids.add(artifact_id)
        existing = [
            event
            for event in events
            if event.get("command_id") == intent["command_id"]
        ]
        if (
            any(event.get("actor") != intent["actor"] for event in existing)
            or len(existing) > len(drafts)
            or any(
                not self._draft_matches_event(drafts[index], event)
                for index, event in enumerate(existing)
            )
            or (
                existing
                and len(existing) < len(drafts)
                and events[-len(existing) :] != existing
            )
        ):
            raise CommandFailure(
                "CONFLICT",
                "transaction intent does not match event state",
            )
        self._check_domain_preconditions(
            events,
            drafts[len(existing) :],
        )
        return intent

    def pending_transaction(self, command_id: str) -> dict[str, Any] | None:
        intent_path = self._intent_path(command_id)
        if not intent_path.is_file():
            return None
        intent = self._validated_intent(intent_path)
        if intent["command_id"] != command_id:
            raise CommandFailure("CONFLICT", "transaction intent is invalid")
        return intent

    def recover_pending_transaction(
        self,
        command_id: str,
        actor: str,
        drafts: Sequence[EventDraft],
        files: Sequence[PreparedFile] = (),
        expected_hashes: Mapping[str, str] | None = None,
    ) -> list[WorkflowEvent]:
        intent = self.pending_transaction(command_id)
        if intent is None:
            raise CommandFailure("CONFLICT", "command has no pending transaction")
        if intent.get("actor") != actor:
            raise CommandFailure("CONFLICT", "pending transaction belongs to another actor")
        return self.commit(
            command_id,
            actor,
            drafts,
            files,
            expected_hashes=expected_hashes,
        )

    def _check_domain_preconditions(
        self,
        current_events: Sequence[dict[str, Any]],
        drafts: Sequence[EventDraft],
    ) -> None:
        snapshot = reduce_events(current_events)
        episodes = snapshot["episodes"]
        for draft in drafts:
            if draft.event_type != "AGENT_RUN_RECORDED":
                continue
            run = draft.payload.get("agent_run", {})
            if (
                run.get("task_type") != "storyboard_redraw"
                or run.get("result_status") != "COMPLETED"
            ):
                continue
            locked_ids = run.get("locked_input_artifact_ids", {})
            locked_hashes = run.get("locked_input_hashes", {})
            for relative_path, artifact_id in locked_ids.items():
                artifact = snapshot["artifacts"].get(artifact_id)
                if (
                    artifact is None
                    or artifact.get("status")
                    in {"STALE", "SUPERSEDED", "REJECTED"}
                    or artifact.get("relative_path") != relative_path
                    or artifact.get("sha256") != locked_hashes.get(relative_path)
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "locked input artifact is no longer current",
                        {
                            "artifact_id": artifact_id,
                            "path": relative_path,
                        },
                    )
        for draft in drafts:
            if draft.event_type == "PROJECT_INITIALIZED":
                if snapshot["project"] is not None:
                    raise CommandFailure("CONFLICT", "project is already initialized")
                snapshot["project"] = dict(draft.payload)
            elif draft.event_type == "EPISODE_CREATED":
                episode_id = draft.aggregate_id
                if draft.payload.get("episode_id") != episode_id:
                    raise CommandFailure(
                        "INVALID_INPUT",
                        "episode aggregate_id must match payload episode_id",
                    )
                if episode_id in episodes:
                    raise CommandFailure("CONFLICT", "episode_id already exists", {"episode_id": episode_id})
                expected_number = 1 + max(
                    (int(episode.get("episode_number", 0)) for episode in episodes.values()),
                    default=0,
                )
                actual_number = draft.payload.get("episode_number")
                if actual_number != expected_number:
                    raise CommandFailure(
                        "CONFLICT",
                        "episode_number changed before commit",
                        {"expected": expected_number, "actual": actual_number},
                    )
                episodes[episode_id] = dict(draft.payload)
            elif draft.event_type == "STORYBOARD_REDRAW_RESERVED":
                segment_id = draft.payload.get(
                    "segment_id", draft.aggregate_id
                )
                segment = snapshot["segments"].get(segment_id)
                mode = draft.payload.get("mode")
                panel_id = draft.payload.get("panel_id")
                user_authorized = draft.payload.get("user_authorized")
                if (
                    segment is None
                    or mode not in {"panel", "full"}
                    or not isinstance(user_authorized, bool)
                    or not isinstance(draft.payload.get("automatic"), bool)
                    or draft.payload.get("automatic") is user_authorized
                ):
                    raise CommandFailure(
                        "INVALID_INPUT", "redraw reservation payload is invalid"
                    )
                current_full = int(
                    segment.get("full_auto_redraws_used", 0)
                )
                current_panels = dict(
                    segment.get("panel_auto_redraws_used", {})
                )
                if mode == "full":
                    used = current_full
                    expected_full = current_full + 1
                    expected_panels = current_panels
                else:
                    if not isinstance(panel_id, str) or not panel_id.strip():
                        raise CommandFailure(
                            "INVALID_INPUT",
                            "panel redraw reservation requires panel_id",
                        )
                    used = int(current_panels.get(panel_id, 0))
                    expected_full = current_full
                    expected_panels = {
                        **current_panels,
                        panel_id: used + 1,
                    }
                if used >= 2 and not user_authorized:
                    raise CommandFailure(
                        "REDRAW_AUTHORIZATION_REQUIRED",
                        "automatic storyboard redraw limit reached",
                        {
                            "mode": mode,
                            "panel_id": panel_id,
                            "used": used,
                        },
                    )
                if (
                    draft.payload.get("full_auto_redraws_used")
                    != expected_full
                    or draft.payload.get("panel_auto_redraws_used")
                    != expected_panels
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "redraw counters changed before reservation commit",
                    )
                segment["full_auto_redraws_used"] = expected_full
                segment["panel_auto_redraws_used"] = expected_panels
            elif draft.event_type == "ARTIFACT_SUPERSEDED":
                artifact_id = draft.payload.get(
                    "artifact_id", draft.aggregate_id
                )
                artifact = snapshot["artifacts"].get(artifact_id)
                if (
                    artifact is None
                    or artifact.get("status")
                    in {"STALE", "SUPERSEDED", "REJECTED"}
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "artifact supersede target is no longer current",
                        {"artifact_id": artifact_id},
                    )
                artifact["status"] = "SUPERSEDED"
            elif draft.event_type == "ARTIFACT_REGISTERED":
                artifact = self._artifact_from_draft(draft)
                if artifact is None:
                    raise CommandFailure(
                        "INVALID_INPUT",
                        "artifact registration payload is invalid",
                    )
                artifact_id = artifact["artifact_id"]
                owner_type = artifact.get("owner_type")
                owner_id = artifact.get("owner_id")
                artifact_type = artifact.get("artifact_type")
                version = artifact.get("version")
                relative_path = artifact.get("relative_path")
                if (
                    artifact_id in snapshot["artifacts"]
                    or not isinstance(version, int)
                    or not isinstance(relative_path, str)
                    or any(
                        item.get("owner_type") == owner_type
                        and item.get("owner_id") == owner_id
                        and item.get("artifact_type") == artifact_type
                        and item.get("version") == version
                        and item.get("relative_path") == relative_path
                        for item in snapshot["artifacts"].values()
                    )
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "artifact version or path is already claimed",
                        {
                            "artifact_id": artifact_id,
                            "version": version,
                            "relative_path": relative_path,
                        },
                    )
                if artifact_type == "SEEDANCE_TASK":
                    segment = snapshot["segments"].get(owner_id)
                    metadata = artifact.get("media_metadata", {})
                    package_root = metadata.get("package_root")
                    expected_root = (
                        f"episodes/{segment.get('episode_id')}/05_seedance_tasks/"
                        f"{owner_id}/v{version:02d}"
                        if owner_type == "segment" and segment else None
                    )
                    manifest = metadata.get("formal_package_manifest", {}).get("files")
                    try:
                        manifest_members = validate_seedance_manifest_members(
                            list(manifest) if isinstance(manifest, dict) else None
                        )
                    except ValueError:
                        manifest_members = ()
                    if (
                        package_root != expected_root
                        or relative_path != f"{expected_root}/Seedance提示词.txt"
                        or not isinstance(manifest, dict)
                        or len(manifest_members) != len(manifest)
                        or any(
                            item.get("artifact_type") == "SEEDANCE_TASK"
                            and item.get("owner_type") == owner_type
                            and item.get("owner_id") == owner_id
                            and item.get("version") == version
                            for item in snapshot["artifacts"].values()
                        )
                    ):
                        raise CommandFailure("CONFLICT", "Seedance task version or package root is already claimed")
                snapshot["artifacts"][artifact_id] = dict(artifact)

    @contextmanager
    def _lock(self):
        if not self.root.is_dir():
            raise CommandFailure("INVALID_INPUT", "project is not initialized", {"project": str(self.root)})
        lock_path = self.root / ".project.lock"
        try:
            lock_handle = lock_path.open("x", encoding="utf-8")
        except FileExistsError as exc:
            raise CommandFailure("PROJECT_LOCKED", "project is locked", {"path": str(lock_path)}) from exc
        try:
            with lock_handle:
                lock_handle.write(f"{os.getpid()}\n")
                lock_handle.flush()
                os.fsync(lock_handle.fileno())
            yield
        finally:
            if lock_path.exists():
                lock_path.unlink()

    def commit(
        self,
        command_id: str,
        actor: str,
        drafts: Sequence[EventDraft],
        files: Sequence[PreparedFile] = (),
        expected_hashes: Mapping[str, str] | None = None,
    ) -> list[WorkflowEvent]:
        if not command_id.strip():
            raise CommandFailure("INVALID_INPUT", "command_id is required")
        if files and not drafts:
            raise CommandFailure("INVALID_INPUT", "files require at least one event draft")
        if not drafts:
            return []
        draft_dicts = [record_to_dict(draft) for draft in drafts]
        for draft_dict in draft_dicts:
            json_sha256(draft_dict)
        prepared_paths = self._prepared_paths(files)
        if any(
            prepared.relative_destination.casefold() == "project.json"
            for prepared, _, _ in prepared_paths
        ) and not (
            len(drafts) == 1
            and drafts[0].event_type == "PROJECT_INITIALIZED"
            and drafts[0].aggregate_type == "project"
        ):
            raise CommandFailure(
                "OUTPUT_SCOPE_VIOLATION",
                "project.json is reserved for project initialization",
            )
        intent_path = self._intent_path(command_id)
        event_temporary: Path | None = None

        with self._lock():
            current_events = self._read_event_dicts()
            existing_dicts = [event for event in current_events if event.get("command_id") == command_id]
            if len(existing_dicts) > len(drafts) or any(
                not self._draft_matches_event(drafts[index], event)
                for index, event in enumerate(existing_dicts)
            ):
                raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
            if existing_dicts and len(existing_dicts) < len(drafts):
                if current_events[-len(existing_dicts):] != existing_dicts:
                    raise CommandFailure("CONFLICT", "partial command is no longer recoverable")
            if len(existing_dicts) == len(drafts):
                if any(draft.event_type == "PROJECT_INITIALIZED" for draft in drafts):
                    try:
                        manifest = json.loads(
                            (self.root / "project.json").read_text(encoding="utf-8")
                        )
                    except (OSError, json.JSONDecodeError) as exc:
                        raise CommandFailure(
                            "EVENT_REGISTRY_DIVERGED",
                            "project manifest is missing or invalid",
                            {"path": "project.json"},
                        ) from exc
                    if not _manifest_matches_initialization(current_events, manifest):
                        raise CommandFailure(
                            "EVENT_REGISTRY_DIVERGED",
                            "project manifest differs from initialized event",
                            {"path": "project.json"},
                        )
                snapshot = reduce_events(current_events)
                self._write_projections(snapshot)
                if intent_path.exists():
                    intent_path.unlink()
                return [self._as_event(event) for event in existing_dicts]

            remaining_drafts = drafts[len(existing_dicts):]
            self._check_domain_preconditions(current_events, remaining_drafts)

            project_files = [
                (source, destination)
                for prepared, source, destination in prepared_paths
                if prepared.relative_destination.casefold() == "project.json"
            ]
            if project_files:
                source, destination = project_files[0]
                manifest_source = source if source.is_file() else destination
                try:
                    staged_project = json.loads(manifest_source.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise CommandFailure(
                        "CONFLICT",
                        "prepared project manifest is missing or invalid",
                    ) from exc
                if (
                    not isinstance(staged_project, dict)
                    or json_sha256(staged_project) != json_sha256(drafts[0].payload)
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "prepared project manifest does not match initialization event",
                    )

            if expected_hashes is not None:
                for relative_path, expected_hash in expected_hashes.items():
                    current_path = self._destination(relative_path)
                    actual_hash = file_sha256(current_path) if current_path.is_file() else ""
                    if actual_hash != expected_hash:
                        raise CommandFailure(
                            "CONFLICT",
                            "an expected input hash changed",
                            {
                                "path": relative_path,
                                "expected_hash": expected_hash,
                                "actual_hash": actual_hash,
                            },
                        )

            previous_hash = current_events[-1]["event_hash"] if current_events else ""
            new_event_dicts: list[dict[str, Any]] = []
            new_event_lines: list[bytes] = []
            for draft in remaining_drafts:
                event_without_hash = {
                    "event_id": str(uuid.uuid4()),
                    "event_type": draft.event_type,
                    "aggregate_type": draft.aggregate_type,
                    "aggregate_id": draft.aggregate_id,
                    "occurred_at": _now(),
                    "actor": actor,
                    "command_id": command_id,
                    "payload": draft.payload,
                    "previous_event_hash": previous_hash,
                }
                event = {**event_without_hash, "event_hash": json_sha256(event_without_hash)}
                new_event_lines.append(
                    (
                        json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                        + "\n"
                    ).encode("utf-8")
                )
                new_event_dicts.append(event)
                previous_hash = event["event_hash"]

            stored_intent: dict[str, Any] | None = None
            if intent_path.exists():
                stored_intent = self._validated_intent(
                    intent_path,
                    current_events=current_events,
                )
            expected_file_specs: list[dict[str, str]] = []
            for prepared, source, destination in prepared_paths:
                source_relative = source.relative_to(self.root).as_posix()
                stored_spec = next(
                    (
                        spec
                        for spec in (stored_intent or {}).get("files", [])
                        if spec.get("source") == source_relative
                        and spec.get("destination") == prepared.relative_destination
                    ),
                    None,
                )
                if source.is_file():
                    source_hash = file_sha256(source)
                    if stored_spec is not None and stored_spec.get("sha256") != source_hash:
                        raise CommandFailure("CONFLICT", "staged source changed after transaction intent")
                elif stored_spec is not None:
                    source_hash = stored_spec["sha256"]
                else:
                    raise CommandFailure(
                        "ARTIFACT_MISSING",
                        "prepared source file is missing",
                        {"path": str(source)},
                    )
                if destination.exists() and (
                    not destination.is_file() or file_sha256(destination) != source_hash
                ):
                    raise CommandFailure(
                        "CONFLICT",
                        "destination already exists with different content",
                        {"path": prepared.relative_destination},
                    )
                if not source.exists() and not destination.is_file():
                    raise CommandFailure(
                        "ARTIFACT_MISSING",
                        "prepared source and recovery destination are missing",
                        {"path": str(source)},
                    )
                expected_file_specs.append(
                    {
                        "source": source_relative,
                        "destination": prepared.relative_destination,
                        "sha256": source_hash,
                    }
                )

            if expected_file_specs:
                intent_bindings = self._intent_artifact_bindings(
                    drafts
                )
                current_snapshot_for_bindings = reduce_events(
                    current_events
                )
                registered_bindings = {
                    (
                        artifact["relative_path"],
                        artifact["sha256"],
                    )
                    for artifact in current_snapshot_for_bindings[
                        "artifacts"
                    ].values()
                    if artifact.get("status")
                    not in {"STALE", "SUPERSEDED", "REJECTED"}
                }
                initializes_project = any(
                    draft.event_type == "PROJECT_INITIALIZED"
                    and draft.aggregate_type == "project"
                    for draft in drafts
                )
                if any(
                    (
                        spec["destination"],
                        spec["sha256"],
                    )
                    not in intent_bindings
                    and (
                        spec["destination"],
                        spec["sha256"],
                    )
                    not in registered_bindings
                    and not (
                        spec["destination"] == "project.json"
                        and initializes_project
                    )
                    for spec in expected_file_specs
                ):
                    raise CommandFailure(
                        "INVALID_INPUT",
                        "prepared file is not bound to an event artifact",
                    )

            intended = {
                "command_id": command_id,
                "actor": actor,
                "drafts": draft_dicts,
                "files": expected_file_specs,
                "expected_hashes": dict(expected_hashes or {}),
            }
            if stored_intent is not None and stored_intent != intended:
                raise CommandFailure("CONFLICT", "retry does not match transaction intent")
            if prepared_paths and stored_intent is None:
                self._write_json_atomic(intent_path, intended)

            self.event_path.parent.mkdir(parents=True, exist_ok=True)
            event_temporary = self.event_path.with_name(f".workflow.{uuid.uuid4().hex}.tmp")
            with event_temporary.open("wb") as handle:
                if self.event_path.exists():
                    existing_bytes = self.event_path.read_bytes()
                    handle.write(existing_bytes)
                    if existing_bytes and not existing_bytes.endswith(b"\n"):
                        handle.write(b"\n")
                for line in new_event_lines:
                    handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())

            try:
                for (
                    (prepared, source, destination),
                    expected_spec,
                ) in zip(
                    prepared_paths,
                    expected_file_specs,
                    strict=True,
                ):
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination_exists = destination.exists()
                    if destination_exists and (
                        not destination.is_file()
                        or file_sha256(destination)
                        != expected_spec["sha256"]
                    ):
                        raise CommandFailure(
                            "CONFLICT",
                            "destination already exists with different content",
                            {
                                "path": prepared.relative_destination
                            },
                        )
                    if source.exists():
                        if destination_exists:
                            source.unlink()
                        else:
                            os.replace(source, destination)
                    elif not destination_exists:
                        raise CommandFailure(
                            "ARTIFACT_MISSING",
                            "prepared source and recovery destination are missing",
                            {"path": str(source)},
                        )
                os.replace(event_temporary, self.event_path)
                event_temporary = None
                all_events = [*current_events, *new_event_dicts]
                self._write_projections(reduce_events(all_events))
                if intent_path.exists():
                    intent_path.unlink()
                return [
                    self._as_event(event)
                    for event in all_events
                    if event.get("command_id") == command_id
                ]
            finally:
                if event_temporary is not None and event_temporary.exists():
                    event_temporary.unlink()

    def restore_committed_command(
        self,
        command_id: str,
        actor: str,
    ) -> list[WorkflowEvent]:
        existing = [
            event
            for event in self._read_event_dicts()
            if event.get("command_id") == command_id
        ]
        if not existing:
            raise CommandFailure(
                "CONFLICT",
                "command_id has no committed events to restore",
            )
        if any(event.get("actor") != actor for event in existing):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used by a different actor",
            )
        for event in existing:
            if event.get("event_type") == "ARTIFACT_REGISTERED":
                artifact = event.get("payload", {}).get("artifact")
                if not isinstance(artifact, dict):
                    raise CommandFailure("CONFLICT", "registered artifact event is invalid")
                path = self._destination(artifact.get("relative_path", ""))
                if not path.is_file():
                    raise CommandFailure(
                        "ARTIFACT_MISSING",
                        "registered artifact is missing during command replay",
                        {"artifact_id": artifact.get("artifact_id")},
                    )
                if file_sha256(path) != artifact.get("sha256"):
                    raise CommandFailure(
                        "ARTIFACT_HASH_MISMATCH",
                        "registered artifact bytes changed during command replay",
                        {"artifact_id": artifact.get("artifact_id")},
                    )
            elif event.get("event_type") == "AGENT_RUN_RECORDED":
                run = event.get("payload", {}).get("agent_run")
                if not isinstance(run, dict) or not run.get("packet_sha256"):
                    continue
                packet_path = self._destination(run.get("task_packet_path", ""))
                if (
                    not packet_path.is_file()
                    or file_sha256(packet_path) != run["packet_sha256"]
                ):
                    raise CommandFailure(
                        "TASK_PACKET_STALE",
                        "task packet is missing or changed during command replay",
                        {"run_id": run.get("run_id")},
                    )
        drafts = tuple(
            EventDraft(
                event["event_type"],
                event["aggregate_type"],
                event["aggregate_id"],
                event["payload"],
            )
            for event in existing
        )
        return self.commit(command_id, actor, drafts)

    def snapshot(self) -> dict[str, Any]:
        return reduce_events(self._read_event_dicts())

    @staticmethod
    def _projection_documents(snapshot: dict[str, Any]) -> dict[str, Any]:
        documents = {filename: snapshot[key] for filename, key in REGISTRY_FILES.items()}
        documents["status.json"] = {
            "project": snapshot["project"],
            "episodes": snapshot["episodes"],
            "segments": snapshot["segments"],
            "commands": snapshot["commands"],
        }
        return documents

    def _projections_match(self, snapshot: dict[str, Any]) -> bool:
        for filename, expected in self._projection_documents(
            snapshot
        ).items():
            path = self.root / "registry" / filename
            try:
                actual = json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, OSError, json.JSONDecodeError):
                return False
            if actual != expected:
                return False
        return True

    def _write_json_atomic(self, destination: Path, value: object) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)

    def _write_projections(self, snapshot: dict[str, Any]) -> None:
        for filename, document in self._projection_documents(snapshot).items():
            self._write_json_atomic(self.root / "registry" / filename, document)

    def _validated_initialized_snapshot(self) -> dict[str, Any]:
        events = self._read_event_dicts()
        if not events:
            raise CommandFailure("INVALID_INPUT", "project is not initialized", {"project": str(self.root)})
        previous_hash = ""
        for line_number, event in enumerate(events, 1):
            supplied_hash = event.get("event_hash", "")
            hash_input = {key: value for key, value in event.items() if key != "event_hash"}
            if event.get("previous_event_hash") != previous_hash or json_sha256(hash_input) != supplied_hash:
                raise CommandFailure(
                    "EVENT_HASH_MISMATCH",
                    "event hash chain does not match",
                    {"path": f"events/workflow.jsonl:{line_number}"},
                )
            previous_hash = supplied_hash
        try:
            snapshot = reduce_events(events)
        except (KeyError, TypeError, ValueError) as exc:
            raise CommandFailure(
                "EVENT_HASH_MISMATCH",
                "event payload cannot be projected",
                {"path": "events/workflow.jsonl", "detail": str(exc)},
            ) from exc
        project = snapshot.get("project")
        try:
            manifest = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError) as exc:
            raise CommandFailure(
                "EVENT_REGISTRY_DIVERGED",
                "project manifest is missing or invalid",
                {"path": "project.json"},
            ) from exc
        if (
            not isinstance(project, dict)
            or not _manifest_matches_initialization(events, manifest)
        ):
            raise CommandFailure(
                "EVENT_REGISTRY_DIVERGED",
                "project manifest differs from initialized event",
                {"path": "project.json"},
            )
        return snapshot

    def rebuild(self) -> dict[str, Any]:
        with self._lock():
            snapshot = self._validated_initialized_snapshot()
            self._write_projections(snapshot)
            return snapshot

    def validate(self) -> ValidationReport:
        errors: list[ValidationIssue] = []
        warnings: list[ValidationIssue] = []
        try:
            events = self._read_event_dicts()
        except CommandFailure as exc:
            return ValidationReport(
                errors=(ValidationIssue(exc.error_code, exc.message, "events/workflow.jsonl"),),
            )

        previous_hash = ""
        for line_number, event in enumerate(events, 1):
            path = f"events/workflow.jsonl:{line_number}"
            supplied_hash = event.get("event_hash", "")
            hash_input = {key: value for key, value in event.items() if key != "event_hash"}
            if event.get("previous_event_hash") != previous_hash or json_sha256(hash_input) != supplied_hash:
                errors.append(ValidationIssue("EVENT_HASH_MISMATCH", "event hash chain does not match", path))
            previous_hash = supplied_hash

        if errors:
            return ValidationReport(errors=tuple(errors))
        try:
            snapshot = reduce_events(events)
        except (KeyError, TypeError, ValueError) as exc:
            return ValidationReport(
                errors=(
                    ValidationIssue(
                        "EVENT_HASH_MISMATCH",
                        f"event payload cannot be projected: {exc}",
                        "events/workflow.jsonl",
                    ),
                ),
            )
        try:
            manifest = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            manifest = None
        if not _manifest_matches_initialization(events, manifest):
            errors.append(
                ValidationIssue(
                    "EVENT_REGISTRY_DIVERGED",
                    "project manifest differs from initialized event",
                    "project.json",
                )
            )
        for artifact in snapshot["artifacts"].values():
            relative_path = artifact.get("relative_path", "")
            try:
                path = self._destination(relative_path)
            except CommandFailure:
                errors.append(
                    ValidationIssue("ARTIFACT_MISSING", "registered artifact path leaves project root", relative_path)
                )
                continue
            if not path.is_file():
                errors.append(ValidationIssue("ARTIFACT_MISSING", "registered artifact is missing", relative_path))
            elif file_sha256(path) != artifact.get("sha256"):
                errors.append(
                    ValidationIssue("ARTIFACT_HASH_MISMATCH", "registered artifact hash does not match", relative_path)
                )

        current_statuses = {"DRAFT", "VALIDATED", "APPROVED"}
        redraw_counts: dict[str, dict[str, Any]] = {}
        for event in events:
            if event.get("event_type") != "STORYBOARD_REDRAW_RESERVED":
                continue
            payload = event.get("payload", {})
            segment_id = payload.get(
                "segment_id", event.get("aggregate_id")
            )
            if not isinstance(segment_id, str):
                continue
            counts = redraw_counts.setdefault(
                segment_id, {"full": 0, "panels": {}}
            )
            if payload.get("mode") == "full":
                counts["full"] += 1
            elif payload.get("mode") == "panel":
                panel_id = payload.get("panel_id")
                if isinstance(panel_id, str):
                    counts["panels"][panel_id] = (
                        counts["panels"].get(panel_id, 0) + 1
                    )
        for segment_id, segment in snapshot["segments"].items():
            expected = redraw_counts.get(
                segment_id, {"full": 0, "panels": {}}
            )
            full = segment.get("full_auto_redraws_used")
            panels = segment.get("panel_auto_redraws_used")
            valid_panels = (
                isinstance(panels, dict)
                and all(
                    isinstance(panel_id, str)
                    and panel_id
                    and isinstance(count, int)
                    and not isinstance(count, bool)
                    and count >= 0
                    for panel_id, count in panels.items()
                )
            )
            if (
                not isinstance(full, int)
                or isinstance(full, bool)
                or full < 0
                or not valid_panels
                or full != expected["full"]
                or panels != expected["panels"]
            ):
                errors.append(
                    ValidationIssue(
                        "REDRAW_COUNTER_INVALID",
                        "storyboard redraw counters are negative or inconsistent with reservation events",
                        f"registry/status.json:{segment_id}",
                    )
                )

        singleton_segment_types = {
            "STORYBOARD_GRID",
            "SEEDANCE_PROMPT",
            "SEEDANCE_PROMPT_REVIEW",
            "SEEDANCE_TASK",
        }
        current_by_segment_type: dict[
            tuple[str, str], list[dict[str, Any]]
        ] = {}
        for artifact in snapshot["artifacts"].values():
            if (
                artifact.get("status") not in current_statuses
                or artifact.get("owner_type") != "segment"
                or artifact.get("artifact_type")
                not in singleton_segment_types
            ):
                continue
            key = (
                str(artifact.get("owner_id", "")),
                str(artifact.get("artifact_type", "")),
            )
            current_by_segment_type.setdefault(key, []).append(artifact)
        for (segment_id, artifact_type), artifacts in (
            current_by_segment_type.items()
        ):
            if len(artifacts) > 1:
                errors.append(
                    ValidationIssue(
                        "DUPLICATE_CURRENT_ARTIFACT",
                        "multiple current artifacts share one segment and singleton artifact type",
                        (
                            f"registry/artifacts.json:{segment_id}:"
                            f"{artifact_type}"
                        ),
                    )
                )

        for review in snapshot["artifacts"].values():
            if (
                review.get("artifact_type")
                != "SEEDANCE_PROMPT_REVIEW"
                or review.get("status") not in current_statuses
                or review.get("owner_type") != "segment"
            ):
                continue
            segment_id = review.get("owner_id")
            segment = snapshot["segments"].get(segment_id, {})
            episode_id = segment.get("episode_id")
            project_id = (
                snapshot["project"].get("project_id")
                if isinstance(snapshot.get("project"), dict)
                else None
            )
            logical_ids = segment.get("character_asset_ids")
            valid_characters = (
                isinstance(logical_ids, list)
                and len(logical_ids) == len(set(logical_ids))
            )
            characters_by_logical: dict[str, dict[str, Any]] = {}
            wrong_type = False
            if valid_characters:
                for artifact in snapshot["artifacts"].values():
                    metadata = artifact.get("media_metadata", {})
                    logical_id = metadata.get("asset_id")
                    owner_allowed = (
                        (
                            artifact.get("owner_type") == "episode"
                            and artifact.get("owner_id") == episode_id
                        )
                        or (
                            artifact.get("owner_type") == "project"
                            and artifact.get("owner_id") == project_id
                        )
                    )
                    if (
                        artifact.get("artifact_type") != "VISUAL_ASSET"
                        or artifact.get("status") not in current_statuses
                        or not owner_allowed
                        or logical_id not in logical_ids
                    ):
                        continue
                    if metadata.get("asset_type") != "character":
                        wrong_type = True
                        continue
                    if logical_id in characters_by_logical:
                        valid_characters = False
                        continue
                    characters_by_logical[logical_id] = artifact
                valid_characters = (
                    valid_characters
                    and not wrong_type
                    and set(characters_by_logical) == set(logical_ids)
                )
            core_inputs: list[dict[str, Any]] = []
            for artifact_type in (
                "SEEDANCE_PROMPT_SOURCE",
                "SEEDANCE_PROMPT",
            ):
                matches = [
                    artifact
                    for artifact in snapshot["artifacts"].values()
                    if artifact.get("status") in current_statuses
                    and artifact.get("owner_type") == "segment"
                    and artifact.get("owner_id") == segment_id
                    and artifact.get("artifact_type") == artifact_type
                ]
                if len(matches) == 1:
                    core_inputs.append(matches[0])
            review_grid_id = review.get("media_metadata", {}).get(
                "grid_artifact_id"
            )
            valid_optional_grid = review_grid_id is None
            if isinstance(review_grid_id, str):
                grid_matches = [
                    artifact
                    for artifact in snapshot["artifacts"].values()
                    if artifact.get("artifact_id") == review_grid_id
                    and artifact.get("status") in current_statuses
                    and artifact.get("owner_type") == "segment"
                    and artifact.get("owner_id") == segment_id
                    and artifact.get("artifact_type") == "STORYBOARD_GRID"
                ]
                valid_optional_grid = len(grid_matches) == 1
                if valid_optional_grid:
                    core_inputs.append(grid_matches[0])
            expected_inputs = [
                *core_inputs,
                *(
                    characters_by_logical[logical_id]
                    for logical_id in logical_ids or ()
                    if logical_id in characters_by_logical
                ),
            ]
            actual_ids = review.get("input_artifact_ids")
            actual_hashes = review.get("input_artifact_hashes")
            expected_ids = [
                artifact["artifact_id"] for artifact in expected_inputs
            ]
            valid_binding = (
                len(core_inputs) == 2 + int(isinstance(review_grid_id, str))
                and valid_optional_grid
                and valid_characters
                and isinstance(actual_ids, list)
                and isinstance(actual_hashes, list)
                and len(actual_ids) == len(actual_hashes)
                and len(actual_ids) == len(set(actual_ids))
                and actual_ids == expected_ids
                and actual_hashes
                == [artifact["sha256"] for artifact in expected_inputs]
            )
            if not valid_binding:
                errors.append(
                    ValidationIssue(
                        "PROMPT_REVIEW_STALE",
                        "current prompt review is not bound to the exact current prompt, optional grid, source, and character assets",
                        (
                            "registry/artifacts.json:"
                            f"{review.get('artifact_id', '')}"
                        ),
                    )
                )

        active_versions: dict[
            tuple[str, str, str, int, str],
            list[dict[str, Any]],
        ] = {}
        for artifact in snapshot["artifacts"].values():
            if artifact.get("status") not in current_statuses:
                continue
            try:
                key = (
                    str(artifact["owner_type"]),
                    str(artifact["owner_id"]),
                    str(artifact["artifact_type"]),
                    int(artifact["version"]),
                    (
                        f"{artifact.get('media_metadata', {}).get('package_artifact_id', '')}:"
                        f"{artifact.get('media_metadata', {}).get('filename', '')}"
                        if artifact.get("artifact_type")
                        in {
                            "CAPCUT_PACKAGE_FILE",
                            "DELIVERY_PACKAGE_FILE",
                        }
                        else ""
                    ),
                )
            except (KeyError, TypeError, ValueError):
                continue
            active_versions.setdefault(key, []).append(artifact)
        for artifacts in active_versions.values():
            if len(artifacts) > 1:
                errors.append(
                    ValidationIssue(
                        "DUPLICATE_ACTIVE_ARTIFACT_VERSION",
                        "multiple current artifacts share one owner/type/version",
                        min(
                            item.get("relative_path", "")
                            for item in artifacts
                        ),
                    )
                )

        for approval in snapshot["approvals"].values():
            if approval.get("status") != "APPROVED":
                continue
            artifact_ids = list(
                approval.get("reviewed_artifact_ids", ())
            )
            hashes = list(
                approval.get("reviewed_artifact_hashes", ())
            )
            reviewed = [
                snapshot["artifacts"].get(artifact_id)
                for artifact_id in artifact_ids
            ]
            path = f"registry/approvals.json:{approval.get('approval_id', '')}"
            if (
                not artifact_ids
                or len(artifact_ids) != len(hashes)
                or any(item is None for item in reviewed)
                or [
                    item.get("sha256")
                    for item in reviewed
                    if item is not None
                ]
                != hashes
            ):
                errors.append(
                    ValidationIssue(
                        "APPROVAL_HASH_MISMATCH",
                        "current approval does not match its reviewed artifact hashes",
                        path,
                    )
                )
            elif any(
                item.get("status") not in current_statuses
                for item in reviewed
                if item is not None
            ):
                errors.append(
                    ValidationIssue(
                        "APPROVAL_STALE",
                        "current approval reviews a non-current artifact",
                        path,
                    )
                )

        for run in snapshot["agent_runs"].values():
            path = f"registry/agent_runs.json:{run.get('run_id', '')}"
            stale = False
            packet_relative = run.get("task_packet_path")
            if not isinstance(packet_relative, str):
                stale = True
            else:
                try:
                    packet_path = self._destination(packet_relative)
                except CommandFailure:
                    stale = True
                else:
                    packet_hash = run.get("packet_sha256")
                    stale = (
                        not packet_path.is_file()
                        or (
                            isinstance(packet_hash, str)
                            and packet_hash
                            and file_sha256(packet_path) != packet_hash
                        )
                    )
            for relative, expected_hash in (
                run.get("locked_input_hashes", {}) or {}
            ).items():
                try:
                    locked_path = self._destination(relative)
                except (CommandFailure, TypeError):
                    stale = True
                    continue
                if (
                    not locked_path.is_file()
                    or file_sha256(locked_path) != expected_hash
                ):
                    stale = True
            if stale:
                errors.append(
                    ValidationIssue(
                        "TASK_PACKET_STALE",
                        "specialist task packet or locked input is stale",
                        path,
                    )
                )

        for episode_id, episode in snapshot["episodes"].items():
            order = list(episode.get("segment_order", ()))
            ordered_segments = [
                snapshot["segments"].get(segment_id)
                for segment_id in order
            ]
            if (
                len(order) != len(set(order))
                or any(item is None for item in ordered_segments)
                or [
                    int(item.get("order", 0))
                    for item in ordered_segments
                    if item is not None
                ]
                != list(range(1, len(order) + 1))
            ):
                errors.append(
                    ValidationIssue(
                        "SEGMENT_ORDER_INVALID",
                        "episode segment order is missing, duplicated, or non-sequential",
                        f"registry/status.json:{episode_id}",
                    )
                )
                continue
            for previous, following in zip(
                ordered_segments,
                ordered_segments[1:],
            ):
                if (
                    previous is not None
                    and following is not None
                    and previous.get("exit_state")
                    != following.get("entry_state")
                ):
                    errors.append(
                        ValidationIssue(
                            "SEGMENT_CONTINUITY_INVALID",
                            "adjacent segment exit and entry states differ",
                            (
                                "registry/status.json:"
                                f"{previous.get('segment_id')}->"
                                f"{following.get('segment_id')}"
                            ),
                        )
                    )

        media_types = {"RAW_VIDEO", "ROUGH_CUT", "FINAL_VIDEO"}
        for artifact in snapshot["artifacts"].values():
            if (
                artifact.get("artifact_type") not in media_types
                or artifact.get("status") not in current_statuses
            ):
                continue
            probe = artifact.get("media_metadata", {}).get("probe")
            try:
                valid_media = (
                    isinstance(probe, dict)
                    and math.isfinite(float(probe["duration_seconds"]))
                    and float(probe["duration_seconds"]) > 0
                    and int(probe["width"]) > 0
                    and int(probe["height"]) > 0
                    and int(probe["audio_sample_rate"]) > 0
                    and bool(probe["has_video"])
                    and bool(probe["has_audio"])
                    and bool(str(probe["video_codec"]))
                    and bool(str(probe["audio_codec"]))
                    and str(probe["frame_rate"]) not in {"", "0", "0/0"}
                )
            except (KeyError, TypeError, ValueError):
                valid_media = False
            if not valid_media:
                errors.append(
                    ValidationIssue(
                        "MEDIA_METADATA_INVALID",
                        "current media artifact has unusable registered metadata",
                        artifact.get("relative_path", ""),
                    )
                )

        for repair in snapshot["repairs"].values():
            if repair.get("status") in {
                "OPEN",
                "IN_PROGRESS",
                "SUBMITTED",
            }:
                errors.append(
                    ValidationIssue(
                        "OPEN_BLOCKING_REPAIR",
                        "open blocking repair remains unresolved",
                        (
                            "registry/repairs.json:"
                            f"{repair.get('repair_id', '')}"
                        ),
                    )
                )

        for task in snapshot["artifacts"].values():
            if (
                task.get("artifact_type") != "SEEDANCE_TASK"
                or task.get("status") not in current_statuses
            ):
                continue
            metadata = task.get("media_metadata", {})
            package_root_value = metadata.get("package_root")
            manifest = metadata.get("formal_package_manifest")
            files = (
                manifest.get("files")
                if isinstance(manifest, dict)
                else None
            )
            segment_id = task.get("owner_id")
            segment = snapshot["segments"].get(segment_id)
            expected_root = (
                f"episodes/{segment.get('episode_id')}/"
                f"05_seedance_tasks/{segment_id}/"
                f"v{task.get('version'):02d}"
                if isinstance(segment, dict)
                and isinstance(task.get("version"), int)
                else None
            )
            expected_task_path = (
                f"{expected_root}/Seedance提示词.txt"
                if expected_root is not None
                else None
            )
            valid_structure = (
                task.get("owner_type") == "segment"
                and isinstance(segment_id, str)
                and isinstance(segment, dict)
                and metadata.get("segment_id") == segment_id
                and package_root_value == expected_root
                and task.get("relative_path") == expected_task_path
            )
            if valid_structure:
                try:
                    valid_structure = (
                        canonical_seedance_destination(
                            expected_task_path
                        )
                        == expected_task_path
                    )
                except ValueError:
                    valid_structure = False
            if not valid_structure:
                errors.append(
                    ValidationIssue(
                        "SEEDANCE_TASK_INVALID",
                        "Seedance task owner, segment, version, package root, or registered member path is invalid",
                        task.get("relative_path", ""),
                    )
                )
            valid_manifest = (
                valid_structure
                and
                isinstance(package_root_value, str)
                and bool(package_root_value)
                and isinstance(files, dict)
                and all(
                    isinstance(relative, str)
                    and isinstance(digest, str)
                    for relative, digest in files.items()
                )
            )
            package_root: Path | None = None
            if valid_manifest:
                try:
                    members = validate_seedance_manifest_members(
                        list(files)
                    )
                    package_root = self._destination(
                        package_root_value
                    )
                    valid_manifest = len(members) == len(files)
                except (CommandFailure, ValueError):
                    valid_manifest = False
            if valid_manifest and package_root is not None:
                actual = {
                    path.relative_to(package_root).as_posix(): path
                    for path in package_root.rglob("*")
                    if path.is_file()
                } if package_root.is_dir() else {}
                valid_manifest = (
                    set(actual) == set(files)
                    and all(
                        file_sha256(actual[relative]) == digest
                        for relative, digest in files.items()
                    )
                    and metadata.get("package_aggregate_sha256")
                    == json_sha256({"files": files})
                    and task.get("sha256")
                    == files.get("Seedance提示词.txt")
                    and task.get("relative_path")
                    == (
                        f"{package_root_value}/"
                        "Seedance提示词.txt"
                    )
                )
            if not valid_manifest:
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "Seedance task package differs from its exact internal manifest",
                        (
                            package_root_value
                            if isinstance(package_root_value, str)
                            else task.get("relative_path", "")
                        ),
                    )
                )

        for package in snapshot["artifacts"].values():
            if package.get("artifact_type") != "CAPCUT_PACKAGE":
                continue
            relative_root = package.get("media_metadata", {}).get(
                "package_root"
            )
            if not isinstance(relative_root, str) or not relative_root:
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "CapCut package has no registered package root",
                        package.get("relative_path", ""),
                    )
                )
                continue
            try:
                package_root = self._destination(relative_root)
            except CommandFailure:
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "CapCut package root leaves the project",
                        relative_root,
                    )
                )
                continue
            registered_files = [
                artifact
                for artifact in snapshot["artifacts"].values()
                if artifact.get("artifact_type") == "CAPCUT_PACKAGE_FILE"
                and artifact.get("media_metadata", {}).get(
                    "package_artifact_id"
                )
                == package["artifact_id"]
            ]
            expected: set[str] = set()
            invalid_registered_path = False
            for artifact in registered_files:
                try:
                    path = self._destination(artifact["relative_path"])
                except CommandFailure:
                    invalid_registered_path = True
                    continue
                if not path.is_relative_to(package_root):
                    invalid_registered_path = True
                    continue
                expected.add(path.relative_to(package_root).as_posix())
            actual = (
                {
                    path.relative_to(package_root).as_posix()
                    for path in package_root.rglob("*")
                    if path.is_file()
                }
                if package_root.is_dir()
                else set()
            )
            directories = (
                [
                    path.relative_to(package_root).as_posix()
                    for path in package_root.rglob("*")
                    if path.is_dir()
                ]
                if package_root.is_dir()
                else []
            )
            has_srt = any(
                Path(relative).suffix.lower() == ".srt"
                for relative in actual
            )
            if (
                invalid_registered_path
                or actual != expected
                or directories
                or has_srt
            ):
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "CapCut package differs from its exact registered allowlist",
                        relative_root,
                    )
                )

        for package in snapshot["artifacts"].values():
            if package.get("artifact_type") != "DELIVERY_PACKAGE":
                continue
            relative_root = package.get("media_metadata", {}).get(
                "package_root"
            )
            if not isinstance(relative_root, str) or not relative_root:
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "delivery package has no registered package root",
                        package.get("relative_path", ""),
                    )
                )
                continue
            try:
                package_root = self._destination(relative_root)
            except CommandFailure:
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "delivery package root leaves the project",
                        relative_root,
                    )
                )
                continue
            expected = {
                Path(package["relative_path"]).name,
                *(
                    Path(artifact["relative_path"]).name
                    for artifact in snapshot["artifacts"].values()
                    if artifact.get("artifact_type")
                    == "DELIVERY_PACKAGE_FILE"
                    and artifact.get("media_metadata", {}).get(
                        "package_artifact_id"
                    )
                    == package["artifact_id"]
                ),
            }
            actual = (
                {
                    path.relative_to(package_root).as_posix()
                    for path in package_root.rglob("*")
                    if path.is_file()
                }
                if package_root.is_dir()
                else set()
            )
            directories = (
                [
                    path.relative_to(package_root).as_posix()
                    for path in package_root.rglob("*")
                    if path.is_dir()
                ]
                if package_root.is_dir()
                else []
            )
            if (
                expected
                != {
                    "final.mp4",
                    "delivery_manifest.json",
                    "SHA256SUMS",
                }
                or actual != expected
                or directories
                or any(
                    Path(relative).suffix.lower() == ".srt"
                    for relative in actual
                )
            ):
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "delivery package differs from its exact registered allowlist",
                        relative_root,
                    )
                )

        for filename, expected in self._projection_documents(snapshot).items():
            path = self.root / "registry" / filename
            try:
                actual = json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                actual = None
            if actual != expected:
                errors.append(
                    ValidationIssue(
                        "EVENT_REGISTRY_DIVERGED",
                        "materialized registry differs from the event projection",
                        f"registry/{filename}",
                    )
                )

        registered_paths: set[Path] = set()
        for artifact in snapshot["artifacts"].values():
            if not artifact.get("relative_path"):
                continue
            try:
                registered_paths.add(self._destination(artifact["relative_path"]))
            except CommandFailure:
                continue
        for run in snapshot["agent_runs"].values():
            packet_relative = run.get("task_packet_path")
            if not isinstance(packet_relative, str) or not packet_relative:
                continue
            try:
                registered_paths.add(self._destination(packet_relative))
            except CommandFailure:
                continue
            for relative_path in run.get("skill_inputs", ()):
                if not isinstance(relative_path, str):
                    continue
                try:
                    registered_paths.add(self._destination(relative_path))
                except CommandFailure:
                    continue
        for run in snapshot["agent_runs"].values():
            attempt_hashes = run.get("attempt_file_hashes")
            if (
                run.get("task_type") != "visual"
                or run.get("result_status") != "COMPLETED"
                or not isinstance(attempt_hashes, dict)
            ):
                continue
            try:
                output_root = self._destination(
                    run.get("allowed_output_root", "")
                )
            except CommandFailure:
                continue
            for relative, expected_hash in attempt_hashes.items():
                if not isinstance(relative, str):
                    errors.append(
                        ValidationIssue(
                            "ARTIFACT_HASH_MISMATCH",
                            "visual attempt evidence differs from its completed run binding",
                            f"registry/agent_runs.json:{run.get('run_id', '')}",
                        )
                    )
                    continue
                relative_path = Path(relative)
                candidate = (output_root / relative_path).resolve()
                project_relative = (
                    candidate.relative_to(self.root).as_posix()
                    if candidate.is_relative_to(self.root)
                    else str(relative)
                )
                if (
                    not isinstance(expected_hash, str)
                    or relative_path.is_absolute()
                    or relative_path.parts[:1] != ("attempts",)
                    or not candidate.is_relative_to(output_root)
                    or not candidate.is_file()
                    or file_sha256(candidate) != expected_hash
                ):
                    errors.append(
                        ValidationIssue(
                            "ARTIFACT_HASH_MISMATCH",
                            "visual attempt evidence differs from its completed run binding",
                            project_relative,
                        )
                    )
                    continue
                registered_paths.add(candidate)
        for artifact in snapshot["artifacts"].values():
            if artifact.get("artifact_type") != "SEEDANCE_TASK":
                continue
            metadata = artifact.get("media_metadata", {})
            package_root_value = metadata.get("package_root")
            files = metadata.get("formal_package_manifest", {}).get(
                "files"
            )
            if (
                not isinstance(package_root_value, str)
                or not isinstance(files, dict)
            ):
                continue
            try:
                package_root = self._destination(package_root_value)
            except CommandFailure:
                continue
            try:
                members = validate_seedance_manifest_members(list(files))
            except ValueError:
                continue
            for filename in members:
                expected_hash = files[filename]
                if not isinstance(expected_hash, str):
                    continue
                path = (package_root / filename).resolve()
                if (
                    path.is_relative_to(package_root)
                    and path.is_file()
                    and file_sha256(path) == expected_hash
                ):
                    registered_paths.add(path)
        infrastructure_paths = {
            (self.root / "project.json").resolve(),
            self.event_path.resolve(),
            (self.root / ".project.lock").resolve(),
            *(
                (self.root / "registry" / filename).resolve()
                for filename in (*REGISTRY_FILES, "status.json")
            ),
        }
        recoverable_staging_paths: set[Path] = set()
        transaction_root = self.root / "staging" / ".transactions"
        if transaction_root.is_dir():
            for intent_path in transaction_root.glob("*.json"):
                try:
                    intent = self._validated_intent(
                        intent_path,
                        current_events=events,
                    )
                    intent_paths: set[Path] = set()
                    for spec in intent["files"]:
                        source = self._destination(spec["source"])
                        destination = self._destination(
                            spec["destination"]
                        )
                        expected_hash = spec["sha256"]
                        source_valid = (
                            source.is_file()
                            and file_sha256(source) == expected_hash
                        )
                        destination_valid = (
                            destination.is_file()
                            and file_sha256(destination) == expected_hash
                        )
                        if source_valid:
                            intent_paths.add(source)
                        if destination_valid:
                            intent_paths.add(destination)
                    recoverable_staging_paths.add(
                        intent_path.resolve()
                    )
                    recoverable_staging_paths.update(intent_paths)
                except CommandFailure:
                    pass
        if self.root.exists():
            for path in self.root.rglob("*"):
                resolved = path.resolve()
                if (
                    path.is_file()
                    and resolved not in registered_paths
                    and resolved not in infrastructure_paths
                    and resolved not in recoverable_staging_paths
                ):
                    relative = path.relative_to(self.root)
                    issue = ValidationIssue(
                        "ARTIFACT_ORPHAN",
                        "file is not registered by a committed event",
                        relative.as_posix(),
                    )
                    if (
                        relative.parts[:1] == ("staging",)
                        or (
                            len(relative.parts) >= 3
                            and relative.parts[0] == "episodes"
                            and re.fullmatch(
                                r"\d{2}_.+",
                                relative.parts[2],
                            )
                        )
                    ):
                        errors.append(issue)
                    else:
                        warnings.append(issue)

        return ValidationReport(errors=tuple(errors), warnings=tuple(warnings))
