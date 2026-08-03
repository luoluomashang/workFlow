# Task 3 independent review report 1

## Verdict

- Spec verdict: **MAJOR_FIX**
- Quality verdict: **MAJOR_FIX**
- Critical: **2**
- Important: **9**
- Minor: **0**
- Overall: **NOT PASS**

The review used the frozen snapshot
`C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review1\task-3-head-review1-clean`.
The supplied diff SHA256 was independently verified as
`F1AECBB65ED180223F9687DF7D6E90E20406B3978E27C112098F6A53D326D89F`.

I accepted the main agent's fresh evidence (`Task 3: 16 passed`, full suite:
`128 passed`, changed-file ruff and compileall passed) and did not repeat the
full suite. I ran narrow temporary-project reproductions for the findings
below.

## Findings

### Critical 1 — canonical `stage-complete` accepts a segment plan for the wrong episode and commits an inconsistent projection

Files/lines:

- `ai_manga_workflow/services/stages.py:897-912`
- `ai_manga_workflow/services/segments.py:44-50`

`complete_stage` validates `segments.json`, but never requires
`plan_data["episode_id"] == scope["id"]`. It creates each `SegmentManifest`
with the JSON episode ID, then writes the prepared episode's `segment_order`.
The standalone `register_segment_plan` has the missing comparison at
`segments.py:235-236`, but the brief requires canonical registration through
`stage-complete`.

Reproduction:

1. Prepare `segment_plan` for episode `ep001`.
2. Supply a fully otherwise-valid `segments.json` with
   `"episode_id": "ep999"` and segment `seg-wrong`.
3. Complete the stage.

Observed:

```text
COMPLETED SEGMENT_DRAFT
EP001_ORDER ['seg-wrong']
SEGMENT_EPISODE ep999
```

This is committed event/projection corruption: `ep001` orders a segment whose
parent is `ep999`. It also breaks later parent-gate inheritance and formal
paths.

Minimum fix: reject a plan whose episode ID differs from the prepared episode
before artifacts or drafts are constructed; reject reuse of a segment ID owned
by another episode; add a canonical CLI regression proving zero events/files
on either conflict.

### Critical 2 — Seedance records `VIDEO_TASK_PRECHECKED` before precheck and leaves invalid formal state after reporting failure

Files/lines:

- `ai_manga_workflow/services/seedance.py:298-306`
- `ai_manga_workflow/services/seedance.py:327-379`
- `ai_manga_workflow/kernel/projections.py:154-157`

The package writes `precheck.json` as `PENDING`, commits all six files,
registers `SEEDANCE_TASK`, and records `VIDEO_TASK_PRECHECKED` at
`seedance.py:349-372`. Only after that transaction does it call
`precheck_seedance_package`. Therefore a failed precheck raises to the caller
after the invalid package and advanced phase are already durable. `dry_run`
also returns “passed” before any equivalent precheck.

The canonical segment-plan validator permits an audio intent with the wrong
mode or empty required fields, so this is reachable from a normal Task 3 plan.
A shortened event-backed reproduction used such a current segment and invoked
a fresh package command.

Observed:

```text
RAISED INVALID_INPUT committed package precheck failed
PHASE VIDEO_TASK_PRECHECKED
TASKS [('artifact-...', 'VALIDATED')]
EVENTS ['ARTIFACT_REGISTERED', 'VIDEO_TASK_PRECHECKED']
PACKAGE_EXISTS True
```

Minimum fix: validate the exact staged six-file package, including native-audio
fields and all hashes, before a single atomic commit. Write a successful,
hash-bound `precheck.json` in that transaction. Any failed validation must
leave no formal package, artifact, event, or phase change.

### Important 1 — the formal visual catalog is not a one-to-one canonical file/ID/hash/metadata catalog

Files/lines:

- `ai_manga_workflow/services/stages.py:319-347`
- `ai_manga_workflow/services/stages.py:824-850`

Problems:

- `canonical_file` is resolved and normalized but is not required to be a
  canonical relative path. The existing recovery test even preserves
  `assets/../reference.png`.
- Duplicate `canonical_file` entries are not rejected. `allowed` later
  deduplicates the file while `visual_metadata` silently keeps only the last
  entry.
