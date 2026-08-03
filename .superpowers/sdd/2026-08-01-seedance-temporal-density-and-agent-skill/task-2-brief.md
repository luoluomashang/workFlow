# Task 2 Brief — Episode-Level Dynamic Segment and Rhythm Planning

## Outcome

Replace mechanical fixed-duration segmentation with a schema-breaking, episode-level validator: dynamic segment count, integer durations selected from the project set and limited to 4–15 seconds, exact sum to the approved episode target, and one explicit `rhythm_plan` budget per story beat/panel. Add a deterministic dialogue estimator and a machine-readable segment review sidecar that can block underwritten or overloaded scripts without auto-applying suggestions.

## Required reading

Read completely before editing:

1. `E:\codex\workFlow\agent.md`
2. `C:\Users\qwert147\.codex\plugins\cache\openai-curated-remote\superpowers\6.2.0\skills\test-driven-development\SKILL.md`
3. `E:\codex\workFlow\skills\seedance-motion-directing\SKILL.md`
4. The Skill references routed for `segment_plan`.

Do not read the full implementation plan. This brief is the Task 2 source of truth.

## Global constraints

- Work in `E:\codex\workFlow`; it is not a Git repository. Do not initialize Git or claim commits.
- TDD is mandatory: record focused RED before production code, then minimum GREEN and focused regressions.
- Use `apply_patch`; preserve Task 1 behavior and unrelated user files.
- Local-only workbench; no external generation/editing/TTS/publishing/browser/GUI/API integration.
- No old-schema compatibility/default argument that lets callers omit the approved episode duration.
- No fixed segment count and no automatic story invention.
- Project `seedance_allowed_durations_seconds` is authoritative; global segment maximum remains 15 seconds.
- Panel counts remain exactly `1, 2, 3, 4, 6, 9`; `len(story_beats) == panel_count`.
- Do not implement Task 3 storyboard `temporal_plan`, Task 4 prompt schema v3, Task 5 decisions, or modify v2 acceptance files.
- Do not delegate another subagent.

## Files

Create:

- `ai_manga_workflow/services/temporal_density.py`
- `tests/test_temporal_density.py`

Modify:

- `ai_manga_workflow/kernel/models.py`
- `ai_manga_workflow/services/segments.py`
- `ai_manga_workflow/services/stages.py`
- `tests/helpers.py`
- `tests/test_segments_storyboards_seedance.py`
- Any existing test that directly constructs `SegmentManifest` or calls `validate_segment_plan`; update it to the new schema/signature rather than adding compatibility.

Do not create the Skill linter script yet.

## Public interfaces

Create exactly:

```python
DELIVERY_CHARS_PER_SECOND = {
    "neutral": 4.0,
    "slow": 3.0,
    "fast": 5.0,
}

RESULT_PHASE_RANGES = {
    "middle": (0.40, 0.65),
    "late": (0.60, 0.85),
    "end": (0.80, 1.00),
}

def estimate_dialogue_seconds(text: str, delivery: str) -> float: ...

def validate_rhythm_plan(
    rhythm_plan: Any,
    duration_seconds: float,
    panel_count: int,
    path: str,
) -> tuple[ValidationIssue, ...]: ...

def validate_episode_duration_allocation(
    segments: list[dict[str, Any]],
    episode_target_duration_seconds: float,
    allowed_durations: set[float],
) -> tuple[ValidationIssue, ...]: ...

def validate_segment_review(review: Any) -> ValidationReport: ...
```

Change the existing public interface exactly to:

```python
def validate_segment_plan(
    data: dict,
    project: dict,
    episode_target_duration_seconds: float,
) -> tuple[SegmentManifest, ...]: ...
```

The third argument is required. Update every call site in direct registration, normal stage completion, pending recovery, tests, and helpers.

Add immediately after `SegmentManifest.story_beats`:

```python
rhythm_plan: tuple[dict[str, Any], ...]
```

Do not give it a default.

## Deterministic rules

### Episode allocation

- `segments` is non-empty and ordered as before; segment count is otherwise dynamic.
- Every `target_duration_seconds` must be a Python `int` (not bool), 4 through 15 inclusive, and its float representation must belong to the project's allowed duration set.
- Sum of all segment target durations must equal `episode_target_duration_seconds` exactly.
- Allocation failures use `INVALID_SEGMENT_DURATION` for an invalid member and `DURATION_ALLOCATION_INVALID` for an incorrect episode total.
- Validate invalid members before total mismatch so callers receive the specific member error first.
- Keep current asset, continuity, unique ID/order, panel-count, and story-beat validations.

### Dialogue estimate

- Count only Chinese Han characters as spoken characters.
- Rate is 4 chars/s neutral, 3 slow, 5 fast.
- Chinese comma adds 0.25 seconds; Chinese period/question/exclamation each add 0.5 seconds.
- Round the total upward to the next 0.25 seconds.
- Reject unknown delivery, non-string/blank text, or text without a Han character with a clear `ValueError`.
- Expected values: `等等！` → neutral `1.0`, slow `1.25`, fast `1.0`.
- The speech estimator excludes visible reaction time. Review evidence must add `visible_reaction_seconds` from 0.3 through 1.0 and require allocation at least speech + reaction.

### `rhythm_plan`

Every segment row adds `rhythm_plan`. It must be a list with exactly `panel_count` rows and exact fields:

