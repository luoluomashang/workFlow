from __future__ import annotations

# ruff: noqa: F401, F811

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import AgentRunRecord, EventDraft, PreparedFile, record_to_dict
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.approvals import record_approval
from ai_manga_workflow.services.discussions import record_discussion
from ai_manga_workflow.services.project import utc_now
from ai_manga_workflow.services.stages import complete_stage, prepare_stage
from tests.helpers import (
    approved_segment_project,
    approved_visual_project,
    initialized_episode,
    json_stdout,
    make_av_clip,
    make_segment_av_clip,
    mutate_registered_brief,
    prechecked_video_project,
    prepared_writer_stage,
    prechecked_storyboard_project,
    project_with_script_review_artifact,
    run_cli,
    write_approved_brief_sources,
    write_valid_png_fixture,
)


def test_public_cli_and_readme_describe_active_seedance_package_contract():
    help_result = run_cli("--help")
    assert help_result.returncode == 0, help_result.stderr
    help_text = help_result.stdout
    removed_animatic_command = "storyboard-" + "animatic-build"
    assert removed_animatic_command not in help_text
    assert "storyboard-redraw-prepare" in help_text
    assert "seedance-pack-build" in help_text

    readme_text = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    assert "Seedance提示词.txt" in readme_text
    assert "多宫格分镜.png" in readme_text
    assert "角色图/" in readme_text
    assert "--artifact-id STORYBOARD_ID" in readme_text

    required_order = (
        "storyboard-review-prepare-001",
        "storyboard-review-complete-001",
        "prompt-prepare-001",
        "prompt-complete-001",
        "prompt-review-prepare-001",
        "prompt-review-complete-001",
        "gate-storyboard-001",
    )
    positions = [readme_text.index(token) for token in required_order]
    assert positions == sorted(positions)

    agent_text = (Path(__file__).parents[1] / "agent.md").read_text(encoding="utf-8")
    assert "`STORYBOARD`" in agent_text


def test_project_gate_binds_both_brief_files(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "brief-1", "--json",
    )
    assert created.returncode == 0, created.stderr
    artifact_ids = json_stdout(created)["artifact_ids"]
    approve_args = [
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--decision", "PASS", "--note", "目标明确",
        "--command-id", "approve-brief", "--json",
    ]
    for artifact_id in artifact_ids:
        approve_args.extend(["--artifact-id", artifact_id])
    approved = run_cli(*approve_args)
    assert approved.returncode == 0, approved.stderr
    assert json_stdout(approved)["current_phase"] == "SCRIPT_DRAFT"


def test_minor_fix_creates_open_repair_and_never_advances(tmp_path):
    project, artifact_id = project_with_script_review_artifact(tmp_path)
    from ai_manga_workflow.kernel.store import ProjectStore
    script_id = next(key for key, value in ProjectStore(project).snapshot()["artifacts"].items() if value["artifact_type"] == "SCRIPT" and value["status"] == "VALIDATED")
    result = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", artifact_id, "--artifact-id", script_id, "--decision", "MINOR_FIX",
        "--note", "压缩第二场台词", "--command-id", "script-minor", "--json",
    )
    assert result.returncode == 0, result.stderr
    body = json_stdout(result)
    assert body["current_phase"] == "SCRIPT_REVIEW"
    assert body["repair_status"] == "OPEN"
    assert body["approval_status"] != "APPROVED"


def test_stage_completion_rejects_stale_inputs_and_output_escape(tmp_path):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    packet_data = json.loads(packet.read_text(encoding="utf-8"))
    assert packet_data["allowed_output_root"].startswith("staging/")
    mutate_registered_brief(project)
    result = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(project / packet_data["allowed_output_root"]), "--command-id", "complete-writer", "--json",
    )
    assert result.returncode == 5
    assert json_stdout(result)["error_code"] in {"TASK_PACKET_STALE", "CONFLICT"}


def test_script_gate_requires_explicit_script_and_review(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    result = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", review_id, "--decision", "PASS", "--note", "x",
        "--command-id", "only-review", "--json",
    )
    assert result.returncode == 3
    assert json_stdout(result)["error_code"] == "GATE_NOT_PASSED"


