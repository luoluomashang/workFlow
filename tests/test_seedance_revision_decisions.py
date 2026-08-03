from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import ArtifactRecord, EventDraft, PreparedFile, record_to_dict
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.discussions import (
    create_brief,
    record_decision,
    record_discussion,
)
from ai_manga_workflow.services.project import utc_now
from ai_manga_workflow.services.stages import complete_stage
from ai_manga_workflow.services.storyboards import PANEL_FIELDS
from ai_manga_workflow.services.storyboard_revisions import prepare_storyboard_redraw
from tests.helpers import (
    WorkflowFixture,
    approved_segment_project,
    approved_visual_project,
    json_stdout,
    prechecked_storyboard_project,
    run_cli,
    write_valid_png_fixture,
)


def _register_json(
    root: Path,
    artifact_type: str,
    owner_type: str,
    owner_id: str,
    body: Any,
    command_id: str,
) -> str:
    store = ProjectStore(root)
    snapshot = store.snapshot()
    version = 1 + max(
        (
            int(item.get("version", 0))
            for item in snapshot["artifacts"].values()
            if item.get("artifact_type") == artifact_type
            and item.get("owner_type") == owner_type
            and item.get("owner_id") == owner_id
        ),
        default=0,
    )
    artifact_id = f"artifact-{uuid.uuid4().hex}"
    source = root / "staging" / "task-5-tests" / f"{artifact_id}.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    relative = f"reports/{artifact_type.lower()}.{owner_id}.v{version:02d}.{artifact_id[-8:]}.json"
    artifact = record_to_dict(
        ArtifactRecord(
            artifact_id,
            artifact_type,
            owner_type,
            owner_id,
            version,
            relative,
            file_sha256(source),
            source.stat().st_size,
            {},
            None,
            (),
            "VALIDATED",
            utc_now(),
            (),
        )
    )
    store.commit(
        command_id,
        "test",
        (EventDraft("ARTIFACT_REGISTERED", "artifact", artifact_id, {"artifact": artifact}),),
        (PreparedFile(source, relative),),
    )
    return artifact_id


def _review_body() -> dict[str, Any]:
    return {
        "status": "REVISE",
        "estimated_result_position": 0.4,
        "longest_no_progress_seconds": 5.0,
        "last_effective_change_before_end": 5.0,
        "repeated_motion_risk": True,
        "audio_visual_causality": "动作与声音因果不足",
        "upstream_owner": "storyboard",
        "issues": [
            {"issue_id": "issue-001", "code": "TAIL_DEAD_ZONE", "evidence": "尾部五秒没有新变化"}
        ],
        "suggestions": [
            {
                "suggestion_id": "s-001",
                "issue_id": "issue-001",
                "insertion_stage": "storyboard",
                "visible_change": "帽子擦过水洼后改变方向",
                "resolved_gap_seconds": 2.0,
                "estimated_time_cost_seconds": 2.0,
                "continuity_impact": "保持追赶方向",
                "story_impact": "不改变剧情结果",
            },
            {
                "suggestion_id": "s-002",
                "issue_id": "issue-001",
                "insertion_stage": "storyboard",
                "visible_change": "糯糯跨过障碍缩短距离",
                "resolved_gap_seconds": 2.0,
                "estimated_time_cost_seconds": 2.0,
                "continuity_impact": "保持入口和出口",
                "story_impact": "不改变剧情结果",
            },
        ],
    }


def _decision_body(root: Path, review_id: str, *, selection_type: str = "suggestion") -> dict[str, Any]:
    snapshot = ProjectStore(root).snapshot()
    segment = snapshot["segments"]["seg-001"]
    review = snapshot["artifacts"][review_id]
    return {
        "review_artifact_id": review_id,
        "review_sha256": review["sha256"],
        "selection_type": selection_type,
        "suggestion_id": "s-001" if selection_type == "suggestion" else None,
        "custom_content": None if selection_type == "suggestion" else "让帽子擦过水洼后转向",
        "allowed_stage": "storyboard",
        "allowed_duration_range_seconds": [4, 15],
        "locked_entry_state": segment["entry_state"],
        "locked_exit_state": segment["exit_state"],
        "locked_story_result": segment["story_beats"][-1],
    }


