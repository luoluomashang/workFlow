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
    "ARTIFACT_ORPHAN": 4,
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
