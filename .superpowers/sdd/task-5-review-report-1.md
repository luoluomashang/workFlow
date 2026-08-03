# Task 5 independent final review — round 1

## Review target

- Frozen candidate:
  `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task5-review1\task-5-head-review1`
- Supplied content fingerprint:
  `a8d9615dbb7c416ec0614099854d32bcc49d72405b3796c5e13497c41a40a5a1`
  (`files=100`, excluding `__pycache__`/`*.pyc`)
- Baseline:
  `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task4-review3\task-4-head-review3-clean`
- Reviewed against the approved 2026-07-22 design, Task 5 plan,
  `task-5-brief.md`, and `task-5-report.md`.
- Review was read-only against the frozen candidate. Adversarial projects were
  created only under disposable system temporary directories. No Git
  repository was initialized.

## Verdict

**FAIL**

- Critical: **0**
- Important: **5**
- Minor: **0**

Task 5 is not acceptable and the complete project is not yet deliverable.
The focused and full suites are green, but they do not cover five accepted
contract requirements. In particular, the current implementation can report
`FINAL_APPROVED` for an inexact final review and can continue reporting
`DELIVERED` after the current final approval has been replaced by
`MINOR_FIX`.

## Important findings

### I1 — FINAL_GATE accepts an inexact artifact set and records FINAL_APPROVED

**Files/lines**

- `ai_manga_workflow/services/approvals.py:315-378`
- `ai_manga_workflow/services/approvals.py:572-580`

`FINAL_GATE` relies on the generic “required type set is a subset” check.
There is no final-specific check that the scope is `episode` and that the
reviewed list is exactly the one current `FINAL_VIDEO`. Therefore a request
containing `[current_final, current_capcut_package]` succeeds, records an
`APPROVED` FINAL_GATE decision, and advances the episode to
`FINAL_APPROVED`. `build_delivery` later rejects that same approval because
it correctly requires `[current_final]`, leaving an internally contradictory
state.

**Fresh reproduction**

```text
approve FINAL_GATE --artifact-id <final> --artifact-id <capcut-package>
return code: 0
approval_status: APPROVED
status.current_phase: FINAL_APPROVED

delivery-build
return code: 3
error_code: GATE_NOT_PASSED
message: current FINAL_GATE PASS must review the exact final video
```

**Required correction**

Reject every FINAL_GATE request unless `scope_type == "episode"`, the scope is
the final's episode, and the ordered artifact list is exactly one ID/hash
matching the sole current `FINAL_VIDEO`. Cover extras, duplicates, wrong
scope, stale final, and dry-run with adversarial tests.

### I2 — Re-review can leave a delivery current after its bound approval is stale

**Files/lines**

- `ai_manga_workflow/services/approvals.py:494-580`
- `ai_manga_workflow/services/postproduction.py:1660-1685`
- `ai_manga_workflow/kernel/projections.py:182-192`
- `ai_manga_workflow/services/project.py:36-37`

The delivery artifact depends only on the final artifact. Its manifest names
an approval ID/hash, but that approval is not represented as an invalidation
dependency. A later FINAL_GATE `MINOR_FIX` stales the previous PASS and opens
a blocking repair, yet it neither stales the current delivery nor rolls the
episode phase back from `DELIVERED`. `status` and `next-action` therefore
continue to present the package as complete although no current FINAL_GATE
PASS exists.

**Fresh reproduction**

```text
final import -> FINAL_GATE PASS -> delivery-build -> FINAL_GATE MINOR_FIX

MINOR_FIX return code: 0
new decision: REVIEWED_NOT_APPROVED
old PASS status: STALE
repair status: OPEN
episode phase: DELIVERED
delivery artifact status: VALIDATED
```

`validate` reports only `OPEN_BLOCKING_REPAIR`; it does not invalidate the
delivery or correct the delivered phase. This violates the current-approval
authority and the requested rejection/re-review semantics.

**Required correction**

Make every current delivery depend on its exact approval ID/hash and stale the
delivery when that approval is superseded by any decision. Project the episode
back to the truthful review/repair phase, and test PASS→PASS,
PASS→MINOR_FIX, PASS→MAJOR_FIX, and PASS→REJECT both before and after
delivery.

### I3 — Failed final import leaves project staging, and staging orphans are only warnings

**Files/lines**

- `ai_manga_workflow/services/postproduction.py:1134-1164`
- `ai_manga_workflow/services/postproduction.py:1299-1323`
- `ai_manga_workflow/kernel/store.py:1336-1350`

`import_final_video` creates a project staging directory and copies the source
before preflight, but cleanup exists only on the successful dry-run branch.
Probe, gate, package, or repair failure leaves the copied source under
`staging/final-imports/...`.

The final validator classifies every generic orphan as a warning, including
files under `staging/` and versioned formal roots. Consequently the failed
transaction is accepted as a valid project.

