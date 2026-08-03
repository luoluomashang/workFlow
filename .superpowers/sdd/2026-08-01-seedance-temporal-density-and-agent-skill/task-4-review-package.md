# Task 4 Review Package — Non-Git Workspace

Authoritative requirements:

- `docs/superpowers/plans/2026-08-01-seedance-temporal-density-and-agent-skill.md` — Task 4 only
- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-4-brief.md`
- approved design spec and `agent.md`

Implementation report:

- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-4-report.md`

Live-file hashes:

- `ai_manga_workflow/services/seedance_prompts.py`: `ED0DA092F37A8359B5DDDB2A647E96C5E6996E1E0F6BE0058449B44D1CAA40D7`
- `ai_manga_workflow/services/stages.py`: `3A77318AD6D7A80B98AA334BA59E4EFCB36A5AC8940F511BBE651357E94DD9B2`
- `tests/helpers.py`: `9AF2061466ABAB8D0E78ED290CCCFDA4427F0CDDFB19B7867042123E14044BA0`
- `tests/test_seedance_prompts.py`: `3FEDB835C7544C9A177701DCA3145FE305D46D228343DC05875DD3150D807973`
- `tests/test_prompt_temporal_bindings.py`: `5D75CDF249762BAEE4B07182B99D3ADF2252D035BC011F10079ABC2833C9C4C0`
- `tests/test_segments_storyboards_seedance.py`: `43D82CC4A2B9815E741A28EAA1B5BC386BCEAB9432E051E8407C9C48734B9707`

Reported verification:

- RED: `12 failed, 2 passed` on new focused tests before implementation.
- GREEN: required three-module suite `86 passed in 73.74s`.
- compileall: pass.

Review both specification compliance and quality. In particular verify:

1. Schema v3 is exclusive, exact beat keys are enforced, and malformed ordinary JSON returns controlled validation rather than raw exceptions.
2. IDs are non-empty, panel-local, complete, and never authorized by prose similarity.
3. Timing-leak regex catches required forms and numeric internal ranges without leaking internal planning data or rejecting compiler-owned outer headers.
4. Compiler preserves the requested four-part template, stable role settings and the three visual fields; sound is causally integrated; no independent sound/key-prop/segment-state/change-description block remains.
5. Review evidence applies to every status; non-PASS issue/suggestion cardinality and one-to-one binding are exact; finite numeric/type checks and artifact/hash bindings remain safe.
6. Stage task contracts, normal completion and pending recovery validate the same v3/review rules and expose exact upstream routing.
7. Tests are discriminating and cover the brief's minimum matrix; no v2 compatibility branch or Task 5/external scope was added.

Return Critical / Important / Minor findings with file and line evidence, out-of-scope assessment, and final `Approved` or `Needs fixes`. Do not edit files.
