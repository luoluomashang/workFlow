# Spec Compliance verdict

Fail. The implementation establishes the intended Task 1 shape, but it does not yet satisfy the binding atomicity, idempotency, validation, duration, approval, and no-legacy-runtime constraints. Two transaction defects can leave the event log or destination files in an irreconcilable state, so the task is not safe to approve.

# Cannot verify items

- I did not rerun the focused or full pytest suites, per the review instruction. The reported `3 passed` results are evidence only, taken from `.superpowers/sdd/task-1-report.md:69` and `.superpowers/sdd/task-1-report.md:84`.
- Real process-crash, disk-failure, and concurrent-writer behavior was not exercised. The atomicity findings below follow directly from the transaction boundaries in `ai_manga_workflow/kernel/store.py:147-227` and `ai_manga_workflow/services/project.py:116-158`.
- Seedance prompt prohibitions, native audio-video checks, and the eight gate-advancement rules cannot be verified end to end because Task 1 intentionally exposes no storyboard, video, or approval handlers (`ai_manga_workflow/cli.py:42-99`).

# Strengths

- The public CLI is reduced to the six implemented Task 1 commands, with later commands absent from help, and normal command failures have deterministic JSON/text handling (`ai_manga_workflow/cli.py:42-99`, `ai_manga_workflow/cli.py:172-221`).
- Canonical JSON hashing, SHA-256 file hashing, previous-hash links, flush, and `fsync` are implemented clearly (`ai_manga_workflow/kernel/hashing.py:8-21`, `ai_manga_workflow/kernel/store.py:204-225`).
- New project and episode scaffolding is neutral: narrative fields are empty, the exact episode directories are declared, and no sample media is created by the new service (`ai_manga_workflow/services/project.py:17-22`, `ai_manga_workflow/services/project.py:133-158`).
- Projection state is rebuilt from events and includes the required Task 1 registries and dependency-directed invalidation (`ai_manga_workflow/kernel/projections.py:7-18`, `ai_manga_workflow/kernel/projections.py:26-41`).
- The project rules now explicitly preserve the local-only boundary, built-in subagent `imagegen` exception, panel-count contract, native audio-video direction, no-SRT rule, and eight human gates (`agent.md:7-24`).

# Issues grouped Critical/Important/Minor

## Critical

1. Transaction preconditions are evaluated outside the project lock and are not rechecked after the lock is acquired. `create_episode` reads the snapshot, rejects duplicates, and computes the next number before calling `commit` (`ai_manga_workflow/services/project.py:116-146`); `commit` only rechecks `command_id`, not episode identity or number (`ai_manga_workflow/kernel/store.py:180-202`). Two writers that both read before either commits can therefore append duplicate `EPISODE_CREATED` events for one ID or assign the same `episode_number` to different IDs. The same race exists for prepared destinations: differing-content checks happen before locking (`ai_manga_workflow/kernel/store.py:152-166`), while `os.replace` runs after locking without repeating them (`ai_manga_workflow/kernel/store.py:180-202`), allowing a later writer to overwrite a destination that appeared between those points. This violates the binding short-lock atomicity and data-consistency requirements.

2. A command containing multiple drafts is not atomic or safely idempotent. Prepared files are moved first, then drafts are serialized and appended one at a time (`ai_manga_workflow/kernel/store.py:200-225`). If a later draft cannot serialize or a write fails, an earlier complete event line can remain while all files have already moved. Any retry then returns as soon as it sees at least one event with that `command_id` (`ai_manga_workflow/kernel/store.py:147-150`, `ai_manga_workflow/kernel/store.py:180-183`) and never completes the missing drafts. The method also permits `drafts=()` and will move files with no event at all (`ai_manga_workflow/kernel/store.py:200-228`). Project initialization compounds the recovery problem: a pre-event failure leaves a non-empty scaffold that the next initialization rejects (`ai_manga_workflow/kernel/store.py:54-66`, `ai_manga_workflow/kernel/store.py:68-90`). This breaks “every mutation is event-backed,” atomic staging, and `command_id` idempotency.

## Important

