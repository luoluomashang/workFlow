from __future__ import annotations

import shutil
import uuid
import json
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256, json_sha256
from ai_manga_workflow.kernel.models import (
    ArtifactRecord,
    CommandResult,
    EventDraft,
    PreparedFile,
    ValidationIssue,
    ValidationReport,
    record_to_dict,
)
from ai_manga_workflow.kernel.path_safety import (
    SAFE_SEEDANCE_IMAGE_SUFFIXES,
    canonical_seedance_member,
    normalize_windows_leaf,
)
from ai_manga_workflow.kernel.store import ProjectStore


PACKAGE_NAMES = ("Seedance提示词.txt", "多宫格分镜.png")
REQUIRED_CORE_TYPES = frozenset({
    "STORYBOARD",
    "STORYBOARD_REVIEW",
    "SEEDANCE_PROMPT",
    "SEEDANCE_PROMPT_REVIEW",
})
OPTIONAL_CORE_TYPES = frozenset({"STORYBOARD_GRID"})
CORE_TYPES = REQUIRED_CORE_TYPES | OPTIONAL_CORE_TYPES
CURRENT_STATUSES = {"DRAFT", "VALIDATED", "APPROVED"}


def _package_base(store: ProjectStore, segment_id: str) -> Path:
    segment = store.snapshot()["segments"].get(segment_id)
    if not segment:
        raise CommandFailure("INVALID_INPUT", "segment does not exist")
    return store.root / "episodes" / segment["episode_id"] / "05_seedance_tasks" / segment_id


def _current_tasks(snapshot: dict[str, Any], segment_id: str) -> list[dict[str, Any]]:
    return [
        artifact for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "SEEDANCE_TASK"
        and artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("status") in CURRENT_STATUSES
    ]


def _task_root(store: ProjectStore, task: dict[str, Any]) -> Path:
    relative = task.get("media_metadata", {}).get("package_root")
    if not isinstance(relative, str) or not relative:
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "registered Seedance task has no package root")
    root = (store.root / relative).resolve()
    expected = (_package_base(store, task["owner_id"]) / f"v{int(task['version']):02d}").resolve()
    if not root.is_relative_to(store.root) or root != expected:
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "registered Seedance package root is not canonical")
    return root


def _package_root(store: ProjectStore, segment_id: str) -> Path:
    tasks = _current_tasks(store.snapshot(), segment_id)
    if len(tasks) != 1:
        raise CommandFailure("ARTIFACT_MISSING", "exactly one current Seedance task is required")
    return _task_root(store, tasks[0])


def _next_package_root(store: ProjectStore, segment_id: str, snapshot: dict[str, Any]) -> Path:
    version = 1 + max(
        (
            int(artifact["version"])
            for artifact in snapshot["artifacts"].values()
            if artifact.get("artifact_type") == "SEEDANCE_TASK"
            and artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
        ),
        default=0,
    )
    return _package_base(store, segment_id) / f"v{version:02d}"


