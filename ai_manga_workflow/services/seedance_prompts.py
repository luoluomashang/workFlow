from __future__ import annotations

from collections.abc import Iterable
import math
import re
from typing import Any

from ai_manga_workflow.kernel.models import ValidationIssue, ValidationReport


PROMPT_SOURCE_SCHEMA_VERSION = "3.0"
BEAT_KINDS = frozenset({"action", "dialogue", "reaction", "event", "sound"})
PROMPT_RECOMMENDED_MAX_CHARS = 4_000
UPSTREAM_OWNERS = frozenset({"script", "segment_plan", "storyboard", "seedance_prompt"})
PROMPT_REVIEW_STATUSES = frozenset({
    "PASS", "NEEDS_PROMPT_REVISION", "NEEDS_PANEL_REDRAW",
    "NEEDS_FULL_REDRAW", "BLOCKED_BY_USER_AUTHORIZATION",
})
_ROOT_FIELDS = {
    "schema_version", "segment_id", "duration_seconds", "scene",
    "atmosphere_and_quality", "characters", "shots",
}
_SHOT_FIELDS = {
    "shot_number", "panel_id", "start_seconds", "end_seconds", "shot_size",
    "composition", "camera", "beats",
}
_DIALOGUE_FIELDS = {"kind", "speaker", "tone", "text", "information_point_ids"}
_VISUAL_REQUIRED_FIELDS = {"kind", "description", "information_point_ids"}
_VISUAL_ALLOWED_FIELDS = _VISUAL_REQUIRED_FIELDS | {"character"}
_REVIEW_FIELDS = {
    "status", "prompt_artifact_id", "prompt_sha256", "grid_artifact_id",
    "grid_sha256", "character_hashes", "shot_mappings",
    "estimated_result_position", "longest_no_progress_seconds",
    "last_effective_change_before_end", "repeated_motion_risk",
    "audio_visual_causality", "upstream_owner", "issues", "suggestions",
}
_ISSUE_FIELDS = {"issue_id", "code", "evidence"}
_SUGGESTION_FIELDS = {
    "suggestion_id", "issue_id", "insertion_stage", "visible_change",
    "resolved_gap_seconds", "estimated_time_cost_seconds", "continuity_impact",
    "story_impact",
}
# This targets author-supplied intra-shot schedule prose only. Compiler-owned outer
# shot headers are generated after source validation and are therefore exempt.
_INTERNAL_TIMING = re.compile(
    r"(?:[前随后最后第]\s*\d+(?:\.\d+)?\s*秒|"
    r"\d+(?:\.\d+)?\s*(?:秒\s*)?(?:[-—–~～至到]\s*)\d+(?:\.\d+)?\s*秒)"
)
_SOURCE_TIMECODE_RANGE = re.compile(
    r"\d{2}:\d{2}(?:\.\d+)?\s*[-—–~～至到]\s*\d{2}:\d{2}(?:\.\d+)?"
)
_FORBIDDEN_INTERNAL_PROSE = re.compile(
    r"(?:\btemporal_plan\b|(?:结果(?:阶段|比例)|result\s*(?:phase|ratio))|"
    r"关键道具|本段状态|变化描述|入口状态|出口状态)",
    re.IGNORECASE,
)
_PHASE_TRANSITION = re.compile(
    r"(?:"
    r"(?:setup|development|obstacle|complication|result|exit|aftermath|hold)\s*(?:阶段|phase)\s*"
    r"(?:转为|变为|to|→|->)\s*(?:setup|development|obstacle|complication|result|exit|aftermath|hold)\s*(?:阶段|phase)?"
    r"|(?:setup|development|obstacle|complication|result|exit|aftermath|hold)\s*(?:阶段|phase)?\s*"
    r"(?:转为|变为|to|→|->)\s*(?:setup|development|obstacle|complication|result|exit|aftermath|hold)\s*(?:阶段|phase)"
    r")",
    re.IGNORECASE,
)
_PHASE_TERM = re.compile(
    r"(?:setup|development|obstacle|complication|result|exit|aftermath|hold)\s*(?:阶段|phase)",
    re.IGNORECASE,
)
_RESULT_POSITION_OR_RATIO = re.compile(
    r"(?:结果(?:位置|比例)|result\s*(?:position|ratio))\s*(?:为|是|=|:)?\s*\d+(?:\.\d+)?%?",
    re.IGNORECASE,
)
APPROVED_GENERATION_LIMITS = (
    "禁止生成任何字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印；"
    "画面内不得出现可读文本。不得生成角色复制体、双胞胎或无关人物；"
    "保持角色身份、比例和服装连续；保持角色约20—30厘米的体型尺度及与真实环境的空间关系；"
    "不生成背景音乐。只生成角色对白，以及与画面动作同步的自然环境声和动作声；"
    "动作自然，镜头稳定，无闪烁、畸形或跳变。"
)


