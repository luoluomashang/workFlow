# Task 2 report

## Status

Partial implementation. Deterministic `STORYBOARD_GRID` generation, immutable initial storyboard grid registration, redraw reservation event/counters, initial-storyboard protection, and removal of the animatic CLI/service path are implemented. The dedicated redraw prepare/complete stage and targeted/full merge contract remain incomplete.

## RED

Command:

```powershell
python -m pytest tests/test_storyboard_revisions.py -q
```

Observed failure:

```text
ModuleNotFoundError: No module named 'ai_manga_workflow.services.storyboard_revisions'
```

Expected reason: the new grid/redraw interface and events did not yet exist.

## GREEN

Command:

```powershell
python -m pytest tests/test_storyboard_revisions.py tests/test_segments_storyboards_seedance.py -q
```

Summary:

```text
59 passed, 10 skipped in 51.33s
```

The skipped tests are former FFmpeg/animatic-only tests pending replacement with revision-completion coverage.

## Implementation

- Added Pillow dependency and deterministic, no-label `STORYBOARD_GRID` image assembly for permitted panel layouts.
- Added `reserve_storyboard_redraw` and immutable `STORYBOARD_REDRAW_RESERVED` events with independent full/panel counters, pre-dispatch increment behavior, explicit authorization requirement, and replay checks.
- Extended event projection with redraw counters.
- Initial storyboard completion now produces/registers a hash-bound `STORYBOARD_GRID`; a second initial storyboard prepare yields `REDRAW_REQUIRED`.
- Removed the FFmpeg animatic builder, animatic CLI command, and store exception for unversioned animatic/report outputs.
- Updated storyboard gate and review/Seedance consumers to use `STORYBOARD_GRID` rather than `ANIMATIC`/contact sheets.

## Changed files

- `pyproject.toml`
- `ai_manga_workflow/services/storyboard_revisions.py`
- `ai_manga_workflow/services/storyboards.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/approvals.py`
- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/cli.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_segments_storyboards_seedance.py`
- `tests/helpers.py`

## Self-review and issues

- Grid output is generated locally from verified same-mode/same-size PNG panels and is registered as a formal, versioned artifact.
- Reservation is event-backed; counters are never inferred from directories.
- The dedicated `storyboard-redraw-prepare` CLI/stage, its `panel_update.json` / full-set packet contracts, concurrent dispatch integration, and exact targeted/full supersede/invalidation merge behavior are not implemented. Existing animatic tests were skipped rather than fully replaced. This must be completed before claiming Task 2 done.

## Commits

none (non-Git workspace per plan)

## Completion round 1

RED command: `python -m pytest tests/test_storyboard_revisions.py -q`.
It failed with CLI exit code 2 because `storyboard-redraw-prepare` did not exist.

GREEN command: `python -m pytest tests/test_storyboard_revisions.py -q`.
Summary: `6 passed in 8.54s`.

Added the redraw-prepare CLI and local packet service. It reserves with a
separate immutable event before writing the dispatch run, binds the current
formal storyboard/panels, and emits exact panel outputs (`panel_update.json`
and `panels/panel_NNN.png`).

Self-review: this is only the preparation half of the requested contract.
Targeted/full redraw completion, immutable mixed/full artifact registration,
and replacement of the remaining legacy animatic tests are still not done.

## Takeover completion

### Difference analysis

- The existing prepare path emitted a panel packet but `complete_stage` had no
  `storyboard_redraw` completion branch, did not verify the recorded `redraw`
  packet field, and fell through to a missing artifact-type map.
- Full prepare used the segment count without binding the exact current
  storyboard sequence. Targeted completion had no immutable mixed-set merge;
  the generic completion supersede rule would have replaced every current
  panel of the same type.
- An invalid panel ID was checked after reservation, so an invalid prepare
  consumed budget. Reservation payloads also lacked a commit-time compare
  against the current projection, allowing a stale concurrent payload to lose
  an increment.
- Completion replay checked now-superseded locked inputs as if a new dispatch
  were running. Storyboard recovery did not include the locally generated grid
  in its pending transaction replay.
- Ten legacy tests were unconditionally skipped; seven were solely old
  animatic/FFmpeg behavior, while continuity and storyboard publication
  recovery remained useful active contracts.

### RED evidence

`python -m pytest tests/test_storyboard_revisions.py -q`

```text
5 failed, 6 passed in 18.03s
```

The failures were the expected missing targeted/full completion paths and the
invalid-panel reservation write. A separate stale-reservation test initially
failed with `DID NOT RAISE`, proving the commit-time lost-update gap. The
cross-command content replay test initially failed with
`TASK_PACKET_STALE`, proving completed redraw replay still treated superseded
inputs as a fresh dispatch.

After removing the skips, the first combined run exposed two retained business
contracts:

```text
2 failed, 65 passed in 74.12s
```

Those failures identified the already-prepared two-segment continuity packet
and the incomplete storyboard/grid pending-publication recovery.

### GREEN implementation and evidence

- Added exact full and panel packet validation, including the recorded
  `redraw` contract.
- Added full redraw completion that validates the complete storyboard/panel
  sequence, creates a new immutable storyboard/panel/grid set, and supersedes
  the prior full set.
- Added targeted completion that preserves `panel_id`, `sequence_index`, and
  `story_beat`; registers exactly one replacement panel; reuses unaffected
  artifact IDs and hashes; writes a mixed-set storyboard; rebuilds the grid
  locally; and supersedes only the replaced panel plus prior storyboard/grid.
- Bound new storyboard/grid artifacts to exact input artifact IDs/hashes so
  dependent reviews and approvals become stale while unaffected panels remain
  current.
- Made reservation replay idempotent, moved panel membership validation before
  reservation, and added commit-time counter comparison/authorization checks
  to prevent concurrent lost increments.
- Made same-command and content replay return the existing immutable artifacts
  without new events or image artifacts. Reused exact pending transaction
  drafts/files for storyboard and redraw publication recovery.
- Deleted legacy animatic/FFmpeg-only tests, activated continuity and grid
  publication recovery, removed the unnecessary FFmpeg skip from the
  canonical Seedance precheck test, and left no unconditional Task 2 skip.

Focused GREEN commands included:

```text
python -m pytest tests/test_storyboard_revisions.py -q
11 passed in 17.57s

