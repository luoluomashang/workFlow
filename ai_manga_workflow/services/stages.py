from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from ai_manga_workflow.kernel.errors import CommandFailure
from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import AgentRunRecord, ArtifactRecord, CommandResult, EventDraft, PreparedFile, record_to_dict
from ai_manga_workflow.kernel.projections import affected_current_approval_ids
from ai_manga_workflow.kernel.store import ProjectStore
from ai_manga_workflow.services.professional_skills import (
    PROFESSIONAL_STAGES,
    build_professional_skill_bundle,
)
from ai_manga_workflow.services.project import utc_now


UPSTREAM_GATE = {
    "script": "SCRIPT_GATE",
    "segment_plan": "SEGMENT_GATE",
    "storyboard": "STORYBOARD_GATE",
    "seedance_prompt": "STORYBOARD_GATE",
}


SEGMENT_PLAN_OUTPUT_CONTRACT = {
    "segments.json": {
        "type": "object",
        "required_root_fields": ["episode_id", "segments"],
        "required_segment_fields": [
            "segment_id",
            "order",
            "target_duration_seconds",
            "panel_count",
            "story_beats",
            "rhythm_plan",
            "dialogue_intent",
            "visual_continuity",
            "entry_state",
            "exit_state",
            "character_asset_ids",
            "location_asset_ids",
            "prop_asset_ids",
        ],
        "constraints": {
            "segment_order": "unique integers starting at 1 with no gaps",
            "target_duration_seconds": "must be an allowed integer from 4 through 15 seconds",
            "episode_duration_allocation": "all segment durations must sum exactly to episode_target_duration_seconds; count is dynamic",
            "rhythm_plan": "one row per panel with duration_seconds, narrative_function, required_information_points, result_target_phase, intentional_hold; do not invent events",
            "allowed_panel_counts": [1, 2, 3, 4, 6, 9],
            "story_beats": "length must exactly equal panel_count",
            "adjacent_continuity": (
                "next.entry_state must exactly equal previous.exit_state"
            ),
            "asset_ids": (
                "use only asset_id values from the locked approved "
                "visual_catalog input"
            ),
        },
        "rhythm_plan_contract": {
            "row_count": "exactly_panel_count",
            "required_fields": ["duration_seconds", "narrative_function", "required_information_points", "result_target_phase", "intentional_hold"],
            "duration_seconds": {"positive": True, "increment_seconds": 0.5, "sum_equals": "target_duration_seconds"},
            "required_information_points": {"type": "integer", "minimum": 1},
            "result_target_phase": ["middle", "late", "end"],
            "intentional_hold": {"null_allowed": True, "required_fields": ["purpose", "duration_seconds", "before_state", "after_state"], "duration_seconds": {"minimum": 0.5, "maximum": 2.5, "increment_seconds": 0.5}, "non_empty_strings": ["purpose", "before_state", "after_state"], "before_after_must_differ": True},
        },
    },
    "segment_review.md": {
        "type": "markdown",
        "required_checks": [
            "duration",
            "continuity",
            "approved_asset_ids",
            "dialogue",
            "dialogue_feasibility",
            "location_specificity",
        ],
    },
    "segment_review.json": {
        "type": "json",
        "required_root_fields": ["status", "estimated_result_position", "longest_no_progress_seconds", "last_effective_change_before_end", "repeated_motion_risk", "audio_visual_causality", "upstream_owner", "issues", "suggestions", "dialogue_estimates"],
        "issue_contract": {"required_fields": ["issue_id", "code", "evidence"], "unique": "issue_id"},
        "suggestion_contract": {"required_fields": ["suggestion_id", "issue_id", "insertion_stage", "visible_change", "resolved_gap_seconds", "estimated_time_cost_seconds", "continuity_impact", "story_impact"], "unique": "suggestion_id", "issue_id_must_reference": "issues.issue_id", "count_per_issue": [2, 3]},
        "dialogue_estimate_contract": {"required_fields": ["text", "delivery", "estimated_speech_seconds", "visible_reaction_seconds", "allocated_seconds"], "visible_reaction_seconds": {"minimum": 0.3, "maximum": 1.0}, "allocated_seconds": "at_least_estimated_speech_plus_visible_reaction"},
        "special_issue_routing": {"codes": ["EPISODE_UNDERWRITTEN", "EPISODE_OVERLOADED"], "upstream_owner": "script", "status": "BLOCKED_BY_USER_AUTHORIZATION"},
    },
}

STORYBOARD_OUTPUT_CONTRACT = {
    "storyboard.json": {
        "type": "object",
        "required_root_fields": ["segment_id", "panels"],
        "required_panel_fields": [
            "panel_id",
            "sequence_index",
            "story_beat",
            "composition",
            "character_positions",
            "action",
            "expression",
            "camera_intent",
            "continuity_state",
            "visual_asset_hashes",
            "image_path",
            "temporal_plan",
        ],
        "constraints": {
            "segment_id": "must exactly equal task scope id",
            "sequence_index": "consecutive integers starting at 1",
            "story_beat": (
                "must exactly equal segment.story_beats at the same index"
            ),
            "visual_asset_hashes": (
                "non-empty subset of hashes from locked approved "
                "VISUAL_ASSET inputs"
            ),
            "image_path": "must exactly map to ordered panel_NNN.png",
            "candidate_label": "forbidden",
            "temporal_plan": {
                "required_fields": ["start_seconds", "end_seconds", "information_points", "result_information_point_id", "intentional_hold"],
                "segment_relative": True,
                "increment_seconds": 0.5,
                "coverage": "gapless consecutive panel ranges match rhythm_plan and segment duration",
                "information_point_fields": ["information_point_id", "phase", "start_seconds", "end_seconds", "visible_change", "causal_link", "audio_visual_link", "progress_state"],
                "progress_state_fields": ["movement_continues", "distance_changes", "direction_changes", "obstacle_changes", "posture_changes", "relationship_changes", "object_state_changes"],
                "information_point_id": "globally_unique_within_segment",
                "minimum_information_points": "match rhythm_plan.required_information_points",
                "phases": ["setup", "development", "obstacle", "result", "exit"],
                "result_phase": "within the panel result_target_phase range",
                "intentional_hold_fields": ["start_seconds", "end_seconds", "purpose", "before_state", "after_state"],
                "intentional_hold": "null or 0.5–2.5 second half-second interval with non-empty distinct before_state/after_state",
                "repeated_motion_risk": "an information point over 4.0 seconds with movement_continues=true and no structured progress dimension change",
                "rules": "information points/hold cover each panel exactly; no empty causality; tail limit=max(1.0, 15% of segment duration)",
                "representative_frame": "PNG is the representative formal frame; temporal_plan is approved dynamic process; neither is a candidate variant",
            },
        },
    },
    "panels": {
        "type": "png_sequence",
        "exact_count_source": "segment.panel_count",
        "filename_pattern": "panels/panel_NNN.png",
        "constraints": (
            "one final sequential story beat per image; no candidate "
            "variants, captions, text, logo or watermark"
        ),
    },
}

STORYBOARD_REVIEW_OUTPUT_CONTRACT = {
    "storyboard_review.md": {
        "type": "markdown",
        "required_checks": [
            "sequential_story_beats",
            "character_identity",
            "spatial_and_prop_continuity",
            "approved_visual_assets",
            "text_logo_watermark_absence",
            "safe_16_9_crop",
        ],
        "decision_values": ["PASS", "REVISE", "BLOCKED_BY_USER_AUTHORIZATION"],
        "constraints": (
            "report evidence from the locked storyboard JSON, deterministic "
            "grid and every panel; do not claim a human gate decision"
        ),
    },
    "storyboard_review.json": {
        "type": "json",
        "required_root_fields": ["status", "estimated_result_position", "longest_no_progress_seconds", "last_effective_change_before_end", "repeated_motion_risk", "audio_visual_causality", "upstream_owner", "issues", "suggestions"],
        "status": ["PASS", "REVISE", "BLOCKED_BY_USER_AUTHORIZATION"],
        "upstream_owner": ["segment_plan", "storyboard"],
        "issue_contract": {"required_fields": ["issue_id", "code", "evidence"], "unique": "issue_id"},
        "suggestion_contract": {"required_fields": ["suggestion_id", "issue_id", "insertion_stage", "visible_change", "resolved_gap_seconds", "estimated_time_cost_seconds", "continuity_impact", "story_impact"], "unique": "suggestion_id", "issue_id_must_reference": "issues.issue_id", "count_per_issue": [2, 3], "finite_non_negative": ["resolved_gap_seconds", "estimated_time_cost_seconds"]},
        "pass_invariant": "PASS has empty issues and suggestions",
        "non_pass_invariant": "non-PASS has issues and two or three bound suggestions per issue",
        "story_change_routing": "story-changing suggestions remain unapplied and require BLOCKED_BY_USER_AUTHORIZATION",
    },
}

SEEDANCE_PROMPT_OUTPUT_CONTRACT = {
    "prompt_source.json": {
        "type": "object",
        "schema_version": "3.0",
        "required_root_fields": [
            "schema_version",
            "segment_id",
            "duration_seconds",
            "scene",
            "atmosphere_and_quality",
            "characters",
            "shots",
        ],
        "required_atmosphere_fields": [
            "style_core",
            "visual_tone",
            "color_and_lighting",
        ],
        "required_character_fields": [
            "name",
            "visual_asset_id",
            "fixed_traits",
        ],
        "character_contract": {
            "fixed_traits_type": "ordered list of non-empty strings",
            "binding": "exact equality with bound approved VISUAL_ASSET.media_metadata.fixed_traits",
            "empty_compile": "外观以当前批准角色图为唯一依据",
        },
        "required_shot_fields": [
            "shot_number",
            "panel_id",
            "start_seconds",
            "end_seconds",
            "shot_size",
            "composition",
            "camera",
            "beats",
        ],
        "beat_contract": {
            "dialogue_fields": ["kind", "speaker", "tone", "text", "information_point_ids"],
            "non_dialogue_fields": ["kind", "character (optional)", "description", "information_point_ids"],
            "information_point_ids": "non-empty panel-local bindings to approved storyboard temporal_plan information_points; no unknown or omitted approved IDs",
            "forbidden_internal_timing": ["前N秒", "随后N秒", "最后N秒", "第N秒", "numeric internal ranges"],
        },
        "constraints": {
            "fixed_traits": (
                "must exactly equal the ordered media_metadata.fixed_traits on "
                "the bound current approved character VISUAL_ASSET; do not add, "
                "remove, rewrite, reorder or substitute traits"
            ),
            "atmosphere_and_quality": (
                "use exactly style_core, visual_tone and color_and_lighting"
            ),
            "shot_structure": (
                "keep shot_size and composition separate; camera remains one "
                "plain-language directing field; do not add shot_function"
            ),
            "beats": (
                "preserve the intended occurrence order of action, reaction, "
                "event, dialogue and synchronous natural sound"
            ),
            "internal_data": "information_point_ids and storyboard temporal planning metadata are validation-only and never compile into prompt prose",
        },
    },
    "Seedance提示词.txt": {
        "type": "text",
        "required_sections": [
            "基础设定",
            "氛围与画质",
            "画面内容",
            "生成限制",
        ],
        "required_atmosphere_labels": [
            "风格核心",
            "视觉基调",
            "色彩与影调",
        ],
        "required_shot_labels": ["景别", "构图", "运镜手法", "画面内容"],
        "constraints": (
            "actions, reactions, dialogue, ambience and foley must appear in "
            "occurrence order inside 画面内容; never emit a separate 声音 block, "
            "a 镜头功能 field, @图片 references, braces, subtitles, readable text, "
            "logos or watermarks"
        ),
    },
}

SEEDANCE_PREFLIGHT_OUTPUT_CONTRACT = json.loads(
    json.dumps(SEEDANCE_PROMPT_OUTPUT_CONTRACT)
)
SEEDANCE_PREFLIGHT_OUTPUT_CONTRACT["draft_status"] = {
    "artifact_types": [
        "SEEDANCE_PROMPT_PREFLIGHT_SOURCE",
        "SEEDANCE_PROMPT_PREFLIGHT",
    ],
    "binding_scheme": "preflight-beat-NNN / preflight-beat-NNN-info-NN",
    "evidence_boundary": (
        "draft only; never valid STORYBOARD_GATE evidence or a generation "
        "package input; formal storyboard-bound prompt and review remain required"
    ),
}
SEEDANCE_PREFLIGHT_OUTPUT_CONTRACT["prompt_source.json"]["beat_contract"][
    "information_point_ids"
] = (
    "non-empty bindings to deterministic prompt_preflight_bindings derived from "
    "the approved segment rhythm plan"
)

SEEDANCE_REVIEW_OUTPUT_CONTRACT = {
    "prompt_review.json": {
        "type": "object",
        "required_root_fields": [
            "status",
            "prompt_artifact_id",
            "prompt_sha256",
            "grid_artifact_id",
            "grid_sha256",
            "character_hashes",
            "shot_mappings",
            "estimated_result_position",
            "longest_no_progress_seconds",
            "last_effective_change_before_end",
            "repeated_motion_risk",
            "audio_visual_causality",
            "upstream_owner",
            "issues",
            "suggestions",
        ],
        "pass_binding_constraints": {
            "prompt_artifact_id_and_sha256": (
                "bind the exact locked SEEDANCE_PROMPT artifact"
            ),
            "grid_artifact_id_and_sha256": (
                "both null when the optional grid is omitted; otherwise bind "
                "the exact locked STORYBOARD_GRID artifact"
            ),
            "character_hashes": (
                "object mapping every current character artifact_id to sha256"
            ),
            "shot_mappings": (
                "exact ordered list of objects containing only shot_number and panel_id"
            ),
        },
        "evidence_contract": {
            "metrics": ["estimated_result_position", "longest_no_progress_seconds", "last_effective_change_before_end", "repeated_motion_risk", "audio_visual_causality"],
            "upstream_owner": list(UPSTREAM_GATE),
            "issues": {"required_fields": ["issue_id", "code", "evidence"], "unique": "issue_id"},
            "suggestions": {"required_fields": ["suggestion_id", "issue_id", "insertion_stage", "visible_change", "resolved_gap_seconds", "estimated_time_cost_seconds", "continuity_impact", "story_impact"], "unique": "suggestion_id", "count_per_issue": [2, 3]},
            "pass": "empty issues and suggestions",
            "non_pass": "one or more issues and exactly two or three unapplied suggestions per issue",
        },
        "upstream_gate_routing": UPSTREAM_GATE,
        "decision_values": [
            "PASS",
            "NEEDS_PROMPT_REVISION",
            "NEEDS_PANEL_REDRAW",
            "NEEDS_FULL_REDRAW",
            "BLOCKED_BY_USER_AUTHORIZATION",
        ],
    },
}


