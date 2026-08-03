from __future__ import annotations

import csv
import io
import json
import uuid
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
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.segments import validate_audio_intent
from ai_manga_workflow.services.storyboards import _storyboard_bundle


NO_TEXT_CONSTRAINT = (
    "禁止生成任何字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印；"
    "画面内不得出现可读文本。"
)

PACKAGE_NAMES = (
    "segment.json",
    "prompt.md",
    "references.csv",
    "continuity.md",
    "operator_guide.md",
    "precheck.json",
)
CONTENT_NAMES = PACKAGE_NAMES[:-1]
PRECHECK_CORE_FIELDS = ("segment_id", "status", "bindings", "checks")


def _package_base(store: ProjectStore, segment_id: str) -> Path:
    segment, _, _, _, _ = _storyboard_bundle(store, segment_id)
    return (
        store.root
        / "episodes"
        / segment.episode_id
        / "05_seedance_tasks"
        / segment_id
    )


def _current_seedance_tasks(
    snapshot: dict[str, Any],
    segment_id: str,
) -> list[dict[str, Any]]:
    return [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact.get("artifact_type") == "SEEDANCE_TASK"
        and artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == segment_id
        and artifact.get("status")
        not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]


def _package_root(store: ProjectStore, segment_id: str) -> Path:
    base = _package_base(store, segment_id)
    tasks = _current_seedance_tasks(store.snapshot(), segment_id)
    if not tasks:
        return base
    if len(tasks) != 1:
        raise CommandFailure(
            "CONFLICT",
            "multiple current Seedance tasks exist for the segment",
        )
    relative = tasks[0].get("media_metadata", {}).get("package_root")
    if not isinstance(relative, str) or not relative:
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "registered Seedance task has no package root",
        )
    root = (store.root / relative).resolve()
    version = int(tasks[0]["version"])
    expected = base if version == 1 else base / f"v{version:02d}"
    if not root.is_relative_to(store.root) or root != expected.resolve():
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "registered Seedance package root is not canonical",
        )
    return root


def _next_package_root(
    store: ProjectStore,
    segment_id: str,
    snapshot: dict[str, Any],
) -> Path:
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
    base = _package_base(store, segment_id)
    return base if version == 1 else base / f"v{version:02d}"


def _approval_artifacts(
    store: ProjectStore,
    approval: dict[str, Any],
) -> tuple[dict[str, Any], ...]:
    snapshot = store.snapshot()
    ids = approval.get("reviewed_artifact_ids")
    hashes = approval.get("reviewed_artifact_hashes")
    if (
        not isinstance(ids, list)
        or not isinstance(hashes, list)
        or len(ids) != len(hashes)
    ):
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "storyboard approval does not bind exact artifact ids and hashes",
        )
    artifacts: list[dict[str, Any]] = []
    for artifact_id, expected_hash in zip(ids, hashes):
        artifact = snapshot["artifacts"].get(artifact_id)
        if (
            artifact is None
            or artifact.get("sha256") != expected_hash
            or artifact.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}
        ):
            raise CommandFailure(
                "APPROVAL_STALE",
                "storyboard approval artifact is no longer current",
            )
        path = (store.root / artifact["relative_path"]).resolve()
        if (
            not path.is_relative_to(store.root)
            or not path.is_file()
            or file_sha256(path) != expected_hash
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "storyboard approval artifact bytes changed",
            )
        artifacts.append(artifact)
    return tuple(artifacts)