def _issue(code: str, message: str, path: str = "") -> ValidationIssue:
    return ValidationIssue(code, message, path)


def _value(value: Any, key: str, default: Any = None) -> Any:
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _contains_forbidden_reference(value: Any) -> bool:
    return any("@图片" in text for text in _strings(value))


def _contains_braces(value: Any) -> bool:
    return any("{" in text or "}" in text for text in _strings(value))


def _has_internal_timing(value: Any) -> bool:
    return any(_INTERNAL_TIMING.search(text) or _SOURCE_TIMECODE_RANGE.search(text) for text in _strings(value))


def _compiled_prose_strings(source: dict[str, Any]) -> Iterable[str]:
    """Yield exactly source strings which the compiler can emit as prompt prose."""
    for field in ("scene",):
        if isinstance(source.get(field), str):
            yield source[field]
    atmosphere = source.get("atmosphere_and_quality")
    if isinstance(atmosphere, dict):
        for field in ("style_core", "visual_tone", "color_and_lighting"):
            if isinstance(atmosphere.get(field), str):
                yield atmosphere[field]
    characters = source.get("characters")
    if isinstance(characters, list):
        for character in characters:
            if isinstance(character, dict):
                for field in ("name",):
                    if isinstance(character.get(field), str):
                        yield character[field]
    shots = source.get("shots")
    if isinstance(shots, list):
        for shot in shots:
            if not isinstance(shot, dict):
                continue
            for field in ("shot_size", "composition", "camera"):
                if isinstance(shot.get(field), str):
                    yield shot[field]
            beats = shot.get("beats")
            if not isinstance(beats, list):
                continue
            for beat in beats:
                if not isinstance(beat, dict):
                    continue
                for field in ("character", "description", "speaker", "tone", "text"):
                    if isinstance(beat.get(field), str):
                        yield beat[field]


def _contains_forbidden_internal_prose(source: dict[str, Any], approved_ids: set[str]) -> bool:
    for text in _compiled_prose_strings(source):
        if _FORBIDDEN_INTERNAL_PROSE.search(text) or _PHASE_TRANSITION.search(text) or _PHASE_TERM.search(text) or _RESULT_POSITION_OR_RATIO.search(text):
            return True
        if any(point_id in text for point_id in approved_ids):
            return True
    return False


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_whole_second(value: Any) -> bool:
    return _finite_number(value) and float(value).is_integer()


def _is_half_second(value: Any) -> bool:
    return _finite_number(value) and abs(float(value) * 2 - round(float(value) * 2)) < 1e-9


def _has_valid_shot_timing(start: Any, end: Any, duration: Any) -> bool:
    return _is_half_second(start) and _is_half_second(end) and _finite_number(duration) and 0 <= float(start) < float(end) <= float(duration)


def _clock(seconds: int | float) -> str:
    whole = int(float(seconds))
    suffix = ".5" if float(seconds) - whole == 0.5 else ""
    return f"{whole // 60:02d}:{whole % 60:02d}{suffix}"


