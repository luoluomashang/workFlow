# Task 4 Fix Round 1 Review

## Verdict

**Needs fixes**

- Critical: 0
- Important remaining: 3 categories
- Scope expansion: none

## Finding status

1. **NOT ADDRESSED — wrong-type safety**
   - Suggestion `issue_id=[]` reaches set membership before type validation and raises raw `TypeError`.
   - Add a controlled-report regression for malformed suggestion issue IDs.

2. **ADDRESSED — pending recovery**
   - Prompt and review normal/recovery paths now share validators, verify formal pending hashes, fail before commit, and have recovery success/failure coverage.

3. **ADDRESSED — source timecode range**
   - Integer and half-second source ranges are rejected; compiler-owned outer headers are unaffected.

4. **NOT ADDRESSED — internal/planning and unstable-role prose**
   - Reject every exact approved information-point ID when it appears in any compiled free-text field, not just IDs matching `ip-<digits>`.
   - Reject mixed phase planning such as `setup阶段转为result阶段` and equivalent internal phase terminology.
   - Stable character-setting fields must not contain changing state/process prose such as `当前戴帽，稍后帽子被吹走`; character settings must remain design-only.
   - Do not reject arbitrary percentages. Only result-position/result-ratio planning language is forbidden; legal visual prose such as `角色占画面30%` and `色彩饱和度降低20%` must remain valid.

5. **NOT ADDRESSED — focused discrimination**
   - Add negative tests for malformed suggestion issue ID, arbitrary approved ID prose, mixed Chinese/English phase prose, and unlabeled changing role state.
   - Add positive tests proving legal composition/color percentages are not rejected.

## New issue

The broad percentage pattern is an Important false positive and must be narrowed to result-position/result-ratio planning context.

All changed hashes matched the round-1 package. No Task 5, v3 acceptance, or external-integration change was found.
