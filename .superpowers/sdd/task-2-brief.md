### Task 2: Discussion, Restricted Specialist Stages, Human Gates, and Repairs

**Deliverable:** Project/episode discussions become approved briefs; real specialist runs use bounded task packets and staged output; approvals bind artifact hashes; all non-PASS decisions create or preserve blocking work without advancing.

**Files:**

- Create: `ai_manga_workflow/services/discussions.py`
- Create: `ai_manga_workflow/services/stages.py`
- Create: `ai_manga_workflow/services/approvals.py`
- Create: `tests/test_discussion_and_stages.py`
- Modify: `tests/helpers.py`
- Modify: `ai_manga_workflow/cli.py`
- Modify: `ai_manga_workflow/kernel/projections.py`
- Modify: `ai_manga_workflow/services/project.py`

**Interfaces:**

- Consumes: `ProjectStore.commit`, `PreparedFile`, `ArtifactRecord`, `AgentRunRecord`, `ApprovalRecord`, `RepairTask`
- Produces: `record_discussion(store, scope_type, scope_id, source, command_id, actor) -> CommandResult`
- Produces: `record_decision(store, scope_type, scope_id, source, command_id, actor) -> CommandResult`
- Produces: `create_brief(store, scope_type, scope_id, markdown_source, json_source, command_id, actor) -> CommandResult`
- Produces: `prepare_stage(store, stage, scope_type, scope_id, command_id, actor) -> CommandResult`
- Produces: `complete_stage(store, run_id, result_root, command_id, actor) -> CommandResult`
- Produces: `record_approval(store, gate_type, scope_type, scope_id, decision, artifact_ids, note, command_id, actor) -> CommandResult`
- Produces: `create_repair(store: ProjectStore, scope_type: str, scope_id: str, severity: str, problem_statement: str, required_changes: Sequence[str], locked_unaffected_artifact_ids: Sequence[str], source_approval_id: str | None, command_id: str, actor: str) -> CommandResult`
- Produces: `submit_repair(store: ProjectStore, repair_id: str, artifact_ids: Sequence[str], command_id: str, actor: str) -> CommandResult`
- Produces test helpers: `initialized_episode(tmp_path: Path) -> Path`, `write_approved_brief_sources(tmp_path: Path) -> tuple[Path, Path]`, `project_with_script_review_artifact(tmp_path: Path) -> tuple[Path, str]`, `prepared_writer_stage(tmp_path: Path) -> tuple[Path, str, Path]`, and `mutate_registered_brief(project: Path) -> None`

- [ ] **Step 1: Write failing tests for discussion artifacts, task bounds, and gate semantics**

Create tests covering these exact outcomes:

```python
def test_project_gate_binds_both_brief_files(tmp_path):
    project = initialized_episode(tmp_path)
    md, data = write_approved_brief_sources(tmp_path)
    created = run_cli(
        "brief-create", "--project", str(project), "--scope", "episode", "--scope-id", "ep001",
        "--markdown", str(md), "--data", str(data), "--command-id", "brief-1", "--json",
    )
    assert created.returncode == 0, created.stderr
    artifact_ids = json_stdout(created)["data"]["artifact_ids"]
    approve_args = [
        "approve", "--project", str(project), "--gate", "PROJECT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--decision", "PASS", "--note", "目标明确",
        "--command-id", "approve-brief", "--json",
    ]
    for artifact_id in artifact_ids:
        approve_args.extend(["--artifact-id", artifact_id])
    approved = run_cli(*approve_args)
    assert approved.returncode == 0, approved.stderr
    assert json_stdout(approved)["data"]["current_phase"] == "SCRIPT_DRAFT"


def test_minor_fix_creates_open_repair_and_never_advances(tmp_path):
    project, artifact_id = project_with_script_review_artifact(tmp_path)
    result = run_cli(
        "approve", "--project", str(project), "--gate", "SCRIPT_GATE", "--scope", "episode",
        "--scope-id", "ep001", "--artifact-id", artifact_id, "--decision", "MINOR_FIX",
        "--note", "压缩第二场台词", "--command-id", "script-minor", "--json",
    )
    body = json_stdout(result)["data"]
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
        "--result-root", str(tmp_path / "outside"), "--command-id", "complete-writer", "--json",
    )
    assert result.returncode == 5
    assert json_stdout(result)["error_code"] in {"TASK_PACKET_STALE", "CONFLICT"}
```

