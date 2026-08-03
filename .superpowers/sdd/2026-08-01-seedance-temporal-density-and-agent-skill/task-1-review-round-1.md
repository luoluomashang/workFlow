# Task 1 Scoped Re-review — Fix Round 1

1. Pending preparation recovery — ADDRESSED. `run` is assigned and validated before `skill_inputs` access; recovery test verifies packet/Skill bytes and one committed event.
2. Example approved-fact parity — NOT ADDRESSED. `examples/repetitive-motion.md` passing prose says the other character clears the wet edge, but the post-decision approved input does not approve that action. The semantic test omits this fact and therefore misses it.

New Critical/Important breakage: none.

Verdict: Needs fixes; proceed to round 2.