def _ordered_current_character_assets(
    character_assets: Iterable[dict[str, Any]], logical_ids: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[ValidationIssue]]:
    errors: list[ValidationIssue] = []
    if logical_ids is not None and (
        not all(isinstance(item, str) and item for item in logical_ids)
        or len(logical_ids) != len(set(logical_ids))
    ):
        return [], [_issue("INVALID_INPUT", "segment character asset IDs must be ordered and unique", "character_asset_ids")]
    expected = set(logical_ids or ())
    candidates: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    seen_artifacts: set[str] = set()
    for index, asset in enumerate(character_assets):
        path = f"character_assets[{index}]"
        metadata = asset.get("media_metadata", {}) if isinstance(asset, dict) else {}
        logical_id = metadata.get("asset_id") if isinstance(metadata, dict) else None
        artifact_id = asset.get("artifact_id") if isinstance(asset, dict) else None
        if (
            not isinstance(asset, dict) or asset.get("artifact_type") != "VISUAL_ASSET"
            or not isinstance(metadata, dict) or metadata.get("asset_type") != "character"
            or not isinstance(artifact_id, str) or not artifact_id
            or not isinstance(metadata.get("reference_name"), str) or not metadata["reference_name"]
            or not isinstance(metadata.get("fixed_traits"), list)
            or not all(
                isinstance(trait, str) and trait.strip()
                for trait in metadata.get("fixed_traits", ())
            )
        ):
            errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "current character assets must be valid character visual artifacts", path))
            continue
        if artifact_id in seen_artifacts:
            errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "current character artifact IDs must be unique", path))
            continue
        seen_artifacts.add(artifact_id)
        if logical_ids is None:
            ordered.append(asset)
        elif logical_id in expected:
            if logical_id in candidates:
                errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "segment character logical IDs must resolve to one artifact", path))
            else:
                candidates[logical_id] = asset
    if logical_ids is not None:
        missing = [item for item in logical_ids if item not in candidates]
        if missing:
            errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "segment character asset bindings are incomplete", "character_asset_ids"))
        ordered = [candidates[item] for item in logical_ids if item in candidates]
    return ordered, errors


def prompt_preflight_bindings(segment: Any) -> list[dict[str, Any]]:
    """Build deterministic beat bindings before storyboard artifacts exist."""
    story_beats = _value(segment, "story_beats", ())
    rhythm_plan = _value(segment, "rhythm_plan", ())
    if (
        not isinstance(story_beats, (list, tuple))
        or not isinstance(rhythm_plan, (list, tuple))
        or len(story_beats) != len(rhythm_plan)
    ):
        return []
    elapsed = 0.0
    bindings: list[dict[str, Any]] = []
    for index, (story_beat, rhythm) in enumerate(
        zip(story_beats, rhythm_plan), 1
    ):
        duration = _value(rhythm, "duration_seconds")
        information_count = _value(rhythm, "required_information_points")
        if (
            not isinstance(story_beat, str)
            or not story_beat.strip()
            or not _is_half_second(duration)
            or float(duration) <= 0
            or not isinstance(information_count, int)
            or isinstance(information_count, bool)
            or information_count < 1
        ):
            return []
        end = elapsed + float(duration)
        stem = f"preflight-beat-{index:03d}"
        bindings.append(
            {
                "panel_id": stem,
                "story_beat": story_beat,
                "start_seconds": elapsed,
                "end_seconds": end,
                "information_point_ids": [
                    f"{stem}-info-{point_index:02d}"
                    for point_index in range(1, information_count + 1)
                ],
            }
        )
        elapsed = end
    return bindings


def _preflight_storyboard(segment: Any) -> dict[str, Any]:
    return {
        "segment_id": _value(segment, "segment_id"),
        "panels": [
            {
                "panel_id": binding["panel_id"],
                "temporal_plan": {
                    "start_seconds": binding["start_seconds"],
                    "end_seconds": binding["end_seconds"],
                    "information_points": [
                        {"information_point_id": point_id}
                        for point_id in binding["information_point_ids"]
                    ],
                },
            }
            for binding in prompt_preflight_bindings(segment)
        ],
    }


def validate_prompt_preflight_source(
    source: dict[str, Any],
    segment: Any,
    character_assets: Iterable[dict[str, Any]],
) -> ValidationReport:
    """Validate a prompt draft against approved beats instead of storyboards."""
    bindings = prompt_preflight_bindings(segment)
    if len(bindings) != _value(segment, "panel_count"):
        return ValidationReport(
            (
                _issue(
                    "INVALID_INPUT",
                    "segment rhythm cannot produce deterministic prompt preflight bindings",
                    "rhythm_plan",
                ),
            )
        )
    return validate_prompt_source(
        source,
        segment,
        _preflight_storyboard(segment),
        character_assets,
    )


