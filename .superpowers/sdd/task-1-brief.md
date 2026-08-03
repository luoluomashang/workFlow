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

Expected: help lists only implemented commands; the scoped `rg` has no matches in the new runtime/tests/rules; unreachable legacy modules remain until Task 5 by explicit human resolution on 2026-07-23; Git currently reports that the directory is not a repository. If Git is available at execution time, commit with `git add ai_manga_workflow tests agent.md && git commit -m "feat: add event-backed production kernel"`.

---

