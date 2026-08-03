# Task 1 Third Review

## Verdict

- **Spec compliance verdict:** Not approved. All five findings from the second review are fixed, but one remaining initialization atomicity defect and one Windows path-policy defect were found during the full reassessment.
- **Quality verdict:** Needs fixes.
- **Finding counts:** 1 Critical, 1 Important, 0 Minor.

## Evidence boundary

- The fresh baseline-to-second-fix-wave diff was treated as authoritative and the whole Task 1 implementation was reassessed.
- The reported RED `17 failed / 1 passed`, targeted GREEN `18 passed`, and focused/full `47 passed` results were not rerun. They remain implementation evidence only (`.superpowers/sdd/task-1-report.md:575-642`).
- One read-only focused check confirmed the new Windows case-sensitivity concern: `_prepared_paths()` accepted `Registry/orphan.v1.json`, and Windows resolved its parent as the protected project `registry` directory. No file or directory was created.

## Prior findings verified fixed

- Duplicate resolved sources and destinations are rejected before locking or movement (`ai_manga_workflow/kernel/store.py:230-287`).
- Destination syntax is now required to be non-empty, relative, canonical, and free of explicit empty/`.`/`..` components; protected-root and version checks use the normalized root-relative path (`ai_manga_workflow/kernel/store.py:243-271`).
- Recoverable staged initialization payloads and transaction intents are restricted to the requested `command_id`, parsed, and compared on every substantive manifest field (`ai_manga_workflow/kernel/store.py:77-125`).
- `EPISODE_CREATED` now rejects aggregate/payload identity mismatch inside the locked domain precondition (`ai_manga_workflow/kernel/store.py:308-340`).
- Project allowed durations, tolerance, and episode target duration now reject all non-finite values (`ai_manga_workflow/kernel/models.py:45-56`, `ai_manga_workflow/services/project.py:131-143`).
- The new regressions directly exercise these corrected paths (`tests/test_kernel.py:651-893`).

## Remaining findings

### Critical

1. **Concurrent initialization using the same `command_id` can still commit a `project.json` whose content differs from the initialization event.** The initialization preflight and deterministic staging-file preparation happen before `commit()` acquires `.project.lock` (`ai_manga_workflow/kernel/store.py:127-192`, `ai_manga_workflow/kernel/store.py:394-413`). Two callers that both pass preflight can independently choose local manifest payloads, then race while writing the same `staging/project-init-<command>.json` (`ai_manga_workflow/kernel/store.py:167-179`). One caller can therefore enter `commit()` with draft payload A while the shared staged source contains payload B. The transaction hashes/moves the current source file but never verifies that `project.json` JSON equals the `PROJECT_INITIALIZED` draft payload (`ai_manga_workflow/kernel/store.py:461-516`, `ai_manga_workflow/kernel/store.py:531-546`). The event log can commit A and the manifest file B, silently breaking atomic staging and idempotent request binding. This split is not detected later because rebuild compares only `project_id`, and normal validation excludes `project.json` from artifact/projection comparison (`ai_manga_workflow/kernel/store.py:579-621`, `ai_manga_workflow/kernel/store.py:629-726`). Stage creation must be serialized or per-attempt isolated, and the manifest content must be bound to the initialization event before the commit point.

### Important

1. **Protected destination roots remain bypassable by case variation on Windows.** The normalized path is checked, but the policy compares `relative.parts[0]` against lowercase string literals using case-sensitive membership (`ai_manga_workflow/kernel/store.py:255-271`). On the project’s Windows filesystem, `Registry/orphan.v1.json`, `Events/...`, or `Staging/...` resolves into the same protected directories while evading `{ "events", "registry", "staging" }`. The focused check confirmed `Registry/orphan.v1.json` is accepted and its parent equals the real `registry` path. Apply the policy using resolved protected-root relationships or Windows-appropriate case folding.

### Minor

None.

## Unresolved plan conflict

**Status: Still awaiting explicit human resolution; intentionally excluded from finding counts.**

The Task 1 acceptance command scans all of `ai_manga_workflow`, while the stated expectation refers to no matches in the “new runtime/tests/rules” (`.superpowers/sdd/task-1-brief.md:528-532`). The controlling plan separately keeps unreachable legacy modules until Task 5. The legacy fake-story/SRT matches therefore remain (`ai_manga_workflow/csv_contracts.py:44-47`, `ai_manga_workflow/commands/audio_subtitle_pack.py:55-58`, `ai_manga_workflow/validators.py:677-678`), while the six-command Task 1 CLI does not expose them (`ai_manga_workflow/cli.py:47-101`). This review does not choose between the conflicting directions.

## Cannot verify yet

- Project-aware membership of segment durations in the configured allowed set remains deferred to the Task 3 service; Task 1 enforces the native finite `(0, 15]` bound only (`ai_manga_workflow/kernel/models.py:125-153`).
- Seedance prompt prohibitions, native audio-video validation, and actual eight-gate advancement remain outside the six implemented Task 1 commands (`ai_manga_workflow/cli.py:47-101`).
- Real concurrent initialization, power-loss durability, and the reported 47-test runs were not independently executed.

## Assessment

- **Task quality:** Needs fixes.
- **Code finding counts:** 1 Critical, 1 Important, 0 Minor.
- **Plan-conflict status:** Unresolved and awaiting human direction; not counted as a code finding.