def _approval_artifacts(store: ProjectStore, approval: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    snapshot = store.snapshot()
    ids, hashes = approval.get("reviewed_artifact_ids"), approval.get("reviewed_artifact_hashes")
    if not isinstance(ids, list) or not isinstance(hashes, list) or len(ids) != len(hashes):
        raise CommandFailure("GATE_NOT_PASSED", "storyboard approval does not bind exact artifact ids and hashes")
    resolved: list[dict[str, Any]] = []
    for artifact_id, digest in zip(ids, hashes):
        artifact = snapshot["artifacts"].get(artifact_id)
        path = (store.root / artifact["relative_path"]).resolve() if artifact else store.root
        if (
            artifact is None
            or artifact.get("sha256") != digest
            or artifact.get("status") not in CURRENT_STATUSES
            or not path.is_relative_to(store.root)
            or not path.is_file()
            or file_sha256(path) != digest
        ):
            raise CommandFailure("APPROVAL_STALE", "storyboard approval artifact is no longer current")
        resolved.append(artifact)
    return tuple(resolved)


def _approved_visual_assets(
    store: ProjectStore, snapshot: dict[str, Any], episode_id: str, asset_ids: list[str],
) -> tuple[dict[str, Any], ...]:
    expected = set(asset_ids)
    if len(expected) != len(asset_ids):
        raise CommandFailure("GATE_NOT_PASSED", "segment character asset ids must be unique")
    candidates = [
        artifact for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "VISUAL_ASSET"
        and artifact.get("status") in CURRENT_STATUSES
        and artifact.get("owner_type") in {"episode", "project"}
        and (artifact.get("owner_type") != "episode" or artifact.get("owner_id") == episode_id)
        and artifact.get("media_metadata", {}).get("asset_type") == "character"
        and artifact.get("media_metadata", {}).get("asset_id") in expected
    ]
    by_asset_id: dict[str, dict[str, Any]] = {}
    for artifact in candidates:
        asset_id = artifact["media_metadata"]["asset_id"]
        if asset_id in by_asset_id:
            raise CommandFailure("GATE_NOT_PASSED", "segment character asset binding is ambiguous")
        by_asset_id[asset_id] = artifact
    if set(by_asset_id) != expected:
        raise CommandFailure("GATE_NOT_PASSED", "segment must bind every current character visual asset")
    approved_ids: set[str] = set()
    for approval in snapshot["approvals"].values():
        if (
            approval.get("gate_type") == "VISUAL_GATE"
            and approval.get("status") == "APPROVED"
            and (
                (approval.get("scope_type") == "episode" and approval.get("scope_id") == episode_id)
                or approval.get("scope_type") == "project"
            )
        ):
            try:
                approved_ids.update(item["artifact_id"] for item in _approval_artifacts(store, approval))
            except CommandFailure:
                continue
    selected = tuple(by_asset_id[asset_id] for asset_id in asset_ids)
    if not {artifact["artifact_id"] for artifact in selected}.issubset(approved_ids):
        raise CommandFailure("GATE_NOT_PASSED", "character visual assets must be current members of the approved visual catalog")
    return selected


def _exact_gate_artifacts(
    store: ProjectStore,
    snapshot: dict[str, Any],
    artifacts: tuple[dict[str, Any], ...],
    segment_id: str,
) -> tuple[dict[str, Any], ...]:
    segment = snapshot["segments"].get(segment_id)
    if not segment:
        raise CommandFailure("INVALID_INPUT", "segment does not exist")
    character_asset_ids = segment.get("character_asset_ids")
    if not isinstance(character_asset_ids, list):
        raise CommandFailure("GATE_NOT_PASSED", "segment has no character asset bindings")
    characters = _approved_visual_assets(store, snapshot, segment["episode_id"], character_asset_ids)
    core = tuple(
        artifact for artifact in artifacts
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("artifact_type") in CORE_TYPES
    )
    current_required_core = tuple(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("artifact_type") in REQUIRED_CORE_TYPES
        and artifact.get("status") in CURRENT_STATUSES
    )
    current_optional_core = tuple(
        artifact for artifact in snapshot["artifacts"].values()
        if artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("artifact_type") in OPTIONAL_CORE_TYPES
        and artifact.get("status") in CURRENT_STATUSES
    )
    selected_ids = {artifact["artifact_id"] for artifact in core}
    selected_required_ids = {
        artifact["artifact_id"] for artifact in core
        if artifact.get("artifact_type") in REQUIRED_CORE_TYPES
    }
    selected_optional_ids = selected_ids - selected_required_ids
    expected_required_ids = {
        artifact["artifact_id"] for artifact in current_required_core
    }
    current_optional_ids = {
        artifact["artifact_id"] for artifact in current_optional_core
    }
    character_ids = {artifact["artifact_id"] for artifact in characters}
    supplied_character_ids = {
        artifact["artifact_id"] for artifact in artifacts if artifact.get("artifact_type") == "VISUAL_ASSET"
    }
    allowed = selected_ids | character_ids
    supplied = {artifact["artifact_id"] for artifact in artifacts}
    review = next((artifact for artifact in core if artifact["artifact_type"] == "SEEDANCE_PROMPT_REVIEW"), None)
    prompt = next((artifact for artifact in core if artifact["artifact_type"] == "SEEDANCE_PROMPT"), None)
    grid = next((artifact for artifact in core if artifact["artifact_type"] == "STORYBOARD_GRID"), None)
    review_data: dict[str, Any] = {}
    if review:
        try:
            review_data = json.loads((store.root / review["relative_path"]).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            review_data = {}
    expected_character_hashes = {artifact["artifact_id"]: artifact["sha256"] for artifact in characters}
    if (
            {artifact["artifact_type"] for artifact in core}
            .intersection(REQUIRED_CORE_TYPES) != REQUIRED_CORE_TYPES
        or selected_required_ids != expected_required_ids
        or not selected_optional_ids.issubset(current_optional_ids)
        or supplied_character_ids != character_ids
        or supplied != allowed
        or review is None
        or review.get("media_metadata", {}).get("review_status") != "PASS"
        or review_data.get("status") != "PASS"
        or review_data.get("prompt_artifact_id") != (prompt or {}).get("artifact_id")
        or review_data.get("prompt_sha256") != (prompt or {}).get("sha256")
        or review_data.get("grid_artifact_id") != (grid or {}).get("artifact_id")
        or review_data.get("grid_sha256") != (grid or {}).get("sha256")
        or review_data.get("character_hashes") != expected_character_hashes
    ):
        raise CommandFailure("GATE_NOT_PASSED", "STORYBOARD_GATE requires the exact current required core and character visual asset set; storyboard grid evidence is optional")
    return (*core, *characters)


def _segment_evidence(
    snapshot: dict[str, Any], artifacts: tuple[dict[str, Any], ...], segment_id: str,
) -> tuple[dict[str, Any], ...]:
    segment = snapshot["segments"].get(segment_id, {})
    character_asset_ids = set(segment.get("character_asset_ids", ()))
    return tuple(
        artifact for artifact in artifacts
        if (
            artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") in CORE_TYPES
        )
        or (
            artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("media_metadata", {}).get("asset_id") in character_asset_ids
        )
    )


def _storyboard_approval(store: ProjectStore, segment_id: str) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    snapshot = store.snapshot()
    segment = snapshot["segments"].get(segment_id)
    if not segment:
        raise CommandFailure("INVALID_INPUT", "segment does not exist")
    for scope_type, scope_id in (("segment", segment_id), ("episode", segment["episode_id"])):
        for approval in snapshot["approvals"].values():
            if not (
                approval.get("gate_type") == "STORYBOARD_GATE"
                and approval.get("scope_type") == scope_type
                and approval.get("scope_id") == scope_id
                and approval.get("status") == "APPROVED"
            ):
                continue
            try:
                artifacts = _approval_artifacts(store, approval)
                if scope_type == "episode":
                    selected: dict[str, tuple[dict[str, Any], ...]] = {}
                    for active_segment_id in snapshot["episodes"].get(scope_id, {}).get("segment_order", ()):
                        selected[active_segment_id] = _segment_evidence(snapshot, artifacts, active_segment_id)
                        _exact_gate_artifacts(store, snapshot, selected[active_segment_id], active_segment_id)
                    if {item["artifact_id"] for values in selected.values() for item in values} != {item["artifact_id"] for item in artifacts}:
                        raise CommandFailure("GATE_NOT_PASSED", "episode storyboard approval contains unrelated artifacts")
                    return approval, selected[segment_id]
                return approval, _exact_gate_artifacts(store, snapshot, artifacts, segment_id)
            except CommandFailure:
                continue
    raise CommandFailure("GATE_NOT_PASSED", "current exact storyboard approval is required")


def _safe_reference_name(value: object, seen: set[str]) -> str:
    try:
        normalized = normalize_windows_leaf(value)
    except ValueError as exc:
        raise CommandFailure(
            "INVALID_INPUT",
            "character reference_name is unsafe",
        ) from exc
    folded = normalized.casefold()
    if folded in seen:
        raise CommandFailure("INVALID_INPUT", "character reference_name must be case-insensitively unique")
    seen.add(folded)
    return normalized


def _package_context(store: ProjectStore, segment_id: str) -> dict[str, Any]:
    approval, evidence = _storyboard_approval(store, segment_id)
    by_type = {artifact["artifact_type"]: artifact for artifact in evidence if artifact["artifact_type"] in CORE_TYPES}
    prompt = by_type["SEEDANCE_PROMPT"]
    grid = by_type.get("STORYBOARD_GRID")
    characters = [artifact for artifact in evidence if artifact["artifact_type"] == "VISUAL_ASSET"]
    task_inputs = (
        prompt,
        *([grid] if grid is not None else []),
        *characters,
    )
    files: list[tuple[str, dict[str, Any]]] = [
        ("Seedance提示词.txt", prompt),
    ]
    if grid is not None:
        files.append(("多宫格分镜.png", grid))
    seen: set[str] = set()
    for character in characters:
        name = _safe_reference_name(character.get("media_metadata", {}).get("reference_name"), seen)
        suffix = Path(character["relative_path"]).suffix.casefold()
        if suffix not in SAFE_SEEDANCE_IMAGE_SUFFIXES:
            raise CommandFailure("INVALID_INPUT", "character visual asset must retain its source suffix")
        relative = f"角色图/{name}{suffix}"
        try:
            canonical_seedance_member(relative)
        except ValueError as exc:
            raise CommandFailure(
                "INVALID_INPUT",
                "character reference_name is unsafe",
            ) from exc
        files.append((relative, character))
    if len({relative.casefold() for relative, _ in files}) != len(files):
        raise CommandFailure("INVALID_INPUT", "Seedance package destinations must be case-insensitively unique")
    return {
        "approval": approval,
        "files": tuple(files),
        "input_artifacts": task_inputs,
        "gate_evidence": evidence,
        "prompt": prompt,
        "grid": grid,
    }


def _formal_manifest(root: Path) -> dict[str, Any]:
    files = {
        path.relative_to(root).as_posix(): file_sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    return {"files": files, "aggregate_sha256": json_sha256({"files": files})}


def _is_reparse(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def _copy_destinations(
    store: ProjectStore,
    stage: Path,
    files: tuple[tuple[str, dict[str, Any]], ...],
) -> tuple[Path, ...]:
    project_root = store.root.resolve()
    staging_root = (store.root / "staging" / "seedance").resolve()
    stage_root = stage.resolve()
    if (
        not staging_root.is_relative_to(project_root)
        or not stage_root.is_relative_to(staging_root)
        or stage_root.parent != staging_root
        or (stage.exists() and _is_reparse(stage))
    ):
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            "Seedance staging root is unsafe",
        )
    character_root = (stage_root / "角色图").resolve()
    destinations: list[Path] = []
    for relative, _ in files:
        try:
            member = canonical_seedance_member(relative)
        except ValueError as exc:
            raise CommandFailure(
                "INVALID_INPUT",
                "Seedance package destination is unsafe",
                {"path": relative},
            ) from exc
        destination = stage_root.joinpath(*member.split("/"))
        resolved = destination.resolve()
        if member.startswith("角色图/"):
            safe = (
                destination.parent == stage / "角色图"
                and resolved.parent == character_root
                and resolved.is_relative_to(character_root)
            )
        else:
            safe = destination.parent == stage and resolved.parent == stage_root
        if not safe:
            raise CommandFailure(
                "OUTPUT_SCOPE_VIOLATION",
                "Seedance package destination escapes its exact root",
                {"path": relative},
            )
        destinations.append(destination)
    return tuple(destinations)


def _validate_package_root(store: ProjectStore, segment_id: str, root: Path, *, require_registered: bool) -> ValidationReport:
    errors: list[ValidationIssue] = []
    try:
        context = _package_context(store, segment_id)
    except CommandFailure as exc:
        return ValidationReport((ValidationIssue(exc.error_code, exc.message),))
    expected_sources = {relative: artifact for relative, artifact in context["files"]}
    if not root.is_dir() or _is_reparse(root):
        return ValidationReport((ValidationIssue("INVALID_INPUT", "Seedance package root is invalid"),))
    walked = list(root.rglob("*"))
    if any(_is_reparse(path) for path in walked):
        return ValidationReport((ValidationIssue("INVALID_INPUT", "Seedance package may not contain links or reparse points"),))
    directories = {path.relative_to(root).as_posix() for path in walked if path.is_dir()}
    expected_directories = {"角色图"} if any(name.startswith("角色图/") for name in expected_sources) else set()
    if directories != expected_directories:
        return ValidationReport((ValidationIssue("INVALID_INPUT", "Seedance package contains extra or missing directories"),))
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    } if root.is_dir() else set()
    if actual != set(expected_sources):
        errors.append(ValidationIssue("INVALID_INPUT", "Seedance package must contain exactly the declared lean files", ",".join(sorted(actual ^ set(expected_sources)))))
        return ValidationReport(tuple(errors))
    for relative, artifact in expected_sources.items():
        path = root / relative
        source = (store.root / artifact["relative_path"]).resolve()
        if not source.is_file() or file_sha256(source) != artifact["sha256"] or file_sha256(path) != artifact["sha256"]:
            errors.append(ValidationIssue("ARTIFACT_HASH_MISMATCH", "Seedance package bytes differ from bound source", relative))
    manifest = _formal_manifest(root)
    if require_registered:
        tasks = _current_tasks(store.snapshot(), segment_id)
        if len(tasks) != 1:
            errors.append(ValidationIssue("ARTIFACT_MISSING", "exactly one registered Seedance task is required"))
        else:
            task = tasks[0]
            metadata = task.get("media_metadata", {})
            try:
                task_root = _task_root(store, task)
            except CommandFailure as exc:
                errors.append(ValidationIssue(exc.error_code, exc.message))
                task_root = root
            if (
                task_root != root.resolve()
                or metadata.get("formal_package_manifest") != manifest
                or metadata.get("package_aggregate_sha256") != manifest["aggregate_sha256"]
                or task.get("relative_path") != f"{metadata.get('package_root')}/Seedance提示词.txt"
                or task.get("sha256") != manifest["files"].get("Seedance提示词.txt")
            ):
                errors.append(ValidationIssue("ARTIFACT_HASH_MISMATCH", "registered Seedance aggregate does not match package bytes"))
            else:
                try:
                    approval, evidence = _storyboard_approval(store, segment_id)
                    by_type = {item["artifact_type"]: item for item in evidence if item["artifact_type"] in CORE_TYPES}
                    optional_grid = by_type.get("STORYBOARD_GRID")
                    task_inputs = (
                        by_type["SEEDANCE_PROMPT"],
                        *([optional_grid] if optional_grid is not None else []),
                        *(
                            item
                            for item in evidence
                            if item["artifact_type"] == "VISUAL_ASSET"
                        ),
                    )
                    provenance_matches = (
                        metadata.get("storyboard_gate_approval_id") == approval["approval_id"]
                        and metadata.get("storyboard_gate_artifact_ids") == [item["artifact_id"] for item in evidence]
                        and metadata.get("storyboard_gate_artifact_hashes") == [item["sha256"] for item in evidence]
                        and metadata.get("prompt_artifact_id") == by_type["SEEDANCE_PROMPT"]["artifact_id"]
                        and metadata.get("grid_artifact_id")
                        == (
                            optional_grid["artifact_id"]
                            if optional_grid is not None else None
                        )
                        and task.get("input_artifact_ids") == [item["artifact_id"] for item in task_inputs]
                        and task.get("input_artifact_hashes") == [item["sha256"] for item in task_inputs]
                    )
                except CommandFailure:
                    provenance_matches = False
                if not provenance_matches:
                    errors.append(ValidationIssue("ARTIFACT_HASH_MISMATCH", "registered Seedance task provenance is stale"))
    return ValidationReport(tuple(errors))


def precheck_seedance_package(store: ProjectStore, segment_id: str) -> ValidationReport:
    try:
        root = _package_root(store, segment_id)
    except CommandFailure as exc:
        return ValidationReport((ValidationIssue(exc.error_code, exc.message),))
    return _validate_package_root(store, segment_id, root, require_registered=True)


def _artifact_id(store: ProjectStore, command_id: str, segment_id: str) -> str:
    return "artifact-" + uuid.uuid5(uuid.NAMESPACE_URL, f"{store.root}|{command_id}|seedance|{segment_id}").hex


def _commit_plan(
    store: ProjectStore, segment_id: str, command_id: str, actor: str, context: dict[str, Any], stage: Path, final_root: Path,
) -> tuple[dict[str, Any], tuple[EventDraft, ...], tuple[PreparedFile, ...], dict[str, str]]:
    sources: dict[str, Path] = {}
    for relative, _ in context["files"]:
        source = stage / relative
        if not source.is_file():
            source = final_root / relative
        if not source.is_file():
            raise CommandFailure("ARTIFACT_MISSING", "pending Seedance package file is missing", {"path": relative})
        sources[relative] = source
    manifest_files = {relative: file_sha256(source) for relative, source in sources.items()}
    manifest = {"files": manifest_files, "aggregate_sha256": json_sha256({"files": manifest_files})}
    snapshot = store.snapshot()
    version = int(final_root.name[1:])
    package_root = final_root.relative_to(store.root).as_posix()
    input_artifacts = context["input_artifacts"]
    gate_evidence = context["gate_evidence"]
    payload = {"actor": actor, "segment_id": segment_id, "dry_run": False}
    artifact = record_to_dict(ArtifactRecord(
        _artifact_id(store, command_id, segment_id), "SEEDANCE_TASK", "segment", segment_id, version,
        f"{package_root}/Seedance提示词.txt", manifest["files"]["Seedance提示词.txt"],
        sources["Seedance提示词.txt"].stat().st_size,
        {
            "segment_id": segment_id,
            "package_root": package_root,
            "package_aggregate_sha256": manifest["aggregate_sha256"],
            "formal_package_manifest": manifest,
            "storyboard_gate_approval_id": context["approval"]["approval_id"],
            "storyboard_gate_artifact_ids": [item["artifact_id"] for item in gate_evidence],
            "storyboard_gate_artifact_hashes": [item["sha256"] for item in gate_evidence],
            "prompt_artifact_id": context["prompt"]["artifact_id"],
            "grid_artifact_id": (
                context["grid"]["artifact_id"]
                if context["grid"] is not None else None
            ),
            "command_payload": payload,
        },
        None, tuple(item["sha256"] for item in input_artifacts), "VALIDATED", context["prompt"]["created_at"],
        tuple(item["artifact_id"] for item in input_artifacts),
    ))
    prior = _current_tasks(snapshot, segment_id)
    drafts = (
        *(EventDraft("ARTIFACT_SUPERSEDED", "artifact", item["artifact_id"], {"artifact_id": item["artifact_id"]}) for item in prior),
        EventDraft("ARTIFACT_REGISTERED", "artifact", artifact["artifact_id"], {"artifact": artifact}),
        EventDraft("VIDEO_TASK_PRECHECKED", "segment", segment_id, {"segment_id": segment_id, "current_phase": "VIDEO_TASK_PRECHECKED", "package_hash": manifest["aggregate_sha256"]}),
    )
    files = tuple(PreparedFile(stage / relative, f"{package_root}/{relative}") for relative, _ in context["files"])
    expected_hashes = {item["relative_path"]: item["sha256"] for item in input_artifacts}
    return artifact, drafts, files, expected_hashes


def build_seedance_package(store: ProjectStore, segment_id: str, command_id: str, actor: str, dry_run: bool = False) -> CommandResult:
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        artifact = next((event.get("payload", {}).get("artifact") for event in existing if event.get("event_type") == "ARTIFACT_REGISTERED" and event.get("payload", {}).get("artifact", {}).get("artifact_type") == "SEEDANCE_TASK"), None)
        payload = {"actor": actor, "segment_id": segment_id, "dry_run": dry_run}
        if not artifact or existing[0].get("actor") != actor or artifact.get("owner_id") != segment_id or artifact.get("media_metadata", {}).get("command_payload") != payload:
            raise CommandFailure("CONFLICT", "command_id is already used with a different payload")
        report = precheck_seedance_package(store, segment_id)
        if not report.ok:
            raise CommandFailure("ARTIFACT_HASH_MISMATCH", "Seedance package changed during command replay", {"errors": [record_to_dict(error) for error in report.errors]})
        context = _package_context(store, segment_id)
        if artifact.get("input_artifact_ids") != [item["artifact_id"] for item in context["input_artifacts"]] or artifact.get("input_artifact_hashes") != [item["sha256"] for item in context["input_artifacts"]]:
            raise CommandFailure("CONFLICT", "Seedance replay inputs differ from the committed command")
        if not dry_run:
            store.restore_committed_command(command_id, actor)
        return CommandResult("built local Seedance package", {"artifact_id": artifact["artifact_id"], "package_root": artifact["media_metadata"]["package_root"], **({"dry_run": True} if dry_run else {})})

    snapshot = store.snapshot()
    current = _current_tasks(snapshot, segment_id)
    if current and not precheck_seedance_package(store, segment_id).ok:
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "current Seedance package changed before rebuild")
    context = _package_context(store, segment_id)
    final_root = _next_package_root(store, segment_id, snapshot)
    if dry_run:
        return CommandResult("Seedance package dry run passed", {"package_root": final_root.relative_to(store.root).as_posix(), "dry_run": True})
    stage = store.root / "staging" / "seedance" / uuid.uuid5(uuid.NAMESPACE_URL, f"{store.root}|{command_id}|seedance|{segment_id}").hex
    pending = store.pending_transaction(command_id)
    if pending is None:
        if final_root.exists():
            raise CommandFailure("CONFLICT", "the next Seedance package destination already exists")
        destinations = _copy_destinations(store, stage, context["files"])
        for (relative, artifact), destination in zip(
            context["files"],
            destinations,
        ):
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(store.root / artifact["relative_path"], destination)
            materialized = stage if all((stage / relative).is_file() for relative, _ in context["files"]) else final_root
        report = _validate_package_root(store, segment_id, materialized, require_registered=False)
        if not report.ok:
            raise CommandFailure("INVALID_INPUT", "staged Seedance package precheck failed", {"errors": [record_to_dict(error) for error in report.errors]})
    else:
        for relative, artifact in context["files"]:
            candidates = (stage / relative, final_root / relative)
            if not any(path.is_file() and file_sha256(path) == artifact["sha256"] for path in candidates):
                raise CommandFailure("CONFLICT", "pending Seedance package no longer matches current inputs", {"path": relative})
    artifact, drafts, files, expected_hashes = _commit_plan(store, segment_id, command_id, actor, context, stage, final_root)
    if pending is not None:
        store.recover_pending_transaction(command_id, actor, drafts, files, expected_hashes=expected_hashes)
    else:
        store.commit(command_id, actor, drafts, files, expected_hashes=expected_hashes)
    return CommandResult("built local Seedance package", {"artifact_id": artifact["artifact_id"], "package_root": final_root.relative_to(store.root).as_posix()})
