from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.models import (
    CommandResult,
    EpisodeManifest,
    EventDraft,
    ProjectManifest,
    record_to_dict,
)
from ai_manga_workflow.kernel.projections import is_video_repair_segment
from ai_manga_workflow.kernel.store import ProjectStore


EPISODE_DIRS = (
    "00_brief", "01_script", "02_segments", "03_visual_assets", "04_storyboards",
    "05_seedance_tasks", "06_videos_raw", "07_videos_approved", "08_rough_cut",
    "09_capcut", "10_final", "11_repairs", "12_delivery",
)

NEXT_ACTIONS = {
    "BRIEF_DRAFT": "record discussion and create an approved brief",
    "SCRIPT_DRAFT": "prepare the writer stage",
    "SCRIPT_REVIEW": "review the script at SCRIPT_GATE",
    "VISUAL_DRAFT": "prepare canonical visual assets",
    "SEGMENT_DRAFT": "prepare and approve the segment plan",
    "STORYBOARD_DRAFT": "prepare storyboard grids, Seedance prompts, and reviews",
    "VIDEO_PRODUCTION": "manually import the real Seedance clip for each prechecked segment",
    "ROUGH_CUT": "build and approve the FFmpeg rough cut",
    "CAPCUT": "finish in CapCut and import final.mp4",
    "FINAL_REVIEW": "review final.mp4 at FINAL_GATE",
    "FINAL_APPROVED": "build the versioned local delivery package",
    "DELIVERED": "no action; delivery is complete",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _build_project_manifest(
    name: str,
    title: str,
    *,
    format: str = "ai_manga_drama",
    target_audience: str = "",
    genre: str = "",
    visual_style: str = "",
    aspect_ratio: str = "9:16",
    resolution: str = "1080x1920",
    seedance_durations: tuple[float, ...] = tuple(float(value) for value in range(1, 16)),
    video_duration_tolerance: float = 1.0,
) -> ProjectManifest:
    if not name.strip() or Path(name).name != name or name in {".", ".."}:
        raise CommandFailure("INVALID_INPUT", "project name must be a single non-empty path component")
    if not title.strip():
        raise CommandFailure("INVALID_INPUT", "project title is required")
    timestamp = utc_now()
    try:
        return ProjectManifest(
            project_id=name,
            title=title,
            format=format,
            target_audience=target_audience,
            genre=genre,
            visual_style=visual_style,
            default_aspect_ratio=aspect_ratio,
            default_resolution=resolution,
            seedance_allowed_durations_seconds=seedance_durations,
            video_duration_tolerance_seconds=video_duration_tolerance,
            created_at=timestamp,
            updated_at=timestamp,
        )
    except ValueError as exc:
        raise CommandFailure("INVALID_INPUT", str(exc)) from exc


def _project_preflight(project_root: Path, manifest: ProjectManifest, command_id: str) -> None:
    ProjectStore.check_initialize(project_root, manifest, command_id)


def preview_project_initialization(
    root: Path,
    name: str,
    title: str,
    command_id: str,
    **technical_values: Any,
) -> CommandResult:
    manifest = _build_project_manifest(name, title, **technical_values)
    project_root = root.resolve() / name
    _project_preflight(project_root, manifest, command_id)
    return CommandResult(
        message="project initialization dry run",
        data={"project_id": name, "project": str(project_root), "dry_run": True},
    )


def initialize_project(
    root: Path,
    name: str,
    title: str,
    command_id: str,
    actor: str,
    **technical_values: Any,
) -> CommandResult:
    manifest = _build_project_manifest(name, title, **technical_values)
    project_root = root.resolve() / name
    _project_preflight(project_root, manifest, command_id)
    ProjectStore.initialize(project_root, manifest, command_id, actor)
    return CommandResult(
        message=f"initialized project {name}",
        data={"project_id": name, "project": str(project_root)},
    )


def _episode_root(store: ProjectStore, episode_id: str) -> Path:
    return store.root / "episodes" / episode_id


def _ensure_episode_directories(store: ProjectStore, episode_id: str) -> None:
    root = _episode_root(store, episode_id)
    root.mkdir(parents=True, exist_ok=True)
    for relative in EPISODE_DIRS:
        (root / relative).mkdir(exist_ok=True)


def _prepare_episode(
    store: ProjectStore,
    episode_id: str,
    title: str,
    target_duration_seconds: float,
    command_id: str,
) -> tuple[dict[str, Any], bool]:
    if not episode_id.strip() or Path(episode_id).name != episode_id or episode_id in {".", ".."}:
        raise CommandFailure("INVALID_INPUT", "episode_id must be a single non-empty path component")
    if not title.strip():
        raise CommandFailure("INVALID_INPUT", "episode title is required")
    if not isfinite(target_duration_seconds) or target_duration_seconds <= 0:
        raise CommandFailure("INVALID_INPUT", "target duration must be finite and greater than zero")

    snapshot = store.snapshot()
    if command_id in snapshot["commands"]:
        events = store._read_event_dicts()
        matching = [
            event
            for event in events
            if event.get("command_id") == command_id
            and event.get("event_type") == "EPISODE_CREATED"
            and event.get("aggregate_id") == episode_id
        ]
        if len(matching) != 1:
            raise CommandFailure("CONFLICT", "command_id is already used by another mutation")
        episode = matching[0].get("payload", {})
        if (
            episode.get("episode_id") != episode_id
            or episode.get("title") != title
            or episode.get("target_duration_seconds") != target_duration_seconds
        ):
            raise CommandFailure("CONFLICT", "command_id payload does not match episode creation")
        return dict(episode), True
    if episode_id in snapshot["episodes"]:
        raise CommandFailure("CONFLICT", "episode_id already exists", {"episode_id": episode_id})
    if snapshot["project"] is None:
        raise CommandFailure("INVALID_INPUT", "project is not initialized")

    episode_number = 1 + max(
        (int(episode.get("episode_number", 0)) for episode in snapshot["episodes"].values()),
        default=0,
    )
    timestamp = utc_now()
    episode = EpisodeManifest(
        episode_id=episode_id,
        project_id=snapshot["project"]["project_id"],
        episode_number=episode_number,
        title=title,
        logline="",
        target_duration_seconds=target_duration_seconds,
        current_phase="BRIEF_DRAFT",
        active_script_artifact_id=None,
        segment_order=(),
        created_at=timestamp,
        updated_at=timestamp,
    )
    return record_to_dict(episode), False


def preview_episode(
    store: ProjectStore,
    episode_id: str,
    title: str,
    target_duration_seconds: float,
    command_id: str,
) -> CommandResult:
    episode, _ = _prepare_episode(store, episode_id, title, target_duration_seconds, command_id)
    return CommandResult(
        message="episode initialization dry run",
        data={**episode, "dry_run": True},
    )


def create_episode(
    store: ProjectStore,
    episode_id: str,
    title: str,
    target_duration_seconds: float,
    command_id: str,
    actor: str,
) -> CommandResult:
    episode, is_retry = _prepare_episode(
        store,
        episode_id,
        title,
        target_duration_seconds,
        command_id,
    )
    if is_retry:
        _ensure_episode_directories(store, episode_id)
        return CommandResult(message=f"episode {episode_id} already initialized", data=episode)
    store.commit(
        command_id=command_id,
        actor=actor,
        drafts=(
            EventDraft(
                event_type="EPISODE_CREATED",
                aggregate_type="episode",
                aggregate_id=episode_id,
                payload=episode,
            ),
        ),
    )
    _ensure_episode_directories(store, episode_id)
    return CommandResult(message=f"initialized episode {episode_id}", data=episode)


def get_status(store: ProjectStore, episode_id: str | None) -> dict[str, Any]:
    snapshot = store.snapshot()
    if snapshot["project"] is None:
        raise CommandFailure("INVALID_INPUT", "project is not initialized", {"project": str(store.root)})
    if episode_id is None:
        return {
            "project": snapshot["project"],
            "episodes": snapshot["episodes"],
            "segments": snapshot["segments"],
        }
    episode = snapshot["episodes"].get(episode_id)
    if episode is None:
        raise CommandFailure("INVALID_INPUT", "episode does not exist", {"episode_id": episode_id})
    return {
        **episode,
        "segments": {
            segment_id: snapshot["segments"][segment_id]["current_phase"]
            for segment_id in episode.get("segment_order", ())
            if segment_id in snapshot["segments"]
        },
    }


def get_next_action(store: ProjectStore, episode_id: str | None) -> dict[str, Any]:
    if episode_id is None:
        snapshot = store.snapshot()
        if snapshot["project"] is None:
            raise CommandFailure("INVALID_INPUT", "project is not initialized", {"project": str(store.root)})
        episodes = snapshot["episodes"]
        return {
            "episodes": {
                key: {
                    "current_phase": episode["current_phase"],
                    "next_action": _next_action_for_episode(snapshot, key),
                }
                for key, episode in episodes.items()
            }
        }
    status = get_status(store, episode_id)
    phase = status["current_phase"]
    return {
        "episode_id": episode_id,
        "current_phase": phase,
        "next_action": _next_action_for_episode(store.snapshot(), episode_id),
    }


def _next_action_for_episode(snapshot: dict[str, Any], episode_id: str) -> str:
    episode = snapshot["episodes"][episode_id]
    if (
        episode.get("current_phase") == "VIDEO_PRODUCTION"
        and any(
            is_video_repair_segment(snapshot, segment_id)
            for segment_id in episode.get("segment_order", ())
        )
    ):
        return "repair or reimport the real Seedance clip for each video repair segment"
    return NEXT_ACTIONS.get(episode["current_phase"], "inspect project status")
