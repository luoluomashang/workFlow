# Task 4 independent code review

## Verdict

- Specification compliance: **MAJOR_FIX**
- Code quality: **MAJOR_FIX**
- Critical: **4**
- Important: **5**
- Minor: **2**
- Immutable diff SHA-256: `BA0EFA7EBDC98957253388E7CDF0BC0CD643D21BD8023CA4F8334075149290BF` (independently verified)
- Frozen candidate: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task4-review1\task-4-head-review1-clean`
- Task 3 baseline: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review3\task-3-head-review3-clean`

The five focused tests pass, but the implementation does not meet Task 4's
truthfulness, replay/recovery, gate, hash-lock, or single-current contracts.
Several acceptance paths can report success while the event projection or
packaged bytes are not the facts that were probed, reviewed, or approved.

## Critical findings

### Critical 1 — Task 4 command replay and publication-gap recovery are not semantic or recoverable

Relevant implementation:

- `ai_manga_workflow/services/media.py:71-72, 93-99, 131-136`
- `ai_manga_workflow/services/postproduction.py:74-82, 104-108, 112-143`

`video-import` replay checks only that an old command has a `RAW_VIDEO` event
and the same actor. It does not compare segment ID, source hash, current task,
or any other semantic payload. `roughcut-build` likewise checks only the actor,
not episode, binaries, or the ordered approved input set. `capcut-package` has
no committed-command replay branch at all.

All three writers construct event facts with `uuid.uuid4()` and `utc_now()`.
After a publication gap, independently reconstructing the same operation
therefore creates different drafts and conflicts with the stored transaction
intent. This directly violates the required deterministic reconstruction and
same-command recovery contract.

Independent reproductions on pytest temporary projects:

```text
video-import same command, red source then different blue source:
CHANGED_REPLAY 0 0 same_artifact=True error=None

roughcut-build same command, valid ffmpeg then --ffmpeg-bin definitely-not-ffmpeg:
ROUGH_CHANGED_REPLAY 0 0 same_artifact=True error=None

capcut-package exact same command:
CAPCUT_SAME_COMMAND_REPLAY 0 5 CONFLICT

video-import crash after formal moves but before event publication:
first OSError
pending transaction: true
retry: CONFLICT: retry does not match transaction intent
```

Minimum fix:

- Persist and compare a complete semantic command payload for every service.
- Derive artifact IDs, version destinations, and recovery-stable timestamps
  deterministically from the independently reconstructed operation.
- Add explicit committed replay and pending recovery to all three commands.
- Reconstruct drafts, files, input facts, and expected hashes from current
  authoritative facts; do not use the pending intent as the operation's
  specification.

Required tests:

- Same command/exact payload returns the identical result and creates no new
  event or version for each command.
- Changed source, segment, episode, actor, binary, or current input set conflicts.
- Inject failure after intent write, after each formal move, and immediately
  before event publication; exact retry recovers, while changed facts reject
  atomically.

### Critical 2 — Import has a probe/hash/copy TOCTOU and does not lock the complete Seedance/storyboard input set

Relevant implementation:

- `ai_manga_workflow/services/media.py:100-110`
- `ai_manga_workflow/services/media.py:121-136`

The service probes the external source, hashes the external source, and only
then copies it. It never hashes the staged copy against `source_hash`; the
`RAW_VIDEO` event records the pre-copy source hash. A source change between
hash and copy publishes different bytes under the old hash.

The commit locks only the registered `SEEDANCE_TASK` file path. It does not
lock the full formal package manifest, current storyboard facts, or review
inputs that `precheck_seedance_package` validated before the long copy/frame
extraction window.

Independent source-race reproduction, changing the source in the `copy2`
boundary:

```text
IMPORT_SOURCE_TOCTOU
committed=True
registered_matches_file=False
store.validate().ok=False
```

The command returned success and published an immediately invalid registered
artifact.

Minimum fix:

- Copy into a unique safe staging directory first; probe and hash only that
  immutable staged copy.
- Rehash every staged formal file before draft construction and again through
  the transaction file specifications.
- Lock and recheck the exact current Seedance aggregate, all of its formal file
  hashes, its current storyboard/approval inputs, and repair/current-segment
  facts inside the commit lock.

Required tests:

