from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

from PIL import Image


RUNNER = Path(__file__).resolve()
WORKSPACE = RUNNER.parents[3]
sys.path.insert(0, str(WORKSPACE))

from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt


TRANSCRIPT = RUNNER.parent / "commands.v01.txt"
RUNNER_RELATIVE = RUNNER.relative_to(WORKSPACE).as_posix()
TEMP_ROOT = RUNNER.parent / f"_acceptance-{uuid.uuid4().hex}"
PROJECT = TEMP_ROOT / "projects" / "seedance-package-v1"
LOG: list[str] = []


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def emit(line: str = "") -> None:
    LOG.append(line)


def flush() -> None:
    TRANSCRIPT.write_text("\n".join(LOG) + "\n", encoding="utf-8")


def audit(operation: str, target: Path | str, details: Any) -> None:
    emit(f"LOCAL STEP {operation}")
    emit(f"TARGET {target}")
    emit("RESULT PASS")
    emit(json.dumps(details, ensure_ascii=False, sort_keys=True))
    emit()
    flush()


def write_bytes(path: Path, payload: bytes, operation: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    audit(
        operation,
        path,
        {"byte_size": len(payload), "sha256": sha256(path)},
    )


def write_text(path: Path, value: str, operation: str) -> None:
    write_bytes(path, value.encode("utf-8"), operation)


def write_json(path: Path, value: Any, operation: str) -> None:
    write_text(
        path,
        json.dumps(value, ensure_ascii=False),
        operation,
    )


def write_png(path: Path, color: str, operation: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), color).save(path)
    audit(
        operation,
        path,
        {
            "generator": "Pillow Image.new",
            "mode": "RGB",
            "size": [16, 16],
            "color": color,
            "byte_size": path.stat().st_size,
            "sha256": sha256(path),
            "external_api": False,
        },
    )