def _storyboard_information_points(storyboard: Any) -> tuple[dict[str, tuple[float, float, set[str]]], set[str], list[ValidationIssue]]:
    """Return panel-relative source-of-truth point IDs without trusting prompt prose."""
    errors: list[ValidationIssue] = []
    panel_map: dict[str, tuple[float, float, set[str]]] = {}
    all_ids: set[str] = set()
    panels = storyboard.get("panels") if isinstance(storyboard, dict) else None
    if not isinstance(panels, list):
        return panel_map, all_ids, [_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard panels must be a list", "storyboard.panels")]
    for index, panel in enumerate(panels):
        path = f"storyboard.panels[{index}]"
        if not isinstance(panel, dict) or not isinstance(panel.get("panel_id"), str) or not panel["panel_id"]:
            errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard panel requires panel_id", path))
            continue
        temporal = panel.get("temporal_plan")
        if not isinstance(temporal, dict):
            errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard panel requires temporal_plan", path))
            continue
        start, end = temporal.get("start_seconds"), temporal.get("end_seconds")
        points = temporal.get("information_points")
        if not _finite_number(start) or not _finite_number(end) or float(start) >= float(end) or not isinstance(points, list):
            errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard temporal plan is invalid", path))
            continue
        ids: set[str] = set()
        for point_index, point in enumerate(points):
            point_id = point.get("information_point_id") if isinstance(point, dict) else None
            if not isinstance(point_id, str) or not point_id or point_id in all_ids:
                errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard information point IDs must be globally unique", f"{path}.temporal_plan.information_points[{point_index}]"))
                continue
            ids.add(point_id)
            all_ids.add(point_id)
        if not ids:
            errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard panel requires information points", path))
        panel_map[panel["panel_id"]] = (float(start), float(end), ids)
    return panel_map, all_ids, errors


def _sentence(text: str) -> str:
    normalized = text.strip().rstrip("。；")
    return f"{normalized}。" if normalized else ""


def _compile_dialogue(beat: dict[str, Any]) -> str:
    return _sentence(f"{beat['speaker']}以{beat['tone']}的语气说“{beat['text']}”")


def _compile_visual_beat(beat: dict[str, Any]) -> str:
    subject = beat.get("character", "").strip()
    description = beat.get("description", "").strip()
    return _sentence(f"{subject}{description}" if subject and subject not in description else description)


def _compile_character(character: dict[str, Any]) -> str:
    traits = character["fixed_traits"]
    stable_design = (
        "；".join(traits)
        if traits
        else "外观以当前批准角色图为唯一依据"
    )
    return f"- {character['name']}：{stable_design}"


def compile_seedance_prompt(source: dict[str, Any]) -> str:
    """Compile natural audiovisual prose; internal bindings and planning stay private."""
    for shot in source["shots"]:
        if not _has_valid_shot_timing(shot.get("start_seconds"), shot.get("end_seconds"), source.get("duration_seconds")):
            raise ValueError("compile_seedance_prompt requires validated half-second shot timing")
    characters = "\n".join(_compile_character(item) for item in source["characters"])
    compiled_shots: list[str] = []
    for shot in source["shots"]:
        content = "".join(_compile_dialogue(beat) if beat["kind"] == "dialogue" else _compile_visual_beat(beat) for beat in shot["beats"])
        compiled_shots.append("\n".join((
            f"分镜{shot['shot_number']}｜{_clock(shot['start_seconds'])}-{_clock(shot['end_seconds'])}",
            f"景别：{shot['shot_size']}", f"构图：{shot['composition']}",
            f"运镜手法：{shot['camera']}", f"画面内容：{content}",
        )))
    shots_text = "\n\n".join(compiled_shots)
    return "\n\n".join((
        "【基础设定】\n" f"场景：{source['scene']}\n" f"总时长：{source['duration_seconds']}秒\n" f"角色设定：\n{characters}",
        "【氛围与画质】\n" f"风格核心：{source['atmosphere_and_quality']['style_core']}\n" f"视觉基调：{source['atmosphere_and_quality']['visual_tone']}\n" f"色彩与影调：{source['atmosphere_and_quality']['color_and_lighting']}",
        f"【画面内容】\n{shots_text}",
        f"【生成限制】\n{APPROVED_GENERATION_LIMITS}",
    )) + "\n"


def validate_prompt_source(source: dict[str, Any], segment: Any, storyboard: dict[str, Any], character_assets: Iterable[dict[str, Any]]) -> ValidationReport:
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    if not isinstance(source, dict):
        return ValidationReport((_issue("INVALID_INPUT", "prompt source must be an object"),))
    if set(source) != _ROOT_FIELDS:
        errors.append(_issue("INVALID_INPUT", "prompt source must contain exactly the schema-v3 root fields"))
    if any(field not in source for field in _ROOT_FIELDS):
        return ValidationReport(tuple(errors))
    if source["schema_version"] != PROMPT_SOURCE_SCHEMA_VERSION:
        errors.append(_issue("INVALID_INPUT", "unsupported prompt source schema", "schema_version"))
    if source["segment_id"] != _value(segment, "segment_id"):
        errors.append(_issue("INVALID_INPUT", "prompt source must bind the segment", "segment_id"))
    if source["duration_seconds"] != _value(segment, "target_duration_seconds"):
        errors.append(_issue("INVALID_INPUT", "prompt source duration must match segment", "duration_seconds"))
    panel_map, approved_ids, storyboard_errors = _storyboard_information_points(storyboard)
    errors.extend(storyboard_errors)
    if isinstance(storyboard, dict) and storyboard.get("segment_id") != source["segment_id"]:
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard must bind the prompt segment", "segment_id"))
    if not isinstance(source["shots"], list) or len(source["shots"]) != _value(segment, "panel_count") or len(panel_map) != _value(segment, "panel_count"):
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "one shot is required for each storyboard panel", "shots"))
    expected_characters, asset_errors = _ordered_current_character_assets(character_assets, _value(segment, "character_asset_ids"))
    errors.extend(asset_errors)
    if not isinstance(source["scene"], str) or not source["scene"].strip():
        errors.append(_issue("INVALID_INPUT", "scene must be a non-empty string", "scene"))
    if not isinstance(source["characters"], list) or not source["characters"]:
        errors.append(_issue("INVALID_INPUT", "at least one character is required", "characters"))
    else:
        if len(source["characters"]) != len(expected_characters):
            errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "prompt source characters must exactly match the segment character set", "characters"))
        for index, character in enumerate(source["characters"]):
            path = f"characters[{index}]"
            if (
                not isinstance(character, dict)
                or set(character) != {"name", "visual_asset_id", "fixed_traits"}
                or any(
                    not isinstance(character.get(field), str)
                    or not character[field].strip()
                    for field in ("name", "visual_asset_id")
                )
                or not isinstance(character.get("fixed_traits"), list)
                or not all(
                    isinstance(trait, str) and trait.strip()
                    for trait in character.get("fixed_traits", ())
                )
            ):
                errors.append(_issue("INVALID_INPUT", "character requires exactly name, visual_asset_id and canonical fixed_traits", path))
                continue
            if index < len(expected_characters):
                asset = expected_characters[index]
                if character["visual_asset_id"] != asset["artifact_id"] or character["name"] != asset["media_metadata"]["reference_name"]:
                    errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "characters must bind ordered current segment assets", path))
                elif character["fixed_traits"] != asset["media_metadata"]["fixed_traits"]:
                    errors.append(_issue("UNAPPROVED_VISUAL_ASSET", "character fixed_traits must exactly match the approved visual asset", f"{path}.fixed_traits"))
    atmosphere = source["atmosphere_and_quality"]
    if not isinstance(atmosphere, dict) or set(atmosphere) != {"style_core", "visual_tone", "color_and_lighting"} or any(not isinstance(atmosphere.get(field), str) or not atmosphere[field].strip() for field in ("style_core", "visual_tone", "color_and_lighting")):
        errors.append(_issue("INVALID_INPUT", "atmosphere_and_quality requires exactly style_core, visual_tone and color_and_lighting", "atmosphere_and_quality"))
    if _contains_braces(source) or _contains_forbidden_reference(source):
        errors.append(_issue("INVALID_PROMPT", "prompt source may not use braces or @图片 references"))
    if _contains_forbidden_internal_prose(source, approved_ids):
        errors.append(_issue("INVALID_PROMPT", "prompt source prose may not expose internal planning or unstable setting labels"))
    bound_ids: set[str] = set()
    if isinstance(source["shots"], list):
        previous_end: float | None = None
        panel_order = list(panel_map)
        for index, shot in enumerate(source["shots"]):
            path = f"shots[{index}]"
            if not isinstance(shot, dict):
                errors.append(_issue("INVALID_INPUT", "shot must be an object", path))
                continue
            expected_panel = panel_order[index] if index < len(panel_order) else None
            panel_id = shot.get("panel_id")
            if not isinstance(panel_id, str) or not panel_id or shot.get("shot_number") != index + 1 or panel_id != expected_panel:
                errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "shots must bind exact ordered storyboard panels", path))
            if set(shot) != _SHOT_FIELDS:
                errors.append(_issue("INVALID_INPUT", "shot must contain exactly approved fields", path))
            start, end = shot.get("start_seconds"), shot.get("end_seconds")
            timing_valid = _has_valid_shot_timing(start, end, source["duration_seconds"])
            if not timing_valid:
                errors.append(_issue("INVALID_PROMPT", "shot timing must use finite half-second points within duration", path))
            else:
                if index == 0 and float(start) != 0:
                    errors.append(_issue("INVALID_PROMPT", "first shot must start at zero", path))
                elif previous_end is not None and float(start) != previous_end:
                    errors.append(_issue("INVALID_PROMPT", "shot ranges must continuously cover the segment", path))
                previous_end = float(end)
                panel_timing = panel_map.get(panel_id) if isinstance(panel_id, str) else None
                if panel_timing is not None and (float(start), float(end)) != panel_timing[:2]:
                    errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "shot timing must match its bound panel temporal range", path))
            for field in ("shot_size", "composition", "camera"):
                if not isinstance(shot.get(field), str) or not shot[field].strip():
                    errors.append(_issue("INVALID_INPUT", f"shot requires {field}", path))
            beats = shot.get("beats")
            if not isinstance(beats, list) or not beats:
                errors.append(_issue("INVALID_INPUT", "shot requires at least one beat", path))
                continue
            local_ids = panel_map.get(panel_id, (0.0, 0.0, set()))[2] if isinstance(panel_id, str) else set()
            for beat_index, beat in enumerate(beats):
                beat_path = f"{path}.beats[{beat_index}]"
                kind = beat.get("kind") if isinstance(beat, dict) else None
                if not isinstance(beat, dict) or not isinstance(kind, str) or kind not in BEAT_KINDS:
                    errors.append(_issue("INVALID_INPUT", "unsupported beat kind", beat_path))
                    continue
                if kind == "dialogue":
                    if set(beat) != _DIALOGUE_FIELDS or any(not isinstance(beat.get(field), str) or not beat[field].strip() for field in ("speaker", "tone", "text")):
                        errors.append(_issue("INVALID_INPUT", "dialogue requires exactly kind, speaker, tone, text and information_point_ids", beat_path))
                else:
                    if not _VISUAL_REQUIRED_FIELDS <= set(beat) or not set(beat) <= _VISUAL_ALLOWED_FIELDS or not isinstance(beat.get("description"), str) or not beat["description"].strip() or ("character" in beat and (not isinstance(beat["character"], str) or not beat["character"].strip())):
                        errors.append(_issue("INVALID_INPUT", "non-dialogue beat requires exactly kind, optional character, description and information_point_ids", beat_path))
                ids = beat.get("information_point_ids")
                if not isinstance(ids, list) or not ids or not all(isinstance(point_id, str) and point_id for point_id in ids):
                    errors.append(_issue("INFORMATION_POINT_UNBOUND", "every beat requires a non-empty information_point_ids binding", beat_path))
                else:
                    for point_id in ids:
                        if point_id not in approved_ids or point_id not in local_ids:
                            errors.append(_issue("UNAUTHORIZED_STORY_CHANGE", "beat may bind only approved information points from its own panel", f"{beat_path}.information_point_ids"))
                        else:
                            bound_ids.add(point_id)
                if _contains_braces(beat) or _contains_forbidden_reference(beat):
                    errors.append(_issue("INVALID_PROMPT", "beat may not use braces or @图片 references", beat_path))
                if _has_internal_timing(beat):
                    errors.append(_issue("INTERNAL_TIMING_LEAKED", "beat may not contain intra-shot scheduling language", beat_path))
        if previous_end is not None and previous_end != float(source["duration_seconds"]):
            errors.append(_issue("INVALID_PROMPT", "final shot must end at the segment duration", "shots"))
    if approved_ids - bound_ids:
        errors.append(_issue("INFORMATION_POINT_UNBOUND", "every approved storyboard information point must be bound by a prompt beat", "shots"))
    if not errors:
        prompt = compile_seedance_prompt(source)
        if len(prompt) > PROMPT_RECOMMENDED_MAX_CHARS:
            warnings.append(_issue("PROMPT_LENGTH_RECOMMENDATION", "compiled prompt exceeds the configured recommendation"))
    return ValidationReport(tuple(errors), tuple(warnings))


