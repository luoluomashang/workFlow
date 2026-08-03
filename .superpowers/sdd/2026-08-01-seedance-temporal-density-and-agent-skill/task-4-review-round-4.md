# Task 4 Fix Round 4 Review

## Verdict

**Needs fixes**

- Critical: 0
- Important: 2, both in stable character-design validation
- Scope expansion: none

## Addressed

- Phase transitions require explicit `阶段/phase` planning context.
- Natural `hold to exit` prose is accepted.
- The specified final-fantasy stable design passes.
- Equivalent dynamic actions in beat descriptions remain legal.

## Remaining

1. Treat explicit temporal-sequence markers in `character_design` (`后来`, `不久后`, `随后`, `稍后`, `然后`, `接着`, and equivalent initial/final sequence forms) as sufficient evidence of a changing description rather than requiring an adjacent exact verb spelling. This must catch:
   - `先戴好帽子，后来帽子被风吹落`
   - `头戴帽子，不久后被风吹走`
   - `后来她摘下帽子`
   - `不久后换上红色外套`
   Also catch explicit state-change verbs with intervening agents, such as `被风吹走/吹落`, `摘下`, and `换上`.
2. Do not treat every occurrence of `开始` as temporal change. Stable spatial design such as `最终幻想风格的剑士，披风从肩部开始垂至脚踝` must pass. If `开始` is retained, restrict it to an explicit action/change predicate rather than spatial-origin syntax.

Add independent negative tests for all four dynamic examples and a positive test for the spatial-origin design. Keep phase behavior and beat-domain behavior unchanged.

Both hashes matched the round-4 package. Focused tests reported 64 passing. No Task 5, v3 acceptance, or external scope was found.
