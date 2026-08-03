from __future__ import annotations

import json
from pathlib import Path

from ai_manga_workflow.kernel.store import ProjectStore
from tests.helpers import (
    approve_gate,
    json_stdout,
    make_av_clip,
    project_with_script_review_artifact,
    run_cli,
    write_valid_png_fixture,
)


def _script_approved_project(tmp_path: Path) -> Path:
    project, review_id = project_with_script_review_artifact(tmp_path)
    snapshot = ProjectStore(project).snapshot()
    script_id = next(
        artifact_id
        for artifact_id, artifact in snapshot["artifacts"].items()
        if artifact["artifact_type"] == "SCRIPT"
        and artifact["status"] == "VALIDATED"
    )
    approved = approve_gate(
        project,
        "SCRIPT_GATE",
        "episode",
        "ep001",
        (script_id, review_id),
        "visual-reference-script-gate",
    )
    assert approved.returncode == 0, approved.stderr
    return project


def _import_reference(
    project: Path,
    source: Path,
    reference_id: str,
    reference_kind: str,
    command_id: str,
    *,
    dry_run: bool = False,
):
    args = [
        "visual-reference-import",
        "--project",
        str(project),
        "--episode",
        "ep001",
        "--reference-id",
        reference_id,
        "--reference-kind",
        reference_kind,
        "--source",
        str(source),
        "--command-id",
        command_id,
        "--json",
    ]
    if dry_run:
        args.append("--dry-run")
    return run_cli(*args)


def test_visual_references_are_imported_bound_and_idempotent(tmp_path: Path):
    project = _script_approved_project(tmp_path)
    phibee = write_valid_png_fixture(tmp_path / "phibee.png")
    nuonu = write_valid_png_fixture(tmp_path / "nuonu.png")
    style = make_av_clip(tmp_path / "style.mp4", duration=0.5)

    preview = _import_reference(
        project,
        phibee,
        "phibee",
        "character",
        "visual-ref-phibee",
        dry_run=True,
    )
    assert preview.returncode == 0, preview.stderr
    assert json_stdout(preview)["dry_run"] is True
    assert not list(
        (project / "episodes" / "ep001" / "03_visual_assets" / "references").glob(
            "*"
        )
    )
    assert not [
        artifact
        for artifact in ProjectStore(project).snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_REFERENCE"
    ]

    imported = [
        _import_reference(
            project,
            phibee,
            "phibee",
            "character",
            "visual-ref-phibee",
        ),
        _import_reference(
            project,
            nuonu,
            "nuonu",
            "character",
            "visual-ref-nuonu",
        ),
        _import_reference(
            project,
            style,
            "live-action-composite",
            "style",
            "visual-ref-style",
        ),
    ]
    assert all(result.returncode == 0 for result in imported)
    artifacts = [json_stdout(result)["artifact"] for result in imported]
    assert {item["media_metadata"]["reference_kind"] for item in artifacts} == {
        "character",
        "style",
    }
    assert all((project / item["relative_path"]).is_file() for item in artifacts)

    replay = _import_reference(
        project,
        phibee,
        "phibee",
        "character",
        "visual-ref-phibee",
    )
    assert replay.returncode == 0, replay.stderr
    assert json_stdout(replay)["artifact_id"] == artifacts[0]["artifact_id"]

    prepared = run_cli(
        "stage-prepare",
        "--project",
        str(project),
        "--stage",
        "visual",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--command-id",
        "visual-with-references",
        "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    packet = json.loads(
        (project / json_stdout(prepared)["task_packet_path"]).read_text(
            encoding="utf-8"
        )
    )
    reference_paths = {item["relative_path"] for item in artifacts}
    assert reference_paths.issubset(set(packet["allowed_input_paths"]))
    assert {
        path: packet["locked_input_hashes"][path] for path in reference_paths
    } == {item["relative_path"]: item["sha256"] for item in artifacts}
    assert {
        path: packet["locked_input_artifact_ids"][path]
        for path in reference_paths
    } == {item["relative_path"]: item["artifact_id"] for item in artifacts}

    report = ProjectStore(project).validate()
    assert report.errors == ()
    assert not [
        warning
        for warning in report.warnings
        if warning.error_code == "ARTIFACT_ORPHAN"
        and warning.path.startswith("task_packets/")
    ]


