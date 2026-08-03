# Task 1 Re-review

## Verdict

- **Spec compliance verdict:** Not approved. Most prior findings are fixed, but one Critical transaction defect, three Important kernel defects, and one Minor validation defect remain. The broad-`rg` acceptance question is also still blocked on an explicit human decision because the plan text is contradictory.
- **Quality verdict:** Needs fixes.

## Evidence boundary

- The fresh baseline-to-post-fix diff was treated as the authoritative changed-file view and the entire Task 1 implementation was reassessed.
- The reported focused/full results of 29 passed were not rerun. They remain implementer evidence, not independently established fact (`.superpowers/sdd/task-1-report.md:429-454`).
- One read-only focused check was run for a new path-normalization doubt. It confirmed that `episodes/foo.v1/../../registry/artifacts.json` passes `_prepared_paths()` and resolves to the protected registry file; no project file was created or changed.

## Prior findings verified fixed

- Episode identity/number and destination checks now execute inside a common exclusive lock (`ai_manga_workflow/kernel/store.py:252-299`, `ai_manga_workflow/kernel/store.py:333-368`).
- Drafts are fully serialized before file movement, files-without-events are rejected, a complete event-log replacement is staged and fsynced, and transaction intents support retry after a moved-file/event-replace failure (`ai_manga_workflow/kernel/store.py:300-317`, `ai_manga_workflow/kernel/store.py:369-488`).
- Validation now stops on hash-invalid events, catches structurally invalid projections, and guards out-of-root artifact paths (`ai_manga_workflow/kernel/store.py:568-639`).
- Rebuild now locks, rejects uninitialized paths, validates the event chain/project identity, and only then writes projections (`ai_manga_workflow/kernel/store.py:518-566`).
- Dry-runs now reuse the real manifest/episode preflight logic without writing (`ai_manga_workflow/cli.py:104-150`, `ai_manga_workflow/services/project.py:44-116`, `ai_manga_workflow/services/project.py:130-201`).
- Episode retries now require a matching creation event and matching episode payload (`ai_manga_workflow/services/project.py:144-163`).
- Segment native duration and `APPROVED`/`PASS` model invariants are enforced (`ai_manga_workflow/kernel/models.py:138-146`, `ai_manga_workflow/kernel/models.py:206-214`).
- Focused tests now cover the corrected transaction, validation, rebuild, dry-run, idempotency, path, invalidation, and model behaviors (`tests/test_kernel.py:94-608`).

## Unresolved plan conflict

**Status: Awaiting explicit human resolution; not silently resolved in this review.**

The Task 1 acceptance command scans all of `ai_manga_workflow`, while its expectation is phrased as no matches in the “new runtime/tests/rules” (`.superpowers/sdd/task-1-brief.md:528-532`). The controlling plan separately says the legacy modules remain unreachable until deletion in Task 5. Those two directions conflict.

The legacy matches still exist, including fake story defaults and SRT behavior (`ai_manga_workflow/csv_contracts.py:44-47`, `ai_manga_workflow/commands/audio_subtitle_pack.py:55-58`, `ai_manga_workflow/validators.py:677-678`). The new CLI does not expose those modules (`ai_manga_workflow/cli.py:47-101`). Whether Task 1 must delete/clean them now or Task 5 owns that work requires the pending human decision. This plan conflict is reported separately and is not included in the code-finding counts below.

## Findings

### Critical

1. **A single commit can silently lose or overwrite prepared files when the `files` sequence repeats a source or destination.** `_prepared_paths()` builds the list without checking source or destination uniqueness (`ai_manga_workflow/kernel/store.py:208-230`). All file hashes/destinations are checked before any move (`ai_manga_workflow/kernel/store.py:400-444`), then movement uses `if source.exists(): os.replace(...)` (`ai_manga_workflow/kernel/store.py:470-475`). With one source mapped to two destinations, the first move removes it and the second is silently skipped, yet the event log is committed. With two different sources mapped to one destination, both prechecks see the destination absent and the second move overwrites the first. The transaction then installs its event log and deletes its intent as if all files succeeded (`ai_manga_workflow/kernel/store.py:475-485`). This violates atomic staging and SHA-bound destination integrity.

### Important

1. **Protected-root and versioned-destination checks can be bypassed with an in-root `..` path.** `_destination()` resolves the destination, but `_prepared_paths()` tests the unnormalized `Path(relative_destination).parts` for protected roots and `.vNN` (`ai_manga_workflow/kernel/store.py:198-230`). A value such as `episodes/foo.v1/../../registry/artifacts.json` therefore passes because its raw first component is `episodes` and it contains `foo.v1`, while the actual resolved destination is `registry/artifacts.json`. The same technique can bypass the stable `project.json` reservation checked by raw string equality (`ai_manga_workflow/kernel/store.py:318-329`). Validate policy against the normalized root-relative destination and reject absolute or non-canonical relative paths.

2. **Initialization recovery does not bind a staged manifest to the retried request.** In a recoverable eventless scaffold, any `staging/project-init-*` file is accepted without parsing or comparing its payload (`ai_manga_workflow/kernel/store.py:77-103`). `initialize()` then reuses the command-specific staged payload instead of the newly requested manifest (`ai_manga_workflow/kernel/store.py:145-169`). After a pre-commit failure, retrying the same `command_id` with a changed title or technical configuration silently commits the old payload rather than returning `CONFLICT`; retrying with another command can also leave the prior staged transaction behind. The added tests cover identical-payload recovery and timestamp regeneration, but not changed substantive payloads (`tests/test_kernel.py:368-442`).

3. **The locked episode precondition trusts `aggregate_id` instead of verifying it matches the episode payload identity.** For `EPISODE_CREATED`, duplicate detection uses `draft.aggregate_id`, then stores the unchecked payload under that key only in the temporary precondition snapshot (`ai_manga_workflow/kernel/store.py:264-279`). The real projection keys the episode by `payload["episode_id"]` (`ai_manga_workflow/kernel/projections.py:53-55`). A public `commit()` call with a fresh aggregate ID but an existing payload episode ID passes the locked duplicate check and then overwrites that episode in the projection. The kernel must reject aggregate/payload identity mismatch before appending.

### Minor

1. **Non-finite numeric input remains accepted in project/episode configuration.** `ProjectManifest` accepts `NaN` in `seedance_allowed_durations_seconds` because both range comparisons are false (`ai_manga_workflow/kernel/models.py:44-49`), and episode validation accepts `NaN` or positive infinity because it only tests `<= 0` (`ai_manga_workflow/services/project.py:137-142`). The CLI’s `float` conversion accepts these spellings (`ai_manga_workflow/cli.py:37-44`, `ai_manga_workflow/cli.py:62-73`). This can write non-standard `NaN`/`Infinity` JSON despite the positive finite-duration contract; use an explicit finite check.

## Cannot verify yet

- Project-aware membership of each segment duration in the configured allowed-duration set is deferred to the Task 3 service; Task 1 only enforces the native `(0, 15]` bound (`ai_manga_workflow/kernel/models.py:138-146`).
- Seedance prompt prohibitions, native audio-video media validation, and actual eight-gate advancement are not executable in the six-command Task 1 CLI (`ai_manga_workflow/cli.py:47-101`).
- Real multi-process races, power-loss durability, and the reported 29-test run were not independently executed in this re-review.

## Assessment

- **Task quality:** Needs fixes.
- **Finding counts:** 1 Critical, 3 Important, 1 Minor.
- **Plan-conflict status:** Unresolved and awaiting explicit human direction; excluded from finding counts.
