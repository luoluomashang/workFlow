# Segment Production Kernel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a truthful local-file AI manga production workbench that moves from approved discussion and script through canonical visuals, variable-panel sequential storyboards, per-segment Seedance native-audio tasks, real media import, FFmpeg rough cut, CapCut handoff, final approval, and local delivery.

**Architecture:** Replace the legacy linear shot state machine with an event-backed segment production kernel. `events/workflow.jsonl` is the commit log; registries and status files are rebuildable projections, services own workflow rules, and Codex specialist work crosses the repository boundary only through restricted task packets and staged outputs.

**Tech Stack:** Python 3.11+, standard library runtime (`argparse`, `dataclasses`, `enum`, `hashlib`, `json`, `pathlib`, `subprocess`, `uuid`), local FFmpeg/ffprobe, pytest.

## Global Constraints

- Keep the product as a CLI plus local files; do not add a database or GUI.
- Do not integrate Seedance, CapCut, TTS, publishing, or image-generation APIs, SDKs, credentials, upload, polling, or login automation.
- Codex built-in `imagegen` may be used only by a real specialist subagent outside repository code; when unavailable, export a task packet and wait for manual import.
- Every formal visual segment is intended for AI image-to-video; FFmpeg animation is allowed only for the silent technical storyboard animatic.
- A segment duration is greater than 0 and no more than 15 seconds, belongs to the project-configured allowed duration set, and has `1`, `2`, `3`, `4`, `6`, or `9` sequential panels.
- Seedance tasks use native audio-video intent and always prohibit subtitles, readable text, dialogue cards, logos, and watermarks.
- Do not generate SRT and do not add OCR/subtitle large-model QC.
- Preserve all eight human gates and their approved semantics: only `PASS` advances; `MINOR_FIX`, `MAJOR_FIX`, and `REJECT` never approve or advance.
- Do not create legacy migration, directory aliases, command aliases, compatibility shims, or fake project media.
- Use atomic staging, SHA-256 binding, idempotent `command_id`, versioned destinations, short `.project.lock` commits, and event-driven invalidation.
- The current workspace is not a Git repository. Do not initialize Git without user approval. At each task boundary, commit only if `git rev-parse --is-inside-work-tree` succeeds; otherwise report a filesystem checkpoint and continue.
- The approved design is `docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md`; when this plan and the design differ, the design wins.

## File Structure Locked by This Plan

```text
ai_manga_workflow/
├── __init__.py                    package version only
├── cli.py                         argparse surface, JSON/text output, exit-code mapping
├── kernel/
│   ├── __init__.py
│   ├── errors.py                  stable error codes and CommandFailure
│   ├── models.py                  enums and immutable domain records
│   ├── hashing.py                 file/canonical-JSON SHA-256
│   ├── projections.py             pure event reducer and dependency invalidation
│   └── store.py                   lock, staging commit, event append, projection rebuild/validation
└── services/
    ├── __init__.py
    ├── project.py                 initialization, episode creation, status, next action
    ├── discussions.py             discussion/decision/brief artifacts
    ├── stages.py                  task-packet prepare/complete protocol
    ├── approvals.py               gates, approval hashes, repair records
    ├── segments.py                segment-plan validation and continuity
    ├── storyboards.py             sequential-panel contracts and silent animatic
    ├── seedance.py                per-segment task packages and deterministic precheck
    ├── media.py                    ffprobe, normalization, imports, checksums
    └── postproduction.py          rough cut, CapCut package, final import, delivery
tests/
├── helpers.py
├── test_kernel.py
├── test_discussion_and_stages.py
├── test_segments_storyboards_seedance.py
├── test_video_roughcut.py
└── test_delivery_e2e.py
```

The legacy `ai_manga_workflow/commands/` package and legacy flat modules remain unreachable after Task 1 and are deleted in Task 5. This permits each intermediate task to keep a passing suite without maintaining two public CLIs.

**Human resolution (2026-07-23):** Retain the unreachable legacy modules through Tasks 1–4 and delete them in Task 5. Before Task 5, forbidden-content scans are scoped to the new `kernel/`, `services/`, `cli.py`, tests, and project rules; Task 5 performs the full-package scan after deletion.

---

### Task 1: Event-Backed Kernel, Neutral Scaffolding, and Truthful CLI

**Deliverable:** A new project and episode can be initialized without sample story/media, every mutation is represented by a hash-chained event, status is rebuilt from events, and the base CLI has stable JSON/text errors.

**Files:**

- Create: `ai_manga_workflow/kernel/__init__.py`
- Create: `ai_manga_workflow/kernel/errors.py`
- Create: `ai_manga_workflow/kernel/models.py`
- Create: `ai_manga_workflow/kernel/hashing.py`
- Create: `ai_manga_workflow/kernel/projections.py`
- Create: `ai_manga_workflow/kernel/store.py`
- Create: `ai_manga_workflow/services/__init__.py`
- Create: `ai_manga_workflow/services/project.py`
- Create: `tests/helpers.py`
- Create: `tests/test_kernel.py`
- Modify: `ai_manga_workflow/cli.py`
- Modify: `agent.md`
- Delete: `tests/test_cli_init_project.py`
- Delete: `tests/test_csv_contracts.py`
- Delete: `tests/test_director_precheck.py`
- Delete: `tests/test_external_asset_imports.py`
- Delete: `tests/test_generators.py`
- Delete: `tests/test_manifests.py`
- Delete: `tests/test_new_episode.py`
- Delete: `tests/test_publish_pack.py`
- Delete: `tests/test_review_gates.py`
- Delete: `tests/test_roughcut_ffmpeg.py`
- Delete: `tests/test_sample_project.py`
- Delete: `tests/test_seedance_pack.py`
- Delete: `tests/test_series_planning.py`
- Delete: `tests/test_strict_series_validation.py`
- Delete: `tests/test_workflow_states.py`

**Interfaces:**

- Produces: `ProjectStore.initialize(root: Path, project: ProjectManifest, command_id: str, actor: str) -> ProjectStore`
- Produces: `ProjectStore.commit(command_id: str, actor: str, drafts: Sequence[EventDraft], files: Sequence[PreparedFile] = (), expected_hashes: Mapping[str, str] | None = None) -> list[WorkflowEvent]`
- Produces: `ProjectStore.snapshot() -> dict[str, Any]`
- Produces: `ProjectStore.rebuild() -> dict[str, Any]`
- Produces: `ProjectStore.validate() -> ValidationReport`
- Produces: `create_episode(store: ProjectStore, episode_id: str, title: str, target_duration_seconds: float, command_id: str, actor: str) -> CommandResult`
- Produces: `get_status(store: ProjectStore, episode_id: str | None) -> dict[str, Any]`
- Produces: `get_next_action(store: ProjectStore, episode_id: str | None) -> dict[str, Any]`

- [ ] **Step 1: Remove legacy behavioral tests and write the new failing kernel contract**

