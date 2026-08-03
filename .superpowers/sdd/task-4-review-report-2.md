# Task 4 final independent review

## Verdict

- Specification compliance: **MAJOR_FIX**
- Code quality: **MAJOR_FIX**
- Critical: **0**
- Important: **2**
- Minor: **1**
- Ready to enter Task 5: **NO**
- Immutable diff SHA-256: `BE200D79B150C1B74F40C30A0A7657B69118A9D167ACCA8551B8E24190421C48` (independently verified)
- Frozen candidate: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task4-review2\task-4-head-review2-clean`
- Task 3 baseline: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review3\task-3-head-review3-clean`

The second-round candidate closes the four Critical findings and most of the
remaining first-round findings with substantive code and adversarial tests.
It is not yet acceptable because two normal public workflows can still produce
or affirm false state:

1. an existing CapCut package containing a newly added undeclared `.srt`, or an
   existing import with a tampered registered frame, is returned as successful
   by idempotent/replay paths; and
2. repeating an exact valid gate PASS with a new command leaves multiple
   current approvals and permanently blocks the downstream consumer.

## Findings

### Critical

None.

### Important 1 — Output-integrity validation is bypassed by idempotent CapCut and import paths

Relevant implementation:

- `ai_manga_workflow/services/media.py:540-592`
- `ai_manga_workflow/services/postproduction.py:853-897`
- `ai_manga_workflow/services/postproduction.py:1002-1047`
- `ai_manga_workflow/kernel/store.py:910-924, 941-972`

The new CapCut build path correctly creates an exact staged allowlist, registers
every generated file, and hashes all declared payload files. However, neither
return-existing path validates the complete current package:

- committed-command replay calls `restore_committed_command`, which verifies
  registered files but does not enumerate the package directory for undeclared
  files or `.srt`;
- different-command/same-semantic idempotence checks only the
  `CAPCUT_PACKAGE` artifact's `package_manifest.json`, not the registered
  `CAPCUT_PACKAGE_FILE` set or actual directory allowlist.

Generic `ProjectStore.validate()` treats an undeclared file as an orphan
warning, so its `ok` property remains true. The strict `.srt` check at build
time therefore does not protect replay, reuse, or later validation.

Independent reproduction using the real public two-segment fixture:

```text
build and approve both real imported segment videos
build and approve rough cut/report
build package.v01
write package.v01/subtitles.srt

extra_srt_exists: true
store.validate().ok: true
warning: ARTIFACT_ORPHAN .../package.v01/subtitles.srt
same-command capcut replay: SUCCESS, original package artifact returned
different-command/same-semantic capcut build: SUCCESS, original package returned
```

The analogous import idempotence path finds the same raw hash and returns the
current raw/review/frame IDs without rehashing any of them:

```text
import valid A/V
replace the registered first-frame JPEG with arbitrary bytes
video-import same source under a different command:
SUCCESS, original RAW_VIDEO artifact returned
store.validate().ok: false
```

This leaves first-round Important 1 only partially closed. Creation-time
registration and commit-time locks are fixed, but the package/import can still
be affirmed as successful after their formal evidence no longer matches.
The SRT case also violates the explicit “reject any `.srt` anywhere in the
package” boundary.

Minimum fix:

- Add one canonical CapCut-package validator that:
  - resolves the canonical package root;
  - parses and rehashes the registered manifest;
  - requires the exact declared filename set;
  - requires the exact current `CAPCUT_PACKAGE_FILE` artifact set;
  - checks every size and SHA-256; and
  - rejects `.srt` and undeclared directories/files.
- Call it before both committed replay and different-command semantic reuse.
- Make project validation report extra files beneath a registered package root
  as errors, not generic orphan warnings.
- In same-hash import reuse, rehash and cross-check the raw, review, first
  frame, last frame, and any current review note before returning success.

Required tests:

- After a valid package, add `.srt`, add another undeclared file, remove a
  declared file, and mutate every declared file in turn. Same-command replay,
  different-command semantic reuse, and `validate` must all reject.
- Tamper each formal video-review artifact, then retry the same source with a
  different command. It must return a stable hash/missing error, not success.

### Important 2 — Repeating an exact PASS creates multiple current approvals and blocks rough cut/CapCut

Relevant implementation:

- `ai_manga_workflow/services/approvals.py:315-353, 468-539`
- `ai_manga_workflow/services/postproduction.py:255-287`
- `ai_manga_workflow/services/postproduction.py:772-789`

`record_approval` permits a second `PASS` with a different command ID over the
same exact gate, scope, artifacts, and hashes. It records another `APPROVED`
fact without superseding or staling the prior current approval.

Both Task 4 consumers require `len(approvals) == 1`. Consequently an ordinary
repeat review with a new command turns a fully approved segment into a
permanent `GATE_NOT_PASSED` state. The same pattern exists for
`ROUGH_CUT_GATE` and can block CapCut.

Independent reproduction:

```text
first exact segment VIDEO_GATE PASS: APPROVED
second exact PASS with a new command: APPROVED
current APPROVED VIDEO_GATE records: 2
roughcut-build:
GATE_NOT_PASSED: segment VIDEO_GATE approval is missing, stale, or not exact
```

This does not violate hash exactness, but it breaks the required readiness and
single-current-fact behavior under a supported user action.

Minimum fix:

- Preferably make a new gate decision atomically supersede/stale the prior
  current decision for the same gate/scope and populate the existing
  supersession semantics; or
- deterministically treat multiple byte-identical exact PASS facts as one
  equivalent authorization while still rejecting conflicting facts.

Required tests:

- Repeat exact `VIDEO_GATE PASS` and `ROUGH_CUT_GATE PASS` with new command
  IDs. There must be one effective current authorization, and rough cut/CapCut
  must remain usable.
- Repeat with a changed artifact/hash and prove the prior approval becomes
  stale and cannot authorize downstream work.

### Minor 1 — One related regression file was modified outside the explicit authorized-file list

The Task 4 brief authorizes changes to `tests/test_video_roughcut.py` and
`tests/helpers.py`, but the candidate also changes
`tests/test_discussion_and_stages.py`. The changes correct obsolete gate
expectations and add a relevant regression, so they are technically sound, but
the scope exception was not separately approved. Either obtain approval for
this related test update or move the new focused coverage into the authorized
Task 4 test file and preserve the prior-file contract.

## First-round closure matrix

| Review-1 finding | Status | Final-review evidence |
| --- | --- | --- |
| C1 — semantic replay and publication-gap recovery | **CLOSED** | All three writers bind complete semantic payloads, stable UUID5 IDs/times, reconstruct pending drafts/files, and recover after formal moves. Focused crash/replay test passes. |
| C2 — import probe/hash/copy TOCTOU and incomplete locks | **CLOSED** | Import copies first, probes/hashes staged bytes, locks the entire Seedance manifest, task inputs, approvals/event log, repair/current facts, and formal prior evidence. |
| C3 — VIDEO_GATE/repair/stage bypass | **CLOSED** | Non-segment VIDEO_GATE is rejected; segment video review prepare/complete works; repair records rejected version/hash and requires changed higher-version raw plus exact review. |
| C4 — rough/CapCut current-fact commit revalidation | **CLOSED** | Rough cut and CapCut bind event log, exact evidence, approval hashes, reports, media files, and commit-time expected hashes; injected commit-window changes conflict. |
| I1 — formal files and package manifest | **PARTIAL / OPEN** | Frames, reports, and package files are now registered and creation-time manifests are complete, but replay/reuse accepts added SRT/undeclared files and same-hash import accepts tampered review evidence. |
| I2 — one-current rough/package semantics | **CLOSED** | Same semantic build returns the single current artifact; revised facts version and invalidate through dependencies. |
| I3 — media-tool parameters and errors | **CLOSED** | Supplied FFmpeg/ffprobe paths flow through all operations; launch/nonzero/malformed results map to stable media errors. |
| I4 — real two-segment test | **CLOSED** | The fixture uses public segment-plan, storyboard, animatic, Seedance package, import, and gate services for both segments; no direct artifact/status event fabrication remains. |
| I5 — unsafe command staging path | **CLOSED** | Raw command IDs are hashed into category-bounded staging roots. |
| M1 — unusable MediaProbe metadata | **CLOSED** | Non-finite/non-positive duration, unusable stream metadata, and multiple stream layouts are rejected. |
| M2 — missing CapCut timing | **CLOSED** | `segment_order.json` contains time range, target duration, and probed duration, all covered by the payload manifest. |

## Positive verification

The supplied fresh evidence was:

```text
Full suite: 195 passed in 213.92s
Affected-file Ruff: passed
compileall: passed
```

Independent frozen-candidate run:

```text
python -m pytest tests/test_video_roughcut.py -q --tb=short
26 passed in 90.65s
```

Independent adversarial runs additionally confirmed the two findings above.
The immutable diff hash was rechecked and matched exactly.

## Safety boundary

The affected production code remains a local file-based workflow:

- no external generation, editing, Seedance, CapCut, publishing, login,
  upload/download, polling, or account API/SDK;
- no independent TTS pipeline;
- no GUI, browser automation, or database;
- local FFmpeg/ffprobe subprocesses only.

The only runtime `.srt` reference is the intended strict package rejection.
That boundary is correctly designed, but Important 1 shows the rejection is not
enforced on existing-package validation/replay.

## Final conclusion

**MAJOR_FIX.** Task 4 is close, and all first-round Critical findings are
closed, but it does **not** yet satisfy the condition for entering Task 5.
Close both Important findings with focused adversarial tests, rerun the focused
and full suites, and freeze a new review candidate.

No frozen candidate source was modified. Only this requested second-round
review report was written in the shared workspace.