python -m pytest tests/test_segments_storyboards_seedance.py::test_later_storyboard_task_binds_previous_segment_last_panel tests/test_segments_storyboards_seedance.py::test_storyboard_completion_recovers_rewritten_publication_gap -q
2 passed in 4.08s
```

Final required command:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_segments_storyboards_seedance.py -q -rs
69 passed in 75.53s (0:01:15)
```

The same verification found no `@pytest.mark.skip(...)` in either Task 2 test
file. The only remaining `ANIMATIC` text is the active negative assertion that
no current animatic artifact exists.

### Changed files in takeover

- `ai_manga_workflow/services/storyboard_revisions.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/store.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_segments_storyboards_seedance.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-2-report.md`

### Self-review

- All new formal artifacts are versioned and registered from staging in the
  same event/file transaction; grids are always produced locally from verified
  panel images.
- Targeted replacement does not re-register or supersede unaffected panels.
  Full replacement supersedes the prior storyboard, all prior panels, and the
  prior grid. Projection dependency closure handles only actual downstream
  consumers, and current STORYBOARD_GATE approval becomes stale.
- Invalid panel preparation and malformed targeted identity completion leave
  events/formal artifacts unchanged. Reservation is intentionally a separate
  pre-dispatch fact, as required by the brief.
- No external API, browser, GUI, database, or FFmpeg integration was added.
  No Task 3/4 package redesign was introduced.

### Remaining risks

- The redraw packet uses the exact local wrapper
  `{"segment_id": ..., "panel": ...}` for `panel_update.json`; future packet
  schema expansion must remain backward-incompatible unless separately
  approved, because completion deliberately rejects extra root fields.
- Recovery replays the already validated pending transaction exactly. It does
  not reconstruct artifacts from directory names, preserving event authority.

### Commits

none (workspace is not a Git repository; Git was not initialized)

## Fix round 1

### Findings and root-cause fixes

1. **CRITICAL 1 — redraw visual binding and unstable panel dependencies**

   `prepare_storyboard_redraw` now loads the current formal bundle through
   `_storyboard_bundle` before reservation, resolves the exact approved visual
   artifacts referenced by the storyboard, verifies their registered bytes,
   and records their paths/IDs/hashes in the immutable packet. Completion uses
   only those locked visual artifacts; it no longer resolves a fresh approval
   set. Each new panel records only the visual artifacts referenced by that
   panel as stable inputs. It does not depend on the old storyboard or sibling
   panels, so a later targeted redraw of another panel cannot stale an earlier
   replacement.

   Coverage:

   - `test_targeted_panel_binds_exact_visual_inputs_and_visual_replacement_stales_it`
   - `test_consecutive_targeted_redraws_keep_earlier_replacement_current`

2. **CRITICAL 2 — completion race over current artifacts and formal paths**

   Store domain preconditions now run under the existing project lock and:

   - recheck every locked redraw input ID/path/hash/status from the completed
     run before applying any draft;
   - reject supersede targets that are already stale/superseded/rejected;
   - reject a claimed `(owner_type, owner_id, artifact_type, version,
     relative_path)` registration even when the destination bytes match.

   This preserves legitimate package models where different artifact types
   share one physical manifest path/version, while preventing two redraw
   completions from registering different IDs for the same storyboard
   version/path. Same-base sequential completion has one winner and one
   deterministic `TASK_PACKET_STALE`; the lock-time checks close the window
   where both callers validated before either commit.

   Coverage:

   - `test_two_same_base_completions_have_one_winner_and_one_stale_conflict`
   - `test_store_rejects_duplicate_storyboard_version_and_path_even_when_bytes_match`
   - `test_store_rejects_a_second_supersede_of_noncurrent_artifact`
   - `test_redraw_commit_rechecks_all_locked_artifact_statuses_under_lock`