def test_submitted_repair_is_verified_only_by_review_of_submitted_artifacts(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    from ai_manga_workflow.kernel.store import ProjectStore
    script_id = next(key for key, value in ProjectStore(project).snapshot()["artifacts"].items() if value["artifact_type"] == "SCRIPT" and value["status"] == "VALIDATED")
    minor = run_cli("approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode", "--scope-id", "ep001", "--artifact-id", review_id, "--artifact-id", script_id, "--decision", "MINOR_FIX", "--note", "修复", "--command-id", "minor", "--json")
    assert minor.returncode == 0
    repair_id = json_stdout(minor)["approval_id"]
    repair = next(key for key, value in ProjectStore(project).snapshot()["repairs"].items() if value["source_approval_id"] == repair_id)
    submitted = run_cli("repair-submit", "--project", str(project), "--repair-id", repair, "--artifact-id", review_id, "--artifact-id", script_id, "--command-id", "submit", "--json")
    assert submitted.returncode == 0, submitted.stderr
    passed = run_cli("approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode", "--scope-id", "ep001", "--artifact-id", review_id, "--artifact-id", script_id, "--decision", "PASS", "--note", "已修复", "--command-id", "pass", "--json")
    assert passed.returncode == 0, passed.stderr
    assert ProjectStore(project).snapshot()["repairs"][repair]["status"] == "VERIFIED"


def test_packet_tampering_and_output_escape_are_rejected_separately(tmp_path):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    body = json.loads(packet.read_text(encoding="utf-8"))
    outside = run_cli("stage-complete", "--project", str(project), "--run-id", run_id, "--result-root", str(tmp_path / "outside"), "--command-id", "outside", "--json")
    assert outside.returncode == 5
    assert json_stdout(outside)["error_code"] == "OUTPUT_SCOPE_VIOLATION"
    body["required_outputs"] = ["evil.txt"]
    packet.write_text(json.dumps(body), encoding="utf-8")
    tampered = run_cli("stage-complete", "--project", str(project), "--run-id", run_id, "--result-root", str(project / body["allowed_output_root"]), "--command-id", "tampered", "--json")
    assert tampered.returncode == 5
    assert json_stdout(tampered)["error_code"] == "TASK_PACKET_STALE"


@pytest.mark.parametrize("gate,required", [
    ("PROJECT_GATE", {"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"}), ("SCRIPT_GATE", {"SCRIPT", "SCRIPT_REVIEW"}),
    ("VISUAL_GATE", {"VISUAL_CATALOG", "VISUAL_ASSET"}), ("SEGMENT_GATE", {"SEGMENT_PLAN"}),
    ("ROUGH_CUT_GATE", {"ROUGH_CUT", "ROUGH_CUT_REPORT"}),
    ("FINAL_GATE", {"FINAL_VIDEO"}),
])
def test_every_gate_requires_the_complete_explicit_reviewed_type_set(tmp_path, gate, required):
    from ai_manga_workflow.kernel.models import ArtifactRecord, EventDraft, PreparedFile, record_to_dict
    from ai_manga_workflow.kernel.hashing import file_sha256
    from ai_manga_workflow.kernel.store import ProjectStore
    from ai_manga_workflow.services.project import utc_now
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    ids = []
    if gate == "VISUAL_GATE":
        asset_source = project / "staging" / "visual_asset.png"
        asset_source.write_bytes(b"canonical")
        asset_relative = (
            "episodes/ep001/03_visual_assets/assets/visual_asset.v01.png"
        )
        metadata = {
            "asset_id": "visual",
            "asset_type": "character",
            "fixed_traits": [],
            "variable_traits": [],
            "forbidden_drift": [],
            "applicable_segments": [],
        }
        asset = record_to_dict(
            ArtifactRecord(
                "a-visual",
                "VISUAL_ASSET",
                "episode",
                "ep001",
                1,
                asset_relative,
                file_sha256(asset_source),
                asset_source.stat().st_size,
                metadata,
                None,
                (),
                "VALIDATED",
                utc_now(),
            )
        )
        store.commit(
            "register-VISUAL_GATE-asset",
            "test",
            (
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    asset["artifact_id"],
                    {"artifact": asset},
                ),
            ),
            (PreparedFile(asset_source, asset_relative),),
        )
        catalog_source = project / "staging" / "visual_catalog.json"
        catalog_source.write_text(
            json.dumps(
                {
                    "assets": [
                        {
                            **metadata,
                            "source_file": "assets/visual_asset.png",
                            "canonical_file": asset_relative,
                            "artifact_id": asset["artifact_id"],
                            "sha256": asset["sha256"],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        catalog_relative = (
            "episodes/ep001/03_visual_assets/visual_catalog.v01.json"
        )
        catalog = record_to_dict(
            ArtifactRecord(
                "a-catalog",
                "VISUAL_CATALOG",
                "episode",
                "ep001",
                1,
                catalog_relative,
                file_sha256(catalog_source),
                catalog_source.stat().st_size,
                {},
                None,
                (),
                "VALIDATED",
                utc_now(),
            )
        )
        store.commit(
            "register-VISUAL_GATE-catalog",
            "test",
            (
                EventDraft(
                    "ARTIFACT_REGISTERED",
                    "artifact",
                    catalog["artifact_id"],
                    {"artifact": catalog},
                ),
            ),
            (PreparedFile(catalog_source, catalog_relative),),
        )
        ids.extend((catalog["artifact_id"], asset["artifact_id"]))
    else:
        for index, artifact_type in enumerate(sorted(required)):
            source = project / "staging" / f"{artifact_type}.txt"
            source.write_text(json.dumps({"logline": "x", "audience": "x", "genre": "x", "visual_style": "x", "target_duration_seconds": 90}) if artifact_type == "EPISODE_BRIEF_DATA" else artifact_type, encoding="utf-8")
            relative = f"episodes/ep001/01_script/{artifact_type.lower()}.v01.txt"
            artifact = record_to_dict(ArtifactRecord(f"a-{index}", artifact_type, "episode", "ep001", 1, relative, file_sha256(source), source.stat().st_size, {}, None, (), "VALIDATED", utc_now()))
            store.commit(f"register-{gate}-{index}", "test", (EventDraft("ARTIFACT_REGISTERED", "artifact", artifact["artifact_id"], {"artifact": artifact}),), (PreparedFile(source, relative),))
            ids.append(artifact["artifact_id"])
    missing = run_cli("approve", "--project", str(project), "--gate", gate, "--scope", "episode", "--scope-id", "ep001", "--artifact-id", ids[0], "--decision", "PASS", "--note", "x", "--command-id", f"missing-{gate}", "--json")
    if len(required) > 1:
        assert missing.returncode == 3
    else:
        assert missing.returncode == 0
    complete = run_cli("approve", "--project", str(project), "--gate", gate, "--scope", "episode", "--scope-id", "ep001", *sum((["--artifact-id", item] for item in ids), []), "--decision", "PASS", "--note", "x", "--command-id", f"complete-{gate}", "--json")
    if len(required) > 1:
        assert complete.returncode == 0, complete.stderr


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg required",
)
def test_video_gate_is_segment_only_and_requires_exact_current_review_facts(
    prechecked_video_project,
    tmp_path,
):
    imported = run_cli(
        "video-import",
        "--project",
        str(prechecked_video_project.root),
        "--segment",
        "seg-001",
        "--source",
        str(make_segment_av_clip(prechecked_video_project, "seg-001", tmp_path / "gate.mp4")),
        "--command-id",
        "gate-import",
        "--json",
    )
    assert imported.returncode == 0, imported.stderr
    data = json_stdout(imported)
    evidence_ids = [
        data["artifact_id"],
        data["review_artifact_id"],
        data["first_frame_artifact_id"],
        data["last_frame_artifact_id"],
    ]
    episode = run_cli(
        "approve",
        "--project",
        str(prechecked_video_project.root),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        *sum(
            (["--artifact-id", artifact_id] for artifact_id in evidence_ids),
            [],
        ),
        "--decision",
        "PASS",
        "--note",
        "invalid scope",
        "--command-id",
        "episode-video-gate",
        "--json",
    )
    assert episode.returncode == 2
    incomplete = run_cli(
        "approve",
        "--project",
        str(prechecked_video_project.root),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "segment",
        "--scope-id",
        "seg-001",
        "--artifact-id",
        data["artifact_id"],
        "--artifact-id",
        data["review_artifact_id"],
        "--decision",
        "PASS",
        "--note",
        "missing frames",
        "--command-id",
        "incomplete-video-gate",
        "--json",
    )
    assert incomplete.returncode == 3
    complete = run_cli(
        "approve",
        "--project",
        str(prechecked_video_project.root),
        "--gate",
        "VIDEO_GATE",
        "--scope",
        "segment",
        "--scope-id",
        "seg-001",
        *sum(
            (["--artifact-id", artifact_id] for artifact_id in evidence_ids),
            [],
        ),
        "--decision",
        "PASS",
        "--note",
        "complete",
        "--command-id",
        "complete-video-gate",
        "--json",
    )
    assert complete.returncode == 0, complete.stderr


def test_discussion_and_brief_command_replays_are_idempotent(tmp_path):
    project = initialized_episode(tmp_path)
    source = tmp_path / "notes.md"
    source.write_text("讨论", encoding="utf-8")
    first = run_cli("discussion-record", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--source", str(source), "--command-id", "discussion-replay", "--json")
    second = run_cli("discussion-record", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--source", str(source), "--command-id", "discussion-replay", "--json")
    assert first.returncode == second.returncode == 0
    assert json_stdout(first)["artifact_id"] == json_stdout(second)["artifact_id"]
    changed = run_cli("discussion-record", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--source", str(source), "--command-id", "discussion-replay", "--actor", "other", "--json")
    assert changed.returncode == 5


def _event_count(project: Path, command_id: str) -> int:
    return sum(
        event.get("command_id") == command_id
        for event in ProjectStore(project)._read_event_dicts()
    )


def _approval_stale_ids(project: Path, command_id: str) -> set[str]:
    return {
        event["aggregate_id"]
        for event in ProjectStore(project)._read_event_dicts()
        if event.get("command_id") == command_id
        and event.get("event_type") == "APPROVAL_STALE"
    }


def _write_writer_outputs(root: Path, script: str = "# 剧本\n") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "episode_script.md").write_text(script, encoding="utf-8")
    (root / "script.json").write_text("{}\n", encoding="utf-8")


def test_all_eight_mutations_replay_identical_intent_and_reject_changed_intent(tmp_path):
    project = initialized_episode(tmp_path)
    source = tmp_path / "discussion.md"
    source.write_text("讨论", encoding="utf-8")
    decision_source = tmp_path / "decision.md"
    decision_source.write_text("决定", encoding="utf-8")
    md, data = write_approved_brief_sources(tmp_path)

    discussion_args = ("discussion-record", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--source", str(source), "--command-id", "replay-discussion", "--json")
    first = run_cli(*discussion_args)
    replay = run_cli(*discussion_args)
    assert first.returncode == replay.returncode == 0
    assert json_stdout(first)["artifact_id"] == json_stdout(replay)["artifact_id"]
    assert _event_count(project, "replay-discussion") == 1
    changed = run_cli(*discussion_args[:-1], "--actor", "other", "--json")
    assert changed.returncode == 5

    decision_args = ("discussion-decide", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--source", str(decision_source), "--command-id", "replay-decision", "--json")
    first = run_cli(*decision_args)
    replay = run_cli(*decision_args)
    assert first.returncode == replay.returncode == 0
    assert json_stdout(first)["artifact_id"] == json_stdout(replay)["artifact_id"]
    assert _event_count(project, "replay-decision") == 1
    assert run_cli(*decision_args[:-1], "--actor", "other", "--json").returncode == 5

    brief_args = ("brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001", "--markdown", str(md), "--data", str(data), "--command-id", "replay-brief", "--json")
    first = run_cli(*brief_args)
    replay = run_cli(*brief_args)
    brief_ids = json_stdout(first)["artifact_ids"]
    assert first.returncode == replay.returncode == 0
    assert brief_ids == json_stdout(replay)["artifact_ids"]
    assert _event_count(project, "replay-brief") == 2
    assert run_cli(*brief_args[:-1], "--actor", "other", "--json").returncode == 5
    swapped_brief = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(data), "--data", str(md), "--command-id", "replay-brief", "--json",
    )
    assert swapped_brief.returncode == 5

    approve_args = [
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--decision", "PASS", "--note", "通过",
        "--command-id", "replay-approval", "--json",
    ]
    for artifact_id in brief_ids:
        approve_args.extend(["--artifact-id", artifact_id])
    first = run_cli(*approve_args)
    replay = run_cli(*approve_args)
    assert first.returncode == replay.returncode == 0
    assert json_stdout(first)["approval_id"] == json_stdout(replay)["approval_id"]
    approval_events = _event_count(project, "replay-approval")
    assert approval_events == 3
    changed_approval = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--decision", "PASS", "--note", "通过",
        "--artifact-id", brief_ids[0], "--command-id", "replay-approval", "--json",
    )
    assert changed_approval.returncode == 5
    assert _event_count(project, "replay-approval") == approval_events

    prepare_args = ("stage-prepare", "--project", str(project), "--stage", "writer", "--scope", "episode", "--scope-id", "ep001", "--command-id", "replay-prepare", "--json")
    first = run_cli(*prepare_args)
    replay = run_cli(*prepare_args)
    prepare_body = json_stdout(first)
    assert first.returncode == replay.returncode == 0
    assert prepare_body["run_id"] == json_stdout(replay)["run_id"]
    assert _event_count(project, "replay-prepare") == 1
    assert run_cli(*prepare_args[:-1], "--actor", "other", "--json").returncode == 5

    result_root = project / prepare_body["allowed_output_root"]
    _write_writer_outputs(result_root)
    complete_args = ("stage-complete", "--project", str(project), "--run-id", prepare_body["run_id"], "--result-root", str(result_root), "--command-id", "replay-complete", "--json")
    first = run_cli(*complete_args)
    replay = run_cli(*complete_args)
    assert first.returncode == replay.returncode == 0
    assert set(json_stdout(first)["artifacts"]) == set(json_stdout(replay)["artifacts"])
    completion_events = _event_count(project, "replay-complete")
    assert completion_events == 4
    changed_complete = run_cli(
        "stage-complete", "--project", str(project), "--run-id", prepare_body["run_id"],
        "--result-root", str(tmp_path / "different-root"), "--command-id", "replay-complete", "--json",
    )
    assert changed_complete.returncode == 5
    assert _event_count(project, "replay-complete") == completion_events

    repair_args = [
        "repair-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--severity", "MINOR", "--problem", "修复", "--required-change", "调整",
        "--locked-artifact-id", brief_ids[0], "--command-id", "replay-repair-create", "--json",
    ]
    first = run_cli(*repair_args)
    replay = run_cli(*repair_args)
    repair_id = json_stdout(first)["repair_id"]
    assert first.returncode == replay.returncode == 0
    assert repair_id == json_stdout(replay)["repair_id"]
    assert _event_count(project, "replay-repair-create") == 1
    changed_repair = run_cli(
        "repair-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--severity", "MINOR", "--problem", "修复", "--required-change", "调整",
        "--command-id", "replay-repair-create", "--json",
    )
    assert changed_repair.returncode == 5

    submit_args = [
        "repair-submit", "--project", str(project), "--repair-id", repair_id,
        "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--command-id", "replay-repair-submit", "--json",
    ]
    first = run_cli(*submit_args)
    replay = run_cli(*submit_args)
    assert first.returncode == replay.returncode == 0
    assert json_stdout(first) == json_stdout(replay)
    assert _event_count(project, "replay-repair-submit") == 1
    changed_submit = run_cli(
        "repair-submit", "--project", str(project), "--repair-id", repair_id,
        "--artifact-id", brief_ids[0], "--command-id", "replay-repair-submit", "--json",
    )
    assert changed_submit.returncode == 5


def test_completed_stage_replays_same_output_under_new_command_and_conflicts_on_changed_hashes(tmp_path):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    output_root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(output_root)
    first = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-first", "--json",
    )
    assert first.returncode == 0, first.stderr
    artifact_ids = set(json_stdout(first)["artifacts"])

    _write_writer_outputs(output_root)
    same = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-same", "--json",
    )
    assert same.returncode == 0, same.stderr
    assert set(json_stdout(same)["artifacts"]) == artifact_ids
    assert _event_count(project, "complete-same") == 0

    _write_writer_outputs(output_root, "# 不同剧本\n")
    changed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-different", "--json",
    )
    assert changed.returncode == 5
    assert json_stdout(changed)["error_code"] == "CONFLICT"
    assert _event_count(project, "complete-different") == 0


def test_completed_stage_original_command_replay_binds_current_output_hashes(tmp_path):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    output_root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(output_root)
    first = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-original", "--json",
    )
    assert first.returncode == 0, first.stderr
    original_event_count = _event_count(project, "complete-original")

    _write_writer_outputs(output_root)
    identical = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-original", "--json",
    )
    assert identical.returncode == 0, identical.stderr
    assert _event_count(project, "complete-original") == original_event_count

    _write_writer_outputs(output_root, "# 已改变的剧本\n")
    changed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(output_root), "--command-id", "complete-original", "--json",
    )
    assert changed.returncode == 5
    assert json_stdout(changed)["error_code"] == "CONFLICT"
    assert _event_count(project, "complete-original") == original_event_count