def _review_and_decision(root: Path, *, selection_type: str = "suggestion") -> tuple[str, str]:
    review_id = _register_json(root, "STORYBOARD_REVIEW", "segment", "seg-001", _review_body(), f"review-{uuid.uuid4().hex}")
    decision_id = _register_json(root, "DECISION", "segment", "seg-001", _decision_body(root, review_id, selection_type=selection_type), f"decision-{uuid.uuid4().hex}")
    return review_id, decision_id


def _load(root: Path, review_id: str) -> dict[str, Any]:
    from ai_manga_workflow.services.storyboard_revisions import load_revision_decision

    return load_revision_decision(ProjectStore(root), "segment", "seg-001", review_id)


def _write_panel_redraw_output(
    root: Path,
    prepared,
    *,
    action: str | None = None,
    extra_story_event: str | None = None,
) -> Path:
    snapshot = ProjectStore(root).snapshot()
    board = next(
        item for item in snapshot["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD"
        and item["owner_id"] == "seg-001"
        and item["status"] == "VALIDATED"
    )
    board_data = json.loads(
        (root / board["relative_path"]).read_text(encoding="utf-8")
    )
    panel = dict(board_data["panels"][0])
    if action is not None:
        panel["action"] = action
    if extra_story_event is not None:
        panel["new_story_event"] = extra_story_event
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True, exist_ok=True)
    (output / "panel_update.json").write_text(
        json.dumps({"segment_id": "seg-001", "panel": panel}, ensure_ascii=False),
        encoding="utf-8",
    )
    write_valid_png_fixture(output / "panels/panel_001.png")
    return output


