# Task 3 report — Dynamic Storyboard Temporal Plans and Density Linter

## Status

COMPLETE. The local workbench now requires a gapless half-second dynamic temporal plan for every formal storyboard panel, validates density/cause-and-effect risks before prompt work, emits and validates a machine-readable storyboard review sidecar, and supplies a thin local CLI linter.

## Changed files

- `ai_manga_workflow/services/temporal_density.py`
- `ai_manga_workflow/services/storyboards.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/professional_skills.py`
- `ai_manga_workflow/services/seedance.py` (accepts the required paired `.md`/`.json` storyboard-review artifacts under the existing `STORYBOARD_REVIEW` type)
- `skills/seedance-motion-directing/scripts/lint_temporal_plan.py`
- `tests/helpers.py`
- `tests/test_storyboard_temporal_plans.py`
- `tests/test_segments_storyboards_seedance.py`

## RED / GREEN evidence

Initial RED:

```text
pytest tests/test_storyboard_temporal_plans.py -q
ImportError: cannot import name 'measure_temporal_plan'
```

Initial temporal GREEN:

```text
pytest tests/test_storyboard_temporal_plans.py -q
6 passed in 0.14s
```

Pending recovery RED (the newly added requirement-12 regression): recovery incorrectly proceeded until the transaction source-hash check, rather than validating the changed sidecar first.

```text
pytest tests/test_segments_storyboards_seedance.py::test_storyboard_review_recovery_rejects_invalid_json_before_registration -q
FAILED ... expected 'formal storyboard review is invalid'; got 'CONFLICT', 'staged source changed after transaction intent'
```

GREEN after moving review-sidecar parsing/validation ahead of pending replay:

```text
pytest tests/test_storyboard_temporal_plans.py tests/test_segments_storyboards_seedance.py::test_storyboard_review_recovery_rejects_invalid_json_before_registration tests/test_segments_storyboards_seedance.py::test_storyboard_review_normal_completion_rejects_invalid_json -q
8 passed in 4.36s
```

## Final verification

```text
pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
111 passed in 87.78s (0:01:27)
```

The combined command completed below the 180-second threshold.

`python -m compileall -q ai_manga_workflow skills/seedance-motion-directing/scripts/lint_temporal_plan.py` passed. The local Skill folder check confirmed `SKILL.md`, routed storyboard/review references, and `scripts/lint_temporal_plan.py` exist. Packet tests confirm the script is hash-snapshotted for both `storyboard` and `seedance_review` routes.

CLI checks are covered by `test_linter_is_thin_production_wrapper`: valid plan returns `0` with `{ "ok": true }`; validation issues return `1` with serialized issues; unreadable JSON returns `2` with one JSON object.

## Requirement self-review

1. Gapless valid half-second plan: covered and passing.
2. Early/repetitive/tail risk codes: covered and passing.
3. Timing/schema/ID/phase/count external-type errors: controlled issues, no raw exceptions.
4. Result-phase position is computed relative to the individual panel: covered.
5. Tail threshold is `max(1.0, duration * 0.15)`; valid terminal holds exempt only when structurally valid.
6. Empty causal/audiovisual links emit `AUDIO_VISUAL_CAUSALITY_INVALID`.
7. The explicit `持续`/`一直`/`反复` plus >4-second heuristic is deterministic and isolated.
8. Metrics expose all requested fields and raise clear `ValueError` for invalid input.
9. Formal storyboard validation runs temporal validation after existing identity/path/visual checks.
10. Storyboard contract carries the full nested temporal shape; Skill packets snapshot the linter.
11. Storyboard review validation covers PASS/non-PASS, owners/statuses, exact suggestion binding/counts and finite values.
12. Normal completion and pending recovery both reject invalid `storyboard_review.json` before registration/replay; dedicated tests pass.
13. CLI delegates to production validation and covers exit codes 0/1/2.

## Non-Git checkpoint

`git status --short` reports `fatal: not a git repository`; no repository was initialized and no commit is claimed.

## Scope exclusions and concerns

- No Task 4 prompt-schema or Task 5 decision behavior was changed.
- No external API, browser, GUI, generation, media, or publishing integration was introduced.
- The repeated-motion rule is deliberately the brief's conservative text/duration heuristic; semantic story repairs remain professional-review suggestions and are not auto-applied.

## Fix round 1 — review findings

### RED

```text
pytest tests/test_storyboard_temporal_plans.py -q
3 failed, 10 passed
```

