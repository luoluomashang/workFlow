# Task 4 implementation brief

Implement Task 4 from
`docs/superpowers/plans/2026-07-22-segment-production-kernel.md`:
real native-audio segment-video import, lightweight per-segment human review
and repair, actual FFmpeg rough cut, and a deterministic manual CapCut handoff.

## Required process

- Read `AGENTS.md`, `agent.md`, the approved design spec, and the complete Task
  4 plan section before editing.
- Use test-driven development: add focused failing tests first, record the RED
  failures in `.superpowers/sdd/task-4-report.md`, then implement the minimum
  complete behavior and rerun focused and full regressions.
- Do not delegate or spawn other agents.
- Do not initialize Git. This workspace is not a Git repository.
- Preserve Tasks 1–3 contracts, event-log authority, deterministic replay,
  transaction recovery, precise invalidation, immutable version history, and
  one-current-artifact semantics.

## Authorized files

- Create `ai_manga_workflow/services/media.py`
- Create `ai_manga_workflow/services/postproduction.py`
- Create `tests/test_video_roughcut.py`
- Modify `tests/helpers.py`
- Modify `ai_manga_workflow/services/stages.py`
- Modify `ai_manga_workflow/services/approvals.py`
- Modify `ai_manga_workflow/cli.py`
- Modify `ai_manga_workflow/kernel/errors.py`
- Modify `ai_manga_workflow/kernel/projections.py` only if required to project
  the Task 4 events/active IDs precisely
- Append implementation evidence to `.superpowers/sdd/task-4-report.md`

Do not change the approved spec/plan, prior review reports, legacy modules, or
unrelated tests. Legacy deletion is exclusively Task 5.

## Product boundary

- Local file-based CLI only. Do not integrate Seedance, CapCut, generation,
  editing, TTS, publishing, login, upload/download, polling, credentials,
  database, GUI, or any external platform API/SDK.
- Local `ffprobe` and `ffmpeg` subprocesses are required technical tools.
- Seedance clips are native audio/video. A formal imported segment clip must
  contain both a decodable video stream and an audio stream.
- No SRT is generated, copied, accepted, or packaged. CapCut is responsible for
  subtitle recognition, editing, styling, and burn-in.
- Review is lightweight and human-gated: metadata, first/last frames,
  continuity/task links, and issue notes. Do not add OCR, frame-by-frame QC, or
  a token-heavy model stage.
- Test-only synthetic media stays inside pytest temporary fixtures and is never
  represented as real production output outside tests.

## Required interfaces and behavior

Implement:

```python
probe_media(path: Path, ffprobe_bin="ffprobe") -> MediaProbe
import_segment_video(
    store, segment_id, source, command_id, actor, ffprobe_bin="ffprobe"
) -> CommandResult
build_roughcut(
    store, episode_id, command_id, actor,
    ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe"
) -> CommandResult
build_capcut_package(store, episode_id, command_id, actor) -> CommandResult
```

Add test helpers `make_av_clip`, `make_silent_clip` and fixtures
`prechecked_video_project`, `two_segment_project`, returning the existing
`WorkflowFixture`.

### Media import

- `probe_media` runs real
  `ffprobe -v error -show_streams -show_format -of json SOURCE`; invalid,
  missing, nonzero, or malformed results raise `MEDIA_PROBE_FAILED`.
- Require one usable video stream, an audio stream, a current prechecked
  `SEEDANCE_TASK`, exact segment mapping, and duration within the configured
  tolerance.
- Stage and hash the source, extract deterministic first/last review frames,
  and create a machine-readable review aid. Register immutable versioned
  `RAW_VIDEO` and `VIDEO_REVIEW` facts only after every check succeeds.
- First import goes to
  `06_videos_raw/{segment_id}/{segment_id}.v01{suffix}`; later valid repair
  imports use the next immutable version and never overwrite old bytes.
- Same command and semantic payload replays identically. Same segment/hash is
  idempotent. A different current import requires the permitted repair flow;
  failures publish no events, formal artifacts, or phase changes.
