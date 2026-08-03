# Task 3 Brief — Dynamic Storyboard Temporal Plans and Density Linter

## Outcome

Make every formal storyboard panel carry a segment-relative, gapless 0.5-second `temporal_plan` of approved visible information points; reject early results, uncovered/overlapping timing, repetitive-motion risk, invalid audiovisual causality, and tail dead zones before prompt generation. Add machine-readable storyboard review evidence and a thin CLI that calls the same production validator.

## Required reading

Read completely before edits:

1. `E:\codex\workFlow\agent.md`
2. `C:\Users\qwert147\.codex\plugins\cache\openai-curated-remote\superpowers\6.2.0\skills\test-driven-development\SKILL.md`
3. `E:\codex\workFlow\skills\seedance-motion-directing\SKILL.md`
4. Skill files routed for `storyboard` and `seedance_review`, plus `source-attribution.md`, `examples/early-completion.md`, `examples/repetitive-motion.md`, and `examples/intentional-hold.md`.

Do not read the whole implementation plan. This brief is Task 3's source of truth.

## Global constraints

- Non-Git workspace; do not initialize Git or claim a commit.
- TDD: focused RED, minimum GREEN, focused regression. Use `apply_patch`.
- Local-only workbench; no external API/browser/GUI/media generation.
- Preserve Task 1 professional packet hashes and Task 2 dynamic segmentation/review behavior.
- Internal timing uses 0.5-second increments. Final prompt behavior remains Task 4 and must not be implemented now.
- Panel counts remain `1,2,3,4,6,9`; panel/story-beat identity and approved visual hashes remain enforced.
- Information is a visible state change. Pure ambience, camera movement, or adjectives cannot fill a gap. Repeated movement counts once until distance/direction/obstacle/posture/relationship/object state changes.
- Story-changing repairs remain suggestions only; do not auto-apply.
- Do not modify v2 acceptance files or Task 4 prompt schema.
- Do not delegate another subagent.

## Files

Create:

- `skills/seedance-motion-directing/scripts/lint_temporal_plan.py`
- `tests/test_storyboard_temporal_plans.py`

Modify:

- `ai_manga_workflow/services/temporal_density.py`
- `ai_manga_workflow/services/storyboards.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/professional_skills.py` so storyboard/review bundles snapshot the new linter script where routed
- `tests/helpers.py`
- `tests/test_segments_storyboards_seedance.py`
- `tests/test_professional_skill_packets.py` only for the new routed Skill snapshot expectation
- Existing tests that construct formal storyboard JSON; migrate to the new schema, no compatibility branch.

## Public interfaces

Add to `temporal_density.py`:

```python
@dataclass(frozen=True, slots=True)
class TemporalPlanMetrics:
    estimated_result_position: float
    longest_no_progress_seconds: float
    last_effective_change_before_end: float
    repeated_motion_risk: bool
    audio_visual_causality: str

def is_half_second(value: Any) -> bool: ...

def tail_limit(duration_seconds: float) -> float: ...

def validate_storyboard_temporal_plan(
    panels: list[dict[str, Any]],
    segment: SegmentManifest,
) -> tuple[ValidationIssue, ...]: ...

def measure_temporal_plan(
    panels: list[dict[str, Any]],
    duration_seconds: float,
) -> TemporalPlanMetrics: ...

def validate_storyboard_review(review: Any) -> ValidationReport: ...
```

`is_half_second` accepts finite non-bool numeric values whose doubled value is integral. `tail_limit(duration)` returns `max(1.0, duration * 0.15)`.

## Formal storyboard schema

Add `temporal_plan` to exact `PANEL_FIELDS`. Each panel still binds one ordered story beat and one `panel_NNN.png`.

Each panel `temporal_plan` has exactly:

- `start_seconds`
- `end_seconds`
- `information_points`
- `result_information_point_id`
- `intentional_hold`

Each information point has exactly:

- `information_point_id`
- `phase`
- `start_seconds`
- `end_seconds`
- `visible_change`
- `causal_link`
- `audio_visual_link`

Allowed `phase`: `setup`, `development`, `obstacle`, `result`, `exit`.

Each optional `intentional_hold` has exactly:

- `start_seconds`
- `end_seconds`
- `purpose`
- `before_state`
- `after_state`

## Deterministic temporal rules

- Panel temporal ranges are segment-relative, start at 0.0, are consecutive without gaps/overlap, use 0.5-second points, match corresponding `segment.rhythm_plan[i].duration_seconds`, and end at segment duration.
- Information-point and optional hold intervals together cover their panel exactly, without gaps/overlap. Every start/end is a half-second point and lies within the panel.
- Information point IDs are non-empty strings and globally unique within the segment.
- Each panel has at least the corresponding `required_information_points` count.
- Every point has non-empty visible change, causal link, and audiovisual link. Wrong types return issues, never raw exceptions.
- `result_information_point_id` is a point in the same panel.
- Evaluate `result_target_phase` within that panel, not over the whole segment: `(result.end - panel.start) / (panel.end - panel.start)` must be in Task 2's range.
- A final effective change farther than `tail_limit(segment_duration)` from segment end yields `TAIL_DEAD_ZONE`, unless a valid intentional hold reaches segment end.
- Valid hold duration is 0.5–2.5 seconds; purpose/before/after are non-empty and before differs from after.
- A deterministic `REPEATED_MOTION_RISK` heuristic fires when one information point lasts more than 4.0 seconds and its visible change contains one of `持续`, `一直`, `反复`. This is a conservative project heuristic, not an official model parameter.
- Empty cause/audio fields yield `AUDIO_VISUAL_CAUSALITY_INVALID`.
- Stable issue codes: `TEMPORAL_PLAN_INVALID`, `EARLY_RESULT`, `TAIL_DEAD_ZONE`, `REPEATED_MOTION_RISK`, `AUDIO_VISUAL_CAUSALITY_INVALID`.
- `validate_storyboard` converts the first temporal issue into `CommandFailure` and continues enforcing existing identity/path/asset rules.
- Do not add a deterministic semantic classifier that invents hidden facts. The professional review covers cases not provable from structure/explicit text.

