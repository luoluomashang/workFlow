from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.models import CommandResult, record_to_dict
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.project import (
    create_episode,
    get_next_action,
    get_status,
    initialize_project,
    preview_episode,
    preview_project_initialization,
)
from ai_manga_workflow.services.discussions import create_brief, record_decision, record_discussion
from ai_manga_workflow.services.stages import complete_stage, prepare_stage
from ai_manga_workflow.services.storyboard_revisions import prepare_storyboard_redraw
from ai_manga_workflow.services.visuals import import_visual_reference
from ai_manga_workflow.services.approvals import create_repair, record_approval, submit_repair
from ai_manga_workflow.services.seedance import build_seedance_package
from ai_manga_workflow.services.media import import_segment_video
from ai_manga_workflow.services.postproduction import (
    build_capcut_package,
    build_delivery,
    build_roughcut,
    import_final_video,
)


class WorkflowArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CommandFailure("INVALID_INPUT", message)


def _add_output_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="emit one JSON object")
    parser.add_argument("--debug", action="store_true", help="include traceback for unexpected failures")


def _add_project_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", required=True)


def _parse_durations(value: str) -> tuple[float, ...]:
    try:
        durations = tuple(float(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as exc:
        raise CommandFailure("INVALID_INPUT", "seedance durations must be comma-separated numbers") from exc
    if not durations:
        raise CommandFailure("INVALID_INPUT", "seedance durations cannot be empty")
    return durations


def build_parser() -> argparse.ArgumentParser:
    parser = WorkflowArgumentParser(prog="ai_manga_workflow")
    subparsers = parser.add_subparsers(dest="command", required=True, parser_class=WorkflowArgumentParser)

    project_init = subparsers.add_parser("project-init", help="initialize a neutral event-backed project")
    project_init.add_argument("--root", required=True)
    project_init.add_argument("--name", required=True)
    project_init.add_argument("--title", required=True)
    project_init.add_argument("--format", default="ai_manga_drama")
    project_init.add_argument("--target-audience", default="")
    project_init.add_argument("--genre", default="")
    project_init.add_argument("--visual-style", default="")
    project_init.add_argument("--aspect-ratio", default="9:16")
    project_init.add_argument("--resolution", default="1080x1920")
    project_init.add_argument("--seedance-durations", default="1,2,3,4,5,6,7,8,9,10,11,12,13,14,15")
    project_init.add_argument("--video-duration-tolerance", type=float, default=1.0)
    project_init.add_argument("--command-id", required=True)
    project_init.add_argument("--actor", default="user")
    project_init.add_argument("--dry-run", action="store_true")
    _add_output_options(project_init)
    project_init.set_defaults(handler=_handle_project_init)

    episode_init = subparsers.add_parser("episode-init", help="initialize a neutral episode")
    _add_project_option(episode_init)
    episode_init.add_argument("--episode", required=True)
    episode_init.add_argument("--title", required=True)
    episode_init.add_argument("--duration", required=True, type=float)
    episode_init.add_argument("--command-id", required=True)
    episode_init.add_argument("--actor", default="user")
    episode_init.add_argument("--dry-run", action="store_true")
    _add_output_options(episode_init)
    episode_init.set_defaults(handler=_handle_episode_init)

    discussion = subparsers.add_parser("discussion-record", help="record local discussion evidence")
    _add_project_option(discussion)
    discussion.add_argument("--scope", required=True, choices=("project", "episode"))
    discussion.add_argument("--scope-id", required=True)
    discussion.add_argument("--source", required=True)
    discussion.add_argument("--command-id", required=True)
    discussion.add_argument("--actor", default="user")
    _add_output_options(discussion)
    discussion.set_defaults(handler=_handle_discussion_record)

    decision = subparsers.add_parser("discussion-decide", help="record local decision evidence")
    _add_project_option(decision)
    decision.add_argument("--scope", required=True, choices=("project", "episode", "segment"))
    decision.add_argument("--scope-id", required=True)
    decision.add_argument("--source", required=True)
    decision.add_argument("--command-id", required=True)
    decision.add_argument("--actor", default="user")
    _add_output_options(decision)
    decision.set_defaults(handler=_handle_discussion_decide)

    brief = subparsers.add_parser("brief-create", help="create a versioned approved-brief candidate")
    _add_project_option(brief)
    brief.add_argument("--scope", required=True, choices=("project", "episode"))
    brief.add_argument("--scope-id", required=True)
    brief.add_argument("--markdown", required=True)
    brief.add_argument("--data", required=True)
    brief.add_argument("--command-id", required=True)
    brief.add_argument("--actor", default="user")
    _add_output_options(brief)
    brief.set_defaults(handler=_handle_brief_create)

    visual_reference = subparsers.add_parser(
        "visual-reference-import",
        help="import and hash-bind a local character or style reference",
    )
    _add_project_option(visual_reference)
    visual_reference.add_argument("--episode", required=True)
    visual_reference.add_argument("--reference-id", required=True)
    visual_reference.add_argument(
        "--reference-kind",
        required=True,
        choices=("character", "style"),
    )
    visual_reference.add_argument("--source", required=True)
    visual_reference.add_argument("--command-id", required=True)
    visual_reference.add_argument("--actor", default="user")
    visual_reference.add_argument("--ffprobe-bin", default="ffprobe")
    visual_reference.add_argument("--dry-run", action="store_true")
    _add_output_options(visual_reference)
    visual_reference.set_defaults(handler=_handle_visual_reference_import)

    prepare = subparsers.add_parser("stage-prepare", help="prepare a bounded local specialist task packet")
    _add_project_option(prepare)
    prepare.add_argument("--stage", required=True)
    prepare.add_argument("--scope", required=True, choices=("project", "episode", "segment"))
    prepare.add_argument("--scope-id", required=True)
    prepare.add_argument("--command-id", required=True)
    prepare.add_argument("--actor", default="user")
    _add_output_options(prepare)
    prepare.set_defaults(handler=_handle_stage_prepare)

    redraw = subparsers.add_parser("storyboard-redraw-prepare", help="reserve and prepare a bounded storyboard redraw")
    _add_project_option(redraw)
    redraw.add_argument("--segment-id", required=True)
    redraw.add_argument("--mode", required=True, choices=("panel", "full"))
    redraw.add_argument("--panel-id")
    redraw.add_argument("--reason", required=True)
    redraw.add_argument("--user-authorized", action="store_true")
    redraw.add_argument("--decision-artifact-id")
    redraw.add_argument(
        "--revision-kind",
        choices=("generic", "suggestion", "custom"),
        default="generic",
    )
    redraw.add_argument("--command-id", required=True)
    redraw.add_argument("--actor", default="user")
    _add_output_options(redraw)
    redraw.set_defaults(handler=_handle_storyboard_redraw_prepare)

    complete = subparsers.add_parser("stage-complete", help="verify and record bounded local stage outputs")
    _add_project_option(complete)
    complete.add_argument("--run-id", required=True)
    complete.add_argument("--result-root", required=True)
    complete.add_argument("--command-id", required=True)
    complete.add_argument("--actor", default="user")
    _add_output_options(complete)
    complete.set_defaults(handler=_handle_stage_complete)

    approve = subparsers.add_parser("approve", help="record an explicit human gate decision")
    _add_project_option(approve)
    approve.add_argument("--gate", required=True)
    approve.add_argument("--scope", required=True, choices=("project", "episode", "segment"))
    approve.add_argument("--scope-id", required=True)
    approve.add_argument("--decision", required=True)
    approve.add_argument("--artifact-id", action="append", default=[])
    approve.add_argument("--note", default="")
    approve.add_argument("--command-id", required=True)
    approve.add_argument("--actor", default="user")
    approve.add_argument("--dry-run", action="store_true")
    _add_output_options(approve)
    approve.set_defaults(handler=_handle_approve)

    repair_create = subparsers.add_parser("repair-create", help="create a blocking repair task")
    _add_project_option(repair_create)
    repair_create.add_argument("--scope", required=True, choices=("project", "episode", "segment"))
    repair_create.add_argument("--scope-id", required=True)
    repair_create.add_argument("--severity", required=True)
    repair_create.add_argument("--problem", required=True)
    repair_create.add_argument("--required-change", action="append", default=[])
    repair_create.add_argument("--locked-artifact-id", action="append", default=[])
    repair_create.add_argument("--source-approval-id")
    repair_create.add_argument("--command-id", required=True)
    repair_create.add_argument("--actor", default="user")
    _add_output_options(repair_create)
    repair_create.set_defaults(handler=_handle_repair_create)

    repair_submit = subparsers.add_parser("repair-submit", help="submit a repair for a new human review")
    _add_project_option(repair_submit)
    repair_submit.add_argument("--repair-id", required=True)
    repair_submit.add_argument("--artifact-id", action="append", default=[])
    repair_submit.add_argument("--command-id", required=True)
    repair_submit.add_argument("--actor", default="user")
    _add_output_options(repair_submit)
    repair_submit.set_defaults(handler=_handle_repair_submit)

    status = subparsers.add_parser("status", help="show event-derived status")
    _add_project_option(status)
    status.add_argument("--episode")
    _add_output_options(status)
    status.set_defaults(handler=_handle_status)

    next_action = subparsers.add_parser("next-action", help="show the next truthful workflow action")
    _add_project_option(next_action)
    next_action.add_argument("--episode")
    _add_output_options(next_action)
    next_action.set_defaults(handler=_handle_next_action)

    validate = subparsers.add_parser("validate", help="validate events, artifacts, and projections")
    _add_project_option(validate)
    _add_output_options(validate)
    validate.set_defaults(handler=_handle_validate)

    rebuild = subparsers.add_parser("rebuild-status", help="rebuild materialized registries from events")
    _add_project_option(rebuild)
    _add_output_options(rebuild)
    rebuild.set_defaults(handler=_handle_rebuild)

    seedance = subparsers.add_parser("seedance-pack-build", help="build a local Seedance native-audio task package")
    _add_project_option(seedance)
    seedance.add_argument("--segment-id", required=True)
    seedance.add_argument("--command-id", required=True)
    seedance.add_argument("--actor", default="user")
    seedance.add_argument("--dry-run", action="store_true")
    _add_output_options(seedance)
    seedance.set_defaults(handler=_handle_seedance_pack_build)

    video_import = subparsers.add_parser("video-import", help="import a local native-audio segment video")
    _add_project_option(video_import)
    video_import.add_argument("--segment", required=True)
    video_import.add_argument("--source", required=True)
    video_import.add_argument("--command-id", required=True)
    video_import.add_argument("--actor", default="user")
    video_import.add_argument("--ffprobe-bin", default="ffprobe")
    video_import.add_argument("--ffmpeg-bin", default="ffmpeg")
    video_import.add_argument("--dry-run", action="store_true")
    _add_output_options(video_import)
    video_import.set_defaults(handler=_handle_video_import)

    roughcut = subparsers.add_parser("roughcut-build", help="build a local FFmpeg rough cut")
    _add_project_option(roughcut)
    roughcut.add_argument("--episode", required=True)
    roughcut.add_argument("--command-id", required=True)
    roughcut.add_argument("--actor", default="user")
    roughcut.add_argument("--ffmpeg-bin", default="ffmpeg")
    roughcut.add_argument("--ffprobe-bin", default="ffprobe")
    roughcut.add_argument("--dry-run", action="store_true")
    _add_output_options(roughcut)
    roughcut.set_defaults(handler=_handle_roughcut_build)

    capcut = subparsers.add_parser("capcut-package", help="build a deterministic local CapCut handoff")
    _add_project_option(capcut)
    capcut.add_argument("--episode", required=True)
    capcut.add_argument("--command-id", required=True)
    capcut.add_argument("--actor", default="user")
    capcut.add_argument("--dry-run", action="store_true")
    _add_output_options(capcut)
    capcut.set_defaults(handler=_handle_capcut_package)

    final_import = subparsers.add_parser(
        "final-import",
        help="import a local CapCut final with real A/V validation",
    )
    _add_project_option(final_import)
    final_import.add_argument("--episode", required=True)
    final_import.add_argument("--source", required=True)
    final_import.add_argument("--command-id", required=True)
    final_import.add_argument("--actor", default="user")
    final_import.add_argument("--ffprobe-bin", default="ffprobe")
    final_import.add_argument("--dry-run", action="store_true")
    _add_output_options(final_import)
    final_import.set_defaults(handler=_handle_final_import)

    delivery = subparsers.add_parser(
        "delivery-build",
        help="build an immutable checksummed local delivery",
    )
    _add_project_option(delivery)
    delivery.add_argument("--episode", required=True)
    delivery.add_argument("--command-id", required=True)
    delivery.add_argument("--actor", default="user")
    delivery.add_argument("--dry-run", action="store_true")
    _add_output_options(delivery)
    delivery.set_defaults(handler=_handle_delivery_build)
    return parser


def _handle_project_init(args: argparse.Namespace) -> CommandResult:
    durations = _parse_durations(args.seedance_durations)
    technical_values = {
        "format": args.format,
        "target_audience": args.target_audience,
        "genre": args.genre,
        "visual_style": args.visual_style,
        "aspect_ratio": args.aspect_ratio,
        "resolution": args.resolution,
        "seedance_durations": durations,
        "video_duration_tolerance": args.video_duration_tolerance,
    }
    if args.dry_run:
        return preview_project_initialization(
            Path(args.root),
            args.name,
            args.title,
            args.command_id,
            **technical_values,
        )
    return initialize_project(
        Path(args.root),
        args.name,
        args.title,
        args.command_id,
        args.actor,
        **technical_values,
    )


def _handle_episode_init(args: argparse.Namespace) -> CommandResult:
    if args.dry_run:
        return preview_episode(
            ProjectStore(Path(args.project)),
            args.episode,
            args.title,
            args.duration,
            args.command_id,
        )
    return create_episode(
        ProjectStore(Path(args.project)),
        args.episode,
        args.title,
        args.duration,
        args.command_id,
        args.actor,
    )


def _handle_discussion_record(args: argparse.Namespace) -> CommandResult:
    return record_discussion(ProjectStore(Path(args.project)), args.scope, args.scope_id, args.source, args.command_id, args.actor)


def _handle_discussion_decide(args: argparse.Namespace) -> CommandResult:
    return record_decision(ProjectStore(Path(args.project)), args.scope, args.scope_id, args.source, args.command_id, args.actor)


def _handle_brief_create(args: argparse.Namespace) -> CommandResult:
    return create_brief(ProjectStore(Path(args.project)), args.scope, args.scope_id, args.markdown, args.data, args.command_id, args.actor)


def _handle_visual_reference_import(
    args: argparse.Namespace,
) -> CommandResult:
    return import_visual_reference(
        ProjectStore(Path(args.project)),
        args.episode,
        args.reference_id,
        args.reference_kind,
        Path(args.source),
        args.command_id,
        args.actor,
        args.ffprobe_bin,
        dry_run=args.dry_run,
    )


def _handle_stage_prepare(args: argparse.Namespace) -> CommandResult:
    return prepare_stage(ProjectStore(Path(args.project)), args.stage, args.scope, args.scope_id, args.command_id, args.actor)


def _handle_storyboard_redraw_prepare(args: argparse.Namespace) -> CommandResult:
    return prepare_storyboard_redraw(
        ProjectStore(Path(args.project)), args.segment_id, args.mode, args.panel_id,
        args.reason, args.user_authorized, args.command_id, args.actor,
        decision_artifact_id=args.decision_artifact_id,
        revision_kind=args.revision_kind,
    )


def _handle_stage_complete(args: argparse.Namespace) -> CommandResult:
    return complete_stage(ProjectStore(Path(args.project)), args.run_id, args.result_root, args.command_id, args.actor)


def _handle_approve(args: argparse.Namespace) -> CommandResult:
    return record_approval(ProjectStore(Path(args.project)), args.gate, args.scope, args.scope_id, args.decision, args.artifact_id, args.note, args.command_id, args.actor, args.dry_run)


def _handle_repair_create(args: argparse.Namespace) -> CommandResult:
    return create_repair(ProjectStore(Path(args.project)), args.scope, args.scope_id, args.severity, args.problem, args.required_change, args.locked_artifact_id, args.source_approval_id, args.command_id, args.actor)


def _handle_repair_submit(args: argparse.Namespace) -> CommandResult:
    return submit_repair(ProjectStore(Path(args.project)), args.repair_id, args.artifact_id, args.command_id, args.actor)


def _handle_status(args: argparse.Namespace) -> CommandResult:
    data = get_status(ProjectStore(Path(args.project)), args.episode)
    return CommandResult("status rebuilt from events", data)


def _handle_next_action(args: argparse.Namespace) -> CommandResult:
    data = get_next_action(ProjectStore(Path(args.project)), args.episode)
    return CommandResult("next action derived from current phase", data)


def _handle_validate(args: argparse.Namespace) -> CommandResult:
    report = ProjectStore(Path(args.project)).validate()
    data = record_to_dict(report)
    data["ok"] = report.ok
    if not report.ok:
        first = report.errors[0]
        raise CommandFailure(
            first.error_code,
            first.message,
            {"path": first.path, "errors": data["errors"], "warnings": data["warnings"]},
        )
    return CommandResult("project validation passed", data)


def _handle_rebuild(args: argparse.Namespace) -> CommandResult:
    snapshot = ProjectStore(Path(args.project)).rebuild()
    return CommandResult(
        "materialized registries rebuilt from events",
        {"project": snapshot["project"], "episode_count": len(snapshot["episodes"])},
    )


def _handle_seedance_pack_build(args: argparse.Namespace) -> CommandResult:
    return build_seedance_package(ProjectStore(Path(args.project)), args.segment_id, args.command_id, args.actor, args.dry_run)


def _handle_video_import(args: argparse.Namespace) -> CommandResult:
    return import_segment_video(
        ProjectStore(Path(args.project)),
        args.segment,
        Path(args.source),
        args.command_id,
        args.actor,
        args.ffprobe_bin,
        args.ffmpeg_bin,
        dry_run=args.dry_run,
    )


def _handle_roughcut_build(args: argparse.Namespace) -> CommandResult:
    return build_roughcut(ProjectStore(Path(args.project)), args.episode, args.command_id, args.actor, args.ffmpeg_bin, args.ffprobe_bin, dry_run=args.dry_run)


def _handle_capcut_package(args: argparse.Namespace) -> CommandResult:
    return build_capcut_package(ProjectStore(Path(args.project)), args.episode, args.command_id, args.actor, dry_run=args.dry_run)


def _handle_final_import(args: argparse.Namespace) -> CommandResult:
    return import_final_video(
        ProjectStore(Path(args.project)),
        args.episode,
        Path(args.source),
        args.command_id,
        args.actor,
        args.ffprobe_bin,
        dry_run=args.dry_run,
    )


def _handle_delivery_build(args: argparse.Namespace) -> CommandResult:
    return build_delivery(
        ProjectStore(Path(args.project)),
        args.episode,
        args.command_id,
        args.actor,
        dry_run=args.dry_run,
    )


def _success_payload(result: CommandResult) -> dict[str, Any]:
    return {"ok": True, "message": result.message, **result.data}


def _emit_success(result: CommandResult, json_mode: bool) -> None:
    if json_mode:
        print(json.dumps(_success_payload(result), ensure_ascii=False, sort_keys=True))
    else:
        print(result.message)


def _emit_failure(failure: CommandFailure, json_mode: bool) -> None:
    if json_mode:
        print(json.dumps(failure.as_dict(), ensure_ascii=False, sort_keys=True))
    else:
        print(f"{failure.error_code}: {failure.message}", file=sys.stderr)


def _configure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_streams()
    arguments = list(sys.argv[1:] if argv is None else argv)
    json_mode = "--json" in arguments
    debug_mode = "--debug" in arguments
    try:
        args = build_parser().parse_args(arguments)
        result = args.handler(args)
        _emit_success(result, bool(args.json))
        return 0
    except CommandFailure as exc:
        _emit_failure(exc, json_mode)
        return exc.exit_code
    except Exception:
        failure = CommandFailure("INTERNAL_ERROR", "an unexpected internal error occurred")
        _emit_failure(failure, json_mode)
        if debug_mode:
            traceback.print_exc(file=sys.stderr)
        return failure.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