3. **IMPORTANT 1 — validation happened after budget reservation**

   Preparation now validates the registered storyboard hash, exact formal
   panel bindings/bytes, current approvals, and approved visual bytes before
   emitting `STORYBOARD_REDRAW_RESERVED`. Storyboard, panel, or visual
   tampering therefore consumes no reservation and writes no packet/run.

   Coverage:

   - `test_redraw_prepare_validates_formal_bundle_before_reservation`
     parameterized over `storyboard`, `panel`, and `visual`.

4. **IMPORTANT 2 — grid had an extra storyboard dependency**

   Initial and redraw `STORYBOARD_GRID` artifacts now store only the exact
   ordered panel artifact IDs and hashes. The storyboard artifact is no longer
   an input.

   Coverage:

   - `test_storyboard_grids_bind_only_exact_ordered_panel_inputs`

5. **IMPORTANT 3 — retained gate test still required `ANIMATIC`**

   The retained `STORYBOARD_GATE` contract test now requires
   `STORYBOARD`, `STORYBOARD_GRID`, and `STORYBOARD_REVIEW`.

   Coverage:

   - `tests/test_discussion_and_stages.py::test_every_gate_requires_the_complete_explicit_reviewed_type_set`

6. **IMPORTANT 4 — media metadata retained an `ANIMATIC` alternative**

   Video import/review metadata now selects only artifact types beginning with
   `STORYBOARD`. The `ANIMATIC` compatibility alternative was deleted. The
   video-review test verifies that every recorded storyboard artifact ID maps
   to a current `STORYBOARD*` artifact.

   Coverage:

   - `tests/test_video_roughcut.py::test_video_review_stage_completion_is_bound_and_required_by_gate`

### RED evidence

Initial focused command:

```text
python -m pytest tests/test_storyboard_revisions.py -q
5 failed, 13 passed in 30.40s
```

The failures independently demonstrated:

- duplicate version/path registration was accepted;
- a tampered formal storyboard consumed a reservation before failing at packet
  commit;
- redraw packets omitted approved visual artifacts;
- a later sibling redraw staled the earlier replacement;
- grids included the storyboard as an extra input.

The explicit lock-window test then failed as expected:

```text
python -m pytest tests/test_storyboard_revisions.py::test_redraw_commit_rechecks_all_locked_artifact_statuses_under_lock -q
1 failed in 2.73s
```

It failed with `DID NOT RAISE`, proving that a locked visual input superseded
after service validation was not rechecked under the project lock.

The first broad four-file run reported:

```text
9 failed, 148 passed in 236.86s
```

Five failures exposed an over-broad first implementation of the store rule:
it incorrectly required globally sequential versions/paths and broke valid
multi-file CapCut package registrations. The rule was corrected to the exact
owner/type/version/path tuple and all five passed on the last-failed rerun.

The remaining four failures all had the original root error:

```text
INVALID_INPUT: character visual assets require a non-empty reference_name
```

These were retained Task 1 visual fixtures that had not migrated to the new
character contract. Per authorized conflict resolution, only character entries
received stable non-empty `reference_name` values; location entries were left
unchanged and production validation was not relaxed.

### GREEN evidence

Focused redraw suite:

```text
python -m pytest tests/test_storyboard_revisions.py -q
23 passed in 39.01s
```

Full discussion suite after the mechanical fixture migration:

```text
python -m pytest tests/test_discussion_and_stages.py -q
55 passed in 68.00s (0:01:07)
```

Final broad command:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_segments_storyboards_seedance.py tests/test_discussion_and_stages.py tests/test_video_roughcut.py -q -rs
160 passed in 241.17s (0:04:01)
```

`rg` found no `ANIMATIC` or `FFMPEG_REPORT` reference in
`ai_manga_workflow/services/media.py` or
`tests/test_discussion_and_stages.py`.

### Changed files in fix round 1

- `ai_manga_workflow/services/storyboard_revisions.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/media.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_discussion_and_stages.py`
- `tests/test_video_roughcut.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-2-report.md`

### Self-review

- Reservation remains a distinct immutable pre-dispatch event, but all bundle
  and approved-input validation now precedes it.
- Packet locks may include context artifacts that the agent is allowed to
  read, while formal panel dependency records contain only stable visual
  producers actually needed by that panel.
- Redraw completion preconditions are verified twice for different purposes:
  early validation provides precise task errors; lock-time validation is the
  concurrency authority.
- Artifact path uniqueness is checked on the exact owner/type/version/path
  identity, not on path alone, preserving existing aggregate/file artifacts
  that intentionally share bytes.
- Both grid variants bind ordered panels only. Targeted redraws preserve
  unaffected artifact IDs/hashes and no longer accidentally stale earlier
  replacements.
- No validation was skipped or weakened, no directory inference was added, no
  external API was introduced, and the deferred replay reason/authorization
  item was not changed.

### Commits

none (workspace is not a Git repository; Git was not initialized)