STAGE_CONTRACTS = {
    "writer": {"role": "episode_writer", "required_gates": ("PROJECT_GATE",), "input_types": ("EPISODE_BRIEF", "EPISODE_BRIEF_DATA"), "required_outputs": ("episode_script.md", "script.json"), "next_phase": "SCRIPT_REVIEW"},
    "script_review": {"role": "director_script_reviewer", "required_gates": ("PROJECT_GATE",), "input_types": ("SCRIPT", "SCRIPT_DATA"), "required_outputs": ("script_review.md", "verified_script.md", "verified_script.json"), "next_phase": "SCRIPT_REVIEW"},
    "visual": {"role": "visual_designer", "required_gates": ("SCRIPT_GATE",), "input_types": ("SCRIPT", "SCRIPT_DATA"), "optional_input_types": ("VISUAL_REFERENCE",), "required_outputs": ("visual_catalog.json",), "next_phase": "VISUAL_DRAFT", "required_tool": "imagegen_or_manual_import"},
    "segment_plan": {"role": "segment_director", "required_gates": ("SCRIPT_GATE", "VISUAL_GATE"), "input_types": ("SCRIPT", "VISUAL_CATALOG"), "optional_input_types": ("SEGMENT_PLAN", "SEGMENT_REVIEW"), "required_outputs": ("segments.json", "segment_review.md", "segment_review.json"), "output_contract": SEGMENT_PLAN_OUTPUT_CONTRACT, "next_phase": "SEGMENT_DRAFT"},
    "storyboard": {"role": "storyboard_designer", "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"), "input_types": ("SEGMENT_PLAN", "VISUAL_CATALOG"), "optional_input_types": ("SEEDANCE_PROMPT_PREFLIGHT_SOURCE", "SEEDANCE_PROMPT_PREFLIGHT"), "required_outputs": ("storyboard.json",), "required_output_globs": ("panels/panel_*.png",), "output_contract": STORYBOARD_OUTPUT_CONTRACT, "next_phase": "STORYBOARD_DRAFT", "required_tool": "imagegen_or_manual_import"},
    "storyboard_review": {"role": "storyboard_director", "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"), "input_types": ("SEGMENT_PLAN", "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_PANEL"), "required_outputs": ("storyboard_review.md", "storyboard_review.json"), "output_contract": STORYBOARD_REVIEW_OUTPUT_CONTRACT, "next_phase": "STORYBOARD_DRAFT"},
    "seedance_prompt_preflight": {"role": "seedance_prompt_designer", "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"), "input_types": ("SEGMENT_PLAN", "VISUAL_ASSET"), "required_outputs": ("prompt_source.json", "Seedance提示词.txt"), "output_contract": SEEDANCE_PREFLIGHT_OUTPUT_CONTRACT, "next_phase": "STORYBOARD_DRAFT"},
    "seedance_prompt": {"role": "seedance_prompt_designer", "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"), "input_types": ("SEGMENT_PLAN", "STORYBOARD", "STORYBOARD_PANEL", "VISUAL_ASSET"), "optional_input_types": ("STORYBOARD_GRID", "SEEDANCE_PROMPT_PREFLIGHT_SOURCE", "SEEDANCE_PROMPT_PREFLIGHT"), "required_outputs": ("prompt_source.json", "Seedance提示词.txt"), "output_contract": SEEDANCE_PROMPT_OUTPUT_CONTRACT, "next_phase": "STORYBOARD_DRAFT"},
    "seedance_review": {"role": "seedance_prompt_reviewer", "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"), "input_types": ("STORYBOARD", "STORYBOARD_PANEL", "VISUAL_ASSET", "SEEDANCE_PROMPT_SOURCE", "SEEDANCE_PROMPT"), "optional_input_types": ("STORYBOARD_GRID",), "required_outputs": ("prompt_review.json",), "output_contract": SEEDANCE_REVIEW_OUTPUT_CONTRACT, "next_phase": "STORYBOARD_DRAFT"},
    "video_review": {"role": "video_review_director", "required_gates": ("STORYBOARD_GATE",), "input_types": ("RAW_VIDEO", "VIDEO_REVIEW", "VIDEO_REVIEW_FIRST_FRAME", "VIDEO_REVIEW_LAST_FRAME", "SEEDANCE_TASK", "STORYBOARD"), "required_outputs": ("video_review.md",), "next_phase": "VIDEO_PRODUCTION"},
}
OUTPUT_ARTIFACT_TYPES = {
    "writer": {"episode_script.md": "SCRIPT", "script.json": "SCRIPT_DATA"},
    "script_review": {"script_review.md": "SCRIPT_REVIEW", "verified_script.md": "SCRIPT", "verified_script.json": "SCRIPT_DATA"},
    "visual": {"visual_catalog.json": "VISUAL_CATALOG"},
    "segment_plan": {"segments.json": "SEGMENT_PLAN", "segment_review.md": "SEGMENT_REVIEW", "segment_review.json": "SEGMENT_REVIEW"},
    "storyboard": {"storyboard.json": "STORYBOARD"},
    "storyboard_review": {"storyboard_review.md": "STORYBOARD_REVIEW", "storyboard_review.json": "STORYBOARD_REVIEW"},
    "seedance_prompt_preflight": {"prompt_source.json": "SEEDANCE_PROMPT_PREFLIGHT_SOURCE", "Seedance提示词.txt": "SEEDANCE_PROMPT_PREFLIGHT"},
    "seedance_prompt": {"prompt_source.json": "SEEDANCE_PROMPT_SOURCE", "Seedance提示词.txt": "SEEDANCE_PROMPT"},
    "seedance_review": {"prompt_review.json": "SEEDANCE_PROMPT_REVIEW"},
    "video_review": {"video_review.md": "VIDEO_REVIEW_NOTES"},
}


def _scope(store: ProjectStore, scope_type: str, scope_id: str) -> None:
    snapshot = store.snapshot()
    if scope_type == "project" and snapshot["project"] and scope_id == snapshot["project"]["project_id"]:
        return
    if scope_type == "episode" and scope_id in snapshot["episodes"]:
        return
    if scope_type == "segment" and scope_id in snapshot["segments"]:
        return
    raise CommandFailure("INVALID_INPUT", "scope does not exist")


def _approval_artifacts(
    snapshot: dict[str, Any],
    approval: dict[str, Any],
    scope_type: str,
    scope_id: str,
) -> tuple[dict[str, Any], ...]:
    reviewed_ids = tuple(approval.get("reviewed_artifact_ids", ()))
    if reviewed_ids:
        matched = tuple(
            snapshot["artifacts"].get(artifact_id)
            for artifact_id in reviewed_ids
        )
        if any(artifact is None for artifact in matched):
            return ()
    else:
        resolved: list[dict[str, Any]] = []
        for reviewed_hash in approval.get("reviewed_artifact_hashes", ()):
            candidates = [
                artifact
                for artifact in snapshot["artifacts"].values()
                if artifact.get("sha256") == reviewed_hash
                and artifact.get("owner_type") == scope_type
                and artifact.get("owner_id") == scope_id
            ]
            if len(candidates) != 1:
                return ()
            resolved.append(candidates[0])
        matched = tuple(resolved)
    def belongs_to_scope(artifact: dict[str, Any]) -> bool:
        if (
            artifact["owner_type"] == scope_type
            and artifact["owner_id"] == scope_id
        ):
            return True
        if (
            scope_type == "segment"
            and artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("owner_type") in {"episode", "project"}
            and (
                artifact.get("owner_type") == "project"
                or artifact.get("owner_id")
                == snapshot["segments"].get(scope_id, {}).get("episode_id")
            )
        ):
            return True
        return bool(
            scope_type == "episode"
            and artifact["owner_type"] == "segment"
            and snapshot["segments"].get(artifact["owner_id"], {}).get("episode_id")
            == scope_id
        )

    if (
        len(matched) != len(approval.get("reviewed_artifact_hashes", ()))
        or any(
            not belongs_to_scope(artifact)
            or artifact["status"] in {"STALE", "SUPERSEDED", "REJECTED"}
            for artifact in matched
        )
        or [artifact["sha256"] for artifact in matched]
        != list(approval.get("reviewed_artifact_hashes", ()))
    ):
        return ()
    return matched


def _gate_scopes(
    snapshot: dict[str, Any],
    gate: str,
    scope_type: str,
    scope_id: str,
) -> tuple[tuple[str, str], ...]:
    if scope_type == "segment" and gate in {"SEGMENT_GATE", "VISUAL_GATE"}:
        segment = snapshot["segments"].get(scope_id)
        if segment:
            return (("episode", segment["episode_id"]),)
    if scope_type == "segment" and gate == "STORYBOARD_GATE":
        segment = snapshot["segments"].get(scope_id)
        if segment:
            return (
                ("segment", scope_id),
                ("episode", segment["episode_id"]),
            )
    return ((scope_type, scope_id),)


def _complete_episode_storyboard_artifacts(
    snapshot: dict[str, Any],
    episode_id: str,
    artifacts: tuple[dict[str, Any], ...],
) -> bool:
    required = {
        "STORYBOARD",
        "STORYBOARD_GRID",
        "STORYBOARD_REVIEW",
        "SEEDANCE_PROMPT",
        "SEEDANCE_PROMPT_REVIEW",
    }
    expected_all: set[str] = set()
    for segment_id in snapshot["episodes"].get(episode_id, {}).get(
        "segment_order", ()
    ):
        reviewed = [
            artifact
            for artifact in artifacts
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") in required
        ]
        current = [
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("owner_type") == "segment"
            and artifact.get("owner_id") == segment_id
            and artifact.get("artifact_type") in required
            and artifact.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        ]
        segment = snapshot["segments"].get(segment_id, {})
        character_asset_ids = set(segment.get("character_asset_ids", ()))
        characters = [
            artifact
            for artifact in snapshot["artifacts"].values()
            if artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
            and artifact.get("owner_type") in {"episode", "project"}
            and (
                artifact.get("owner_type") == "project"
                or artifact.get("owner_id") == episode_id
            )
            and artifact.get("media_metadata", {}).get("asset_type") == "character"
            and artifact.get("media_metadata", {}).get("asset_id") in character_asset_ids
        ]
        reviewed_character_ids = {
            artifact["artifact_id"]
            for artifact in artifacts
            if artifact.get("artifact_type") == "VISUAL_ASSET"
            and artifact.get("media_metadata", {}).get("asset_id") in character_asset_ids
        }
        if (
            len(reviewed) != len(required)
            or {item["artifact_type"] for item in reviewed} != required
            or {item["artifact_id"] for item in reviewed}
            != {item["artifact_id"] for item in current}
            or len(characters) != len(character_asset_ids)
            or reviewed_character_ids != {item["artifact_id"] for item in characters}
        ):
            return False
        expected_all.update(item["artifact_id"] for item in reviewed)
        expected_all.update(item["artifact_id"] for item in characters)
    return expected_all == {artifact["artifact_id"] for artifact in artifacts}


def _passed_gate_artifacts(
    snapshot: dict[str, Any],
    gate: str,
    scope_type: str,
    scope_id: str,
) -> tuple[dict[str, Any], ...]:
    for candidate_type, candidate_id in _gate_scopes(
        snapshot, gate, scope_type, scope_id
    ):
        for approval in snapshot["approvals"].values():
            if not (
                approval["gate_type"] == gate
                and approval["scope_type"] == candidate_type
                and approval["scope_id"] == candidate_id
                and approval["status"] == "APPROVED"
            ):
                continue
            matched = _approval_artifacts(
                snapshot, approval, candidate_type, candidate_id
            )
            if (
                matched
                and (
                    gate != "STORYBOARD_GATE"
                    or candidate_type != "episode"
                    or _complete_episode_storyboard_artifacts(
                        snapshot, candidate_id, matched
                    )
                )
                and all(
                    Path(artifact["relative_path"]).is_relative_to(Path("."))
                    for artifact in matched
                )
            ):
                # The actual file rehash is intentionally performed by
                # prepare_stage, which has the ProjectStore root available.
                return matched
    return ()


def _single_exact_artifact(
    artifacts: list[dict[str, Any]],
    artifact_type: str,
) -> dict[str, Any]:
    matches = [
        artifact
        for artifact in artifacts
        if artifact.get("artifact_type") == artifact_type
    ]
    if len(matches) != 1:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            f"stage requires exactly one current {artifact_type}",
        )
    return matches[0]


def _optional_exact_artifact(
    artifacts: list[dict[str, Any]],
    artifact_type: str,
) -> dict[str, Any] | None:
    matches = [
        artifact
        for artifact in artifacts
        if artifact.get("artifact_type") == artifact_type
    ]
    if len(matches) > 1:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            f"stage allows at most one current {artifact_type}",
        )
    return matches[0] if matches else None


def _ordered_segment_characters(
    snapshot: dict[str, Any],
    segment_id: str,
    artifacts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    segment = snapshot["segments"].get(segment_id, {})
    episode_id = segment.get("episode_id")
    project = snapshot.get("project")
    project_id = (
        project.get("project_id")
        if isinstance(project, dict)
        else None
    )
    logical_ids = segment.get("character_asset_ids")
    if (
        not isinstance(logical_ids, list)
        or len(logical_ids) != len(set(logical_ids))
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "segment character asset bindings must be ordered and unique",
        )
    candidates: dict[str, dict[str, Any]] = {}
    for artifact in artifacts:
        metadata = artifact.get("media_metadata", {})
        logical_id = metadata.get("asset_id")
        if (
            artifact.get("artifact_type") != "VISUAL_ASSET"
            or artifact.get("status")
            in {"STALE", "SUPERSEDED", "REJECTED"}
            or artifact.get("owner_type") not in {"episode", "project"}
            or (
                artifact.get("owner_type") == "episode"
                and artifact.get("owner_id") != episode_id
            )
            or (
                artifact.get("owner_type") == "project"
                and artifact.get("owner_id") != project_id
            )
            or metadata.get("asset_type") != "character"
            or logical_id not in logical_ids
        ):
            continue
        if logical_id in candidates:
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "segment character asset binding is ambiguous",
            )
        candidates[logical_id] = artifact
    if set(candidates) != set(logical_ids):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "segment character asset binding is incomplete",
        )
    return [candidates[logical_id] for logical_id in logical_ids]


def _ordered_storyboard_panels(
    storyboard: dict[str, Any],
    artifacts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    panels = storyboard.get("panels")
    if not isinstance(panels, list):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "storyboard panel ordering is unavailable",
        )
    ordered_ids = [
        panel.get("image_artifact_id")
        for panel in panels
        if isinstance(panel, dict)
    ]
    if (
        len(ordered_ids) != len(panels)
        or any(not isinstance(value, str) for value in ordered_ids)
        or len(ordered_ids) != len(set(ordered_ids))
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "storyboard panel artifact bindings are invalid",
        )
    candidates = {
        artifact["artifact_id"]: artifact
        for artifact in artifacts
        if artifact.get("artifact_type") == "STORYBOARD_PANEL"
    }
    if set(candidates) != set(ordered_ids):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "storyboard panel artifact bindings are incomplete",
        )
    return [candidates[artifact_id] for artifact_id in ordered_ids]


def _gate_passed(snapshot: dict[str, Any], gate: str, scope_type: str, scope_id: str) -> bool:
    return bool(
        _passed_gate_artifacts(snapshot, gate, scope_type, scope_id)
    )


def _version(snapshot: dict[str, Any], scope_type: str, scope_id: str, artifact_type: str) -> int:
    return 1 + max((int(value["version"]) for value in snapshot["artifacts"].values() if value["owner_type"] == scope_type and value["owner_id"] == scope_id and value["artifact_type"] == artifact_type), default=0)


def _completion_artifact_id(
    store: ProjectStore,
    run_id: str,
    relative: str,
    version: int,
) -> str:
    return "artifact-" + uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"{store.root}|{run_id}|{relative}|{version}",
    ).hex


def _destination(scope_type: str, scope_id: str, artifact_type: str, version: int, filename: str, episode_id: str | None = None) -> str:
    if scope_type == "segment":
        if not episode_id:
            raise CommandFailure("INVALID_INPUT", "segment artifact destination requires episode_id")
        directory = {"STORYBOARD": "04_storyboards", "STORYBOARD_GRID": "04_storyboards", "STORYBOARD_PANEL": "04_storyboards", "STORYBOARD_REVIEW": "04_storyboards", "SEEDANCE_FEASIBILITY": "05_seedance_tasks", "SEEDANCE_PROMPT_PREFLIGHT_SOURCE": "05_seedance_tasks", "SEEDANCE_PROMPT_PREFLIGHT": "05_seedance_tasks", "SEEDANCE_PROMPT_SOURCE": "05_seedance_tasks", "SEEDANCE_PROMPT": "05_seedance_tasks", "SEEDANCE_PROMPT_REVIEW": "05_seedance_tasks"}.get(artifact_type, "reports")
        parts = Path(filename).parts
        if any(part in {"", ".", ".."} for part in parts):
            raise CommandFailure("OUTPUT_SCOPE_VIOLATION", "output filename must be canonical")
        leaf, prefix = Path(parts[-1]), "/".join(parts[:-1])
        nested = f"{prefix}/" if prefix else ""
        return f"episodes/{episode_id}/{directory}/{scope_id}/{nested}{leaf.stem}.v{version:02d}{leaf.suffix}"
    if scope_type == "episode":
        directory = {"SCRIPT": "01_script", "SCRIPT_DATA": "01_script", "SCRIPT_REVIEW": "01_script", "VISUAL_CATALOG": "03_visual_assets", "VISUAL_ASSET": "03_visual_assets", "SEGMENT_PLAN": "02_segments", "SEGMENT_REVIEW": "02_segments", "STORYBOARD": "04_storyboards", "STORYBOARD_GRID": "04_storyboards", "STORYBOARD_PANEL": "04_storyboards", "STORYBOARD_REVIEW": "04_storyboards", "SEEDANCE_FEASIBILITY": "05_seedance_tasks", "SEEDANCE_PROMPT_PREFLIGHT_SOURCE": "05_seedance_tasks", "SEEDANCE_PROMPT_PREFLIGHT": "05_seedance_tasks", "SEEDANCE_PROMPT_SOURCE": "05_seedance_tasks", "SEEDANCE_PROMPT": "05_seedance_tasks", "SEEDANCE_PROMPT_REVIEW": "05_seedance_tasks"}.get(artifact_type, "reports")
        parts = Path(filename).parts if artifact_type in {"VISUAL_ASSET", "STORYBOARD_PANEL"} else (Path(filename).name,)
        if any(part in {"", ".", ".."} for part in parts):
            raise CommandFailure("OUTPUT_SCOPE_VIOLATION", "output filename must be canonical")
        leaf = Path(parts[-1])
        prefix = "/".join(parts[:-1])
        nested = f"{prefix}/" if prefix else ""
        return f"episodes/{scope_id}/{directory}/{nested}{leaf.stem}.v{version:02d}{leaf.suffix}"
    return f"reports/{Path(filename).stem}.v{version:02d}{Path(filename).suffix}"


def _confined_project_path(store: ProjectStore, relative: str, label: str) -> Path:
    candidate = Path(relative)
    if (
        not relative
        or candidate.is_absolute()
        or any(part in {"", ".", ".."} for part in candidate.parts)
    ):
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            f"{label} must be a canonical project-relative path",
            {"path": relative},
        )
    resolved = (store.root / candidate).resolve()
    if not resolved.is_relative_to(store.root):
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            f"{label} leaves the project root",
            {"path": relative},
        )
    return resolved