def _storyboard_approval(
    store: ProjectStore,
    segment_id: str,
    storyboard_id: str,
) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    snapshot = store.snapshot()
    required = {"STORYBOARD", "ANIMATIC", "STORYBOARD_REVIEW"}

    def exact_segment_artifacts(
        artifacts: tuple[dict[str, Any], ...],
        candidate_segment_id: str,
    ) -> tuple[dict[str, Any], ...]:
        selected = tuple(
            artifact
            for artifact in artifacts
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == candidate_segment_id
            and artifact.get("artifact_type") in required
        )
        current = tuple(
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == candidate_segment_id
            and artifact.get("artifact_type") in required
            and artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        )
        if (
            len(selected) != len(required)
            or {artifact["artifact_type"] for artifact in selected} != required
            or {artifact["artifact_id"] for artifact in selected}
            != {artifact["artifact_id"] for artifact in current}
        ):
            return ()
        return selected

    segment = snapshot["segments"].get(segment_id)
    if segment is None:
        raise CommandFailure(
            "INVALID_INPUT",
            "segment does not exist",
            {"segment_id": segment_id},
        )
    candidates = (
        ("segment", segment_id),
        ("episode", segment["episode_id"]),
    )
    for scope_type, scope_id in candidates:
        for approval in snapshot["approvals"].values():
            if not (
                approval.get("gate_type") == "STORYBOARD_GATE"
                and approval.get("scope_type") == scope_type
                and approval.get("scope_id") == scope_id
                and approval.get("status") == "APPROVED"
                and storyboard_id in approval.get("reviewed_artifact_ids", ())
            ):
                continue
            artifacts = _approval_artifacts(store, approval)
            if scope_type == "segment":
                selected = exact_segment_artifacts(artifacts, segment_id)
                if selected:
                    return approval, selected
                continue
            selected_by_segment: dict[str, tuple[dict[str, Any], ...]] = {}
            for active_segment_id in snapshot["episodes"].get(
                scope_id, {}
            ).get("segment_order", ()):
                selected_by_segment[active_segment_id] = exact_segment_artifacts(
                    artifacts, active_segment_id
                )
            if selected_by_segment and all(selected_by_segment.values()):
                return approval, selected_by_segment[segment_id]
    raise CommandFailure(
        "GATE_NOT_PASSED",
        "current segment or complete episode storyboard approval is required",
    )


