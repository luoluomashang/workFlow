# Task 3 report

## Implementation summary

- Added local segment-plan validation and event-backed registration in `services/segments.py`.
- Added strict sequential storyboard validation and a real local FFmpeg silent animatic builder in `services/storyboards.py`.
- Added local native-audio Seedance package writer/precheck in `services/seedance.py`; it only writes local files and explicitly tells operators that the CLI does not submit to Seedance.
- Added segment projections, segment approval scope, Task 3 stage contracts/artifact mappings, CLI entry points, and formal-path exceptions required by the specified `animatic.mp4` and FFmpeg report paths.
- Added Task 3 test helpers and focused tests, including a real PNG + FFmpeg + ffprobe no-audio integration test.

## Specification mapping

| Requirement | Implementation |
|---|---|
| Segment counts/durations/beats/order/continuity | `validate_segment_plan`, `recommend_panel_count` |
| Event sourced plan registration | `register_segment_plan`, `SEGMENT_REGISTERED`, `EPISODE_CONFIGURED` |
| Sequential panels, no candidates, approved hashes | `validate_storyboard` |
| Silent local FFmpeg animatic and report | `build_animatic`, `reports/ffmpeg/{run_id}.json` |
| Native-audio, no-text local task package | `build_seedance_package`, `precheck_seedance_package`, `NO_TEXT_CONSTRAINT` |
| New stages/mappings/CLI | `services/stages.py`, `cli.py` |
| Segment phase and segment approvals | projections and approvals updates |

## TDD evidence

RED (before the new services existed):

```text
python -m pytest tests/test_segments_storyboards_seedance.py -q
ModuleNotFoundError: No module named 'ai_manga_workflow.services.segments'
```

GREEN:

```text
python -m pytest tests/test_segments_storyboards_seedance.py -q
15 passed in 1.01s
```

Fresh full suite / compile / boundary search:

```text
python -m pytest -q
127 passed in 62.63s (0:01:02)

python -m compileall -q ai_manga_workflow tests
exit 0

rg -n -i "selected_cell|candidate|select-first|subtitles\.srt" ai_manga_workflow/kernel ai_manga_workflow/services tests
```

The last search only finds the explicit storyboard `candidate_label` rejection, its rejection test, and unrelated generic internal variable names. It finds no selected-cell workflow or SRT generation.

## Self-review and concerns

- No external generation, Seedance API, upload/download, TTS, SRT, credential, or publishing integration was introduced.
- Real FFmpeg is used for the integration test and animatic; the test skips only if the local FFmpeg/ffprobe fixture is absent.
- Existing suite remains green.
- Follow-up closure: `stage-complete` is now the canonical registration path. A segment-plan completion validates the entire file before commit and atomically records the plan, every segment, and episode order. Segment-scoped storyboard completion inherits the parent episode gates, validates exact `panel_001..panel_N.png` files, registers segment-owned artifacts, and rewrites the formal JSON to point at the versioned formal panel bytes.
- Follow-up closure: visual completion now requires the canonical catalog schema (`asset_id`, `asset_type`, `canonical_file`, traits, drift constraints, and applicable segments). Legacy Task 2 success fixtures were upgraded; attempts remain evidence only.
- Follow-up closure: real fixtures now execute PROJECT/SCRIPT/VISUAL/SEGMENT/STORYBOARD stages, a real silent FFmpeg animatic, segment-scoped storyboard approval, and local Seedance package precheck. Package replay rechecks all package facts before restoring the command.

## Second TDD / closure evidence

The new end-to-end canonical pipeline test initially failed once while exercising the real stage path; it exposed and drove fixes for segment output paths, rewritten formal storyboard panel paths, Seedance formal package path exceptions, and fixture output-root creation. Its final GREEN result was:

```text
python -m pytest tests/test_segments_storyboards_seedance.py -q
16 passed in 2.93s

python -m pytest tests/test_discussion_and_stages.py -q
55 passed in 52.45s

python -m pytest -q
128 passed in 64.32s (0:01:04)

python -m compileall -q ai_manga_workflow tests
exit 0
```

The final `rg` result is unchanged in intent: only explicit candidate-rejection checks/tests and unrelated generic variable names remain; no selected-cell production contract or SRT generation is present.

## Quality-only follow-up

Reformatted the Task 3 services and real fixture tests to remove all multi-statement lines, replaced the animatic version lambda with the named `next_version` helper, and performed a narrow dead-code/unused-variable self-review. No business logic, event order, path, error code, or test assertion changed.

```text
ruff check ai_manga_workflow/cli.py ai_manga_workflow/kernel/models.py ai_manga_workflow/kernel/projections.py ai_manga_workflow/kernel/store.py ai_manga_workflow/services/approvals.py ai_manga_workflow/services/discussions.py ai_manga_workflow/services/stages.py ai_manga_workflow/services/segments.py ai_manga_workflow/services/storyboards.py ai_manga_workflow/services/seedance.py tests/helpers.py tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py
All checks passed!

python -m compileall -q ai_manga_workflow tests
exit 0

python -m pytest -q tests/test_segments_storyboards_seedance.py
16 passed in 2.98s

python -m pytest -q
128 passed in 64.93s (0:01:04)
```