def test_prepare_packet_and_run_recover_atomically_without_duplicates(tmp_path, monkeypatch):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    _approve_args = [
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "atomic-brief", "--json",
    ]
    created = run_cli(*_approve_args)
    brief_ids = json_stdout(created)["artifact_ids"]
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "atomic-pass", "--json",
    )
    assert passed.returncode == 0

    store = ProjectStore(project)
    original = store._write_projections
    calls = 0

    def fail_once(snapshot):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("projection interruption")
        return original(snapshot)

    monkeypatch.setattr(store, "_write_projections", fail_once)
    with pytest.raises(OSError, match="projection interruption"):
        prepare_stage(store, "writer", "episode", "ep001", "atomic-prepare", "user")

    recovered = prepare_stage(ProjectStore(project), "writer", "episode", "ep001", "atomic-prepare", "user")
    run_id = recovered.data["run_id"]
    assert _event_count(project, "atomic-prepare") == 1
    assert list((project / "task_packets" / run_id).glob("task.json")) == [
        project / "task_packets" / run_id / "task.json"
    ]
    assert len(ProjectStore(project).snapshot()["agent_runs"]) == 1
    assert not list((project / "staging" / ".transactions").glob("*.json"))
    registry = json.loads((project / "registry" / "agent_runs.json").read_text(encoding="utf-8"))
    assert set(registry) == {run_id}


def test_prepare_recovers_after_packet_publish_before_event_log_publish(tmp_path, monkeypatch):
    import ai_manga_workflow.kernel.store as store_module
    import ai_manga_workflow.services.stages as stages_module

    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "publish-gap-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "publish-gap-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr

    store = ProjectStore(project)
    original_replace = store_module.os.replace
    failed = False
    timestamps = iter(("2026-07-23T00:00:00+00:00", "2026-07-23T00:00:01+00:00"))

    def fail_between_file_and_event(source, destination):
        nonlocal failed
        source_path, destination_path = Path(source), Path(destination)
        if (
            not failed
            and destination_path == store.event_path
            and source_path.name.startswith(".workflow.")
        ):
            failed = True
            raise OSError("event publication interruption")
        return original_replace(source, destination)

    monkeypatch.setattr(store_module.os, "replace", fail_between_file_and_event)
    monkeypatch.setattr(stages_module, "utc_now", lambda: next(timestamps))
    with pytest.raises(OSError, match="event publication interruption"):
        prepare_stage(store, "writer", "episode", "ep001", "publish-gap-prepare", "user")

    run_id = next((project / "task_packets").iterdir()).name
    packet_path = project / "task_packets" / run_id / "task.json"
    original_packet = packet_path.read_bytes()
    assert _event_count(project, "publish-gap-prepare") == 0
    assert list((project / "staging" / ".transactions").glob("*.json"))

    recovered = prepare_stage(
        ProjectStore(project), "writer", "episode", "ep001", "publish-gap-prepare", "user"
    )
    assert recovered.data["run_id"] == run_id
    assert packet_path.read_bytes() == original_packet
    assert _event_count(project, "publish-gap-prepare") == 1
    assert set(ProjectStore(project).snapshot()["agent_runs"]) == {run_id}
    assert not list((project / "staging" / ".transactions").glob("*.json"))
    assert not list((project / "staging" / "task-packets").rglob("task.json"))


def test_script_review_prepare_requires_current_script_and_data(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "missing-script-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "missing-script-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr

    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "script_review",
        "--scope", "episode", "--scope-id", "ep001",
        "--command-id", "missing-script-prepare", "--json",
    )
    assert prepared.returncode == 4
    assert json_stdout(prepared)["error_code"] == "ARTIFACT_MISSING"
    assert _event_count(project, "missing-script-prepare") == 0
    assert not list((project / "task_packets").glob("run-*/task.json"))


def test_project_and_episode_brief_projections_and_stage_scope_restrictions(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    project_created = run_cli(
        "brief-create", "--project", str(project), "--scope", "project", "--scope-id", "p",
        "--markdown", str(md), "--data", str(data), "--command-id", "project-brief", "--json",
    )
    assert project_created.returncode == 0, project_created.stderr
    project_ids = json_stdout(project_created)["artifact_ids"]
    project_pass = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "project",
        "--scope-id", "p", "--artifact-id", project_ids[0], "--artifact-id", project_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "project-pass", "--json",
    )
    assert project_pass.returncode == 0, project_pass.stderr
    snapshot = ProjectStore(project).snapshot()
    assert snapshot["project"]["target_audience"] == "悬疑短剧观众"
    assert snapshot["project"]["genre"] == "悬疑"
    assert snapshot["project"]["visual_style"] == "黑白漫画"

    episode_created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "episode-brief-projection", "--json",
    )
    episode_ids = json_stdout(episode_created)["artifact_ids"]
    episode_pass = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", episode_ids[0], "--artifact-id", episode_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "episode-pass-projection", "--json",
    )
    assert episode_pass.returncode == 0, episode_pass.stderr
    episode = ProjectStore(project).snapshot()["episodes"]["ep001"]
    assert episode["logline"] == "雨夜的清道夫接到一份危险委托。"
    assert episode["target_duration_seconds"] == 15
    assert episode["current_phase"] == "SCRIPT_DRAFT"

    for stage in ("writer", "script_review", "visual"):
        restricted = run_cli(
            "stage-prepare", "--project", str(project), "--stage", stage, "--scope", "project",
            "--scope-id", "p", "--command-id", f"project-{stage}", "--json",
        )
        assert restricted.returncode == 2
        assert json_stdout(restricted)["error_code"] == "INVALID_INPUT"


def test_stage_packets_lock_only_role_specific_minimum_inputs(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    discussion = tmp_path / "unrelated-discussion.md"
    discussion.write_text("unrelated", encoding="utf-8")
    run_cli(
        "discussion-record", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--source", str(discussion),
        "--command-id", "minimum-unrelated", "--json",
    )
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "minimum-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "minimum-project-pass", "--json",
    )
    writer = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "minimum-writer", "--json",
    )
    writer_body = json_stdout(writer)
    writer_packet = json.loads(
        (project / writer_body["task_packet_path"]).read_text(encoding="utf-8")
    )
    snapshot = ProjectStore(project).snapshot()
    assert {
        snapshot["artifacts"][artifact_id]["artifact_type"]
        for artifact_id in brief_ids
    } == {"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"}
    assert set(writer_packet["allowed_input_paths"]) == {
        snapshot["artifacts"][artifact_id]["relative_path"] for artifact_id in brief_ids
    }
    assert all("discussion" not in path for path in writer_packet["allowed_input_paths"])

    writer_root = project / writer_body["allowed_output_root"]
    _write_writer_outputs(writer_root)
    written = run_cli(
        "stage-complete", "--project", str(project), "--run-id", writer_body["run_id"],
        "--result-root", str(writer_root), "--command-id", "minimum-writer-complete", "--json",
    )
    writer_artifacts = json_stdout(written)["artifacts"]
    review = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "script_review",
        "--scope", "episode", "--scope-id", "ep001", "--command-id", "minimum-review", "--json",
    )
    review_packet = json.loads(
        (project / json_stdout(review)["task_packet_path"]).read_text(encoding="utf-8")
    )
    assert set(review_packet["allowed_input_paths"]) == {
        artifact["relative_path"] for artifact in writer_artifacts.values()
        if artifact["artifact_type"] in {"SCRIPT", "SCRIPT_DATA"}
    }

    review_body = json_stdout(review)
    review_root = project / review_body["allowed_output_root"]
    review_root.mkdir(parents=True, exist_ok=True)
    (review_root / "script_review.md").write_text("# review\n", encoding="utf-8")
    (review_root / "verified_script.md").write_text("# verified\n", encoding="utf-8")
    (review_root / "verified_script.json").write_text("{}\n", encoding="utf-8")
    reviewed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", review_body["run_id"],
        "--result-root", str(review_root), "--command-id", "minimum-review-complete", "--json",
    )
    reviewed_artifacts = json_stdout(reviewed)["artifacts"]
    script_id = next(
        artifact_id for artifact_id, artifact in reviewed_artifacts.items()
        if artifact["artifact_type"] == "SCRIPT"
    )
    review_id = next(
        artifact_id for artifact_id, artifact in reviewed_artifacts.items()
        if artifact["artifact_type"] == "SCRIPT_REVIEW"
    )
    run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "minimum-script-pass", "--json",
    )
    visual = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "visual", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "minimum-visual", "--json",
    )
    visual_packet = json.loads(
        (project / json_stdout(visual)["task_packet_path"]).read_text(encoding="utf-8")
    )
    assert set(visual_packet["allowed_input_paths"]) == {
        artifact["relative_path"] for artifact in reviewed_artifacts.values()
        if artifact["artifact_type"] in {"SCRIPT", "SCRIPT_DATA"}
    }


