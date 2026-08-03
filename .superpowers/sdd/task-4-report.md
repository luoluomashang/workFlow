# Task 4 implementation report

## RED

`python -m pytest tests/test_video_roughcut.py -q` initially ran against the
Task 1–3 code and failed as intended: both new CLI commands were absent, so
`video-import` and `roughcut-build` returned `INVALID_INPUT` (exit 2) instead
of the asserted media/gate errors. The test media was generated with the local
`ffmpeg` binary in pytest temporary directories only.

## GREEN

Implemented the local-only media import, per-segment `VIDEO_GATE` transition,
repair binding, FFmpeg normalization/concat rough cut, and deterministic CapCut
handoff. Test-only A/V files are made with the installed local `ffmpeg` in
pytest temporary directories; no production fixture claims an external
generation, CapCut, or TTS action occurred.

Focused coverage in `tests/test_video_roughcut.py` now verifies:

- silent input rejection, successful A/V import, and no automatic approval;
- duration rejection with no event publication and same-hash idempotence;
- rough-cut preflight rejection before FFmpeg;
- two real A/V inputs normalize and concatenate into a nonempty playable rough
  cut, then produce a no-SRT CapCut package with locked hashes; and
- `VIDEO_GATE MINOR_FIX` → new import → repair submission → exact segment PASS
  lifecycle.

## Verification evidence

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_video_roughcut.py -q` | `5 passed` |
| `python -m pytest tests/test_segments_storyboards_seedance.py -q` | `57 passed` |
| `python -m pytest tests/test_kernel.py tests/test_discussion_and_stages.py -q` | `112 passed` |
| `python -m pytest -q` | `174 passed in 139.06s` |
| affected-file `python -m ruff check …` | `All checks passed!` |
| `python -m compileall -q ai_manga_workflow` | success |

The boundary scan found no API/SDK, upload, polling, login, or SRT pipeline.
Its only matches were the intentional `.srt` rejection in the CapCut package
builder and an existing Seedance operator instruction prohibiting independent
TTS.

## Concerns / follow-up coverage

The focused suite covers representative atomic failure, idempotence, repair,
real FFmpeg, and handoff paths. It does not yet inject a publication-gap crash
at every Task 4 commit point, nor enumerate every malformed/no-video/tampered
task-packet permutation from the wider acceptance list. Those cases should be
expanded before treating Task 4 as exhaustive adversarial recovery coverage.

## Review repair RED (2026-07-24)

Added independent regressions for all 11 findings in
`task-4-review-report-1.md`, and replaced the direct-event two-segment helper
with a fixture that uses the public Task 3 stage, approval, storyboard,
animatic, and Seedance-package services.

Fresh RED command:

```text
python -m pytest tests/test_video_roughcut.py -q --tb=short
4 passed, 16 failed in 66.93s
```

The failures reproduced the reviewed root causes:

- changed-payload import replay was accepted and publication facts were not
  semantically compared;
- source mutation at the copy boundary registered bytes under the old hash;
- episode-scoped `VIDEO_GATE` passed, segment `video_review` was unusable, and
  unchanged repair evidence was accepted;
- a raw-video mutation immediately before rough-cut commit still published;
- review frames and rough-cut reports were not registered;
- repeated rough-cut builds left multiple current artifacts;
- the import frame-extraction binary was not injectable or mapped to a stable
  media error;
- the public two-segment path lacked the active Task 3 bindings asserted by
  the Task 4 test;
- raw `command_id` values escaped/corrupted the intended staging namespace;
- non-finite/zero/codec-less probe metadata was accepted; and
- CapCut order/report evidence omitted required timing and registered facts.

## Review repair GREEN (2026-07-24)

### Unified transaction and recovery design

The three Task 4 writers now share the same recovery properties:

- raw `command_id` is never a path; SHA-256-derived staging names stay beneath
  their exact category root;
- external video bytes are copied into safe staging before any probe/hash;
- artifact IDs are UUID5-derived and timestamps are deterministically derived
  from project/operation/command facts;
- each artifact stores a complete semantic command payload and fingerprint;
- committed replay compares actor, scope, source/tool arguments, and the full
  authoritative input set before restoring the exact result;
- pending recovery independently reconstructs drafts, file mappings, expected
  hashes, and deterministic destinations from the current project facts and
  supplied command rather than using transaction intent as the operation
  specification; and
- the event-log hash plus every formal input hash is passed through
  `expected_hashes`, so approval/order/repair/project changes or file changes
  in a long media operation's commit window conflict under the project lock.

An integration test injects a real `OSError` while `ProjectStore.commit` is
replacing `events/workflow.jsonl`, after the formal import, rough-cut, and
CapCut files have moved. Each command leaves zero command events, then recovers
on the exact retry and replays without another event or version.

### Finding closure

1. **Critical 1 — closed.** Import, rough-cut, and CapCut use complete semantic
   replay, UUID5 IDs, stable times, explicit committed replay, and independent
   pending recovery. Changed import bytes and changed FFmpeg arguments conflict.
2. **Critical 2 — closed.** Import copies first, then probes/hashes staged
   bytes. It locks the registered Seedance aggregate, every package file,
   every task input artifact, current storyboard approvals, current segment,
   and repair facts. Source-race and package mutation tests publish no false
   artifact.
3. **Critical 3 — closed.** `VIDEO_GATE` rejects non-segment scope and requires
   the current raw, machine review, first frame, last frame, and any current
   specialist note. `video_review` is usable only at segment scope with bounded
   raw/review/frame/task/storyboard inputs. Video repairs record rejected
   ID/hash/version and accept only a changed higher-version raw plus its exact
   review; PASS reviews the submitted pair and complete current evidence.
4. **Critical 4 — closed.** Rough-cut locks ordered segment, project
   resolution, raw/review/frame/note, exact gate approval, repair, and event
   facts. CapCut requires an approval over the exact current rough/report pair
   and rehashes all copied inputs. Commit-window raw, package, and rough
   mutations conflict before Task 4 event publication.
5. **Important 1 — closed.** First/last frames and rough-cut run reports are
   registered artifacts. The rough/report cross-bind IDs/hashes and enter
   `ROUGH_CUT_GATE`. Every CapCut file is registered; the deterministic package
   manifest records per-file SHA-256 and size over the exact allowlist.
6. **Important 2 — closed.** Same semantic rough/package inputs return the
   single current artifact. Revised builds supersede the prior current
   artifact and its registered supporting files without changing old bytes.
7. **Important 3 — closed.** Supplied ffprobe/FFmpeg paths flow through import,
   extraction, rough preflight, normalization, concat, and output probe.
   Launch/nonzero/malformed failures use stable `MEDIA_PROBE_FAILED` or
   `FFMPEG_FAILED` errors and publish nothing.
8. **Important 4 — closed.** `two_segment_project` now creates a real
   two-segment plan and, for each segment, uses public Task 3 stage completion,
   storyboard approval, animatic, Seedance package, Task 4 import, and exact
   video approval. It contains no direct status/artifact event fabrication.
9. **Important 5 — closed.** Absolute, drive-qualified, separator, traversal,
   reserved-name, and collision-prone command IDs are hashed before filesystem
   use and cannot write outside the exact staging root.
10. **Minor 1 — closed.** `MediaProbe` rejects non-finite/non-positive
    duration, multiple unsupported streams, zero dimensions/sample rate,
    missing codecs, and unusable frame-rate metadata.
11. **Minor 2 — closed.** `segment_order.json` includes order, `time_range`,
    target duration, and probed duration, all covered by the registered
    per-file manifest.

### Approved Task 2 test-contract update

The main agent granted a narrow exception to update only the stale gate
parameterization in `tests/test_discussion_and_stages.py`. The old test asserted
that episode-scoped `VIDEO_GATE` could pass with only raw/review and that
`ROUGH_CUT_GATE` needed only the rough file. Those assertions directly
contradicted the approved Task 4 truth contract. The updated test proves
episode video approval is rejected, missing frame evidence is rejected, the
exact segment evidence passes, and rough approval requires the registered run
report. No other prior test or fixture was changed for this exception.

### Fresh verification evidence

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_video_roughcut.py -q --tb=short` | `26 passed in 88.97s` |
| `python -m pytest tests/test_segments_storyboards_seedance.py -q --tb=short` | `57 passed in 58.73s` |
| `python -m pytest tests/test_kernel.py tests/test_discussion_and_stages.py -q --tb=short` | `112 passed in 65.62s` |
| `python -m pytest -q --tb=short` | `195 passed in 213.32s` |
| affected-file `python -m ruff check ...` | `All checks passed!` |
| `python -m compileall -q ai_manga_workflow` | success |