Create `tests/helpers.py` with a subprocess helper that always passes UTF-8 text and parses JSON only when requested:

```python
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ai_manga_workflow.cli", *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def json_stdout(result: subprocess.CompletedProcess[str]) -> dict:
    assert result.stdout.strip(), result.stderr
    return json.loads(result.stdout)


def init_project(tmp_path: Path, name: str = "p") -> Path:
    root = tmp_path / "projects"
    result = run_cli(
        "project-init", "--root", str(root), "--name", name, "--title", "测试项目",
        "--command-id", f"init-{name}", "--json",
    )
    assert result.returncode == 0, result.stderr
    return root / name
```

Create `tests/test_kernel.py` with these initial tests:

```python
from __future__ import annotations

import json

from tests.helpers import init_project, json_stdout, run_cli


def test_project_init_is_neutral_event_backed_and_idempotent(tmp_path):
    project = init_project(tmp_path)
    assert (project / "project.json").exists()
    assert (project / "events" / "workflow.jsonl").exists()
    assert not (project / "production_brief.md").exists()
    assert not list(project.rglob("*.mp4"))
    assert not list(project.rglob("*.srt"))

    events = [json.loads(line) for line in (project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["event_type"] for event in events] == ["PROJECT_INITIALIZED"]
    assert events[0]["event_hash"]

    again = run_cli(
        "project-init", "--root", str(project.parent), "--name", "p", "--title", "测试项目",
        "--command-id", "init-p", "--json",
    )
    assert again.returncode == 0
    assert len((project / "events" / "workflow.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_episode_init_status_and_rebuild_are_event_derived(tmp_path):
    project = init_project(tmp_path)
    created = run_cli(
        "episode-init", "--project", str(project), "--episode", "ep001", "--title", "第一集",
        "--duration", "90", "--command-id", "ep-1", "--json",
    )
    assert created.returncode == 0, created.stderr
    status = run_cli("status", "--project", str(project), "--episode", "ep001", "--json")
    body = json_stdout(status)
    assert body["episode_id"] == "ep001"
    assert body["current_phase"] == "BRIEF_DRAFT"
    (project / "registry" / "status.json").unlink()
    rebuilt = run_cli("rebuild-status", "--project", str(project), "--json")
    assert rebuilt.returncode == 0, rebuilt.stderr
    assert (project / "registry" / "status.json").exists()


def test_event_hash_tampering_is_reported_with_stable_exit_code(tmp_path):
    project = init_project(tmp_path)
    path = project / "events" / "workflow.jsonl"
    event = json.loads(path.read_text(encoding="utf-8"))
    event["payload"]["title"] = "被改写"
    path.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
    result = run_cli("validate", "--project", str(project), "--json")
    assert result.returncode == 4
    assert json_stdout(result)["error_code"] == "EVENT_HASH_MISMATCH"
```

- [ ] **Step 2: Run the new kernel test to verify the old CLI fails**

Run:

```powershell
python -m pytest tests/test_kernel.py -q
```

Expected: FAIL because `project-init`, `episode-init`, and the event-backed files do not exist.

- [ ] **Step 3: Implement stable errors, exact enums, and immutable records**

In `kernel/errors.py`, define exit codes once and make CLI payloads deterministic:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


EXIT_BY_CODE = {
    "INVALID_INPUT": 2,
    "INVALID_SEGMENT_DURATION": 2,
    "INVALID_PANEL_COUNT": 2,
    "INVALID_STORYBOARD_SEQUENCE": 2,
    "GATE_NOT_PASSED": 3,
    "APPROVAL_STALE": 3,
    "REFERENCE_NOT_APPROVED": 3,
    "OPEN_BLOCKING_REPAIR": 3,
    "ARTIFACT_MISSING": 4,
    "ARTIFACT_HASH_MISMATCH": 4,
    "EVENT_HASH_MISMATCH": 4,
    "EVENT_REGISTRY_DIVERGED": 4,
    "MEDIA_PROBE_FAILED": 4,
    "VIDEO_AUDIO_STREAM_MISSING": 4,
    "VIDEO_DURATION_OUT_OF_TOLERANCE": 4,
    "CONFLICT": 5,
    "PROJECT_LOCKED": 5,
    "TASK_PACKET_STALE": 5,
    "OUTPUT_SCOPE_VIOLATION": 5,
    "SEGMENT_MAPPING_CONFLICT": 5,
    "FFMPEG_FAILED": 6,
    "INTERNAL_ERROR": 10,
}


@dataclass(slots=True)
class CommandFailure(Exception):
    error_code: str
    message: str
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def exit_code(self) -> int:
        return EXIT_BY_CODE.get(self.error_code, 10)

    def as_dict(self) -> dict[str, Any]:
        return {"ok": False, "error_code": self.error_code, "message": self.message, "context": self.context}
```

In `kernel/models.py`, implement these exact constants and records; serialize records through `record_to_dict()` so tuples become JSON arrays and paths become strings:

```python
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "2.0"
MAX_SEGMENT_SECONDS = 15.0
PANEL_COUNTS = frozenset({1, 2, 3, 4, 6, 9})

GATE_TYPES = (
    "PROJECT_GATE", "SCRIPT_GATE", "VISUAL_GATE", "SEGMENT_GATE",
    "STORYBOARD_GATE", "VIDEO_GATE", "ROUGH_CUT_GATE", "FINAL_GATE",
)
DECISIONS = ("PASS", "MINOR_FIX", "MAJOR_FIX", "REJECT")
APPROVAL_STATUSES = ("APPROVED", "REVIEWED_NOT_APPROVED", "STALE", "REJECTED", "SUPERSEDED")
AGENT_RUN_STATUSES = ("PREPARED", "COMPLETED", "FAILED", "INVALIDATED")
REPAIR_SEVERITIES = ("MINOR", "MAJOR", "BLOCKER")
SEGMENT_PHASES = (
    "PLANNED", "STORYBOARD_DRAFT", "STORYBOARD_APPROVED", "VIDEO_TASK_PRECHECKED",
    "VIDEO_IMPORTED", "VIDEO_APPROVED", "REPAIRING", "SUPERSEDED",
)
ARTIFACT_STATUSES = ("DRAFT", "VALIDATED", "APPROVED", "STALE", "REJECTED", "SUPERSEDED")
REPAIR_STATUSES = ("OPEN", "IN_PROGRESS", "SUBMITTED", "VERIFIED", "REJECTED", "CANCELLED")

@dataclass(frozen=True, slots=True)
class ProjectManifest:
    project_id: str
    title: str
    format: str
    target_audience: str
    genre: str
    visual_style: str
    default_aspect_ratio: str
    default_resolution: str
    seedance_allowed_durations_seconds: tuple[float, ...]
    video_duration_tolerance_seconds: float
    created_at: str
    updated_at: str
    schema_version: str = SCHEMA_VERSION

@dataclass(frozen=True, slots=True)
class EventDraft:
    event_type: str
    aggregate_type: str
    aggregate_id: str
    payload: dict[str, Any]

