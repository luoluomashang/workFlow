from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.stages import prepare_stage
from tests.helpers import (
    approved_segment_project,
    approved_visual_project,
    prechecked_storyboard_project,
    prepared_writer_stage,
)


IDENTITIES = {
    "segment_plan": "短篇叙事节奏导演兼剪辑师",
    "storyboard": "动态分镜导演兼动作编排师",
    "seedance_prompt_preflight": "Seedance视听提示词导演",
    "seedance_prompt": "Seedance视听提示词导演",
    "seedance_review": "独立成片节奏审查导演兼生成可行性审查员",
}


def _fixture_for_stage(tmp_path: Path, stage: str):
    if stage == "segment_plan":
        return approved_visual_project.__wrapped__(tmp_path)
    if stage == "storyboard":
        visual = approved_visual_project.__wrapped__(tmp_path)
        return approved_segment_project.__wrapped__(visual)
    if stage == "seedance_prompt_preflight":
        visual = approved_visual_project.__wrapped__(tmp_path)
        return approved_segment_project.__wrapped__(visual)
    visual = approved_visual_project.__wrapped__(tmp_path)
    planned = approved_segment_project.__wrapped__(visual)
    return prechecked_storyboard_project.__wrapped__(planned)


@pytest.mark.parametrize("stage", tuple(IDENTITIES))
def test_professional_packets_snapshot_the_routed_skill_files(tmp_path: Path, stage: str):
    skills = importlib.import_module("ai_manga_workflow.services.professional_skills")
    fixture = _fixture_for_stage(tmp_path, stage)
    scope_type = "episode" if stage == "segment_plan" else "segment"
    scope_id = "ep001" if scope_type == "episode" else "seg-001"

    prepared = prepare_stage(
        fixture.store, stage, scope_type, scope_id, f"professional-{stage}", "test"
    )
    packet = json.loads(
        (fixture.root / prepared.data["task_packet_path"]).read_text(encoding="utf-8")
    )
    run = fixture.store.snapshot()["agent_runs"][prepared.data["run_id"]]

    assert packet["professional_identity"] == IDENTITIES[stage]
    assert packet["skill_version"] == skills.MOTION_SKILL_VERSION == "1.2.0"
    assert packet["skill_inputs"]
    assert set(packet["skill_inputs"]) == set(packet["skill_input_hashes"])
    assert packet["professional_principles"]
    assert packet["decision_rules"]
    assert packet["forbidden_behaviors"]
    assert packet["output_contract"]
    assert not (
        set(packet["skill_inputs"])
        & set(packet["locked_input_artifact_ids"])
    )
    for relative_path, expected_hash in packet["skill_input_hashes"].items():
        snapshot = fixture.root / relative_path
        assert snapshot.is_file()
        assert snapshot.is_relative_to(fixture.root)
        assert file_sha256(snapshot) == expected_hash
        assert packet["locked_input_hashes"][relative_path] == expected_hash
    for field in (
        "professional_identity",
        "skill_version",
        "skill_inputs",
        "skill_input_hashes",
        "professional_principles",
        "decision_rules",
        "forbidden_behaviors",
        "output_contract",
    ):
        assert run[field] == packet[field]


def test_mutated_professional_skill_snapshot_blocks_stage_completion(tmp_path: Path):
    fixture = approved_visual_project.__wrapped__(tmp_path)
    prepared = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "professional-skill-tamper",
        "test",
    )
    packet = json.loads(
        (fixture.root / prepared.data["task_packet_path"]).read_text(encoding="utf-8")
    )
    snapshot = fixture.root / packet["skill_inputs"][0]
    snapshot.write_text("tampered\n", encoding="utf-8")

    from ai_manga_workflow.services.stages import complete_stage

    with pytest.raises(CommandFailure, match="locked input changed"):
        complete_stage(
            fixture.store,
            prepared.data["run_id"],
            fixture.root / prepared.data["allowed_output_root"],
            "professional-skill-tamper-complete",
            "test",
        )


def test_non_professional_packet_has_no_professional_skill_fields(tmp_path: Path):
    project, _, packet_path = prepared_writer_stage(tmp_path)
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    run = next(iter(importlib.import_module("ai_manga_workflow.kernel.store").ProjectStore(project).snapshot()["agent_runs"].values()))

    for field in (
        "professional_identity",
        "skill_version",
        "skill_inputs",
        "skill_input_hashes",
        "professional_principles",
        "decision_rules",
        "forbidden_behaviors",
    ):
        assert field not in packet
        assert field not in run