## Metrics

For already valid plans:

- `estimated_result_position`: latest declared panel-result point end divided by segment duration.
- `longest_no_progress_seconds`: maximum uncovered interval; valid gapless plans normally report `0.0`. For an explicit repeated-motion-risk point, include its duration as the no-progress risk window.
- `last_effective_change_before_end`: segment duration minus the latest information-point end.
- `repeated_motion_risk`: same deterministic heuristic as validation.
- `audio_visual_causality`: `PASS` if every point has a non-empty visible causal/audio link, otherwise `FAIL`.

Invalid/empty input must raise a clear `ValueError`, not raw `IndexError`, `KeyError`, or `TypeError`.

## Storyboard review JSON

Keep existing `storyboard_review.md`; add required `storyboard_review.json` for the `storyboard_review` stage. Use the same exact evidence/issue/suggestion shapes as Task 2 segment review, but:

- root does not need dialogue estimates;
- `upstream_owner` is `segment_plan` or `storyboard`;
- status is `PASS`, `REVISE`, or `BLOCKED_BY_USER_AUTHORIZATION`;
- PASS has empty issues/suggestions;
- non-PASS has at least one issue and exactly 2–3 suggestions per issue;
- every suggestion states insertion stage, visible change, resolved gap seconds, estimated time cost, continuity impact, and story impact;
- story-changing suggestions use `BLOCKED_BY_USER_AUTHORIZATION` and remain unapplied.

Validate the JSON before storyboard review artifact registration in normal completion and pending recovery. Map `.md` and `.json` to the existing storyboard-review artifact type; do not add a state system.

Update `STORYBOARD_OUTPUT_CONTRACT` with the exact nested temporal schema and deterministic rules. Update `STORYBOARD_REVIEW_OUTPUT_CONTRACT` with the JSON sidecar contract. The packet must state the PNG is a representative formal frame and `temporal_plan` is its approved dynamic process; neither is a candidate variant.

## CLI linter

`skills/seedance-motion-directing/scripts/lint_temporal_plan.py` is a thin wrapper over production validation:

- Positional args: `storyboard_json`, `segment_json`.
- Read UTF-8 JSON.
- Build `SegmentManifest` using only `SegmentManifest.__dataclass_fields__` keys so snapshot records with extra asset metadata do not crash.
- Call `validate_storyboard_temporal_plan(storyboard["panels"], segment)`; do not duplicate timing rules.
- Print one JSON object with `ok` and serialized `issues`.
- Exit `0` valid, `1` validation issues, `2` unreadable/invalid JSON or invalid segment construction.
- The script must locate/import the repository package reliably when run directly from the Skill directory on Windows.
- Add the script to relevant Skill snapshot routes and validate the Skill folder again.

## Required TDD coverage

1. Gapless half-second valid plan passes.
2. Original-s01-shaped plan with result at 5 and ten seconds of unchanged `持续向前跑` yields `EARLY_RESULT`, `REPEATED_MOTION_RISK`, and `TAIL_DEAD_ZONE` where configured.
3. Gaps, overlaps, non-half seconds, panel range mismatch, segment-end mismatch, duplicate/missing IDs, too few information points, invalid phase, and wrong external types yield controlled issues.
4. Result phase is calculated within its panel range.
5. Tail threshold uses `max(1, 15%)`; valid final hold exempts tail only when it reaches the end and satisfies purpose/state rules.
6. Pure empty/invalid cause/audio yields causality issue; valid visible linkage passes.
7. Repeated motion heuristic fires only under its explicit duration/text rule; distance/direction/object-state progression represented as separate points passes.
8. `measure_temporal_plan` exact fields and controlled errors.
9. Formal `validate_storyboard` requires and validates temporal plan while preserving visual hash/path/sequence behavior.
10. Storyboard packet publishes full nested schema, Task 1 Skill fields and linter snapshot hash.
11. Review validator covers PASS, non-PASS 2–3 suggestions, 1/4/unbound suggestions, wrong owner/status, NaN/inf/wrong types.
12. Normal and pending review completion reject invalid JSON before artifact registration/replay.
13. CLI valid=0, issues=1, unreadable=2, JSON output shape, and no duplicate rules.

Run at minimum:

```powershell
pytest tests/test_storyboard_temporal_plans.py -q
pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
```

If combined exceeds 180 seconds, record timeout and run modules separately.

## Report

Write `E:\codex\workFlow\.superpowers\sdd\2026-08-01-seedance-temporal-density-and-agent-skill\task-3-report.md` with status, files, RED/GREEN exact outputs, CLI checks, Skill validation, normal/recovery evidence, self-review items 1–13, non-Git checkpoint, concerns, and scope exclusions. Return only status, path, one-line tests, concerns.
