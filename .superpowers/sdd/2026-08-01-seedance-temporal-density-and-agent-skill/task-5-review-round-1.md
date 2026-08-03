# Task 5 Fix Round 1 Review

## Verdict

**Needs fixes**

- Critical: 1 remaining category
- Important: 0
- Minor: 0
- Scope expansion: none

## Addressed

- Segment scope is exclusive to decision recording.
- Review plus canonical selected suggestion/custom content are locked into packet/run.
- Completion and pending recovery revalidate current review/decision uniqueness.
- Real redrawn storyboard preserves the approved SEGMENT_PLAN dependency.
- Repeated movement uses exact structured `progress_state`, not wording.

## Remaining Critical

The explicit revision authorization is substantially fixed, but the formal storyboard schema and full generic identity check still permit a root-level story-smuggling bypass:

1. `validate_storyboard` must enforce the exact allowed root-key set and exact panel-key set. Unknown root or panel fields must fail for generic, suggestion, and custom revisions.
2. Generic full redraw must compare the complete old/new storyboard semantic document, excluding only explicitly enumerated runtime/render fields that a pixel redraw is allowed to change. Comparing only `panels` is insufficient.
3. Add discriminating tests for:
   - generic full redraw with unknown root field;
   - suggestion/custom output with unknown root and panel fields;
   - known root semantic field change in generic full redraw;
   - allowed image path/hash changes remain valid;
   - normal storyboard completion and pending recovery reject unknown keys consistently.

Do not weaken the explicit decision/review/currentness or progress-state fixes. The PROJECT_GATE/import ordering defect remains a separate plan defect and is not part of this code round.
