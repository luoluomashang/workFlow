# Task 5 Brief — User Decision Loop, Invalidation, and v3 Acceptance Project

Implement only Task 5 from:

- `docs/superpowers/plans/2026-08-01-seedance-temporal-density-and-agent-skill.md`
- approved spec: `docs/superpowers/specs/2026-08-01-seedance-temporal-density-and-agent-skill-design.md`

Read `agent.md` first. Tasks 1–4 are approved foundations. The workspace is non-Git; do not initialize Git. No external generation, editing, TTS, publishing, browser, login, upload, download, polling, billing, database, or GUI integration.

## Part A — decision authorization and revisions

1. Permit `discussion-decide --scope segment` only for an existing segment; do not broaden ordinary brief/discussion scopes.
2. Implement `load_revision_decision(store, scope_type, scope_id, review_artifact_id)` and bind suggestion-driven/custom revision preparation to a current hash-bound `DECISION` artifact. Never auto-select a suggestion.
3. Decision JSON has exactly:

   - `review_artifact_id`
   - `review_sha256`
   - `selection_type`
   - `suggestion_id`
   - `custom_content`
   - `allowed_stage`
   - `allowed_duration_range_seconds`
   - `locked_entry_state`
   - `locked_exit_state`
   - `locked_story_result`

   `selection_type` is `suggestion` or `custom`; exactly one of `suggestion_id` and non-empty `custom_content` is populated.
4. A valid decision must match owner scope, current review artifact ID and hash, selected suggestion (when applicable), declared stage, approved duration range, and locked entry/exit/story-result constraints. Reject stale/rejected/superseded review or decision, modified bytes, duplicate current matches, unknown suggestions, wrong stage/duration, and continuity/story changes.
5. Add the decision file to revision packet `allowed_input_paths`, `locked_input_hashes`, `locked_input_artifact_ids`, plus `revision_decision` with artifact ID/hash. A decision is authorization for the exact revision only, not a gate approval.

Use strict TDD. Required tests include missing decision, valid suggestion/custom decision, stale review hash, unknown suggestion, wrong stage, duration outside range, locked entry/exit/result changes, malformed decision ordinary JSON types, duplicate matches, and segment-scoped CLI ownership.

## Part B — exact downstream invalidation

Prove event/projection behavior end-to-end:

- script revision stales all downstream content/approvals;
- segment revision stales storyboard onward;
- storyboard revision stales prompt, prompt review, and `STORYBOARD_GATE` while preserving upstream;
- prompt-only revision preserves storyboard and stales prompt review plus `STORYBOARD_GATE` only;
- invalidation follows actual dependencies and artifact IDs/hashes, not filenames or directory guesses;
- failed/unauthorized revisions commit no completion/invalidation events.

## Part C — known s01 temporal regression fixtures

Create:

- `tests/fixtures/seedance_temporal/original_s01_failure.json`
- `tests/fixtures/seedance_temporal/revised_s01_pass.json`

Extract only planning facts from v2; never edit v2. Original: result at 5 seconds followed by 10 seconds unchanged running, deterministically emitting `EARLY_RESULT`, `REPEATED_MOTION_RISK`, `TAIL_DEAD_ZONE`. Revised: at least five causal information points, last visible change inside the tail limit, natural compiled prompt without intra-shot timing/internal planning/IDs.

## Part D — verification before v3

Run focused RED/GREEN suites, then a fresh full `pytest -q` with a sufficiently long timeout. The earlier controller baseline timed out at 120 and 300 seconds with no output, so do not claim pass/fail from a timeout. Do not create v3 while any known test fails.

Also verify the revised fixture's compiled prompt omits internal scheduling language and identifiers.

## Part E — create isolated v3 and stop before gate

Only after Part D passes:

1. Record SHA-256 of `acceptance_runs/phibee-nuonu-chengdu-v2/project.json` before changes.
2. Create `acceptance_runs/phibee-nuonu-chengdu-v3` through existing CLI/event commands, title `菲比啾比与糯糯环游中国（动态节奏验收）`, episode `ep001` / `帽子飞走了`, target 75 seconds, allowed Seedance durations every integer 4–15 seconds.
3. Copy/import only still-valid user-owned source media from v2 through existing registration/import commands so v3 receives its own artifact IDs/hashes. Do not copy event logs, registries, approvals, runs, generated prompts, reviews, manifests, or stale generated artifacts.
4. Verify v2 `project.json` hash is byte-identical before/after, v3 is a separate event-backed project, and no generated Seedance bundle exceeds the three allowed classes.
5. Stop before advancing past the new v3 `PROJECT_GATE`. Do not reuse any v2 gate approval. Report the exact gate/artifact state that needs user approval.

If safe existing commands cannot import the valid v2 source assets without broadening scope, stop with a concrete blocker rather than copying internal state by hand.

## Files expected in scope

- `ai_manga_workflow/cli.py`
- `ai_manga_workflow/services/discussions.py`
- `ai_manga_workflow/services/storyboard_revisions.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/services/approvals.py`
- directly necessary tests listed by Task 5 plan
- `tests/fixtures/seedance_temporal/`
- new `acceptance_runs/phibee-nuonu-chengdu-v3/` only after full tests pass

Do not modify v2.

## Report

Write `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-5-report.md` with:

- STATUS (`COMPLETE`, `AWAITING_PROJECT_GATE`, or `BLOCKED`)
- root/RED evidence and GREEN commands/results
- changed files and event/invalidation behavior
- full-suite evidence or timeout/failure truthfully recorded
- v2 before/after hash and v3 creation/import commands
- exact current v3 gate state
- scope exclusions and concerns

Do not claim Task 5 complete while waiting at PROJECT_GATE; use `AWAITING_PROJECT_GATE`.