@dataclass(frozen=True, slots=True)
class WorkflowEvent:
    event_id: str
    event_type: str
    aggregate_type: str
    aggregate_id: str
    occurred_at: str
    actor: str
    command_id: str
    payload: dict[str, Any]
    previous_event_hash: str
    event_hash: str

@dataclass(frozen=True, slots=True)
class PreparedFile:
    source: Path
    relative_destination: str

@dataclass(frozen=True, slots=True)
class ValidationIssue:
    error_code: str
    message: str
    path: str = ""

@dataclass(frozen=True, slots=True)
class ValidationReport:
    errors: tuple[ValidationIssue, ...]
    warnings: tuple[ValidationIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.errors

@dataclass(frozen=True, slots=True)
class CommandResult:
    message: str
    data: dict[str, Any]


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


def record_to_dict(record: object) -> dict[str, Any]:
    value = _jsonable(asdict(record))
    if not isinstance(value, dict):
        raise TypeError("record_to_dict requires a dataclass record")
    return value
```

Add these exact frozen records in the same file:

```python
@dataclass(frozen=True, slots=True)
class EpisodeManifest:
    episode_id: str
    project_id: str
    episode_number: int
    title: str
    logline: str
    target_duration_seconds: float
    current_phase: str
    active_script_artifact_id: str | None
    segment_order: tuple[str, ...]
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class SegmentManifest:
    segment_id: str
    episode_id: str
    order: int
    time_range: str
    target_duration_seconds: float
    panel_count: int
    story_beats: tuple[str, ...]
    dialogue_intent: str
    audio_intent: dict[str, Any]
    visual_continuity: str
    entry_state: str
    exit_state: str
    active_storyboard_artifact_id: str | None
    active_seedance_task_artifact_id: str | None
    active_raw_video_artifact_id: str | None
    active_approved_video_artifact_id: str | None
    current_phase: str


@dataclass(frozen=True, slots=True)
class ArtifactRecord:
    artifact_id: str
    artifact_type: str
    owner_type: str
    owner_id: str
    version: int
    relative_path: str
    sha256: str
    byte_size: int
    media_metadata: dict[str, Any]
    producer_run_id: str | None
    input_artifact_hashes: tuple[str, ...]
    status: str
    created_at: str


@dataclass(frozen=True, slots=True)
class AgentRunRecord:
    run_id: str
    role: str
    task_type: str
    task_packet_path: str
    allowed_input_paths: tuple[str, ...]
    allowed_output_root: str
    locked_input_hashes: dict[str, str]
    required_outputs: tuple[str, ...]
    started_at: str
    completed_at: str | None
    result_status: str
    output_artifact_hashes: tuple[str, ...]
    validation_report_path: str | None
    notes: str


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    approval_id: str
    gate_type: str
    scope_type: str
    scope_id: str
    decision: str
    reviewed_artifact_hashes: tuple[str, ...]
    reviewer: str
    review_notes: str
    status: str
    created_at: str
    superseded_by: str | None


@dataclass(frozen=True, slots=True)
class RepairTask:
    repair_id: str
    scope_type: str
    scope_id: str
    source_approval_id: str | None
    severity: str
    problem_statement: str
    required_changes: tuple[str, ...]
    locked_unaffected_artifacts: tuple[str, ...]
    status: str
    submitted_artifact_ids: tuple[str, ...]
    created_at: str
    updated_at: str
```

`ProjectManifest.__post_init__` rejects an empty allowed-duration set, values outside `(0, 15]`, and tolerance outside `[0, 2]`. `SegmentManifest.__post_init__` rejects a phase outside `SEGMENT_PHASES`, a panel count outside `PANEL_COUNTS`, or a beat count different from `panel_count`. `ArtifactRecord`, `ApprovalRecord`, `AgentRunRecord`, and `RepairTask` reject statuses/decisions/severities outside the constants above. Store timestamps as `datetime.now(timezone.utc).isoformat(timespec="seconds")`.

- [ ] **Step 4: Implement canonical hashes, event reduction, precise invalidation, and the commit point**

In `kernel/hashing.py`, use compact sorted JSON for stable hashes:

```python
def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def json_sha256(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
```

In `kernel/projections.py`, implement `initial_snapshot() -> dict`, `apply_event(snapshot: dict, event: dict) -> None`, and `reduce_events(events: Iterable[dict]) -> dict`. The projection keys are exactly:

```python
{
    "project": None,
    "episodes": {},
    "segments": {},
    "artifacts": {},
    "approvals": {},
    "repairs": {},
    "agent_runs": {},
    "commands": {},
}
```

Support these event types from the first task: `PROJECT_INITIALIZED`, `PROJECT_CONFIGURED`, `EPISODE_CREATED`, `ARTIFACT_REGISTERED`, `ARTIFACT_SUPERSEDED`, `APPROVAL_RECORDED`, `APPROVAL_STALE`, `REPAIR_RECORDED`, `REPAIR_UPDATED`, `AGENT_RUN_RECORDED`, and `EPISODE_PHASE_SET`. When an artifact is superseded, walk `input_artifact_hashes` transitively and mark only dependent artifacts and approvals `STALE`.

In `kernel/store.py`, implement the `ProjectStore` signatures listed in this task's Interfaces block. `__init__(root: Path)` stores `root.resolve()`; `initialize` rejects a non-empty directory unless the same `command_id` already initialized it.

The `commit` algorithm is exact: resolve every destination beneath `root`; reject an existing different destination; return existing command events when `command_id` is already committed; create `.project.lock` with exclusive creation; re-read events; recheck non-`None` `expected_hashes`; `os.replace` staged files into versioned destinations; append complete one-line events with `previous_event_hash`, compute `event_hash` over all fields except `event_hash`, flush and `os.fsync`; rebuild `registry/artifacts.json`, `approvals.json`, `repairs.json`, `agent_runs.json`, and `status.json` via temp file plus `os.replace`; remove the lock in `finally`. Validation recomputes every event hash/chain, every registered file hash, and each projection from events. A file moved before an uncommitted event is reported as an orphan, never as a registered artifact.

- [ ] **Step 5: Implement neutral initialization, episode directories, status, next action, and the new CLI**

In `services/project.py`, initialization creates only `project.json`, registry/events/discussions/task_packets/staging/reports roots, and the event. `project-init` defaults are `format="ai_manga_drama"`, `target_audience=""`, `genre=""`, `visual_style=""`, `aspect_ratio="9:16"`, `resolution="1080x1920"`, allowed Seedance durations `1,2,3,4,5,6,7,8,9,10,11,12,13,14,15`, and video tolerance `1.0`; expose `--aspect-ratio`, `--resolution`, `--seedance-durations`, and `--video-duration-tolerance` to override the technical values. Project/episode brief approval later fills narrative fields through `PROJECT_CONFIGURED`, without rewriting the original event.

Episode creation makes exactly these directories and records `current_phase = "BRIEF_DRAFT"`:

```python
EPISODE_DIRS = (
    "00_brief", "01_script", "02_segments", "03_visual_assets", "04_storyboards",
    "05_seedance_tasks", "06_videos_raw", "07_videos_approved", "08_rough_cut",
    "09_capcut", "10_final", "11_repairs", "12_delivery",
)
```

It creates no story, CSV sample row, SRT, image, audio, or video. Assign `episode_number` as one plus the highest existing episode number; reject duplicate episode IDs.

Use this exact next-action base mapping, with later tasks extending prerequisites rather than changing meanings:

```python
NEXT_ACTIONS = {
    "BRIEF_DRAFT": "record discussion and create an approved brief",
    "SCRIPT_DRAFT": "prepare the writer stage",
    "SCRIPT_REVIEW": "review the script at SCRIPT_GATE",
    "VISUAL_DRAFT": "prepare canonical visual assets",
    "SEGMENT_DRAFT": "prepare and approve the segment plan",
    "STORYBOARD_DRAFT": "prepare sequential storyboards and animatics",
    "VIDEO_PRODUCTION": "build Seedance tasks and import segment videos",
    "ROUGH_CUT": "build and approve the FFmpeg rough cut",
    "CAPCUT": "finish in CapCut and import final.mp4",
    "FINAL_REVIEW": "review final.mp4 at FINAL_GATE",
    "FINAL_APPROVED": "build the versioned local delivery package",
    "DELIVERED": "no action; delivery is complete",
}
```

Replace `cli.py` with one-level commands named exactly:

```text
project-init, episode-init, discussion-record, discussion-decide, brief-create,
stage-prepare, stage-complete, approve, repair-create, repair-submit,
storyboard-animatic-build, seedance-pack-build, video-import, roughcut-build,
capcut-package, final-import, delivery-build, status, next-action, validate,
rebuild-status
```

Only Task 1 handlers are wired now; commands owned by later tasks are added to argparse when implemented, so help never advertises an unusable command. Every mutation requires `--command-id`; every command accepts `--json` and `--debug`, and applicable mutations accept `--dry-run`. Without `--debug`, unexpected exceptions return `INTERNAL_ERROR` without a traceback; with `--debug`, print the traceback to stderr while preserving exit code `10`. Map `CommandFailure.exit_code` to process exit status and produce one JSON object on stdout in JSON mode.

Update `agent.md` so its product boundary explicitly allows real Codex subagents to use built-in `imagegen`, forbids repository API integration, defines variable sequential panel counts, Seedance native audio-video, no subtitles/SRT, and eight human gates.

- [ ] **Step 6: Run Task 1 tests and full current suite**

Run:

```powershell
python -m pytest tests/test_kernel.py -q
python -m pytest -q
```

Expected: both commands PASS; the full suite contains only the new kernel tests at this checkpoint.

- [ ] **Step 7: Review and checkpoint Task 1**

Run:

```powershell
python -m ai_manga_workflow.cli --help
rg -n "雨夜|再不来单子|subtitles\.srt|select-first-candidate" ai_manga_workflow\kernel ai_manga_workflow\services ai_manga_workflow\cli.py tests agent.md
git rev-parse --is-inside-work-tree
```

Expected: help lists only implemented commands; the scoped `rg` has no matches in the new runtime/tests/rules; unreachable legacy modules remain until Task 5 by the human resolution above; Git currently reports that the directory is not a repository. If Git is available at execution time, commit with `git add ai_manga_workflow tests agent.md && git commit -m "feat: add event-backed production kernel"`.

---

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

### Task 3: Segment Planning, Canonical Visuals, Sequential Storyboards, and Seedance Packages

**Deliverable:** Approved scripts and canonical assets lead to a validated segment plan, variable sequential panels, silent FFmpeg animatics, and one prechecked native-audio Seedance package per segment.

**Files:**

- Create: `ai_manga_workflow/services/segments.py`
- Create: `ai_manga_workflow/services/storyboards.py`
- Create: `ai_manga_workflow/services/seedance.py`
- Create: `tests/test_segments_storyboards_seedance.py`
- Modify: `tests/helpers.py`
- Modify: `ai_manga_workflow/services/stages.py`
- Modify: `ai_manga_workflow/services/approvals.py`
- Modify: `ai_manga_workflow/cli.py`
- Modify: `ai_manga_workflow/kernel/projections.py`

**Interfaces:**

- Consumes: approved `SCRIPT`, `SCRIPT_REVIEW`, `VISUAL_CATALOG`, and `VISUAL_ASSET` artifacts
- Produces: `validate_segment_plan(data: dict, project: dict) -> tuple[SegmentManifest, ...]`
- Produces: `register_segment_plan(store, source, episode_id, command_id, actor) -> CommandResult`
- Produces: `validate_storyboard(data: dict, segment: SegmentManifest, approved_asset_hashes: set[str]) -> None`
- Produces: `build_animatic(store, segment_id, command_id, actor, ffmpeg_bin="ffmpeg") -> CommandResult`
- Produces: `build_seedance_package(store, segment_id, command_id, actor, dry_run=False) -> CommandResult`
- Produces: `precheck_seedance_package(store, segment_id) -> ValidationReport`
- Produces test model: `WorkflowFixture(root: Path, episode_root: Path, store: ProjectStore, manifest: dict, segment: SegmentManifest | None, asset_hashes: set[str])`
- Produces test builders: `write_valid_png_fixture(path: Path) -> Path`, `segment_plan(panel_count: int, beat_count: int, duration: float = 10) -> dict`, `sequential_storyboard(panel_count: int) -> dict`, plus pytest fixtures `approved_visual_project`, `approved_segment_project`, and `prechecked_storyboard_project`, all returning `WorkflowFixture`

- [ ] **Step 1: Write failing tests for segment constraints and sequential-panel semantics**

Cover exact legal values and continuity failures:

```python
@pytest.mark.parametrize("panel_count", [1, 2, 3, 4, 6, 9])
def test_all_approved_panel_counts_validate(approved_visual_project, panel_count):
    plan = segment_plan(panel_count=panel_count, beat_count=panel_count, duration=10)
    assert validate_segment_plan(plan, approved_visual_project.manifest)[0].panel_count == panel_count


@pytest.mark.parametrize("panel_count", [0, 5, 7, 8, 10])
def test_candidate_style_or_illegal_panel_counts_are_rejected(approved_visual_project, panel_count):
    with pytest.raises(CommandFailure) as exc:
        validate_segment_plan(segment_plan(panel_count=panel_count, beat_count=max(panel_count, 1)), approved_visual_project.manifest)
    assert exc.value.error_code == "INVALID_PANEL_COUNT"


def test_storyboard_panels_are_beats_not_candidates(approved_segment_project):
    storyboard = sequential_storyboard(panel_count=3)
    storyboard["panels"][1]["sequence_index"] = 1
    storyboard["panels"][1]["candidate_label"] = "candidate_b"
    with pytest.raises(CommandFailure) as exc:
        validate_storyboard(storyboard, approved_segment_project.segment, approved_segment_project.asset_hashes)
    assert exc.value.error_code == "INVALID_STORYBOARD_SEQUENCE"


def test_seedance_package_has_native_audio_and_hard_text_ban(prechecked_storyboard_project):
    result = build_seedance_package(prechecked_storyboard_project.store, "seg001", "sd-1", "tester")
    package = json.loads(Path(result.data["package_json"]).read_text(encoding="utf-8"))
    assert package["segment_id"] == "seg001"
    assert package["duration_seconds"] <= 15
    assert package["audio_intent"]["mode"] == "native_audio_video"
    prompt = Path(result.data["prompt_path"]).read_text(encoding="utf-8")
    for phrase in ["禁止生成任何字幕", "可读文本", "Logo", "水印"]:
        assert phrase in prompt
    assert not list(Path(result.data["package_root"]).rglob("*.srt"))
```

`WorkflowFixture` is a dataclass in `tests/helpers.py`. `write_valid_png_fixture` base64-decodes a fixed valid 1×1 PNG into a test-only path. `segment_plan` creates one episode with consecutive `order` values, exactly `beat_count` non-empty beats, native-audio intent, and matching entry/exit states. `sequential_storyboard` creates `panel_01` through `panel_N`, unique `sequence_index` values `1..N`, one approved asset hash per panel, and project-relative panel paths. The fixtures advance only through their namesake valid gate using Task 1/2 services. When an approved animatic is required, build it from the valid technical PNGs with real FFmpeg and skip only that fixture when FFmpeg is unavailable; never register arbitrary bytes as image or video media.

- [ ] **Step 2: Run Task 3 tests and confirm they fail**

Run `python -m pytest tests/test_segments_storyboards_seedance.py -q`.

Expected: FAIL because the segment, storyboard, and Seedance services are absent.

- [ ] **Step 3: Add stage contracts for canonical visuals, segment plans, and storyboards**

Extend `STAGE_CONTRACTS` with exact outputs:

```python
{
    "segment_plan": {
        "role": "segment_director",
        "required_gates": ("SCRIPT_GATE", "VISUAL_GATE"),
        "required_outputs": ("segments.json", "segment_review.md"),
        "next_phase": "SEGMENT_DRAFT",
    },
    "storyboard": {
        "role": "storyboard_designer",
        "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
        "required_outputs": ("storyboard.json", "contact_sheet.png"),
        "required_output_globs": ("panels/panel_*.png",),
        "next_phase": "STORYBOARD_DRAFT",
        "required_tool": "imagegen_or_manual_import",
    },
    "storyboard_review": {
        "role": "storyboard_director",
        "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
        "required_outputs": ("storyboard_review.md",),
        "next_phase": "STORYBOARD_DRAFT",
    },
    "seedance_review": {
        "role": "seedance_prompt_director",
        "required_gates": ("STORYBOARD_GATE",),
        "required_outputs": ("generation_feasibility.md",),
        "next_phase": "VIDEO_PRODUCTION",
    },
}
```

Visual stage completion validates `visual_catalog.json` entries with `asset_id`, `asset_type`, `canonical_file`, `fixed_traits`, `variable_traits`, `forbidden_drift`, and `applicable_segments`. It registers one canonical version per asset. Files under the run's `attempts/` directory may be retained as run evidence but are not registered as user-selectable artifacts.

Map `segments.json` to `SEGMENT_PLAN`, `segment_review.md` to `SEGMENT_REVIEW`, `storyboard.json` to `STORYBOARD`, `contact_sheet.png` to `STORYBOARD_CONTACT_SHEET`, each `panels/panel_*.png` to `STORYBOARD_PANEL`, `storyboard_review.md` to `STORYBOARD_REVIEW`, and `generation_feasibility.md` to `SEEDANCE_FEASIBILITY`.

- [ ] **Step 4: Implement segment plan validation and dependency registration**

Require `segments.json` to contain `episode_id` and ordered `segments`. Each item must contain:

```text
segment_id, order, target_duration_seconds, panel_count, story_beats,
dialogue_intent, audio_intent, visual_continuity, entry_state, exit_state,
character_asset_ids, location_asset_ids, prop_asset_ids
```

Reject duplicate IDs/orders, gaps in order, duration not in `seedance_allowed_durations_seconds`, duration above 15, illegal panel counts, beat count mismatch, unknown/unapproved assets, and adjacent `exit_state`/`entry_state` mismatches. Register the plan plus individual segment projections only after the whole file validates. `SEGMENT_GATE` reviews the complete plan artifact, so partial plans cannot pass.

The panel recommendation helper is deterministic and advisory:

```python
def recommend_panel_count(beat_count: int) -> int:
    for allowed in (1, 2, 3, 4, 6, 9):
        if beat_count <= allowed:
            return allowed
    raise CommandFailure("INVALID_INPUT", "More than nine beats must be split into multiple segments")
```

- [ ] **Step 5: Validate sequential storyboards and build a real silent animatic**

`storyboard.json` has one panel per beat and requires `panel_id`, `sequence_index`, `story_beat`, `composition`, `character_positions`, `action`, `expression`, `camera_intent`, `continuity_state`, `visual_asset_hashes`, and `image_path`. Reject any `candidate_label`, duplicate/missing sequence index, image outside the storyboard root, wrong panel count, or unapproved asset hash.

`build_animatic` uses each panel in order and generates `04_storyboards/{segment_id}/animatic.mp4` with no audio stream. Write a concat file with durations summing to the segment target and run:

```python
command = [
    ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path),
    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
    "-r", "24", "-an", "-c:v", "libx264", str(output_path),
]
```

Capture argv, return code, stdout/stderr, input hashes, and output hash in `reports/ffmpeg/{run_id}.json`. A nonzero return code raises `FFMPEG_FAILED`, leaves no registered animatic, and does not advance. `STORYBOARD_GATE` requires the storyboard, animatic, and storyboard-review artifacts for the same scope.

A segment-scoped `STORYBOARD_GATE PASS` approves only that segment. An episode-scoped PASS requires valid storyboard, animatic, and review artifacts for every active ordered segment and records all reviewed hashes in one approval. In either form, Seedance package creation checks the current segment's hash-bound approval; an episode approval cannot hide a missing segment artifact.

- [ ] **Step 6: Build and precheck one Seedance package per segment**

Write these files under `05_seedance_tasks/{segment_id}/`: `segment.json`, `prompt.md`, `references.csv`, `continuity.md`, `operator_guide.md`, and `precheck.json`. The package references approved hashes, not a selected grid cell. `prompt.md` orders content as narrative goal, anchors, timed performance, camera, native audio, continuity, then hard negatives.

Use this exact hard-negative constant and test it as a substring:

```python
NO_TEXT_CONSTRAINT = (
    "禁止生成任何字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印；"
    "画面内不得出现可读文本。"
)
```

Deterministic precheck verifies all six files, duration, segment/storyboard hash, reference existence/hash, sequential panel mapping, `audio_intent.mode == "native_audio_video"`, non-empty dialogue/environment/SFX/music intent fields, and the exact hard-negative constant. It records `VIDEO_TASK_PRECHECKED` only when all checks pass. The external operator guide explicitly states that the CLI does not submit to Seedance.

- [ ] **Step 7: Wire CLI and verify Task 3**

Add `storyboard-animatic-build` and `seedance-pack-build`; segment and visual/storyboard registration remains through `stage-complete`. Run:

```powershell
python -m pytest tests/test_segments_storyboards_seedance.py -q
python -m pytest -q
```

Expected: PASS. Run `rg -n -i "selected_cell|candidate|select-first|subtitles\.srt" ai_manga_workflow/kernel ai_manga_workflow/services tests`; expected no runtime contract that treats panels as candidates and no SRT generation. If Git is available, commit with `git add ai_manga_workflow tests && git commit -m "feat: add segment storyboard and Seedance workflow"`.

---

### Task 4: Real Video Import, Per-Segment Review/Repair, FFmpeg Rough Cut, and CapCut Handoff

**Deliverable:** Real Seedance clips with native audio are probed and bound to one segment, reviewed independently, repaired by version, concatenated by an actual FFmpeg run, and packaged for manual CapCut editing without SRT.

**Files:**

- Create: `ai_manga_workflow/services/media.py`
- Create: `ai_manga_workflow/services/postproduction.py`
- Create: `tests/test_video_roughcut.py`
- Modify: `tests/helpers.py`
- Modify: `ai_manga_workflow/services/stages.py`
- Modify: `ai_manga_workflow/services/approvals.py`
- Modify: `ai_manga_workflow/cli.py`
- Modify: `ai_manga_workflow/kernel/errors.py`

**Interfaces:**

- Consumes: prechecked Seedance package, approved storyboard, project media settings, approvals/repairs
- Produces: `probe_media(path: Path, ffprobe_bin="ffprobe") -> MediaProbe`
- Produces: `import_segment_video(store, segment_id, source, command_id, actor, ffprobe_bin="ffprobe") -> CommandResult`
- Produces: `build_roughcut(store, episode_id, command_id, actor, ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe") -> CommandResult`
- Produces: `build_capcut_package(store, episode_id, command_id, actor) -> CommandResult`
- Produces test helpers: `make_av_clip(path: Path, duration: float = 1.0, color: str = "red") -> Path`, `make_silent_clip(path: Path, duration: float = 1.0) -> Path`, plus pytest fixtures `prechecked_video_project` and `two_segment_project` returning `WorkflowFixture`

- [ ] **Step 1: Add real technical-media helpers and failing import/rough-cut tests**

Extend `tests/helpers.py` with a test-only generator:

```python
def make_av_clip(path: Path, duration: float = 1.0, color: str = "red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=160x284:r=24:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    return path


def make_silent_clip(path: Path, duration: float = 1.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=black:s=160x284:r=24:d={duration}",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    return path
```

Mark FFmpeg tests with `pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")`. Test:

```python
def test_video_import_requires_real_audio_and_does_not_approve(prechecked_video_project, tmp_path):
    silent = make_silent_clip(tmp_path / "silent.mp4")
    rejected = run_cli(
        "video-import", "--project", str(prechecked_video_project.root), "--segment", "seg001",
        "--source", str(silent), "--command-id", "raw-1", "--json",
    )
    assert rejected.returncode == 4
    assert json_stdout(rejected)["error_code"] == "VIDEO_AUDIO_STREAM_MISSING"
    good = make_av_clip(tmp_path / "good.mp4")
    imported = run_cli(
        "video-import", "--project", str(prechecked_video_project.root), "--segment", "seg001",
        "--source", str(good), "--command-id", "raw-2", "--json",
    )
    assert imported.returncode == 0, imported.stderr
    assert json_stdout(imported)["data"]["segment_phase"] == "VIDEO_IMPORTED"


def test_missing_or_unapproved_segment_blocks_roughcut(two_segment_project):
    result = run_cli(
        "roughcut-build", "--project", str(two_segment_project.root), "--episode", "ep001",
        "--command-id", "rough-1", "--json",
    )
    assert result.returncode == 3
    assert json_stdout(result)["error_code"] == "GATE_NOT_PASSED"
    assert not (two_segment_project.episode_root / "08_rough_cut" / "rough_cut.mp4").exists()
```

`prechecked_video_project` creates one valid segment whose Seedance package has passed deterministic precheck but has no imported clip. `two_segment_project` creates two ordered segments, imports and approves only `seg001`, and leaves `seg002` unapproved so `roughcut-build` must fail before launching FFmpeg.

- [ ] **Step 2: Run Task 4 tests and confirm missing media services fail**

Run `python -m pytest tests/test_video_roughcut.py -q`.

Expected: FAIL because video import and real rough-cut execution are absent.

- [ ] **Step 3: Implement ffprobe metadata and atomic single-segment imports**

Define:

```python
@dataclass(frozen=True, slots=True)
class MediaProbe:
    duration_seconds: float
    width: int
    height: int
    frame_rate: str
    video_codec: str
    audio_codec: str
    audio_sample_rate: int
    has_video: bool
    has_audio: bool
```

Run `ffprobe -v error -show_streams -show_format -of json SOURCE`; nonzero/invalid JSON raises `MEDIA_PROBE_FAILED`. `import_segment_video` requires a prechecked active Seedance task, one video stream, one audio stream, target duration within the project `video_duration_tolerance_seconds`, and a segment without another active different import unless the segment has an open repair. Copy first to `staging/imports/{command_id}`, compute SHA-256, then commit to `06_videos_raw/{segment_id}/{segment_id}.vNN{suffix}`. Same segment+same hash is idempotent; same segment+different hash creates a new version and makes the prior version/downstream rough cut stale.

Generate `video_review.json` with first/last frame paths, metadata, task/storyboard links, and empty issue fields using deterministic FFmpeg frame extraction. This is a review aid, not automatic aesthetic approval. `VIDEO_GATE` is always segment-scoped and requires `RAW_VIDEO` plus `VIDEO_REVIEW` for that exact segment.

- [ ] **Step 4: Enforce per-segment repair versions and all-segment readiness**

Add the `video_review` stage contract:

```python
"video_review": {
    "role": "video_review_director",
    "required_gates": ("STORYBOARD_GATE",),
    "required_outputs": ("video_review.md",),
    "next_phase": "VIDEO_PRODUCTION",
}
```

`VIDEO_GATE PASS` sets only that segment to `VIDEO_APPROVED`. `MINOR_FIX`/`MAJOR_FIX` sets it to `REPAIRING`, creates one repair bound to the rejected video hash, and leaves all other segment approvals unchanged. `repair-submit` for a video requires a new imported artifact ID; it never marks the repair verified. A later `VIDEO_GATE PASS` verifies that repair and supersedes the old active video. Episode readiness is true only when the ordered active segment set exactly equals the set of segment-scoped valid `VIDEO_GATE PASS` approvals.

- [ ] **Step 5: Execute a real normalized FFmpeg rough cut**

`build_roughcut` first rejects missing/duplicate segment orders, stale approvals, open blocking repairs, unreadable media, and any segment not `VIDEO_APPROVED`. Normalize each approved clip into the run staging directory using project resolution and 24 fps:

```python
normalize = [
    ffmpeg_bin, "-y", "-i", str(source),
    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p",
    "-c:v", "libx264", "-c:a", "aac", "-ar", "48000", "-ac", "2", str(normalized),
]
```

Concatenate normalized clips with FFmpeg concat demuxer, probe the result, and register only a nonzero, decodable `08_rough_cut/rough_cut.vNN.mp4`. Write `roughcut_run.json` containing ordered input IDs/hashes, exact argv arrays, return codes, captured logs, output probe, and output hash. Do not reference subtitles or SRT. The command leaves episode phase `ROUGH_CUT` until `ROUGH_CUT_GATE PASS`.

- [ ] **Step 6: Build a deterministic CapCut handoff without subtitle artifacts**

After valid `ROUGH_CUT_GATE PASS`, `build_capcut_package` creates versioned `09_capcut/package.vNN/` containing approved segment clips, rough-cut reference, `segment_order.json`, `edit_notes.md`, `locked_hashes.json`, and `import_checklist.md`. `edit_notes.md` says subtitles are created and styled in CapCut. Reject any `.srt` file in the package. Register the package manifest as `CAPCUT_PACKAGE`; do not claim CapCut import or editing has occurred.

- [ ] **Step 7: Wire CLI and verify Task 4**

Add `video-import`, `roughcut-build`, and `capcut-package` handlers. Run:

```powershell
python -m pytest tests/test_video_roughcut.py -q
python -m pytest -q
```

Expected: PASS, with FFmpeg integration tests skipped only when binaries are genuinely unavailable. Run `rg -n -i "subtitles\.srt|select.*candidate|audio-subtitle" ai_manga_workflow/kernel ai_manga_workflow/services`; expected no matches. If Git is available, commit with `git add ai_manga_workflow tests && git commit -m "feat: add video review roughcut and CapCut handoff"`.

---

### Task 5: Final Import, Delivery, Recovery, Legacy Removal, Documentation, and End-to-End Proof

**Deliverable:** A CapCut final is genuinely imported, approved, and delivered with checksums; validation/rebuild recover projections and expose orphans; all legacy workflow code/assets are removed; the complete workflow passes one end-to-end test.

**Files:**

- Create: `tests/test_delivery_e2e.py`
- Modify: `tests/helpers.py`
- Modify: `ai_manga_workflow/services/postproduction.py`
- Modify: `ai_manga_workflow/services/media.py`
- Modify: `ai_manga_workflow/services/project.py`
- Modify: `ai_manga_workflow/kernel/store.py`
- Modify: `ai_manga_workflow/kernel/projections.py`
- Modify: `ai_manga_workflow/cli.py`
- Modify: `ai_manga_workflow/__init__.py`
- Modify: `pyproject.toml`
- Modify: `README.md`
- Modify: `agent.md`
- Delete: `ai_manga_workflow/commands/`
- Delete: `ai_manga_workflow/agent_runs.py`
- Delete: `ai_manga_workflow/constants.py`
- Delete: `ai_manga_workflow/csv_contracts.py`
- Delete: `ai_manga_workflow/domain.py`
- Delete: `ai_manga_workflow/manifests.py`
- Delete: `ai_manga_workflow/prechecks.py`
- Delete: `ai_manga_workflow/scaffolder.py`
- Delete: `ai_manga_workflow/seedance.py`
- Delete: `ai_manga_workflow/series_contracts.py`
- Delete: `ai_manga_workflow/templates.py`
- Delete: `ai_manga_workflow/validators.py`
- Delete: `ai_manga_workflow/workflow.py`
- Delete: `sample_projects/`
- Delete: `docs/ai_manga_drama_codex_workflow.md`
- Delete: `docs/ai_manga_drama_goal_design_dev_manual.md`
- Delete: `docs/superpowers/plans/2026-07-05-series-seedance-workflow.md`
- Delete: `docs/superpowers/specs/2026-07-05-series-seedance-workflow-design.md`

**Interfaces:**

- Consumes: valid `ROUGH_CUT_GATE PASS`, versioned CapCut package, ffprobe, event-backed store
- Produces: `import_final_video(store, episode_id, source, command_id, actor, ffprobe_bin="ffprobe") -> CommandResult`
- Produces: `build_delivery(store, episode_id, command_id, actor) -> CommandResult`
- Produces: final `validate` and `rebuild-status` recovery behavior
- Produces test helpers: `approve_gate(project: Path, gate: str, scope: str, scope_id: str, artifact_ids: Sequence[str], command_id: str) -> subprocess.CompletedProcess[str]`, `remove_projection_files(project: Path) -> None`, `execute_complete_two_segment_workflow(tmp_path: Path) -> Path`, and pytest fixture `capcut_ready_project: WorkflowFixture`

- [ ] **Step 1: Write failing final/delivery and full workflow tests**

Test that a filename never substitutes for a valid import/approval:

```python
def test_delivery_requires_imported_hash_bound_final_pass(capcut_ready_project, tmp_path):
    final_dir = capcut_ready_project.episode_root / "10_final"
    final_dir.mkdir(parents=True, exist_ok=True)
    (final_dir / "final.mp4").write_bytes(b"not a video")
    blocked = run_cli(
        "delivery-build", "--project", str(capcut_ready_project.root), "--episode", "ep001",
        "--command-id", "delivery-early", "--json",
    )
    assert blocked.returncode == 3
    assert json_stdout(blocked)["error_code"] == "GATE_NOT_PASSED"

    real_final = make_av_clip(tmp_path / "capcut-final.mp4", duration=2.0, color="blue")
    imported = run_cli(
        "final-import", "--project", str(capcut_ready_project.root), "--episode", "ep001",
        "--source", str(real_final), "--command-id", "final-1", "--json",
    )
    assert imported.returncode == 0, imported.stderr
    final_id = json_stdout(imported)["data"]["artifact_id"]
    approved = approve_gate(capcut_ready_project.root, "FINAL_GATE", "episode", "ep001", [final_id], "final-pass")
    assert approved.returncode == 0, approved.stderr
    delivered = run_cli(
        "delivery-build", "--project", str(capcut_ready_project.root), "--episode", "ep001",
        "--command-id", "delivery-1", "--json",
    )
    assert delivered.returncode == 0, delivered.stderr
    manifest = json_stdout(delivered)["data"]["delivery_manifest"]
    assert Path(manifest).exists()
    assert (Path(manifest).parent / "SHA256SUMS").exists()


def test_complete_workflow_is_truthful_and_rebuildable(tmp_path):
    project = execute_complete_two_segment_workflow(tmp_path)
    before = json_stdout(run_cli("status", "--project", str(project), "--episode", "ep001", "--json"))
    assert before["current_phase"] == "DELIVERED"
    assert before["segments"] == {"seg001": "VIDEO_APPROVED", "seg002": "VIDEO_APPROVED"}
    remove_projection_files(project)
    rebuilt = run_cli("rebuild-status", "--project", str(project), "--json")
    assert rebuilt.returncode == 0, rebuilt.stderr
    after = json_stdout(run_cli("status", "--project", str(project), "--episode", "ep001", "--json"))
    assert after == before
    assert run_cli("validate", "--project", str(project), "--json").returncode == 0
```

`execute_complete_two_segment_workflow` must exercise all eight gates, two segment videos, one single-segment repair, real FFmpeg rough cut, CapCut package, final import, final approval, and delivery. Specialist artifacts are created as local staged fixtures matching task contracts; the test records them as fixture outputs and never claims a real subagent/imagegen run.
`approve_gate` builds repeated `--artifact-id` arguments and always supplies a non-empty review note. `remove_projection_files` deletes only the five JSON files under the test project's `registry/`. `capcut_ready_project` executes through `ROUGH_CUT_GATE PASS` and `capcut-package`, with no file in `10_final/`. The end-to-end builder uses `make_av_clip` for every video, the valid PNG helper for visual fixtures, unique command IDs for every mutation, and the public CLI for every user-visible transition.

- [ ] **Step 2: Run Task 5 tests and confirm final commands fail**

Run `python -m pytest tests/test_delivery_e2e.py -q`.

Expected: FAIL because final import and delivery are not implemented.

- [ ] **Step 3: Implement real final import, FINAL_GATE transition, and delivery checksums**

`final-import` requires a valid `ROUGH_CUT_GATE PASS` and a registered CapCut package, probes video and audio, stages/copies to `10_final/final.vNN.mp4`, computes SHA-256, and registers `FINAL_VIDEO`. It sets episode phase `FINAL_REVIEW`; it does not approve or deliver.

Change `FINAL_GATE PASS` to set phase `FINAL_APPROVED`. `build_delivery` requires a current hash-bound `FINAL_GATE PASS`, no open blocking repairs, and a readable final whose hash matches the registry. It creates `12_delivery/delivery.vNN/` with `final.mp4`, `delivery_manifest.json`, and `SHA256SUMS`. The manifest includes project/episode IDs, source artifact ID/hash, media metadata, approval ID, build command ID, created time, and relative filenames. After registering `DELIVERY_PACKAGE`, set phase `DELIVERED`.

If the final changes, emit stale events for the previous final approval and delivery. Never overwrite an earlier delivery version.

- [ ] **Step 4: Complete validation, recovery, and dry-run behavior**

`validate` reports all of these deterministically with stable codes and paths: broken event chain, invalid JSON line, projection divergence, missing registered file, file hash mismatch, approval hash mismatch/staleness, duplicate active artifact version, stale task-packet input, segment ordering/continuity errors, invalid media metadata, open blocking repair, and orphan files in staging or versioned destination roots.

`rebuild-status` first validates the event chain, then atomically regenerates all five registry files; it never infers success from unregistered files. `--dry-run` for import/build/approval commands runs preflight and returns the planned destinations/events without copying, appending events, or touching projections. Add tests asserting event count and file tree are unchanged after dry run.

- [ ] **Step 5: Remove the legacy implementation and stale sample artifacts**

Delete every path listed in this task's Files section. Before deletion, verify that `cli.py`, `kernel/`, `services/`, and new tests have no imports from the legacy paths:

```powershell
rg -n "ai_manga_workflow\.(commands|agent_runs|constants|csv_contracts|domain|manifests|prechecks|scaffolder|seedance|series_contracts|templates|validators|workflow)" ai_manga_workflow tests
```

Expected: no matches. Keep `docs/references/`, the approved 2026-07-22 design, and this plan. Do not delete user-created projects outside the repository's `sample_projects/` fixture directory.

- [ ] **Step 6: Rewrite operator documentation and the manual specialist smoke workflow**

Rewrite `README.md` around the new commands and the eight gates. Include one neutral command sequence with `--command-id`, the numbered episode directory map, JSON/error conventions, FFmpeg prerequisites, Seedance manual export/import, CapCut manual handoff, recovery commands, and the statement that no external API is integrated.

Document the manual imagegen smoke procedure without making it part of pytest:

```text
1. Run stage-prepare for visual or storyboard work.
2. Main Codex agent dispatches a real specialist subagent with only task.json inputs.
3. Specialist calls built-in imagegen when available and writes only allowed_output_root.
4. Main agent verifies required outputs and runs stage-complete.
5. If imagegen is unavailable, stop after task-packet export and import manually created files; never create synthetic stand-ins.
```

Update package version to `0.2.0`. Ensure `agent.md` matches the final design and names all eight gates, sequential panel values, Seedance native audio, and no-SRT rule.

- [ ] **Step 7: Run complete verification and inspect the deliverable surface**

Run:

```powershell
python -m pytest -q
python -m ai_manga_workflow.cli --help
rg -n -i "selected_cell|select-first-candidate|subtitles\.srt|audio-subtitle-pack|publish-pack|jimeng" ai_manga_workflow tests README.md agent.md
rg --files ai_manga_workflow tests docs/superpowers | Sort-Object
```

Expected: all tests PASS; help lists the complete new command surface; the legacy-term scan has no matches except historical words inside the approved design when the scan is intentionally expanded to that file; file listing contains no legacy command package or old 2026-07-05 design/plan.

Run `git rev-parse --is-inside-work-tree`. If true, commit with:

```powershell
git add ai_manga_workflow tests README.md agent.md pyproject.toml docs
git add -u sample_projects
git commit -m "feat: complete segment production workflow"
```

If false, do not initialize Git; report the full verification output and changed/deleted path summary as the final filesystem checkpoint.

## Spec Coverage Matrix

| Approved design area | Implemented by |
| --- | --- |
| Local CLI/file architecture, manifests, event truth, atomic writes, hashes, status | Task 1 |
| Discussion, brief, real specialist task packets, human approvals, repairs | Task 2 |
| Canonical visual assets, 15-second segments, variable sequential panels, silent animatic, Seedance prompts | Task 3 |
| Native-audio video import, per-segment review/repair, real FFmpeg rough cut, CapCut handoff | Task 4 |
| Final import, final gate, delivery, recovery, dry-run, cleanup, docs, end-to-end proof | Task 5 |
| No migration/API/TTS/SRT/OCR/candidate-selection behavior | Global constraints plus Tasks 1, 3, 4, and 5 |

## Final Acceptance Command

After all five tasks, run:

```powershell
python -m pytest -q
```

The implementation is complete only when the full suite passes and the Task 5 end-to-end test proves the event log can rebuild the same delivered status without relying on unregistered files.
