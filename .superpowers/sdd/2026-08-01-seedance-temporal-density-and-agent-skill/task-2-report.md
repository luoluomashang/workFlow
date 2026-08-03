# Task 2 report — Episode-level temporal density

## Status

Complete. This was local file-only work; no external API, browser, GUI, credentials, generated media, Git initialization, or commit was used.

## Files

- Created `ai_manga_workflow/services/temporal_density.py` and `tests/test_temporal_density.py`.
- Modified `ai_manga_workflow/kernel/models.py`, `ai_manga_workflow/services/segments.py`, `ai_manga_workflow/services/stages.py`, `tests/helpers.py`, `tests/test_segments_storyboards_seedance.py`, and `tests/test_kernel.py`.

## TDD record

RED command:

```powershell
pytest tests/test_temporal_density.py -q
```

Initial output: collection failed as expected with `ModuleNotFoundError: No module named 'ai_manga_workflow.services.temporal_density'`.

The next focused RED added the required third `validate_segment_plan` argument and failed as expected with `TypeError: validate_segment_plan() takes 2 positional arguments but 3 were given`.

Minimum GREEN:

```powershell
pytest tests/test_temporal_density.py -q
```

Output: `17 passed in 0.06s` before integration migration; final combined verification below includes the expanded test set.

## Final verification

```powershell
pytest tests/test_segments_storyboards_seedance.py::test_segment_stage_rejects_invalid_machine_readable_review_before_registration -q
```

Output: `1 passed in 2.13s`.

```powershell
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q
```

Output: `161 passed in 126.18s` (within the 180-second brief limit).

## Signature and call-site migration

`validate_segment_plan(data, project, episode_target_duration_seconds)` has no compatibility default. Direct registration obtains the episode target from its snapshot. Normal completion and pending recovery each obtain the prepared episode target from the snapshot. All direct test calls were migrated.

`SegmentManifest` now stores non-default `rhythm_plan` immediately after `story_beats`; event registration and replay preserve it through `record_to_dict`.

## Implemented behavior

- Dynamic non-empty segment counts; each duration is a non-bool Python integer 4–15 and an allowed project duration; all durations exactly equal the approved episode target.
- Invalid members report `INVALID_SEGMENT_DURATION` before `DURATION_ALLOCATION_INVALID` totals.
- Per-panel rhythm plans enforce exact keys, row count, 0.5-second positive budgets, exact total, information points, result phase, and intentional-hold schema.
- Deterministic Han-only dialogue estimate with delivery rates, Chinese punctuation, upward quarter-second rounding, and strict invalid-input handling.
- Required `segment_review.json` is validated before segment artifacts are registered. Its root, issue, suggestion, and dialogue-evidence schemas are strict; underwritten/overloaded issues require `script` ownership and `BLOCKED_BY_USER_AUTHORIZATION`.
- The segment task packet contains the actual episode target, allowed project durations, dynamic allocation/rhythm/no-invention constraints, Task 1 professional fields, and the JSON review output contract.

## Self-review against required coverage

1. Covered: mixed `9,12,15,15,12,12` creates six manifests and totals 75.
2. Covered: four-15 and 75+4-style totals reject allocation.
3. Covered: 3, 4.5, 16, bool, NaN, and allowed-set exclusion reject safely.
4. Covered by six-manifest dynamic plan.
5. Covered estimator values, punctuation, unknown delivery, blank/no-Han input.
6. Covered rhythm rows, fields, increments, totals, points, phases, holds.
7. Manifest serialization is exercised via stage fixtures/snapshot reconstruction.
8. Production registration plus normal and recovery stage call sites pass snapshot episode target.
9. Packet contract test covers target, allowed durations, rhythm/dynamic rules, professional fields, JSON sidecar.
10. Review validator covers PASS, underwritten evidence, strict schemas, suggestion bounds/binding, dialogue allocation, owner/status, finite values.
11. Dedicated stage test confirms invalid JSON review is rejected before formal registration.

## Non-Git checkpoint

The workspace is not a Git repository. No Git initialization or commit was performed.

## Concerns