def run_cli(*args: str) -> dict[str, Any]:
    invocation = [sys.executable, "-m", "ai_manga_workflow.cli", *args]
    emit(f"$ {subprocess.list2cmdline(invocation)}")
    result = subprocess.run(
        invocation,
        cwd=WORKSPACE,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    emit(f"EXIT {result.returncode}")
    if result.stdout:
        emit("STDOUT")
        emit(result.stdout.rstrip())
    if result.stderr:
        emit("STDERR")
        emit(result.stderr.rstrip())
    emit()
    flush()
    if result.returncode != 0:
        raise RuntimeError(
            f"public CLI command failed with exit {result.returncode}: {args[0]}"
        )
    return json.loads(result.stdout)


def check(name: str, condition: bool, details: Any) -> None:
    emit(f"CHECK {name}: {'PASS' if condition else 'FAIL'}")
    emit(json.dumps(details, ensure_ascii=False, sort_keys=True))
    emit()
    flush()
    if not condition:
        raise AssertionError(name)


def read_registry(name: str) -> dict[str, Any]:
    path = PROJECT / "registry" / name
    value = json.loads(path.read_text(encoding="utf-8"))
    audit(
        "READ MATERIALIZED REGISTRY",
        path,
        {"entry_count": len(value), "sha256": sha256(path)},
    )
    return value


def read_events() -> list[dict[str, Any]]:
    path = PROJECT / "events" / "workflow.jsonl"
    value = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    audit(
        "READ EVENT LOG",
        path,
        {"event_count": len(value), "sha256": sha256(path)},
    )
    return value


def artifact_ids(result: dict[str, Any], artifact_type: str) -> list[str]:
    return [
        artifact_id
        for artifact_id, artifact in result["artifacts"].items()
        if artifact["artifact_type"] == artifact_type
    ]


def prepare_stage(
    stage_name: str,
    scope: str,
    scope_id: str,
    command_id: str,
) -> dict[str, Any]:
    return run_cli(
        "stage-prepare",
        "--project",
        str(PROJECT),
        "--stage",
        stage_name,
        "--scope",
        scope,
        "--scope-id",
        scope_id,
        "--command-id",
        command_id,
        "--json",
    )


def complete_stage(
    prepared: dict[str, Any],
    command_id: str,
    build_output: Callable[[Path], None],
) -> dict[str, Any]:
    output_root = PROJECT / prepared["allowed_output_root"]
    build_output(output_root)
    audit(
        "SPECIALIST OUTPUT READY",
        output_root,
        {
            "run_id": prepared["run_id"],
            "files": sorted(
                path.relative_to(output_root).as_posix()
                for path in output_root.rglob("*")
                if path.is_file()
            ),
        },
    )
    return run_cli(
        "stage-complete",
        "--project",
        str(PROJECT),
        "--run-id",
        prepared["run_id"],
        "--result-root",
        str(output_root),
        "--command-id",
        command_id,
        "--json",
    )


def approve(
    gate: str,
    scope: str,
    scope_id: str,
    reviewed_ids: list[str],
    command_id: str,
) -> dict[str, Any]:
    args = [
        "approve",
        "--project",
        str(PROJECT),
        "--gate",
        gate,
        "--scope",
        scope,
        "--scope-id",
        scope_id,
        "--decision",
        "PASS",
        "--note",
        "Reproducible public-CLI acceptance",
        "--command-id",
        command_id,
        "--json",
    ]
    for artifact_id in reviewed_ids:
        args.extend(["--artifact-id", artifact_id])
    return run_cli(*args)


def main() -> None:
    runner_sha = sha256(RUNNER)
    execution = subprocess.list2cmdline([sys.executable, *sys.argv])
    emit("# Seedance package workflow v1 — reproducible public-CLI acceptance")
    emit(f"RUNNER_RELATIVE_PATH {RUNNER_RELATIVE}")
    emit(f"RUNNER_SHA256 {runner_sha}")
    emit(f"RUNNER_EXECUTION_COMMAND {execution}")
    emit(f"FRESH_TEMP_ROOT {TEMP_ROOT}")
    emit(
        "BOUNDARY Public CLI subprocesses are the only state transitions; "
        "local Pillow files are specialist fixtures; no external API, browser, "
        "or clip is used."
    )
    emit()
    flush()

    TEMP_ROOT.mkdir(parents=True)
    audit(
        "CREATE UNIQUE TEMP ROOT",
        TEMP_ROOT,
        {
            "exists": TEMP_ROOT.is_dir(),
            "unique_name": TEMP_ROOT.name,
            "owned_by_runner": True,
        },
    )

    inputs = TEMP_ROOT / "inputs"
    brief_md = inputs / "brief.md"
    brief_json = inputs / "brief.json"
    write_text(
        brief_md,
        "# 9 秒验收\n\n角色在竹林步道完成两个非连续镜头。\n",
        "WRITE LOCAL BRIEF MARKDOWN FIXTURE",
    )
    write_json(
        brief_json,
        {
            "logline": "角色在竹林步道完成两个非连续镜头。",
            "audience": "流程验收",
            "genre": "轻喜剧",
            "visual_style": "写实背景与二维角色",
            "aspect_ratio": "9:16",
            "target_duration_seconds": 9,
            "prohibitions": ["无画面文字"],
            "open_questions": [],
        },
        "WRITE LOCAL BRIEF JSON FIXTURE",
    )

    run_cli(
        "project-init",
        "--root",
        str(PROJECT.parent),
        "--name",
        PROJECT.name,
        "--title",
        "Seedance workflow acceptance",
        "--seedance-durations",
        "9",
        "--command-id",
        "accept-project",
        "--json",
    )
    run_cli(
        "episode-init",
        "--project",
        str(PROJECT),
        "--episode",
        "ep001",
        "--title",
        "9 秒验收",
        "--duration",
        "9",
        "--command-id",
        "accept-episode",
        "--json",
    )
    brief = run_cli(
        "brief-create",
        "--project",
        str(PROJECT),
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--markdown",
        str(brief_md),
        "--data",
        str(brief_json),
        "--command-id",
        "accept-brief",
        "--json",
    )
    approve(
        "PROJECT_GATE",
        "episode",
        "ep001",
        brief["artifact_ids"],
        "accept-project-gate",
    )

    writer = prepare_stage("writer", "episode", "ep001", "accept-writer-prepare")

    def writer_output(root: Path) -> None:
        write_text(
            root / "episode_script.md",
            "# 剧本\n\n竹林步道上的两个镜头。\n",
            "WRITE WRITER SPECIALIST OUTPUT",
        )
        write_text(
            root / "script.json",
            "{}\n",
            "WRITE WRITER STRUCTURED OUTPUT",
        )

    complete_stage(writer, "accept-writer-complete", writer_output)

    script_review = prepare_stage(
        "script_review",
        "episode",
        "ep001",
        "accept-script-review-prepare",
    )

    def script_review_output(root: Path) -> None:
        write_text(
            root / "script_review.md",
            "PASS\n",
            "WRITE SCRIPT REVIEW SPECIALIST OUTPUT",
        )
        write_text(
            root / "verified_script.md",
            "# 已核验剧本\n",
            "WRITE VERIFIED SCRIPT OUTPUT",
        )
        write_text(
            root / "verified_script.json",
            "{}\n",
            "WRITE VERIFIED SCRIPT DATA OUTPUT",
        )

    script_review_done = complete_stage(
        script_review,
        "accept-script-review-complete",
        script_review_output,
    )
    approve(
        "SCRIPT_GATE",
        "episode",
        "ep001",
        artifact_ids(script_review_done, "SCRIPT")
        + artifact_ids(script_review_done, "SCRIPT_REVIEW"),
        "accept-script-gate",
    )

    visual = prepare_stage(
        "visual",
        "episode",
        "ep001",
        "accept-visual-prepare",
    )

    def visual_output(root: Path) -> None:
        write_png(
            root / "assets" / "hero.png",
            "magenta",
            "GENERATE LOCAL CHARACTER PNG FIXTURE",
        )
        write_png(
            root / "assets" / "bamboo.png",
            "green",
            "GENERATE LOCAL LOCATION PNG FIXTURE",
        )
        write_json(
            root / "visual_catalog.json",
            {
                "assets": [
                    {
                        "asset_id": "hero",
                        "asset_type": "character",
                        "reference_name": "菲比啾比",
                        "canonical_file": "assets/hero.png",
                        "fixed_traits": ["identity"],
                        "variable_traits": ["pose"],
                        "forbidden_drift": ["appearance"],
                        "applicable_segments": ["seg-001"],
                    },
                    {
                        "asset_id": "bamboo",
                        "asset_type": "location",
                        "canonical_file": "assets/bamboo.png",
                        "fixed_traits": ["bamboo"],
                        "variable_traits": ["camera"],
                        "forbidden_drift": ["place"],
                        "applicable_segments": ["seg-001"],
                    },
                ]
            },
            "WRITE VISUAL CATALOG SPECIALIST OUTPUT",
        )

    visual_done = complete_stage(
        visual,
        "accept-visual-complete",
        visual_output,
    )
    approve(
        "VISUAL_GATE",
        "episode",
        "ep001",
        list(visual_done["artifacts"]),
        "accept-visual-gate",
    )

    segment = prepare_stage(
        "segment_plan",
        "episode",
        "ep001",
        "accept-segment-prepare",
    )

    def segment_output(root: Path) -> None:
        write_json(
            root / "segments.json",
            {
                "episode_id": "ep001",
                "segments": [
                    {
                        "segment_id": "seg-001",
                        "order": 1,
                        "target_duration_seconds": 9,
                        "panel_count": 2,
                        "story_beats": ["enter", "speak"],
                        "dialogue_intent": "name",
                        "visual_continuity": "bamboo",
                        "entry_state": "hat",
                        "exit_state": "hat",
                        "character_asset_ids": ["hero"],
                        "location_asset_ids": ["bamboo"],
                        "prop_asset_ids": [],
                    }
                ],
            },
            "WRITE SEGMENT PLAN SPECIALIST OUTPUT",
        )
        write_text(
            root / "segment_review.md",
            "PASS\n",
            "WRITE SEGMENT REVIEW SPECIALIST OUTPUT",
        )

    segment_done = complete_stage(
        segment,
        "accept-segment-complete",
        segment_output,
    )
    approve(
        "SEGMENT_GATE",
        "episode",
        "ep001",
        artifact_ids(segment_done, "SEGMENT_PLAN"),
        "accept-segment-gate",
    )

    current_artifacts = read_registry("artifacts.json")
    visual_hashes = sorted(
        artifact["sha256"]
        for artifact in current_artifacts.values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
    )

    storyboard = prepare_stage(
        "storyboard",
        "segment",
        "seg-001",
        "accept-storyboard-prepare",
    )

    def storyboard_output(root: Path) -> None:
        write_png(
            root / "panels" / "panel_001.png",
            "red",
            "GENERATE LOCAL STORYBOARD PANEL 1",
        )
        write_png(
            root / "panels" / "panel_002.png",
            "blue",
            "GENERATE LOCAL STORYBOARD PANEL 2",
        )
        panels: list[dict[str, Any]] = []
        for index, story_beat in enumerate(("enter", "speak"), 1):
            panels.append(
                {
                    "panel_id": f"panel-{index:03d}",
                    "sequence_index": index,
                    "story_beat": story_beat,
                    "composition": "medium",
                    "character_positions": "center",
                    "action": "act",
                    "expression": "focused",
                    "camera_intent": "hold",
                    "continuity_state": "hat",
                    "visual_asset_hashes": visual_hashes,
                    "image_path": f"panels/panel_{index:03d}.png",
                }
            )
        write_json(
            root / "storyboard.json",
            {"segment_id": "seg-001", "panels": panels},
            "WRITE STORYBOARD SPECIALIST OUTPUT",
        )

    storyboard_done = complete_stage(
        storyboard,
        "accept-storyboard-complete",
        storyboard_output,
    )
    storyboard_id = artifact_ids(storyboard_done, "STORYBOARD")[0]
    grid_id = artifact_ids(storyboard_done, "STORYBOARD_GRID")[0]

    storyboard_review = prepare_stage(
        "storyboard_review",
        "segment",
        "seg-001",
        "accept-storyboard-review-prepare",
    )

    def storyboard_review_output(root: Path) -> None:
        write_text(
            root / "storyboard_review.md",
            "PASS\n",
            "WRITE STORYBOARD REVIEW SPECIALIST OUTPUT",
        )

    storyboard_review_done = complete_stage(
        storyboard_review,
        "accept-storyboard-review-complete",
        storyboard_review_output,
    )
    storyboard_review_id = artifact_ids(
        storyboard_review_done,
        "STORYBOARD_REVIEW",
    )[0]

    current_artifacts = read_registry("artifacts.json")
    character = next(
        artifact
        for artifact in current_artifacts.values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
        and artifact["media_metadata"].get("asset_id") == "hero"
    )
    prompt_source = {
        "schema_version": "1.0",
        "segment_id": "seg-001",
        "duration_seconds": 9,
        "scene": "bamboo path",
        "look_and_feel": "real background and 2D character",
        "characters": [
            {
                "name": "菲比啾比",
                "visual_asset_id": character["artifact_id"],
                "persistent_rule": "hat",
            }
        ],
        "shots": [
            {
                "shot_number": 1,
                "panel_id": "panel-001",
                "start_seconds": 0,
                "end_seconds": 3,
                "framing_and_composition": "medium",
                "camera": "static",
                "beats": [
                    {
                        "kind": "action",
                        "character": "菲比啾比",
                        "description": "nods",
                    }
                ],
            },
            {
                "shot_number": 2,
                "panel_id": "panel-002",
                "start_seconds": 5,
                "end_seconds": 8,
                "framing_and_composition": "close",
                "camera": "push",
                "beats": [
                    {
                        "kind": "dialogue",
                        "speaker": "菲比啾比",
                        "tone": "polite",
                        "text": "菲比啾比",
                        "synchronous_action": "touches hat",
                    }
                ],
            },
        ],
    }

    prompt = prepare_stage(
        "seedance_prompt",
        "segment",
        "seg-001",
        "accept-prompt-prepare",
    )

    def prompt_output(root: Path) -> None:
        write_json(
            root / "prompt_source.json",
            prompt_source,
            "WRITE SEEDANCE PROMPT SOURCE SPECIALIST OUTPUT",
        )
        compiled = compile_seedance_prompt(prompt_source).encode("utf-8")
        write_bytes(
            root / "Seedance提示词.txt",
            compiled,
            "COMPILE DETERMINISTIC SEEDANCE PROMPT OUTPUT",
        )

    prompt_done = complete_stage(
        prompt,
        "accept-prompt-complete",
        prompt_output,
    )
    prompt_id = artifact_ids(prompt_done, "SEEDANCE_PROMPT")[0]
    prompt_source_id = artifact_ids(prompt_done, "SEEDANCE_PROMPT_SOURCE")[0]
    check(
        "9-second segment accepts two non-contiguous prompt ranges",
        prompt_source["duration_seconds"] == 9
        and [
            (shot["start_seconds"], shot["end_seconds"])
            for shot in prompt_source["shots"]
        ]
        == [(0, 3), (5, 8)],
        {
            "accepted_prompt_source_artifact_id": prompt_source_id,
            "duration_seconds": 9,
            "ranges": [[0, 3], [5, 8]],
        },
    )

    prompt_review = prepare_stage(
        "seedance_review",
        "segment",
        "seg-001",
        "accept-prompt-review-prepare",
    )

    def prompt_review_output(root: Path) -> None:
        write_json(
            root / "prompt_review.json",
            {
                "status": "PASS",
                "prompt_artifact_id": prompt_id,
                "prompt_sha256": prompt_done["artifacts"][prompt_id]["sha256"],
                "grid_artifact_id": grid_id,
                "grid_sha256": storyboard_done["artifacts"][grid_id]["sha256"],
                "character_hashes": {
                    character["artifact_id"]: character["sha256"]
                },
                "shot_mappings": prompt_done["artifacts"][prompt_source_id][
                    "media_metadata"
                ]["shot_bindings"],
            },
            "WRITE SEEDANCE PROMPT REVIEW SPECIALIST OUTPUT",
        )

    prompt_review_done = complete_stage(
        prompt_review,
        "accept-prompt-review-complete",
        prompt_review_output,
    )
    prompt_review_id = artifact_ids(
        prompt_review_done,
        "SEEDANCE_PROMPT_REVIEW",
    )[0]

    gate_ids = [
        storyboard_id,
        grid_id,
        storyboard_review_id,
        prompt_id,
        prompt_review_id,
        character["artifact_id"],
    ]
    gate = approve(
        "STORYBOARD_GATE",
        "segment",
        "seg-001",
        gate_ids,
        "accept-storyboard-gate",
    )
    approvals = read_registry("approvals.json")
    gate_record = approvals[gate["approval_id"]]
    current_artifacts = read_registry("artifacts.json")
    expected_hashes = {
        artifact["sha256"]
        for artifact in current_artifacts.values()
        if artifact["artifact_id"] in gate_ids
    }
    check(
        "STORYBOARD_GATE hash-binds required core and character",
        set(gate_record["reviewed_artifact_ids"]) == set(gate_ids)
        and set(gate_record["reviewed_artifact_hashes"]) == expected_hashes,
        {
            "reviewed_artifact_ids": gate_record["reviewed_artifact_ids"],
            "reviewed_artifact_hashes": gate_record[
                "reviewed_artifact_hashes"
            ],
        },
    )

    package = run_cli(
        "seedance-pack-build",
        "--project",
        str(PROJECT),
        "--segment-id",
        "seg-001",
        "--command-id",
        "accept-package",
        "--json",
    )
    package_root = PROJECT / package["package_root"]
    package_files = sorted(
        path.relative_to(package_root).as_posix()
        for path in package_root.rglob("*")
        if path.is_file()
    )
    audit(
        "LIST OPERATOR PACKAGE",
        package_root,
        {"files": package_files},
    )
    expected_package_files = [
        "Seedance提示词.txt",
        "多宫格分镜.png",
        "角色图/菲比啾比.png",
    ]
    check(
        "seedance-pack-build outputs exactly the lean operator folder",
        package_files == expected_package_files,
        package_files,
    )
    check(
        "operator package excludes reports and generated media",
        not any(
            path.suffix.lower()
            in {".json", ".csv", ".md", ".mp4", ".wav", ".srt"}
            for path in package_root.rglob("*")
            if path.is_file()
        ),
        package_files,
    )

    events_before = read_events()
    run_cli(
        "stage-prepare",
        "--project",
        str(PROJECT),
        "--stage",
        "seedance_prompt",
        "--scope",
        "segment",
        "--scope-id",
        "seg-001",
        "--command-id",
        "accept-prompt-prepare",
        "--json",
    )
    run_cli(
        "stage-complete",
        "--project",
        str(PROJECT),
        "--run-id",
        prompt["run_id"],
        "--result-root",
        str(PROJECT / prompt["allowed_output_root"]),
        "--command-id",
        "accept-prompt-complete",
        "--json",
    )
    run_cli(
        "seedance-pack-build",
        "--project",
        str(PROJECT),
        "--segment-id",
        "seg-001",
        "--command-id",
        "accept-package",
        "--json",
    )
    events_after = read_events()
    appended = events_after[len(events_before) :]
    forbidden_events = [
        event["event_type"]
        for event in appended
        if "PANEL" in event["event_type"] or "REDRAW" in event["event_type"]
    ]
    check(
        "unchanged prompt/package replay creates no panel or redraw event",
        not forbidden_events,
        {
            "events_before": len(events_before),
            "events_after": len(events_after),
            "appended_event_types": [
                event["event_type"] for event in appended
            ],
        },
    )

    status_before = run_cli(
        "status",
        "--project",
        str(PROJECT),
        "--episode",
        "ep001",
        "--json",
    )
    next_action = run_cli(
        "next-action",
        "--project",
        str(PROJECT),
        "--episode",
        "ep001",
        "--json",
    )
    current_artifacts = read_registry("artifacts.json")
    raw_video_present = any(
        artifact["artifact_type"] == "RAW_VIDEO"
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
        for artifact in current_artifacts.values()
    )
    check(
        "status truthfully waits for a real clip at video import",
        not raw_video_present
        and status_before["current_phase"] == "VIDEO_PRODUCTION"
        and status_before["segments"]["seg-001"] == "VIDEO_TASK_PRECHECKED"
        and "import the real Seedance clip" in next_action["next_action"],
        {
            "raw_video_present": raw_video_present,
            "status": status_before,
            "next_action": next_action,
        },
    )

    validate_before = run_cli(
        "validate",
        "--project",
        str(PROJECT),
        "--json",
    )
    registry_names = (
        "artifacts.json",
        "approvals.json",
        "repairs.json",
        "agent_runs.json",
        "status.json",
    )
    registry_before = {
        name: read_registry(name) for name in registry_names
    }
    registry_hashes_before = {
        name: sha256(PROJECT / "registry" / name) for name in registry_names
    }
    audit(
        "CAPTURE PRE-REBUILD REGISTRY HASHES",
        PROJECT / "registry",
        registry_hashes_before,
    )

    for name in registry_names:
        target = (PROJECT / "registry" / name).resolve()
        expected_parent = (PROJECT / "registry").resolve()
        if target.parent != expected_parent:
            raise AssertionError(f"unsafe registry delete target: {target}")
        target.unlink()
        audit(
            "DELETE MATERIALIZED REGISTRY FOR EVENT-ONLY REBUILD",
            target,
            {"deleted": not target.exists(), "recoverable_from_events": True},
        )

    rebuild = run_cli(
        "rebuild-status",
        "--project",
        str(PROJECT),
        "--json",
    )
    status_after = run_cli(
        "status",
        "--project",
        str(PROJECT),
        "--episode",
        "ep001",
        "--json",
    )
    validate_after = run_cli(
        "validate",
        "--project",
        str(PROJECT),
        "--json",
    )
    registry_after = {
        name: read_registry(name) for name in registry_names
    }
    registry_hashes_after = {
        name: sha256(PROJECT / "registry" / name) for name in registry_names
    }
    audit(
        "CAPTURE POST-REBUILD REGISTRY HASHES",
        PROJECT / "registry",
        registry_hashes_after,
    )
    check(
        "validate and rebuild-status agree before and after registry rebuild",
        validate_before["ok"]
        and validate_after["ok"]
        and status_before == status_after
        and registry_before == registry_after
        and registry_hashes_before == registry_hashes_after,
        {
            "rebuild": rebuild,
            "validate_before_ok": validate_before["ok"],
            "validate_after_ok": validate_after["ok"],
            "status_equal": status_before == status_after,
            "registry_json_equal": registry_before == registry_after,
            "registry_hashes_before": registry_hashes_before,
            "registry_hashes_after": registry_hashes_after,
        },
    )

    emit("ACCEPTANCE RESULT: PASS")
    emit(f"TEMP PROJECT (captured before cleanup): {PROJECT}")
    emit()
    flush()

    resolved_temp = TEMP_ROOT.resolve()
    if (
        resolved_temp.parent != RUNNER.parent.resolve()
        or not resolved_temp.name.startswith("_acceptance-")
    ):
        raise AssertionError(f"unsafe cleanup target: {resolved_temp}")
    shutil.rmtree(resolved_temp)
    audit(
        "CLEANUP OWNED UNIQUE TEMP ROOT",
        resolved_temp,
        {
            "removed": not resolved_temp.exists(),
            "recovery": "not retained; full evidence is in transcript",
        },
    )
    emit("RUNNER EXECUTION EXIT 0")
    flush()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        emit(f"ACCEPTANCE RESULT: FAIL — {type(error).__name__}: {error}")
        emit("RUNNER EXECUTION EXIT 1")
        emit(f"FAILED TEMP ROOT RETAINED {TEMP_ROOT}")
        flush()
        raise