def _segment_plan(
    gate_artifacts: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    plans = [
        artifact
        for artifact in gate_artifacts
        if artifact["artifact_type"] == "SEGMENT_PLAN"
    ]
    if len(plans) != 1:
        raise CommandFailure(
            "GATE_NOT_PASSED",
            "exactly one approved segment plan is required",
        )
    return plans[0]


def _validate_audio(audio: Any) -> dict[str, Any]:
    return validate_audio_intent(
        audio,
        allow_safe_legacy_mode_inference=True,
    )


def _audio_hard_constraint(audio: dict[str, Any]) -> str | None:
    if (
        audio.get("generated_background_music") is False
        and audio.get("subtitles") is False
        and audio.get("narration") is False
    ):
        return (
            "音频硬性要求：不生成背景音乐，不生成字幕，不生成旁白；"
            "仅生成 audio_intent 中声明的环境音、动作音效和限定角色发声。"
        )
    return None


def _package_context(
    store: ProjectStore,
    segment_id: str,
) -> dict[str, Any]:
    (
        segment,
        storyboard,
        storyboard_data,
        panel_artifacts,
        inherited_gate_artifacts,
    ) = _storyboard_bundle(store, segment_id)
    approval, storyboard_gate_artifacts = _storyboard_approval(
        store, segment_id, storyboard["artifact_id"]
    )
    segment_plan = _segment_plan(inherited_gate_artifacts)
    snapshot = store.snapshot()
    segment_record = snapshot["segments"][segment_id]
    segment_plan_facts = {
        key: segment_record[key]
        for key in (
            "segment_id",
            "episode_id",
            "order",
            "time_range",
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
    }
    audio = _validate_audio(segment.audio_intent)
    panel_bindings = [
        {
            "panel_id": panel["panel_id"],
            "sequence_index": panel["sequence_index"],
            "artifact_id": artifact["artifact_id"],
            "path": artifact["relative_path"],
            "sha256": artifact["sha256"],
        }
        for panel, artifact in zip(storyboard_data["panels"], panel_artifacts)
    ]
    reviewed = [
        {
            "artifact_id": artifact["artifact_id"],
            "sha256": artifact["sha256"],
        }
        for artifact in storyboard_gate_artifacts
    ]
    bindings = {
        "segment_plan": {
            "artifact_id": segment_plan["artifact_id"],
            "sha256": segment_plan["sha256"],
        },
        "segment_manifest_sha256": json_sha256(segment_plan_facts),
        "storyboard": {
            "artifact_id": storyboard["artifact_id"],
            "sha256": storyboard["sha256"],
        },
        "panels": panel_bindings,
        "storyboard_approval": {
            "approval_id": approval["approval_id"],
            "reviewed_artifacts": reviewed,
        },
    }
    package = {
        "segment_id": segment_id,
        "episode_id": segment.episode_id,
        "target_duration_seconds": segment.target_duration_seconds,
        "segment_plan": bindings["segment_plan"],
        "segment_manifest_sha256": bindings["segment_manifest_sha256"],
        "storyboard": bindings["storyboard"],
        "panel_ids": [item["panel_id"] for item in panel_bindings],
        "audio_intent": audio,
    }
    audio_hard_constraint = _audio_hard_constraint(audio)
    prompt_parts = [
        f"叙事目标：{segment.visual_continuity}；{segment.dialogue_intent}",
        "视觉锚点：严格使用 references.csv 中已批准素材。",
        f"定时表演：{segment.target_duration_seconds} 秒，按连续面板顺序完成故事节拍。",
        "镜头：保持连续构图和运动。",
        f"原生音画：{json.dumps(audio, ensure_ascii=False, sort_keys=True)}",
    ]
    if audio_hard_constraint is not None:
        prompt_parts.append(audio_hard_constraint)
    prompt_parts.extend(
        (
            f"连续性：从 {segment.entry_state} 到 {segment.exit_state}。",
            f"硬性禁止：{NO_TEXT_CONSTRAINT}",
        )
    )
    prompt = (
        "\n\n".join(prompt_parts)
        + "\n"
    )
    continuity = (
        f"入口：{segment.entry_state}\n"
        f"出口：{segment.exit_state}\n"
        f"连续性：{segment.visual_continuity}\n"
    )
    operator_guide = (
        "这是本地任务包。CLI 不会提交到 Seedance；"
        "操作员应在外部工具中人工导入，且不得生成字幕或独立 TTS。\n"
    )
    if audio_hard_constraint is not None:
        operator_guide += audio_hard_constraint + "\n"
    all_inputs: dict[str, dict[str, Any]] = {}
    for artifact in (
        storyboard,
        *panel_artifacts,
        *inherited_gate_artifacts,
        *storyboard_gate_artifacts,
    ):
        all_inputs[artifact["artifact_id"]] = artifact
    return {
        "segment": segment,
        "storyboard": storyboard,
        "panels": panel_artifacts,
        "approval": approval,
        "bindings": bindings,
        "package": package,
        "prompt": prompt,
        "references": panel_bindings,
        "continuity": continuity,
        "operator_guide": operator_guide,
        "input_artifacts": tuple(all_inputs.values()),
    }


def _write_context(root: Path, context: dict[str, Any]) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=True)
    (root / "segment.json").write_text(
        json.dumps(
            context["package"],
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "prompt.md").write_text(context["prompt"], encoding="utf-8")
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=(
            "panel_id",
            "sequence_index",
            "artifact_id",
            "path",
            "sha256",
        ),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(context["references"])
    (root / "references.csv").write_text(
        output.getvalue(),
        encoding="utf-8",
        newline="",
    )
    (root / "continuity.md").write_text(
        context["continuity"], encoding="utf-8"
    )
    (root / "operator_guide.md").write_text(
        context["operator_guide"], encoding="utf-8"
    )
    core = {
        "segment_id": context["segment"].segment_id,
        "status": "PASS",
        "bindings": context["bindings"],
        "checks": [
            "exact_six_files",
            "native_audio_video",
            "exact_no_text_constraint",
            "sequential_registered_panels",
            "hash_bound_storyboard_approval",
        ],
    }
    files = {
        name: {
            "sha256": file_sha256(root / name),
            "hash_scope": "file",
        }
        for name in CONTENT_NAMES
    }
    files["precheck.json"] = {
        "sha256": json_sha256(core),
        "hash_scope": "canonical_precheck_core",
    }
    manifest = {
        "files": files,
        "aggregate_sha256": json_sha256({"files": files}),
    }
    precheck = {**core, "package_manifest": manifest}
    (root / "precheck.json").write_text(
        json.dumps(precheck, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return precheck


def _read_package(root: Path) -> dict[str, Any]:
    return {
        "package": json.loads((root / "segment.json").read_text(encoding="utf-8")),
        "prompt": (root / "prompt.md").read_text(encoding="utf-8"),
        "references": list(
            csv.DictReader(
                (root / "references.csv")
                .read_text(encoding="utf-8")
                .splitlines()
            )
        ),
        "continuity": (root / "continuity.md").read_text(encoding="utf-8"),
        "operator_guide": (root / "operator_guide.md").read_text(
            encoding="utf-8"
        ),
        "precheck": json.loads(
            (root / "precheck.json").read_text(encoding="utf-8")
        ),
    }


def _expected_reference_rows(
    references: list[dict[str, Any]],
) -> list[dict[str, str]]:
    return [
        {
            "panel_id": item["panel_id"],
            "sequence_index": str(item["sequence_index"]),
            "artifact_id": item["artifact_id"],
            "path": item["path"],
            "sha256": item["sha256"],
        }
        for item in references
    ]


def _validate_package_root(
    store: ProjectStore,
    segment_id: str,
    root: Path,
    *,
    require_registered: bool,
) -> ValidationReport:
    errors: list[ValidationIssue] = []
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    } if root.is_dir() else set()
    expected_names = set(PACKAGE_NAMES)
    if actual != expected_names:
        errors.append(
            ValidationIssue(
                "INVALID_INPUT",
                "Seedance package must contain exactly the six declared files",
                ",".join(sorted(actual ^ expected_names)),
            )
        )
        return ValidationReport(tuple(errors))
    try:
        context = _package_context(store, segment_id)
        parsed = _read_package(root)
    except (CommandFailure, OSError, json.JSONDecodeError, csv.Error) as exc:
        code = exc.error_code if isinstance(exc, CommandFailure) else "INVALID_INPUT"
        message = exc.message if isinstance(exc, CommandFailure) else str(exc)
        return ValidationReport((ValidationIssue(code, message),))
    if parsed["package"] != context["package"]:
        errors.append(
            ValidationIssue(
                "ARTIFACT_HASH_MISMATCH",
                "segment.json does not bind the current segment facts",
            )
        )
    if parsed["prompt"] != context["prompt"] or NO_TEXT_CONSTRAINT not in parsed[
        "prompt"
    ]:
        errors.append(
            ValidationIssue(
                "INVALID_PROMPT",
                "prompt differs or omits the exact no-text constraint",
            )
        )
    if parsed["references"] != _expected_reference_rows(context["references"]):
        errors.append(
            ValidationIssue(
                "INVALID_STORYBOARD_SEQUENCE",
                "references do not match registered sequential panels",
            )
        )
    if parsed["continuity"] != context["continuity"]:
        errors.append(
            ValidationIssue(
                "ARTIFACT_HASH_MISMATCH",
                "continuity.md differs from the current segment",
            )
        )
    if parsed["operator_guide"] != context["operator_guide"]:
        errors.append(
            ValidationIssue(
                "INVALID_INPUT",
                "operator guide must state the local-only CLI contract",
            )
        )
    precheck = parsed["precheck"]
    core = {field: precheck.get(field) for field in PRECHECK_CORE_FIELDS}
    if (
        precheck.get("status") != "PASS"
        or core["bindings"] != context["bindings"]
    ):
        errors.append(
            ValidationIssue(
                "ARTIFACT_HASH_MISMATCH",
                "precheck does not bind current inputs",
            )
        )
    files = {
        name: {
            "sha256": file_sha256(root / name),
            "hash_scope": "file",
        }
        for name in CONTENT_NAMES
    }
    files["precheck.json"] = {
        "sha256": json_sha256(core),
        "hash_scope": "canonical_precheck_core",
    }
    expected_manifest = {
        "files": files,
        "aggregate_sha256": json_sha256({"files": files}),
    }
    if precheck.get("package_manifest") != expected_manifest:
        errors.append(
            ValidationIssue(
                "ARTIFACT_HASH_MISMATCH",
                "package aggregate manifest changed",
            )
        )
    if require_registered:
        snapshot = store.snapshot()
        tasks = [
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("artifact_type") == "SEEDANCE_TASK"
            and artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        ]
        if len(tasks) != 1:
            errors.append(
                ValidationIssue(
                    "ARTIFACT_MISSING",
                    "exactly one registered Seedance task is required",
                )
            )
        else:
            task = tasks[0]
            precheck_path = store.root / task["relative_path"]
            formal_files = {
                name: file_sha256(root / name) for name in PACKAGE_NAMES
            }
            formal_manifest = {
                "files": formal_files,
                "aggregate_sha256": json_sha256({"files": formal_files}),
            }
            if (
                precheck_path.resolve() != (root / "precheck.json").resolve()
                or not precheck_path.is_file()
                or file_sha256(precheck_path) != task["sha256"]
                or task.get("media_metadata", {}).get(
                    "formal_package_manifest"
                )
                != formal_manifest
                or task.get("media_metadata", {}).get(
                    "package_aggregate_sha256"
                )
                != formal_manifest["aggregate_sha256"]
            ):
                errors.append(
                    ValidationIssue(
                        "ARTIFACT_HASH_MISMATCH",
                        "registered Seedance aggregate does not match package bytes",
                    )
                )
    return ValidationReport(tuple(errors))


def precheck_seedance_package(
    store: ProjectStore,
    segment_id: str,
) -> ValidationReport:
    try:
        root = _package_root(store, segment_id)
    except CommandFailure as exc:
        return ValidationReport((ValidationIssue(exc.error_code, exc.message),))
    return _validate_package_root(
        store,
        segment_id,
        root,
        require_registered=True,
    )


def _artifact_id(
    store: ProjectStore,
    command_id: str,
    segment_id: str,
) -> str:
    return "artifact-" + uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|{command_id}|seedance|{segment_id}",
    ).hex


def _commit_plan(
    store: ProjectStore,
    segment_id: str,
    command_id: str,
    actor: str,
    context: dict[str, Any],
    stage: Path,
    final_root: Path,
) -> tuple[
    dict[str, Any],
    tuple[EventDraft, ...],
    tuple[PreparedFile, ...],
    dict[str, str],
]:
    source_root = stage
    precheck_source = stage / "precheck.json"
    current_precheck = (
        precheck_source
        if precheck_source.is_file()
        else final_root / "precheck.json"
    )
    current_root = stage if all(
        (stage / name).is_file() for name in PACKAGE_NAMES
    ) else final_root
    formal_files = {
        name: file_sha256(current_root / name) for name in PACKAGE_NAMES
    }
    formal_manifest = {
        "files": formal_files,
        "aggregate_sha256": json_sha256({"files": formal_files}),
    }
    snapshot = store.snapshot()
    version = 1 + max(
        (
            int(artifact["version"])
            for artifact in snapshot["artifacts"].values()
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") == "SEEDANCE_TASK"
        ),
        default=0,
    )
    relative = (final_root / "precheck.json").relative_to(store.root).as_posix()
    input_artifacts = context["input_artifacts"]
    payload = {
        "actor": actor,
        "segment_id": segment_id,
        "dry_run": False,
    }
    artifact = record_to_dict(
        ArtifactRecord(
            _artifact_id(store, command_id, segment_id),
            "SEEDANCE_TASK",
            "segment",
            segment_id,
            version,
            relative,
            file_sha256(current_precheck),
            current_precheck.stat().st_size,
            {
                "segment_id": segment_id,
                "package_root": final_root.relative_to(store.root).as_posix(),
                "package_aggregate_sha256": formal_manifest[
                    "aggregate_sha256"
                ],
                "formal_package_manifest": formal_manifest,
                "command_payload": payload,
            },
            None,
            tuple(item["sha256"] for item in input_artifacts),
            "VALIDATED",
            context["storyboard"]["created_at"],
            tuple(item["artifact_id"] for item in input_artifacts),
        )
    )
    replaced = _current_seedance_tasks(snapshot, segment_id)
    drafts = (
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                prior["artifact_id"],
                {"artifact_id": prior["artifact_id"]},
            )
            for prior in replaced
        ),
        EventDraft(
            "ARTIFACT_REGISTERED",
            "artifact",
            artifact["artifact_id"],
            {"artifact": artifact},
        ),
        EventDraft(
            "VIDEO_TASK_PRECHECKED",
            "segment",
            segment_id,
            {
                "segment_id": segment_id,
                "current_phase": "VIDEO_TASK_PRECHECKED",
                "package_hash": formal_manifest["aggregate_sha256"],
            },
        ),
    )
    files = tuple(
        PreparedFile(
            source_root / name,
            (final_root / name).relative_to(store.root).as_posix(),
        )
        for name in PACKAGE_NAMES
    )
    expected_hashes = {
        item["relative_path"]: item["sha256"] for item in input_artifacts
    }
    return artifact, drafts, files, expected_hashes


