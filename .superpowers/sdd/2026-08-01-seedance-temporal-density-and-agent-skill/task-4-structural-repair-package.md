# Task 4 Structural Repair Review Package — Non-Git Workspace

Authoritative brief: `task-4-structural-repair-brief.md`.

Prior capped findings: `task-4-review-round-4.md` and the controller reproduction recorded in `progress.md`.

Implementation report: `task-4-report.md`, section `Structural Repair — canonical stable character traits`.

Live-file hashes:

- `ai_manga_workflow/services/seedance_prompts.py`: `0A04FC7BDE7F50F32D42D98368992D2C3EF1689FBF1E904A63DB5A1377FDEDC1`
- `ai_manga_workflow/services/stages.py`: `B9C389DD16A62023C572D6FAAB8A239BD560B54B4F8C94A0E4A3AB63E6C68655`
- `tests/helpers.py`: `B2A480F29E0659CCCFE51B2536B9F59CB7377F855B2FBA7C3D20B84C58BEDBF1`
- `tests/test_seedance_prompts.py`: `8CF3D77B842A17E1D4888D286F3C65590C1944DD4A78FC2C56C4C006ED34E8BD`
- `tests/test_prompt_temporal_bindings.py`: `FB78C0548BA88FF1C8564B690C0C3D4D2A55C4C4DF6A4915D52C87AB9A3EB333`
- `tests/test_segments_storyboards_seedance.py`: `779D01A3515CBF1FF09BF4B4D98EDE56B48A5ACDA0B6A84B17596FE064DEDF2D`

Reported evidence:

- Root cause reproduced before repair.
- RED after fixture migration: `20 failed, 54 passed`.
- Machine-readable character-contract RED/GREEN: `1 failed` → `1 passed`.
- Focused suite: `74 passed`.
- Required three-module suite: `145 passed in 75.51s`.
- compileall: pass.
- production `character_design|_CHARACTER_DESIGN_CHANGE`: zero matches.

Review the structural repair, not the discarded synonym-regex approach. Verify:

1. Character rows have exactly `name`, `visual_asset_id`, `fixed_traits`; legacy shape is rejected without compatibility.
2. Source traits equal the resolved approved asset metadata exactly, including order and type; malformed metadata is controlled.
3. Empty canonical traits compile to the exact deterministic role-image sentence and no invented appearance.
4. Non-empty traits compile in canonical order while internal field names/IDs, variable traits, forbidden drift, props and segment state are omitted.
5. Canonical stable words formerly misclassified pass because authorization is equality, while any custom dynamic prose/add/remove/reorder/change fails as unauthorized mismatch.
6. Normal completion and prompt/review pending recovery use the same new validator; stage contract is machine-readable and exact.
7. No old semantic regex, Task 5/v3/external scope, or test masking remains.

Return each item as ADDRESSED/NOT ADDRESSED, new Critical/Important findings, scope assessment, and final Approved/Needs fixes. Do not edit files or rerun the already-reported full suite without a concrete diagnostic reason.