def test_visual_catalog_registers_nested_assets_and_preserves_attempt_evidence(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "visual-script-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "visual", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "visual-prepare", "--json",
    )
    body = json_stdout(prepared)
    root = project / body["allowed_output_root"]
    (root / "characters" / "a").mkdir(parents=True)
    (root / "locations" / "b").mkdir(parents=True)
    (root / "attempts").mkdir(parents=True)
    (root / "characters" / "a" / "reference.png").write_bytes(b"character")
    (root / "locations" / "b" / "reference.png").write_bytes(b"location")
    attempt = root / "attempts" / "unused.png"
    attempt.write_bytes(b"unused attempt")
    (root / "visual_catalog.json").write_text(
        json.dumps({"assets": [
                {"asset_id": "char-a", "asset_type": "character", "reference_name": "char-a-reference", "canonical_file": "characters/a/reference.png", "fixed_traits": ["a"], "variable_traits": [], "forbidden_drift": ["x"], "applicable_segments": ["seg-001"]},
            {"asset_id": "loc-b", "asset_type": "location", "canonical_file": "locations/b/reference.png", "fixed_traits": ["b"], "variable_traits": [], "forbidden_drift": ["x"], "applicable_segments": ["seg-001"]},
        ]}),
        encoding="utf-8",
    )
    completed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "visual-complete", "--json",
    )
    assert completed.returncode == 0, completed.stderr
    artifacts = json_stdout(completed)["artifacts"].values()
    assets = [artifact for artifact in artifacts if artifact["artifact_type"] == "VISUAL_ASSET"]
    assert len(assets) == 2
    destinations = {artifact["relative_path"] for artifact in assets}
    assert len(destinations) == 2
    assert any("characters/a/reference.v" in path for path in destinations)
    assert any("locations/b/reference.v" in path for path in destinations)
    assert attempt.is_file()
    assert not any("attempts/unused" in artifact["relative_path"] for artifact in artifacts)
    run_record = ProjectStore(project).snapshot()["agent_runs"][body["run_id"]]
    assert run_record["attempt_file_hashes"] == {
        "attempts/unused.png": file_sha256(attempt)
    }
    assert ProjectStore(project).validate().errors == ()
    replayed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "visual-complete", "--json",
    )
    assert replayed.returncode == 0, replayed.stderr
    assert set(json_stdout(replayed)["artifacts"]) == {
        artifact["artifact_id"] for artifact in artifacts
    }
    attempt.write_bytes(b"tampered attempt")
    report = ProjectStore(project).validate()
    assert any(
        issue.error_code == "ARTIFACT_HASH_MISMATCH"
        and issue.path.endswith("/attempts/unused.png")
        for issue in report.errors
    )


def test_visual_revision_reuses_unchanged_logical_asset_exact_identity(
    approved_visual_project,
):
    root = approved_visual_project.root
    before = ProjectStore(root).snapshot()
    old_assets = {
        artifact["media_metadata"]["asset_id"]: artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
    }
    catalog = next(
        artifact
        for artifact in before["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_CATALOG"
        and artifact["status"] == "VALIDATED"
    )
    catalog_data = json.loads(
        (root / catalog["relative_path"]).read_text(encoding="utf-8")
    )
    prepared = prepare_stage(
        ProjectStore(root), "visual", "episode", "ep001",
        "visual-logical-reuse", "test",
    )
    output = root / prepared.data["allowed_output_root"]
    (output / "assets").mkdir(parents=True)
    source_entries = []
    for item in catalog_data["assets"]:
        relative = f"assets/{item['asset_id']}.png"
        source = output / relative
        if item["asset_id"] == "hero":
            Image.new("RGB", (8, 8), "magenta").save(source)
        else:
            source.write_bytes(
                (root / item["canonical_file"]).read_bytes()
            )
        source_entries.append(
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key
                    not in {
                        "artifact_id",
                        "sha256",
                        "source_file",
                    }
                },
                "canonical_file": relative,
            }
        )
    (output / "visual_catalog.json").write_text(
        json.dumps({"assets": source_entries}, ensure_ascii=False),
        encoding="utf-8",
    )

    complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "visual-logical-reuse-complete", "test",
    )

    after = ProjectStore(root).snapshot()
    assert after["artifacts"][old_assets["street"]["artifact_id"]][
        "status"
    ] == "VALIDATED"
    assert after["artifacts"][old_assets["hero"]["artifact_id"]][
        "status"
    ] == "SUPERSEDED"
    current_street = next(
        artifact
        for artifact in after["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_ASSET"
        and artifact["status"] == "VALIDATED"
        and artifact["media_metadata"]["asset_id"] == "street"
    )
    assert current_street["artifact_id"] == old_assets["street"]["artifact_id"]
    assert current_street["sha256"] == old_assets["street"]["sha256"]


@pytest.mark.parametrize(
    ("catalog_asset", "expected_code"),
    [
        ("missing/reference.png", "ARTIFACT_MISSING"),
        ("assets/*.png", "INVALID_INPUT"),
        ("../outside.png", "INVALID_INPUT"),
    ],
)
def test_visual_catalog_rejects_missing_glob_and_escape_paths(tmp_path, catalog_asset, expected_code):
    project, review_id = project_with_script_review_artifact(tmp_path)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "catalog-pass", "--json",
    )
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "visual", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "catalog-prepare", "--json",
    )
    body = json_stdout(prepared)
    root = project / body["allowed_output_root"]
    root.mkdir(parents=True, exist_ok=True)
    (root / "visual_catalog.json").write_text(
            json.dumps({"assets": [{"asset_id": "bad", "asset_type": "character", "reference_name": "bad-reference", "canonical_file": catalog_asset, "fixed_traits": [], "variable_traits": [], "forbidden_drift": [], "applicable_segments": []}]}), encoding="utf-8"
    )
    result = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "catalog-complete", "--json",
    )
    assert result.returncode == (2 if expected_code == "INVALID_INPUT" else 4)
    assert json_stdout(result)["error_code"] == expected_code
    assert not list((project / "episodes" / "ep001" / "03_visual_assets").glob("visual_catalog.v*.json"))


def test_writer_missing_and_extra_outputs_leave_no_formal_files(tmp_path):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    root.mkdir(parents=True, exist_ok=True)
    (root / "episode_script.md").write_text("# 剧本\n", encoding="utf-8")
    missing = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(root), "--command-id", "writer-missing", "--json",
    )
    assert missing.returncode == 4
    assert json_stdout(missing)["error_code"] == "ARTIFACT_MISSING"
    (root / "script.json").write_text("{}\n", encoding="utf-8")
    (root / "extra.txt").write_text("extra", encoding="utf-8")
    extra = run_cli(
        "stage-complete", "--project", str(project), "--run-id", run_id,
        "--result-root", str(root), "--command-id", "writer-extra", "--json",
    )
    assert extra.returncode == 5
    assert json_stdout(extra)["error_code"] == "OUTPUT_SCOPE_VIOLATION"
    assert not list((project / "episodes" / "ep001" / "01_script").glob("episode_script.v*.md"))


def test_stale_approved_bytes_block_prepare_before_packet_creation(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "stale-brief", "--json",
    )
    ids = json_stdout(created)["artifact_ids"]
    run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", ids[0], "--artifact-id", ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "stale-pass", "--json",
    )
    mutate_registered_brief(project)
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "stale-prepare", "--json",
    )
    assert prepared.returncode == 3
    assert json_stdout(prepared)["error_code"] == "APPROVAL_STALE"
    assert _event_count(project, "stale-prepare") == 0
    assert not list((project / "task_packets").glob("run-*/task.json"))


def test_complete_rejects_stored_output_root_that_escapes_project(tmp_path):
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    outside = project.parent / "outside-run"
    outside.mkdir()
    _write_writer_outputs(outside)
    packet_relative = "task_packets/forged/task.json"
    packet_source = project / "staging" / "forged-task.json"
    packet = {
        "run_id": "forged", "stage": "writer", "role": "episode_writer",
        "scope": {"type": "episode", "id": "ep001"}, "allowed_input_paths": [],
        "allowed_output_root": "../outside-run", "locked_input_hashes": {},
        "locked_input_artifact_ids": {},
        "required_outputs": ["episode_script.md", "script.json"], "required_tool": None,
        "created_at": utc_now(),
    }
    packet_source.write_text(json.dumps(packet, sort_keys=True), encoding="utf-8")
    run = record_to_dict(AgentRunRecord(
        "forged", "episode_writer", "writer", packet_relative, (), "../outside-run", {},
        ("episode_script.md", "script.json"), packet["created_at"], None, "PREPARED", (),
        None, "Local evidence",
    ))
    run["scope"] = packet["scope"]
    run["locked_input_artifact_ids"] = {}
    run["packet_sha256"] = file_sha256(packet_source)
    store.commit(
        "forged-run", "test",
        (EventDraft("AGENT_RUN_RECORDED", "agent_run", "forged", {"agent_run": run}),),
        (PreparedFile(packet_source, packet_relative),),
    )
    result = run_cli(
        "stage-complete", "--project", str(project), "--run-id", "forged",
        "--result-root", str(outside), "--command-id", "forged-complete", "--json",
    )
    assert result.returncode == 5
    assert json_stdout(result)["error_code"] == "OUTPUT_SCOPE_VIOLATION"


