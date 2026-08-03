from __future__ import annotations

from collections.abc import Iterable
import math
from typing import Any

from ai_manga_workflow.kernel.models import ValidationIssue, ValidationReport


BEAT_KINDS = frozenset({"action", "dialogue", "reaction", "event"})
PROMPT_RECOMMENDED_MAX_CHARS = 4_000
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
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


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


def _is_whole_second(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and float(value).is_integer()
    )


def _has_valid_shot_timing(start: Any, end: Any, duration: Any) -> bool:
    return (
        _is_whole_second(start)
        and _is_whole_second(end)
        and isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and math.isfinite(duration)
        and 0 <= start < end <= duration
    )


def _clock(seconds: int | float) -> str:
    """Format a validator-approved integral timepoint without rounding."""
    whole = int(seconds)
    return f"{whole // 60:02d}:{whole % 60:02d}"


def _ordered_current_character_assets(
    character_assets: Iterable[dict[str, Any]],
    logical_ids: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[ValidationIssue]]:
    """Resolve logical segment character IDs to current visual artifact records.

    With ``logical_ids`` this makes the segment declaration authoritative.  Without
    them, the caller supplies the exact current ordered character collection (the
    review API intentionally has no segment argument).
    """
    errors: list[ValidationIssue] = []
    if logical_ids is not None and (
        not all(isinstance(item, str) and item for item in logical_ids)
        or len(logical_ids) != len(set(logical_ids))
    ):
        return [], [_issue(
            "INVALID_INPUT",
            "segment character asset IDs must be ordered and unique",
            "character_asset_ids",
        )]
    expected_logical_ids = set(logical_ids or ())
    candidates: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    seen_artifact_ids: set[str] = set()
    for index, asset in enumerate(character_assets):
        path = f"character_assets[{index}]"
        metadata = asset.get("media_metadata", {}) if isinstance(asset, dict) else {}
        logical_id = metadata.get("asset_id") if isinstance(metadata, dict) else None
        artifact_id = asset.get("artifact_id") if isinstance(asset, dict) else None
        if (
            not isinstance(asset, dict)
            or asset.get("artifact_type") != "VISUAL_ASSET"
            or metadata.get("asset_type") != "character"
            or not isinstance(artifact_id, str)
            or not artifact_id
            or not isinstance(metadata.get("reference_name"), str)
            or not metadata["reference_name"]
        ):
            errors.append(_issue(
                "UNAPPROVED_VISUAL_ASSET",
                "current character assets must be valid character visual artifacts",
                path,
            ))
            continue
        if artifact_id in seen_artifact_ids:
            errors.append(_issue(
                "UNAPPROVED_VISUAL_ASSET",
                "current character artifact IDs must be unique",
                path,
            ))
            continue
        seen_artifact_ids.add(artifact_id)
        if logical_ids is None:
            ordered.append(asset)
        elif logical_id in expected_logical_ids:
            if logical_id in candidates:
                errors.append(_issue(
                    "UNAPPROVED_VISUAL_ASSET",
                    "segment character logical IDs must resolve to one artifact",
                    path,
                ))
            else:
                candidates[logical_id] = asset
    if logical_ids is not None:
        missing = [item for item in logical_ids if item not in candidates]
        if missing:
            errors.append(_issue(
                "UNAPPROVED_VISUAL_ASSET",
                "segment character asset bindings are incomplete",
                "character_asset_ids",
            ))
        ordered = [candidates[item] for item in logical_ids if item in candidates]
    return ordered, errors


def _compile_dialogue(beat: dict[str, Any]) -> str:
    return (
        f'{beat["speaker"]}以{beat["tone"]}说：'
        f'{{{beat["text"]}}}，说话时{beat["synchronous_action"]}'
    )


def _compile_beat(beat: dict[str, Any]) -> str:
    if beat["kind"] == "dialogue":
        return _compile_dialogue(beat)
    subject = beat.get("character", "")
    description = beat.get("description", "")
    return "：".join(part for part in (subject, description) if part)


def compile_seedance_prompt(source: dict[str, Any]) -> str:
    """Compile one deterministic, local-only Seedance prompt from validated data."""
    for shot in source["shots"]:
        if not _has_valid_shot_timing(
            shot.get("start_seconds"),
            shot.get("end_seconds"),
            source.get("duration_seconds"),
        ):
            raise ValueError("compile_seedance_prompt requires validated whole-second shot timing")
    characters = "\n".join(
        f"- {item['name']}：{item['persistent_rule']}"
        for item in source["characters"]
    )
    shots = "\n\n".join(
        "\n".join(
            (
                f"分镜{shot['shot_number']}｜{_clock(shot['start_seconds'])}-{_clock(shot['end_seconds'])}",
                f"构图：{shot['framing_and_composition']}；镜头：{shot['camera']}",
                f"画面内容：{'；'.join(_compile_beat(beat) for beat in shot['beats'])}",
            )
        )
        for shot in source["shots"]
    )
    return "\n\n".join((
        "【基础设定】\n"
        f"场景：{source['scene']}\n"
        f"总时长：{source['duration_seconds']}秒\n"
        f"角色持续规则：\n{characters}",
        f"【氛围与画面】\n{source['look_and_feel']}",
        f"【画面内容】\n{shots}",
        f"【生成限制】\n{APPROVED_GENERATION_LIMITS}",
    )) + "\n"