The helper functions create only valid local JSON/Markdown files; they do not fabricate images or videos.
`initialized_episode` calls Task 1 `project-init` and `episode-init`. `write_approved_brief_sources` writes the eight required brief keys with an empty `open_questions` list. `project_with_script_review_artifact` completes PROJECT_GATE plus writer and script-review stages, then returns the script-review artifact ID. `prepared_writer_stage` returns the packet path emitted by `stage-prepare`. `mutate_registered_brief` changes the registered brief bytes after preparation so the locked hash check must fail.

- [ ] **Step 2: Run Task 2 tests and confirm missing handlers fail**

Run `python -m pytest tests/test_discussion_and_stages.py -q`.

Expected: FAIL because discussion, stage, approval, and repair services are absent.

- [ ] **Step 3: Implement versioned discussions and briefs**

`record_discussion` and `record_decision` copy their source into versioned destinations under `discussions/{scope_type}/{scope_id}/` and `discussions/decisions/`. `create_brief` requires non-empty Markdown plus JSON with `logline`, `audience`, `genre`, `visual_style`, `aspect_ratio`, `target_duration_seconds`, `prohibitions`, and `open_questions`; it rejects non-empty `open_questions` before `PROJECT_GATE` PASS. Register both files as artifacts with input hashes pointing to relevant discussion/decision artifacts.

Use artifact destinations exactly:

```python
def next_versioned_path(root: Path, directory: str, stem: str, suffix: str, existing_versions: set[int]) -> str:
    version = max(existing_versions, default=0) + 1
    return f"{directory}/{stem}.v{version:02d}{suffix}"
```

Project-scoped briefs use `discussions/project/project_brief.vNN.*` and register Markdown/JSON as `PROJECT_BRIEF`/`PROJECT_BRIEF_DATA`. Episode briefs use `episodes/{episode_id}/00_brief/episode_brief.vNN.*` and register them as `EPISODE_BRIEF`/`EPISODE_BRIEF_DATA`. Do not overwrite prior versions.

- [ ] **Step 4: Implement minimal task packets and verified stage completion**

`prepare_stage` supports the following stage contracts in this task:

```python
STAGE_CONTRACTS = {
    "writer": {
        "role": "episode_writer",
        "required_gates": ("PROJECT_GATE",),
        "required_outputs": ("episode_script.md", "script.json"),
        "next_phase": "SCRIPT_REVIEW",
    },
    "script_review": {
        "role": "director_script_reviewer",
        "required_gates": ("PROJECT_GATE",),
        "required_outputs": ("script_review.md", "verified_script.md", "verified_script.json"),
        "next_phase": "SCRIPT_REVIEW",
    },
    "visual": {
        "role": "visual_designer",
        "required_gates": ("SCRIPT_GATE",),
        "required_outputs": ("visual_catalog.json",),
        "next_phase": "VISUAL_DRAFT",
        "required_tool": "imagegen_or_manual_import",
    },
}
```

Write `task_packets/{run_id}/task.json` containing `run_id`, `stage`, `role`, `scope`, `allowed_input_paths`, `allowed_output_root`, `locked_input_hashes`, `required_outputs`, `required_tool`, and `created_at`. Allowed paths are project-relative and must resolve beneath the project root. The output root is `staging/agent-runs/{run_id}`.

`complete_stage` rejects a result root different from the packet output root, missing required files, extra files outside declared output patterns, changed locked hashes, and a reused `run_id` with different output hashes. It registers outputs with `producer_run_id`, records an `AGENT_RUN_RECORDED` event, and advances only to the review phase named by the contract. It records local evidence but never claims cryptographic proof of remote model identity.

Map stage outputs to artifact types exactly:

```python
OUTPUT_ARTIFACT_TYPES = {
    "writer": {"episode_script.md": "SCRIPT", "script.json": "SCRIPT_DATA"},
    "script_review": {
        "script_review.md": "SCRIPT_REVIEW",
        "verified_script.md": "SCRIPT",
        "verified_script.json": "SCRIPT_DATA",
    },
    "visual": {"visual_catalog.json": "VISUAL_CATALOG"},
}
```