def test_complete_rejects_stored_locked_input_that_escapes_project(tmp_path):
    project = initialized_episode(tmp_path)
    store = ProjectStore(project)
    outside_input = project.parent / "outside-input.txt"
    outside_input.write_text("outside", encoding="utf-8")
    output_root = project / "staging" / "agent-runs" / "forged-input"
    _write_writer_outputs(output_root)
    packet_relative = "task_packets/forged-input/task.json"
    packet_source = project / "staging" / "forged-input-task.json"
    locked = {"../outside-input.txt": file_sha256(outside_input)}
    packet = {
        "run_id": "forged-input", "stage": "writer", "role": "episode_writer",
        "scope": {"type": "episode", "id": "ep001"},
        "allowed_input_paths": ["../outside-input.txt"],
        "allowed_output_root": "staging/agent-runs/forged-input",
        "locked_input_hashes": locked,
        "required_outputs": ["episode_script.md", "script.json"], "required_tool": None,
        "created_at": utc_now(),
    }
    packet_source.write_text(json.dumps(packet, sort_keys=True), encoding="utf-8")
    run = record_to_dict(AgentRunRecord(
        "forged-input", "episode_writer", "writer", packet_relative,
        ("../outside-input.txt",), "staging/agent-runs/forged-input", locked,
        ("episode_script.md", "script.json"), packet["created_at"], None, "PREPARED", (),
        None, "Local evidence",
    ))
    run["scope"] = packet["scope"]
    run["packet_sha256"] = file_sha256(packet_source)
    store.commit(
        "forged-input-run", "test",
        (EventDraft("AGENT_RUN_RECORDED", "agent_run", "forged-input", {"agent_run": run}),),
        (PreparedFile(packet_source, packet_relative),),
    )
    result = run_cli(
        "stage-complete", "--project", str(project), "--run-id", "forged-input",
        "--result-root", str(output_root), "--command-id", "forged-input-complete", "--json",
    )
    assert result.returncode == 5
    assert json_stdout(result)["error_code"] == "TASK_PACKET_STALE"
    assert not list((project / "episodes" / "ep001" / "01_script").glob("episode_script.v*.md"))


def test_open_and_in_progress_repairs_block_unrelated_submitted_repair_verification(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    store = ProjectStore(project)
    script_id = next(
        artifact_id for artifact_id, artifact in store.snapshot()["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    minor = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "MINOR_FIX", "--note", "修复", "--command-id", "linked-minor", "--json",
    )
    approval_id = json_stdout(minor)["approval_id"]
    linked = next(
        repair for repair in store.snapshot()["repairs"].values()
        if repair["source_approval_id"] == approval_id
    )
    store.commit(
        "linked-progress", "test",
        (EventDraft("REPAIR_UPDATED", "repair", linked["repair_id"], {
            "repair_id": linked["repair_id"], "status": "IN_PROGRESS", "updated_at": utc_now(),
        }),),
    )
    submitted = run_cli(
        "repair-submit", "--project", str(project), "--repair-id", linked["repair_id"],
        "--artifact-id", script_id, "--artifact-id", review_id,
        "--command-id", "linked-submit", "--json",
    )
    assert submitted.returncode == 0
    unrelated = run_cli(
        "repair-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--severity", "MINOR", "--problem", "无关阻塞", "--required-change", "处理",
        "--command-id", "unrelated-open", "--json",
    )
    unrelated_id = json_stdout(unrelated)["repair_id"]
    blocked = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "linked done", "--command-id", "blocked-pass", "--json",
    )
    assert blocked.returncode == 3
    snapshot = store.snapshot()
    assert snapshot["repairs"][linked["repair_id"]]["status"] == "SUBMITTED"
    assert snapshot["repairs"][unrelated_id]["status"] == "OPEN"
    store.commit(
        "cancel-unrelated", "test",
        (EventDraft("REPAIR_UPDATED", "repair", unrelated_id, {
            "repair_id": unrelated_id, "status": "CANCELLED", "updated_at": utc_now(),
        }),),
    )
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "linked done", "--command-id", "linked-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr
    snapshot = store.snapshot()
    assert snapshot["repairs"][linked["repair_id"]]["status"] == "VERIFIED"
    assert snapshot["repairs"][linked["repair_id"]]["source_approval_id"] == approval_id
    assert snapshot["repairs"][unrelated_id]["status"] == "CANCELLED"


def test_submitted_repair_requires_pass_at_its_source_gate(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    store = ProjectStore(project)
    snapshot = store.snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    brief_ids = [
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] in {"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"}
        and artifact["status"] == "VALIDATED"
    ]
    minor = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "MINOR_FIX", "--note", "修复剧本",
        "--command-id", "cross-gate-minor", "--json",
    )
    source_approval_id = json_stdout(minor)["approval_id"]
    repair = next(
        item for item in store.snapshot()["repairs"].values()
        if item["source_approval_id"] == source_approval_id
    )
    submitted = run_cli(
        "repair-submit", "--project", str(project), "--repair-id", repair["repair_id"],
        "--artifact-id", script_id, "--artifact-id", review_id,
        "--command-id", "cross-gate-submit", "--json",
    )
    assert submitted.returncode == 0, submitted.stderr

    wrong_gate = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001",
        *sum((["--artifact-id", artifact_id] for artifact_id in [*brief_ids, script_id, review_id]), []),
        "--decision", "PASS", "--note", "不能验证剧本修复",
        "--command-id", "cross-gate-pass", "--json",
    )
    assert wrong_gate.returncode == 3
    assert json_stdout(wrong_gate)["error_code"] == "OPEN_BLOCKING_REPAIR"
    assert store.snapshot()["repairs"][repair["repair_id"]]["status"] == "SUBMITTED"


def test_source_less_repair_can_complete_through_public_gate_workflow(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "manual-repair-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    repair_created = run_cli(
        "repair-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--severity", "MINOR", "--problem", "人工发现 brief 问题",
        "--required-change", "复核 brief", "--command-id", "manual-repair-create", "--json",
    )
    repair_id = json_stdout(repair_created)["repair_id"]
    submitted = run_cli(
        "repair-submit", "--project", str(project), "--repair-id", repair_id,
        "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--command-id", "manual-repair-submit", "--json",
    )
    assert submitted.returncode == 0, submitted.stderr

    passed = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "人工修复已验证",
        "--command-id", "manual-repair-pass", "--json",
    )
    assert passed.returncode == 0, passed.stderr
    assert ProjectStore(project).snapshot()["repairs"][repair_id]["status"] == "VERIFIED"


def _register_artifact(
    project: Path,
    *,
    artifact_id: str,
    artifact_type: str,
    relative_path: str,
    content: str,
    input_hashes: tuple[str, ...] = (),
    input_ids: tuple[str, ...] = (),
    owner_type: str = "episode",
    owner_id: str = "ep001",
) -> dict:
    from ai_manga_workflow.kernel.models import ArtifactRecord

    store = ProjectStore(project)
    source = project / "staging" / f"{artifact_id}.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(content, encoding="utf-8")
    artifact = record_to_dict(ArtifactRecord(
        artifact_id, artifact_type, owner_type, owner_id, 1, relative_path,
        file_sha256(source), source.stat().st_size, {}, None, input_hashes,
        "VALIDATED", utc_now(), input_ids,
    ))
    store.commit(
        f"register-{artifact_id}", "test",
        (EventDraft("ARTIFACT_REGISTERED", "artifact", artifact_id, {"artifact": artifact}),),
        (PreparedFile(source, relative_path),),
    )
    return artifact


@pytest.mark.parametrize(
    ("scope_type", "scope_id", "artifact_prefix", "relative_root"),
    [
        ("project", "p", "EPISODE", "reports"),
        ("episode", "ep001", "PROJECT", "episodes/ep001/00_brief"),
    ],
)
def test_project_gate_rejects_brief_types_that_do_not_match_scope(
    tmp_path, scope_type, scope_id, artifact_prefix, relative_root
):
    project = initialized_episode(tmp_path)
    markdown = _register_artifact(
        project,
        artifact_id=f"wrong-{scope_type}-brief",
        artifact_type=f"{artifact_prefix}_BRIEF",
        relative_path=f"{relative_root}/wrong_brief.v01.md",
        content="# wrong",
        owner_type=scope_type,
        owner_id=scope_id,
    )
    data = _register_artifact(
        project,
        artifact_id=f"wrong-{scope_type}-brief-data",
        artifact_type=f"{artifact_prefix}_BRIEF_DATA",
        relative_path=f"{relative_root}/wrong_brief.v01.json",
        content="{}",
        owner_type=scope_type,
        owner_id=scope_id,
    )
    result = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE",
        "--scope", scope_type, "--scope-id", scope_id,
        "--artifact-id", markdown["artifact_id"], "--artifact-id", data["artifact_id"],
        "--decision", "PASS", "--note", "wrong types",
        "--command-id", f"wrong-{scope_type}-gate", "--json",
    )
    assert result.returncode == 3
    assert json_stdout(result)["error_code"] == "GATE_NOT_PASSED"