def _validate_review_bindings(review: dict[str, Any], source_artifact: dict[str, Any], prompt_artifact: dict[str, Any], grid_artifact: dict[str, Any] | None, character_assets: Iterable[dict[str, Any]], errors: list[ValidationIssue]) -> None:
    if review.get("prompt_artifact_id") != prompt_artifact.get("artifact_id") or review.get("prompt_sha256") != prompt_artifact.get("sha256"):
        errors.append(_issue("ARTIFACT_HASH_MISMATCH", "review must bind exact prompt artifact id and hash", "prompt"))
    grid_id = review.get("grid_artifact_id")
    grid_sha256 = review.get("grid_sha256")
    if grid_id is None and grid_sha256 is None:
        pass
    elif (
        not isinstance(grid_artifact, dict)
        or grid_id != grid_artifact.get("artifact_id")
        or grid_sha256 != grid_artifact.get("sha256")
    ):
        errors.append(_issue("ARTIFACT_HASH_MISMATCH", "review must omit both grid bindings or bind the exact optional grid artifact id and hash", "grid"))
    current_characters, asset_errors = _ordered_current_character_assets(character_assets)
    errors.extend(asset_errors)
    current_ids = [item["artifact_id"] for item in current_characters]
    if source_artifact.get("media_metadata", {}).get("character_asset_ids") != current_ids:
        errors.append(_issue("ARTIFACT_HASH_MISMATCH", "review source metadata must bind exact current character order", "character_asset_ids"))
    if review.get("character_hashes") != {item["artifact_id"]: item.get("sha256") for item in current_characters}:
        errors.append(_issue("ARTIFACT_HASH_MISMATCH", "review must bind all current character hashes", "character_hashes"))
    expected_mappings = [{"shot_number": item.get("shot_number"), "panel_id": item.get("panel_id")} for item in source_artifact.get("media_metadata", {}).get("shot_bindings", [])]
    if not isinstance(review.get("shot_mappings"), list) or review["shot_mappings"] != expected_mappings:
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "review requires exact ordered shot mappings", "shot_mappings"))


