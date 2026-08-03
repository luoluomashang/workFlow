# Task 1 Brief — Versioned Professional Skill and Hash-Bound Task Packets

## Outcome

Create the repository-local `seedance-motion-directing` Skill and make `segment_plan`, `storyboard`, `seedance_prompt`, and `seedance_review` task packets contain immutable, hash-verified snapshots of the stage-relevant Skill files plus the exact professional profile.

## Required reading

Read these files completely before editing:

1. `E:\codex\workFlow\agent.md`
2. `C:\Users\qwert147\.codex\plugins\cache\openai-curated-remote\superpowers\6.2.0\skills\test-driven-development\SKILL.md`
3. `C:\Users\qwert147\.codex\plugins\cache\openai-curated-remote\superpowers\6.2.0\skills\writing-skills\SKILL.md`
4. `C:\Users\qwert147\.codex\skills\.system\skill-creator\SKILL.md`
5. `E:\codex\workFlow\.superpowers\sdd\2026-08-01-seedance-temporal-density-and-agent-skill\skill-baseline-report.md`

Do not read the whole implementation plan. This brief is the task's source of truth.

## Global constraints

- Work in `E:\codex\workFlow`; it is intentionally not a Git repository. Do not initialize Git and do not claim a commit.
- Use TDD: add a focused failing test, run it and record the expected RED, then implement the minimum production change, then run GREEN and focused regressions.
- Use `apply_patch` for edits. Preserve user changes and avoid unrelated refactors.
- Keep the project local-only. Add no generation, editing, TTS, publishing, login, upload, download, polling, billing, browser, or GUI API.
- Do not add another state store or old-schema compatibility layer.
- Do not modify `acceptance_runs/phibee-nuonu-chengdu-v2`.
- Do not delegate another subagent.

## Files

Create:

- `skills/seedance-motion-directing/SKILL.md`
- `skills/seedance-motion-directing/agents/openai.yaml`
- `skills/seedance-motion-directing/references/professional-role-prompts.md`
- `skills/seedance-motion-directing/references/dramaturgy-and-visible-action.md`
- `skills/seedance-motion-directing/references/information-density.md`
- `skills/seedance-motion-directing/references/dynamic-storyboard.md`
- `skills/seedance-motion-directing/references/seedance-prompt-grammar.md`
- `skills/seedance-motion-directing/references/audiovisual-causality.md`
- `skills/seedance-motion-directing/references/review-rubric.md`
- `skills/seedance-motion-directing/references/reference-prompt-analysis.md`
- `skills/seedance-motion-directing/references/source-attribution.md`
- `skills/seedance-motion-directing/examples/early-completion.md`
- `skills/seedance-motion-directing/examples/repetitive-motion.md`
- `skills/seedance-motion-directing/examples/intentional-hold.md`
- `skills/seedance-motion-directing/examples/good-bad-pairs.md`
- `ai_manga_workflow/services/professional_skills.py`
- `tests/test_professional_skill_packets.py`

Modify:

- `agent.md`
- `ai_manga_workflow/services/stages.py`
- `tests/test_segments_storyboards_seedance.py` only where existing task-packet assertions must include the new contract.

Do not create Task 3's `scripts/lint_temporal_plan.py` yet.

## Skill content contract

- Skill directory and frontmatter name: `seedance-motion-directing`.
- Version constant: `1.0.0`. Keep version in production metadata/profile; frontmatter must contain only `name` and `description` to satisfy the installed Skill validator.
- Description must start with `Use when`, describe the triggering contexts, and avoid summarizing the workflow as a shortcut.
- `SKILL.md` is a thin routing entry. Detailed definitions belong in one-level `references/`; examples belong in `examples/`.
- The four exact identities are:
  - `segment_plan`: `短篇叙事节奏导演兼剪辑师`
  - `storyboard`: `动态分镜导演兼动作编排师`
  - `seedance_prompt`: `Seedance视听提示词导演`
  - `seedance_review`: `独立成片节奏审查导演兼生成可行性审查员`
