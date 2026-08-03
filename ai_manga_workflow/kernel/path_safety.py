from __future__ import annotations

import re
import unicodedata


SAFE_SEEDANCE_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_WINDOWS_RESERVED = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CLOCK$",
        "CONIN$",
        "CONOUT$",
        *(f"COM{number}" for number in range(1, 10)),
        *(f"LPT{number}" for number in range(1, 10)),
    }
)
_WINDOWS_INVALID = frozenset('<>:"/\\|?*')
_SEEDANCE_TOP_LEVEL = frozenset({"Seedance提示词.txt", "多宫格分镜.png"})
_SEEDANCE_REQUIRED_TOP_LEVEL = frozenset({"Seedance提示词.txt"})
_SEEDANCE_NAMESPACE = "05_seedance_tasks"
_SEEDANCE_STAGE_LEAF = re.compile(
    r"(?:prompt_source\.v(?:0[1-9]|[1-9]\d+)\.json"
    r"|Seedance提示词\.v(?:0[1-9]|[1-9]\d+)\.txt"
    r"|prompt_review\.v(?:0[1-9]|[1-9]\d+)\.json)"
)


def normalize_windows_leaf(
    value: object,
    *,
    allowed_suffixes: frozenset[str] | None = None,
) -> str:
    """Return one NFKC-normalized Win32-safe leaf or raise ValueError."""
    if not isinstance(value, str):
        raise ValueError("leaf must be text")
    normalized = unicodedata.normalize("NFKC", value)
    if (
        not normalized
        or normalized in {".", ".."}
        or normalized.rstrip(". ") != normalized
        or any(character in _WINDOWS_INVALID for character in normalized)
        or any(
            unicodedata.category(character).startswith("C")
            for character in normalized
        )
    ):
        raise ValueError("leaf is not Win32-safe")
    device_stem = normalized.split(".", 1)[0].rstrip(" ").upper()
    if not device_stem or device_stem in _WINDOWS_RESERVED:
        raise ValueError("leaf is a reserved Win32 name")
    if allowed_suffixes is not None:
        dot = normalized.rfind(".")
        suffix = normalized[dot:].casefold() if dot > 0 else ""
        if suffix not in allowed_suffixes:
            raise ValueError("leaf suffix is not allowed")
    return normalized


def canonical_seedance_member(value: object) -> str:
    """Validate one canonical path relative to a Seedance package root."""
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("Seedance package member is not canonical")
    if value in _SEEDANCE_TOP_LEVEL:
        return value
    parts = value.split("/")
    if len(parts) != 2 or parts[0] != "角色图":
        raise ValueError("Seedance package member has an invalid shape")
    normalized = normalize_windows_leaf(
        parts[1],
        allowed_suffixes=SAFE_SEEDANCE_IMAGE_SUFFIXES,
    )
    if normalized != parts[1]:
        raise ValueError("Seedance package member is not NFKC-canonical")
    return f"角色图/{normalized}"


def canonical_seedance_destination(value: object) -> str:
    """Validate the complete project-relative Seedance package destination."""
    if not isinstance(value, str) or "\\" in value:
        raise ValueError("Seedance destination is not canonical")
    parts = value.split("/")
    if (
        len(parts) not in {6, 7}
        or parts[0] != "episodes"
        or parts[2] != _SEEDANCE_NAMESPACE
        or re.fullmatch(r"v(?:0[1-9]|[1-9]\d+)", parts[4]) is None
    ):
        raise ValueError("Seedance destination has an invalid root shape")
    for identity in (parts[1], parts[3]):
        if normalize_windows_leaf(identity) != identity:
            raise ValueError("Seedance destination identity is not canonical")
    member = canonical_seedance_member("/".join(parts[5:]))
    canonical = "/".join((*parts[:5], member))
    if canonical != value:
        raise ValueError("Seedance destination is not canonical")
    return canonical


def contains_seedance_namespace(value: object) -> bool:
    """Return whether any normalized path component claims the protected namespace."""
    if not isinstance(value, str):
        return False
    return any(
        unicodedata.normalize("NFKC", part).casefold()
        == _SEEDANCE_NAMESPACE.casefold()
        for part in value.replace("\\", "/").split("/")
    )


def canonical_seedance_protected_destination(value: object) -> str:
    """Validate any formal destination allowed inside the Seedance namespace."""
    try:
        return canonical_seedance_destination(value)
    except ValueError:
        pass
    if not isinstance(value, str) or "\\" in value:
        raise ValueError("Seedance destination is not canonical")
    parts = value.split("/")
    if (
        len(parts) != 5
        or parts[0] != "episodes"
        or parts[2] != _SEEDANCE_NAMESPACE
    ):
        raise ValueError("Seedance formal artifact has an invalid root shape")
    for identity in (parts[1], parts[3]):
        if normalize_windows_leaf(identity) != identity:
            raise ValueError("Seedance destination identity is not canonical")
    leaf = normalize_windows_leaf(parts[4])
    if leaf != parts[4] or _SEEDANCE_STAGE_LEAF.fullmatch(leaf) is None:
        raise ValueError("Seedance formal artifact leaf is not canonical")
    return value


def validate_seedance_manifest_members(values: object) -> tuple[str, ...]:
    """Validate manifest keys and reject NFKC/casefold destination aliases."""
    if not isinstance(values, (list, tuple)):
        raise ValueError("Seedance manifest members must be ordered text")
    canonical: list[str] = []
    seen: set[str] = set()
    for value in values:
        member = canonical_seedance_member(value)
        folded = member.casefold()
        if folded in seen:
            raise ValueError("Seedance manifest members are duplicated")
        seen.add(folded)
        canonical.append(member)
    if not _SEEDANCE_REQUIRED_TOP_LEVEL.issubset(canonical):
        raise ValueError("Seedance manifest omits required operator files")
    return tuple(canonical)