def _write_full_redraw_output(
    root: Path,
    prepared,
    *,
    unknown_root: bool = False,
    unknown_panel: bool = False,
    segment_id: str = "seg-001",
) -> Path:
    snapshot = ProjectStore(root).snapshot()
    board = next(
        item for item in snapshot["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD"
        and item["owner_id"] == "seg-001"
        and item["status"] == "VALIDATED"
    )
    formal = json.loads(
        (root / board["relative_path"]).read_text(encoding="utf-8")
    )
    panels = [
        {field: panel[field] for field in PANEL_FIELDS}
        for panel in formal["panels"]
    ]
    for index, panel in enumerate(panels, 1):
        panel["image_path"] = f"panels/panel_{index:03d}.png"
    if unknown_panel:
        panels[0]["unapproved_extension"] = "smuggled"
    body = {"segment_id": segment_id, "panels": panels}
    if unknown_root:
        body["unapproved_extension"] = "smuggled"
    output = root / prepared.data["allowed_output_root"]
    (output / "panels").mkdir(parents=True, exist_ok=True)
    for index in range(1, len(panels) + 1):
        Image.new(
            "RGB", (8, 8), (20 * index, 40 * index, 60 * index)
        ).save(output / "panels" / f"panel_{index:03d}.png")
    (output / "storyboard.json").write_text(
        json.dumps(body, ensure_ascii=False), encoding="utf-8"
    )
    return output


def test_discussion_decide_cli_allows_only_existing_segment(
    prechecked_storyboard_project: WorkflowFixture, tmp_path: Path,
) -> None:
    root = prechecked_storyboard_project.root
    source = tmp_path / "decision.json"
    source.write_text("{}\n", encoding="utf-8")
    result = run_cli(
        "discussion-decide", "--project", str(root), "--scope", "segment",
        "--scope-id", "seg-001", "--source", str(source),
        "--command-id", "segment-decision-cli", "--json",
    )
    assert result.returncode == 0, result.stderr
    artifact = ProjectStore(root).snapshot()["artifacts"][json_stdout(result)["artifact_id"]]
    assert (artifact["owner_type"], artifact["owner_id"]) == ("segment", "seg-001")

    missing = run_cli(
        "discussion-decide", "--project", str(root), "--scope", "segment",
        "--scope-id", "seg-missing", "--source", str(source),
        "--command-id", "missing-segment-decision-cli", "--json",
    )
    assert missing.returncode != 0
    ordinary = run_cli("discussion-record", "--help")
    assert "{project,episode}" in ordinary.stdout


def test_segment_scope_is_exclusive_to_decision_recording(
    prechecked_storyboard_project: WorkflowFixture, tmp_path: Path,
) -> None:
    root = prechecked_storyboard_project.root
    source = tmp_path / "discussion.md"
    source.write_text("ordinary discussion\n", encoding="utf-8")
    before = ProjectStore(root)._read_event_dicts()

    with pytest.raises(CommandFailure) as discussion_error:
        record_discussion(
            ProjectStore(root), "segment", "seg-001", source,
            "segment-discussion-must-fail", "test",
        )
    assert discussion_error.value.error_code == "INVALID_INPUT"

    brief_md = tmp_path / "brief.md"
    brief_md.write_text("brief\n", encoding="utf-8")
    brief_json = tmp_path / "brief.json"
    brief_json.write_text(json.dumps({
        "logline": "x",
        "audience": "x",
        "genre": "x",
        "visual_style": "x",
        "aspect_ratio": "16:9",
        "target_duration_seconds": 15,
        "prohibitions": [],
        "open_questions": [],
    }), encoding="utf-8")
    with pytest.raises(CommandFailure) as brief_error:
        create_brief(
            ProjectStore(root), "segment", "seg-001", brief_md, brief_json,
            "segment-brief-must-fail", "test",
        )
    assert brief_error.value.error_code == "INVALID_INPUT"
    assert ProjectStore(root)._read_event_dicts() == before


def test_revision_cannot_apply_review_suggestion_without_user_decision(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    before = len(ProjectStore(prechecked_storyboard_project.root)._read_event_dicts())
    with pytest.raises(CommandFailure) as error:
        prepare_storyboard_redraw(
            ProjectStore(prechecked_storyboard_project.root), "seg-001", "full", None,
            "ordinary operator note without authorization keywords", False,
            "redraw-without-decision", "test",
            decision_artifact_id=None,
            revision_kind="suggestion",
        )
    assert error.value.error_code == "USER_DECISION_REQUIRED"
    assert len(ProjectStore(prechecked_storyboard_project.root)._read_event_dicts()) == before


@pytest.mark.parametrize("selection_type", ["suggestion", "custom"])
def test_revision_packet_locks_valid_selected_decision_id_and_hash(
    prechecked_storyboard_project: WorkflowFixture, selection_type: str,
) -> None:
    root = prechecked_storyboard_project.root
    _, decision_id = _review_and_decision(root, selection_type=selection_type)
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "full", None,
        "operator note unrelated to selected content", True,
        f"redraw-with-{selection_type}-decision", "test",
        decision_artifact_id=decision_id,
        revision_kind=selection_type,
    )
    packet = json.loads((root / prepared.data["task_packet_path"]).read_text(encoding="utf-8"))
    snapshot = ProjectStore(root).snapshot()
    decision = snapshot["artifacts"][decision_id]
    review_id = json.loads((root / decision["relative_path"]).read_text(encoding="utf-8"))["review_artifact_id"]
    review = snapshot["artifacts"][review_id]
    selected_suggestion = _review_body()["suggestions"][0] if selection_type == "suggestion" else None
    custom_content = "让帽子擦过水洼后转向" if selection_type == "custom" else None
    assert packet["revision_decision"] == {"artifact_id": decision_id, "sha256": decision["sha256"]}
    assert packet["revision_authorization"] == {
        "revision_kind": selection_type,
        "decision_artifact_id": decision_id,
        "decision_sha256": decision["sha256"],
        "review_artifact_id": review_id,
        "review_sha256": review["sha256"],
        "selected_suggestion": selected_suggestion,
        "custom_content": custom_content,
        "effective_instruction": (
            selected_suggestion["visible_change"]
            if selected_suggestion is not None else custom_content
        ),
    }
    assert decision["relative_path"] in packet["allowed_input_paths"]
    assert packet["locked_input_hashes"][decision["relative_path"]] == decision["sha256"]
    assert packet["locked_input_artifact_ids"][decision["relative_path"]] == decision_id
    assert review["relative_path"] in packet["allowed_input_paths"]
    assert packet["locked_input_hashes"][review["relative_path"]] == review["sha256"]
    assert packet["locked_input_artifact_ids"][review["relative_path"]] == review_id
    assert snapshot["agent_runs"][prepared.data["run_id"]]["revision_authorization"] == packet["revision_authorization"]


@pytest.mark.parametrize(
    ("action", "extra_story_event", "expected_code"),
    [
        ("帽子擦过水洼后改变方向", None, "UNAUTHORIZED_STORY_CHANGE"),
        (None, "帽子擦过水洼后改变方向", "INVALID_STORYBOARD_SEQUENCE"),
    ],
)
def test_generic_redraw_cannot_smuggle_unapproved_story_change(
    prechecked_storyboard_project: WorkflowFixture,
    action: str | None,
    extra_story_event: str | None,
    expected_code: str,
) -> None:
    root = prechecked_storyboard_project.root
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-001",
        "让帽子擦过水洼后改变方向", False,
        "generic-cannot-smuggle-story-change", "test",
        revision_kind="generic",
    )
    packet = json.loads(
        (root / prepared.data["task_packet_path"]).read_text(encoding="utf-8")
    )
    assert packet["revision_authorization"]["revision_kind"] == "generic"
    output = _write_panel_redraw_output(
        root, prepared, action=action, extra_story_event=extra_story_event,
    )
    before = ProjectStore(root)._read_event_dicts()

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            ProjectStore(root), prepared.data["run_id"], output,
            "generic-smuggled-change-complete", "test",
        )
    assert error.value.error_code == expected_code
    assert ProjectStore(root)._read_event_dicts() == before