def _record_synthetic_pass(
    project: Path,
    approval_id: str,
    gate: str,
    hashes: list[str],
    artifact_ids: list[str] | None = None,
) -> None:
    from ai_manga_workflow.kernel.models import ApprovalRecord

    approval = record_to_dict(ApprovalRecord(
        approval_id, gate, "episode", "ep001", "PASS", tuple(hashes), "test",
        "synthetic current approval", "APPROVED", utc_now(), None,
        tuple(artifact_ids or ()),
    ))
    ProjectStore(project).commit(
        f"record-{approval_id}", "test",
        (EventDraft("APPROVAL_RECORDED", "approval", approval_id, {"approval": approval}),),
    )


def test_brief_script_and_visual_replacement_stale_only_dependents_and_bound_approvals(tmp_path):
    brief_case = tmp_path / "brief-case"
    project = initialized_episode(brief_case)
    md, data = write_approved_brief_sources(brief_case)
    first_brief = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "brief-v1", "--json",
    )
    first_ids = json_stdout(first_brief)["artifact_ids"]
    passed = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", first_ids[0], "--artifact-id", first_ids[1],
        "--decision", "PASS", "--note", "ok", "--command-id", "brief-v1-pass", "--json",
    )
    brief_approval_id = json_stdout(passed)["approval_id"]
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "brief-dependent-prepare", "--json",
    )
    prepared_body = json_stdout(prepared)
    writer_root = project / prepared_body["allowed_output_root"]
    _write_writer_outputs(writer_root)
    writer = run_cli(
        "stage-complete", "--project", str(project), "--run-id", prepared_body["run_id"],
        "--result-root", str(writer_root), "--command-id", "brief-dependent-complete", "--json",
    )
    dependent_ids = list(json_stdout(writer)["artifacts"])
    unrelated = _register_artifact(
        project, artifact_id="unrelated-brief", artifact_type="ROUGH_CUT",
        relative_path="episodes/ep001/07_edit/unrelated.v01.txt", content="unrelated",
    )
    _record_synthetic_pass(project, "unrelated-brief-pass", "ROUGH_CUT_GATE", [unrelated["sha256"]])
    md.write_text("# 第二版\n", encoding="utf-8")
    second_brief = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "brief-v2", "--json",
    )
    assert second_brief.returncode == 0, second_brief.stderr
    snapshot = ProjectStore(project).snapshot()
    assert all(snapshot["artifacts"][artifact_id]["status"] == "SUPERSEDED" for artifact_id in first_ids)
    assert all(snapshot["artifacts"][artifact_id]["status"] == "STALE" for artifact_id in dependent_ids)
    assert snapshot["approvals"][brief_approval_id]["status"] == "STALE"
    assert snapshot["artifacts"]["unrelated-brief"]["status"] == "VALIDATED"
    assert snapshot["approvals"]["unrelated-brief-pass"]["status"] == "APPROVED"
    assert _approval_stale_ids(project, "brief-v2") == {brief_approval_id}

    script_case = tmp_path / "script-case"
    project, review_id = project_with_script_review_artifact(script_case)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    script_pass = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "script-v1-pass", "--json",
    )
    script_approval_id = json_stdout(script_pass)["approval_id"]
    visual_dependent = _register_artifact(
        project, artifact_id="script-dependent", artifact_type="VISUAL_CATALOG",
        relative_path="episodes/ep001/03_visual_assets/dependent.v01.json",
        content="{}", input_hashes=(snapshot["artifacts"][script_id]["sha256"],),
    )
    unrelated = _register_artifact(
        project, artifact_id="unrelated-script", artifact_type="ROUGH_CUT",
        relative_path="episodes/ep001/07_edit/unrelated.v01.txt", content="unrelated",
    )
    _record_synthetic_pass(project, "unrelated-script-pass", "ROUGH_CUT_GATE", [unrelated["sha256"]])
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer", "--scope", "episode",
        "--scope-id", "ep001", "--command-id", "script-v2-prepare", "--json",
    )
    body = json_stdout(prepared)
    writer_root = project / body["allowed_output_root"]
    _write_writer_outputs(writer_root, "# 新剧本\n")
    replaced = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(writer_root), "--command-id", "script-v2-complete", "--json",
    )
    assert replaced.returncode == 0, replaced.stderr
    snapshot = ProjectStore(project).snapshot()
    assert snapshot["artifacts"][script_id]["status"] == "SUPERSEDED"
    assert snapshot["artifacts"][visual_dependent["artifact_id"]]["status"] == "STALE"
    assert snapshot["approvals"][script_approval_id]["status"] == "STALE"
    assert snapshot["artifacts"]["unrelated-script"]["status"] == "VALIDATED"
    assert snapshot["approvals"]["unrelated-script-pass"]["status"] == "APPROVED"
    assert _approval_stale_ids(project, "script-v2-complete") == {script_approval_id}

    visual_case = tmp_path / "visual-case"
    project, review_id = project_with_script_review_artifact(visual_case)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "visual-prerequisite", "--json",
    )

    def complete_visual(command_suffix: str, content: bytes):
        prepared = run_cli(
            "stage-prepare", "--project", str(project), "--stage", "visual", "--scope", "episode",
            "--scope-id", "ep001", "--command-id", f"visual-{command_suffix}-prepare", "--json",
        )
        body = json_stdout(prepared)
        root = project / body["allowed_output_root"]
        (root / "characters").mkdir(parents=True)
        (root / "characters" / "hero.png").write_bytes(content)
        (root / "visual_catalog.json").write_text(
                json.dumps({"assets": [{"asset_id": "hero", "asset_type": "character", "reference_name": "hero-reference", "canonical_file": "characters/hero.png", "fixed_traits": [], "variable_traits": [], "forbidden_drift": [], "applicable_segments": []}]}), encoding="utf-8"
        )
        result = run_cli(
            "stage-complete", "--project", str(project), "--run-id", body["run_id"],
            "--result-root", str(root), "--command-id", f"visual-{command_suffix}-complete", "--json",
        )
        assert result.returncode == 0, result.stderr
        return json_stdout(result)["artifacts"]

    visual_v1 = complete_visual("v1", b"v1")
    visual_ids = list(visual_v1)
    visual_pass = run_cli(
        "approve", "--project", str(project), "--gate", "VISUAL_GATE", "--scope", "episode",
        "--scope-id", "ep001", *sum((["--artifact-id", artifact_id] for artifact_id in visual_ids), []),
        "--decision", "PASS", "--note", "ok", "--command-id", "visual-v1-pass", "--json",
    )
    visual_approval_id = json_stdout(visual_pass)["approval_id"]
    downstream = _register_artifact(
        project, artifact_id="visual-dependent", artifact_type="SEGMENT_PLAN",
        relative_path="episodes/ep001/02_segments/dependent.v01.json", content="{}",
        input_hashes=tuple(artifact["sha256"] for artifact in visual_v1.values()),
    )
    unrelated = _register_artifact(
        project, artifact_id="unrelated-visual", artifact_type="ROUGH_CUT",
        relative_path="episodes/ep001/07_edit/unrelated.v01.txt", content="unrelated",
    )
    _record_synthetic_pass(project, "unrelated-visual-pass", "ROUGH_CUT_GATE", [unrelated["sha256"]])
    complete_visual("v2", b"v2")
    snapshot = ProjectStore(project).snapshot()
    assert all(snapshot["artifacts"][artifact_id]["status"] == "SUPERSEDED" for artifact_id in visual_ids)
    assert snapshot["artifacts"][downstream["artifact_id"]]["status"] == "STALE"
    assert snapshot["approvals"][visual_approval_id]["status"] == "STALE"
    assert snapshot["artifacts"]["unrelated-visual"]["status"] == "VALIDATED"
    assert snapshot["approvals"]["unrelated-visual-pass"]["status"] == "APPROVED"
    assert _approval_stale_ids(project, "visual-v2-complete") == {visual_approval_id}


def test_replacement_does_not_stale_unrelated_same_hash_artifact_or_approval(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    first = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "same-hash-brief-v1", "--json",
    )
    first_ids = json_stdout(first)["artifact_ids"]
    brief_markdown = next(
        artifact for artifact in ProjectStore(project).snapshot()["artifacts"].values()
        if artifact["artifact_id"] in first_ids and artifact["artifact_type"] == "EPISODE_BRIEF"
    )
    unrelated = _register_artifact(
        project,
        artifact_id="same-hash-unrelated",
        artifact_type="ROUGH_CUT",
        relative_path="episodes/ep001/08_rough_cut/same_hash.v01.md",
        content=md.read_text(encoding="utf-8"),
    )
    assert unrelated["sha256"] == brief_markdown["sha256"]
    unrelated_dependent = _register_artifact(
        project,
        artifact_id="same-hash-unrelated-dependent",
        artifact_type="FINAL_VIDEO",
        relative_path="episodes/ep001/10_final/same_hash_dependent.v01.md",
        content="depends only on the unrelated sibling",
        input_hashes=(unrelated["sha256"],),
        input_ids=(unrelated["artifact_id"],),
    )
    _record_synthetic_pass(
        project,
        "same-hash-unrelated-pass",
        "FINAL_GATE",
        [unrelated_dependent["sha256"]],
        [unrelated_dependent["artifact_id"]],
    )
    brief_pass = run_cli(
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", first_ids[0], "--artifact-id", first_ids[1],
        "--decision", "PASS", "--note", "exact brief IDs",
        "--command-id", "same-hash-brief-pass", "--json",
    )
    assert brief_pass.returncode == 0, brief_pass.stderr
    unrelated_path = project / unrelated["relative_path"]
    original_unrelated_bytes = unrelated_path.read_bytes()
    unrelated_path.write_bytes(b"tampered unrelated sibling")
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer",
        "--scope", "episode", "--scope-id", "ep001",
        "--command-id", "same-hash-writer-prepare", "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    unrelated_path.write_bytes(original_unrelated_bytes)

    md.write_text("# 第二版\n", encoding="utf-8")
    replaced = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "same-hash-brief-v2", "--json",
    )
    assert replaced.returncode == 0, replaced.stderr
    snapshot = ProjectStore(project).snapshot()
    assert snapshot["artifacts"]["same-hash-unrelated"]["status"] == "VALIDATED"
    assert snapshot["artifacts"]["same-hash-unrelated-dependent"]["status"] == "VALIDATED"
    assert snapshot["approvals"]["same-hash-unrelated-pass"]["status"] == "APPROVED"
    assert "same-hash-unrelated-pass" not in _approval_stale_ids(
        project, "same-hash-brief-v2"
    )


