from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import isfinite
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

    def __post_init__(self) -> None:
        durations = self.seedance_allowed_durations_seconds
        if not durations or any(
            not isfinite(value) or value <= 0 or value > MAX_SEGMENT_SECONDS
            for value in durations
        ):
            raise ValueError("seedance_allowed_durations_seconds must contain finite values in (0, 15]")
        if (
            not isfinite(self.video_duration_tolerance_seconds)
            or not 0 <= self.video_duration_tolerance_seconds <= 2
        ):
            raise ValueError("video_duration_tolerance_seconds must be finite and in [0, 2]")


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
    rhythm_plan: tuple[dict[str, Any], ...]
    dialogue_intent: str
    visual_continuity: str
    entry_state: str
    exit_state: str
    active_storyboard_artifact_id: str | None
    active_seedance_task_artifact_id: str | None
    active_raw_video_artifact_id: str | None
    active_approved_video_artifact_id: str | None
    current_phase: str
    full_auto_redraws_used: int = 0
    panel_auto_redraws_used: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 0 < self.target_duration_seconds <= MAX_SEGMENT_SECONDS:
            raise ValueError("target duration must be in (0, 15]")
        if self.current_phase not in SEGMENT_PHASES:
            raise ValueError(f"invalid segment phase: {self.current_phase}")
        if self.panel_count not in PANEL_COUNTS:
            raise ValueError(f"invalid panel count: {self.panel_count}")
        if len(self.story_beats) != self.panel_count:
            raise ValueError("story beat count must equal panel_count")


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
    input_artifact_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in ARTIFACT_STATUSES:
            raise ValueError(f"invalid artifact status: {self.status}")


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

    def __post_init__(self) -> None:
        if self.result_status not in AGENT_RUN_STATUSES:
            raise ValueError(f"invalid agent run status: {self.result_status}")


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
    reviewed_artifact_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.gate_type not in GATE_TYPES:
            raise ValueError(f"invalid gate type: {self.gate_type}")
        if self.decision not in DECISIONS:
            raise ValueError(f"invalid approval decision: {self.decision}")
        if self.status not in APPROVAL_STATUSES:
            raise ValueError(f"invalid approval status: {self.status}")
        if self.status == "APPROVED" and self.decision != "PASS":
            raise ValueError("APPROVED requires PASS decision")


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

    def __post_init__(self) -> None:
        if self.severity not in REPAIR_SEVERITIES:
            raise ValueError(f"invalid repair severity: {self.severity}")
        if self.status not in REPAIR_STATUSES:
            raise ValueError(f"invalid repair status: {self.status}")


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
