# Task 1 Implementation Report

## Status

`DONE_WITH_CONCERNS`

The event-backed kernel, neutral project/episode scaffolding, event-derived status, stable CLI errors, and Task 1 help surface are implemented. The focused and full current test suites pass.

## Implementation summary

- Added immutable kernel records, exact constants, validation constraints, canonical JSON/file hashing, and deterministic `CommandFailure` payloads/exit codes.
- Added a hash-chained JSONL event store with command idempotency, an exclusive project lock, expected-hash checks, staged file moves, atomic materialized registry replacement, rebuild, and validation.
- Added event reducers for all Task 1 event types, including transitive artifact/approval invalidation based on actual input hashes.
- Added neutral project initialization containing only the manifest, event/registry infrastructure, and empty workflow roots.
- Added neutral episode initialization with the exact 13 episode directories, no narrative/media samples, sequential episode numbers, and `BRIEF_DRAFT` status.
- Replaced the legacy CLI surface with only the six implemented Task 1 commands: `project-init`, `episode-init`, `status`, `next-action`, `validate`, and `rebuild-status`.
- Added UTF-8 stdout/stderr configuration so JSON containing Chinese text is reliably decoded by the required subprocess helper on Windows.
- Updated `agent.md` with the built-in Codex `imagegen` exception, repository API prohibition, variable sequential panel counts, Seedance native audio-video, no subtitles/SRT, and all eight human gates.
- Removed all 15 legacy behavioral test source files listed in the brief.

## TDD evidence

### Initial collection correction

The first invocation of the required RED command was:

```powershell
python -m pytest tests/test_kernel.py -q
```

It exited `1` during collection with:

```text
ModuleNotFoundError: No module named 'tests.helpers'
```

This was not an acceptable feature RED. An empty `tests/__init__.py` was added so the local `tests` directory would not be shadowed by an installed package.

### Verified RED

The exact command was rerun:

```powershell
python -m pytest tests/test_kernel.py -q
```

Result: exit `1`, `3 failed in 1.17s`.

All three failures were expected and were caused by the old parser rejecting the new `project-init` command:

```text
ai_manga_workflow: error: argument command: invalid choice: 'project-init'
```

This proved the new event-backed initialization/CLI behavior did not exist before production implementation.

### GREEN

After production implementation, the focused command was:

```powershell
python -m pytest tests/test_kernel.py -q
```

The first GREEN attempt exposed a Windows output-encoding defect: `2 passed, 1 failed`, with `UnicodeDecodeError` while the helper decoded CLI output as UTF-8. After configuring CLI stdout/stderr as UTF-8, the same focused command returned exit `0`:

```text
...                                                                      [100%]
3 passed in 0.96s
```

### Full current suite

The exact full-suite command was:

```powershell
python -m pytest -q
```

Result: exit `0`:

```text
...                                                                      [100%]
3 passed in 0.92s
```

The only test source at this checkpoint is `tests/test_kernel.py`; it contains the three required kernel tests.

## Final verification

Command:

```powershell
python -m ai_manga_workflow.cli --help
```

Exit `0`. Help lists only:

```text
project-init, episode-init, status, next-action, validate, rebuild-status
```

Command:

```powershell
rg -n "雨夜|再不来单子|subtitles\.srt|select-first-candidate" ai_manga_workflow tests agent.md
```

Exit `0`, with matches only in pre-existing legacy runtime modules such as `csv_contracts.py`, `scaffolder.py`, `templates.py`, `validators.py`, and old modules under `commands/`. The new runtime, new tests, CLI, and rules were separately checked with:

```powershell
rg -n "雨夜|再不来单子|subtitles\.srt|select-first-candidate" ai_manga_workflow\kernel ai_manga_workflow\services ai_manga_workflow\cli.py tests agent.md
```

That scoped command exited `1` with no matches, which is ripgrep's expected no-match status. The legacy modules are unreachable from the replaced CLI and were explicitly allowed to remain by the task context.