- The Skill must encode the approved professional definitions: information point means visible state change; repeated movement counts once unless distance/direction/obstacle/posture/relationship/object changes; pure ambience/camera/adjectives do not fill a gap; sound counts only with a visible cause or reaction; never add an unapproved event/goal/result/dialogue intention; never leak intra-shot timing or internal IDs into the final prompt; story-changing fixes return 2–3 candidates and await a hash-bound user decision.
- References must cover the nine-part role prompt structure, visible dramaturgy, information density, dynamic storyboards, Seedance natural prompt grammar, audiovisual causality, review evidence/routing, analysis of the local target prompt, and source attribution.
- `source-attribution.md` must distinguish official ByteDance material, official OpenAI/Google/Anthropic agent guidance, transferable community material, and project-derived calibration rules. Do not represent project time budgets as official Seedance parameters.
- Examples must each contain a concrete input, expected issue classification, 2–3 candidate suggestions when failing, and expected natural compiled prose when passing.
- Run the system skill validator from `skill-creator`; create/regenerate `agents/openai.yaml` deterministically from the final Skill.
- Perform at least one GREEN forward-test with a fresh subagent-equivalent evaluation if the harness allows; because this task agent cannot delegate, encode forward-test cases as deterministic repository tests and report that limitation clearly. The main controller will dispatch the independent GREEN evaluator after implementation.

## Production interfaces

Create exactly:

```python
MOTION_SKILL_VERSION = "1.0.0"
PROFESSIONAL_STAGES = frozenset({
    "segment_plan", "storyboard", "seedance_prompt", "seedance_review",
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

def build_professional_skill_bundle(
    stage: str,
    run_id: str,
    repository_root: Path,
    staging_root: Path,
) -> ProfessionalSkillBundle:
    ...
```

Implementation requirements:

- Reject unsupported stages with `ValueError`.
- Resolve source Skill root only from `repository_root / "skills" / "seedance-motion-directing"`.
- Select only the files routed for the current stage.
- Copy selected files to staging and commit them atomically into `task_packets/<run_id>/skill/<skill-relative-path>` with the task packet.
- Store project-relative snapshot paths in `skill_inputs`; store the SHA-256 of each copied snapshot in `skill_input_hashes`.
- Merge `skill_input_hashes` into existing `locked_input_hashes`; add IDs only for real artifacts, not Skill files.
- Add these packet and run-record fields exactly: `professional_identity`, `skill_version`, `skill_inputs`, `skill_input_hashes`, `professional_principles`, `decision_rules`, `forbidden_behaviors`, and existing `output_contract`.
- Relevant Skill snapshots must therefore be checked by the existing locked-input verification on completion. Unrelated stages must not receive professional fields.
- Derive repository root in `stages.py` from `Path(__file__).resolve().parents[2]`; do not search arbitrary parents.
- Replay/idempotency must return the original packet/run without duplicating or changing snapshot hashes.

## Required TDD evidence

Add focused tests that prove:

1. Each of the four stages gets its exact identity and Skill version `1.0.0`.
2. `skill_inputs` is non-empty and has the same keys as `skill_input_hashes`.
3. Every snapshot file exists below the project root and hashes to the recorded value.
4. `professional_principles`, `decision_rules`, `forbidden_behaviors`, and `output_contract` are non-empty.
5. Mutating one copied Skill snapshot after preparation makes completion fail because a locked input changed.
6. A non-professional stage packet does not contain the new fields.
7. Packet replay preserves the professional fields and hashes.
8. Skill frontmatter, directory structure, routing links, and source-attribution categories validate.

Use a fixture appropriate to each stage's gate/phase prerequisites; do not reuse one fixture if that makes stage preparation invalid.

Run at minimum:

```powershell
pytest tests/test_professional_skill_packets.py -q
pytest tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
```

Also run the Skill validator and include its exact command/output in the report.

## Report contract

Write the full report to:

`E:\codex\workFlow\.superpowers\sdd\2026-08-01-seedance-temporal-density-and-agent-skill\task-1-report.md`

The report must contain:

- `STATUS: DONE`, `DONE_WITH_CONCERNS`, `NEEDS_CONTEXT`, or `BLOCKED`.
- Files created/modified.
- RED command and the expected failure observed before production edits.
- GREEN commands and exact pass/fail counts.
- Skill validation command/output.
- Self-review against every numbered TDD requirement.
- Non-Git checkpoint note.
- Concerns and explicit scope exclusions.

Return to the controller only the status, report path, one-line test summary, and concerns.
