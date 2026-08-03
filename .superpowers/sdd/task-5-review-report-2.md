# Task 5 independent final review — round 2

## Review target

- Frozen candidate:
  `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task5-review2\task-5-head-review2`
- Supplied fingerprint:
  `19f9c8d31b4ed232e3fcc4e2f38dd3909282d1f5e2a6466b32605f154908a109`
  (`files=102`, excluding `__pycache__`/`*.pyc`)
- Compared with round 1 candidate, round 1 report, Task 5 fix report,
  approved design/plan, and Task 5 brief.
- The candidate was reviewed read-only. Adversarial projects existed only in
  disposable system temporary directories. No Git repository was initialized.

## Verdict

**FAIL**

- Critical: **0**
- Important: **3**
- Minor: **0**

The direct round 1 I1–I5 cases are fixed, but the new staging/pending
implementation has three transaction-integrity regressions. Task 5 is not
acceptable and the complete project is not yet deliverable.

## Important findings

### I1 — A file-publication gap can lose the only recoverable staged final

**Files/lines**

- `ai_manga_workflow/services/postproduction.py:1148-1196`
- `ai_manga_workflow/kernel/store.py:629-689`

`import_final_video` always copies the external source into the command stage
before inspecting an existing transaction intent. Its copy-failure branch
then unconditionally removes that stage. This is unsafe after an intent has
already been written but publishing the staged final to `10_final` failed:
the staged copy is the transaction's only recoverable payload.

**Fresh reproduction**

1. Inject failure on `os.replace(..., final.v01.mp4)` after the intent exists.
2. Confirm the intent and
   `staging/final-imports/<hash>/source.mp4` both exist.
3. Remove the original external source and retry the same command.

```text
first failure: OSError("file publication gap")
pending before retry: true
staged source before retry: present

retry:
error_code: MEDIA_PROBE_FAILED
message: final source could not be copied into safe staging

pending after retry: true
staged source after retry: missing
validate:
ARTIFACT_ORPHAN staging/.transactions/<intent>.json
```

The retry destroys a valid pending transaction instead of recovering it or
at least preserving it. A different-source retry can likewise overwrite the
intent-bound stage before the stored hash conflict is checked.

**Required correction**

Inspect and validate a pending intent before any external copy. Recover from
the intent-bound staged or already-published destination bytes, and never
overwrite or remove them on a retry conflict/copy failure. Add file-publish
gap tests in addition to the existing event-publish gap test, including an
unavailable and a changed external source.

### I2 — A fabricated, non-committable intent can hide arbitrary formal orphans

**Files/lines**

- `ai_manga_workflow/kernel/store.py:1367-1424`
- `ai_manga_workflow/kernel/store.py:1434-1462`

The validator's “recoverable intent” check only requires non-empty command
and actor strings, list-typed `drafts`/`files`, canonical paths, and matching
file hashes. It does not require non-empty valid drafts, `expected_hashes`, or
any binding between an artifact-registration draft and the file
destination/hash.

**Fresh reproduction**

A manually written intent with:

```json
{
  "command_id": "fabricated-intent",
  "actor": "attacker",
  "drafts": [],
  "files": [{
    "source": "staging/fake/payload.bin",
    "destination": "episodes/ep001/10_final/unregistered.bin",
    "sha256": "<matching hash>"
  }]
}
```

caused both arbitrary files and the intent itself to be exempted:

```text
validate.ok: true
errors: []
warnings: []
```

The intent is not legitimate: `ProjectStore.commit` explicitly rejects files
without event drafts. This defeats the newly required error-level validation
for staging and versioned-root orphans.

**Required correction**

Use one strict intent validator shared by commit/recovery/validate. Require
the complete stored schema and prove every file spec is bound to a compatible
non-empty event draft, canonical artifact destination/hash, actor/command,
and locked expected facts. Impossible-to-commit intents must remain errors,
not orphan exemptions.

### I3 — A legitimate animatic pending transaction is reported as an orphan

**Files/lines**

- `ai_manga_workflow/services/storyboards.py:573-586`
- `ai_manga_workflow/services/storyboards.py:623-735`
- `ai_manga_workflow/kernel/store.py:1390-1424`
- `ai_manga_workflow/kernel/store.py:1434-1462`

The animatic build leaves `inputs.txt` in its project staging directory when
event publication fails after the formal output/report have moved. The
transaction intent correctly binds the output and report but not this scratch
file. Validation therefore reports a real, recoverable pending operation as
invalid.

**Fresh reproduction**