def test_professional_packet_replay_preserves_skill_snapshot_contract(tmp_path: Path):
    fixture = approved_visual_project.__wrapped__(tmp_path)
    first = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "professional-replay",
        "test",
    )
    packet_path = fixture.root / first.data["task_packet_path"]
    before = json.loads(packet_path.read_text(encoding="utf-8"))
    replay = prepare_stage(
        fixture.store,
        "segment_plan",
        "episode",
        "ep001",
        "professional-replay",
        "test",
    )
    after = json.loads(packet_path.read_text(encoding="utf-8"))

    assert replay.data == first.data
    for field in (
        "professional_identity",
        "skill_version",
        "skill_inputs",
        "skill_input_hashes",
        "professional_principles",
        "decision_rules",
        "forbidden_behaviors",
    ):
        assert after[field] == before[field]


def test_professional_pending_preparation_recovers_packet_and_skill_snapshots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    import ai_manga_workflow.kernel.store as store_module

    fixture = approved_visual_project.__wrapped__(tmp_path)
    command_id = "professional-pending-recovery"
    original_replace = store_module.os.replace
    interrupted = False

    def interrupt_event_publication_once(source, destination):
        nonlocal interrupted
        if (
            not interrupted
            and Path(source).name.startswith(".workflow.")
            and Path(destination) == fixture.store.event_path
        ):
            interrupted = True
            raise OSError("professional preparation publication gap")
        return original_replace(source, destination)

    monkeypatch.setattr(store_module.os, "replace", interrupt_event_publication_once)
    with pytest.raises(OSError, match="professional preparation publication gap"):
        prepare_stage(
            fixture.store, "segment_plan", "episode", "ep001", command_id, "test"
        )

    intent = json.loads(
        fixture.store._intent_path(command_id).read_text(encoding="utf-8")
    )
    run_id = intent["drafts"][0]["payload"]["agent_run"]["run_id"]
    packet_path = fixture.root / "task_packets" / run_id / "task.json"
    packet_bytes = packet_path.read_bytes()
    packet = json.loads(packet_bytes)
    snapshot_bytes = {
        path: (fixture.root / path).read_bytes() for path in packet["skill_inputs"]
    }

    recovered = prepare_stage(
        ProjectStore(fixture.root), "segment_plan", "episode", "ep001", command_id, "test"
    )

    assert recovered.data["run_id"] == run_id
    assert packet_path.read_bytes() == packet_bytes
    assert {
        path: (fixture.root / path).read_bytes() for path in packet["skill_inputs"]
    } == snapshot_bytes
    assert len(
        [
            event
            for event in ProjectStore(fixture.root)._read_event_dicts()
            if event["command_id"] == command_id
        ]
    ) == 1


def test_motion_skill_examples_keep_passing_prose_inside_approved_facts():
    root = Path(__file__).resolve().parents[1] / "skills" / "seedance-motion-directing" / "examples"
    repetitive = (root / "repetitive-motion.md").read_text(encoding="utf-8")
    hold = (root / "intentional-hold.md").read_text(encoding="utf-8")

    for example, approved_facts, candidate_fact in (
        (
            repetitive,
            ("puddle", "turn", "other clears the wet edge", "splash"),
            "puddle",
        ),
        (
            hold,
            ("latch settles", "eyes shift", "handle", "metal click"),
            "eyes shift",
        ),
    ):
        assert "Approved passing input (after a hash-bound user decision)" in example
        assert "Await a hash-bound choice" in example
        candidates = example.split("Failing suggestions:", 1)[1].split(
            "Approved passing input", 1
        )[0]
        assert 2 <= sum(f"({index})" in candidates for index in range(1, 4)) <= 3
        assert candidate_fact in candidates
        approved_input = example.split(
            "Approved passing input (after a hash-bound user decision):", 1
        )[1].split("Passing natural prose:", 1)[0]
        passing_prose = example.split("Passing natural prose:", 1)[1]
        assert all(
            fact in approved_input and fact in passing_prose
            for fact in approved_facts
        )


def test_motion_skill_has_valid_metadata_routing_and_attribution_categories():
    root = Path(__file__).resolve().parents[1] / "skills" / "seedance-motion-directing"
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith(
        "---\nname: seedance-motion-directing\ndescription: Use when"
    )
    assert "version:" not in skill.split("---", 2)[1]
    for relative in (
        "references/professional-role-prompts.md",
        "references/dramaturgy-and-visible-action.md",
        "references/information-density.md",
        "references/dynamic-storyboard.md",
        "references/seedance-prompt-grammar.md",
        "references/audiovisual-causality.md",
        "references/review-rubric.md",
        "references/reference-prompt-analysis.md",
        "references/source-attribution.md",
        "examples/early-completion.md",
        "examples/repetitive-motion.md",
        "examples/intentional-hold.md",
        "examples/good-bad-pairs.md",
        "agents/openai.yaml",
    ):
        assert (root / relative).is_file()
        if relative.startswith("references/"):
            assert relative in skill
    attribution = (root / "references/source-attribution.md").read_text(
        encoding="utf-8"
    )
    for category in (
        "official ByteDance material",
        "official OpenAI/Google/Anthropic agent guidance",
        "transferable community material",
        "project-derived calibration rules",
    ):
        assert category in attribution