- Preserve publication-gap recovery using independently reconstructed
  drafts/files/expected hashes; do not trust a pending intent as specification.

### Video review and repair

- Add the `video_review` specialist stage with role
  `video_review_director`, segment scope, `STORYBOARD_GATE`, bounded current
  video/review inputs, output `video_review.md`, and no aesthetic auto-pass.
- `VIDEO_GATE` is segment-only and requires the exact current `RAW_VIDEO` and
  review facts for that segment. PASS sets only that segment to
  `VIDEO_APPROVED`.
- `MINOR_FIX`/`MAJOR_FIX` creates/binds a segment repair to the rejected video
  hash and sets only that segment to `REPAIRING`; other segment approvals stay
  unchanged.
- Repair submission requires a newly imported artifact and never self-verifies.
  A later exact `VIDEO_GATE PASS` verifies the repair and makes the new video
  current.
- Do not implement an episode-wide “approve all” shortcut.

### Rough cut

- Preflight all active ordered segments before launching FFmpeg: gap-free
  unique order, exactly one current approved video per segment, exact valid
  segment-scoped `VIDEO_GATE` facts, rehashed bytes, decodable media, no
  blocking repair.
- Normalize every approved clip to project resolution, 24 fps, yuv420p, AAC
  48 kHz stereo, then concatenate in segment order using real FFmpeg.
- Register only a nonzero decodable
  `08_rough_cut/rough_cut.vNN.mp4` and `roughcut_run.json` containing ordered
  input IDs/hashes, exact argv arrays, return codes/logs, probe, and output
  hash. FFmpeg/ffprobe failure is atomic and must not advance state.
- Bind every approved clip and gate fact as artifact inputs/expected hashes.
  Same-command replay/recovery is exact; revised inputs produce immutable later
  versions and stale only actual downstream dependents.
- Episode remains at `ROUGH_CUT` until explicit `ROUGH_CUT_GATE PASS`.

### CapCut handoff

- Only after a current exact `ROUGH_CUT_GATE PASS`, create versioned
  `09_capcut/package.vNN/` with approved clips, rough-cut reference,
  `segment_order.json`, `edit_notes.md`, `locked_hashes.json`, and
  `import_checklist.md`.
- Build a deterministic manifest registered as `CAPCUT_PACKAGE`; lock and
  rehash all inputs. Reject any `.srt` anywhere in the package.
- `edit_notes.md` must say subtitle recognition/editing/styling happens in
  CapCut. Do not claim CapCut import or editing occurred.

### CLI and errors

- Add `video-import`, `roughcut-build`, and `capcut-package` handlers with the
  existing JSON/debug/error-exit conventions.
- Keep stable errors including `MEDIA_PROBE_FAILED`,
  `VIDEO_AUDIO_STREAM_MISSING`, `GATE_NOT_PASSED`,
  `SEGMENT_MAPPING_CONFLICT`, `FFMPEG_FAILED`, `TASK_PACKET_STALE`,
  `ARTIFACT_HASH_MISMATCH`, and `OPEN_BLOCKING_REPAIR`.

## Acceptance tests

At minimum cover:

- real A/V import succeeds but never auto-approves;
- silent/no-video/malformed media and duration mismatch fail atomically;
- wrong segment, no current Seedance task, tampered task/storyboard/package,
  duplicate/different import, and changed replay payload are rejected;
- segment-scoped VIDEO_GATE PASS and repair lifecycle, with unaffected segment
  independence;
- missing/unapproved/stale/tampered/duplicate ordered inputs block rough cut
  before FFmpeg and produce no formal output;
- two real A/V clips normalize/concatenate in exact order to a playable rough
  cut with audio;
- FFmpeg failure, publication-gap recovery, and command replay are atomic and
  idempotent;
- CapCut package has the exact declared files/inputs, contains no SRT, binds
  hashes, survives replay/recovery, and is blocked before rough-cut approval;
- focused Task 4, Task 3, Tasks 1–2, and full suites remain green.

Run affected-file Ruff and compileall. A repository-wide Ruff failure caused
only by the three known unreachable legacy unused imports should be recorded,
not repaired in Task 4.
