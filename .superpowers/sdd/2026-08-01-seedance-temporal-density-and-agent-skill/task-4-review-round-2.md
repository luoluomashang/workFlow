# Task 4 Fix Round 2 Review

## Verdict

**Needs fixes**

- Critical: 0
- Important remaining: 3 categories
- Scope expansion: none

## Addressed

- Suggestion `issue_id` wrong types now return a controlled report.
- Every exact storyboard-authoritative information-point ID is rejected from compiled free text.
- Legal composition and color percentages are accepted; result-context percentages remain forbidden.

## Remaining

1. **Planning phase/result language**
   - Reject isolated internal phase terms as well as transitions: `setup阶段`, `development阶段推进`, and the repository's other internal phase names when used as planning terminology.
   - Reject result-position/result-ratio planning values with or without percent signs, including `结果位置为0.8`, `结果比例0.8`, `result position 0.8`, and `result ratio 0.8`.
   - Keep ordinary story prose and legal visual percentages valid.

2. **Stable character design**
   - Character design must reject explicit process/state transitions beyond one fixed phrase, including `戴着帽子，随后帽子被吹走`, `从戴帽变为脱帽`, and `起初戴帽，最终帽子飞走`.
   - The same story actions remain legal inside beat descriptions/dialogue context; do not apply stable-design-only checks globally.

3. **Discriminating tests**
   - Add isolated phase, no-percent result-position/ratio, and multiple changing-design cases.
   - Each review wrong-type case must start from a fresh clean fixture. Do not let an already-invalid suggestion `issue_id` mask owner/status/numeric checks.

The two changed hashes matched the round-2 package. No Task 5, v3 acceptance, or external integration scope was found.