def test_file_event_and_stage_replays_rebuild_failed_projections(tmp_path, monkeypatch):
    discussion_case = tmp_path / "discussion"
    project = initialized_episode(discussion_case)
    source = discussion_case / "discussion.md"
    source.write_text("讨论事实", encoding="utf-8")
    store = ProjectStore(project)
    original = store._write_projections
    failed = False

    def fail_discussion_projection(snapshot):
        nonlocal failed
        if not failed:
            failed = True
            raise OSError("discussion projection interruption")
        return original(snapshot)

    monkeypatch.setattr(store, "_write_projections", fail_discussion_projection)
    with pytest.raises(OSError, match="discussion projection interruption"):
        record_discussion(
            store, "episode", "ep001", source, "recover-discussion", "user"
        )
    assert _event_count(project, "recover-discussion") == 1
    assert list((project / "staging" / ".transactions").glob("*.json"))
    replayed = record_discussion(
        ProjectStore(project), "episode", "ep001", source, "recover-discussion", "user"
    )
    artifact_id = replayed.data["artifact_id"]
    registry = json.loads(
        (project / "registry" / "artifacts.json").read_text(encoding="utf-8")
    )
    assert artifact_id in registry
    assert not list((project / "staging" / ".transactions").glob("*.json"))

    approval_case = tmp_path / "approval"
    project = initialized_episode(approval_case)
    md, data = write_approved_brief_sources(approval_case)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "recover-approval-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    store = ProjectStore(project)
    original = store._write_projections
    failed = False

    def fail_approval_projection(snapshot):
        nonlocal failed
        if not failed:
            failed = True
            raise OSError("approval projection interruption")
        return original(snapshot)

    monkeypatch.setattr(store, "_write_projections", fail_approval_projection)
    with pytest.raises(OSError, match="approval projection interruption"):
        record_approval(
            store, "PROJECT_GATE", "episode", "ep001", "PASS",
            brief_ids, "ok", "recover-approval", "user",
        )
    assert _event_count(project, "recover-approval") == 3
    replayed = record_approval(
        ProjectStore(project), "PROJECT_GATE", "episode", "ep001", "PASS",
        brief_ids, "ok", "recover-approval", "user",
    )
    approval_registry = json.loads(
        (project / "registry" / "approvals.json").read_text(encoding="utf-8")
    )
    assert replayed.data["approval_id"] in approval_registry

    completion_case = tmp_path / "completion"
    project, run_id, packet = prepared_writer_stage(completion_case)
    output_root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(output_root)
    store = ProjectStore(project)
    original = store._write_projections
    failed = False

    def fail_completion_projection(snapshot):
        nonlocal failed
        if not failed:
            failed = True
            raise OSError("completion projection interruption")
        return original(snapshot)

    monkeypatch.setattr(store, "_write_projections", fail_completion_projection)
    with pytest.raises(OSError, match="completion projection interruption"):
        complete_stage(
            store, run_id, output_root, "recover-completion", "user"
        )
    assert _event_count(project, "recover-completion") == 4
    replayed = complete_stage(
        ProjectStore(project), run_id, output_root, "recover-completion", "user"
    )
    assert replayed.data["run_id"] == run_id
    run_registry = json.loads(
        (project / "registry" / "agent_runs.json").read_text(encoding="utf-8")
    )
    assert run_registry[run_id]["result_status"] == "COMPLETED"


def test_visual_rejects_undeclared_evidence_outside_attempts(tmp_path):
    project, review_id = project_with_script_review_artifact(tmp_path)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT" and artifact["status"] == "VALIDATED"
    )
    run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", script_id, "--artifact-id", review_id,
        "--decision", "PASS", "--note", "ok", "--command-id", "evidence-script-pass", "--json",
    )
    prepared = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "visual",
        "--scope", "episode", "--scope-id", "ep001",
        "--command-id", "evidence-visual-prepare", "--json",
    )
    body = json_stdout(prepared)
    root = project / body["allowed_output_root"]
    (root / "characters").mkdir(parents=True)
    (root / "characters" / "hero.png").write_bytes(b"hero")
    (root / "visual_catalog.json").write_text(
            json.dumps({"assets": [{"asset_id": "hero", "asset_type": "character", "reference_name": "hero-reference", "canonical_file": "characters/hero.png", "fixed_traits": [], "variable_traits": [], "forbidden_drift": [], "applicable_segments": []}]}),
        encoding="utf-8",
    )

    root_extra = root / "unused.png"
    root_extra.write_bytes(b"root evidence")
    rejected_root = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "evidence-root-complete", "--json",
    )
    assert rejected_root.returncode == 5
    assert json_stdout(rejected_root)["error_code"] == "OUTPUT_SCOPE_VIOLATION"
    root_extra.unlink()

    nested_extra = root / "scratch" / "unused.png"
    nested_extra.parent.mkdir()
    nested_extra.write_bytes(b"nested evidence")
    rejected_nested = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "evidence-nested-complete", "--json",
    )
    assert rejected_nested.returncode == 5
    assert json_stdout(rejected_nested)["error_code"] == "OUTPUT_SCOPE_VIOLATION"
    nested_extra.unlink()

    (root / "attempts").mkdir()
    (root / "attempts" / "unused.png").write_bytes(b"allowed evidence")
    completed = run_cli(
        "stage-complete", "--project", str(project), "--run-id", body["run_id"],
        "--result-root", str(root), "--command-id", "evidence-valid-complete", "--json",
    )
    assert completed.returncode == 0, completed.stderr


def _interrupt_event_publication_once(monkeypatch, store: ProjectStore, message: str) -> None:
    import ai_manga_workflow.kernel.store as store_module

    original_replace = store_module.os.replace
    failed = False

    def fail_once(source, destination):
        nonlocal failed
        source_path, destination_path = Path(source), Path(destination)
        if (
            not failed
            and destination_path == store.event_path
            and source_path.name.startswith(".workflow.")
        ):
            failed = True
            raise OSError(message)
        return original_replace(source, destination)

    monkeypatch.setattr(store_module.os, "replace", fail_once)


def _mutate_pending_intent(project: Path, command_id: str, mutate) -> None:
    path = ProjectStore(project)._intent_path(command_id)
    intent = json.loads(path.read_text(encoding="utf-8"))
    mutate(intent)
    path.write_text(
        json.dumps(intent, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def test_discussion_recovers_file_published_before_event(tmp_path, monkeypatch):
    project = initialized_episode(tmp_path)
    source = tmp_path / "publication-discussion.md"
    source.write_text("讨论", encoding="utf-8")
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "discussion publication gap")
    with pytest.raises(OSError, match="discussion publication gap"):
        record_discussion(
            store, "episode", "ep001", source, "publication-discussion", "user"
        )
    assert _event_count(project, "publication-discussion") == 0
    assert list((project / "staging" / ".transactions").glob("*.json"))

    recovered = record_discussion(
        ProjectStore(project), "episode", "ep001", source,
        "publication-discussion", "user",
    )
    assert _event_count(project, "publication-discussion") == 1
    assert (project / recovered.data["artifact"]["relative_path"]).is_file()
    assert not list((project / "staging" / ".transactions").glob("*.json"))


def test_discussion_recovery_rejects_extra_pending_draft(tmp_path, monkeypatch):
    project = initialized_episode(tmp_path)
    source = tmp_path / "tampered-publication-discussion.md"
    source.write_text("讨论", encoding="utf-8")
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "discussion publication gap")
    with pytest.raises(OSError, match="discussion publication gap"):
        record_discussion(
            store, "episode", "ep001", source, "tampered-publication-discussion", "user"
        )

    def add_draft(intent):
        intent["drafts"].append(
            record_to_dict(
                EventDraft(
                    "EPISODE_PHASE_SET",
                    "episode",
                    "ep001",
                    {"episode_id": "ep001", "current_phase": "SCRIPT_DRAFT"},
                )
            )
        )

    _mutate_pending_intent(project, "tampered-publication-discussion", add_draft)
    with pytest.raises(CommandFailure, match="intent"):
        record_discussion(
            ProjectStore(project), "episode", "ep001", source,
            "tampered-publication-discussion", "user",
        )
    assert _event_count(project, "tampered-publication-discussion") == 0


def test_discussion_recovery_rejects_changed_pending_file(tmp_path, monkeypatch):
    project = initialized_episode(tmp_path)
    source = tmp_path / "tampered-publication-file.md"
    source.write_text("讨论", encoding="utf-8")
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "discussion publication gap")
    with pytest.raises(OSError, match="discussion publication gap"):
        record_discussion(
            store, "episode", "ep001", source,
            "tampered-publication-file", "user",
        )

    _mutate_pending_intent(
        project,
        "tampered-publication-file",
        lambda intent: intent["files"][0].__setitem__("sha256", "0" * 64),
    )
    with pytest.raises(CommandFailure):
        record_discussion(
            ProjectStore(project), "episode", "ep001", source,
            "tampered-publication-file", "user",
        )
    assert _event_count(project, "tampered-publication-file") == 0


def test_brief_recovers_files_published_before_event(tmp_path, monkeypatch):
    from ai_manga_workflow.services.discussions import create_brief

    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "brief publication gap")
    with pytest.raises(OSError, match="brief publication gap"):
        create_brief(
            store, "episode", "ep001", md, data, "publication-brief", "user"
        )
    assert _event_count(project, "publication-brief") == 0

    recovered = create_brief(
        ProjectStore(project), "episode", "ep001", md, data,
        "publication-brief", "user",
    )
    assert _event_count(project, "publication-brief") == 2
    assert len(recovered.data["artifact_ids"]) == 2
    assert all(
        (project / artifact["relative_path"]).is_file()
        for artifact in recovered.data["artifacts"].values()
    )