def build_seedance_package(
    store: ProjectStore,
    segment_id: str,
    command_id: str,
    actor: str,
    dry_run: bool = False,
) -> CommandResult:
    existing = [
        event
        for event in store._read_event_dicts()
        if event.get("command_id") == command_id
    ]
    if existing:
        artifact = next(
            (
                event.get("payload", {}).get("artifact")
                for event in existing
                if event.get("event_type") == "ARTIFACT_REGISTERED"
                and event.get("payload", {})
                .get("artifact", {})
                .get("artifact_type")
                == "SEEDANCE_TASK"
            ),
            None,
        )
        expected_payload = {
            "actor": actor,
            "segment_id": segment_id,
            "dry_run": dry_run,
        }
        if (
            artifact is None
            or existing[0].get("actor") != actor
            or artifact.get("owner_id") != segment_id
            or artifact.get("media_metadata", {}).get("command_payload")
            != expected_payload
        ):
            raise CommandFailure(
                "CONFLICT",
                "command_id is already used with a different payload",
            )
        report = precheck_seedance_package(store, segment_id)
        if not report.ok:
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "Seedance package changed during command replay",
                {
                    "errors": [
                        record_to_dict(error) for error in report.errors
                    ]
                },
            )
        context = _package_context(store, segment_id)
        if (
            artifact.get("input_artifact_ids")
            != [
                item["artifact_id"] for item in context["input_artifacts"]
            ]
            or artifact.get("input_artifact_hashes")
            != [item["sha256"] for item in context["input_artifacts"]]
        ):
            raise CommandFailure(
                "CONFLICT",
                "Seedance replay inputs differ from the committed command",
            )
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "built local Seedance package",
            {
                "artifact_id": artifact["artifact_id"],
                "package_root": artifact["media_metadata"]["package_root"],
            },
        )

    context = _package_context(store, segment_id)
    snapshot = store.snapshot()
    final_root = _next_package_root(store, segment_id, snapshot)
    stage = (
        store.root
        / "staging"
        / "seedance"
        / uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"{store.root}|{command_id}|seedance|{segment_id}",
        ).hex
    )
    pending = store.pending_transaction(command_id)
    if pending is not None:
        if dry_run:
            raise CommandFailure(
                "CONFLICT", "pending committed package is not a dry run"
            )
        report = _validate_package_root(
            store,
            segment_id,
            final_root,
            require_registered=False,
        )
        if not report.ok:
            raise CommandFailure(
                "CONFLICT",
                "pending Seedance package no longer matches current inputs",
            )
        artifact, drafts, files, expected_hashes = _commit_plan(
            store,
            segment_id,
            command_id,
            actor,
            context,
            stage,
            final_root,
        )
        store.recover_pending_transaction(
            command_id,
            actor,
            drafts,
            files,
            expected_hashes=expected_hashes,
        )
        return CommandResult(
            "built local Seedance package",
            {
                "artifact_id": artifact["artifact_id"],
                "package_root": final_root.relative_to(store.root).as_posix(),
            },
        )
    if final_root.exists() and any(final_root.iterdir()):
        raise CommandFailure(
            "CONFLICT", "the next Seedance package destination already exists"
        )
    _write_context(stage, context)
    staged_report = _validate_package_root(
        store,
        segment_id,
        stage,
        require_registered=False,
    )
    if not staged_report.ok:
        raise CommandFailure(
            "INVALID_INPUT",
            "staged Seedance package precheck failed",
            {
                "errors": [
                    record_to_dict(error) for error in staged_report.errors
                ]
            },
        )
    if dry_run:
        return CommandResult(
            "Seedance package dry run passed",
            {
                "package_root": final_root.relative_to(store.root).as_posix(),
                "dry_run": True,
            },
        )
    artifact, drafts, files, expected_hashes = _commit_plan(
        store,
        segment_id,
        command_id,
        actor,
        context,
        stage,
        final_root,
    )
    store.commit(
        command_id,
        actor,
        drafts,
        files,
        expected_hashes=expected_hashes,
    )
    return CommandResult(
        "built local Seedance package",
        {
            "artifact_id": artifact["artifact_id"],
            "package_root": final_root.relative_to(store.root).as_posix(),
        },
    )