## Independent review 1 closure

Status: `DONE`

The two Critical and nine Important findings in
`task-3-review-report-1.md` were converted to independent regressions before
the implementation changes. No review-report file was modified, Git was not
initialized, and the repository remains a local file-only CLI workbench.

### Finding-by-finding closure

| Finding | Closure and regression evidence |
|---|---|
| C1 wrong episode/cross-episode segment pollution | `stage-complete` now validates the prepared episode ID and existing segment ownership before constructing artifacts, drafts, intents, or formal files. Service and real CLI regressions assert zero command events, formal files, segment projections, and episode-order changes. The standalone registration path uses the same ownership rule. |
| C2 precheck after commit | Seedance now constructs and validates the exact staged package before commit. Invalid native-audio data fails for normal and dry-run commands with zero formal package, artifact, event, or phase change. A successful commit writes a PASS precheck and one durable manifest of the real hashes of all six formal files, including the complete `precheck.json`. |
| I1 visual catalog bijection | Canonical source paths must be unique normalized forward-slash relative paths with no glob, escape, or normalization change; asset IDs are unique. The formal catalog is rewritten before hashing to bind each source to its exact versioned formal path, artifact ID, hash, and full metadata. Publication-gap recovery reconstructs and checks the same bijection. |
| I2 complete VISUAL_GATE | A PASS requires exactly one catalog and every/only bound canonical asset ID/hash. Segment registration and storyboard completion derive IDs/hashes only from that approval and rehash the exact reviewed files before use. Empty or partial approved sets no longer permit assets. |
| I3 gate inheritance | Segment storyboard/review stages inherit episode `SEGMENT_GATE`/`VISUAL_GATE`; `seedance_review` resolves the segment `STORYBOARD_GATE`. Episode approvals can correctly resolve child segment artifacts where that gate explicitly permits episode scope. All resolved gate artifacts are rehashed. |
| I4 panel bijection | Panel IDs must be non-empty and unique; panel N must use exactly `panels/panel_NNN.png`. Duplicate paths, swaps, reuse, unused files, and duplicate IDs are independently rejected. |
| I5 formal panel binding/rehash | Formal storyboard rewrite records every panel artifact ID/hash and exact versioned path. Animatic and Seedance resolve those registered artifacts, rehash every panel and inherited gate fact before use, and include all identities/hashes in `expected_hashes` and artifact inputs. |
| I6 semantic replay | Animatic binds actor, segment, `ffmpeg_bin`, storyboard/panel/gate IDs+hashes, report, and formal output. Seedance binds actor, segment, `dry_run=False`, all package inputs, formal package aggregate, and outputs. Any changed semantic payload or locked input returns `CONFLICT`/hash mismatch. |
| I7 exact six-file package | The package is exactly `segment.json`, `prompt.md`, `references.csv`, `continuity.md`, `operator_guide.md`, and `precheck.json`; extras and SRT are rejected. The precheck binds segment plan, stable segment facts, storyboard, panel IDs/paths/hashes, and storyboard approval IDs/hashes. The durable artifact records all six real file hashes plus their aggregate; corrupt precheck, replaced references, extras, and SRT all fail precheck and replay. |
| I8 Task 3 recovery | Stage artifacts use deterministic IDs/timestamps derived from run/command facts. Recovery independently rebuilds expected drafts/files rather than treating pending intent drafts as the specification. Real publication-gap tests cover rewritten visual catalogs, segment-plan segment/order drafts, segment storyboard rewrite/metadata, animatic, and Seedance; retrying the same command publishes once without duplicates. |
| I9 acceptance/adversarial surface | Focused coverage expanded from 16 to 53 passing cases. Candidate and duplicate-sequence tests are separate; duration allow-list/limits, unknown/partial assets, CLI atomicity, panel mapping/tamper, FFmpeg failure, segment gate routing, package audio/exact-six/tamper/replay, deterministic recovery, and real no-audio FFmpeg are covered. Builders now create distinct valid PNG hashes; `WorkflowFixture` uses `ProjectStore` and `SegmentManifest | None`; `segment_plan()` is valid. |

### RED/GREEN evidence

First RED batch:

```text
python -m pytest -q tests/test_segments_storyboards_seedance.py -k "wrong_episode or another_episode or noncanonical_or_glob or duplicate_bijection or exact_versioned_bijection or partial_catalog or consumes_segment or unique_ids"
8 failed, 6 passed, 22 deselected
```

The eight failures were the two C1 corruptions, missing formal visual
bijection, partial visual approval, wrong STORYBOARD_GATE scope, and the
three independent panel-ID/path mapping cases. After the corresponding
minimal fixes:

