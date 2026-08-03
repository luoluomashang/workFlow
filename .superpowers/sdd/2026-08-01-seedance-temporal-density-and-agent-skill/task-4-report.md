# Task 4 Report — Schema-v3 Prompt Bindings, Natural Compiler, and Independent Review

## Structural Repair — canonical stable character traits

### STATUS

COMPLETE

### Root cause verification

The prompt source duplicated approved character appearance as free prose in
`character_design`, then attempted to infer stability with an expanding
semantic regex. Direct reproduction against the pre-repair validator showed
both failure modes: it rejected canonical stable prose `先天性白发` and
`先锋派风格`, while accepting the dynamic sequence `开场戴帽，收尾时摘帽`.
The approved character `VISUAL_ASSET.media_metadata.fixed_traits` is already
the artifact/hash-bound authority, so lexical inference was removed rather
than extended again.

### RED evidence

After replacing the focused fixtures and acceptance matrix with the required
`fixed_traits` shape, before production changes:

```text
pytest tests/test_prompt_temporal_bindings.py -q
20 failed, 54 passed in 1.18s
```

The failures were caused by the old exact `character_design` contract, the
old compiler lookup, missing canonical equality checks, missing malformed
asset handling, and missing empty-trait fallback.

The machine-readable task-packet character contract was then tightened with a
separate test-first cycle:

```text
pytest tests/test_segments_storyboards_seedance.py::test_seedance_prompt_and_review_use_exact_local_prompt_artifacts -q
1 failed in 3.39s (KeyError: character_contract)

pytest tests/test_segments_storyboards_seedance.py::test_seedance_prompt_and_review_use_exact_local_prompt_artifacts -q
1 passed in 3.46s
```

### Production and fixture changes

- `ai_manga_workflow/services/seedance_prompts.py`
  - Removes the free-text `character_design` field and its semantic synonym
    regex completely.
  - Requires each source character to contain exactly `name`,
    `visual_asset_id`, and `fixed_traits`.
  - Defensively validates approved asset `media_metadata.fixed_traits` as an
    ordered list of non-empty strings, allows an empty list, and requires
    exact source-to-asset equality including order and contents.
  - Compiles canonical traits in order; an empty approved list compiles to
    `外观以当前批准角色图为唯一依据`.
  - Keeps internal timing/planning validation on other prompt-authored prose;
    canonical traits are authorized by exact artifact binding and are not
    semantically guessed or rewritten.
- `ai_manga_workflow/services/stages.py`
  - Publishes `fixed_traits` in the schema-v3 character contract and documents
    the exact approved-asset equality invariant.
- `tests/helpers.py`, `tests/test_seedance_prompts.py`,
  `tests/test_prompt_temporal_bindings.py`, and
  `tests/test_segments_storyboards_seedance.py`
  - Replace Task 4 fixtures/builders with the new shape, bind values directly
    to approved visual metadata, and cover normal completion plus
    publication-gap recovery with the same validator.
  - Cover legacy-shape rejection; exact-order compilation; added, removed,
    reordered, changed, and dynamic custom trait rejection; malformed source
    and asset types; empty canonical traits; lexical false-positive phrases;
    beat-domain story actions; and final-prompt internal-field omission.

No compatibility branch for the old shape was added.

### GREEN verification

```text
pytest tests/test_prompt_temporal_bindings.py -q
74 passed in 0.12s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
145 passed in 75.51s (0:01:15)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0

rg -n "character_design|_CHARACTER_DESIGN_CHANGE" ai_manga_workflow
no matches
```

### Scope and concerns

- Changes are limited to Task 4 prompt validation/compiler, its published
  stage contract, directly required fixtures/tests, and this report.
- Task 5 decision/invalidation, the v3 acceptance project, external APIs,
  browser/GUI, generation, TTS, and publishing were not changed.
- Workspace remains non-Git; no repository or compatibility layer was created.
- No unresolved implementation concerns. Independent re-review remains the
  controller's next gate.

