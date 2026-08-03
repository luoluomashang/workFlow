from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai_manga_workflow.kernel.models import ApprovalRecord, ArtifactRecord, EventDraft, record_to_dict
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import utc_now
from ai_manga_workflow.services.seedance_prompts import compile_seedance_prompt
from ai_manga_workflow.services.temporal_density import measure_temporal_plan, validate_storyboard_temporal_plan
from tests.helpers import init_project


FIXTURES = Path(__file__).parent / "fixtures" / "seedance_temporal"


def _artifact(
    artifact_id: str,
    artifact_type: str,
    digest: str,
    input_ids: tuple[str, ...],
    input_hashes: tuple[str, ...],
) -> dict:
    # Names are deliberately misleading: invalidation must follow IDs/hashes.
    misleading = {
        "script": "prompt-looking",
        "segment": "storyboard-looking",
        "storyboard": "review-looking",
        "prompt": "script-looking",
        "prompt-review": "segment-looking",
    }[artifact_id]
    return record_to_dict(
        ArtifactRecord(
            artifact_id,
            artifact_type,
            "project",
            "p",
            1,
            f"reports/{misleading}.v01.json",
            digest,
            1,
            {},
            None,
            input_hashes,
            "VALIDATED",
            utc_now(),
            input_ids,
        )
    )


def _approval(approval_id: str, gate: str, ids: tuple[str, ...], hashes: tuple[str, ...]) -> dict:
    return record_to_dict(
        ApprovalRecord(
            approval_id,
            gate,
            "project",
            "p",
            "PASS",
            hashes,
            "test",
            "dependency fixture",
            "APPROVED",
            utc_now(),
            None,
            ids,
        )
    )


def _dependency_project(tmp_path: Path) -> Path:
    root = init_project(tmp_path)
    hashes = {
        "script": "1" * 64,
        "segment": "2" * 64,
        "storyboard": "3" * 64,
        "prompt": "4" * 64,
        "prompt-review": "5" * 64,
    }
    artifacts = {
        "script": _artifact("script", "SCRIPT", hashes["script"], (), ()),
        "segment": _artifact("segment", "SEGMENT_PLAN", hashes["segment"], ("script",), (hashes["script"],)),
        "storyboard": _artifact("storyboard", "STORYBOARD", hashes["storyboard"], ("segment",), (hashes["segment"],)),
        "prompt": _artifact("prompt", "SEEDANCE_PROMPT", hashes["prompt"], ("storyboard",), (hashes["storyboard"],)),
        "prompt-review": _artifact("prompt-review", "SEEDANCE_PROMPT_REVIEW", hashes["prompt-review"], ("prompt",), (hashes["prompt"],)),
    }
    approvals = (
        _approval("script-gate", "SCRIPT_GATE", ("script",), (hashes["script"],)),
        _approval("segment-gate", "SEGMENT_GATE", ("segment",), (hashes["segment"],)),
        _approval(
            "storyboard-gate",
            "STORYBOARD_GATE",
            ("storyboard", "prompt", "prompt-review"),
            (hashes["storyboard"], hashes["prompt"], hashes["prompt-review"]),
        ),
    )
    ProjectStore(root).commit(
        "task-5-dependency-chain",
        "test",
        tuple(
            EventDraft("ARTIFACT_REGISTERED", "artifact", artifact_id, {"artifact": artifact})
            for artifact_id, artifact in artifacts.items()
        )
        + tuple(
            EventDraft("APPROVAL_RECORDED", "approval", approval["approval_id"], {"approval": approval})
            for approval in approvals
        ),
    )
    return root


@pytest.mark.parametrize(
    ("source", "stale_artifacts", "stale_approvals", "preserved_artifacts", "preserved_approvals"),
    [
        ("script", {"segment", "storyboard", "prompt", "prompt-review"}, {"script-gate", "segment-gate", "storyboard-gate"}, set(), set()),
        ("segment", {"storyboard", "prompt", "prompt-review"}, {"segment-gate", "storyboard-gate"}, {"script"}, {"script-gate"}),
        ("storyboard", {"prompt", "prompt-review"}, {"storyboard-gate"}, {"script", "segment"}, {"script-gate", "segment-gate"}),
        ("prompt", {"prompt-review"}, {"storyboard-gate"}, {"script", "segment", "storyboard"}, {"script-gate", "segment-gate"}),
    ],
)
def test_revision_stales_exact_dependency_closure_and_approvals(
    tmp_path: Path,
    source: str,
    stale_artifacts: set[str],
    stale_approvals: set[str],
    preserved_artifacts: set[str],
    preserved_approvals: set[str],
) -> None:
    root = _dependency_project(tmp_path)
    ProjectStore(root).commit(
        f"revise-{source}",
        "test",
        (EventDraft("ARTIFACT_SUPERSEDED", "artifact", source, {"artifact_id": source}),),
    )
    snapshot = ProjectStore(root).snapshot()
    assert snapshot["artifacts"][source]["status"] == "SUPERSEDED"
    assert {item for item in stale_artifacts if snapshot["artifacts"][item]["status"] == "STALE"} == stale_artifacts
    assert {item for item in stale_approvals if snapshot["approvals"][item]["status"] == "STALE"} == stale_approvals
    assert all(snapshot["artifacts"][item]["status"] == "VALIDATED" for item in preserved_artifacts)
    assert all(snapshot["approvals"][item]["status"] == "APPROVED" for item in preserved_approvals)


def _planning_fixture(name: str) -> tuple[dict, SimpleNamespace]:
    body = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    segment = SimpleNamespace(
        panel_count=len(body["temporal_plan"]),
        target_duration_seconds=body["duration_seconds"],
        rhythm_plan=body["rhythm_plan"],
    )
    return body, segment


def test_original_s01_fails_before_prompt_generation_with_all_known_codes() -> None:
    original, segment = _planning_fixture("original_s01_failure.json")
    codes = {
        issue.error_code
        for issue in validate_storyboard_temporal_plan(original["temporal_plan"], segment)
    }
    assert {"EARLY_RESULT", "REPEATED_MOTION_RISK", "TAIL_DEAD_ZONE"} <= codes
    metrics = measure_temporal_plan(original["temporal_plan"], original["duration_seconds"])
    assert metrics.longest_no_progress_seconds == 10.0
    assert metrics.last_effective_change_before_end == 10.0
    assert metrics.repeated_motion_risk is True


def test_revised_s01_passes_and_compiles_without_internal_scheduling() -> None:
    revised, segment = _planning_fixture("revised_s01_pass.json")
    assert not validate_storyboard_temporal_plan(revised["temporal_plan"], segment)
    points = revised["temporal_plan"][0]["information_points"]
    assert len(points) >= 5
    compiled = compile_seedance_prompt(revised["prompt_source"])
    forbidden = re.compile(
        r"本镜前[0-9]+秒|随后[0-9]+秒|最后[0-9]+秒|"
        r"information_point_id|temporal_plan|ip-[a-z0-9-]+|setup|development|obstacle|result|exit",
        re.IGNORECASE,
    )
    assert forbidden.search(compiled) is None
    assert "帽子擦过水洼边缘改变方向" in compiled