The failures reproduced each reviewed root cause: `phase=[]` raised an unhashable-list `TypeError`; `measure_temporal_plan` accepted missing fields, invalid intervals, and unbound result IDs; and the public storyboard/review contracts omitted required machine-readable invariants.

### GREEN

```text
pytest tests/test_storyboard_temporal_plans.py -q
13 passed in 0.52s

pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
118 passed in 88.38s (0:01:28)
```

The combined regression remained below the 180-second limit. `compileall` and the local Skill-folder check passed.

Fixes and coverage:

1. The temporal validator now safely handles malformed phases, timestamps, rhythm rows, and rhythm containers as `TEMPORAL_PLAN_INVALID`; the CLI returns one JSON object without stderr/traceback for malformed temporal input, and keeps 0/1/2 behavior including invalid segment construction.
2. `measure_temporal_plan` now verifies exact temporal and information-point fields, positive consecutive in-range intervals, full coverage, valid holds, globally unique IDs, and same-panel result references before calculating bounded metrics; invalid input raises `ValueError`.
3. Storyboard/review contracts now explicitly publish ID uniqueness, required point counts, hold/repeated-motion rules, representative-frame versus approved dynamic-process semantics, review uniqueness/binding/finite/pass/non-pass invariants, story-change blocking, and the markdown `BLOCKED_BY_USER_AUTHORIZATION` decision.
4. Added matrices for gap, overlap, non-half-second values, panel-duration and segment-end mismatches, hold and tail boundaries, repeated-motion negative boundaries, review 1/4/unbound/owner/status/non-finite values, malformed containers, and invalid CLI segment input.

## Fix round 2 — remaining type-contract closure

### RED

```text
pytest tests/test_storyboard_temporal_plans.py -q
4 failed, 13 passed
```

The new matrix reproduced: raw `TypeError` for `result_target_phase=[]`; raw `TypeError` in metrics for `result_information_point_id=[]`; formal integration expectation mismatch for a missing required panel field; and CLI stdout absent after the malformed rhythm phase crash.

### GREEN

```text
pytest tests/test_storyboard_temporal_plans.py -q
17 passed in 0.61s

pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
122 passed in 87.35s (0:01:27)
```

The combined regression completed below 180 seconds. `python -m compileall -q ai_manga_workflow skills/seedance-motion-directing/scripts/lint_temporal_plan.py` and the Skill-folder validation both passed.

Changes were limited to `ai_manga_workflow/services/temporal_density.py` and `tests/test_storyboard_temporal_plans.py`:

- Result target phase is checked as a string in the allowed phase map before lookup; malformed values produce `TEMPORAL_PLAN_INVALID`.
- Metrics require a non-empty string result ID before lookup and raise a clear `ValueError` for malformed/missing IDs.
- Added reviewed minimum coverage for malformed rhythm phase, malformed metric result ID, empty IDs, point count, overlong holds, short-segment tail threshold, non-repeated changed movement, review numeric/status invalid values, formal missing/invalid temporal-plan integration, and controlled CLI malformed-rhythm output.

No Task 4/5 behavior or external integration was changed. Concerns: none.

## Fix round 3 — discriminating boundary tests

No production code was retained or changed in this round. Only
`tests/test_storyboard_temporal_plans.py` was extended.

### Mutation-style RED

The three new tests were made discriminating by temporarily changing the
production-only rules, then restoring the exact original source via
`apply_patch` before the final suite:

```text
pytest ...::test_three_second_terminal_hold_is_rejected_without_gap_or_overlap_masking ...::test_four_second_tail_lower_bound_accepts_one_second_and_rejects_one_point_five ...::test_review_numeric_fields_reject_list_and_string_types_without_exceptions -q
2 failed, 1 passed
```

The temporary mutations were: allow a 3.0-second hold instead of 2.5, and
lower the tail floor from 1.0 to 0.5. The tests failed exactly because the
3-second terminal hold became valid and a 1-second tail became a dead zone.
Both source mutations were immediately restored. The review numeric list/string
test remained green without any production change.

### GREEN

```text
pytest tests/test_storyboard_temporal_plans.py -q
20 passed in 0.61s

pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
125 passed in 87.44s (0:01:27)
```

`compileall` and the Skill-folder validation passed. New coverage proves:

- an exact-coverage 7–10 second, 3-second terminal hold is rejected for the
  duration limit rather than gap/overlap masking it;
- for a 4-second segment, an exact 1.0-second tail does not emit
  `TAIL_DEAD_ZONE`, while a 1.5-second tail does;
- review `resolved_gap_seconds=[]` and
  `estimated_time_cost_seconds="bad"` return controlled invalid reports.

Concerns: none.