## STATUS

COMPLETE

## RED evidence

Before production changes, the new Task 4 focused test suite was run with:

```text
pytest tests/test_prompt_temporal_bindings.py -q
```

Result: `12 failed, 2 passed in 0.95s`.

The v2 validator rejected schema `3.0`, accepted non-PASS reviews without
evidence/suggestions, and did not recognize information-point bindings or
intra-shot scheduling language.

## Changed files and behavior

- `ai_manga_workflow/services/seedance_prompts.py`
  - Sets `PROMPT_SOURCE_SCHEMA_VERSION = "3.0"` with no v2 acceptance path.
  - Requires exact dialogue/non-dialogue beat schemas and non-empty,
    panel-local `information_point_ids` bindings derived from storyboard
    `temporal_plan` information points.
  - Reports missing approved points as `INFORMATION_POINT_UNBOUND`, and
    unknown/cross-panel points as `UNAUTHORIZED_STORY_CHANGE`.
  - Rejects intra-shot schedule prose (`前/随后/最后/第N秒` and numeric
    internal ranges) as `INTERNAL_TIMING_LEAKED`.
  - Compiles only natural audiovisual prose and stable character design;
    information IDs and temporal planning data remain internal. Outer shot
    ranges preserve half-second boundaries when the approved storyboard uses
    them.
  - Validates evidence, exact bindings, issue ownership, and 2–3 unapplied
    suggestions per non-PASS issue for every prompt-review status.
- `ai_manga_workflow/services/stages.py`
  - Publishes v3 prompt/review contracts and `UPSTREAM_GATE` routing:
    `script → SCRIPT_GATE`, `segment_plan → SEGMENT_GATE`, and
    `storyboard`/`seedance_prompt → STORYBOARD_GATE`.
  - Persists validated review owner and upstream gate metadata on
    `SEEDANCE_PROMPT_REVIEW` artifacts.
- `tests/helpers.py`, `tests/test_seedance_prompts.py`, and
  `tests/test_segments_storyboards_seedance.py`
  - Replace schema-v2 fixtures with v3 bindings and full review evidence.
- `tests/test_prompt_temporal_bindings.py`
  - Adds focused binding, leak, natural-compiler, review-evidence, duplicate,
    unbound-suggestion, and review-owner coverage.

## Verification

```text
pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
86 passed in 73.74s (0:01:13)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

`git rev-parse --is-inside-work-tree` returned `fatal: not a git repository`.
Task 4 commit skipped: workspace is not a Git worktree.

## Scope exclusions and concerns

- Did not modify Task 5 decision/revision/invalidation behavior.
- Did not create or change the v3 acceptance project.
- Did not add external APIs, generation, browser, upload, TTS, or publishing.
- No unresolved Task 4 concerns.

---

## Fix Round 3 — response to independent review

### STATUS

COMPLETE

### RED evidence

```text
pytest tests/test_prompt_temporal_bindings.py -q
11 failed, 44 passed in 1.09s
```

The failures proved that isolated repository phase terminology, no-percent
result position/ratio values, and several character-design process forms were
still accepted.

### Fixed findings

1. Rejects isolated and transition phase-planning prose for repository names
   `setup`, `development`, `obstacle`, `complication`, `result`, `exit`,
   `aftermath`, and `hold` when used with `阶段`/`phase` context.
2. Rejects Chinese and English result-position/result-ratio numeric planning
   values with or without `%`; ordinary story prose and legal visual percentage
   wording remain allowed.
3. Character-design-only process checks now cover later/final/initial markers,
   `从…变为…`, and visible prop-state transitions. The same actions remain
   legal in beat descriptions.
4. Review owner/status/numeric/suggestion-issue mutations now each construct a
   fresh clean non-PASS review fixture, so no prior invalid field can mask the
   assertion under test.

### Changed files

- `ai_manga_workflow/services/seedance_prompts.py`
- `tests/test_prompt_temporal_bindings.py`

### GREEN verification

```text
pytest tests/test_prompt_temporal_bindings.py -q
55 passed in 0.08s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
126 passed in 74.23s (0:01:14)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

