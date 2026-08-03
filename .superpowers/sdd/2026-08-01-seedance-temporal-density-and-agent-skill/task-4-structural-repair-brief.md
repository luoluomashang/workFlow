# Task 4 Structural Repair — Canonical Stable Character Traits

User authorized this architectural repair after five regex-based fix rounds failed review.

Read first:

- `agent.md`
- `task-4-brief.md`
- `task-4-report.md`
- `task-4-review-round-4.md`
- current `ai_manga_workflow/services/seedance_prompts.py`
- current visual-asset metadata path in `ai_manga_workflow/services/stages.py`

## Verified root cause

Prompt source currently accepts free prose in `character_design`, then tries to infer whether arbitrary Chinese/English prose is stable using an expanding regex. Five rounds produced alternating false positives (`先天性`, `先锋派`, spatial `开始`) and false negatives (new sequence synonyms). This semantic blacklist is not a sound authorization boundary.

The authoritative character `VISUAL_ASSET` already carries hash-bound `media_metadata.fixed_traits`, populated from the user-approved visual catalog. Prompt generation must reuse that canonical data rather than authoring another character-description field.

## Required design

1. Replace every prompt-source character row with exactly:

   ```json
   {
     "name": "...",
     "visual_asset_id": "...",
     "fixed_traits": ["...", "..."]
   }
   ```

   Remove `character_design` completely. Do not support both shapes.

2. `fixed_traits` must be a JSON list of strings and must equal the resolved approved character asset's `media_metadata.fixed_traits` exactly, including order and contents. The prompt task cannot add, remove, rewrite, reorder, or substitute a trait. A mismatch is a controlled validation failure.

3. Validate resolved character asset metadata defensively: `fixed_traits` is a list of strings; malformed metadata returns a controlled report. Empty canonical traits are allowed and compile to the deterministic stable sentence `外观以当前批准角色图为唯一依据` rather than invented details.

4. Compile non-empty traits as stable character-setting prose only, in canonical order. Do not emit field names, IDs, variable traits, forbidden drift, key props, segment state, entry/exit state, or change descriptions.

5. Delete the character-change semantic regex and its synonym blacklist. Internal timing/phase/result/ID leak validation still applies to other prompt-authored prose. Canonical fixed traits are not rewritten or semantically guessed; their authorization is exact artifact/hash-bound equality.

6. Update the Task 4 stage contract and all schema-v3 fixtures/builders to `fixed_traits`. Pending recovery continues to use the same validator. No schema-v2 or old `character_design` compatibility branch.

## TDD acceptance matrix

Write and run RED before production changes. At minimum prove:

- old `character_design` rows are rejected;
- exact canonical fixed traits pass and compile in order;
- custom dynamic prose, added/removed/reordered/changed traits fail because they differ from the approved asset;
- malformed root/source/asset `fixed_traits` types fail without raw exceptions;
- empty canonical traits compile to the deterministic role-image sentence;
- canonical stable phrases containing `先天性`, `先锋派`, `最终幻想`, and `披风从肩部开始垂至脚踝` pass without lexical special cases;
- story actions remain in beats and compile normally;
- final prompt does not contain `character_design`, `fixed_traits`, IDs, planning fields, key props, or segment state;
- normal and publication-gap recovery still validate the new shape;
- old fixtures are replaced, not accepted conditionally.

## Files in scope

- `ai_manga_workflow/services/seedance_prompts.py`
- `ai_manga_workflow/services/stages.py`
- `tests/helpers.py`
- `tests/test_seedance_prompts.py`
- `tests/test_prompt_temporal_bindings.py`
- `tests/test_segments_storyboards_seedance.py`
- only directly necessary Task 4 contract tests

Do not touch Task 5 decision/invalidation, v3 acceptance project, external APIs, browser, GUI, generation, TTS, or publishing.

## Verification and report

Use strict TDD. Record RED, then run:

`pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q`

Run compileall for changed production files. Append a `Structural Repair` section to `task-4-report.md` with root cause, RED/GREEN evidence, changed files, scope, and concerns. The workspace is non-Git; do not initialize Git.