@pytest.mark.parametrize(
    ("revision_kind", "unknown_location"),
    [
        ("generic", "root"),
        ("suggestion", "root"),
        ("suggestion", "panel"),
        ("custom", "root"),
        ("custom", "panel"),
    ],
)
def test_full_redraw_rejects_unknown_storyboard_fields_for_every_authorization(
    prechecked_storyboard_project: WorkflowFixture,
    revision_kind: str,
    unknown_location: str,
) -> None:
    root = prechecked_storyboard_project.root
    decision_id = None
    if revision_kind != "generic":
        _, decision_id = _review_and_decision(
            root, selection_type=revision_kind
        )
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "full", None,
        "redraw within the selected authorization", True,
        f"strict-full-{revision_kind}-{unknown_location}-prepare", "test",
        decision_artifact_id=decision_id,
        revision_kind=revision_kind,
    )
    output = _write_full_redraw_output(
        root,
        prepared,
        unknown_root=unknown_location == "root",
        unknown_panel=unknown_location == "panel",
    )
    before = ProjectStore(root)._read_event_dicts()

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            ProjectStore(root), prepared.data["run_id"], output,
            f"strict-full-{revision_kind}-{unknown_location}-complete", "test",
        )
    assert error.value.error_code == "INVALID_STORYBOARD_SEQUENCE"
    assert ProjectStore(root)._read_event_dicts() == before


def test_generic_full_redraw_rejects_known_root_semantic_change(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "full", None,
        "pixel-only redraw", True,
        "generic-full-root-semantic-prepare", "test",
        revision_kind="generic",
    )
    output = _write_full_redraw_output(
        root, prepared, segment_id="seg-other"
    )

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            ProjectStore(root), prepared.data["run_id"], output,
            "generic-full-root-semantic-complete", "test",
        )
    assert error.value.error_code == "INVALID_STORYBOARD_SEQUENCE"


