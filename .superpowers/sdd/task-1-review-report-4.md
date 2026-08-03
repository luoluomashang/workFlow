# Task 1 Fourth Review

## Verdict

- **Spec compliance verdict:** Not approved. The two findings from the third review are substantially addressed, but a different concurrent-initialization interleaving still violates request binding, and idempotent initialization can still report success when the required manifest is corrupt.
- **Quality verdict:** Needs fixes.
- **Code finding counts:** 1 Critical, 1 Important, 0 Minor.

## Evidence boundary

- The fresh full baseline diff was treated as authoritative and the whole Task 1 implementation was reassessed.
- The reported targeted `7 passed` and focused/full `54 passed` results were not rerun; they remain implementer evidence (`.superpowers/sdd/task-1-report.md:216-260`).
- No focused test was run. The remaining race follows from an interleaving not synchronized by the added regression, and the idempotent-retry result follows directly from the early-return branches.

## Third-review findings verified

- Initialization sources are now payload-isolated, and under the project lock the staged/recovery manifest is canonically compared with the `PROJECT_INITIALIZED` draft before intent creation or movement (`ai_manga_workflow/kernel/store.py:47-69`, `ai_manga_workflow/kernel/store.py:467-489`).
- Validation and rebuild now compare all substantive `project.json` fields with the single initialization event (`ai_manga_workflow/kernel/store.py:655-702`, `ai_manga_workflow/kernel/store.py:704-748`).
- Protected-root and reserved-manifest comparisons now use case-folded normalized identities while retaining the exact canonical lowercase `project.json` spelling (`ai_manga_workflow/kernel/store.py:288-323`, `ai_manga_workflow/kernel/store.py:431-442`).

## Remaining findings

### Critical

1. **A concurrent caller can adopt another request’s staged manifest after preflight and then succeed under the wrong substantive payload.** The new staged filename correctly includes command and payload hashes, but `initialize()` does not restrict its post-preflight candidate selection to the current request. It globs every staged file with the same command prefix and blindly loads `staged_candidates[0]` (`ai_manga_workflow/kernel/store.py:206-220`). Consider two same-`command_id` calls with different manifests A and B that both pass `check_initialize()`. If A writes its isolated staged file after B’s preflight but before B’s candidate glob, B replaces its local B payload with A, builds draft A, and the under-lock manifest/draft comparison passes. A and B can both report success even though B’s requested configuration was never applied. The regression deliberately synchronizes both local selections before either write, so it does not cover this interleaving (`tests/test_kernel.py:909-947`). Candidate discovery must be revalidated against the current requested manifest at the point of use, or initialization selection/staging must move inside a serialized boundary.

### Important

1. **An idempotent `project-init` retry reports success even when required `project.json` is missing or substantively corrupted.** When a matching initialization event exists, `check_initialize()` validates only the event payload and returns before inspecting the manifest file (`ai_manga_workflow/kernel/store.py:90-106`). `initialize()` then replays the existing draft with no prepared file (`ai_manga_workflow/kernel/store.py:176-200`), and `commit()`’s complete-command branch rebuilds projections and returns without invoking manifest validation (`ai_manga_workflow/kernel/store.py:446-462`). Consequently the CLI says the project is initialized even though a subsequent `validate`/`rebuild` correctly reports `EVENT_REGISTRY_DIVERGED`. The initialization retry should verify and either recover or reject the required manifest before returning success.

### Minor

None.

## Broader Task 1 assessment

- The CLI remains limited to the six implemented commands and preserves stable JSON/text failure handling (`ai_manga_workflow/cli.py:47-101`, `ai_manga_workflow/cli.py:185-228`).
- Event hashing, expected-hash checks, locked domain preconditions, duplicate prepared-path rejection, recoverable file intents, atomic event-log replacement, projection rebuilding, and neutral scaffolding remain present (`ai_manga_workflow/kernel/store.py:324-339`, `ai_manga_workflow/kernel/store.py:360-392`, `ai_manga_workflow/kernel/store.py:413-620`).
- Segment native-duration, panel/beat, finite project configuration, and PASS-only approval model constraints remain enforced (`ai_manga_workflow/kernel/models.py:45-56`, `ai_manga_workflow/kernel/models.py:125-153`, `ai_manga_workflow/kernel/models.py:199-221`).
- The expanded regression suite covers the previously reported transaction, validation, path, model, and primary concurrency scenarios (`tests/test_kernel.py:23-1069`).

## Unresolved plan conflict

**Status: Still awaiting explicit human resolution; excluded from code finding counts.**

The Task 1 acceptance command scans all of `ai_manga_workflow`, while its expectation refers to no matches in the “new runtime/tests/rules” (`.superpowers/sdd/task-1-brief.md:528-532`). The controlling plan separately retains unreachable legacy modules until Task 5. Legacy fake-story/SRT matches therefore remain (`ai_manga_workflow/csv_contracts.py:44-47`, `ai_manga_workflow/commands/audio_subtitle_pack.py:55-58`, `ai_manga_workflow/validators.py:677-678`), while the new six-command CLI does not expose those modules (`ai_manga_workflow/cli.py:47-101`). This review does not choose between the conflicting directions.

## Cannot verify yet

- Project-aware segment-duration membership remains deferred to the Task 3 service; Task 1 enforces only the finite native `(0, 15]` model bound (`ai_manga_workflow/kernel/models.py:125-153`).
- Seedance prompt prohibitions, native audio-video validation, and actual eight-gate advancement remain outside the Task 1 CLI (`ai_manga_workflow/cli.py:47-101`).
- Real power-loss durability, the uncovered concurrent candidate-adoption interleaving, and the reported 54-test runs were not independently executed.

## Assessment

- **Task quality:** Needs fixes.
- **Code findings:** 1 Critical, 1 Important, 0 Minor.
- **Plan conflict:** Unresolved and awaiting human direction; separately tracked.