- `visual_metadata` is keyed by the raw catalog string, while artifact
  registration looks it up with the normalized relative path. A normalized
  path such as `assets/../reference.png` therefore registers an asset without
  its required ID/schema metadata.
- The formal `visual_catalog.vNN.json` is not rewritten to the versioned formal
  asset paths. After `os.replace` moves the assets, its original
  `assets/hero.png` and `assets/street.png` references do not exist.

Reproduction with the supplied happy-path fixture:

```text
CATALOG_FORMAL episodes/ep001/03_visual_assets/visual_catalog.v01.json
CATALOG_TARGET assets/hero.png exists_relative_to_catalog=False exists_relative_to_project=False
CATALOG_TARGET assets/street.png exists_relative_to_catalog=False exists_relative_to_project=False
```

Minimum fix: require unique canonical relative file paths and unique asset IDs,
reject normalization changes/globs/escapes, construct an explicit bijection,
and rewrite the formal catalog to the exact versioned asset paths plus their
registered hashes and metadata. Recovery must reconstruct the same mapping.

### Important 2 — a partial `VISUAL_GATE` approves unreviewed catalog assets

Files/lines:

- `ai_manga_workflow/services/approvals.py:14-19`
- `ai_manga_workflow/services/approvals.py:228-235`
- `ai_manga_workflow/services/segments.py:187-215`
- `ai_manga_workflow/services/stages.py:837-840`

`VISUAL_GATE` requires only the set of types `{VISUAL_CATALOG, VISUAL_ASSET}`;
it does not require every asset represented by the catalog. Once a catalog and
one asset are approved, `_snapshot_project` expands every asset ID in that
catalog as approved. Storyboard completion similarly accepts hashes from every
current `VISUAL_ASSET`, not only artifacts reviewed by the hash-bound visual
approval.

Reproduction:

1. Complete a catalog containing assets `a` and `b`.
2. PASS `VISUAL_GATE` with the catalog plus only asset `a`.
3. Complete a segment plan referencing only `b`.

Observed:

```text
PARTIAL_APPROVAL APPROVED
UNREVIEWED_B_ACCEPTED ['b']
```

Minimum fix: a visual PASS must prove a one-to-one match between every catalog
entry and every reviewed canonical asset ID/hash. Segment/storyboard validation
must derive allowed IDs/hashes only from that exact approved set and rehash the
approved bytes.

### Important 3 — segment-scoped `seedance_review` cannot consume the valid segment `STORYBOARD_GATE`

Files/lines:

- `ai_manga_workflow/services/stages.py:20-23`
- `ai_manga_workflow/services/stages.py:90-107`
- `ai_manga_workflow/services/stages.py:267-279`
- `ai_manga_workflow/services/approvals.py:316-317`

`_gate_passed` redirects **every** segment gate lookup to the parent episode.
That behavior is appropriate for the storyboard stage's `SEGMENT_GATE` and
`VISUAL_GATE`, but not for `seedance_review`, whose current segment has a
valid segment-scoped `STORYBOARD_GATE`. The segment approval is ignored.
Moreover, an episode storyboard approval containing segment-owned artifacts is
not accepted by `_approval_artifacts`, which requires episode ownership.

Reproduction using the supplied fixture after a valid segment
`STORYBOARD_GATE` PASS:

```text
prepare_stage(..., "seedance_review", "segment", "seg-001", ...)
SEEDANCE_REVIEW_PREPARE GATE_NOT_PASSED required gate has not passed
```

Minimum fix: route inherited episode gates only where the contract calls for
them, and resolve `STORYBOARD_GATE` against the segment first (or a complete,
correctly resolved episode approval where explicitly allowed). Rehash all
reviewed gate artifacts in the inherited scope.

### Important 4 — storyboard completion does not enforce one panel to one ordered panel file

Files/lines:

- `ai_manga_workflow/services/storyboards.py:38-87`
- `ai_manga_workflow/services/stages.py:745-751`
- `ai_manga_workflow/services/stages.py:861-877`

Sequence indices and beat text are checked, and the glob requires the expected
filenames, but `panel_id` uniqueness and exact `sequence_index N` to
`panels/panel_NNN.png` mapping are not checked. The rewrite maps only by stem,
so multiple panel records may point to the same file while another required
file is registered but unused.

Reproduction supplied two valid panel files but pointed both panel records at
`panels/panel_001.png`.

Observed:

