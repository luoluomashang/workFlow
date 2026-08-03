# Task 1 Review — Initial

## Verdict

- Spec compliance: ❌
- Task quality: Needs fixes
- Critical: none

## Important findings

1. `ai_manga_workflow/services/stages.py:683`: `_recover_pending_preparation()` reads `run.get(...)` before `run` is assigned at line 694. A pending professional-stage transaction deterministically raises `UnboundLocalError`; reorder draft/payload/run validation before checking Skill file count and destinations, and add a focused pending-recovery test proving original packet and Skill snapshots recover.
2. `skills/seedance-motion-directing/examples/repetitive-motion.md:9` and `examples/intentional-hold.md:9`: passing prose introduces obstacles/actions absent from the approved input. Either place those facts in the approved input or keep them as unapplied candidates awaiting a hash-bound decision. Add a semantic forward case that prevents unapproved obstacles entering passing output.

## Deferred minor

- `tests/test_professional_skill_packets.py:173` checks example presence but not approved-fact consistency. This overlaps Important finding 2 and should be strengthened during the fix; if only partially addressed, final review must revisit it.