def _recover_pending_preparation(
    store: ProjectStore,
    stage: str,
    scope_type: str,
    scope_id: str,
    command_id: str,
    actor: str,
) -> CommandResult | None:
    intent_path = store._intent_path(command_id)
    if not intent_path.is_file():
        return None
    try:
        intent = json.loads(intent_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("CONFLICT", "transaction intent is invalid") from exc
    if not isinstance(intent, dict):
        raise CommandFailure("CONFLICT", "transaction intent is invalid")
    drafts = intent.get("drafts", [])
    files = intent.get("files", [])
    if (
        intent.get("command_id") != command_id
        or intent.get("actor") != actor
        or not isinstance(drafts, list)
        or not isinstance(files, list)
        or len(drafts) != 1
    ):
        raise CommandFailure("CONFLICT", "pending transaction is not this stage preparation")
    draft = drafts[0]
    if (
        not isinstance(draft, dict)
        or draft.get("event_type") != "AGENT_RUN_RECORDED"
        or draft.get("aggregate_type") != "agent_run"
    ):
        raise CommandFailure("CONFLICT", "pending transaction is not this stage preparation")
    payload = draft.get("payload")
    run = payload.get("agent_run") if isinstance(payload, dict) else None
    if (
        not isinstance(run, dict)
        or draft.get("aggregate_id") != run.get("run_id")
        or run.get("task_type") != stage
        or run.get("scope") != {"type": scope_type, "id": scope_id}
    ):
        raise CommandFailure("CONFLICT", "pending transaction payload does not match stage preparation")
    if len(files) != 1 + len(run.get("skill_inputs", ())):
        raise CommandFailure("CONFLICT", "pending transaction is not this stage preparation")
    expected_destinations = {
        run.get("task_packet_path"), *run.get("skill_inputs", ())
    }
    if {item.get("destination") for item in files if isinstance(item, dict)} != expected_destinations:
        raise CommandFailure("CONFLICT", "pending transaction Skill snapshots do not match run")
    file_spec = next(
        (item for item in files if item.get("destination") == run.get("task_packet_path")),
        None,
    )
    if (
        not isinstance(file_spec, dict)
        or not isinstance(file_spec.get("source"), str)
        or not isinstance(file_spec.get("destination"), str)
        or file_spec.get("destination") != run.get("task_packet_path")
        or file_spec.get("sha256") != run.get("packet_sha256")
    ):
        raise CommandFailure("CONFLICT", "pending transaction task packet does not match run")
    source = _confined_project_path(
        store,
        file_spec.get("source", ""),
        "pending task packet source",
    )
    event_draft = EventDraft(
        draft["event_type"],
        draft["aggregate_type"],
        draft["aggregate_id"],
        draft["payload"],
    )
    prepared_files = tuple(
        PreparedFile(
            _confined_project_path(store, item.get("source", ""), "pending prepared source"),
            item["destination"],
        )
        for item in files
    )
    artifact_locked = {
        relative: expected_hash
        for relative, expected_hash in run.get("locked_input_hashes", {}).items()
        if relative in run.get("locked_input_artifact_ids", {})
    }
    store.commit(
        command_id,
        actor,
        (event_draft,),
        prepared_files,
        expected_hashes=artifact_locked,
    )
    return CommandResult(
        "prepared bounded local task packet",
        {
            "run_id": run["run_id"],
            "task_packet_path": run["task_packet_path"],
            "allowed_output_root": run["allowed_output_root"],
        },
    )


def prepare_stage(store: ProjectStore, stage: str, scope_type: str, scope_id: str, command_id: str, actor: str) -> CommandResult:
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    if existing:
        run_event = next((event for event in existing if event.get("event_type") == "AGENT_RUN_RECORDED"), None)
        if not run_event:
            raise CommandFailure("CONFLICT", "command_id is already used by another mutation")
        run = run_event["payload"]["agent_run"]
        if (
            run_event.get("actor") != actor
            or run["task_type"] != stage
            or run.get("scope") != {"type": scope_type, "id": scope_id}
        ):
            raise CommandFailure("CONFLICT", "command_id payload does not match stage preparation")
        store.restore_committed_command(command_id, actor)
        return CommandResult("prepared bounded local task packet", {"run_id": run["run_id"], "task_packet_path": run["task_packet_path"], "allowed_output_root": run["allowed_output_root"]})
    recovered = _recover_pending_preparation(
        store, stage, scope_type, scope_id, command_id, actor
    )
    if recovered is not None:
        return recovered
    if stage not in STAGE_CONTRACTS:
        raise CommandFailure("INVALID_INPUT", "unsupported stage", {"stage": stage})
    if scope_type not in {"episode", "segment"}:
        raise CommandFailure("INVALID_INPUT", "specialist stages require episode or segment scope")
    if scope_type == "segment" and stage not in {"storyboard", "storyboard_review", "seedance_prompt_preflight", "seedance_prompt", "seedance_review", "video_review"}:
        raise CommandFailure("INVALID_INPUT", "only storyboard production stages use segment scope")
    _scope(store, scope_type, scope_id)
    snapshot, contract = store.snapshot(), STAGE_CONTRACTS[stage]
    if stage == "storyboard" and scope_type == "segment" and any(
        artifact.get("artifact_type") == "STORYBOARD"
        and artifact.get("owner_type") == "segment"
        and artifact.get("owner_id") == scope_id
        and artifact.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
        for artifact in snapshot["artifacts"].values()
    ):
        raise CommandFailure(
            "REDRAW_REQUIRED",
            "a current storyboard exists; prepare a storyboard redraw instead",
        )
    if any(not _gate_passed(snapshot, gate, scope_type, scope_id) for gate in contract["required_gates"]):
        raise CommandFailure("GATE_NOT_PASSED", "required gate has not passed", {"required_gates": contract["required_gates"]})
    if stage != "video_review" and any(item["scope_type"] == scope_type and item["scope_id"] == scope_id and item["status"] in {"OPEN", "IN_PROGRESS", "SUBMITTED"} for item in snapshot["repairs"].values()):
        raise CommandFailure("OPEN_BLOCKING_REPAIR", "open repair blocks stage preparation")
    gate_inputs: dict[str, dict[str, Any]] = {}
    for gate in contract["required_gates"]:
        artifacts = _passed_gate_artifacts(
            snapshot, gate, scope_type, scope_id
        )
        if not artifacts:
            raise CommandFailure(
                "GATE_NOT_PASSED",
                "required gate has not passed",
                {"required_gate": gate},
            )
        for artifact in artifacts:
            path = (store.root / artifact["relative_path"]).resolve()
            if not path.is_file() or file_sha256(path) != artifact["sha256"]:
                raise CommandFailure(
                    "APPROVAL_STALE", "approved artifact bytes changed"
                )
            if stage == "storyboard" and gate == "VISUAL_GATE":
                segment = snapshot["segments"].get(scope_id, {})
                bound_asset_ids = {
                    asset_id
                    for key in (
                        "character_asset_ids",
                        "location_asset_ids",
                        "prop_asset_ids",
                    )
                    for asset_id in segment.get(key, ())
                }
                if (
                    artifact.get("artifact_type") == "VISUAL_ASSET"
                    and artifact.get("media_metadata", {}).get("asset_id")
                    in bound_asset_ids
                ):
                    gate_inputs[artifact["artifact_id"]] = artifact
            elif (stage, gate) in {
                ("segment_plan", "VISUAL_GATE"),
                ("video_review", "STORYBOARD_GATE"),
            }:
                gate_inputs[artifact["artifact_id"]] = artifact
            elif stage in {"seedance_prompt_preflight", "seedance_prompt", "seedance_review"}:
                if artifact.get("artifact_type") == "VISUAL_ASSET":
                    gate_inputs[artifact["artifact_id"]] = artifact
    run_id = f"run-{uuid.uuid5(uuid.NAMESPACE_URL, f'{store.root}|{command_id}|{stage}|{scope_type}|{scope_id}').hex}"
    parent_episode_id = snapshot["segments"].get(scope_id, {}).get("episode_id") if scope_type == "segment" else scope_id
    selected_input_types = (
        *contract["input_types"],
        *contract.get("optional_input_types", ()),
    )
    inputs = [item for item in snapshot["artifacts"].values() if item["artifact_type"] in selected_input_types and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"} and (
        (scope_type != "segment" and item["owner_type"] == scope_type and item["owner_id"] == scope_id)
        or (scope_type == "segment" and ((item["owner_type"] == "episode" and item["owner_id"] == parent_episode_id) or (item["owner_type"] == "segment" and item["owner_id"] == scope_id)))
    )]
    available_input_types = {item["artifact_type"] for item in inputs}
    missing_input_types = sorted(set(contract["input_types"]) - available_input_types)
    if missing_input_types:
        raise CommandFailure(
            "ARTIFACT_MISSING",
            "required stage inputs are missing",
            {"missing_artifact_types": missing_input_types},
        )
    continuity_reference: dict[str, str] | None = None
    if stage == "storyboard" and scope_type == "segment":
        segment_order = list(
            snapshot["episodes"]
            .get(parent_episode_id, {})
            .get("segment_order", ())
        )
        try:
            segment_index = segment_order.index(scope_id)
        except ValueError as exc:
            raise CommandFailure(
                "INVALID_SEGMENT_ORDER",
                "storyboard segment is absent from episode order",
            ) from exc
        if segment_index > 0:
            previous_segment_id = segment_order[segment_index - 1]
            previous_panel_count = snapshot["segments"].get(
                previous_segment_id,
                {},
            ).get("panel_count")
            expected_stem = (
                f"panel_{previous_panel_count:03d}"
                if isinstance(previous_panel_count, int)
                else ""
            )
            previous_panels = [
                artifact
                for artifact in snapshot["artifacts"].values()
                if artifact.get("artifact_type") == "STORYBOARD_PANEL"
                and artifact.get("owner_type") == "segment"
                and artifact.get("owner_id") == previous_segment_id
                and artifact.get("status")
                not in {"STALE", "SUPERSEDED", "REJECTED"}
                and Path(artifact.get("relative_path", "")).name.split(
                    ".v",
                    1,
                )[0]
                == expected_stem
            ]
            if len(previous_panels) != 1:
                raise CommandFailure(
                    "ARTIFACT_MISSING",
                    "previous segment final storyboard panel is required",
                    {"previous_segment_id": previous_segment_id},
                )
            previous_panel = previous_panels[0]
            inputs.append(previous_panel)
            continuity_reference = {
                "previous_segment_id": previous_segment_id,
                "artifact_id": previous_panel["artifact_id"],
                "relative_path": previous_panel["relative_path"],
                "sha256": previous_panel["sha256"],
                "usage": (
                    "preserve spatial layout, character pose, prop state, "
                    "camera direction and lighting across the segment boundary"
                ),
            }
    inputs_by_id = {item["artifact_id"]: item for item in inputs}
    inputs_by_id.update(gate_inputs)
    inputs = list(inputs_by_id.values())
    if stage in {"seedance_prompt_preflight", "seedance_prompt", "seedance_review"}:
        relevant_character_ids = set(
            snapshot["segments"]
            .get(scope_id, {})
            .get("character_asset_ids", ())
        )
        inputs = [
            item
            for item in inputs
            if item.get("artifact_type") != "VISUAL_ASSET"
            or item.get("media_metadata", {}).get("asset_id")
            in relevant_character_ids
        ]
    locked = {item["relative_path"]: item["sha256"] for item in inputs}
    locked_artifact_ids = {
        item["relative_path"]: item["artifact_id"]
        for item in inputs
    }
    output_root = f"staging/agent-runs/{run_id}"
    packet_relative = f"task_packets/{run_id}/task.json"
    professional_bundle = None
    if stage in PROFESSIONAL_STAGES:
        professional_bundle = build_professional_skill_bundle(
            stage,
            run_id,
            Path(__file__).resolve().parents[2],
            store.root / "staging" / "task-packets" / run_id,
        )
        locked.update(professional_bundle.skill_input_hashes)
    packet = {"run_id": run_id, "stage": stage, "role": contract["role"], "scope": {"type": scope_type, "id": scope_id}, "parent_episode_id": parent_episode_id, "segment": snapshot["segments"].get(scope_id) if scope_type == "segment" else None, "allowed_input_paths": sorted(locked), "allowed_output_root": output_root, "locked_input_hashes": locked, "locked_input_artifact_ids": locked_artifact_ids, "required_outputs": list(contract["required_outputs"]), "required_tool": contract.get("required_tool"), "path_resolution": "Resolve allowed_input_paths and allowed_output_root relative to the project root containing task_packets; from an absolute task.json path, the project root is Path(task_json).parents[2].", "created_at": utc_now()}
    if professional_bundle is not None:
        packet.update({
            "professional_identity": professional_bundle.professional_identity,
            "skill_version": professional_bundle.skill_version,
            "skill_inputs": list(professional_bundle.skill_inputs),
            "skill_input_hashes": professional_bundle.skill_input_hashes,
            "professional_principles": list(professional_bundle.professional_principles),
            "decision_rules": list(professional_bundle.decision_rules),
            "forbidden_behaviors": list(professional_bundle.forbidden_behaviors),
        })
    if "output_contract" in contract:
        packet["output_contract"] = json.loads(
            json.dumps(contract["output_contract"])
        )
        if stage == "segment_plan":
            packet["output_contract"]["segments.json"]["constraints"][
                "allowed_durations_seconds"
            ] = list(
                snapshot["project"].get(
                    "seedance_allowed_durations_seconds",
                    (),
                )
            )
            packet["episode_target_duration_seconds"] = snapshot["episodes"][scope_id]["target_duration_seconds"]
    if stage in {"seedance_prompt_preflight", "seedance_prompt"}:
        packet["character_bindings"] = [
            {
                "artifact_id": character["artifact_id"],
                "logical_asset_id": character["media_metadata"]["asset_id"],
                "reference_name": character["media_metadata"]["reference_name"],
                "fixed_traits": list(
                    character["media_metadata"].get("fixed_traits", ())
                ),
                "relative_path": character["relative_path"],
                "sha256": character["sha256"],
            }
            for character in _ordered_segment_characters(
                snapshot, scope_id, inputs
            )
        ]
    if stage == "seedance_prompt_preflight":
        from ai_manga_workflow.services.seedance_prompts import (
            prompt_preflight_bindings,
        )

        packet["prompt_preflight_bindings"] = prompt_preflight_bindings(
            snapshot["segments"][scope_id]
        )
    if contract.get("required_output_globs"):
        packet["required_output_globs"] = list(
            contract["required_output_globs"]
        )
    if continuity_reference is not None:
        packet["continuity_reference"] = continuity_reference
    staged_packet = store.root / "staging" / "task-packets" / run_id / "task.json"
    staged_packet.parent.mkdir(parents=True, exist_ok=True)
    staged_packet.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    run = record_to_dict(AgentRunRecord(run_id, contract["role"], stage, packet_relative, tuple(sorted(locked)), output_root, locked, tuple(contract["required_outputs"]), packet["created_at"], None, "PREPARED", (), None, "Local task packet; no remote identity claim."))
    run["scope"] = packet["scope"]
    run["locked_input_artifact_ids"] = locked_artifact_ids
    if "output_contract" in packet:
        run["output_contract"] = packet["output_contract"]
    if "required_output_globs" in packet:
        run["required_output_globs"] = packet["required_output_globs"]
    if "continuity_reference" in packet:
        run["continuity_reference"] = packet["continuity_reference"]
    if "prompt_preflight_bindings" in packet:
        run["prompt_preflight_bindings"] = packet["prompt_preflight_bindings"]
    if "character_bindings" in packet:
        run["character_bindings"] = packet["character_bindings"]
    if professional_bundle is not None:
        for field in (
            "professional_identity", "skill_version", "skill_inputs",
            "skill_input_hashes", "professional_principles", "decision_rules",
            "forbidden_behaviors",
        ):
            run[field] = packet[field]
    run["packet_sha256"] = file_sha256(staged_packet)
    artifact_locked = {
        relative: expected_hash
        for relative, expected_hash in locked.items()
        if relative in locked_artifact_ids
    }
    store.commit(
        command_id,
        actor,
        (EventDraft("AGENT_RUN_RECORDED", "agent_run", run_id, {"agent_run": run}),),
        (
            *(professional_bundle.prepared_files if professional_bundle else ()),
            PreparedFile(staged_packet, packet_relative),
        ),
        expected_hashes=artifact_locked,
    )
    return CommandResult("prepared bounded local task packet", {"run_id": run_id, "task_packet_path": packet_relative, "allowed_output_root": output_root})


def _visual_asset_metadata(value: dict[str, Any]) -> dict[str, Any]:
    metadata = {
        key: value[key]
        for key in (
            "asset_id",
            "asset_type",
            "fixed_traits",
            "variable_traits",
            "forbidden_drift",
            "applicable_segments",
        )
    }
    if value["asset_type"] == "character":
        metadata["reference_name"] = value["reference_name"]
    return metadata