```text
COMPLETED [(1, 'panels/panel_001.v01.png'), (2, 'panels/panel_001.v01.png')]
PANEL_ARTIFACTS 2
```

Minimum fix: require unique non-empty panel IDs and require panel `N` to map
exactly once to `panels/panel_NNN.png`; reject duplicates, swaps, unused files,
and repeated visual hashes where the intended identity mapping is ambiguous.

### Important 5 — formal panel bytes are not rehashed before animatic or Seedance use

Files/lines:

- `ai_manga_workflow/services/storyboards.py:170-201`
- `ai_manga_workflow/services/storyboards.py:321-346`
- `ai_manga_workflow/services/seedance.py:220-257`
- `ai_manga_workflow/services/seedance.py:349-372`

Both consumers rehash the storyboard JSON, but only check that its image paths
exist. They do not find the registered `STORYBOARD_PANEL` artifacts or compare
their registered hashes. Animatic commit locks only the storyboard JSON.
Seedance computes fresh hashes from whatever panel bytes are now at the paths,
thereby legitimizing altered bytes in `references.csv`.

Reproduction changed a registered formal panel to another valid PNG before the
first animatic build.

Observed:

```text
PANEL_CHANGED True
ANIMATIC_ACCEPTED {'artifact_id': 'artifact-...', 'path': '.../animatic.mp4'}
STORE_VALIDATE_OK False
```

Minimum fix: bind each formal storyboard panel path to its registered panel
artifact ID/hash during storyboard rewrite. Rehash every panel and all gate
facts before animatic/package use and include those expected hashes in the
commit transaction.

### Important 6 — changed command payloads are accepted during animatic/package replay

Files/lines:

- `ai_manga_workflow/services/storyboards.py:145-169`
- `ai_manga_workflow/services/seedance.py:178-212`

The animatic replay branch runs before `_segment` and never compares the
requested `segment_id` or `ffmpeg_bin` with the committed command. Reusing the
command ID with a nonexistent different segment returns the old animatic:

```text
build_animatic(store, "different-segment-id", "fixture-animatic", "test")
ANIMATIC_CHANGED_PAYLOAD {'artifact_id': 'artifact-...', 'path': '.../seg-001/animatic.mp4'}
```

Seedance similarly does not compare the stored artifact owner to the supplied
segment and does not bind `dry_run`.

Minimum fix: persist/derive the complete semantic payload for each command and
require exact actor, segment, mode, tool argument, and bound input identity on
replay. Any change must return `CONFLICT`.

### Important 7 — Seedance precheck is neither a complete six-file check nor segment/hash bound

Files/lines:

- `ai_manga_workflow/services/seedance.py:53-168`
- `ai_manga_workflow/services/seedance.py:259-266`
- `ai_manga_workflow/services/seedance.py:298-306`
- `ai_manga_workflow/services/seedance.py:329-347`

The package contains no segment-plan/segment-manifest hash, despite the brief
requiring segment and storyboard hashes. The registered artifact hashes only
`segment.json`. Precheck does not:

- parse or hash-check `continuity.md`, `operator_guide.md`, or `precheck.json`;
- reject extra files other than `.srt`;
- require `precheck.json` to be valid or successful;
- compare reference paths/hashes with the formal storyboard panel mapping;
- recheck the segment storyboard approval IDs/hashes.

Changing `references.csv` to any other existing project file with a recomputed
hash can pass as long as panel IDs are preserved.

Reproduction after a successful package:

```text
precheck.json := "not-json"
CORRUPT_PRECHECK_ACCEPTED True []
CORRUPT_PRECHECK_REPLAY {'artifact_id': 'artifact-...', 'package_root': '...'}
```

Minimum fix: define and register an aggregate package manifest covering the
exact six filenames and hashes, bind the current segment-plan/segment facts,
storyboard, panel artifact IDs/hashes, and approval IDs/hashes, parse the
precheck result, reject all extras, and revalidate the aggregate on precheck
and replay.

### Important 8 — Task 3 stage completions regress pending-transaction recovery

Files/lines:

- `ai_manga_workflow/services/stages.py:360-425`
- `ai_manga_workflow/services/stages.py:427-620`
- `ai_manga_workflow/services/stages.py:637-647`
- `ai_manga_workflow/services/stages.py:897-915`

