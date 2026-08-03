# Task 4 Fix Round 3 Review

## Verdict

**Needs fixes**

- Critical: 0
- Important: 2
- Scope expansion: none

## Remaining findings

1. **Phase false positive**
   - The transition regex makes both explicit `阶段/phase` contexts optional, so natural action prose such as `She keeps her hold to exit the narrow passage.` is rejected.
   - A phase transition must require an explicit planning marker (`阶段` or `phase`) on at least one side. Preserve rejection of isolated planning terms and mixed explicit phase transitions.
   - Add a positive natural-English action test.

2. **Stable character design synonyms and false positive**
   - Still reject dynamic character design expressed with `后来`, `不久后`, similar sequence markers, `从…变为…`, and explicit visible state-change verbs.
   - Do not reject stable genre/style words such as `最终幻想风格的棕发女孩，戴着固定款宽檐帽` merely because they contain `最终`.
   - Add multiple dynamic synonym negatives plus stable-style positives; keep equivalent beat action legal.

The two live hashes matched the round-3 package. Focused tests reported 55 passing. No Task 5, v3 acceptance, or external scope was found.