### Scope and concerns

- Only Task 4 validator and focused test updates; Task 5, v3 acceptance, and
  external integration remain untouched.
- No unresolved Task 4 concerns.

---

## Fix Round 5 — final response to independent review

### STATUS

COMPLETE

### RED evidence

After adding four independent dynamic-design cases and the spatial-origin
positive case, before production changes:

```text
pytest tests/test_prompt_temporal_bindings.py -q
5 failed, 64 passed in 0.99s
```

The four sequence/state-change descriptions were accepted, while the stable
spatial design `最终幻想风格的剑士，披风从肩部开始垂至脚踝` was incorrectly
rejected because `开始` was treated as a blanket process marker.

### Fixed findings

1. Character-design validation treats explicit temporal sequence markers
   (`先`, `后来`, `不久后`, `随后`, `稍后`, `然后`, `接着`, and initial/final
   forms) as evidence of changing description. Stable style compounds
   `后来主义` and `最终幻想` remain excluded from those marker matches.
2. Direct state changes cover intervening agents (`被风吹走` / `被风吹落`) as
   well as `摘下` and `换上`.
3. `开始` is no longer globally forbidden. It is only matched when followed by
   an explicit change/action predicate, so spatial-origin phrasing remains
   valid.

### Changed files

- `ai_manga_workflow/services/seedance_prompts.py`
- `tests/test_prompt_temporal_bindings.py`
- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-4-report.md`

### GREEN verification

```text
pytest tests/test_prompt_temporal_bindings.py -q
69 passed in 0.11s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
140 passed in 74.19s (0:01:14)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

### Scope and concerns

- Only Task 4 stable-character-design validation and focused tests changed.
- Phase behavior and beat-domain positive behavior remain covered and green.
- Task 5, v3 acceptance, and external integration remain untouched.
- No unresolved Task 4 concerns.

---

## Fix Round 4 — response to independent review

### STATUS

COMPLETE

### RED evidence

After adding the round-4 discriminating boundary tests, before production
changes:

```text
pytest tests/test_prompt_temporal_bindings.py -q
4 failed, 60 passed in 0.97s
```

The failures showed that `hold to exit` was parsed as a phase transition
without planning context; dynamic character-design forms using `后来` and
`不久后` were accepted; and the stable style term `最终幻想` was incorrectly
treated as a temporal change.

### Fixed findings

1. A phase transition now needs `阶段` or `phase` on at least one endpoint.
   Explicit planning transitions remain blocked, while the natural action
   `She keeps her hold to exit the narrow passage.` is legal.
2. Character-design validation now blocks temporal markers `后来` and
   `不久后` only when paired with an explicit visible state-change verb, while
   retaining existing `从…变为…` checks. Stable style and fixed-wardrobe prose,
   including `最终幻想风格的棕发女孩，戴着固定款宽檐帽`, remains legal. The same
   dynamic actions continue to be legal beat descriptions.

### Changed files

- `ai_manga_workflow/services/seedance_prompts.py`
- `tests/test_prompt_temporal_bindings.py`
- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-4-report.md`

### GREEN verification

```text
pytest tests/test_prompt_temporal_bindings.py -q
64 passed in 0.09s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
135 passed in 76.48s (0:01:16)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

### Scope and concerns

- Only Task 4 validator and focused test updates; Task 5, v3 acceptance, and
  external integration remain untouched.
- No unresolved Task 4 concerns.

---

## Fix Round 2 — response to independent review

### STATUS

COMPLETE

### RED evidence

```text
pytest tests/test_prompt_temporal_bindings.py -q
4 failed, 32 passed in 1.02s
```

