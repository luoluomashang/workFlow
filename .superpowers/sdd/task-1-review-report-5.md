# Task 1 Fifth Review

## Verdict

- **Spec compliance verdict:** Blocked solely by the unresolved legacy broad-`rg`/deletion-timing plan conflict. No remaining Task 1 code noncompliance was found in the fresh full diff.
- **Quality verdict:** Approved.
- **Code finding counts:** 0 Critical, 0 Important, 0 Minor.

## Evidence boundary

- The fresh full baseline diff was treated as authoritative and the entire Task 1 implementation was reassessed.
- The reported targeted `3 passed` and focused/full `57 passed` results were not rerun; they remain implementer evidence (`.superpowers/sdd/task-1-report.md:199-239`).
- No focused test was needed because the two questioned paths are directly resolved in the implementation and have matching targeted regressions.

## Fourth-review findings verified fixed

### Concurrent staged-candidate adoption

The post-preflight candidate path now:

- requires exactly one same-command staged candidate;
- parses it as a JSON object;
- compares all substantive fields against the current caller’s requested manifest before adoption;
- returns `CONFLICT` rather than replacing the caller’s payload when they differ (`ai_manga_workflow/kernel/store.py:220-252`).

The isolated payload-addressed staging name and the existing under-lock source/draft hash comparison remain in place (`ai_manga_workflow/kernel/store.py:47-52`, `ai_manga_workflow/kernel/store.py:521-543`). The new regression exercises the previously missed ordering where another request’s candidate appears after preflight but before candidate selection (`tests/test_kernel.py:1072-1150`).

### Truthful completed project-init retry

A matching initialization event now requires a readable, substantively matching `project.json` during preflight (`ai_manga_workflow/kernel/store.py:90-120`). The complete-command branch repeats that verification while holding `.project.lock`, closing the preflight-to-return race (`ai_manga_workflow/kernel/store.py:483-516`). Missing and changed manifests therefore fail with `EVENT_REGISTRY_DIVERGED` without appending a second event; both cases have focused regressions (`tests/test_kernel.py:1151-1179`).

## Full Task 1 assessment

### Event-backed kernel

- Events use canonical SHA-256 hashes, previous-hash links, UTC timestamps, complete one-line serialization, fsynced atomic event-log replacement, and event-derived projections (`ai_manga_workflow/kernel/hashing.py:8-21`, `ai_manga_workflow/kernel/store.py:506-620`).
- `command_id` matching, partial-tail recovery, locked domain preconditions, expected-hash rechecks, deterministic transaction intents, duplicate prepared-path rejection, and recoverable file moves are enforced (`ai_manga_workflow/kernel/store.py:324-339`, `ai_manga_workflow/kernel/store.py:360-392`, `ai_manga_workflow/kernel/store.py:446-620`).
- Validation reports event-chain, structural projection, project-manifest, registered artifact, registry divergence, and orphan-file problems without escaping expected failures (`ai_manga_workflow/kernel/store.py:704-813`).
- Rebuild locks the project, requires an initialized and hash-valid event stream, validates the substantive initialization manifest, and atomically rematerializes registries (`ai_manga_workflow/kernel/store.py:655-702`).

### Neutral scaffolding and truthful CLI

- Project initialization creates only the neutral manifest and workflow roots; episode initialization declares the exact 13 required directories and empty narrative state (`ai_manga_workflow/kernel/store.py:216-275`, `ai_manga_workflow/services/project.py:19-38`, `ai_manga_workflow/services/project.py:170-235`).
- Real and dry-run project/episode paths share validation and idempotency preflight logic (`ai_manga_workflow/services/project.py:45-117`, `ai_manga_workflow/services/project.py:131-203`).
- CLI help exposes only the six implemented Task 1 commands, every implemented mutation requires `--command-id`, applicable mutations support `--dry-run`, and JSON/text failures preserve stable exit behavior (`ai_manga_workflow/cli.py:47-101`, `ai_manga_workflow/cli.py:104-150`, `ai_manga_workflow/cli.py:185-228`).

### Binding model rules

- Project technical durations/tolerance are finite and bounded; segment duration is finite through the `(0, 15]` comparison, panel counts are exactly `1/2/3/4/6/9`, and beat count equals panel count (`ai_manga_workflow/kernel/models.py:45-56`, `ai_manga_workflow/kernel/models.py:125-153`).
- The eight exact gate types and four decisions are defined, and `APPROVED` requires `PASS` (`ai_manga_workflow/kernel/models.py:13-18`, `ai_manga_workflow/kernel/models.py:199-221`).
- The project rules preserve the local-file-only boundary, built-in subagent `imagegen` exception, native audio-video direction, no-SRT contract, sequential panels, and eight human gates (`agent.md:7-24`).

### Tests and scope

The 57-case focused file covers neutral initialization, hashing/tampering, rebuild, dry-runs, model invariants, idempotency, lock races, atomic/recoverable commit paths, prepared-file policy, invalidation, manifest binding, and all review regressions (`tests/test_kernel.py:23-1179`). No external platform API, SDK, credential, upload, polling, login automation, Git initialization, or fake media was added by the Task 1 implementation.

## Code issues

### Critical

None.

### Important

None.

### Minor

None.

## Unresolved plan conflict

**Status: Awaiting explicit human resolution; separately tracked and excluded from code finding counts.**

The Task 1 acceptance command scans all of `ai_manga_workflow`, while its expectation refers to no matches in the “new runtime/tests/rules” (`.superpowers/sdd/task-1-brief.md:528-532`). The controlling plan separately retains unreachable legacy modules until Task 5. Legacy fake-story/SRT matches remain (`ai_manga_workflow/csv_contracts.py:44-47`, `ai_manga_workflow/commands/audio_subtitle_pack.py:55-58`, `ai_manga_workflow/validators.py:677-678`), while the new six-command CLI does not expose them (`ai_manga_workflow/cli.py:47-101`). This review does not resolve that contradiction.

## Cannot verify yet

- Project-aware membership of segment durations in the configured allowed set remains assigned to the Task 3 service; Task 1 enforces the native finite range and stores the project allowed set (`ai_manga_workflow/kernel/models.py:30-56`, `ai_manga_workflow/kernel/models.py:125-153`).
- Seedance prompt prohibitions, native audio-video media validation, and actual eight-gate advancement remain outside the six implemented Task 1 commands (`ai_manga_workflow/cli.py:47-101`).
- Real power-loss behavior and the reported 57-test runs were not independently executed in this review.

## Assessment

- **Task quality:** Approved.
- **Code findings:** 0 Critical, 0 Important, 0 Minor.
- **Plan conflict:** Unresolved and awaiting human direction; it is the sole blocker to an unconditional spec-compliance verdict.