Command:

```powershell
git rev-parse --is-inside-work-tree
```

Exit `1`:

```text
fatal: not a git repository (or any of the parent directories): .git
```

No Git repository was initialized and no commit exists.

---

# Fourth Review Fix Wave

## Status

`DONE_WITH_CONCERNS`

Both code findings from `task-1-review-report-4.md` are fixed with strict regressions. The separate legacy-plan conflict remains explicitly deferred and untouched.

## Finding-to-test/code mapping

### Critical 1 — post-preflight candidate adoption

Test:

- `test_concurrent_initializer_never_adopts_another_requested_payload`
  - starts request B and pauses it after successful preflight but before staged-candidate selection;
  - lets request A preflight and write its isolated same-command staged candidate;
  - resumes B's candidate selection while A waits to commit;
  - requires B to return `CONFLICT` or commit its own B payload, never report success under A;
  - requires exactly one initialization event.

Code:

- Post-preflight candidate discovery now accepts exactly one candidate.
- The candidate must parse as a JSON object and its substantive manifest must match the current caller's requested manifest at the point of adoption.
- A same-command candidate belonging to another substantive request returns stable `CONFLICT`; it is never substituted into the current caller's draft.
- Existing source/draft binding under the commit lock remains in place, so adopted recovery payloads are checked again before movement and event replacement.

### Important 1 — truthful completed project-init retry

Tests:

- `test_project_init_retry_rejects_missing_manifest_without_duplicate_event`
- `test_project_init_retry_rejects_changed_manifest_without_duplicate_event`

Code:

- `check_initialize()` now requires an existing matching initialization event to have a readable `project.json` whose substantive content matches that event.
- Missing, invalid, or substantively divergent manifests return stable `EVENT_REGISTRY_DIVERGED`.
- The complete-command branch repeats the same check while holding `.project.lock`, closing the race between preflight and return.
- Rejected retries do not append events; both regressions assert the event log remains exactly one line.
- Correct identical/recoverable retries remain idempotent.

## Exact RED evidence

Command:

```powershell
python -m pytest tests/test_kernel.py -q -k "never_adopts or retry_rejects_missing_manifest or retry_rejects_changed_manifest"
```

Exit `1`:

```text
FFF                                                                      [100%]
3 failed, 54 deselected in 1.61s
```

The failures matched the review:

- request B returned success even though request A's event payload won;
- a missing `project.json` retry returned success;
- a substantively changed `project.json` retry returned success.

Both retry cases retained one event even before the fix, confirming the defect was false success rather than duplicate append.

## Targeted GREEN

The same command after implementation:

```powershell
python -m pytest tests/test_kernel.py -q -k "never_adopts or retry_rejects_missing_manifest or retry_rejects_changed_manifest"
```

Exit `0`:

```text
...                                                                      [100%]
3 passed, 54 deselected in 0.57s
```

## Focused and full verification

Focused:

```powershell
python -m pytest tests/test_kernel.py -q
```

Exit `0`:

```text
.........................................................                [100%]
57 passed in 8.02s
```

Full:

```powershell
python -m pytest -q
```

Exit `0`:

```text
.........................................................                [100%]
57 passed in 8.09s
```

## Fourth-review files changed

- `ai_manga_workflow/kernel/store.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/task-1-report.md`

No files were deleted.

## Remaining concern

Only the explicitly deferred legacy-plan contradiction remains. No legacy executable module or forbidden legacy string was modified.

## Git

No Git repository was initialized and no commit exists.

---

# Third Review Fix Wave

## Status

`DONE_WITH_CONCERNS`

Both code findings from `task-1-review-report-3.md` are fixed with focused regressions. The separate legacy-plan conflict remains explicitly deferred and untouched.

## Finding-to-test/code mapping

### Critical 1 — concurrent initialization manifest/event binding

Tests:

- `test_concurrent_initialization_binds_manifest_file_to_winning_event`
  - uses two threads, a preflight barrier, deterministic staged-write ordering, and deterministic commit ordering;
  - forces both attempts with the same `command_id` and different substantive manifests through preflight;
  - requires exactly one success and one `CONFLICT`;
  - requires parsed `project.json` to equal the winning `PROJECT_INITIALIZED.payload`.
- `test_project_manifest_source_must_match_initialization_draft`
  - directly supplies a staged `project.json` whose JSON differs from the initialization draft;
  - requires `CONFLICT`, no formal manifest move, and no event.
- `test_validate_and_rebuild_reject_substantive_project_manifest_divergence`
  - changes only the title in `project.json`;
  - requires validation and rebuild to report `EVENT_REGISTRY_DIVERGED`.

Code:

- Initialization staging names now include both the command fingerprint and the full payload fingerprint. Concurrent differing attempts therefore use isolated sources instead of racing on one shared file.
- Eventless recovery accepts only staged candidates for the requested command whose substantive manifest matches the request. Multiple candidates are rejected deterministically.
- Under the project commit lock, a `project.json` prepared source (or its recovery destination) is parsed and canonically hash-compared to the `PROJECT_INITIALIZED` draft payload before intent creation, movement, or event-log replacement.
- Existing moved-file recovery still reads the formal destination when the source has already moved.
- Validation and rebuild locate the single `PROJECT_INITIALIZED` event and compare all substantive manifest fields, excluding only `created_at`/`updated_at`; later `PROJECT_CONFIGURED` projection changes do not create false divergence.

### Important 1 — Windows-case-insensitive protected paths

Test:

- `test_protected_destinations_are_case_insensitive` covers:
  - `Registry/orphan.v01.json`
  - `EVENTS/orphan.v01.json`
  - `StAgInG/orphan.v01.json`
  - `Project.JSON`

The test is cross-platform: it requires the same protected policy even where case variants would otherwise be distinct filesystem paths.

Code:

- Protected-root comparisons use `casefold()` on the normalized resolved root-relative first component.
- The reserved `project.json` identity is case-folded, while the allowed initialization destination must use the exact canonical lowercase spelling.
- The later initialization-only reservation check also uses case-folded identity.

## RED evidence

The first attempted RED run found two intended failures but the concurrent test timed out because the second call reused the first staged payload before both local selections were synchronized:

```text
3 failed, 4 passed, 47 deselected in 6.94s
```

The race harness was corrected before production changes by placing barriers around the old shared-stage selection and deterministic write/commit order.

Valid RED command:

```powershell
python -m pytest tests/test_kernel.py -q -k "concurrent_initialization_binds or manifest_source_must_match or protected_destinations_are_case or substantive_project_manifest"
```

Exit `1`:

```text
FF....F                                                                  [100%]
3 failed, 4 passed, 47 deselected in 1.89s
```

The failures were the exact defects:

- concurrent initialization produced `project.json` title `B` with event payload title `A`;
- a direct mismatched staged manifest committed instead of raising;
- validation did not report substantive `project.json` divergence.

The four case-variant tests already passed on this Windows host because `resolve()` canonicalized the casing of existing protected directories (and the unversioned project filename was rejected). Explicit case-folded policy was still implemented so behavior is deterministic and cross-platform rather than incidental.

## Targeted GREEN

The first post-implementation targeted run had six passing cases and one race-harness compatibility failure: the old shared-stage `is_file()` barrier also intercepted the new under-lock binding check after staging became isolated.

The interception was narrowed to the old deterministic filename shape; no production logic changed in that correction.

Final targeted command:

```powershell
python -m pytest tests/test_kernel.py -q -k "concurrent_initialization_binds or manifest_source_must_match or protected_destinations_are_case or substantive_project_manifest"
```

Exit `0`:

```text
.......                                                                  [100%]
7 passed, 47 deselected in 0.93s
```

## Focused and full verification

Focused:

```powershell
python -m pytest tests/test_kernel.py -q
```

Exit `0`:

```text
......................................................                   [100%]
54 passed in 7.65s
```

Full:

```powershell
python -m pytest -q
```

Exit `0`:

```text
......................................................                   [100%]
54 passed in 7.52s
```

## Third-review files changed

- `ai_manga_workflow/kernel/store.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/task-1-report.md`

No files were deleted.

## Remaining concern

Only the explicitly deferred legacy-plan contradiction remains. No legacy executable module or forbidden legacy string was modified in this wave.

## Git

No Git repository was initialized and no commit exists.

## Files created

- `ai_manga_workflow/kernel/__init__.py`
- `ai_manga_workflow/kernel/errors.py`
- `ai_manga_workflow/kernel/models.py`
- `ai_manga_workflow/kernel/hashing.py`
- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/__init__.py`
- `ai_manga_workflow/services/project.py`
- `tests/__init__.py`
- `tests/helpers.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/task-1-report.md`

## Files modified

- `ai_manga_workflow/cli.py`
- `agent.md`

## Files deleted

- `tests/test_cli_init_project.py`
- `tests/test_csv_contracts.py`
- `tests/test_director_precheck.py`
- `tests/test_external_asset_imports.py`
- `tests/test_generators.py`
- `tests/test_manifests.py`
- `tests/test_new_episode.py`
- `tests/test_publish_pack.py`
- `tests/test_review_gates.py`
- `tests/test_roughcut_ffmpeg.py`
- `tests/test_sample_project.py`
- `tests/test_seedance_pack.py`
- `tests/test_series_planning.py`
- `tests/test_strict_series_validation.py`
- `tests/test_workflow_states.py`

## Self-review

- Confirmed the event hash includes every event field except `event_hash`, and validation recomputes both the hash and previous-hash link.
- Confirmed idempotent retries return existing command events and project/episode initialization does not append duplicate events.
- Confirmed projection registries are entirely rebuilt from events through same-directory temp files and `os.replace`.
- Confirmed prepared destinations are resolved beneath the project root, different existing content is rejected, expected hashes are rechecked under the lock, and staged files are moved before the event commit point.
- Confirmed artifact invalidation is dependency-directed and transitive; unrelated artifacts and approvals remain untouched.
- Confirmed project initialization adds no story or media and episode initialization creates no files in its production directories.
- Confirmed JSON-mode failures emit one deterministic object on stdout, expected failures use stable exit codes, and unexpected exceptions only print a traceback with `--debug`.
- Confirmed no external platform API, SDK, authentication, upload, polling, or download integration was added.

## Concerns

- The brief's exact broad `rg` verification command still reports forbidden legacy strings in pre-existing, now-unreachable legacy modules. Removing those modules is outside Task 1's file list and contradicts the supplied context that the legacy runtime may remain unreachable. The new kernel/services/CLI/tests/rules are clean.
- Generated `__pycache__` directories may remain in the workspace. A cleanup attempt was rejected by execution policy; they are derived bytecode only and are ignored by pytest.
- The checkpoint has the three exact required integration tests. Internal model validation, locking, expected-hash conflict, and dependency-invalidation paths are implemented but will benefit from the broader tests planned in later vertical slices.

## Commit

None. Git is unavailable because `E:\codex\workFlow` is not a Git repository, and the task explicitly prohibited initializing one.

---

# Review Fix Wave

## Fix status

`DONE_WITH_CONCERNS`

All Critical findings, Important findings 2–8, and the Minor coverage finding from `task-1-review-report.md` are fixed and covered. Important finding 1 was explicitly deferred by the task owner because the legacy-runtime removal requirement conflicts with the approved Task 1 scope.

## Finding-to-test/code mapping

### Critical 1 — locked episode and destination preconditions

Regression tests:

- `test_episode_creation_rechecks_identity_and_number_under_lock` covers both a duplicate episode ID and a different episode receiving the same precomputed number.
- `test_commit_rechecks_prepared_destination_under_lock` injects a differing destination at lock acquisition and verifies the staged source is preserved.

Implementation:

- `ProjectStore.commit()` now uses the common exclusive `_lock()` boundary.
- `_check_domain_preconditions()` rebuilds the locked snapshot and rejects duplicate episode IDs and stale/non-sequential episode numbers.
- Prepared destinations and expected hashes are re-read and compared after the lock is acquired.

### Critical 2 — atomic/recoverable multi-draft commits and initialization

Regression tests:

- `test_commit_serializes_all_drafts_before_moving_or_appending`
- `test_commit_rejects_files_without_an_event`
- `test_retry_completes_a_matching_partial_multi_draft_command`
- `test_commit_recovers_files_moved_before_event_log_replace`
- `test_failed_initialization_scaffold_is_retryable`
- `test_initialization_retry_reuses_persisted_payload_after_move_failure`

Implementation:

- Every draft is converted and canonically serialized before any formal file move.
- A complete replacement event log is written and `fsync`ed to a temp file, then installed with one `os.replace`, so a multi-draft command cannot expose a prefix written by the new implementation.
- Commands with files and zero drafts fail with `INVALID_INPUT`.
- Existing command events must match the requested drafts in order. Complete retries rebuild projections and return all command events; recoverable tail prefixes append only the missing suffix; conflicting/non-tail partial commands fail.
- File transactions persist a deterministic intent under staging with command, draft, source, destination, and SHA-256 identity. A retry can verify and finish files already moved before an event-log replacement failure.
- Project initialization uses deterministic staging, recognizes only a safe recoverable scaffold, reuses the persisted manifest payload across regenerated timestamps, and rebuilds projections on a completed retry.

### Important 2 — stable validation

Regression tests:

- `test_validate_reports_tampered_malformed_event_without_internal_error`
- `test_validate_reports_out_of_root_artifact_path_without_throwing`

Implementation:

- `validate()` returns immediately with stable `EVENT_HASH_MISMATCH` issues before reducing hash-invalid events.
- Structurally invalid but hash-valid projections are caught and reported as event integrity failures.
- Out-of-root artifact paths are guarded in both artifact verification and orphan-path collection.

### Important 3 — safe rebuild

Regression tests:

- `test_rebuild_rejects_uninitialized_path_without_creating_it`
- `test_rebuild_obeys_project_lock`

Implementation:

- `rebuild()` acquires `.project.lock`, validates event hashes and structure, requires a project event plus `project.json`, verifies matching project identity, and only then atomically rewrites registries.
- A nonexistent target is rejected without creating directories.

### Important 4 — truthful dry-runs

Regression tests:

- `test_project_dry_run_uses_real_manifest_validation_without_writes`
- `test_episode_dry_run_uses_real_validation_and_conflict_checks`

Implementation:

- Project construction/validation and initialization-state checks are shared by real and preview services.
- Episode request validation, project existence, duplicate detection, command conflict detection, and candidate construction are shared by real and preview services.
- Preview handlers return only after those checks and perform no writes.

### Important 5 — exact episode idempotency

Regression test:

- `test_episode_idempotency_requires_matching_creation_event_and_payload`

Implementation:

- A retry must find exactly one `EPISODE_CREATED` event for the requested aggregate under that command and match episode ID, title, and duration.
- Reused unrelated command IDs and changed payloads return `CONFLICT`.

### Important 6 — staging, versioned destinations, and all-root orphans

Regression tests:

- `test_prepared_source_must_be_under_project_staging`
- `test_prepared_destination_must_be_versioned`
- `test_project_manifest_destination_is_reserved_for_initialization`
- `test_validate_reports_orphans_across_all_formal_roots`

Implementation:

- Prepared sources resolve strictly beneath project `staging/`.
- Formal destinations must remain beneath the project, avoid event/registry/staging internals, and include a `.vNN` component.
- Stable `project.json` is a narrow exception reserved for the single `PROJECT_INITIALIZED` draft.
- Validation scans the whole project tree, excluding only known infrastructure and registered artifacts, so root/discussion/task-packet/report/registry/staging/episode orphans are reported.

### Important 7 — segment duration

Regression test:

- `test_segment_manifest_rejects_duration_outside_native_limit` covers zero, negative, and above-15-second values.

Implementation:

- `SegmentManifest.__post_init__` now requires `0 < target_duration_seconds <= 15`.
- Project allowed-duration membership remains intentionally deferred to the Task 3 project-aware service.

### Important 8 — approval semantics

Regression test:

- `test_approved_approval_requires_pass_decision`

Implementation:

- `ApprovalRecord` rejects `status="APPROVED"` unless `decision="PASS"`.

### Minor 1 — focused event-store coverage

In addition to the defect regressions above:

- `test_expected_hashes_are_rechecked_under_lock` covers a locked expected-hash race.
- `test_superseding_artifact_invalidates_only_transitive_dependents` covers precise artifact and approval invalidation while preserving unrelated state.
- Transaction tests cover empty/multi-draft commits, event-log replacement failure recovery, destination conflict, initialization recovery, malformed events, rebuild failures, and the actual lock boundary.

## RED evidence

### Model invariants

```powershell
python -m pytest tests/test_kernel.py -q -k "segment_manifest_rejects_duration_outside_native_limit or approved_approval_requires_pass_decision"
```

Exit `1`: `4 failed, 3 deselected in 0.81s`. All invalid durations and the `MINOR_FIX/APPROVED` record failed to raise.

Focused GREEN after implementation: exit `0`, `4 passed, 3 deselected in 0.03s`.

### Stable validation

```powershell
python -m pytest tests/test_kernel.py -q -k "validate_reports_tampered_malformed_event or validate_reports_out_of_root"
```

Exit `1`: `2 failed, 7 deselected in 1.29s`. Malformed tampering returned `INTERNAL_ERROR`/exit `10`; the out-of-root artifact escaped as `OUTPUT_SCOPE_VIOLATION`/exit `5`.

Focused GREEN: exit `0`, `2 passed, 7 deselected in 0.55s`.

### Locked rebuild

```powershell
python -m pytest tests/test_kernel.py -q -k "rebuild_rejects_uninitialized or rebuild_obeys_project_lock"
```

Exit `1`: `2 failed, 9 deselected in 1.20s`. Both commands incorrectly returned success.

Focused GREEN: exit `0`, `2 passed, 9 deselected in 0.38s`.

### Dry-run and episode idempotency

```powershell
python -m pytest tests/test_kernel.py -q -k "dry_run or episode_idempotency_requires"
```

Exit `1`: `3 failed, 11 deselected in 1.77s`. Invalid/conflicting dry-runs and unrelated episode command reuse all returned success.

Focused GREEN: exit `0`, `3 passed, 11 deselected in 1.14s`.

### Transaction and initialization criticals

```powershell
python -m pytest tests/test_kernel.py -q -k "rechecks_identity_and_number or rechecks_prepared_destination or serializes_all_drafts or rejects_files_without or retry_completes or failed_initialization"
```

Exit `1`: `7 failed, 14 deselected in 1.94s`. Both episode race cases committed, the destination race overwrote, the first multi-draft event leaked, empty drafts moved a file, a partial retry returned only one event, and a failed scaffold could not retry.

Focused GREEN after the transaction redesign: exit `0`, `7 passed, 14 deselected in 1.02s`.

### Prepared-file and orphan contract

The staging/version guards introduced as part of the transaction redesign were explicitly reverted for the RED verification run:

```powershell
python -m pytest tests/test_kernel.py -q -k "prepared_source_must or prepared_destination_must or orphans_across_all"
```

Exit `1`: `3 failed, 22 deselected in 1.39s`. An external source escaped as an unhandled `ValueError`, an unversioned destination committed, and no formal-root orphans were reported.

After restoring the guards and adding whole-tree orphan detection:

```powershell
python -m pytest tests/test_kernel.py -q -k "prepared_source_must or prepared_destination_must or orphans_across_all or recovers_files_moved"
```

Exit `0`: `4 passed, 21 deselected in 0.69s`.

### Initialization payload recovery

```powershell
python -m pytest tests/test_kernel.py -q -k "initialization_retry_reuses_persisted"
```

Exit `1`: `1 failed, 27 deselected in 0.96s`, with `CONFLICT: staged source changed after transaction intent`.

Focused GREEN with the original persisted initialization payload reused: `2 passed, 26 deselected in 0.13s` for both initialization recovery tests.

### Reserved stable destination

```powershell
python -m pytest tests/test_kernel.py -q -k "manifest_destination_is_reserved"
```

Exit `1`: `1 failed, 28 deselected in 0.99s`; the generic conflict path did not enforce the reserved-destination contract.

Focused GREEN: exit `0`, `1 passed, 28 deselected in 0.16s`.

## Supplemental regression results

```powershell
python -m pytest tests/test_kernel.py -q -k "expected_hashes_are or superseding_artifact"
```

Exit `0`: `2 passed, 25 deselected in 0.35s`.

These cover pre-existing intended behavior that lacked direct tests; no production change was required for these two cases.

## Final GREEN and full-suite verification

Focused:

```powershell
python -m pytest tests/test_kernel.py -q
```

Exit `0`:

```text
.............................                                            [100%]
29 passed in 4.95s
```

Full:

```powershell
python -m pytest -q
```

Exit `0`:

```text
.............................                                            [100%]
29 passed in 5.03s
```

CLI help remains restricted to the six implemented Task 1 commands. The scoped forbidden-content scan over `kernel`, `services`, `cli.py`, tests, and `agent.md` exits `1` with no matches.

## Review-fix files changed

- `ai_manga_workflow/kernel/models.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/project.py`
- `ai_manga_workflow/cli.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/task-1-report.md`

No files were deleted in this fix wave.

## Remaining concern

Important finding 1 remains deliberately unresolved. A fresh broad scan still finds the forbidden strings in these pre-existing unreachable legacy modules:

- `ai_manga_workflow/constants.py`
- `ai_manga_workflow/csv_contracts.py`
- `ai_manga_workflow/validators.py`
- `ai_manga_workflow/templates.py`
- `ai_manga_workflow/scaffolder.py`
- legacy modules under `ai_manga_workflow/commands/`

Those modules were not deleted or edited because the task owner explicitly deferred the plan contradiction for human resolution. The new runtime/tests/rules remain clean.

## Git

```powershell
git rev-parse --is-inside-work-tree
```

Still exits `1` with `fatal: not a git repository`. No repository was initialized and no commit exists.

---

# Second Re-review Fix Wave

## Status

`DONE_WITH_CONCERNS`

All code findings from `task-1-review-report-2.md` are fixed with focused regressions. The independent legacy-plan contradiction remains explicitly deferred and untouched.

## Finding-to-test/code mapping

### Critical 1 — duplicate prepared sources/destinations

Tests:

- `test_commit_rejects_duplicate_prepared_source`
- `test_commit_rejects_duplicate_normalized_destination`

Code:

- `ProjectStore._prepared_paths()` now tracks resolved sources and resolved destinations.
- A duplicate source or destination fails with stable `INVALID_INPUT` before the lock, intent creation, formal file movement, or event-log replacement.
- Both sources and all destinations remain unchanged on rejection.

### Important 1 — canonical destination policy

Tests:

- `test_prepared_destination_rejects_noncanonical_or_protected_paths`
  - protected registry bypass via `..`
  - stable `project.json` reservation bypass via `..`
  - explicit `.` component
- `test_prepared_destination_rejects_absolute_path_even_inside_project`

Code:

- Prepared destinations must be non-empty canonical relative POSIX paths.
- Absolute paths and raw empty/`.`/`..` components fail with `OUTPUT_SCOPE_VIOLATION`.
- Policy is evaluated against the resolved root-relative destination, and the raw destination must equal that normalized value.
- Protected-root checks, `.vNN` checks, and the `project.json` reservation therefore cannot be bypassed through raw path syntax.

### Important 2 — request-bound initialization recovery

Tests:

- `test_initialization_recovery_rejects_changed_substantive_manifest`
- `test_initialization_recovery_rejects_different_command_with_stale_stage`
- Existing identical-payload and timestamp-regeneration recovery tests remain green.

Code:

- An eventless recoverable scaffold accepts only the deterministic staged-manifest filename for the retried `command_id`.
- The staged JSON must parse and match every requested manifest field except `created_at`/`updated_at`.
- A staged manifest or transaction intent belonging to a different initialization command fails deterministically with `CONFLICT`.
- Existing correct recovery remains idempotent and continues reusing the originally persisted timestamps.

### Important 3 — episode aggregate/payload identity

Test:

- `test_episode_event_rejects_aggregate_payload_identity_mismatch`

Code:

- The locked `EPISODE_CREATED` precondition now requires `draft.aggregate_id == draft.payload["episode_id"]`.
- Mismatch fails with `INVALID_INPUT` before duplicate/number evaluation or event append, preventing projection-key overwrites.

### Minor 1 — finite numeric configuration

Tests:

- `test_project_manifest_rejects_nonfinite_allowed_duration`
- `test_project_manifest_rejects_nonfinite_tolerance`
- `test_episode_init_rejects_nonfinite_duration`

Each covers `NaN`, positive infinity, and negative infinity.

Code:

- `ProjectManifest` uses an explicit finite check for every allowed duration and the video-duration tolerance before range checks.
- Episode request preflight requires a finite, positive target duration, so both real and dry-run CLI paths reject non-finite values with `INVALID_INPUT`.
- Invalid values cannot reach JSON event serialization.

## Exact RED evidence

After adding all second-review regressions and before production changes:

```powershell
python -m pytest tests/test_kernel.py -q -k "duplicate_prepared or duplicate_normalized or noncanonical_or_protected or absolute_path_even or recovery_rejects or aggregate_payload_identity or nonfinite"
```

Exit `1`:

```text
FFFFFFFFFFFFFFFFF.                                                       [100%]
17 failed, 1 passed, 29 deselected in 3.08s
```

The failures matched the requested defects:

- duplicate source and duplicate destination committed instead of raising;
- the two `..` bypasses reached generic destination conflicts instead of path-policy rejection;
- explicit-dot and absolute in-project paths committed;
- changed-manifest and different-command initialization retries committed;
- aggregate/payload episode mismatch committed and overwrote the projected episode;
- `NaN` allowed duration and `NaN`/`Infinity` episode durations were accepted;
- other non-finite project values raised pre-existing range messages rather than the explicit finite contract.

The single passing RED-group case was the pre-existing negative-infinity episode guard.

## Targeted GREEN

After implementation:

```powershell
python -m pytest tests/test_kernel.py -q -k "duplicate_prepared or duplicate_normalized or noncanonical_or_protected or absolute_path_even or recovery_rejects or aggregate_payload_identity or nonfinite"
```

Exit `0`:

```text
..................                                                       [100%]
18 passed, 29 deselected in 1.79s
```

## Focused and full verification

Focused:

```powershell
python -m pytest tests/test_kernel.py -q
```

Exit `0`:

```text
...............................................                          [100%]
47 passed in 6.76s
```

Full:

```powershell
python -m pytest -q
```

Exit `0`:

```text
...............................................                          [100%]
47 passed in 6.67s
```

No prior green regression was weakened.

## Second-review files changed

- `ai_manga_workflow/kernel/models.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/project.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/task-1-report.md`

No files were deleted.

## Remaining concern

Only the separately tracked legacy-plan contradiction remains. Per explicit instruction, no legacy executable module or forbidden legacy string was edited or deleted in this wave.

## Git

No Git repository was initialized and no commit exists.