def validate_prompt_review(review: dict[str, Any], source_artifact: dict[str, Any], prompt_artifact: dict[str, Any], grid_artifact: dict[str, Any] | None, character_assets: Iterable[dict[str, Any]]) -> ValidationReport:
    errors: list[ValidationIssue] = []
    if not isinstance(review, dict):
        return ValidationReport((_issue("INVALID_INPUT", "prompt review must be an object"),))
    if set(review) != _REVIEW_FIELDS:
        errors.append(_issue("INVALID_INPUT", "prompt review must contain exactly required fields"))
    status = review.get("status")
    if not isinstance(status, str) or status not in PROMPT_REVIEW_STATUSES:
        errors.append(_issue("INVALID_INPUT", "unsupported prompt review status", "status"))
    _validate_review_bindings(review, source_artifact, prompt_artifact, grid_artifact, character_assets, errors)
    if not _finite_number(review.get("estimated_result_position")) or not 0 <= float(review["estimated_result_position"]) <= 1:
        errors.append(_issue("INVALID_INPUT", "estimated_result_position must be a finite ratio from zero through one", "estimated_result_position"))
    for field in ("longest_no_progress_seconds", "last_effective_change_before_end"):
        if not _finite_number(review.get(field)) or float(review[field]) < 0:
            errors.append(_issue("INVALID_INPUT", f"{field} must be a finite non-negative number", field))
    if not isinstance(review.get("repeated_motion_risk"), bool):
        errors.append(_issue("INVALID_INPUT", "repeated_motion_risk must be a boolean", "repeated_motion_risk"))
    if not isinstance(review.get("audio_visual_causality"), str) or not review["audio_visual_causality"].strip():
        errors.append(_issue("INVALID_INPUT", "audio_visual_causality must be a non-empty string", "audio_visual_causality"))
    owner = review.get("upstream_owner")
    if not isinstance(owner, str) or owner not in UPSTREAM_OWNERS:
        errors.append(_issue("INVALID_INPUT", "upstream_owner must name script, segment_plan, storyboard, or seedance_prompt", "upstream_owner"))
    issues = review.get("issues")
    suggestions = review.get("suggestions")
    valid_issue_ids: set[str] = set()
    if not isinstance(issues, list):
        errors.append(_issue("INVALID_INPUT", "issues must be a list", "issues"))
        issues = []
    for index, item in enumerate(issues):
        path = f"issues[{index}]"
        if not isinstance(item, dict) or set(item) != _ISSUE_FIELDS or any(not isinstance(item.get(field), str) or not item[field].strip() for field in _ISSUE_FIELDS) or item.get("issue_id") in valid_issue_ids:
            errors.append(_issue("INVALID_INPUT", "issues require unique issue_id, code and evidence", path))
            continue
        valid_issue_ids.add(item["issue_id"])
    if not isinstance(suggestions, list):
        errors.append(_issue("INVALID_INPUT", "suggestions must be a list", "suggestions"))
        suggestions = []
    suggestions_by_issue: dict[str, int] = {}
    seen_suggestions: set[str] = set()
    for index, item in enumerate(suggestions):
        path = f"suggestions[{index}]"
        if not isinstance(item, dict) or set(item) != _SUGGESTION_FIELDS or not isinstance(item.get("suggestion_id"), str) or not item["suggestion_id"].strip() or item["suggestion_id"] in seen_suggestions:
            errors.append(_issue("INVALID_INPUT", "suggestions require unique exact fields", path))
            continue
        seen_suggestions.add(item["suggestion_id"])
        suggestion_issue_id = item.get("issue_id")
        if not isinstance(suggestion_issue_id, str) or not suggestion_issue_id:
            errors.append(_issue("INVALID_INPUT", "suggestion issue_id must be a non-empty string", path))
        elif suggestion_issue_id not in valid_issue_ids:
            errors.append(_issue("INVALID_INPUT", "suggestion issue_id must reference an issue", path))
        else:
            suggestions_by_issue[suggestion_issue_id] = suggestions_by_issue.get(suggestion_issue_id, 0) + 1
        insertion_stage = item.get("insertion_stage")
        if not isinstance(insertion_stage, str) or insertion_stage not in UPSTREAM_OWNERS:
            errors.append(_issue("INVALID_INPUT", "suggestion insertion_stage must be a valid upstream stage", path))
        for field in ("visible_change", "continuity_impact", "story_impact"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                errors.append(_issue("INVALID_INPUT", f"suggestion {field} must be a non-empty string", path))
        for field in ("resolved_gap_seconds", "estimated_time_cost_seconds"):
            if not _finite_number(item.get(field)) or float(item[field]) < 0:
                errors.append(_issue("INVALID_INPUT", f"suggestion {field} must be finite and non-negative", path))
    if status == "PASS":
        if issues or suggestions:
            errors.append(_issue("INVALID_INPUT", "PASS review must have empty issues and suggestions"))
    else:
        if not valid_issue_ids:
            errors.append(_issue("INVALID_INPUT", "non-PASS review requires at least one issue", "issues"))
        for issue_id in valid_issue_ids:
            if suggestions_by_issue.get(issue_id, 0) not in {2, 3}:
                errors.append(_issue("INVALID_INPUT", "each non-PASS issue requires exactly two or three suggestions", "suggestions"))
    return ValidationReport(tuple(errors))
