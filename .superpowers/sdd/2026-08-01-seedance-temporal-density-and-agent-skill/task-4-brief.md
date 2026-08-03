# Task 4 Brief — Schema-v3 Prompt Bindings, Natural Compiler, and Independent Review

Implement **only Task 4** from:

- `docs/superpowers/plans/2026-08-01-seedance-temporal-density-and-agent-skill.md`
- approved design: `docs/superpowers/specs/2026-08-01-seedance-temporal-density-and-agent-skill-design.md`

Read `agent.md` first, then the repository Skill routes required for prompt and review work. This is a local-only file workflow: no external generation, login, browser, upload, download, TTS, publishing, or compatibility layer.

## Required production result

1. Set `PROMPT_SOURCE_SCHEMA_VERSION = "3.0"`; replace schema-v2 fixtures rather than accepting both.
2. Every dialogue beat has exactly `kind`, `speaker`, `tone`, `text`, `information_point_ids`; every non-dialogue beat has exactly `kind`, optional `character`, `description`, `information_point_ids`.
3. Derive authoritative IDs from each storyboard panel temporal plan. Every beat has a non-empty binding to IDs from its bound shot/panel; unknown IDs are `UNAUTHORIZED_STORY_CHANGE`; missing approved IDs are `INFORMATION_POINT_UNBOUND`.
4. Reject intra-shot scheduling language with `INTERNAL_TIMING_LEAKED`, including `前/随后/最后/第 + number + 秒` and numeric internal ranges, without rejecting compiler-owned outer shot headers.
5. Compilation ignores IDs and all temporal planning metadata. It retains the four approved sections, separates `景别` / `构图` / `运镜手法`, keeps only stable character design, preserves `style_core` / `visual_tone` / `color_and_lighting`, and combines sound with its visible cause/reaction rather than adding a sound block.
6. Upgrade prompt review: seven evidence fields for every status; non-PASS has issues plus exactly 2–3 unapplied suggestions per referenced issue; owner is one of `script`, `segment_plan`, `storyboard`, `seedance_prompt`; suggestions carry insertion stage, visible change, gap solved, estimated time cost, continuity impact, and story impact. Preserve exact prompt/grid/character/shot hash bindings.
7. Publish owner routing in the stage contract: script→SCRIPT_GATE, segment_plan→SEGMENT_GATE, storyboard/seedance_prompt→STORYBOARD_GATE.

## Files in scope

- `ai_manga_workflow/services/seedance_prompts.py`
- `ai_manga_workflow/services/stages.py`
- `tests/helpers.py`
- `tests/test_seedance_prompts.py`
- create `tests/test_prompt_temporal_bindings.py`
- `tests/test_segments_storyboards_seedance.py`
- only directly necessary local Skill snapshot/contract tests if a real mismatch is found; explain it.

Do not touch Task 5 decision/revision/invalidation behavior or acceptance v3.

## TDD and verification

Use strict red-green-refactor. Record exact RED output before production changes. Cover at minimum:

- exact successful ID union and panel-local binding;
- empty/missing binding, approved ID omitted, unknown/cross-panel ID;
- all forbidden timing examples plus safe natural prose;
- compiled prompt contains natural audiovisual prose and outer ranges but no IDs, temporal-plan/result-phase language, intra-shot scheduling, independent sound block, changing character state, key props, or per-segment state fields;
- PASS and non-PASS review evidence, bad owner/status/numeric types/non-finite numbers, zero/one/four suggestions, unbound/duplicate suggestions and issues, hash mismatch;
- stage packet routing and normal/pending completion behavior.

Required final suite:

`pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q`

Also run compileall for changed production files. Do not initialize Git; record the non-Git checkpoint.

## Report

Write `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-4-report.md` with:

- STATUS (`COMPLETE` or `BLOCKED`)
- RED evidence
- changed files and behavioral summary
- exact test/compile commands and outputs
- scope exclusions and concerns

Do not claim Task 4 complete merely because tests were written; all requirements and the final suite must pass.