def validate_prompt_source(
    source: dict[str, Any],
    segment: Any,
    storyboard: dict[str, Any],
    character_assets: Iterable[dict[str, Any]],
) -> ValidationReport:
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    if not isinstance(source, dict):
        return ValidationReport((_issue("INVALID_INPUT", "prompt source must be an object"),))
    for field in ("schema_version", "segment_id", "duration_seconds", "scene", "look_and_feel", "characters", "shots"):
        if field not in source:
            errors.append(_issue("INVALID_INPUT", f"prompt source requires {field}", field))
    if errors:
        return ValidationReport(tuple(errors))
    if source["schema_version"] != "1.0":
        errors.append(_issue("INVALID_INPUT", "unsupported prompt source schema", "schema_version"))
    if source["segment_id"] != _value(segment, "segment_id"):
        errors.append(_issue("INVALID_INPUT", "prompt source must bind the segment", "segment_id"))
    if source["duration_seconds"] != _value(segment, "target_duration_seconds"):
        errors.append(_issue("INVALID_INPUT", "prompt source duration must match segment", "duration_seconds"))
    if not isinstance(source["shots"], list) or len(source["shots"]) != _value(segment, "panel_count"):
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "one shot is required for each panel", "shots"))
    panels = storyboard.get("panels", []) if isinstance(storyboard, dict) else []
    if storyboard.get("segment_id") != source["segment_id"]:
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard must bind the prompt segment", "segment_id"))
    panel_ids = [panel.get("panel_id") for panel in panels if isinstance(panel, dict)]
    if len(panel_ids) != _value(segment, "panel_count"):
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "storyboard panel count must match segment", "shots"))
    expected_characters, character_asset_errors = _ordered_current_character_assets(
        character_assets,
        _value(segment, "character_asset_ids"),
    )
    errors.extend(character_asset_errors)
    if not isinstance(source["characters"], list) or not source["characters"]:
        errors.append(_issue("INVALID_INPUT", "at least one character is required", "characters"))
    else:
        if len(source["characters"]) != len(expected_characters):
            errors.append(_issue(
                "UNAPPROVED_VISUAL_ASSET",
                "prompt source characters must exactly match the segment character set",
                "characters",
            ))
        for index, character in enumerate(source["characters"]):
            path = f"characters[{index}]"
            if not isinstance(character, dict) or any(not isinstance(character.get(field), str) or not character[field] for field in ("name", "visual_asset_id", "persistent_rule")):
                errors.append(_issue("INVALID_INPUT", "character requires name, visual_asset_id and persistent_rule", path))
                continue
            if index >= len(expected_characters):
                continue
            asset = expected_characters[index]
            if (
                character["visual_asset_id"] != asset["artifact_id"]
                or character["name"] != asset["media_metadata"]["reference_name"]
            ):
                errors.append(_issue(
                    "UNAPPROVED_VISUAL_ASSET",
                    "characters must bind the complete ordered current segment assets",
                    path,
                ))
    non_dialogue = {key: value for key, value in source.items() if key != "shots"}
    if _contains_braces(non_dialogue) or _contains_forbidden_reference(source):
        errors.append(_issue("INVALID_PROMPT", "non-dialogue content may not use braces or @图片 references"))
    if isinstance(source["shots"], list):
        previous_end: float | None = None
        for index, shot in enumerate(source["shots"]):
            path = f"shots[{index}]"
            if not isinstance(shot, dict):
                errors.append(_issue("INVALID_INPUT", "shot must be an object", path))
                continue
            expected_number = index + 1
            expected_panel = panel_ids[index] if index < len(panel_ids) else None
            if shot.get("shot_number") != expected_number or shot.get("panel_id") != expected_panel:
                errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "shots must bind exact ordered storyboard panels", path))
            start, end = shot.get("start_seconds"), shot.get("end_seconds")
            if not _has_valid_shot_timing(start, end, source["duration_seconds"]):
                errors.append(_issue("INVALID_PROMPT", "shot timing must use finite whole seconds within duration", path))
            elif previous_end is not None and start < previous_end:
                errors.append(_issue("INVALID_PROMPT", "shot ranges must be ordered and may not overlap", path))
            if isinstance(end, (int, float)):
                previous_end = float(end)
            for field in ("framing_and_composition", "camera"):
                if not isinstance(shot.get(field), str) or not shot[field]:
                    errors.append(_issue("INVALID_INPUT", f"shot requires {field}", path))
            if _contains_braces({key: value for key, value in shot.items() if key != "beats"}) or _contains_forbidden_reference(shot):
                errors.append(_issue("INVALID_PROMPT", "shot metadata may not use braces or @图片 references", path))
            beats = shot.get("beats")
            if not isinstance(beats, list) or not beats:
                errors.append(_issue("INVALID_INPUT", "shot requires at least one beat", path))
                continue
            for beat_index, beat in enumerate(beats):
                beat_path = f"{path}.beats[{beat_index}]"
                if not isinstance(beat, dict) or beat.get("kind") not in BEAT_KINDS:
                    errors.append(_issue("INVALID_INPUT", "unsupported beat kind", beat_path))
                    continue
                if beat["kind"] == "dialogue":
                    if any(not isinstance(beat.get(field), str) or not beat[field] for field in ("speaker", "tone", "text", "synchronous_action")):
                        errors.append(_issue("INVALID_INPUT", "dialogue requires speaker, tone, text and synchronous_action", beat_path))
                    if _contains_braces(beat) or _contains_forbidden_reference(beat):
                        errors.append(_issue("INVALID_PROMPT", "dialogue may only introduce braces around text and cannot use @图片", beat_path))
                elif (
                    not isinstance(beat.get("description"), str)
                    or not beat["description"]
                    or _contains_braces(beat)
                    or _contains_forbidden_reference(beat)
                ):
                    errors.append(_issue("INVALID_PROMPT", "non-dialogue beats require brace-free descriptions", beat_path))
    if not errors:
        prompt = compile_seedance_prompt(source)
        if len(prompt) > PROMPT_RECOMMENDED_MAX_CHARS:
            warnings.append(_issue("PROMPT_LENGTH_RECOMMENDATION", "compiled prompt exceeds the configured recommendation"))
    return ValidationReport(tuple(errors), tuple(warnings))