def _visual_asset_relatives(root: Path, catalog: Path) -> list[str]:
    try:
        data = json.loads(catalog.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommandFailure("INVALID_INPUT", "visual catalog must be valid JSON") from exc
    values = data.get("assets", []) if isinstance(data, dict) else []
    if not isinstance(values, list) or not values:
        raise CommandFailure("INVALID_INPUT", "visual catalog requires canonical assets")
    root = root.resolve()
    relatives: list[str] = []
    asset_ids: set[str] = set()
    canonical_paths: set[str] = set()
    for value in values:
        if not isinstance(value, dict) or any(key not in value for key in ("asset_id", "asset_type", "canonical_file", "fixed_traits", "variable_traits", "forbidden_drift", "applicable_segments")):
            raise CommandFailure("INVALID_INPUT", "visual catalog assets must use the Task 3 canonical schema")
        if not isinstance(value["asset_id"], str) or not value["asset_id"].strip() or value["asset_id"] in asset_ids:
            raise CommandFailure("INVALID_INPUT", "visual catalog asset_id must be unique")
        if value["asset_type"] == "character" and (
            not isinstance(value.get("reference_name"), str)
            or not value["reference_name"].strip()
        ):
            raise CommandFailure(
                "INVALID_INPUT",
                "character visual assets require a non-empty reference_name",
            )
        if not isinstance(value["canonical_file"], str):
            raise CommandFailure("INVALID_INPUT", "visual catalog canonical_file must be a local path")
        relative = value.get("source_file", value["canonical_file"])
        candidate = Path(relative)
        if (
            not relative
            or candidate.is_absolute()
            or candidate.as_posix() != relative
            or any(part in {"", ".", ".."} for part in candidate.parts)
            or any(character in relative for character in "*?[]")
            or relative.casefold() in canonical_paths
        ):
            raise CommandFailure(
                "INVALID_INPUT",
                "visual catalog canonical_file must be unique and canonical",
            )
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise CommandFailure(
                "ARTIFACT_MISSING",
                "visual catalog refers to missing local asset",
                {"path": relative},
            )
        relatives.append(path.relative_to(root).as_posix())
        asset_ids.add(value["asset_id"])
        canonical_paths.add(relative.casefold())
    return relatives


def _visual_assets(root: Path, catalog: Path) -> list[Path]:
    files: list[Path] = []
    for relative in _visual_asset_relatives(root, catalog):
        path = (root / relative).resolve()
        if not path.is_file():
            raise CommandFailure("ARTIFACT_MISSING", "visual catalog refers to missing local asset", {"path": relative})
        files.append(path)
    return files


def _single_locked_input(
    locked_input_artifacts: list[dict[str, Any]], artifact_type: str,
) -> dict[str, Any]:
    found = [item for item in locked_input_artifacts if item.get("artifact_type") == artifact_type]
    if len(found) != 1:
        raise CommandFailure("ARTIFACT_MISSING", f"prompt validation requires exactly one {artifact_type}")
    return found[0]


def _validate_seedance_prompt_output(
    store: ProjectStore,
    snapshot: dict[str, Any],
    scope: dict[str, Any],
    supplied_root: Path,
    locked_input_artifacts: list[dict[str, Any]],
    *,
    source_path: Path | None = None,
    prompt_path: Path | None = None,
) -> dict[str, Any]:
    from ai_manga_workflow.services.seedance_prompts import (
        compile_seedance_prompt,
        validate_prompt_source,
    )
    source_path = source_path or supplied_root / "prompt_source.json"
    prompt_path = prompt_path or supplied_root / "Seedance提示词.txt"
    try:
        source = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("INVALID_INPUT", "prompt_source.json must be valid JSON") from exc
    storyboard_artifact = _single_locked_input(locked_input_artifacts, "STORYBOARD")
    try:
        storyboard = json.loads((store.root / storyboard_artifact["relative_path"]).read_text(encoding="utf-8"))
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        raise CommandFailure("INVALID_INPUT", "locked storyboard must be readable JSON") from exc
    report = validate_prompt_source(
        source,
        snapshot["segments"].get(scope["id"], {}),
        storyboard,
        _ordered_segment_characters(snapshot, scope["id"], locked_input_artifacts),
    )
    if not report.ok:
        issue = report.errors[0]
        raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
    try:
        actual_prompt = prompt_path.read_bytes()
    except OSError as exc:
        raise CommandFailure("ARTIFACT_MISSING", "Seedance提示词.txt is required") from exc
    if actual_prompt != compile_seedance_prompt(source).encode("utf-8"):
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "Seedance提示词.txt bytes must exactly equal the compiled prompt")
    return source


def _validate_seedance_preflight_output(
    snapshot: dict[str, Any],
    scope: dict[str, Any],
    supplied_root: Path,
    locked_input_artifacts: list[dict[str, Any]],
    *,
    source_path: Path | None = None,
    prompt_path: Path | None = None,
) -> dict[str, Any]:
    from ai_manga_workflow.services.seedance_prompts import (
        compile_seedance_prompt,
        validate_prompt_preflight_source,
    )

    source_path = source_path or supplied_root / "prompt_source.json"
    prompt_path = prompt_path or supplied_root / "Seedance提示词.txt"
    try:
        source = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "INVALID_INPUT", "prompt_source.json must be valid JSON"
        ) from exc
    report = validate_prompt_preflight_source(
        source,
        snapshot["segments"].get(scope["id"], {}),
        _ordered_segment_characters(
            snapshot, scope["id"], locked_input_artifacts
        ),
    )
    if not report.ok:
        issue = report.errors[0]
        raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
    try:
        actual_prompt = prompt_path.read_bytes()
    except OSError as exc:
        raise CommandFailure(
            "ARTIFACT_MISSING", "Seedance提示词.txt is required"
        ) from exc
    if actual_prompt != compile_seedance_prompt(source).encode("utf-8"):
        raise CommandFailure(
            "ARTIFACT_HASH_MISMATCH",
            "Seedance提示词.txt bytes must exactly equal the compiled prompt",
        )
    return source


