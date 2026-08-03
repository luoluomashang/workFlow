# Task 5 independent final review — round 4

## Review target

- Frozen candidate:
  `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task5-review4\task-5-head-review4`
- Supplied fingerprint:
  `7809852db897a2c2fb2b8ad59e1b112719d438f8cd6f96021ecf8889db178568`
  (`files=104`, excluding `__pycache__`/`*.pyc`)
- Reviewed only against the round-4 acceptance scope and
  `.superpowers/sdd/task-5-main-closure.md`.
- The candidate was reviewed read-only. The one adversarial probe used an
  automatically removed system temporary project. No source/test file was
  changed, no subagent was dispatched, and Git was not used.

## Verdict

**FAIL**

- Critical: **0**
- Important: **1**
- Minor: **0**

Task 5 is **not acceptable** and the full project is **not deliverable** while
the Important transaction-integrity defect below remains.

## Important finding

### 1. A complete artifact record can bind a file whose declared version does not match its formal path

The round-4 hardening correctly requires the exact `ArtifactRecord` field set,
constructs the dataclass, matches `aggregate_id` to `artifact_id`, validates
the owner type, positive integer version, hash, byte size, status, and other
record fields (`ai_manga_workflow/kernel/store.py:438-507`). It also verifies
that the owner exists (`store.py:723-765`) and compares the bound payload's
actual byte size (`store.py:692-701`).

However, `record.version` is checked only for being an integer greater than
zero (`store.py:468-469`). Independently, `_prepared_paths` only requires that
some path component contain a syntactic `.vNN` marker
(`store.py:315-383`, especially `store.py:359-366`). No code compares the
version encoded in the bound `relative_path` with `record.version`.

A fresh disposable-project probe used a complete, otherwise valid
`ArtifactRecord` with:

```text
artifact_type = FINAL_VIDEO
owner_type / owner_id = episode / ep001
version = 99
relative_path = episodes/ep001/10_final/final.v01.bin
sha256 = exact payload hash
byte_size = exact payload size
status = DRAFT
aggregate_id = artifact_id
```

The staged and formal files contained the exact bound bytes. The result was:

```text
pending_accepted = True
validate_ok = True
errors = []
```

This violates the explicit round-4 requirement that the artifact version and
path match. It also allows a fabricated pending transaction to exempt both its
staging payload and its formally versioned destination from orphan reporting,
then potentially publish registry metadata whose version disagrees with the
immutable filename. Version allocation, duplicate-version detection, and
operator recovery can therefore reason about a different version than the
filesystem actually contains.

Required correction: file-bearing `ARTIFACT_REGISTERED` validation must compare
the record's version to the version represented by its canonical destination.
The comparison needs to cover the repository's explicitly allowed canonical
version-one special paths as well as ordinary `.vNN` files/directories. Add an
existing-suite regression that proves a mismatched complete record is rejected
by initial commit, pending recovery, and `validate`.

## Round-4 acceptance matrix

| Requirement | Result | Evidence |
|---|---|---|
| Exact complete `ArtifactRecord` required | PASS | `_artifact_from_draft` requires the exact dataclass field set and constructs `ArtifactRecord`; the existing minimal-record negative test passes. |
| `aggregate_id`, owner existence, SHA-256, byte size, canonical path, allowed status | PASS | Code inspection at `store.py:438-507`, `642-701`, and `723-765`; relevant existing tests pass. |
| Artifact version matches its formal path | **FAIL** | Fresh `version=99` / `final.v01.bin` probe is accepted by both `pending_transaction` and `validate`. |
| Valid artifact transaction recovery | PASS | Full `tests/test_kernel.py` passes inside the 76-test focused run. |
| `AGENT_RUN_RECORDED` task-packet and project-init recovery | PASS | Full `tests/test_kernel.py` passes; binding branches remain present at `store.py:515-526` and `636-691`. |
| Final publication-gap recovery, including changed/missing external source | PASS | Full `tests/test_delivery_e2e.py` passes. |
| Animatic publication-gap recovery and scratch cleanup | PASS | `test_animatic_recovers_publication_gap` passes. |
| Rough-cut/three-writer publication-gap recovery | PASS | `test_three_writers_recover_publication_gap_and_replay_exactly` passes. |
| Round-2 final pending, strict intent, animatic scratch findings | PASS except for the narrower version/path integrity defect above | Existing focused regressions pass; the new complete-record mismatch remains outside their assertions. |
| Round-1 five findings | No regression observed | Task 5 E2E and the targeted Task 3/4 recovery tests pass; the main-agent supplied fresh full suite is `213 passed`. |

## Fresh verification

Focused functional run:

```text
PYTHONDONTWRITEBYTECODE=1
PYTHONPYCACHEPREFIX=<external-temp>
python -B -m pytest \
  tests/test_delivery_e2e.py \
  tests/test_kernel.py \
  tests/test_segments_storyboards_seedance.py::test_animatic_recovers_publication_gap \
  tests/test_video_roughcut.py::test_three_writers_recover_publication_gap_and_replay_exactly \
  -q -p no:cacheprovider

76 passed in 178.66s
```

Static/interpreter checks:

```text
python -B -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<external-temp> \
  python -B -m compileall -q ai_manga_workflow tests
exit 0

python -I -B -c "<insert frozen candidate>; ai_manga_workflow.cli --help"
exit 0; complete 22-command surface
```

Boundary checks:

- Forbidden legacy-name scan: no matches.
- Repository `.srt` file scan: no files.
- External integration import/name scan: no matches.
- Candidate final state: `files=104`, `pycache=0`, `pyc=0`.

The full suite was not repeated, as authorized. The main-agent closure records
the fresh final result `213 passed in 363.35s`; the 76-test independent run
above is the round-4 regression evidence.

## Acceptance

- Task 5: **not acceptable**
- Full project: **not deliverable**
- Re-review condition: enforce and test exact `ArtifactRecord.version` ↔
  canonical `relative_path` version agreement, then freeze a new candidate.