def validate_prompt_review(
    review: dict[str, Any],
    source_artifact: dict[str, Any],
    prompt_artifact: dict[str, Any],
    grid_artifact: dict[str, Any],
    character_assets: Iterable[dict[str, Any]],
) -> ValidationReport:
    errors: list[ValidationIssue] = []
    if not isinstance(review, dict):
        return ValidationReport((_issue("INVALID_INPUT", "prompt review must be an object"),))
    allowed = {"PASS", "NEEDS_PROMPT_REVISION", "NEEDS_PANEL_REDRAW", "NEEDS_FULL_REDRAW", "BLOCKED_BY_USER_AUTHORIZATION"}
    if review.get("status") not in allowed:
        errors.append(_issue("INVALID_INPUT", "unsupported prompt review status", "status"))
    if review.get("status") != "PASS":
        return ValidationReport(tuple(errors))
    for prefix, artifact in (("prompt", prompt_artifact), ("grid", grid_artifact)):
        if review.get(f"{prefix}_artifact_id") != artifact.get("artifact_id") or review.get(f"{prefix}_sha256") != artifact.get("sha256"):
            errors.append(_issue("ARTIFACT_HASH_MISMATCH", f"PASS must bind exact {prefix} artifact id and hash", prefix))
    current_characters, character_asset_errors = _ordered_current_character_assets(
        character_assets
    )
    errors.extend(character_asset_errors)
    current_character_ids = [item["artifact_id"] for item in current_characters]
    source_character_ids = source_artifact.get("media_metadata", {}).get(
        "character_asset_ids"
    )
    if source_character_ids != current_character_ids:
        errors.append(_issue(
            "ARTIFACT_HASH_MISMATCH",
            "PASS requires source metadata to bind the exact current character artifact IDs in order",
            "character_asset_ids",
        ))
    expected_characters = {
        item["artifact_id"]: item.get("sha256")
        for item in current_characters
    }
    if review.get("character_hashes") != expected_characters:
        errors.append(_issue("ARTIFACT_HASH_MISMATCH", "PASS must bind all current character hashes", "character_hashes"))
    source_bindings = source_artifact.get("media_metadata", {}).get("shot_bindings", [])
    expected_mappings = [
        {"shot_number": item.get("shot_number"), "panel_id": item.get("panel_id")}
        for item in source_bindings
    ]
    mappings = review.get("shot_mappings")
    if not isinstance(mappings, list) or mappings != expected_mappings:
        errors.append(_issue("INVALID_STORYBOARD_SEQUENCE", "PASS requires one exact mapping for every shot", "shot_mappings"))
    return ValidationReport(tuple(errors))