def test_brief_recovery_rejects_extra_pending_draft(tmp_path, monkeypatch):
    from ai_manga_workflow.services.discussions import create_brief

    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "brief publication gap")
    with pytest.raises(OSError, match="brief publication gap"):
        create_brief(
            store, "episode", "ep001", md, data, "tampered-publication-brief", "user"
        )

    def add_draft(intent):
        intent["drafts"].append(
            record_to_dict(
                EventDraft(
                    "EPISODE_PHASE_SET",
                    "episode",
                    "ep001",
                    {"episode_id": "ep001", "current_phase": "SCRIPT_DRAFT"},
                )
            )
        )

    _mutate_pending_intent(project, "tampered-publication-brief", add_draft)
    with pytest.raises(CommandFailure, match="intent"):
        create_brief(
            ProjectStore(project), "episode", "ep001", md, data,
            "tampered-publication-brief", "user",
        )
    assert _event_count(project, "tampered-publication-brief") == 0


def test_stage_complete_recovers_files_published_before_event(tmp_path, monkeypatch):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(root)
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "completion publication gap")
    with pytest.raises(OSError, match="completion publication gap"):
        complete_stage(
            store, run_id, root, "publication-completion", "user"
        )
    assert _event_count(project, "publication-completion") == 0

    recovered = complete_stage(
        ProjectStore(project), run_id, root, "publication-completion", "user"
    )
    assert recovered.data["run_id"] == run_id
    assert _event_count(project, "publication-completion") == 4
    assert len(recovered.data["artifacts"]) == 2


def test_visual_completion_recovers_canonicalized_catalog_path_after_publication_gap(
    tmp_path, monkeypatch
):
    project, review_id = project_with_script_review_artifact(tmp_path)
    store = ProjectStore(project)
    snapshot = store.snapshot()
    script_id = next(
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT"
        and artifact["status"] == "VALIDATED"
    )
    record_approval(
        store,
        "SCRIPT_GATE",
        "episode",
        "ep001",
        "PASS",
        (script_id, review_id),
        "ok",
        "publication-visual-approval",
        "user",
    )
    prepared = prepare_stage(
        ProjectStore(project),
        "visual",
        "episode",
        "ep001",
        "publication-visual-prepare",
        "user",
    )
    run_id = prepared.data["run_id"]
    root = project / prepared.data["allowed_output_root"]
    (root / "assets").mkdir(parents=True)
    (root / "assets" / "reference.png").write_bytes(b"reference")
    (root / "visual_catalog.json").write_text(
        json.dumps({"assets": [{"asset_id": "reference", "asset_type": "prop", "canonical_file": "assets/reference.png", "fixed_traits": [], "variable_traits": [], "forbidden_drift": [], "applicable_segments": []}]}),
        encoding="utf-8",
    )
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "visual publication gap")
    with pytest.raises(OSError, match="visual publication gap"):
        complete_stage(
            store,
            run_id,
            root,
            "publication-visual-completion",
            "user",
        )
    assert _event_count(project, "publication-visual-completion") == 0

    recovered = complete_stage(
        ProjectStore(project),
        run_id,
        root,
        "publication-visual-completion",
        "user",
    )
    assert _event_count(project, "publication-visual-completion") == 4
    assert len(recovered.data["artifacts"]) == 2
    assert not list((project / "staging" / ".transactions").glob("*.json"))

    replayed = complete_stage(
        ProjectStore(project),
        run_id,
        root,
        "publication-visual-completion",
        "user",
    )
    assert replayed.data["artifacts"] == recovered.data["artifacts"]
    assert _event_count(project, "publication-visual-completion") == 4
    produced = [
        artifact
        for artifact in ProjectStore(project).snapshot()["artifacts"].values()
        if artifact.get("producer_run_id") == run_id
    ]
    assert len(produced) == 2
    catalog = next(
        artifact
        for artifact in produced
        if artifact["artifact_type"] == "VISUAL_CATALOG"
    )
    catalog_data = json.loads(
        (project / catalog["relative_path"]).read_text(encoding="utf-8")
    )
    entry = catalog_data["assets"][0]
    assert entry["source_file"] == "assets/reference.png"
    assert (project / entry["canonical_file"]).is_file()
    assert entry["artifact_id"] in {
        artifact["artifact_id"]
        for artifact in produced
        if artifact["artifact_type"] == "VISUAL_ASSET"
    }


def test_stage_completion_recovery_rejects_missing_expected_hashes(
    tmp_path, monkeypatch
):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(root)
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "completion publication gap")
    with pytest.raises(OSError, match="completion publication gap"):
        complete_stage(
            store, run_id, root, "tampered-completion-hashes", "user"
        )

    mutate_registered_brief(project)
    _mutate_pending_intent(
        project,
        "tampered-completion-hashes",
        lambda intent: intent.__setitem__("expected_hashes", {}),
    )
    with pytest.raises(CommandFailure, match="transaction"):
        complete_stage(
            ProjectStore(project), run_id, root,
            "tampered-completion-hashes", "user",
        )
    assert _event_count(project, "tampered-completion-hashes") == 0


@pytest.mark.parametrize("tamper", ["artifact", "phase", "file"])
def test_stage_completion_recovery_rejects_changed_output_mapping(
    tmp_path, monkeypatch, tamper
):
    project, run_id, packet = prepared_writer_stage(tmp_path)
    root = project / json.loads(packet.read_text(encoding="utf-8"))["allowed_output_root"]
    _write_writer_outputs(root)
    store = ProjectStore(project)
    _interrupt_event_publication_once(monkeypatch, store, "completion publication gap")
    command_id = f"tampered-completion-{tamper}"
    with pytest.raises(OSError, match="completion publication gap"):
        complete_stage(store, run_id, root, command_id, "user")

    def change_mapping(intent):
        if tamper == "artifact":
            registration = next(
                draft
                for draft in intent["drafts"]
                if draft["event_type"] == "ARTIFACT_REGISTERED"
            )
            registration["payload"]["artifact"]["producer_run_id"] = "run-other"
        elif tamper == "phase":
            phase = next(
                draft
                for draft in intent["drafts"]
                if draft["event_type"] == "EPISODE_PHASE_SET"
            )
            phase["payload"]["current_phase"] = "PROJECT_DISCUSSION"
        else:
            intent["files"][0]["sha256"] = "0" * 64

    _mutate_pending_intent(project, command_id, change_mapping)
    with pytest.raises(CommandFailure):
        complete_stage(ProjectStore(project), run_id, root, command_id, "user")
    assert _event_count(project, command_id) == 0


def test_committed_file_command_replay_rejects_missing_formal_files(tmp_path):
    project = initialized_episode(tmp_path)
    source = tmp_path / "formal-discussion.md"
    source.write_text("讨论", encoding="utf-8")
    recorded = run_cli(
        "discussion-record", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--source", str(source),
        "--command-id", "formal-discussion", "--json",
    )
    artifact = json_stdout(recorded)["artifact"]
    (project / artifact["relative_path"]).unlink()
    replayed = run_cli(
        "discussion-record", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--source", str(source),
        "--command-id", "formal-discussion", "--json",
    )
    assert replayed.returncode == 4
    assert json_stdout(replayed)["error_code"] == "ARTIFACT_MISSING"

    brief_case = tmp_path / "brief"
    project = initialized_episode(brief_case)
    md, data = write_approved_brief_sources(brief_case)
    recorded = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--markdown", str(md), "--data", str(data),
        "--command-id", "formal-brief", "--json",
    )
    brief_artifact = next(iter(json_stdout(recorded)["artifacts"].values()))
    (project / brief_artifact["relative_path"]).unlink()
    replayed = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--markdown", str(md), "--data", str(data),
        "--command-id", "formal-brief", "--json",
    )
    assert replayed.returncode == 4
    assert json_stdout(replayed)["error_code"] == "ARTIFACT_MISSING"


@pytest.mark.parametrize("mutation", ["missing", "tampered"])
def test_prepare_replay_rejects_missing_or_tampered_task_packet(tmp_path, mutation):
    project, _, packet = prepared_writer_stage(tmp_path)
    if mutation == "missing":
        packet.unlink()
    else:
        packet.write_text("{}\n", encoding="utf-8")
    replayed = run_cli(
        "stage-prepare", "--project", str(project), "--stage", "writer",
        "--scope", "episode", "--scope-id", "ep001",
        "--command-id", "writer-prepare", "--json",
    )
    assert replayed.returncode == 5
    assert json_stdout(replayed)["error_code"] == "TASK_PACKET_STALE"


def test_approval_replay_rejects_changed_reviewed_artifact_bytes(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode",
        "--scope-id", "ep001", "--markdown", str(md), "--data", str(data),
        "--command-id", "truth-brief", "--json",
    )
    brief_ids = json_stdout(created)["artifact_ids"]
    args = [
        "approve", "--project", str(project), "--gate", "PROJECT_GATE",
        "--scope", "episode", "--scope-id", "ep001",
        "--artifact-id", brief_ids[0], "--artifact-id", brief_ids[1],
        "--decision", "PASS", "--note", "truth", "--command-id", "truth-pass", "--json",
    ]
    approved = run_cli(*args)
    assert approved.returncode == 0, approved.stderr
    artifact = ProjectStore(project).snapshot()["artifacts"][brief_ids[0]]
    (project / artifact["relative_path"]).write_text("tampered", encoding="utf-8")
    replayed = run_cli(*args)
    assert replayed.returncode == 4
    assert json_stdout(replayed)["error_code"] == "ARTIFACT_HASH_MISMATCH"