1. The exact broad forbidden-content verification still fails, and executable legacy runtime continues to create fake story content and SRT output. Examples include the hard-coded sample story in `ai_manga_workflow/csv_contracts.py:44-47`, SRT generation in `ai_manga_workflow/commands/audio_subtitle_pack.py:55-58`, and subtitle requirements in `ai_manga_workflow/validators.py:42` and `ai_manga_workflow/validators.py:677-678`. Being absent from the new CLI does not remove these repository behaviors; this conflicts with the binding no-fake-media/no-SRT constraints and the brief’s exact broad `rg` acceptance check.

2. `validate()` can throw instead of returning a stable validation report. It records a hash mismatch and then immediately reduces the untrusted event objects (`ai_manga_workflow/kernel/store.py:276-285`); malformed tampered payloads can raise from required projection keys such as `episode["episode_id"]` or `artifact["artifact_id"]` (`ai_manga_workflow/kernel/projections.py:53-58`), turning an integrity failure into `INTERNAL_ERROR`. Separately, an out-of-root registered artifact path is caught in the first artifact loop but is resolved again without a guard in the `registered_paths` comprehension (`ai_manga_workflow/kernel/store.py:286-300`, `ai_manga_workflow/kernel/store.py:317-321`), so validation exits with `OUTPUT_SCOPE_VIOLATION` rather than reporting all issues.

3. `rebuild-status` writes registries without acquiring `.project.lock` and without confirming that the target is an initialized project (`ai_manga_workflow/kernel/store.py:257-264`, `ai_manga_workflow/cli.py:166-171`). It can race a commit and replace newer projections with an older snapshot, or create `registry/*.json` under a nonexistent/arbitrary path while reporting success. That undermines truthful CLI behavior and materialized-registry consistency.

4. Both dry-run handlers report success before running the real command validations. Project dry-run skips `ProjectManifest` validation and directory conflict checks (`ai_manga_workflow/cli.py:102-123`); episode dry-run skips ID/title/duration validation, project existence, duplicate detection, and command-id conflict checks (`ai_manga_workflow/cli.py:126-138`). Inputs such as a negative episode duration or out-of-range allowed durations can therefore “pass” dry-run and fail immediately without it.

5. Episode idempotency can falsely succeed for an unrelated command. If any existing command uses the supplied `command_id` and the requested episode already exists, the service returns that episode without checking that the command’s event is the episode’s `EPISODE_CREATED` event or that title/duration match (`ai_manga_workflow/services/project.py:116-122`). Reusing a project-init or other mutation ID against an existing episode is therefore reported as a successful episode retry.

6. The prepared-file contract enforces only destination containment. It does not require the source to be in staging and does not require a versioned destination (`ai_manga_workflow/kernel/store.py:118-126`, `ai_manga_workflow/kernel/store.py:145-166`), so callers can move an arbitrary external file destructively or target a stable path. Validation then scans only `staging/` and `episodes/` for orphans (`ai_manga_workflow/kernel/store.py:317-332`), so an uncommitted moved file under `task_packets/`, `reports/`, `registry/`, or the project root is not reported, contrary to the explicit orphan guarantee.

7. The kernel record does not enforce the binding segment-duration invariant. `SegmentManifest` contains `target_duration_seconds`, but its `__post_init__` checks only phase, panel count, and beat count (`ai_manga_workflow/kernel/models.py:119-144`). Values at or below zero, above 15 seconds, or outside the project’s allowed duration set can be represented and evented. The project-aware allowed-set check may belong in a service, but Task 1 currently provides no kernel guard for it.

8. The approval model permits non-PASS decisions to be marked approved. `ApprovalRecord.__post_init__` independently validates `decision` and `status` but does not require `status="APPROVED"` to pair only with `decision="PASS"` (`ai_manga_workflow/kernel/models.py:191-210`), and the projection stores the supplied record unchanged (`ai_manga_workflow/kernel/projections.py:66-69`). A `MINOR_FIX`/`APPROVED` record is therefore valid kernel state, contradicting the binding rule that only PASS approves or advances.

## Minor

1. The three required integration tests cover neutral initialization, basic rebuild, and one payload-tamper case, but do not exercise model invariants, multi-draft/empty-draft commits, expected hashes, locking races, destination conflicts, invalidation, malformed event structure, or rebuild failure modes (`tests/test_kernel.py:8-53`). Given the criticality of the event store, focused regression tests for the issues above are needed.

# Assessment with Task quality Approved/Needs fixes

Task quality: **Needs fixes**.

Finding counts: **2 Critical, 8 Important, 1 Minor**.