def test_visual_reference_import_rejects_invalid_media_without_writes(
    tmp_path: Path,
):
    project = _script_approved_project(tmp_path)
    invalid = tmp_path / "not-an-image.png"
    invalid.write_text("not a png", encoding="utf-8")

    result = _import_reference(
        project,
        invalid,
        "phibee",
        "character",
        "invalid-visual-reference",
    )
    assert result.returncode != 0
    assert not [
        artifact
        for artifact in ProjectStore(project).snapshot()["artifacts"].values()
        if artifact["artifact_type"] == "VISUAL_REFERENCE"
    ]
    assert not list(
        (project / "episodes" / "ep001" / "03_visual_assets" / "references").glob(
            "*"
        )
    )


def test_visual_run_prepared_before_reference_import_becomes_stale(
    tmp_path: Path,
):
    project = _script_approved_project(tmp_path)
    prepared = run_cli(
        "stage-prepare",
        "--project",
        str(project),
        "--stage",
        "visual",
        "--scope",
        "episode",
        "--scope-id",
        "ep001",
        "--command-id",
        "visual-before-reference",
        "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    prepared_body = json_stdout(prepared)

    reference = write_valid_png_fixture(tmp_path / "phibee.png")
    imported = _import_reference(
        project,
        reference,
        "phibee",
        "character",
        "visual-reference-after-prepare",
    )
    assert imported.returncode == 0, imported.stderr

    output = project / prepared_body["allowed_output_root"]
    (output / "assets").mkdir(parents=True)
    write_valid_png_fixture(output / "assets" / "hero.png")
    (output / "visual_catalog.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "asset_id": "hero",
                        "asset_type": "character",
                        "reference_name": "菲比啾比",
                        "canonical_file": "assets/hero.png",
                        "fixed_traits": ["identity"],
                        "variable_traits": ["pose"],
                        "forbidden_drift": ["face"],
                        "applicable_segments": ["seg-001"],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    completed = run_cli(
        "stage-complete",
        "--project",
        str(project),
        "--run-id",
        prepared_body["run_id"],
        "--result-root",
        str(output),
        "--command-id",
        "stale-visual-complete",
        "--json",
    )
    assert completed.returncode != 0
    assert json_stdout(completed)["error_code"] == "TASK_PACKET_STALE"


def test_visual_catalog_requires_character_reference_name(tmp_path: Path):
    project = _script_approved_project(tmp_path)
    prepared = run_cli(
        "stage-prepare",
        "--project", str(project),
        "--stage", "visual",
        "--scope", "episode",
        "--scope-id", "ep001",
        "--command-id", "reference-name-prepare",
        "--json",
    )
    assert prepared.returncode == 0, prepared.stderr
    output = project / json_stdout(prepared)["allowed_output_root"]
    (output / "assets").mkdir(parents=True)
    write_valid_png_fixture(output / "assets" / "hero.png")
    catalog = {
        "assets": [{
            "asset_id": "character-phibee",
            "asset_type": "character",
            "canonical_file": "assets/hero.png",
            "fixed_traits": ["identity"],
            "variable_traits": ["expression"],
            "forbidden_drift": ["hair", "costume"],
            "applicable_segments": ["seg-001"],
        }],
    }
    (output / "visual_catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
    )
    missing_name = run_cli(
        "stage-complete",
        "--project", str(project),
        "--run-id", json_stdout(prepared)["run_id"],
        "--result-root", str(output),
        "--command-id", "reference-name-missing",
        "--json",
    )
    assert missing_name.returncode != 0
    assert json_stdout(missing_name)["error_code"] == "INVALID_INPUT"

    catalog["assets"][0]["reference_name"] = "菲比啾比"
    (output / "visual_catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
    )
    completed = run_cli(
        "stage-complete",
        "--project", str(project),
        "--run-id", json_stdout(prepared)["run_id"],
        "--result-root", str(output),
        "--command-id", "reference-name-complete",
        "--json",
    )
    assert completed.returncode == 0, completed.stderr