The affected-runtime boundary scan found no external client imports, remote
URLs, login/upload/download/polling automation, database, browser automation,
TTS pipeline, or publishing integration. The only `.srt` runtime occurrence
is the strict CapCut-package rejection check; the matching test asserts that no
SRT exists.

### Remaining concerns

Task 4 now has direct adversarial coverage for semantic replay, actual
publication-gap recovery after formal moves, staged-source races, current-fact
commit tampering, specialist evidence, single-current behavior, and package
payload tampering. Lower-level `ProjectStore` tests continue to cover
serialization and partial file-move recovery mechanics. No known Task 4
correctness defect remains within the authorized scope.

## Independent review 2 closure by main agent

Per the project routing rule, the main agent took ownership after the first
fix-and-rereview cycle left two Important and one Minor findings.

Three strengthened regressions were RED before the main-agent changes:

```text
repeat exact VIDEO_GATE PASS leaves two APPROVED facts
same-hash import accepts a tampered registered first frame
CapCut package with added subtitles.srt keeps validate.ok and is reusable

3 failed, 23 deselected
```

The final changes:

- rehash and cross-check the current raw, machine review, first/last frames,
  and current specialist notes before same-hash import reuse;
- use one canonical CapCut validator for committed replay and different-command
  semantic reuse, requiring the exact registered file set, no nested/undeclared
  paths or SRT, every byte size/hash, and an exact aggregate manifest;
- make `ProjectStore.validate()` treat any extra/missing/directory/SRT beneath a
  registered CapCut package root as an error instead of an orphan warning; and
- atomically stale every prior current approval for the same gate/scope when a
  new decision is recorded, recording `superseded_by`, so repeated exact
  `VIDEO_GATE` and `ROUGH_CUT_GATE` PASS decisions leave one effective current
  authorization.

Fresh main-agent evidence:

```text
review-2 closure selection
3 passed, 23 deselected

python -m pytest tests/test_video_roughcut.py -q
26 passed in 89.87s

python -m pytest tests/test_kernel.py tests/test_discussion_and_stages.py -q
112 passed in 64.98s

python -m pytest tests/test_segments_storyboards_seedance.py -q
57 passed in 58.92s

python -m pytest -q
195 passed in 214.41s

affected Ruff
All checks passed!

python -m compileall -q ai_manga_workflow tests
exit 0
```

The test-file scope exception was explicitly granted by the main agent before
the Task 4 fixer modified the two obsolete Task 2 gate assertions. No source
scope remains unresolved.