**Fresh reproduction**

```text
final-import of invalid MP4
return code: 4
error_code: MEDIA_PROBE_FAILED

remaining:
staging/final-imports/<command-hash>/source.mp4

validate
return code: 0
errors: []
warning: ARTIFACT_ORPHAN at the staged source
```

A normal successful two-segment workflow also leaves unregistered FFmpeg and
rough-cut scratch files under `staging/`, while `validate` returns success.
The accepted Task 5 contract explicitly requires staging/versioned-root
orphans to be errors; only unrelated generic orphans may remain warnings.

**Required correction**

Clean all operation scratch on both success and pre-commit failure while
preserving only a valid recoverable pending transaction. Classify orphan files
inside `staging/` and every formal versioned destination root as deterministic
errors with stable paths/codes. Add failed final-import and clean successful
E2E assertions.

### I4 — Final import preserves arbitrary suffixes instead of enforcing final.vNN.mp4

**Files/lines**

- `ai_manga_workflow/services/postproduction.py:1132-1140`
- `ai_manga_workflow/services/postproduction.py:1228-1239`

The source suffix is copied directly into the formal destination. A valid
MP4 byte stream renamed to `final.mkv` is accepted and registered as
`10_final/final.v01.mkv`. Delivery then copies those bytes to a file named
`final.mp4`, potentially mislabelling the container.

**Fresh reproduction**

```text
source: final.mkv (valid A/V media bytes)
final-import return code: 0
registered path: episodes/ep001/10_final/final.v01.mkv
```

The approved contract is exact: the recovered final is MP4 and the immutable
formal name is `final.vNN.mp4`.

**Required correction**

Require an actual supported MP4 input/container or perform an explicitly
approved local normalization step; always register exact
`10_final/final.vNN.mp4`. Add suffix/container mismatch tests.

### I5 — storyboard-animatic-build is the only build command without dry-run

**Files/lines**

- `ai_manga_workflow/cli.py:201-208`
- `ai_manga_workflow/cli.py:392-393`
- `ai_manga_workflow/services/storyboards.py:459`

The Task 5 plan requires `--dry-run` for applicable import/build/approval
commands. The parser and service support it for Seedance, video import,
rough-cut, CapCut, final import, delivery, and approval, but
`storyboard-animatic-build` has no `--dry-run` option.

**Fresh reproduction**

```text
storyboard-animatic-build ... --dry-run --json
return code: 2
error_code: INVALID_INPUT
message: unrecognized arguments: --dry-run
```

**Required correction**

Add a full-preflight, deterministic, zero-write animatic dry-run and verify
event bytes, registries, formal directories, staging, pending intents, and
the returned plan on repeated calls.

## Verified behavior that passed

### Fresh commands

All commands below ran in the frozen candidate with
`PYTHONDONTWRITEBYTECODE=1`; pytest cache was disabled.

```text
python -B -m pytest tests/test_delivery_e2e.py -q -p no:cacheprovider
8 passed in 54.29s

python -B -m pytest -q -p no:cacheprovider
203 passed in 322.63s

python -B -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<system-temp> python -B -m compileall -q ai_manga_workflow tests
passed

python -I -B -c "<insert frozen candidate>; ai_manga_workflow.cli --help"
exit 0; 22-command surface includes final-import and delivery-build
```

### Independent adversarial checks

- Delivery `extra .srt`, missing `SHA256SUMS`, and mutated `final.mp4` were
  each rejected by `validate`, same-command replay, and different-command
  semantic reuse. Return codes were 4 with stable artifact errors.
- The truthful E2E produced all eight gate types, two segment VIDEO_GATE
  approvals, one VIDEO_GATE REJECT, one verified `seg-001` repair, a real
  FFmpeg rough cut, final approval, delivery, and `DELIVERED` status.
- Current final replacement preserved old bytes and the existing test proves
  final approval/delivery invalidation through the final-artifact dependency.
- Version declarations are both `0.2.0`.
- All 18 approved legacy paths are absent.
- Protected `docs/references/`, 2026-07-22 design/plan, `.superpowers/`,
  `AGENTS.md`, and `agent.md` are present.
- Forbidden legacy imports: no matches.
- Repository `.srt` files: none. Remaining `subtitles.srt` text occurrences
  are negative rejection fixtures.
- Boundary scan found no external generation/edit/TTS/publish API/SDK,
  credential, login, upload/download, polling, browser/GUI, or database
  integration. Runtime/document matches are prohibitions or suffix checks.
- `git rev-parse --is-inside-work-tree` returned 128: the candidate remains
  outside a Git work tree, as required.

## Acceptance

Task 5: **not acceptable**  
Complete project: **not deliverable**

Fix all five Important findings, add the missing adversarial coverage, freeze
a new candidate, and perform an independent re-review. A PASS still requires
0 Critical and 0 Important.