- Mutate/replace the source between probe, hash, and copy.
- Mutate each Seedance package file and storyboard/approval fact after preflight
  but before commit.
- Every case must publish zero Task 4 events/formal artifacts and leave the
  prior phase/current IDs unchanged.

### Critical 3 — VIDEO_GATE and video repair can bypass the required segment-only new-version lifecycle

Relevant implementation:

- `ai_manga_workflow/services/approvals.py:70-87`
- `ai_manga_workflow/services/approvals.py:275-334`
- `ai_manga_workflow/services/approvals.py:346-423`
- `ai_manga_workflow/services/stages.py:16-35, 347-373`

Three independent defects break the lifecycle:

1. The exact-current check runs only when `scope_type == "segment"`; there is no
   rejection for another scope. Existing episode-to-segment artifact allowance
   lets an episode-scoped `VIDEO_GATE PASS` succeed.
2. `repair-submit` accepts any current artifact in scope. It does not require a
   newly imported `RAW_VIDEO` version or a different ID/hash from the rejected
   video. The old unchanged raw can be submitted and then passed to verify the
   repair.
3. `video_review` is declared as a stage, but the segment-stage whitelist omits
   it. Segment preparation is rejected, while episode preparation cannot find
   segment-owned `RAW_VIDEO`/`VIDEO_REVIEW` inputs. The stage is unusable.

Independent reproductions:

```text
VIDEO_REVIEW_STAGE
exit=2 INVALID_INPUT "only storyboard production stages use segment scope"

EPISODE_VIDEO_GATE
exit=0 approval=APPROVED
episode_phase=VIDEO_PRODUCTION
segment_phase=VIDEO_IMPORTED

UNCHANGED_REPAIR
repair-submit exit=0
VIDEO_GATE PASS exit=0
repair_status=VERIFIED
RAW_VIDEO versions=1
```

Minimum fix:

- Reject `VIDEO_GATE` unless scope is exactly the target segment.
- Permit `video_review` only at segment scope and bind only the active current
  raw/review pair plus current storyboard/task context.
- Record the rejected raw ID/hash/version in the repair.
- Require repair submission to contain a newly imported higher-version raw and
  its exact review; a later PASS must review that submitted pair.

Required tests:

- Episode/project VIDEO_GATE rejection.
- Usable prepare/complete `video_review` segment workflow.
- Submission of the old raw, same hash under another ID, review-only artifact,
  unrelated artifact, or pre-repair artifact must fail.
- Two segments must retain independent approvals and repair state.

### Critical 4 — Rough-cut and CapCut commits do not revalidate the approved facts they claim to bind

Relevant implementation:

- `ai_manga_workflow/services/postproduction.py:42-71`
- `ai_manga_workflow/services/postproduction.py:74-108`
- `ai_manga_workflow/services/postproduction.py:112-143`

`_video_inputs` rehashes raw videos once before FFmpeg, but `roughcut-build`
commits without `expected_hashes` or a locked expected-state check. Its
`ROUGH_CUT` dependency list contains raw IDs/hashes only; it omits the exact
`VIDEO_GATE` approval facts and review artifacts required by the brief.
Approval status, current IDs, repair state, segment order, and raw bytes can
change during normalization without being checked inside the commit lock.

`capcut-package` checks only that one approved `ROUGH_CUT_GATE` exists and that
one current rough artifact exists. It does not prove the approval reviewed
that rough ID/hash, does not rehash the rough cut before or after copy, and
commits with no expected hashes/state. The same applies to copied raw clips.

Independent reproductions:

```text
roughcut raw mutated by an injected hook immediately before store.commit:
ROUGH_INPUT_TAMPER_AT_COMMIT committed=True validate_ok=False

approved rough-cut bytes appended after ROUGH_CUT_GATE PASS:
CAPCUT_ACCEPTS_TAMPERED_ROUGH exit=0 artifact_id=<new CAPCUT_PACKAGE>
```

Minimum fix:

- Capture the exact ordered segments, active raw/review IDs and hashes,
  current segment phases, exact current VIDEO_GATE approval IDs/hashes/status,
  blocking repair set, and project resolution as expected transaction facts.
- Revalidate those facts under the project lock and use all file hashes in
  `expected_hashes`.