def test_generic_full_redraw_allows_only_image_binding_changes(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    before_board = next(
        item for item in ProjectStore(root).snapshot()["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD"
        and item["owner_id"] == "seg-001"
        and item["status"] == "VALIDATED"
    )
    before_data = json.loads(
        (root / before_board["relative_path"]).read_text(encoding="utf-8")
    )
    before_hashes = [panel["image_sha256"] for panel in before_data["panels"]]
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "full", None,
        "pixel-only redraw", True,
        "generic-full-image-only-prepare", "test",
        revision_kind="generic",
    )
    output = _write_full_redraw_output(root, prepared)

    completed = complete_stage(
        ProjectStore(root), prepared.data["run_id"], output,
        "generic-full-image-only-complete", "test",
    )
    board = next(
        item for item in completed.data["artifacts"].values()
        if item["artifact_type"] == "STORYBOARD"
    )
    after_data = json.loads(
        (root / board["relative_path"]).read_text(encoding="utf-8")
    )
    assert [panel["image_sha256"] for panel in after_data["panels"]] != before_hashes


@pytest.mark.parametrize("mutation", ["duplicate_decision", "stale_review"])
def test_completion_revalidates_unique_current_review_decision(
    prechecked_storyboard_project: WorkflowFixture,
    mutation: str,
) -> None:
    root = prechecked_storyboard_project.root
    review_id, decision_id = _review_and_decision(root)
    prepared = prepare_storyboard_redraw(
        ProjectStore(root), "seg-001", "panel", "panel-001",
        "administrative redraw note", True,
        f"decision-currentness-{mutation}-prepare", "test",
        decision_artifact_id=decision_id,
        revision_kind="suggestion",
    )
    output = _write_panel_redraw_output(root, prepared)
    if mutation == "duplicate_decision":
        _register_json(
            root, "DECISION", "segment", "seg-001",
            _decision_body(root, review_id), "duplicate-after-prepare",
        )
    else:
        ProjectStore(root).commit(
            "stale-review-after-prepare",
            "test",
            (EventDraft(
                "ARTIFACT_SUPERSEDED", "artifact", review_id,
                {"artifact_id": review_id},
            ),),
        )
    before = ProjectStore(root)._read_event_dicts()

    with pytest.raises(CommandFailure) as error:
        complete_stage(
            ProjectStore(root), prepared.data["run_id"], output,
            f"decision-currentness-{mutation}-complete", "test",
        )
    assert error.value.error_code == "USER_DECISION_REQUIRED"
    assert ProjectStore(root)._read_event_dicts() == before


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        (lambda body: body.update(review_sha256="0" * 64), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(suggestion_id="unknown"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(allowed_stage="seedance_prompt"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(allowed_duration_range_seconds=[4, 8]), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(locked_entry_state="changed"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(locked_exit_state="changed"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(locked_story_result="changed"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(allowed_duration_range_seconds="4-15"), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(selection_type=1), "USER_DECISION_REQUIRED"),
        (lambda body: body.update(custom_content=123), "USER_DECISION_REQUIRED"),
    ],
)
def test_invalid_revision_decisions_are_rejected(
    prechecked_storyboard_project: WorkflowFixture,
    mutation,
    code: str,
) -> None:
    root = prechecked_storyboard_project.root
    review_id = _register_json(root, "STORYBOARD_REVIEW", "segment", "seg-001", _review_body(), f"review-{uuid.uuid4().hex}")
    body = _decision_body(root, review_id)
    mutation(body)
    _register_json(root, "DECISION", "segment", "seg-001", body, f"decision-{uuid.uuid4().hex}")
    with pytest.raises(CommandFailure) as error:
        _load(root, review_id)
    assert error.value.error_code == code


def test_modified_review_bytes_and_duplicate_current_decisions_are_rejected(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    review_id, _ = _review_and_decision(root)
    review = ProjectStore(root).snapshot()["artifacts"][review_id]
    (root / review["relative_path"]).write_text("{}\n", encoding="utf-8")
    with pytest.raises(CommandFailure) as changed:
        _load(root, review_id)
    assert changed.value.error_code == "ARTIFACT_HASH_MISMATCH"

    # Use a fresh current review so duplicate matching decisions can be isolated.
    review_id = _register_json(root, "STORYBOARD_REVIEW", "segment", "seg-001", _review_body(), f"review-{uuid.uuid4().hex}")
    body = _decision_body(root, review_id)
    _register_json(root, "DECISION", "segment", "seg-001", body, f"decision-a-{uuid.uuid4().hex}")
    _register_json(root, "DECISION", "segment", "seg-001", body, f"decision-b-{uuid.uuid4().hex}")
    with pytest.raises(CommandFailure) as duplicate:
        _load(root, review_id)
    assert duplicate.value.error_code == "USER_DECISION_REQUIRED"


def test_decision_json_requires_exact_fields(
    prechecked_storyboard_project: WorkflowFixture,
) -> None:
    root = prechecked_storyboard_project.root
    review_id = _register_json(root, "STORYBOARD_REVIEW", "segment", "seg-001", _review_body(), "exact-review")
    body = _decision_body(root, review_id)
    body["unexpected"] = True
    _register_json(root, "DECISION", "segment", "seg-001", body, "extra-decision-field")
    with pytest.raises(CommandFailure) as error:
        _load(root, review_id)
    assert error.value.error_code == "USER_DECISION_REQUIRED"
