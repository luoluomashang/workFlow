# Task 4 Initial Review

## Verdict

**Needs fixes**

- Critical: 0
- Important: 5
- Minor: 0
- Scope expansion: none

## Important findings

1. **Wrong-type safety and required scene**
   - Array values for `panel_id`, beat `kind`, review `status`, `upstream_owner`, and suggestion `insertion_stage` can raise raw `TypeError` through dict/set lookups.
   - `scene=[]` can pass validation and compile. Require a non-empty string.
   - All ordinary JSON malformed types must produce a controlled `ValidationReport` / `CommandFailure`.

2. **Pending recovery bypasses Task 4 validation**
   - `seedance_prompt` and `seedance_review` publication-gap recovery directly commits pending drafts without rerunning the same v3 source/review validation used by normal completion.
   - Add both successful revalidation and forced-failure/no-commit tests for prompt and review recovery.

3. **Timecode-range leak**
   - Source text such as `00:01-00:02持续追跑` is accepted. Reject source-side timecode ranges while preserving compiler-owned outer headers.

4. **Internal/planning and unstable-role prose leak**
   - Free text can contain and compile `ip-001`, `temporal_plan`, setup/result phase language, result ratios, changing descriptions, `关键道具`, or `本段状态`.
   - Reject these forbidden internal/planning/unstable-setting forms before compilation; do not rely on clean fixtures.

5. **Focused tests are not discriminating enough**
   - Add wrong-type cases for roots/enums/IDs, source-side timecode ranges, forbidden internal terms and unstable role-setting labels.
   - Add prompt and review pending recovery revalidation failure tests, proving validators are called and no artifact/draft is committed on failure.

## Already compliant

- Schema v3 is exclusive.
- Clean input has correct information-point union and panel-local binding.
- Missing/unknown IDs, four-part output, separated shot/compose/camera fields, review cardinality/hash binding, and upstream routing are substantially correct.

## Scope

All live hashes matched the review package. No v3 acceptance project, external integration, GUI, or Task 5 behavior was added.