The failing cases showed that a list-valued suggestion `issue_id` could still
raise `TypeError`; arbitrary approved IDs could appear in compiled prose;
mixed internal phase planning and changing character-design prose were
accepted; and the prior global percentage pattern rejected legal composition
and color wording.

### Fixed findings

1. Suggestion `issue_id` is now type-checked before set membership, producing
   a controlled validation report for any malformed JSON type.
2. The validator derives the actual approved information-point IDs from the
   storyboard and rejects any occurrence of any such ID in fields the compiler
   can emit, while continuing to exclude `information_point_ids` bindings from
   prose scanning.
3. Internal phase transitions, including mixed Chinese/English prose such as
   `setup阶段转为result阶段`, are blocked before compilation.
4. `character_design` rejects current-to-later process/state wording such as
   `当前戴帽，稍后帽子被吹走`; equivalent natural action prose remains valid in
   a beat description.
5. Removed the global percentage ban. Only result position/ratio planning
   context is forbidden; composition `角色占画面30%` and color
   `色彩饱和度降低20%` pass.

### Changed files

- `ai_manga_workflow/services/seedance_prompts.py`
- `tests/test_prompt_temporal_bindings.py`

### GREEN verification

```text
pytest tests/test_prompt_temporal_bindings.py -q
36 passed in 0.09s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
107 passed in 75.81s (0:01:15)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

### Scope and concerns

- Only Task 4 validator and focused test changes; no Task 5/v3 acceptance
  project/external integration changes.
- No unresolved Task 4 concerns.

---

## Fix Round 1 — response to independent review

### STATUS

COMPLETE

### RED evidence

After adding discriminating negative cases, before the fix:

```text
pytest tests/test_prompt_temporal_bindings.py -q
15 failed, 17 passed in 1.11s
```

The failures demonstrated raw `TypeError` paths for list-valued enums/IDs,
accepted empty/non-string scene, accepted source timecodes and internal
planning prose, and missing rejection coverage. Recovery matrix tests were
then added to prove the same validators run after a publication gap and that a
forced validation failure leaves no committed completion event.

### Fixed findings

1. Prompt and review validators now reject malformed ordinary JSON types with
   controlled validation reports. `scene` is an explicit non-empty string;
   panel IDs, beat kinds, review status/owner, suggestion stage, and nested
   IDs do not reach hash/set lookups before type validation.
2. `seedance_prompt` and `seedance_review` pending recovery now use the same
   normal-completion validation helpers. They re-read the pending formal output
   artifacts, verify their hashes, then rerun v3 source/review validation
   before recovery commits drafts.
3. Source-side `MM:SS-MM:SS` / half-second timecode ranges are rejected as
   `INTERNAL_TIMING_LEAKED`; compiler-generated outer headers are never passed
   back through source validation.
4. Source prose is rejected before compilation when it exposes information IDs,
   `temporal_plan`, result/phase/ratio planning terms, or unstable-setting
   labels such as `关键道具`, `本段状态`, `变化描述`, `入口状态`, and `出口状态`.
5. Added discriminating wrong-type, timecode, internal-prose, and prompt/review
   recovery success/failure/no-commit tests.

### Changed files

- `ai_manga_workflow/services/seedance_prompts.py`
- `ai_manga_workflow/services/stages.py`
- `tests/test_prompt_temporal_bindings.py`
- `tests/test_segments_storyboards_seedance.py`

### GREEN verification

```text
pytest tests/test_segments_storyboards_seedance.py::test_seedance_prompt_and_review_use_exact_local_prompt_artifacts tests/test_prompt_temporal_bindings.py -q
33 passed in 3.50s

pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q
103 passed in 75.14s (0:01:15)

python -m compileall -q ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py
exit 0
```

### Scope and concerns

- Still no Task 5 decision/revision/invalidation behavior, v3 acceptance
  project, external API, browser, TTS, or publishing work.
- No unresolved Task 4 concerns.