```text
python -m pytest -q tests/test_segments_storyboards_seedance.py -k "wrong_episode or another_episode or exact_versioned_bijection or partial_catalog or consumes_segment or unique_ids or rewrite_binds or animatic_rejects_registered or animatic_replay_rejects"
11 passed, 28 deselected
```

Second RED batch:

```text
python -m pytest -q tests/test_segments_storyboards_seedance.py -k "invalid_audio or package_manifest or package_tamper or package_payload or completion_recovers or animatic_recovers or package_recovers"
11 failed
```

Those failures covered normal/dry-run Seedance atomicity, aggregate package
binding/tamper, and segment-plan/storyboard/animatic/Seedance publication
gaps. They were all green before the final focused run. Two additional
isolated RED/GREEN cycles were recorded:

```text
test_animatic_ffmpeg_failure_is_atomic
RED: FileNotFoundError escaped from subprocess
GREEN: 1 passed

test_seedance_package_manifest_binds_exact_six_files_and_all_inputs
RED: missing durable formal_package_manifest
GREEN with package recovery/tamper checks: 6 passed
```

### Final fresh verification

```text
python -m pytest -q tests/test_segments_storyboards_seedance.py
53 passed in 49.60s

python -m pytest -q tests/test_discussion_and_stages.py
55 passed in 53.19s

python -m pytest -q
165 passed in 111.94s (0:01:51)

ruff check ai_manga_workflow/services/approvals.py ai_manga_workflow/services/stages.py ai_manga_workflow/services/segments.py ai_manga_workflow/services/storyboards.py ai_manga_workflow/services/seedance.py tests/helpers.py tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py
All checks passed!

python -m compileall -q ai_manga_workflow tests
exit 0

python -m pytest -q tests/test_segments_storyboards_seedance.py::test_build_animatic_uses_real_pngs_and_has_no_audio_stream
1 passed in 1.99s
```

The real FFmpeg test invokes `ffprobe -select_streams a` and asserts an empty
audio-stream result. The required boundary search:

```text
rg -n -i "selected_cell|candidate|select-first|subtitles\.srt" ai_manga_workflow/kernel ai_manga_workflow/services tests
```

finds only generic internal variable names, explicit runtime rejection of
`candidate_label`, its adversarial test, and the test-created forbidden SRT.
A broader runtime search for Seedance API/upload/poll/download/login, API
keys, credentials, publishing APIs, TTS, and SRT finds only the operator
guide's negative statement that independent TTS is forbidden. No generation,
Seedance, editing, TTS, publishing, login, credential, upload/download,
polling, database, or GUI integration was added.

Concerns: none within the approved Task 3 boundary.

## Independent review 2 closure by main agent

Status: `READY_FOR_REVIEW_3`

Per the project routing rule, the main agent took ownership after the first
fix-and-rereview cycle left four Important findings. Four new focused
regressions were RED before implementation:

- approved visual bytes changed between segment-plan prepare and complete;
- a complete episode-scoped `STORYBOARD_GATE` consumed by segment stages;
- an episode storyboard approval rejected when any active segment is missing;
- storyboard revision followed by animatic/package v2 while v1 bytes remain.

The implementation now:

- adds the exact complete `VISUAL_GATE` artifact set to segment-plan locked
  input IDs/hashes without widening unrelated stage packets;
- prefers segment storyboard approval and safely falls back to a complete
  episode approval, proving one exact current storyboard/animatic/review triple
  for every active ordered segment and rehashing all reviewed bytes;
- keeps animatic v1 at `animatic.mp4` and writes later immutable versions as
  `animatic.vNN.mp4`;
- keeps Seedance package v1 at the segment package root and writes later
  immutable versions beneath `vNN/`, while precheck resolves the one current
  registered package root;
- distinguishes current registered outputs from stale history and from an
  occupied next-version orphan destination.

Fresh main-agent evidence:

```text
new review-2 closure tests
4 passed, 53 deselected

python -m pytest -q tests/test_segments_storyboards_seedance.py
57 passed in 59.42s

python -m pytest -q tests/test_kernel.py tests/test_discussion_and_stages.py
112 passed in 63.65s

python -m pytest -q
169 passed in 121.20s

affected-file ruff
All checks passed!

python -m compileall -q ai_manga_workflow tests
exit 0
```

The repository-wide Ruff run still reports three unused imports in unreachable
legacy modules reserved for Task 5 deletion; no Task 3 affected file has a
Ruff finding. The scoped integration-boundary scan finds only the explicit
operator instruction forbidding independent TTS. No external API, login,
upload/download, polling, database, GUI, subtitle, or SRT production was
introduced.

Review-3 frozen snapshot:
`C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review3\task-3-head-review3-clean`

Review-3 immutable diff SHA-256:
`1E1E8A53BADA04355EABE06AC73231B834529C79269DBC0CAD2D41F8DE2A4AEB`