Any additional visual files declared by `visual_catalog.json` are registered as `VISUAL_ASSET`; unreferenced attempt files remain only in the run evidence directory.

- [ ] **Step 5: Implement eight gates and repair lifecycle**

Use this exact gate prerequisite table:

```python
GATE_RULES = {
    "PROJECT_GATE": {
        "required_type_sets": (
            frozenset({"PROJECT_BRIEF", "PROJECT_BRIEF_DATA"}),
            frozenset({"EPISODE_BRIEF", "EPISODE_BRIEF_DATA"}),
        ),
        "pass_phase": "SCRIPT_DRAFT",
    },
    "SCRIPT_GATE": {"required_type_sets": (frozenset({"SCRIPT", "SCRIPT_REVIEW"}),), "pass_phase": "VISUAL_DRAFT"},
    "VISUAL_GATE": {"required_type_sets": (frozenset({"VISUAL_CATALOG", "VISUAL_ASSET"}),), "pass_phase": "SEGMENT_DRAFT"},
    "SEGMENT_GATE": {"required_type_sets": (frozenset({"SEGMENT_PLAN"}),), "pass_phase": "STORYBOARD_DRAFT"},
    "STORYBOARD_GATE": {"required_type_sets": (frozenset({"STORYBOARD", "ANIMATIC", "STORYBOARD_REVIEW"}),), "pass_phase": "VIDEO_PRODUCTION"},
    "VIDEO_GATE": {"required_type_sets": (frozenset({"RAW_VIDEO", "VIDEO_REVIEW"}),), "pass_phase": "VIDEO_PRODUCTION"},
    "ROUGH_CUT_GATE": {"required_type_sets": (frozenset({"ROUGH_CUT"}),), "pass_phase": "CAPCUT"},
    "FINAL_GATE": {"required_type_sets": (frozenset({"FINAL_VIDEO"}),), "pass_phase": "FINAL_APPROVED"},
}
```

At least one `required_type_sets` member must be a subset of the reviewed artifact types. Extra reviewed artifacts are allowed only when they have the same scope and are current, registered versions.

`record_approval` verifies current artifact hashes, gate scope, required types, open blocking repairs, and gate-specific prerequisites. `PASS` writes `APPROVAL_RECORDED` with status `APPROVED`. `MINOR_FIX` and `MAJOR_FIX` write a non-approved review event plus an `OPEN` repair; `REJECT` marks reviewed artifacts rejected/superseded. All three keep the current phase. Any non-PASS review of hashes covered by an earlier PASS marks that PASS stale. `MAJOR_FIX` and `REJECT` additionally invalidate every transitive downstream artifact/approval; `MINOR_FIX` invalidates only dependents of the artifact version that is later replaced. A submitted repair remains blocking until a new review produces `PASS`; then update it to `VERIFIED`.

On project-scoped `PROJECT_GATE PASS`, emit `PROJECT_CONFIGURED` from the approved structured brief to set `target_audience`, `genre`, and `visual_style`. On episode-scoped PASS, update that episode's `logline` and approved target duration in the event projection. Neither path mutates a prior event or creates narrative defaults.

When a new version supersedes an artifact, use the dependency hashes from Task 1 to emit `APPROVAL_STALE` for only affected approvals. Never mutate prior approval JSON in place.

- [ ] **Step 6: Wire CLI commands and verify Task 2**

Add argparse handlers for `discussion-record`, `discussion-decide`, `brief-create`, `stage-prepare`, `stage-complete`, `approve`, `repair-create`, and `repair-submit`. Require `--note` for every non-PASS decision. Allow repeated `--artifact-id` and return their resolved hashes in JSON.

Run:

```powershell
python -m pytest tests/test_discussion_and_stages.py -q
python -m pytest -q
```

Expected: PASS. Then run `git rev-parse --is-inside-work-tree`; if true, commit with `git add ai_manga_workflow tests && git commit -m "feat: add discussions stages and approval gates"`. Otherwise record the passing commands as the Task 2 checkpoint.

---