```text
inject event-log publication failure after animatic intent exists
pending transaction: true

remaining staging files:
staging/.transactions/<intent>.json
staging/ffmpeg/<run>/inputs.txt

validate error:
ARTIFACT_ORPHAN staging/ffmpeg/<run>/inputs.txt
```

The existing `test_animatic_recovers_publication_gap` passes because retry
eventually cleans the stage, but it does not validate the legitimate
intermediate pending state.

**Required correction**

Clean non-transactional scratch on every exit while preserving only
intent-bound recovery payloads. Add intermediate validation assertions for
animatic and rough-cut file/event publication gaps; a legitimate pending
transaction must not be misreported.

## Round 1 closure matrix

### I1 — Exact FINAL_GATE: closed

Fresh matrix:

```text
extra artifact:       rc 3 GATE_NOT_PASSED
duplicate final:      rc 3 GATE_NOT_PASSED
wrong segment scope:  rc 3 GATE_NOT_PASSED
stale final:          rc 3 GATE_NOT_PASSED
exact dry-run:        rc 0, event delta 0
exact current final:  rc 0 APPROVED
```

The check applies to PASS/non-PASS and dry-run.

### I2 — Delivery invalidation/re-review: closed

Fresh PASS replacement matrix after an existing delivery:

```text
PASS:
  delivery package/files STALE; phase/next-action FINAL_APPROVED
MINOR_FIX:
  delivery package/files STALE; final remains VALIDATED
  repair OPEN; phase/next-action FINAL_REVIEW
MAJOR_FIX:
  delivery package/files STALE; final SUPERSEDED
  repair OPEN; phase/next-action FINAL_REVIEW
REJECT:
  delivery package/files STALE; final SUPERSEDED
  repair OPEN; phase/next-action FINAL_REVIEW
```

Event-only rebuild reproduced each status exactly.

### I3 — Basic cleanup/orphan severity: direct case closed

- Invalid final probe leaves the project file/directory tree unchanged.
- A real unregistered staging file produces `ARTIFACT_ORPHAN` as an error and
  CLI exit 4.
- A successful complete E2E leaves no staging files.

The pending edge cases in findings I1–I3 above prevent overall closure.

### I4 — Exact MP4 final: closed

- Non-`.mp4` suffix is rejected with `INVALID_INPUT`.
- A Matroska container disguised as `.mp4` is rejected with
  `MEDIA_PROBE_FAILED`.
- A valid final registers exact `10_final/final.vNN.mp4`.

### I5 — Animatic dry-run: closed

The CLI option exists; focused verification confirms repeated deterministic
output and zero project-tree/event/registry/staging/pending mutation while
performing real preflight.

## Fresh verification

All pytest commands used `PYTHONDONTWRITEBYTECODE=1`, `-B`, and
`-p no:cacheprovider`.

```text
python -B -m pytest tests/test_delivery_e2e.py -q -p no:cacheprovider
13 passed in 86.30s

python -B -m pytest \
  tests/test_segments_storyboards_seedance.py::test_animatic_cli_dry_run_is_deterministic_and_read_only \
  -q -p no:cacheprovider
1 passed in 3.22s

python -B -m pytest tests/test_video_roughcut.py -q -p no:cacheprovider
26 passed in 105.21s

python -B -m pytest \
  tests/test_segments_storyboards_seedance.py::test_animatic_recovers_publication_gap \
  -q -p no:cacheprovider
1 passed in 2.16s

python -B -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<external-temp> python -B -m compileall -q \
  ai_manga_workflow tests
exit 0

python -I -B -c "<insert frozen candidate>; ai_manga_workflow.cli --help"
exit 0; complete 22-command surface
```

The full suite was not repeated in this independent round after the blocking
transaction defects were reproduced; the fix report records a fresh
`209 passed`, and the main agent stated it will run final full verification.

Additional checks:

- Delivery added-SRT, missing checksum, and mutated final were independently
  rejected in `validate`, same-command replay, and different-command reuse.
- All 18 legacy targets remain absent.
- Forbidden legacy imports: 0.
- Repository `.srt` files: 0.
- External integration import/name scan: 0.
- Git checkpoint: exit 128, not a Git repository.
- Ruff, compileall, help, and boundary scans passed.

Pytest assertion rewriting generated three `__pycache__` directories despite
the bytecode flags. They were moved to the recoverable external checkpoint
`C:\Users\qwert147\AppData\Local\Temp\codex-workflow-task5-review2-generated-pycache-20260724-0708`;
the frozen candidate was restored to `pycache=0`, `pyc=0`.

## Acceptance

Task 5: **not acceptable**  
Complete project: **not deliverable**

Fix all three Important pending-transaction findings and perform another
independent review. PASS still requires 0 Critical and 0 Important.
