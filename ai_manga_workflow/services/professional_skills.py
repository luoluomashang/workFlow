from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from ai_manga_workflow.kernel.hashing import file_sha256
from ai_manga_workflow.kernel.models import PreparedFile


MOTION_SKILL_VERSION = "1.2.0"
PROFESSIONAL_STAGES = frozenset({
    "segment_plan", "storyboard", "seedance_prompt_preflight",
    "seedance_prompt", "seedance_review",
})


@dataclass(frozen=True, slots=True)
class ProfessionalSkillBundle:
    professional_identity: str
    skill_version: str
    professional_principles: tuple[str, ...]
    decision_rules: tuple[str, ...]
    forbidden_behaviors: tuple[str, ...]
    skill_inputs: tuple[str, ...]
    skill_input_hashes: dict[str, str]
    prepared_files: tuple[PreparedFile, ...]


_COMMON_PRINCIPLES = (
    "信息点是可见状态变化；重复运动仅在距离、方向、障碍、姿态、关系或对象改变时重新计数。",
    "纯氛围、运镜或形容词不能填补叙事信息缺口；声音必须有可见原因或可见反应。",
    "只使用已批准事件、目标、结果和对白意图。",
)
_COMMON_FORBIDDEN = (
    "不得添加未批准事件、目标、结果或对白意图。",
    "不得把镜内计时、内部 ID 或计划账本泄漏到最终 Seedance 提示词。",
    "不得把项目时间预算表述为官方 Seedance 参数。",
)
_STAGE_PROFILES = {
    "segment_plan": {
        "identity": "短篇叙事节奏导演兼剪辑师",
        "rules": (
            "按可见状态变化和信息密度分段，而非机械等长或一事件一段。",
            "叙事改变型修复给出 2–3 个候选，并等待哈希绑定的用户决定。",
        ),
        "files": (
            "SKILL.md", "references/professional-role-prompts.md",
            "references/dramaturgy-and-visible-action.md",
            "references/information-density.md",
            "references/audiovisual-causality.md",
            "references/source-attribution.md", "examples/early-completion.md",
            "examples/repetitive-motion.md",
        ),
    },
    "storyboard": {
        "identity": "动态分镜导演兼动作编排师",
        "rules": (
            "每格对应一个连续可见节拍，并用状态变化而非重复追逐填满时长。",
            "叙事改变型修复给出 2–3 个候选，并等待哈希绑定的用户决定。",
        ),
        "files": (
            "SKILL.md", "references/professional-role-prompts.md",
            "references/dramaturgy-and-visible-action.md",
            "references/information-density.md", "references/dynamic-storyboard.md",
            "references/audiovisual-causality.md",
            "references/source-attribution.md", "examples/early-completion.md",
            "examples/repetitive-motion.md", "examples/intentional-hold.md",
            "scripts/lint_temporal_plan.py",
        ),
    },
    "seedance_prompt": {
        "identity": "Seedance视听提示词导演",
        "rules": (
            "将批准的可见动作、反应和有因果的自然声音编译成自然散文。",
            "删除内部镜内计时和 ID；叙事改变型修复给出 2–3 个候选并等待哈希绑定决定。",
        ),
        "files": (
            "SKILL.md", "references/professional-role-prompts.md",
            "references/seedance-prompt-grammar.md",
            "references/audiovisual-causality.md",
            "references/reference-prompt-analysis.md",
            "references/source-attribution.md", "examples/good-bad-pairs.md",
        ),
    },
    "seedance_prompt_preflight": {
        "identity": "Seedance视听提示词导演",
        "rules": (
            "依据批准的分段节拍先编写预演草稿，并使用确定性的 preflight-beat 绑定保留可追溯性。",
            "预演草稿不得冒充正式提示词或门禁证据；分镜完成后仍须重新编译并审查正式提示词。",
        ),
        "files": (
            "SKILL.md", "references/professional-role-prompts.md",
            "references/seedance-prompt-grammar.md",
            "references/audiovisual-causality.md",
            "references/reference-prompt-analysis.md",
            "references/source-attribution.md", "examples/good-bad-pairs.md",
        ),
    },
    "seedance_review": {
        "identity": "独立成片节奏审查导演兼生成可行性审查员",
        "rules": (
            "审查可见证据、因果声音、自然提示词语法和批准边界，并按问题路由。",
            "叙事改变型修复给出 2–3 个候选，并等待哈希绑定的用户决定。",
        ),
        "files": (
            "SKILL.md", "references/professional-role-prompts.md",
            "references/review-rubric.md", "references/seedance-prompt-grammar.md",
            "references/audiovisual-causality.md",
            "references/reference-prompt-analysis.md",
            "references/source-attribution.md", "examples/good-bad-pairs.md",
            "scripts/lint_temporal_plan.py",
        ),
    },
}


def _safe_skill_source(repository_root: Path, relative_path: str) -> Path:
    root = (repository_root / "skills" / "seedance-motion-directing").resolve()
    source = (root / relative_path).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError(f"required Seedance motion Skill file is missing: {relative_path}")
    return source


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    shutil.copyfile(source, temporary)
    os.replace(temporary, destination)


def build_professional_skill_bundle(
    stage: str, run_id: str, repository_root: Path, staging_root: Path,
) -> ProfessionalSkillBundle:
    if stage not in PROFESSIONAL_STAGES:
        raise ValueError(f"unsupported professional stage: {stage}")
    profile = _STAGE_PROFILES[stage]
    skill_inputs: list[str] = []
    hashes: dict[str, str] = {}
    prepared: list[PreparedFile] = []
    for relative in profile["files"]:
        source = _safe_skill_source(repository_root, relative)
        staged = staging_root / "skill" / relative
        _atomic_copy(source, staged)
        destination = f"task_packets/{run_id}/skill/{relative}"
        skill_inputs.append(destination)
        hashes[destination] = file_sha256(staged)
        prepared.append(PreparedFile(staged, destination))
    return ProfessionalSkillBundle(
        professional_identity=profile["identity"],
        skill_version=MOTION_SKILL_VERSION,
        professional_principles=_COMMON_PRINCIPLES,
        decision_rules=profile["rules"],
        forbidden_behaviors=_COMMON_FORBIDDEN,
        skill_inputs=tuple(skill_inputs),
        skill_input_hashes=hashes,
        prepared_files=tuple(prepared),
    )
