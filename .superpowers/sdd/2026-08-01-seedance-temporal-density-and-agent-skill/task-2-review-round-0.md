# Task 2 Review — Initial

## Verdict

- Spec: partial / not approved
- Task quality: Needs fixes
- Critical: none

## Important findings

1. `temporal_density.py:55,95,179-199`: wrong JSON types such as `delivery: []`, `result_target_phase: []`, and `issue_id: []` reach mapping/set membership or `set.add`, causing raw `TypeError`. Type-check every external value before hash/membership/index use so validators return deterministic validation failures.
2. `stages.py:39-43,66-68`: `segment_plan` output contract only publishes field names. It must structurally publish 0.5-second positive rhythm steps, exact segment sum, phase enum, information-point lower bound, intentional-hold schema, review issue/suggestion/dialogue schemas, 2–3 suggestions per issue, reaction/allocation rules, and special owner/status routing.
3. Mandatory test coverage is incomplete: prove event/snapshot persistence of `rhythm_plan`; independently prove direct registration, normal completion, and recovery pass the episode target; prove packet keeps Task 1 professional fields/hashes and full contract; cover valid overloaded review, suggestion counts 1/4, unbound suggestions, dialogue under-allocation, special owner/status errors, NaN/infinity, and wrong-type safety.

No Critical or independent Minor findings.