- `duration_seconds`
- `narrative_function`
- `required_information_points`
- `result_target_phase`
- `intentional_hold`

Rules:

- Each row duration is positive and on a 0.5-second increment.
- Rhythm row durations sum exactly to the segment target duration.
- `narrative_function` is a non-empty internal planning string and must not be presented as final prompt `shot_function`.
- `required_information_points` is an integer at least 1.
- `result_target_phase` is exactly `middle`, `late`, or `end`.
- `intentional_hold` is either null or an object containing exactly `purpose`, `duration_seconds`, `before_state`, and `after_state`; duration is a 0.5-second increment from 0.5 through 2.5, all strings are non-empty, and before/after states differ.
- `validate_rhythm_plan` returns all deterministic issues with precise paths. `validate_segment_plan` raises the first issue as `CommandFailure(issue.code, issue.message, {"path": issue.path})`.

## Episode target call sites

- `register_segment_plan` passes `snapshot["episodes"][episode_id]["target_duration_seconds"]`.
- Both normal and recovery branches in `stages.py` pass the target of the prepared episode scope.
- The `segment_plan` task packet includes top-level `episode_target_duration_seconds` copied from the episode snapshot.
- Its output contract publishes actual `allowed_durations_seconds`, the exact episode target, dynamic count guidance, integer 4–15 rule, episode total rule, `rhythm_plan` fields, and no automatic event invention.

## Machine-readable segment review

Keep `segment_review.md` for readable evidence and add required `segment_review.json`.

Root fields are exactly:

- `status`
- `estimated_result_position`
- `longest_no_progress_seconds`
- `last_effective_change_before_end`
- `repeated_motion_risk`
- `audio_visual_causality`
- `upstream_owner`
- `issues`
- `suggestions`
- `dialogue_estimates`

Rules:

- Status is `PASS`, `REVISE`, or `BLOCKED_BY_USER_AUTHORIZATION`.
- `upstream_owner` is `script` or `segment_plan`.
- Evidence numbers are finite, non-negative where expressed in seconds; result position is between 0 and 1; repeated risk is bool; audiovisual causality is a non-empty string.
- Every issue has exactly `issue_id`, `code`, `evidence`; IDs are unique.
- Every suggestion has exactly `suggestion_id`, `issue_id`, `insertion_stage`, `visible_change`, `resolved_gap_seconds`, `estimated_time_cost_seconds`, `continuity_impact`, `story_impact`; IDs are unique and issue ID exists.
- For non-PASS, each issue has 2 or 3 suggestions. For PASS, `issues` and `suggestions` are empty.
- Each dialogue estimate has exactly `text`, `delivery`, `estimated_speech_seconds`, `visible_reaction_seconds`, `allocated_seconds`; the estimator result must equal the recorded speech value, reaction is 0.3–1.0, allocation is at least their sum.
- `EPISODE_UNDERWRITTEN` or `EPISODE_OVERLOADED` requires owner `script` and status `BLOCKED_BY_USER_AUTHORIZATION`; it supplies 2–3 expansion/reallocation or cut/merge/reallocation candidates. Candidates are evidence only and never alter `segments.json`.
- Other non-PASS issues may route to `segment_plan`.
- Validate `segment_review.json` during stage completion before registering formal outputs. Map it to a segment-review artifact consistent with the existing event store; do not create a second state system.

## Required TDD coverage

Write focused tests proving:

1. Mixed `[9, 12, 15, 15, 12, 12]` creates six manifests and sums to a 75-second episode.
2. Four 15-second segments and `75 + 4`-style totals fail with `DURATION_ALLOCATION_INVALID`.
3. `3`, `4.5`, `16`, bool, NaN, and allowed-set exclusions fail with `INVALID_SEGMENT_DURATION` without a TypeError.
4. Dynamic count is not fixed at five.
5. Dialogue estimator exact values, punctuation, unknown delivery, and empty/no-Han input.
6. Rhythm row count, exact keys, 0.5 increments, exact sum, information-point count, phase values, and hold validation.
7. `SegmentManifest` persists `rhythm_plan` through event registration and snapshot replay.
8. All three production call sites pass the approved episode target.
9. Task packet publishes episode target, allowed durations, rhythm contract, dynamic-count guidance, professional Skill fields from Task 1, and the added review JSON output.
10. Review validator accepts PASS and valid underwritten/overloaded evidence; rejects missing/extra fields, 1 or 4 suggestions, unbound suggestions, invalid dialogue reaction/allocation, wrong owner/status, and non-finite values.
11. Stage completion refuses an invalid segment review sidecar before formal artifact registration.

Use helpers that generate valid plans from a duration list; distribute each segment duration across its panel rhythm rows in 0.5-second increments.

Run at minimum:

```powershell
pytest tests/test_temporal_density.py -q
pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q
```

If the second command exceeds 180 seconds, record timeout honestly and run the directly affected named test modules separately. Do not claim the full suite.

## Report

Write full report to:

`E:\codex\workFlow\.superpowers\sdd\2026-08-01-seedance-temporal-density-and-agent-skill\task-2-report.md`

Include status, files, RED command/output, GREEN commands/exact counts, signature/call-site migration, review-sidecar behavior, self-review against items 1–11, non-Git checkpoint, concerns, and scope exclusions. Return only status, report path, one-line test summary, and concerns.