`_recover_pending_completion` permits only `project` or `episode` scope at
`stages.py:418`; a valid interrupted segment storyboard/review completion is
therefore unrecoverable. Even for episode-scoped `segment_plan`, recovery
reconstructs artifacts/run/phase only and omits the Task 3
`SEGMENT_REGISTERED` and `EPISODE_CONFIGURED` drafts, so it cannot match the
stored transaction intent.

Reproduction interrupted event-log publication after formal storyboard files
were moved, then retried the same command:

```text
INTERRUPTED gap
RECOVERY CONFLICT pending transaction has invalid completion outputs
PENDING True
```

Minimum fix: make recovery understand segment scope, Task 3 artifact types and
metadata, rewritten storyboard bytes, segment-plan registration drafts, and
episode order. Add publication-gap recovery tests for segment plan, storyboard,
animatic, and Seedance package.

### Important 9 — the focused tests do not cover the brief's required acceptance surface

Files/lines:

- `tests/test_segments_storyboards_seedance.py:47-263`
- `tests/helpers.py:13-20`
- `tests/helpers.py:46-47`
- `tests/helpers.py:74-339`

The focused file has only six test functions (16 cases through
parametrization). It does not test most required contracts: illegal/allow-list
durations, unknown or partially approved assets, exact stage scope binding,
FFmpeg failure atomicity, segment versus episode storyboard completeness,
package audio failures, exact six-file/hash binding, deterministic precheck,
changed-payload conflicts, formal panel tampering, package tampering, or Task 3
transaction recovery.

The candidate/duplicate test places both defects in the same input, so the
candidate rejection masks whether duplicate indices alone are rejected. The
animatic integration test hand-registers a segment and storyboard rather than
using canonical stage/gate flow. The supplied happy-path fixtures do execute
real gates, but `segment_plan()` returns an invalid empty plan and
`WorkflowFixture.store`/`segment` are annotated as `object` rather than the
required `ProjectStore`/`SegmentManifest | None`. All fixture PNGs are
byte-identical, collapsing two canonical asset hashes into one and masking
identity/mapping defects.

Minimum fix: add independent end-to-end negative tests for every acceptance
bullet and each finding above; assert zero events, files, versions, projections,
packages, and precheck records on failure. Make the required builders produce
valid, distinct canonical fixtures and use the specified model types.

## Confirmed compliant areas

- The changed kernel/services contain no real generation, Seedance, TTS,
  editing, publishing, login, upload/download, polling, credential, database,
  or GUI integration.
- The Seedance prompt contains the exact required `NO_TEXT_CONSTRAINT`.
- The Task 3 runtime does not generate SRT, and package precheck explicitly
  rejects `.srt`.
- The FFmpeg command uses local concat input, `libx264`, and `-an`; the supplied
  real-PNG integration evidence confirms a no-audio stream.
- Legal panel-count and core duration/beat/adjacent-state checks are present.
- Segment and episode storyboard gate checks require the three requested
  artifact types per active segment and approval recording rehashes the
  explicitly reviewed files.
- Legacy modules were not deleted.

These positives do not offset the durable state-corruption, approval-binding,
precheck atomicity, recovery, and coverage failures above.

## Minimum conditions for PASS

1. Close both Critical findings with canonical CLI tests proving atomic
   rejection and unchanged event/file/projection state.
2. Establish a formal, versioned one-to-one visual catalog whose exact asset
   IDs, paths, hashes, and metadata are all included in `VISUAL_GATE`.
3. Correct scope-aware gate inheritance and make `seedance_review` reachable
   from a valid segment storyboard approval.
4. Enforce exact one-to-one sequential storyboard panel mapping and rehash
   registered panel artifacts at every use.
5. Make animatic and Seedance command replay compare the complete original
   semantic payload and all current locked inputs.
6. Precheck the exact, aggregate-hashed six-file Seedance package before commit;
   bind segment, storyboard, references, panels, and approval facts.
7. Restore Task 1/2 transaction/recovery guarantees for every Task 3 stage and
   command.
8. Add the missing acceptance and adversarial tests, including all reproductions
   in this report, and rerun focused tests, the full suite, ruff, compileall,
   FFmpeg/ffprobe verification, and the boundary search.

Only after those conditions pass with Critical `0` and Important `0` should
Task 3 receive spec and quality PASS.