def _validate_seedance_review_output(
    snapshot: dict[str, Any],
    scope: dict[str, Any],
    supplied_root: Path,
    locked_input_artifacts: list[dict[str, Any]],
    *,
    review_path: Path | None = None,
) -> dict[str, Any]:
    from ai_manga_workflow.services.seedance_prompts import validate_prompt_review
    review_path = review_path or supplied_root / "prompt_review.json"
    try:
        review = json.loads(review_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("INVALID_INPUT", "prompt_review.json must be valid JSON") from exc
    report = validate_prompt_review(
        review,
        _single_locked_input(locked_input_artifacts, "SEEDANCE_PROMPT_SOURCE"),
        _single_locked_input(locked_input_artifacts, "SEEDANCE_PROMPT"),
        _optional_exact_artifact(locked_input_artifacts, "STORYBOARD_GRID"),
        _ordered_segment_characters(snapshot, scope["id"], locked_input_artifacts),
    )
    if not report.ok:
        issue = report.errors[0]
        raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
    return review


def _recover_task3_completion(
    store: ProjectStore,
    run: dict[str, Any],
    run_id: str,
    result_root: str | Path,
    command_id: str,
    actor: str,
    pending: dict[str, Any],
) -> CommandResult:
    stage = run["task_type"]
    scope = run.get("scope")
    if (
        not isinstance(scope, dict)
        or scope.get("type") not in {"episode", "segment"}
        or not isinstance(scope.get("id"), str)
    ):
        raise CommandFailure(
            "CONFLICT", "pending Task 3 completion scope is invalid"
        )
    expected_root = _confined_project_path(
        store, run["allowed_output_root"], "allowed output root"
    )
    if Path(result_root).resolve() != expected_root:
        raise CommandFailure(
            "CONFLICT", "pending transaction does not match result root"
        )
    packet_path = _confined_project_path(
        store, run["task_packet_path"], "task packet path"
    )
    if (
        not packet_path.is_file()
        or file_sha256(packet_path) != run.get("packet_sha256")
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "task packet is missing or changed during completion recovery",
        )
    for relative, expected_hash in run.get("locked_input_hashes", {}).items():
        path = _confined_project_path(store, relative, "locked input")
        if not path.is_file() or file_sha256(path) != expected_hash:
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "locked input changed during completion recovery",
            )
    if stage == "storyboard":
        from ai_manga_workflow.services.storyboards import (
            _segment,
            validate_storyboard,
        )

        snapshot = store.snapshot()
        pending_storyboards = [
            draft.get("payload", {}).get("artifact")
            for draft in pending.get("drafts", ())
            if isinstance(draft, dict)
            and draft.get("event_type") == "ARTIFACT_REGISTERED"
            and draft.get("payload", {}).get("artifact", {}).get("artifact_type")
            == "STORYBOARD"
        ]
        if len(pending_storyboards) != 1:
            raise CommandFailure(
                "CONFLICT", "pending completion is missing its storyboard"
            )
        pending_storyboard = pending_storyboards[0]
        formal_storyboard = _confined_project_path(
            store,
            pending_storyboard["relative_path"],
            "pending storyboard",
        )
        if (
            not formal_storyboard.is_file()
            or file_sha256(formal_storyboard) != pending_storyboard.get("sha256")
        ):
            raise CommandFailure(
                "ARTIFACT_HASH_MISMATCH",
                "pending storyboard bytes changed during recovery",
            )
        try:
            pending_storyboard_data = json.loads(
                formal_storyboard.read_text(encoding="utf-8")
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "INVALID_INPUT",
                "pending storyboard must be valid JSON during recovery",
            ) from exc
        locked_visual_hashes = {
            snapshot["artifacts"][artifact_id]["sha256"]
            for artifact_id in run.get(
                "locked_input_artifact_ids", {}
            ).values()
            if artifact_id in snapshot["artifacts"]
            and snapshot["artifacts"][artifact_id].get("artifact_type")
            == "VISUAL_ASSET"
        }
        validate_storyboard(
            pending_storyboard_data,
            _segment(store, scope["id"]),
            locked_visual_hashes,
            root=formal_storyboard.parent,
            registered=True,
        )
    if stage in {"seedance_prompt_preflight", "seedance_prompt", "seedance_review"}:
        snapshot = store.snapshot()
        locked_input_artifacts = [
            snapshot["artifacts"][artifact_id]
            for artifact_id in run.get("locked_input_artifact_ids", {}).values()
            if artifact_id in snapshot["artifacts"]
        ]
        pending_artifacts = [
            draft.get("payload", {}).get("artifact")
            for draft in pending.get("drafts", ())
            if isinstance(draft, dict) and draft.get("event_type") == "ARTIFACT_REGISTERED"
        ]

        def _pending_output(artifact_type: str) -> Path:
            found = [item for item in pending_artifacts if isinstance(item, dict) and item.get("artifact_type") == artifact_type]
            if len(found) != 1 or not isinstance(found[0].get("relative_path"), str):
                raise CommandFailure("CONFLICT", f"pending completion is missing {artifact_type}")
            path = _confined_project_path(store, found[0]["relative_path"], "pending stage output")
            if not path.is_file() or file_sha256(path) != found[0].get("sha256"):
                raise CommandFailure("ARTIFACT_HASH_MISMATCH", f"pending {artifact_type} bytes changed during recovery")
            return path

        if stage == "seedance_prompt_preflight":
            _validate_seedance_preflight_output(
                snapshot, scope, expected_root, locked_input_artifacts,
                source_path=_pending_output("SEEDANCE_PROMPT_PREFLIGHT_SOURCE"),
                prompt_path=_pending_output("SEEDANCE_PROMPT_PREFLIGHT"),
            )
        elif stage == "seedance_prompt":
            _validate_seedance_prompt_output(
                store, snapshot, scope, expected_root, locked_input_artifacts,
                source_path=_pending_output("SEEDANCE_PROMPT_SOURCE"),
                prompt_path=_pending_output("SEEDANCE_PROMPT"),
            )
        else:
            _validate_seedance_review_output(
                snapshot, scope, expected_root, locked_input_artifacts,
                review_path=_pending_output("SEEDANCE_PROMPT_REVIEW"),
            )
    if stage == "storyboard_review":
        from ai_manga_workflow.services.temporal_density import validate_storyboard_review
        try:
            review = json.loads((expected_root / "storyboard_review.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure("CONFLICT", "formal storyboard review is invalid during recovery") from exc
        report = validate_storyboard_review(review)
        if not report.ok:
            issue = report.errors[0]
            raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
    if stage == "segment_plan":
        from ai_manga_workflow.services.segments import validate_segment_plan

        plan_artifact = next(
            (
                draft.get("payload", {}).get("artifact")
                for draft in pending.get("drafts", ())
                if draft.get("event_type") == "ARTIFACT_REGISTERED"
                and draft.get("payload", {}).get("artifact", {}).get("artifact_type")
                == "SEGMENT_PLAN"
            ),
            None,
        )
        if not isinstance(plan_artifact, dict):
            raise CommandFailure(
                "CONFLICT", "pending segment completion is missing its plan artifact"
            )
        try:
            segment_plan_data = json.loads(
                _confined_project_path(
                    store, plan_artifact["relative_path"], "pending segment plan"
                ).read_text(encoding="utf-8")
            )
        except (OSError, KeyError, json.JSONDecodeError) as exc:
            raise CommandFailure(
                "INVALID_INPUT", "segments.json must be valid JSON during recovery"
            ) from exc
        if segment_plan_data.get("episode_id") != scope["id"]:
            raise CommandFailure(
                "INVALID_INPUT", "segment plan episode_id must match the prepared episode"
            )
        snapshot = store.snapshot()
        approved_assets = {
            artifact["media_metadata"]["asset_id"]
            for artifact in _passed_gate_artifacts(
                snapshot, "VISUAL_GATE", scope["type"], scope["id"]
            )
            if artifact["artifact_type"] == "VISUAL_ASSET"
        }
        validate_segment_plan(
            segment_plan_data,
            {**snapshot["project"], "approved_visual_assets": approved_assets},
            snapshot["episodes"][scope["id"]]["target_duration_seconds"],
        )
    if stage in {
        "visual",
        "segment_plan",
        "storyboard",
        "storyboard_redraw",
        "seedance_prompt_preflight",
        "seedance_prompt",
        "seedance_review",
    }:
        drafts = tuple(
            EventDraft(
                draft["event_type"],
                draft["aggregate_type"],
                draft["aggregate_id"],
                draft["payload"],
            )
            for draft in pending["drafts"]
        )
        files = tuple(
            PreparedFile(
                store.root / spec["source"],
                spec["destination"],
            )
            for spec in pending["files"]
        )
        store.recover_pending_transaction(
            command_id,
            actor,
            drafts,
            files,
            expected_hashes=run["locked_input_hashes"],
        )
        artifacts = {
            draft["payload"]["artifact"]["artifact_id"]:
            draft["payload"]["artifact"]
            for draft in pending["drafts"]
            if draft.get("event_type") == "ARTIFACT_REGISTERED"
        }
        return CommandResult(
            "recorded verified local stage outputs",
            {
                "run_id": run_id,
                "artifacts": artifacts,
                "current_phase": (
                    STAGE_CONTRACTS[stage]["next_phase"]
                    if scope["type"] == "episode"
                    else "STORYBOARD_DRAFT"
                ),
            },
        )
    snapshot = store.snapshot()
    segment_episode_id = (
        snapshot["segments"].get(scope["id"], {}).get("episode_id")
        if scope["type"] == "segment"
        else None
    )
    relatives = set(run["required_outputs"])
    visual_catalog: dict[str, Any] | None = None
    if stage == "visual":
        catalog_version = _version(
            snapshot, scope["type"], scope["id"], "VISUAL_CATALOG"
        )
        catalog_destination = _destination(
            scope["type"],
            scope["id"],
            "VISUAL_CATALOG",
            catalog_version,
            "visual_catalog.json",
        )
        catalog_path = store.root / catalog_destination
        if not catalog_path.is_file():
            raise CommandFailure(
                "CONFLICT", "formal visual catalog is missing during recovery"
            )
        try:
            visual_catalog = json.loads(
                catalog_path.read_text(encoding="utf-8")
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "CONFLICT", "formal visual catalog is invalid"
            ) from exc
        assets = (
            visual_catalog.get("assets")
            if isinstance(visual_catalog, dict)
            else None
        )
        if not isinstance(assets, list) or not assets:
            raise CommandFailure(
                "CONFLICT", "formal visual catalog has no canonical assets"
            )
        relatives.update(
            item.get("source_file", "")
            for item in assets
            if isinstance(item, dict)
        )
    elif stage == "storyboard":
        count = snapshot["segments"].get(scope["id"], {}).get("panel_count")
        if not isinstance(count, int):
            raise CommandFailure(
                "CONFLICT", "pending storyboard segment is unavailable"
            )
        relatives.update(
            f"panels/panel_{index:03d}.png"
            for index in range(1, count + 1)
        )
    if any(not relative for relative in relatives):
        raise CommandFailure(
            "CONFLICT", "pending completion output mapping is invalid"
        )
    metadata_by_relative: dict[str, dict[str, Any]] = {}
    if visual_catalog is not None:
        for item in visual_catalog["assets"]:
            source_file = item.get("source_file")
            if not isinstance(source_file, str):
                raise CommandFailure(
                    "CONFLICT",
                    "formal visual catalog omits canonical source mapping",
                )
            metadata_by_relative[source_file] = _visual_asset_metadata(item)
    allocated_versions: dict[str, int] = {}
    artifacts: list[dict[str, Any]] = []
    files: list[PreparedFile] = []
    artifacts_by_relative: dict[str, dict[str, Any]] = {}
    output_file_hashes: dict[str, str] = {}
    for relative in sorted(relatives):
        artifact_type = OUTPUT_ARTIFACT_TYPES[stage].get(
            relative,
            "STORYBOARD_PANEL"
            if stage == "storyboard" and relative.startswith("panels/")
            else "VISUAL_ASSET",
        )
        version = allocated_versions.get(
            artifact_type,
            _version(
                snapshot,
                scope["type"],
                scope["id"],
                artifact_type,
            ),
        )
        allocated_versions[artifact_type] = version + 1
        destination = _destination(
            scope["type"],
            scope["id"],
            artifact_type,
            version,
            relative,
            segment_episode_id,
        )
        formal = store.root / destination
        if not formal.is_file():
            raise CommandFailure(
                "CONFLICT",
                "formal completion output is missing during recovery",
                {"path": destination},
            )
        metadata = (
            dict(metadata_by_relative.get(relative, {}))
            if artifact_type == "VISUAL_ASSET"
            else {}
        )
        if stage == "storyboard":
            metadata["segment_id"] = scope["id"]
        if stage in {"seedance_prompt_preflight", "seedance_prompt"} and relative == "prompt_source.json":
            try:
                recovered_source = json.loads(formal.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise CommandFailure(
                    "CONFLICT", "formal prompt source is invalid during recovery"
                ) from exc
            shots = recovered_source.get("shots")
            characters = recovered_source.get("characters")
            if not isinstance(shots, list) or not isinstance(characters, list):
                raise CommandFailure(
                    "CONFLICT", "formal prompt source changed during recovery"
                )
            metadata["shot_bindings"] = [
                {"shot_number": shot.get("shot_number"), "panel_id": shot.get("panel_id")}
                for shot in shots
                if isinstance(shot, dict)
            ]
            metadata["character_asset_ids"] = [
                character.get("visual_asset_id")
                for character in characters
                if isinstance(character, dict)
            ]
        if stage == "seedance_review" and relative == "prompt_review.json":
            try:
                recovered_review = json.loads(formal.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise CommandFailure(
                    "CONFLICT", "formal prompt review is invalid during recovery"
                ) from exc
            if not isinstance(recovered_review.get("status"), str):
                raise CommandFailure(
                    "CONFLICT", "formal prompt review changed during recovery"
                )
            metadata["review_status"] = recovered_review["status"]
            metadata["grid_artifact_id"] = recovered_review.get(
                "grid_artifact_id"
            )
        artifact = record_to_dict(
            ArtifactRecord(
                _completion_artifact_id(store, run_id, relative, version),
                artifact_type,
                scope["type"],
                scope["id"],
                version,
                destination,
                file_sha256(formal),
                formal.stat().st_size,
                metadata,
                run_id,
                tuple(run["locked_input_hashes"].values()),
                "VALIDATED",
                run["started_at"],
                tuple(run.get("locked_input_artifact_ids", {}).values()),
            )
        )
        artifacts.append(artifact)
        artifacts_by_relative[relative] = artifact
        output_file_hashes[relative] = artifact["sha256"]
        files.append(PreparedFile(expected_root / relative, destination))
    if visual_catalog is not None:
        for item in visual_catalog["assets"]:
            artifact = artifacts_by_relative.get(item["source_file"])
            if (
                artifact is None
                or item.get("canonical_file") != artifact["relative_path"]
                or item.get("artifact_id") != artifact["artifact_id"]
                or item.get("sha256") != artifact["sha256"]
                or artifact["media_metadata"] != _visual_asset_metadata(item)
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "formal visual catalog bijection changed during recovery",
                )
    storyboard_data: dict[str, Any] | None = None
    if stage == "storyboard":
        storyboard_artifact = artifacts_by_relative["storyboard.json"]
        try:
            storyboard_data = json.loads(
                (store.root / storyboard_artifact["relative_path"]).read_text(
                    encoding="utf-8"
                )
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "CONFLICT", "formal storyboard is invalid during recovery"
            ) from exc
        panels = storyboard_data.get("panels")
        if (
            storyboard_data.get("segment_id") != scope["id"]
            or not isinstance(panels, list)
            or len(panels)
            != snapshot["segments"][scope["id"]]["panel_count"]
        ):
            raise CommandFailure(
                "CONFLICT", "formal storyboard binding changed during recovery"
            )
        formal_root = (
            store.root / storyboard_artifact["relative_path"]
        ).parent
        seen_ids: set[str] = set()
        for index, panel in enumerate(panels, 1):
            relative = f"panels/panel_{index:03d}.png"
            artifact = artifacts_by_relative[relative]
            image = (formal_root / panel.get("image_path", "")).resolve()
            if (
                panel.get("sequence_index") != index
                or not isinstance(panel.get("panel_id"), str)
                or not panel["panel_id"].strip()
                or panel["panel_id"] in seen_ids
                or panel.get("image_artifact_id") != artifact["artifact_id"]
                or panel.get("image_sha256") != artifact["sha256"]
                or image != (store.root / artifact["relative_path"]).resolve()
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "formal storyboard panel mapping changed during recovery",
                )
            seen_ids.add(panel["panel_id"])
    segment_plan_data: dict[str, Any] | None = None
    segment_manifests: tuple[Any, ...] = ()
    if stage == "segment_plan":
        from ai_manga_workflow.services.segments import validate_segment_plan

        plan_artifact = artifacts_by_relative["segments.json"]
        try:
            segment_plan_data = json.loads(
                (store.root / plan_artifact["relative_path"]).read_text(
                    encoding="utf-8"
                )
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "CONFLICT", "formal segment plan is invalid during recovery"
            ) from exc
        if segment_plan_data.get("episode_id") != scope["id"]:
            raise CommandFailure(
                "INVALID_INPUT",
                "segment plan episode_id must match the prepared episode",
            )
        approved_assets = {
            artifact["media_metadata"]["asset_id"]
            for artifact in _passed_gate_artifacts(
                snapshot, "VISUAL_GATE", scope["type"], scope["id"]
            )
            if artifact["artifact_type"] == "VISUAL_ASSET"
        }
        segment_manifests = validate_segment_plan(
            segment_plan_data,
            {
                **snapshot["project"],
                "approved_visual_assets": approved_assets,
            },
            snapshot["episodes"][scope["id"]]["target_duration_seconds"],
        )
        from ai_manga_workflow.services.temporal_density import validate_segment_review
        try:
            review = json.loads((store.root / artifacts_by_relative["segment_review.json"]["relative_path"]).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure("CONFLICT", "formal segment review is invalid during recovery") from exc
        report = validate_segment_review(review)
        if not report.ok:
            issue = report.errors[0]
            raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
        for manifest in segment_manifests:
            current = snapshot["segments"].get(manifest.segment_id)
            if current and current.get("episode_id") != scope["id"]:
                raise CommandFailure(
                    "CONFLICT",
                    "segment_id is already owned by another episode",
                )
    completed = {
        **run,
        "completed_at": run["started_at"],
        "result_status": "COMPLETED",
        "output_artifact_hashes": [
            artifact["sha256"] for artifact in artifacts
        ],
        "output_file_hashes": {
            relative: output_file_hashes[relative]
            for relative in sorted(output_file_hashes)
        },
    }
    if stage == "visual":
        pending_completed = next(
            (
                draft.get("payload", {}).get("agent_run")
                for draft in pending.get("drafts", ())
                if isinstance(draft, dict)
                and draft.get("event_type") == "AGENT_RUN_RECORDED"
                and draft.get("payload", {})
                .get("agent_run", {})
                .get("run_id")
                == run_id
            ),
            None,
        )
        attempt_file_hashes = (
            pending_completed.get("attempt_file_hashes")
            if isinstance(pending_completed, dict)
            else None
        )
        if not isinstance(attempt_file_hashes, dict):
            raise CommandFailure(
                "CONFLICT",
                "pending visual completion has invalid attempt evidence",
            )
        for relative, expected_hash in attempt_file_hashes.items():
            if not isinstance(relative, str):
                raise CommandFailure(
                    "CONFLICT",
                    "pending visual attempt evidence changed",
                )
            relative_path = Path(relative)
            evidence_path = (expected_root / relative_path).resolve()
            if (
                not isinstance(expected_hash, str)
                or relative_path.is_absolute()
                or relative_path.parts[:1] != ("attempts",)
                or not evidence_path.is_relative_to(expected_root)
                or not evidence_path.is_file()
                or file_sha256(evidence_path) != expected_hash
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "pending visual attempt evidence changed",
                )
        completed["attempt_file_hashes"] = attempt_file_hashes
    produced_types = {artifact["artifact_type"] for artifact in artifacts}
    replaced = [
        artifact
        for artifact in snapshot["artifacts"].values()
        if artifact["owner_type"] == scope["type"]
        and artifact["owner_id"] == scope["id"]
        and artifact["artifact_type"] in produced_types
        and artifact["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    affected_approvals = affected_current_approval_ids(
        snapshot,
        (artifact["artifact_id"] for artifact in replaced),
    )
    drafts = [
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                artifact["artifact_id"],
                {"artifact_id": artifact["artifact_id"]},
            )
            for artifact in replaced
        ),
        *(
            EventDraft(
                "APPROVAL_STALE",
                "approval",
                approval_id,
                {"approval_id": approval_id},
            )
            for approval_id in affected_approvals
        ),
        *(
            EventDraft(
                "ARTIFACT_REGISTERED",
                "artifact",
                artifact["artifact_id"],
                {"artifact": artifact},
            )
            for artifact in artifacts
        ),
        EventDraft(
            "AGENT_RUN_RECORDED",
            "agent_run",
            run_id,
            {"agent_run": completed},
        ),
    ]
    if stage == "segment_plan":
        assert segment_plan_data is not None
        drafts.extend(
            EventDraft(
                "SEGMENT_REGISTERED",
                "segment",
                manifest.segment_id,
                {
                    "segment": {
                        **record_to_dict(manifest),
                        **{
                            key: segment_plan_data["segments"][index][key]
                            for key in (
                                "character_asset_ids",
                                "location_asset_ids",
                                "prop_asset_ids",
                            )
                        },
                    }
                },
            )
            for index, manifest in enumerate(segment_manifests)
        )
        drafts.append(
            EventDraft(
                "EPISODE_CONFIGURED",
                "episode",
                scope["id"],
                {
                    "episode_id": scope["id"],
                    "episode": {
                        "episode_id": scope["id"],
                        "segment_order": [
                            manifest.segment_id
                            for manifest in segment_manifests
                        ],
                        "updated_at": run["started_at"],
                    },
                },
            )
        )
    phase: str | None = None
    if scope["type"] == "episode":
        phase = STAGE_CONTRACTS[stage]["next_phase"]
        drafts.append(
            EventDraft(
                "EPISODE_PHASE_SET",
                "episode",
                scope["id"],
                {
                    "episode_id": scope["id"],
                    "current_phase": phase,
                },
            )
        )
    elif stage in {"storyboard", "storyboard_review", "seedance_prompt_preflight", "seedance_prompt", "seedance_review"}:
        phase = "STORYBOARD_DRAFT"
        drafts.append(
            EventDraft(
                "SEGMENT_PHASE_SET",
                "segment",
                scope["id"],
                {
                    "segment_id": scope["id"],
                    "current_phase": phase,
                },
            )
        )
    store.recover_pending_transaction(
        command_id,
        actor,
        tuple(drafts),
        tuple(files),
        expected_hashes=run["locked_input_hashes"],
    )
    return CommandResult(
        "recorded verified local stage outputs",
        {
            "run_id": run_id,
            "artifacts": {
                artifact["artifact_id"]: artifact for artifact in artifacts
            },
            "current_phase": phase,
        },
    )


def _recover_pending_completion(
    store: ProjectStore,
    run: dict[str, Any],
    run_id: str,
    result_root: str | Path,
    command_id: str,
    actor: str,
    pending: dict[str, Any],
) -> CommandResult:
    if pending.get("actor") != actor:
        raise CommandFailure("CONFLICT", "pending completion belongs to another actor")
    if run["task_type"] in {
        "visual",
        "segment_plan",
        "storyboard",
            "storyboard_redraw",
            "storyboard_review",
            "seedance_prompt_preflight",
            "seedance_prompt",
            "seedance_review",
    }:
        return _recover_task3_completion(
            store,
            run,
            run_id,
            result_root,
            command_id,
            actor,
            pending,
        )
    completed_runs = [
        draft.get("payload", {}).get("agent_run")
        for draft in pending["drafts"]
        if isinstance(draft, dict)
        and draft.get("event_type") == "AGENT_RUN_RECORDED"
    ]
    artifacts = [
        draft.get("payload", {}).get("artifact")
        for draft in pending["drafts"]
        if isinstance(draft, dict)
        and draft.get("event_type") == "ARTIFACT_REGISTERED"
    ]
    completed = completed_runs[0] if len(completed_runs) == 1 else None
    immutable_fields = (
        "run_id", "role", "task_type", "task_packet_path", "allowed_output_root",
        "locked_input_hashes", "locked_input_artifact_ids", "required_outputs",
        "packet_sha256", "scope",
    )
    expected_root = _confined_project_path(
        store, run["allowed_output_root"], "allowed output root"
    )
    if (
        not isinstance(completed, dict)
        or completed.get("run_id") != run_id
        or completed.get("result_status") != "COMPLETED"
        or any(completed.get(key) != run.get(key) for key in immutable_fields)
        or Path(result_root).resolve() != expected_root
        or pending.get("expected_hashes") != run.get("locked_input_hashes", {})
    ):
        raise CommandFailure("CONFLICT", "pending transaction does not match stage completion")
    packet_path = _confined_project_path(
        store, run["task_packet_path"], "task packet path"
    )
    if (
        not packet_path.is_file()
        or file_sha256(packet_path) != run.get("packet_sha256")
    ):
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "task packet is missing or changed during completion recovery",
        )
    recorded_hashes = completed.get("output_file_hashes", {})
    stage = run["task_type"]
    scope = run.get("scope")
    if (
        not isinstance(recorded_hashes, dict)
        or not isinstance(scope, dict)
        or scope.get("type") not in {"project", "episode"}
        or not isinstance(scope.get("id"), str)
        or any(
            not isinstance(relative, str) or not isinstance(sha256, str)
            for relative, sha256 in recorded_hashes.items()
        )
    ):
        raise CommandFailure("CONFLICT", "pending transaction has invalid completion outputs")

    required = set(run["required_outputs"])
    expected_relatives = set(required)
    if stage == "visual":
        catalog_relative = "visual_catalog.json"
        if catalog_relative not in recorded_hashes:
            raise CommandFailure("CONFLICT", "pending visual completion has no catalog")
        catalog_version = _version(
            store.snapshot(),
            scope["type"],
            scope["id"],
            "VISUAL_CATALOG",
        )
        catalog_destination = _destination(
            scope["type"],
            scope["id"],
            "VISUAL_CATALOG",
            catalog_version,
            catalog_relative,
        )
        catalog_source = expected_root / catalog_relative
        catalog_formal = store.root / catalog_destination
        catalog_path = (
            catalog_source if catalog_source.is_file() else catalog_formal
        )
        if not catalog_path.is_file():
            raise CommandFailure(
                "CONFLICT", "pending visual completion catalog is unavailable"
            )
        expected_relatives.update(
            _visual_asset_relatives(expected_root, catalog_path)
        )
    if set(recorded_hashes) != expected_relatives:
        raise CommandFailure(
            "CONFLICT", "pending transaction has a changed completion output set"
        )
    if len(artifacts) != len(expected_relatives):
        raise CommandFailure(
            "CONFLICT", "pending transaction has a changed artifact mapping"
        )

    snapshot = store.snapshot()
    allocated_versions: dict[str, int] = {}
    expected_artifacts: list[dict[str, Any]] = []
    expected_files: list[PreparedFile] = []
    for relative, artifact in zip(sorted(expected_relatives), artifacts):
        if (
            not isinstance(artifact, dict)
            or not isinstance(artifact.get("artifact_id"), str)
            or not artifact["artifact_id"].startswith("artifact-")
            or not isinstance(artifact.get("created_at"), str)
        ):
            raise CommandFailure(
                "CONFLICT", "pending transaction has an invalid completion artifact"
            )
        artifact_type = OUTPUT_ARTIFACT_TYPES[stage].get(
            relative, "VISUAL_ASSET"
        )
        version = allocated_versions.get(
            artifact_type,
            _version(snapshot, scope["type"], scope["id"], artifact_type),
        )
        allocated_versions[artifact_type] = version + 1
        destination = _destination(
            scope["type"],
            scope["id"],
            artifact_type,
            version,
            relative,
        )
        source = (expected_root / relative).resolve()
        formal = (store.root / destination).resolve()
        if not source.is_relative_to(expected_root):
            raise CommandFailure(
                "CONFLICT", "pending completion source leaves output root"
            )
        current = source if source.is_file() else formal
        if (
            not current.is_file()
            or file_sha256(current) != recorded_hashes[relative]
        ):
            raise CommandFailure(
                "CONFLICT", "pending completion output bytes changed"
            )
        expected_artifact = record_to_dict(
            ArtifactRecord(
                artifact["artifact_id"],
                artifact_type,
                scope["type"],
                scope["id"],
                version,
                destination,
                recorded_hashes[relative],
                current.stat().st_size,
                {},
                run_id,
                tuple(run["locked_input_hashes"].values()),
                "VALIDATED",
                artifact["created_at"],
                tuple(run.get("locked_input_artifact_ids", {}).values()),
            )
        )
        if artifact != expected_artifact:
            raise CommandFailure(
                "CONFLICT", "pending transaction has a changed completion artifact"
            )
        expected_artifacts.append(expected_artifact)
        expected_files.append(PreparedFile(source, destination))

    if not isinstance(completed.get("completed_at"), str):
        raise CommandFailure(
            "CONFLICT", "pending transaction has an invalid completion time"
        )
    expected_completed = {
        **run,
        "completed_at": completed["completed_at"],
        "result_status": "COMPLETED",
        "output_artifact_hashes": [
            item["sha256"] for item in expected_artifacts
        ],
        "output_file_hashes": {
            relative: recorded_hashes[relative]
            for relative in sorted(recorded_hashes)
        },
    }
    if completed != expected_completed:
        raise CommandFailure(
            "CONFLICT", "pending transaction has a changed completed run"
        )

    produced_types = {item["artifact_type"] for item in expected_artifacts}
    replaced = [
        item
        for item in snapshot["artifacts"].values()
        if item["owner_type"] == scope["type"]
        and item["owner_id"] == scope["id"]
        and item["artifact_type"] in produced_types
        and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    affected_approvals = affected_current_approval_ids(
        snapshot,
        (item["artifact_id"] for item in replaced),
    )
    drafts = [
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED",
                "artifact",
                item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        *(
            EventDraft(
                "APPROVAL_STALE",
                "approval",
                approval_id,
                {"approval_id": approval_id},
            )
            for approval_id in affected_approvals
        ),
        *(
            EventDraft(
                "ARTIFACT_REGISTERED",
                "artifact",
                item["artifact_id"],
                {"artifact": item},
            )
            for item in expected_artifacts
        ),
        EventDraft(
            "AGENT_RUN_RECORDED",
            "agent_run",
            run_id,
            {"agent_run": expected_completed},
        ),
    ]
    phase = None
    if scope["type"] == "episode":
        phase = STAGE_CONTRACTS[stage]["next_phase"]
        drafts.append(
            EventDraft(
                "EPISODE_PHASE_SET",
                "episode",
                scope["id"],
                {"episode_id": scope["id"], "current_phase": phase},
            )
        )
    store.recover_pending_transaction(
        command_id,
        actor,
        tuple(drafts),
        tuple(expected_files),
        expected_hashes=run["locked_input_hashes"],
    )
    return CommandResult(
        "recorded verified local stage outputs",
        {
            "run_id": run_id,
            "artifacts": {
                artifact["artifact_id"]: artifact
                for artifact in expected_artifacts
            },
            "current_phase": phase
            if scope.get("type") == "episode"
            else None,
        },
    )


def _complete_storyboard_redraw(
    store: ProjectStore,
    snapshot: dict[str, Any],
    run: dict[str, Any],
    run_id: str,
    supplied_root: Path,
    command_id: str,
    actor: str,
) -> CommandResult:
    from ai_manga_workflow.services.storyboard_revisions import (
        _GENERIC_SEMANTIC_FIELDS,
        build_storyboard_grid,
    )
    from ai_manga_workflow.services.storyboards import (
        PANEL_FIELDS,
        _segment,
        validate_storyboard,
    )

    scope = run["scope"]
    segment_id = scope["id"]
    segment_episode_id = snapshot["segments"][segment_id]["episode_id"]
    redraw = run.get("redraw", {})
    mode = redraw.get("mode")
    panel_id = redraw.get("panel_id")
    current = [
        item
        for item in snapshot["artifacts"].values()
        if item.get("owner_type") == "segment"
        and item.get("owner_id") == segment_id
        and item.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    boards = [item for item in current if item["artifact_type"] == "STORYBOARD"]
    grids = [item for item in current if item["artifact_type"] == "STORYBOARD_GRID"]
    if len(boards) != 1 or len(grids) != 1:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "redraw completion requires one current storyboard and grid",
        )
    old_board, old_grid = boards[0], grids[0]
    old_board_path = store.root / old_board["relative_path"]
    try:
        old_data = json.loads(old_board_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure(
            "TASK_PACKET_STALE", "current storyboard is missing or invalid"
        ) from exc
    old_panel_artifacts: list[dict[str, Any]] = []
    for panel in old_data.get("panels", ()):
        artifact = snapshot["artifacts"].get(panel.get("image_artifact_id"))
        if (
            artifact is None
            or artifact.get("artifact_type") != "STORYBOARD_PANEL"
            or artifact.get("owner_id") != segment_id
            or artifact.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}
            or artifact.get("sha256") != panel.get("image_sha256")
        ):
            raise CommandFailure(
                "TASK_PACKET_STALE", "current storyboard panel binding changed"
            )
        old_panel_artifacts.append(artifact)

    def _semantic_storyboard(document: dict[str, Any]) -> dict[str, Any]:
        pixel_render_fields = {
            "image_path", "image_artifact_id", "image_sha256",
        }
        normalized = {
            field: value
            for field, value in document.items()
            if field != "panels"
        }
        normalized["panels"] = []
        for panel in document.get("panels", ()):
            semantic_panel = {
                field: value
                for field, value in panel.items()
                if field not in pixel_render_fields
            }
            if any(
                field not in semantic_panel
                for field in _GENERIC_SEMANTIC_FIELDS
            ):
                semantic_panel = {
                    "__missing_locked_semantic_field__": True,
                    **semantic_panel,
                }
            normalized["panels"].append(semantic_panel)
        return normalized

    def _require_generic_semantic_identity(
        replacement: dict[str, Any],
        original: dict[str, Any],
    ) -> None:
        if run.get("revision_authorization", {}).get("revision_kind") != "generic":
            return
        if _semantic_storyboard(replacement) != _semantic_storyboard(original):
            raise CommandFailure(
                "UNAUTHORIZED_STORY_CHANGE",
                "generic redraw may change pixels only; storyboard semantics are locked",
            )

    locked_artifacts = tuple(
        snapshot["artifacts"].get(artifact_id)
        for artifact_id in run.get("locked_input_artifact_ids", {}).values()
    )
    approved_visual_artifacts = tuple(
        item
        for item in locked_artifacts
        if item is not None and item.get("artifact_type") == "VISUAL_ASSET"
    )
    approved_hashes = {item["sha256"] for item in approved_visual_artifacts}
    locked_segment_plans = tuple(
        item
        for item in locked_artifacts
        if item is not None and item.get("artifact_type") == "SEGMENT_PLAN"
    )
    if len(locked_segment_plans) != 1:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "redraw requires exactly one locked segment plan",
        )
    locked_segment_plan = locked_segment_plans[0]

    def panel_visual_dependencies(panel: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        dependencies: list[dict[str, Any]] = []
        for visual_hash in panel["visual_asset_hashes"]:
            matches = [
                item
                for item in approved_visual_artifacts
                if item["sha256"] == visual_hash
            ]
            if len(matches) != 1:
                raise CommandFailure(
                    "TASK_PACKET_STALE",
                    "redraw panel visual input is not uniquely bound",
                    {"sha256": visual_hash},
                )
            if matches[0] not in dependencies:
                dependencies.append(matches[0])
        return tuple(dependencies)
    created_at = run["started_at"]
    artifacts: list[dict[str, Any]] = []
    files: list[PreparedFile] = []
    panel_artifacts: list[dict[str, Any]]
    storyboard_source: Path

    if mode == "full":
        storyboard_source = supplied_root / "storyboard.json"
        try:
            storyboard_data = json.loads(storyboard_source.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "INVALID_INPUT", "storyboard.json must be valid JSON"
            ) from exc
        validate_storyboard(
            storyboard_data,
            _segment(store, segment_id),
            approved_hashes,
            root=supplied_root,
        )
        _require_generic_semantic_identity(storyboard_data, old_data)
        panel_artifacts = []
        next_panel_version = _version(
            snapshot, "segment", segment_id, "STORYBOARD_PANEL"
        )
        for index, panel in enumerate(storyboard_data["panels"], 1):
            relative = f"panels/panel_{index:03d}.png"
            source = supplied_root / relative
            version = next_panel_version + index - 1
            destination = _destination(
                "segment", segment_id, "STORYBOARD_PANEL", version,
                relative, segment_episode_id,
            )
            visual_dependencies = panel_visual_dependencies(panel)
            artifact = record_to_dict(
                ArtifactRecord(
                    _completion_artifact_id(store, run_id, relative, version),
                    "STORYBOARD_PANEL", "segment", segment_id, version,
                    destination, file_sha256(source), source.stat().st_size,
                    {"segment_id": segment_id}, run_id,
                    tuple(
                        item["sha256"] for item in visual_dependencies
                    ), "VALIDATED",
                    created_at,
                    tuple(
                        item["artifact_id"] for item in visual_dependencies
                    ),
                )
            )
            panel_artifacts.append(artifact)
            files.append(PreparedFile(source, destination))
    elif mode == "panel":
        update_source = supplied_root / "panel_update.json"
        try:
            update = json.loads(update_source.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "INVALID_INPUT", "panel_update.json must be valid JSON"
            ) from exc
        if (
            not isinstance(update, dict)
            or set(update) != {"segment_id", "panel"}
            or update.get("segment_id") != segment_id
            or not isinstance(update.get("panel"), dict)
        ):
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "panel_update.json must bind exactly one panel to the prepared segment",
            )
        try:
            panel_index = next(
                index
                for index, panel in enumerate(old_data["panels"])
                if panel.get("panel_id") == panel_id
            )
        except StopIteration as exc:
            raise CommandFailure(
                "TASK_PACKET_STALE", "redraw panel is no longer current"
            ) from exc
        old_panel = old_data["panels"][panel_index]
        replacement = update["panel"]
        for field in ("panel_id", "sequence_index", "story_beat"):
            if replacement.get(field) != old_panel.get(field):
                raise CommandFailure(
                    "INVALID_STORYBOARD_SEQUENCE",
                    f"targeted redraw must preserve {field}",
                )
        if (
            set(replacement)
            != set(PANEL_FIELDS) | {"image_artifact_id", "image_sha256"}
            or not isinstance(replacement.get("visual_asset_hashes"), list)
            or not replacement["visual_asset_hashes"]
            or not set(replacement["visual_asset_hashes"]).issubset(approved_hashes)
        ):
            raise CommandFailure(
                "INVALID_STORYBOARD_SEQUENCE",
                "targeted redraw panel does not satisfy the storyboard contract",
            )
        _require_generic_semantic_identity(
            {"segment_id": segment_id, "panels": [replacement]},
            {"segment_id": segment_id, "panels": [old_panel]},
        )
        relative = f"panels/panel_{panel_index + 1:03d}.png"
        source = supplied_root / relative
        version = _version(
            snapshot, "segment", segment_id, "STORYBOARD_PANEL"
        )
        destination = _destination(
            "segment", segment_id, "STORYBOARD_PANEL", version,
            relative, segment_episode_id,
        )
        visual_dependencies = panel_visual_dependencies(replacement)
        new_panel = record_to_dict(
            ArtifactRecord(
                _completion_artifact_id(store, run_id, relative, version),
                "STORYBOARD_PANEL", "segment", segment_id, version,
                destination, file_sha256(source), source.stat().st_size,
                {"segment_id": segment_id}, run_id,
                tuple(item["sha256"] for item in visual_dependencies),
                "VALIDATED",
                created_at,
                tuple(item["artifact_id"] for item in visual_dependencies),
            )
        )
        panel_artifacts = list(old_panel_artifacts)
        panel_artifacts[panel_index] = new_panel
        storyboard_data = json.loads(json.dumps(old_data))
        storyboard_data["panels"][panel_index] = dict(replacement)
        files.append(PreparedFile(source, destination))
        storyboard_source = update_source
    else:
        raise CommandFailure("TASK_PACKET_STALE", "redraw mode is invalid")

    storyboard_version = _version(snapshot, "segment", segment_id, "STORYBOARD")
    storyboard_destination = _destination(
        "segment", segment_id, "STORYBOARD", storyboard_version,
        "storyboard.json", segment_episode_id,
    )
    formal_root = (store.root / storyboard_destination).parent
    for panel, artifact in zip(storyboard_data["panels"], panel_artifacts):
        panel["image_path"] = (
            (store.root / artifact["relative_path"]).relative_to(formal_root).as_posix()
        )
        panel["image_artifact_id"] = artifact["artifact_id"]
        panel["image_sha256"] = artifact["sha256"]
    storyboard_source.write_text(
        json.dumps(storyboard_data, ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    storyboard_artifact = record_to_dict(
        ArtifactRecord(
            _completion_artifact_id(
                store, run_id, "storyboard.json", storyboard_version
            ),
            "STORYBOARD", "segment", segment_id, storyboard_version,
            storyboard_destination, file_sha256(storyboard_source),
            storyboard_source.stat().st_size, {"segment_id": segment_id}, run_id,
            tuple(
                [item["sha256"] for item in panel_artifacts]
                + [locked_segment_plan["sha256"]]
            ), "VALIDATED",
            created_at, tuple(
                [item["artifact_id"] for item in panel_artifacts]
                + [locked_segment_plan["artifact_id"]]
            ),
        )
    )
    artifacts.extend(
        [storyboard_artifact]
        + (
            panel_artifacts
            if mode == "full"
            else [panel_artifacts[panel_index]]
        )
    )
    files.append(PreparedFile(storyboard_source, storyboard_destination))

    ordered_panel_sources = [
        (
            supplied_root / f"panels/panel_{index:03d}.png"
            if mode == "full" or index - 1 == panel_index
            else store.root / artifact["relative_path"]
        )
        for index, artifact in enumerate(panel_artifacts, 1)
    ]
    grid_source = supplied_root / "storyboard_grid.png"
    build_storyboard_grid(ordered_panel_sources, grid_source)
    grid_version = _version(
        snapshot, "segment", segment_id, "STORYBOARD_GRID"
    )
    grid_destination = _destination(
        "segment", segment_id, "STORYBOARD_GRID", grid_version,
        "storyboard_grid.png", segment_episode_id,
    )
    grid_artifact = record_to_dict(
        ArtifactRecord(
            _completion_artifact_id(
                store, run_id, "storyboard_grid.png", grid_version
            ),
            "STORYBOARD_GRID", "segment", segment_id, grid_version,
            grid_destination, file_sha256(grid_source), grid_source.stat().st_size,
            {"segment_id": segment_id}, run_id,
            tuple(item["sha256"] for item in panel_artifacts),
            "VALIDATED", created_at,
            tuple(item["artifact_id"] for item in panel_artifacts),
        )
    )
    artifacts.append(grid_artifact)
    files.append(PreparedFile(grid_source, grid_destination))

    replaced = (
        [old_board, old_grid, *old_panel_artifacts]
        if mode == "full"
        else [old_board, old_grid, old_panel_artifacts[panel_index]]
    )
    affected_approvals = affected_current_approval_ids(
        snapshot, (item["artifact_id"] for item in replaced)
    )
    completed = {
        **run,
        "completed_at": created_at,
        "result_status": "COMPLETED",
        "output_artifact_hashes": [item["sha256"] for item in artifacts],
        "output_file_hashes": {
            **{
                (
                    "storyboard.json"
                    if mode == "full"
                    else "panel_update.json"
                ): storyboard_artifact["sha256"],
            },
            **{
                f"panels/panel_{index:03d}.png": artifact["sha256"]
                for index, artifact in enumerate(panel_artifacts, 1)
                if mode == "full" or index - 1 == panel_index
            },
            "storyboard_grid.png": grid_artifact["sha256"],
        },
    }
    drafts = [
        *(
            EventDraft(
                "ARTIFACT_SUPERSEDED", "artifact", item["artifact_id"],
                {"artifact_id": item["artifact_id"]},
            )
            for item in replaced
        ),
        *(
            EventDraft(
                "APPROVAL_STALE", "approval", approval_id,
                {"approval_id": approval_id},
            )
            for approval_id in affected_approvals
        ),
        *(
            EventDraft(
                "ARTIFACT_REGISTERED", "artifact", item["artifact_id"],
                {"artifact": item},
            )
            for item in artifacts
        ),
        EventDraft(
            "AGENT_RUN_RECORDED", "agent_run", run_id,
            {"agent_run": completed},
        ),
        EventDraft(
            "SEGMENT_PHASE_SET", "segment", segment_id,
            {"segment_id": segment_id, "current_phase": "STORYBOARD_DRAFT"},
        ),
    ]
    store.commit(
        command_id, actor, tuple(drafts), tuple(files),
        expected_hashes=run["locked_input_hashes"],
    )
    return CommandResult(
        "recorded verified local stage outputs",
        {
            "run_id": run_id,
            "artifacts": {item["artifact_id"]: item for item in artifacts},
            "current_phase": "STORYBOARD_DRAFT",
        },
    )


def _revalidate_redraw_authorization(
    store: ProjectStore,
    run: dict[str, Any],
) -> None:
    if run.get("task_type") != "storyboard_redraw":
        return
    authorization = run.get("revision_authorization")
    scope = run.get("scope")
    if not isinstance(authorization, dict) or not isinstance(scope, dict):
        raise CommandFailure(
            "TASK_PACKET_STALE", "redraw authorization contract is missing",
        )
    from ai_manga_workflow.services.storyboard_revisions import (
        revision_authorization,
    )
    expected, _ = revision_authorization(
        store,
        scope.get("type"),
        scope.get("id"),
        authorization.get("revision_kind"),
        authorization.get("decision_artifact_id"),
    )
    if expected != authorization:
        raise CommandFailure(
            "TASK_PACKET_STALE",
            "redraw review/decision authorization changed after preparation",
        )


def complete_stage(store: ProjectStore, run_id: str, result_root: str | Path, command_id: str, actor: str) -> CommandResult:
    snapshot = store.snapshot()
    run = snapshot["agent_runs"].get(run_id)
    if not run:
        raise CommandFailure("INVALID_INPUT", "run_id does not exist")
    if run.get("result_status") != "COMPLETED":
        _revalidate_redraw_authorization(store, run)
    existing = [event for event in store._read_event_dicts() if event.get("command_id") == command_id]
    pending = store.pending_transaction(command_id) if not existing else None
    if pending is not None:
        return _recover_pending_completion(
            store, run, run_id, result_root, command_id, actor, pending
        )
    completed_replay: dict[str, Any] | None = None
    if existing:
        completed_replay = next((event for event in existing if event.get("event_type") == "AGENT_RUN_RECORDED" and event.get("payload", {}).get("agent_run", {}).get("run_id") == run_id and event["payload"]["agent_run"].get("result_status") == "COMPLETED"), None)
        expected_replay_root = _confined_project_path(store, run["allowed_output_root"], "allowed output root")
        if (
            completed_replay is None
            or completed_replay.get("actor") != actor
            or Path(result_root).resolve() != expected_replay_root
        ):
            raise CommandFailure("CONFLICT", "command_id is already used by another mutation")
    packet_path = _confined_project_path(store, run["task_packet_path"], "task packet path")
    try:
        packet = json.loads(packet_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandFailure("TASK_PACKET_STALE", "task packet is missing or invalid") from exc
    if file_sha256(packet_path) != run.get("packet_sha256"):
        raise CommandFailure("TASK_PACKET_STALE", "task packet bytes changed after preparation")
    expected_fields = {"run_id": run_id, "stage": run["task_type"], "role": run["role"], "allowed_input_paths": list(run["allowed_input_paths"]), "allowed_output_root": run["allowed_output_root"], "locked_input_hashes": run["locked_input_hashes"], "locked_input_artifact_ids": run.get("locked_input_artifact_ids", {}), "required_outputs": list(run["required_outputs"])}
    if "output_contract" in run:
        expected_fields["output_contract"] = run["output_contract"]
    if "required_output_globs" in run:
        expected_fields["required_output_globs"] = run[
            "required_output_globs"
        ]
    if "continuity_reference" in run:
        expected_fields["continuity_reference"] = run[
            "continuity_reference"
        ]
    for field in (
        "professional_identity", "skill_version", "skill_inputs",
        "skill_input_hashes", "professional_principles", "decision_rules",
        "forbidden_behaviors",
    ):
        if field in run:
            expected_fields[field] = run[field]
    if "redraw" in run:
        expected_fields["redraw"] = run["redraw"]
    if "revision_decision" in run:
        expected_fields["revision_decision"] = run["revision_decision"]
    if "revision_authorization" in run:
        expected_fields["revision_authorization"] = run[
            "revision_authorization"
        ]
    if any(packet.get(key) != value for key, value in expected_fields.items()):
        raise CommandFailure("TASK_PACKET_STALE", "task packet contract differs from recorded run")
    expected_root = _confined_project_path(store, run["allowed_output_root"], "allowed output root")
    supplied_root = Path(result_root).resolve()
    if supplied_root != expected_root:
        raise CommandFailure("OUTPUT_SCOPE_VIOLATION", "result root differs from task packet output root")
    for relative, expected_hash in run["locked_input_hashes"].items():
        try:
            path = _confined_project_path(store, relative, "locked input")
        except CommandFailure as exc:
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "locked input path is not canonical",
                {"path": relative},
            ) from exc
        if not path.is_file() or file_sha256(path) != expected_hash:
            raise CommandFailure("TASK_PACKET_STALE", "locked input changed after preparation", {"path": relative})
        artifact_id = run.get("locked_input_artifact_ids", {}).get(relative)
        if artifact_id is None:
            if relative in run.get("skill_inputs", ()):
                continue
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "locked input is missing its artifact binding",
                {"path": relative},
            )
        artifact = snapshot["artifacts"].get(artifact_id)
        if (
            artifact is None
                or artifact.get("relative_path") != relative
                or artifact.get("sha256") != expected_hash
                or (
                    completed_replay is None
                    and run["result_status"] != "COMPLETED"
                    and artifact.get("status")
                    in {"STALE", "SUPERSEDED", "REJECTED"}
                )
        ):
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "locked input artifact is no longer current",
                {
                    "path": relative,
                    "artifact_id": artifact_id,
                },
            )
    stage, scope = run["task_type"], run.get("scope", packet["scope"])
    locked_input_artifacts = [
        snapshot["artifacts"][artifact_id]
        for artifact_id in run.get("locked_input_artifact_ids", {}).values()
        if artifact_id in snapshot["artifacts"]
    ]
    if stage == "visual":
        current_references = {
            item["relative_path"]: item["sha256"]
            for item in snapshot["artifacts"].values()
            if item.get("artifact_type") == "VISUAL_REFERENCE"
            and item.get("owner_type") == scope.get("type")
            and item.get("owner_id") == scope.get("id")
            and item.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
        }
        locked_references = {
            relative: expected_hash
            for relative, expected_hash in run["locked_input_hashes"].items()
            if snapshot["artifacts"]
            .get(run.get("locked_input_artifact_ids", {}).get(relative), {})
            .get("artifact_type")
            == "VISUAL_REFERENCE"
        }
        if current_references != locked_references:
            raise CommandFailure(
                "TASK_PACKET_STALE",
                "visual references changed after task packet preparation",
            )
    if not supplied_root.is_dir():
        raise CommandFailure("ARTIFACT_MISSING", "result root is missing")
    required = set(run["required_outputs"])
    actual = {item.relative_to(supplied_root).as_posix() for item in supplied_root.rglob("*") if item.is_file()}
    evidence_only_replay = (
        completed_replay is not None
        and stage == "visual"
        and bool(actual)
        and all(Path(relative).parts[:1] == ("attempts",) for relative in actual)
    )
    if (
        (completed_replay is not None or run["result_status"] == "COMPLETED")
        and (not actual or evidence_only_replay)
    ):
        if evidence_only_replay and run.get("attempt_file_hashes") is not None:
            current_attempt_hashes = {
                relative: file_sha256(supplied_root / relative)
                for relative in sorted(actual)
            }
            if current_attempt_hashes != run["attempt_file_hashes"]:
                raise CommandFailure(
                    "CONFLICT",
                    "visual attempt evidence changed after stage completion",
                )
        artifacts = {
            key: item
            for key, item in snapshot["artifacts"].items()
            if item.get("producer_run_id") == run_id
        }
        recorded_hashes = (
            completed_replay["payload"]["agent_run"]
            if completed_replay is not None
            else run
        ).get("output_file_hashes", {})
        current_hashes: list[str] = []
        for artifact in artifacts.values():
            artifact_path = _confined_project_path(
                store,
                artifact["relative_path"],
                "completed artifact",
            )
            if (
                not artifact_path.is_file()
                or file_sha256(artifact_path) != artifact["sha256"]
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "completed artifact bytes changed before command replay",
                )
            current_hashes.append(artifact["sha256"])
        if sorted(current_hashes) != sorted(recorded_hashes.values()):
            raise CommandFailure(
                "CONFLICT",
                "completed artifacts do not match recorded output hashes",
            )
        if completed_replay is not None:
            store.restore_committed_command(command_id, actor)
        return CommandResult(
            "recorded verified local stage outputs",
            {
                "run_id": run_id,
                "artifacts": artifacts,
                "current_phase": snapshot["episodes"].get(scope["id"], {}).get("current_phase"),
            },
        )
    evidence_only_completed_run = (
        completed_replay is None
        and run["result_status"] == "COMPLETED"
        and stage == "visual"
        and bool(actual)
        and all(Path(relative).parts[:1] == ("attempts",) for relative in actual)
    )
    if evidence_only_completed_run:
        current_attempt_hashes = {
            relative: file_sha256(supplied_root / relative)
            for relative in sorted(actual)
        }
        recorded_attempt_hashes = run.get("attempt_file_hashes")
        if (
            recorded_attempt_hashes is not None
            and current_attempt_hashes != recorded_attempt_hashes
        ):
            raise CommandFailure(
                "CONFLICT",
                "visual attempt evidence changed after stage completion",
            )
        artifacts = {
            key: item
            for key, item in snapshot["artifacts"].items()
            if item.get("producer_run_id") == run_id
        }
        for artifact in artifacts.values():
            artifact_path = _confined_project_path(
                store,
                artifact["relative_path"],
                "completed artifact",
            )
            if (
                not artifact_path.is_file()
                or file_sha256(artifact_path) != artifact["sha256"]
            ):
                raise CommandFailure(
                    "CONFLICT",
                    "completed artifact bytes changed before evidence binding",
                )
        if recorded_attempt_hashes is None:
            upgraded_run = {
                **run,
                "attempt_file_hashes": current_attempt_hashes,
            }
            store.commit(
                command_id,
                actor,
                (
                    EventDraft(
                        "AGENT_RUN_RECORDED",
                        "agent_run",
                        run_id,
                        {"agent_run": upgraded_run},
                    ),
                ),
                (),
                expected_hashes=run["locked_input_hashes"],
            )
        return CommandResult(
            "recorded verified local stage outputs",
            {
                "run_id": run_id,
                "artifacts": artifacts,
                "current_phase": snapshot["episodes"].get(scope["id"], {}).get("current_phase"),
            },
        )
    if not required.issubset(actual):
        if completed_replay is not None:
            raise CommandFailure(
                "CONFLICT",
                "command_id replay has an incomplete output set",
            )
        raise CommandFailure("ARTIFACT_MISSING", "required stage outputs are missing", {"missing": sorted(required - actual)})
    allowed = set(required)
    extras: list[Path] = []
    if stage == "visual":
        extras = _visual_assets(supplied_root, supplied_root / "visual_catalog.json")
        allowed.update(path.relative_to(supplied_root).as_posix() for path in extras)
    if stage == "storyboard":
        panels = sorted(supplied_root.glob("panels/panel_*.png"))
        expected_count = snapshot["segments"].get(scope["id"], {}).get("panel_count")
        expected_names = {f"panel_{index:03d}.png" for index in range(1, int(expected_count or 0) + 1)}
        if len(panels) != expected_count or {path.name for path in panels} != expected_names:
            raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "storyboard panel files must be exactly panel_001..panel_N with the segment panel count")
        allowed.update(path.relative_to(supplied_root).as_posix() for path in panels)
    undeclared = actual - allowed
    invalid_undeclared = (
        {
            relative
            for relative in undeclared
            if Path(relative).parts[:1] != ("attempts",)
        }
        if stage == "visual"
        else undeclared
    )
    if invalid_undeclared:
        raise CommandFailure(
            "OUTPUT_SCOPE_VIOLATION",
            "result contains undeclared output files",
            {"extra": sorted(invalid_undeclared)},
        )
    attempt_file_hashes = {
        relative: file_sha256(supplied_root / relative)
        for relative in sorted(undeclared)
    }
    output_file_hashes: dict[str, str] = {}
    for relative in sorted(allowed):
        source = (supplied_root / relative).resolve()
        if not source.is_relative_to(supplied_root) or not source.is_file():
            raise CommandFailure(
                "OUTPUT_SCOPE_VIOLATION",
                "declared output leaves the result root",
                {"path": relative},
            )
        output_file_hashes[relative] = file_sha256(source)
    if completed_replay is not None:
        recorded_hashes = completed_replay["payload"]["agent_run"].get(
            "output_file_hashes", {}
        )
        if output_file_hashes != recorded_hashes:
            raise CommandFailure(
                "CONFLICT",
                "command_id is already completed with different output hashes",
            )
        artifacts = {
            key: item
            for key, item in snapshot["artifacts"].items()
            if item.get("producer_run_id") == run_id
        }
        store.restore_committed_command(command_id, actor)
        return CommandResult(
            "recorded verified local stage outputs",
            {
                "run_id": run_id,
                "artifacts": artifacts,
                "current_phase": snapshot["episodes"].get(scope["id"], {}).get("current_phase"),
            },
        )
    if run["result_status"] == "COMPLETED":
        if output_file_hashes != run.get("output_file_hashes", {}):
            raise CommandFailure(
                "CONFLICT",
                "run_id is already completed with different output hashes",
            )
        artifacts = {
            key: item
            for key, item in snapshot["artifacts"].items()
            if item.get("producer_run_id") == run_id
        }
        return CommandResult(
            "recorded verified local stage outputs",
            {
                "run_id": run_id,
                "artifacts": artifacts,
                "current_phase": snapshot["episodes"].get(scope["id"], {}).get("current_phase"),
            },
        )
    if stage == "storyboard_redraw":
        return _complete_storyboard_redraw(
            store, snapshot, run, run_id, supplied_root, command_id, actor
        )
    segment_plan_data: dict[str, Any] | None = None
    segment_manifests: tuple[Any, ...] = ()
    if stage == "segment_plan":
        from ai_manga_workflow.services.segments import validate_segment_plan

        try:
            segment_plan_data = json.loads(
                (supplied_root / "segments.json").read_text(encoding="utf-8")
            )
        except json.JSONDecodeError as exc:
            raise CommandFailure(
                "INVALID_INPUT", "segments.json must be valid JSON"
            ) from exc
        if (
            scope["type"] != "episode"
            or segment_plan_data.get("episode_id") != scope["id"]
        ):
            raise CommandFailure(
                "INVALID_INPUT",
                "segment plan episode_id must match the prepared episode",
            )
        gate_artifacts = _passed_gate_artifacts(
            snapshot, "VISUAL_GATE", scope["type"], scope["id"]
        )
        approved_assets = {
            item["media_metadata"]["asset_id"]
            for item in gate_artifacts
            if item["artifact_type"] == "VISUAL_ASSET"
            and isinstance(item.get("media_metadata", {}).get("asset_id"), str)
        }
        segment_manifests = validate_segment_plan(
            segment_plan_data,
            {
                **snapshot["project"],
                "approved_visual_assets": approved_assets,
            },
            snapshot["episodes"][scope["id"]]["target_duration_seconds"],
        )
        from ai_manga_workflow.services.temporal_density import validate_segment_review
        try:
            review = json.loads((supplied_root / "segment_review.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure("INVALID_INPUT", "segment_review.json must be valid JSON") from exc
        report = validate_segment_review(review)
        if not report.ok:
            issue = report.errors[0]
            raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
        for manifest in segment_manifests:
            current = snapshot["segments"].get(manifest.segment_id)
            if current and current.get("episode_id") != scope["id"]:
                raise CommandFailure(
                    "CONFLICT",
                    "segment_id is already owned by another episode",
                    {"segment_id": manifest.segment_id},
                )
    artifacts: list[dict[str, Any]] = []
    files: list[PreparedFile] = []
    artifacts_by_output: dict[str, dict[str, Any]] = {}
    allocated_versions: dict[str, int] = {}
    segment_episode_id = snapshot["segments"].get(scope["id"], {}).get("episode_id") if scope["type"] == "segment" else None
    visual_metadata: dict[str, dict[str, Any]] = {}
    current_visual_assets: dict[str, dict[str, Any]] = {}
    if stage == "visual":
        catalog_data = json.loads((supplied_root / "visual_catalog.json").read_text(encoding="utf-8"))
        visual_metadata = {
            item["canonical_file"]: _visual_asset_metadata(item)
            for item in catalog_data["assets"]
        }
        for item in snapshot["artifacts"].values():
            logical_id = item.get("media_metadata", {}).get("asset_id")
            if (
                item.get("artifact_type") == "VISUAL_ASSET"
                and item.get("owner_type") == scope["type"]
                and item.get("owner_id") == scope["id"]
                and item.get("status")
                not in {"STALE", "SUPERSEDED", "REJECTED"}
                and isinstance(logical_id, str)
            ):
                if logical_id in current_visual_assets:
                    raise CommandFailure(
                        "CONFLICT",
                        "current visual asset logical identity is ambiguous",
                    )
                current_visual_assets[logical_id] = item
    storyboard_data: dict[str, Any] | None = None
    if stage == "storyboard":
        try:
            storyboard_data = json.loads((supplied_root / "storyboard.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure("INVALID_INPUT", "storyboard.json must be valid JSON") from exc
        from ai_manga_workflow.services.storyboards import _segment, validate_storyboard
        visual_gate_artifacts = _passed_gate_artifacts(
            snapshot, "VISUAL_GATE", "segment", scope["id"]
        )
        approved_hashes = {
            item["sha256"]
            for item in visual_gate_artifacts
            if item["artifact_type"] == "VISUAL_ASSET"
        }
        for item in visual_gate_artifacts:
            path = (store.root / item["relative_path"]).resolve()
            if not path.is_file() or file_sha256(path) != item["sha256"]:
                raise CommandFailure(
                    "APPROVAL_STALE",
                    "approved visual artifact bytes changed",
                )
        validate_storyboard(
            storyboard_data,
            _segment(store, scope["id"]),
            approved_hashes,
            root=supplied_root,
        )
    if stage == "storyboard_review":
        from ai_manga_workflow.services.temporal_density import validate_storyboard_review
        try:
            review = json.loads((supplied_root / "storyboard_review.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandFailure("INVALID_INPUT", "storyboard_review.json must be valid JSON") from exc
        report = validate_storyboard_review(review)
        if not report.ok:
            issue = report.errors[0]
            raise CommandFailure(issue.error_code, issue.message, {"path": issue.path})
    prompt_source_data: dict[str, Any] | None = None
    prompt_review_data: dict[str, Any] | None = None
    if stage == "seedance_prompt_preflight":
        prompt_source_data = _validate_seedance_preflight_output(
            snapshot, scope, supplied_root, locked_input_artifacts,
        )
    elif stage == "seedance_prompt":
        prompt_source_data = _validate_seedance_prompt_output(
            store, snapshot, scope, supplied_root, locked_input_artifacts,
        )
    if stage == "seedance_review":
        prompt_review_data = _validate_seedance_review_output(
            snapshot, scope, supplied_root, locked_input_artifacts,
        )
    for relative in sorted(allowed):
        source = supplied_root / relative
        artifact_type = OUTPUT_ARTIFACT_TYPES[stage].get(
            relative,
            "STORYBOARD_PANEL" if stage == "storyboard" and relative.startswith("panels/") else "VISUAL_ASSET",
        )
        metadata = ({**visual_metadata.get(relative, {})} if artifact_type == "VISUAL_ASSET" else {})
        if artifact_type == "VISUAL_ASSET":
            existing_visual = current_visual_assets.get(
                metadata.get("asset_id")
            )
            if (
                existing_visual is not None
                and existing_visual.get("sha256")
                == output_file_hashes[relative]
                and existing_visual.get("media_metadata") == metadata
            ):
                artifacts_by_output[relative] = existing_visual
                files.append(
                    PreparedFile(
                        source,
                        existing_visual["relative_path"],
                    )
                )
                continue
        version = allocated_versions.get(artifact_type, _version(snapshot, scope["type"], scope["id"], artifact_type))
        allocated_versions[artifact_type] = version + 1
        destination = _destination(scope["type"], scope["id"], artifact_type, version, relative, segment_episode_id)
        if stage == "video_review":
            locked_artifacts = [
                snapshot["artifacts"].get(artifact_id)
                for artifact_id in run.get(
                    "locked_input_artifact_ids", {}
                ).values()
            ]
            current_raws = [
                item
                for item in locked_artifacts
                if item
                and item.get("artifact_type") == "RAW_VIDEO"
                and item.get("owner_type") == "segment"
                and item.get("owner_id") == scope["id"]
            ]
            if len(current_raws) != 1:
                raise CommandFailure(
                    "TASK_PACKET_STALE",
                    "video review stage must bind one current raw video",
                )
            metadata["raw_video_artifact_id"] = current_raws[0][
                "artifact_id"
            ]
        if stage == "storyboard":
            metadata["segment_id"] = scope["id"]
        if stage in {"seedance_prompt_preflight", "seedance_prompt"} and relative == "prompt_source.json":
            assert prompt_source_data is not None
            metadata["shot_bindings"] = [
                {"shot_number": shot["shot_number"], "panel_id": shot["panel_id"]}
                for shot in prompt_source_data["shots"]
            ]
            metadata["character_asset_ids"] = [
                character["visual_asset_id"]
                for character in prompt_source_data["characters"]
            ]
        if stage == "seedance_review":
            assert prompt_review_data is not None
            metadata.update({
                "review_status": prompt_review_data["status"],
                "upstream_owner": prompt_review_data["upstream_owner"],
                "upstream_gate": UPSTREAM_GATE[prompt_review_data["upstream_owner"]],
                "grid_artifact_id": prompt_review_data.get("grid_artifact_id"),
            })
        artifact = record_to_dict(ArtifactRecord(
            _completion_artifact_id(store, run_id, relative, version),
            artifact_type, scope["type"], scope["id"],
            version, destination, output_file_hashes[relative], source.stat().st_size,
            metadata, run_id, tuple(run["locked_input_hashes"].values()), "VALIDATED",
            run["started_at"], tuple(run.get("locked_input_artifact_ids", {}).values()),
        ))
        artifacts.append(artifact)
        artifacts_by_output[relative] = artifact
        files.append(PreparedFile(source, destination))
    if stage == "segment_plan":
        plan_artifact = artifacts_by_output["segments.json"]
        script_artifact = _single_exact_artifact(
            locked_input_artifacts, "SCRIPT"
        )
        visual_evidence = list(
            _passed_gate_artifacts(
                snapshot, "VISUAL_GATE", scope["type"], scope["id"]
            )
        )
        visual_approval = next(
            (
                approval
                for approval in snapshot["approvals"].values()
                if approval.get("gate_type") == "VISUAL_GATE"
                and approval.get("scope_type") == scope["type"]
                and approval.get("scope_id") == scope["id"]
                and approval.get("status") == "APPROVED"
                and approval.get("reviewed_artifact_ids")
                == [item["artifact_id"] for item in visual_evidence]
                and approval.get("reviewed_artifact_hashes")
                == [item["sha256"] for item in visual_evidence]
            ),
            None,
        )
        if visual_approval is None:
            raise CommandFailure(
                "APPROVAL_STALE",
                "segment plan visual gate provenance is unavailable",
            )
        plan_artifact["input_artifact_ids"] = [
            script_artifact["artifact_id"]
        ]
        plan_artifact["input_artifact_hashes"] = [
            script_artifact["sha256"]
        ]
        plan_artifact["media_metadata"] = {
            **plan_artifact.get("media_metadata", {}),
            "visual_gate_approval_id": visual_approval["approval_id"],
            "visual_gate_artifact_ids": [
                item["artifact_id"] for item in visual_evidence
            ],
            "visual_gate_artifact_hashes": [
                item["sha256"] for item in visual_evidence
            ],
        }
    if stage == "seedance_prompt_preflight":
        prompt_source_artifact = artifacts_by_output["prompt_source.json"]
        prompt_artifact = artifacts_by_output["Seedance提示词.txt"]
        segment_plan_artifact = _single_exact_artifact(
            locked_input_artifacts, "SEGMENT_PLAN"
        )
        ordered_characters = _ordered_segment_characters(
            snapshot, scope["id"], locked_input_artifacts
        )
        prompt_inputs = [
            prompt_source_artifact,
            segment_plan_artifact,
            *ordered_characters,
        ]
        prompt_artifact["input_artifact_ids"] = [
            item["artifact_id"] for item in prompt_inputs
        ]
        prompt_artifact["input_artifact_hashes"] = [
            item["sha256"] for item in prompt_inputs
        ]
    if stage == "seedance_prompt":
        prompt_source_artifact = artifacts_by_output["prompt_source.json"]
        prompt_artifact = artifacts_by_output["Seedance提示词.txt"]
        storyboard_artifact = _single_exact_artifact(
            locked_input_artifacts, "STORYBOARD"
        )
        grid_artifact = _optional_exact_artifact(
            locked_input_artifacts, "STORYBOARD_GRID"
        )
        segment_plan_artifact = _single_exact_artifact(
            locked_input_artifacts, "SEGMENT_PLAN"
        )
        storyboard = json.loads(
            (
                store.root / storyboard_artifact["relative_path"]
            ).read_text(encoding="utf-8")
        )
        ordered_panels = _ordered_storyboard_panels(
            storyboard, locked_input_artifacts
        )
        ordered_characters = _ordered_segment_characters(
            snapshot, scope["id"], locked_input_artifacts
        )
        prompt_inputs = [
            prompt_source_artifact,
            storyboard_artifact,
            *([grid_artifact] if grid_artifact is not None else []),
            *ordered_panels,
            segment_plan_artifact,
            *ordered_characters,
        ]
        prompt_artifact["input_artifact_ids"] = [
            item["artifact_id"] for item in prompt_inputs
        ]
        prompt_artifact["input_artifact_hashes"] = [
            item["sha256"] for item in prompt_inputs
        ]
    if stage == "seedance_review":
        prompt_review_artifact = artifacts_by_output["prompt_review.json"]
        ordered_characters = _ordered_segment_characters(
            snapshot, scope["id"], locked_input_artifacts
        )
        grid_artifact = _optional_exact_artifact(
            locked_input_artifacts, "STORYBOARD_GRID"
        )
        review_inputs = [
            _single_exact_artifact(
                locked_input_artifacts, "SEEDANCE_PROMPT_SOURCE"
            ),
            _single_exact_artifact(
                locked_input_artifacts, "SEEDANCE_PROMPT"
            ),
            *(
                [grid_artifact]
                if prompt_review_data
                and prompt_review_data.get("grid_artifact_id") is not None
                and grid_artifact is not None
                else []
            ),
            *ordered_characters,
        ]
        prompt_review_artifact["input_artifact_ids"] = [
            item["artifact_id"] for item in review_inputs
        ]
        prompt_review_artifact["input_artifact_hashes"] = [
            item["sha256"] for item in review_inputs
        ]
    if stage == "visual":
        catalog_artifact = artifacts_by_output["visual_catalog.json"]
        rewritten_assets: list[dict[str, Any]] = []
        for item in catalog_data["assets"]:
            source_relative = item["canonical_file"]
            asset_artifact = artifacts_by_output.get(source_relative)
            if (
                asset_artifact is None
                or asset_artifact["artifact_type"] != "VISUAL_ASSET"
            ):
                raise CommandFailure(
                    "INVALID_INPUT",
                    "visual catalog must map each canonical source exactly once",
                )
            rewritten_assets.append(
                {
                    **item,
                    "source_file": source_relative,
                    "canonical_file": asset_artifact["relative_path"],
                    "artifact_id": asset_artifact["artifact_id"],
                    "sha256": asset_artifact["sha256"],
                }
            )
        rewritten_catalog = {
            **catalog_data,
            "assets": rewritten_assets,
        }
        source = supplied_root / "visual_catalog.json"
        source.write_text(
            json.dumps(
                rewritten_catalog,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        catalog_artifact["sha256"] = file_sha256(source)
        catalog_artifact["byte_size"] = source.stat().st_size
        final_assets = [
            artifacts_by_output[item["canonical_file"]]
            for item in catalog_data["assets"]
        ]
        catalog_artifact["input_artifact_ids"] = [
            item["artifact_id"] for item in final_assets
        ]
        catalog_artifact["input_artifact_hashes"] = [
            item["sha256"] for item in final_assets
        ]
        output_file_hashes["visual_catalog.json"] = catalog_artifact["sha256"]
    if stage == "storyboard" and storyboard_data is not None:
        storyboard_artifact = next(item for item in artifacts if item["artifact_type"] == "STORYBOARD")
        formal_root = (store.root / storyboard_artifact["relative_path"]).parent
        panel_artifacts = [item for item in artifacts if item["artifact_type"] == "STORYBOARD_PANEL"]
        by_stem = {Path(item["relative_path"]).name.split(".v", 1)[0]: item["relative_path"] for item in panel_artifacts}
        for panel in storyboard_data["panels"]:
            original = Path(panel["image_path"])
            target = by_stem.get(original.stem)
            if target is None:
                raise CommandFailure("INVALID_STORYBOARD_SEQUENCE", "every storyboard panel must map to exactly one versioned output")
            panel["image_path"] = (store.root / target).relative_to(formal_root).as_posix()
            panel_artifact = next(
                item
                for item in panel_artifacts
                if item["relative_path"] == target
            )
            panel["image_artifact_id"] = panel_artifact["artifact_id"]
            panel["image_sha256"] = panel_artifact["sha256"]
        storyboard_data.pop("root", None)
        source = supplied_root / "storyboard.json"
        source.write_text(json.dumps(storyboard_data, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        storyboard_artifact["sha256"] = file_sha256(source)
        storyboard_artifact["byte_size"] = source.stat().st_size
        segment_plan_artifact = _single_exact_artifact(
            locked_input_artifacts, "SEGMENT_PLAN"
        )
        visual_by_hash: dict[str, dict[str, Any]] = {}
        for visual in (
            item
            for item in locked_input_artifacts
            if item.get("artifact_type") == "VISUAL_ASSET"
        ):
            digest = visual["sha256"]
            if digest in visual_by_hash:
                raise CommandFailure(
                    "TASK_PACKET_STALE",
                    "storyboard visual hash binding is ambiguous",
                )
            visual_by_hash[digest] = visual
        for panel, panel_artifact in zip(
            storyboard_data["panels"], panel_artifacts
        ):
            visual_hashes = panel.get("visual_asset_hashes")
            if (
                not isinstance(visual_hashes, list)
                or len(visual_hashes) != len(set(visual_hashes))
                or any(digest not in visual_by_hash for digest in visual_hashes)
            ):
                raise CommandFailure(
                    "TASK_PACKET_STALE",
                    "storyboard panel visual bindings are incomplete",
                )
            panel_inputs = [
                visual_by_hash[digest] for digest in visual_hashes
            ]
            panel_artifact["input_artifact_ids"] = [
                item["artifact_id"] for item in panel_inputs
            ]
            panel_artifact["input_artifact_hashes"] = [
                item["sha256"] for item in panel_inputs
            ]
        prompt_preflight_inputs = [
            item
            for item in locked_input_artifacts
            if item.get("artifact_type") in {
                "SEEDANCE_PROMPT_PREFLIGHT_SOURCE",
                "SEEDANCE_PROMPT_PREFLIGHT",
            }
        ]
        storyboard_inputs = [
            *panel_artifacts,
            segment_plan_artifact,
            *prompt_preflight_inputs,
        ]
        storyboard_artifact["input_artifact_ids"] = [
            item["artifact_id"] for item in storyboard_inputs
        ]
        storyboard_artifact["input_artifact_hashes"] = [
            item["sha256"] for item in storyboard_inputs
        ]
        output_file_hashes["storyboard.json"] = storyboard_artifact["sha256"]
        from ai_manga_workflow.services.storyboard_revisions import (
            build_storyboard_grid,
        )

        grid_source = supplied_root / "storyboard_grid.png"
        ordered_panel_sources = [
            supplied_root / f"panels/panel_{index:03d}.png"
            for index in range(1, len(storyboard_data["panels"]) + 1)
        ]
        build_storyboard_grid(ordered_panel_sources, grid_source)
        grid_version = _version(snapshot, scope["type"], scope["id"], "STORYBOARD_GRID")
        grid_destination = _destination(
            scope["type"], scope["id"], "STORYBOARD_GRID", grid_version,
            "storyboard_grid.png", segment_episode_id,
        )
        grid_artifact = record_to_dict(ArtifactRecord(
            _completion_artifact_id(store, run_id, "storyboard_grid.png", grid_version),
            "STORYBOARD_GRID", scope["type"], scope["id"], grid_version,
            grid_destination, file_sha256(grid_source), grid_source.stat().st_size,
            {"segment_id": scope["id"]}, run_id,
            tuple(item["sha256"] for item in panel_artifacts),
            "VALIDATED", run["started_at"],
            tuple(item["artifact_id"] for item in panel_artifacts),
        ))
        artifacts.append(grid_artifact)
        artifacts_by_output["storyboard_grid.png"] = grid_artifact
        files.append(PreparedFile(grid_source, grid_destination))
        output_file_hashes["storyboard_grid.png"] = grid_artifact["sha256"]
    completed = {
        **run,
        "completed_at": run["started_at"],
        "result_status": "COMPLETED",
        "output_artifact_hashes": [item["sha256"] for item in artifacts],
        "output_file_hashes": output_file_hashes,
    }
    if stage == "visual":
        completed["attempt_file_hashes"] = attempt_file_hashes
    produced_types = {item["artifact_type"] for item in artifacts}
    if stage == "visual":
        final_asset_ids = {
            artifacts_by_output[item["canonical_file"]]["artifact_id"]
            for item in catalog_data["assets"]
        }
        final_logical_ids = {
            item["asset_id"] for item in catalog_data["assets"]
        }
        replaced = [
            item
            for item in snapshot["artifacts"].values()
            if item.get("owner_type") == scope["type"]
            and item.get("owner_id") == scope["id"]
            and item.get("status")
            not in {"STALE", "SUPERSEDED", "REJECTED"}
            and (
                item.get("artifact_type") == "VISUAL_CATALOG"
                or (
                    item.get("artifact_type") == "VISUAL_ASSET"
                    and (
                        item.get("artifact_id") not in final_asset_ids
                        or item.get("media_metadata", {}).get("asset_id")
                        not in final_logical_ids
                    )
                )
            )
        ]
    else:
        replaced = [item for item in snapshot["artifacts"].values() if item["owner_type"] == scope["type"] and item["owner_id"] == scope["id"] and item["artifact_type"] in produced_types and item["status"] not in {"STALE", "SUPERSEDED", "REJECTED"}]
    affected_approvals = affected_current_approval_ids(
        snapshot,
        (item["artifact_id"] for item in replaced),
    )
    drafts = [
        *(EventDraft("ARTIFACT_SUPERSEDED", "artifact", item["artifact_id"], {"artifact_id": item["artifact_id"]}) for item in replaced),
        *(EventDraft("APPROVAL_STALE", "approval", approval_id, {"approval_id": approval_id}) for approval_id in affected_approvals),
        *(EventDraft("ARTIFACT_REGISTERED", "artifact", item["artifact_id"], {"artifact": item}) for item in artifacts),
        EventDraft("AGENT_RUN_RECORDED", "agent_run", run_id, {"agent_run": completed}),
    ]
    if stage == "segment_plan":
        assert segment_plan_data is not None
        drafts.extend(
            EventDraft("SEGMENT_REGISTERED", "segment", manifest.segment_id, {"segment": {**record_to_dict(manifest), **{key: segment_plan_data["segments"][index][key] for key in ("character_asset_ids", "location_asset_ids", "prop_asset_ids")}}})
            for index, manifest in enumerate(segment_manifests)
        )
        drafts.append(EventDraft("EPISODE_CONFIGURED", "episode", scope["id"], {"episode_id": scope["id"], "episode": {"episode_id": scope["id"], "segment_order": [manifest.segment_id for manifest in segment_manifests], "updated_at": run["started_at"]}}))
    if scope["type"] == "episode":
        drafts.append(EventDraft("EPISODE_PHASE_SET", "episode", scope["id"], {"episode_id": scope["id"], "current_phase": STAGE_CONTRACTS[stage]["next_phase"]}))
    elif stage in {"storyboard", "storyboard_review", "seedance_prompt_preflight", "seedance_prompt", "seedance_review"}:
        drafts.append(
            EventDraft(
                "SEGMENT_PHASE_SET",
                "segment",
                scope["id"],
                {
                    "segment_id": scope["id"],
                    "current_phase": "STORYBOARD_DRAFT",
                },
            )
        )
    store.commit(command_id, actor, tuple(drafts), tuple(files), expected_hashes=run["locked_input_hashes"])
    return CommandResult("recorded verified local stage outputs", {"run_id": run_id, "artifacts": {item["artifact_id"]: item for item in artifacts}, "current_phase": STAGE_CONTRACTS[stage]["next_phase"]})
