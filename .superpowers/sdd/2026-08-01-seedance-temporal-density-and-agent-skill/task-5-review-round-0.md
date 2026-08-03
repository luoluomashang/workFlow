# Task 5 Initial Review

## Verdict

**Needs fixes**

- Critical: 1
- Important: 5
- Minor: 0
- Scope expansion: none

## Critical

1. **Decision authorization can be bypassed by natural reason wording.**
   - `_revision_needs_decision` relies on keywords such as `suggestion/custom/建议/自定义`.
   - A custom micro-action such as `让帽子擦过水洼后改变方向` can enter redraw without a DECISION.
   - Replace semantic keyword guessing with an explicit, non-bypassable API/packet contract. Review-derived suggestion/custom content must require and exactly bind the decision; generic redraw must remain mechanically unable to introduce an unapproved story change.

## Important

1. **Segment scope leaked into ordinary discussion/brief services.**
   - Shared `_scope` now accepts segment for `record_discussion` and `create_brief` as well as `record_decision`.
   - Only decision recording may be segment-aware; ordinary discussion/brief behavior must remain unchanged.

2. **Review and selected content are not locked into the revision packet.**
   - A suggestion decision stores only `suggestion_id`; the agent cannot see the selected review suggestion body.
   - Lock the exact review artifact ID/path/hash as input; include the canonical selected suggestion content or exact custom content in packet/run. Do not trust unrelated caller `reason`; bind or derive the effective revision instruction deterministically.

3. **Review currentness is not revalidated at completion.**
   - If the review becomes stale/superseded/rejected after prepare, the run can still complete.
   - Make the decision depend on the review or revalidate both artifacts/current status at completion; prove no completion/invalidation event on failure.

4. **Real storyboard redraw drops SEGMENT_PLAN dependency.**
   - Normal storyboard writer depends on panel plus segment plan; redraw output records only panels.
   - Preserve the current segment-plan artifact ID/hash in real redraw dependencies so a later segment revision stales the redrawn storyboard and downstream artifacts. Test the real writer, not a synthetic ideal graph.

5. **Repeated-motion semantics depend on three surface words.**
   - Equivalent unchanged movement without `持续/一直/反复` suppresses repetition and tail issues.
   - Implement the approved semantic rule deterministically from structured information-point state/progress evidence rather than wording: repeated movement counts once until distance, direction, obstacle, posture, relationship, or object state changes. Add paraphrase-invariant tests.

## Workflow blocker ruling

The plan order is defective: safe `visual-reference-import` is available only after the new PROJECT_GATE, while Task 5 Step 7 asks for import before stopping at that gate. Do not broaden the import phase guard or copy state manually.

Smallest corrected sequence after code review is clean:

1. Create/bind v3 project and episode brief evidence.
2. Request and receive the new v3 PROJECT_GATE.
3. Complete writer stage to reach SCRIPT_REVIEW.
4. Import the three user-owned sources through existing commands for new v3 artifact IDs/hashes.
5. Continue later gates normally.

Current v3 remains at BRIEF_DRAFT with two events, zero artifacts/approvals. This workflow correction requires user-facing gate sequencing and must not be hidden in code changes.