- Bind raw, review, approval/gate fact, and run-report facts to the rough-cut
  artifact.
- Require the one current `ROUGH_CUT_GATE PASS` to review the exact current
  rough artifact and rehash it under lock before packaging.
- Rehash every copied package file and compare it with its locked source.

Required tests:

- Change every raw/review/approval/repair/order/project-resolution fact in the
  FFmpeg-to-commit window.
- Change the rough approval, rough bytes, or any approved raw in the
  CapCut copy-to-commit window.
- All cases must fail before event publication and create no successful rough
  or package artifact.

## Important findings

### Important 1 — Review frames, rough-cut report, and CapCut payload are not completely registered or hash-bound

Relevant implementation:

- `ai_manga_workflow/services/media.py:125-136`
- `ai_manga_workflow/services/postproduction.py:103-108`
- `ai_manga_workflow/services/postproduction.py:123-142`

The imported first/last frames are formal `PreparedFile`s but have no artifact
records. `VIDEO_REVIEW` names them without recording their hashes. The
`roughcut_run.vNN.json` report is moved formally but is not registered and is
not an input to `ROUGH_CUT_GATE`.

For CapCut, only `package_manifest.json` is registered. `locked_hashes.json`
contains hashes only for media, not for `segment_order.json`, `edit_notes.md`,
`import_checklist.md`, or the manifest. `package_manifest.json` contains a list
of names, not a complete per-file hash manifest, and its list is calculated
before the manifest itself exists. The builder also accepts arbitrary
pre-existing non-SRT files in its command staging directory.

Independent frame-tamper reproduction:

```text
first review JPEG replaced with arbitrary bytes
VIDEO_GATE PASS exit=0 approval=APPROVED
store.validate().ok=True
orphan JPEG warnings=2
```

Thus both approval and validation ignore the changed review evidence.

Minimum fix and test:

- Register the review frames and run report, or register a strict aggregate
  manifest whose artifact hash transitively covers every formal file.
- Make VIDEO_GATE require the exact current raw, machine review, both frame
  hashes, and any submitted specialist review note required by the workflow.
- Build CapCut from an exact allowlist and include SHA-256/size for every
  payload file. Reject undeclared files and all `.srt` paths.
- Tampering, adding, or removing any formal file must make gate/package
  creation and `store.validate()` fail.

### Important 2 — Rough cuts and CapCut packages do not preserve one-current semantics

Relevant implementation:

- `ai_manga_workflow/services/postproduction.py:85-108`
- `ai_manga_workflow/services/postproduction.py:120-142`

Neither builder supersedes or stales a prior current artifact. Two different
command IDs with unchanged inputs create two `VALIDATED` rough cuts. CapCut
then deadlocks on its own `len(cuts) != 1` check. Distinct CapCut commands
similarly accumulate multiple current package artifacts.

Independent reproduction:

```text
roughcut-build rough-a: exit=0
roughcut-build rough-b: exit=0
current ROUGH_CUT artifacts: 2, versions [1, 2]
```

Minimum fix and test:

- Exact same semantic inputs should either return the current artifact or
  create a new immutable version while atomically superseding the old current.
- Revised inputs must create the next immutable version, stale only actual
  downstream dependents, and leave exactly one current artifact/package.
- Test same-input and revised-input builds, old-byte immutability, current
  uniqueness, approval staleness, and recoverable CapCut continuation.

### Important 3 — Passed media-tool parameters and stable FFmpeg errors are not honored

Relevant implementation:

- `ai_manga_workflow/services/media.py:75-82`
- `ai_manga_workflow/services/postproduction.py:34-39, 42-74`

`build_roughcut(..., ffprobe_bin=...)` calls `_video_inputs`, which invokes
`probe_media(path)` with the hard-coded default rather than the supplied
binary. `_run` and `_extract_frame` do not catch `OSError`/missing executable,
so a missing binary escapes as `INTERNAL_ERROR` instead of `FFMPEG_FAILED`.
Import frame extraction also hard-codes `ffmpeg`.

Minimum fix and test:

- Thread the supplied binaries through every probe/extraction/normalization/
  concat call.
- Convert launch failures and invalid outputs to the specified stable media
  errors.
- Use local shim executables to prove the supplied paths are used, and test
  missing/nonzero/malformed binaries without publishing state.