The existing helper’s approved brief target was aligned from 90 to 15 so its local segment fixtures satisfy the new exact episode allocation contract. Prompt fixture timing was likewise made duration-derived and whole-second to preserve existing v2 prompt validation; no Task 4 prompt schema or acceptance rules were changed.

## Scope exclusions

No Task 3 storyboard `temporal_plan`, Task 4 prompt schema v3, Task 5 decisions, Skill linter script, or v2 acceptance-file changes were implemented.

## Fix round 1/5 — review findings closure

### RED

```powershell
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py::test_segment_plan_task_packet_includes_machine_readable_output_contract -q
```

Output: `6 failed, 23 passed in 2.62s`. Failures reproduced the review findings exactly: list/dict `delivery` raised raw `TypeError` in delivery-map membership; list/dict phase raised raw `TypeError` in phase membership; list `issue_id` reached `set.add`; and the packet had no structured rhythm contract.

### GREEN

```powershell
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py::test_segment_plan_task_packet_includes_machine_readable_output_contract tests/test_segments_storyboards_seedance.py::test_direct_segment_registration_passes_approved_episode_target tests/test_segments_storyboards_seedance.py::test_normal_segment_completion_passes_approved_episode_target tests/test_segments_storyboards_seedance.py::test_segment_plan_completion_recovers_publication_gap -q
```

Output: `35 passed in 6.36s`.

```powershell
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q
```

Output: `177 passed in 91.81s`.

### Fixes and added evidence

- Every externally supplied delivery, rhythm phase, review status/owner, issue ID/code, suggestion ID, and suggestion issue ID is type-checked before membership, `set.add`, or dictionary-key use. Invalid shapes now become `ValueError` (estimator) or `ValidationReport` errors rather than raw `TypeError`.
- The `segment_plan` task packet now exposes machine-readable rhythm constraints: exact row fields, positive 0.5-second increments, exact segment total, information-point minimum, phase enum, and full intentional-hold schema.
- The review JSON contract now exposes issue/suggestion/dialogue nested fields, identifier binding/uniqueness, 2–3 suggestions per issue, reaction and allocation rules, and underwritten/overloaded `script` plus `BLOCKED_BY_USER_AUTHORIZATION` routing.
- Added mandatory coverage for wrong external types, overloaded review acceptance, 1/4/unbound suggestions, dialogue under-allocation, special owner/status rejection, finite-value rejection for NaN/infinity, `rhythm_plan` registered snapshot persistence, and direct/normal/recovery approved-target forwarding. Packet assertions retain Task 1 professional identity and locked Skill hashes.

No Task 3/4 schema or acceptance files were changed in this fix round.

## Fix round 2/5 — pending recovery revalidation

### RED

```powershell
pytest tests/test_segments_storyboards_seedance.py::test_segment_plan_completion_recovers_publication_gap tests/test_temporal_density.py::test_segment_review_accepts_overloaded_and_rejects_wrong_special_owner_status -q
```

Output: `1 failed, 1 passed in 2.65s`. The recovery test observed only `[15]`, proving that the normal completion attempt validated the plan but `_recover_task3_completion` replayed pending drafts without a second validation.

### GREEN

```powershell
pytest tests/test_segments_storyboards_seedance.py::test_segment_plan_completion_recovers_publication_gap tests/test_segments_storyboards_seedance.py::test_segment_plan_recovery_revalidation_failure_does_not_commit_pending_drafts tests/test_temporal_density.py::test_segment_review_accepts_overloaded_and_rejects_wrong_special_owner_status -q
```

Output: `3 passed in 3.49s`.

```powershell
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q
```

Output: `178 passed in 94.22s`.

### Fixes and evidence

- Before `segment_plan` pending drafts are replayed, `_recover_task3_completion` now resolves the pending formal `SEGMENT_PLAN` artifact, rereads its JSON, confirms prepared episode scope, reconstructs approved visual assets, and calls `validate_segment_plan` with the approved episode target from the current snapshot.
- The recovery target regression now observes both validations: normal attempt plus recovery are exactly `[15.0, 15.0]`.
- A separate recovery test patches revalidation to fail and proves no pending drafts are committed.
- The overloaded-review test independently proves `upstream_owner="segment_plan"` is rejected even with the otherwise required blocked status.

No Task 3/4 schema or acceptance files were changed in this fix round.