### Important 4 — The claimed two-segment end-to-end test bypasses the production paths

Relevant tests:

- `tests/helpers.py:419-426`
- `tests/test_video_roughcut.py:112-140`
- `tests/test_video_roughcut.py:143-165`

`two_segment_project` simply returns the one-segment fixture. The playable
rough-cut test injects `seg-002`, `RAW_VIDEO`, and `VIDEO_REVIEW` directly with
`store.commit`, sets `active_approved_video_artifact_id` and
`VIDEO_APPROVED` before approval, and never creates seg-002 through the normal
segment plan, storyboard, Seedance package/precheck, or `video-import` paths.

Minimum fix and test:

- Build an actual two-segment plan through normal approved Task 3 services.
- For both segments, create/approve storyboard facts, build and precheck a
  Seedance package, import real local A/V through `video-import`, and pass the
  exact segment VIDEO_GATE.
- Assert concat order from distinguishable media, audio presence, all input
  bindings, one current artifact per segment, and a valid store without direct
  event fabrication.

### Important 5 — Unsanitized command IDs can write outside the intended staging root before commit rejects them

Relevant implementation:

- `ai_manga_workflow/services/media.py:121-130`
- `ai_manga_workflow/services/postproduction.py:86-99`
- `ai_manga_workflow/services/postproduction.py:121-138`

Each service appends raw `command_id` to a filesystem path before validation.
An absolute value or `..` components can cause `mkdir`, copy, JSON writes, or
FFmpeg output outside the command's staging root. `ProjectStore` may reject
the prepared source later, but the external writes have already occurred.

Minimum fix and test:

- Derive staging directory names from a fixed hash/UUID5 of the command ID, or
  validate a canonical single safe path component before any filesystem work.
- Test absolute paths, drive-qualified paths, separators, `..`, reserved
  names, and collisions; no file may appear outside the exact staging root.

## Minor findings

### Minor 1 — MediaProbe accepts insufficiently usable metadata

`probe_media` selects the first video/audio streams but does not validate a
finite positive duration, nonzero dimensions, usable codecs, or positive audio
sample rate. `NaN` duration can bypass the tolerance comparison. Validate
finite/positive fields and reject malformed/multiple unsupported stream
layouts with `MEDIA_PROBE_FAILED`.

### Minor 2 — CapCut order data omits the required timing information

`segment_order.json` records only `segment_id` and `order`. The approved design
requires segment order **and time information**. Include locked
`time_range`/target or probed duration fields and cover them with the complete
package manifest.

## Safety boundary

The changed Task 4 production code remains local-file based. The affected-code
scan found:

- no Seedance, CapCut, image-generation, publishing, login, upload/download,
  polling, or other external API/SDK integration;
- no TTS, GUI, browser automation, or database integration;
- no SRT generation or copy pipeline; the only `.srt` code occurrence is the
  intended CapCut rejection check;
- only local `ffmpeg`/`ffprobe` subprocess execution.

This boundary is correct, but it does not offset the workflow-truthfulness
defects above.

## Verification reviewed

Supplied fresh evidence:

```text
Task 4 focused: 5 passed
Task 3 regression: 57 passed
Full suite: 174 passed
Affected Ruff: passed
compileall: passed
```

Independent read-only review:

```text
Immutable diff SHA-256: verified exact
Changed-payload import replay: incorrectly accepted
Changed-binary rough replay: incorrectly accepted
CapCut same-command replay: conflict instead of replay
Import publication-gap retry: conflict
Import source TOCTOU: committed invalid artifact
Episode VIDEO_GATE: incorrectly approved
Unchanged repair: incorrectly verified with one raw version
video_review segment stage: unusable
Tampered review frame: VIDEO_GATE incorrectly passed
Rough commit-time raw tamper: committed
Tampered approved rough: CapCut package incorrectly built
Repeated rough build: two current artifacts
```

No frozen candidate source was modified. Only this requested review report was
written in the shared workspace.

## Final conclusion

**MAJOR_FIX.** Task 4 must not be accepted until all Critical findings and the
Important single-current/formal-file/test-path defects are fixed and covered
by adversarial recovery tests. The current green suite demonstrates the happy
path only and does not establish the approved Task 4 contract.
