# Task 5 implementation report

## Scope and rules checkpoint

- Read in full before editing: `AGENTS.md`, `agent.md`, the approved
  2026-07-22 design and Task 5 plan section, `task-5-brief.md`, and the final
  Task 1–4 review reports.
- No Git repository was initialized and no subagent was dispatched.
- Implementation remains local-filesystem-only with local FFmpeg/ffprobe.
- Only the Task 5 authorized source/test/docs paths will be changed. Legacy
  deletion will occur only after the required import scan.

## TDD RED evidence

After adding `tests/test_delivery_e2e.py` and its test helpers, the first
well-formed feature run was:

```text
python -m pytest tests/test_delivery_e2e.py -q
FF [100%]
2 failed in 12.53s
exit code 1
```

Both failures are the expected missing-feature failures:

1. `delivery-build` exits `2` because the CLI command is not registered,
   instead of reaching the required `GATE_NOT_PASSED` preflight (`exit 3`).
2. The truthful full-workflow helper reaches `final-import`, which exits
   nonzero because that CLI command is not registered.

An earlier test harness run exposed two fixture/setup errors
(`two_segment_project` was not imported into the test module and video repair
submission included more than the required raw/review pair). Those test-only
errors were corrected before the recorded RED run; no production code had
been changed.

## Implemented Task 5 surface

- Added real `final-import` with safe local staging, exact current
  `ROUGH_CUT_GATE PASS`, canonical CapCut package revalidation, usable A/V
  ffprobe facts, immutable `final.vNN.mp4`, deterministic command facts,
  semantic replay/reuse, publication-gap-compatible commit, and
  `FINAL_REVIEW` only.
- Kept `FINAL_GATE` episode-only and exact-hash-bound; PASS sets
  `FINAL_APPROVED` and repeated decisions retain one current approval.
- Added `delivery-build` with exact current FINAL_GATE PASS, repair blocking,
  current-file rehash/probe, immutable `delivery.vNN/`, deterministic
  `delivery_manifest.json` and `SHA256SUMS`, exact three-file allowlist, full
  payload registration, replay/reuse, version-safe regeneration, and
  `DELIVERED`.
- Superseding a final now invalidates the prior final approval and delivery
  through registered artifact dependencies while preserving old bytes.
- Added read-only dry-run behavior for approval, segment/final import,
  rough-cut/CapCut/delivery builds. Focused tests compare file hashes and
  directory trees before/after.
- Expanded deterministic validation for exact CapCut/delivery roots, approval
  hash/staleness, duplicate current versions, stale task packets, segment
  order/continuity, invalid media facts and open blocking repairs.
- Episode `status` now includes ordered segment phase facts and ends at
  `DELIVERED`; event-only rebuild deletes/recreates only the five registry
  projections and reproduces byte-equivalent status.
- Added the required helpers and a truthful two-segment workflow. It uses all
  eight public gates, Task 3 artifacts/packages for both segments, one
  isolated reject/repair/reimport/submit/reapprove cycle, real local A/V media
  and FFmpeg rough cut, CapCut handoff, final import, final gate and delivery.

## Legacy removal checkpoint

Before removal, the authorized runtime/test scan was:

```text
rg -n "ai_manga_workflow\.(commands|agent_runs|constants|csv_contracts|domain|manifests|prechecks|scaffolder|seedance|series_contracts|templates|validators|workflow)" ai_manga_workflow/cli.py ai_manga_workflow/kernel ai_manga_workflow/services tests
AUTHORIZED_SURFACE_FORBIDDEN_IMPORT_SCAN: no matches
```

The following exact approved repository paths were removed:

```text
ai_manga_workflow/commands/
ai_manga_workflow/agent_runs.py
ai_manga_workflow/constants.py
ai_manga_workflow/csv_contracts.py
ai_manga_workflow/domain.py
ai_manga_workflow/manifests.py
ai_manga_workflow/prechecks.py
ai_manga_workflow/scaffolder.py
ai_manga_workflow/seedance.py
ai_manga_workflow/series_contracts.py
ai_manga_workflow/templates.py
ai_manga_workflow/validators.py
ai_manga_workflow/workflow.py
sample_projects/
docs/ai_manga_drama_codex_workflow.md
docs/ai_manga_drama_goal_design_dev_manual.md
docs/superpowers/plans/2026-07-05-series-seedance-workflow.md
docs/superpowers/specs/2026-07-05-series-seedance-workflow-design.md
```

Deletion mechanics and recovery:

- 273 UTF-8/text files were deleted through `apply_patch`.
- `apply_patch` cannot read binary PNG/JPEG/PYC payloads. The 64 binary or
  generated remnants, plus later generated package/test pycache directories,
  were moved out of the repository from the two already verified approved
  roots. This is recoverable at
  `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-task5-legacy-binaries-20260724-0630`.
- All 18 repository targets now report absent. The protected
  `docs/references/`, approved 2026-07-22 design/plan, `.superpowers/`,
  `AGENTS.md` and `agent.md` remain present.
- No pre-existing path or user-created project outside the repository was
  read, changed or removed. The only external writes are the task-created
  recoverable temp checkpoint above and the task-created compileall cache
  below.

After removal:

```text
FORBIDDEN_IMPORT_SCAN_AFTER_REMOVAL: no matches
LEGACY_TARGETS_REMAINING=0
PROTECTED_TARGETS_MISSING=0
repository *.srt files: none
repository *.pyc files: 0
```

## Documentation and package surface

- Rewrote `README.md` for the final command surface, eight gates, neutral
  `--command-id` sequence, numbered episode directories, JSON/error/dry-run
  behavior, FFmpeg prerequisites, manual Seedance export/import, manual
  CapCut handoff, recovery, exact delivery and no external API.
- Included the plan's exact five-step manual specialist/imagegen smoke
  procedure and kept it outside pytest.
- Updated `agent.md` with the local-only boundary, real-subagent protocol,
  all eight gates, sequential panel values `1/2/3/4/6/9`, native audio and
  no-SRT rule.
- Set both package version declarations to `0.2.0`.

## Fresh verification evidence

Focused and regression tests after implementation and removal:

```text
Task 5:
python -m pytest tests/test_delivery_e2e.py -q
8 passed in 45.15s

Task 4:
python -m pytest tests/test_video_roughcut.py -q
26 passed in 91.86s

Task 3:
python -m pytest tests/test_segments_storyboards_seedance.py -q
57 passed in 60.93s

Tasks 1-2:
python -m pytest tests/test_kernel.py tests/test_discussion_and_stages.py -q
112 passed in 66.60s

Full:
python -m pytest -q
203 passed in 263.54s
```

Final post-matrix TDD check: repeated approval dry-runs initially differed
only by random planned `approval_id`; the focused test failed as expected.
Dry-run approval IDs now use UUID5 over all semantic inputs. Fresh evidence
after that final production change supersedes the earlier Task 5/full timings:

```text
python -m pytest tests/test_delivery_e2e.py -q
8 passed in 45.72s

python -m pytest -q
203 passed in 263.04s

python -m ruff check --no-cache ai_manga_workflow tests
All checks passed!
```

Static and interpreter checks:

```text
python -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<task-created system temp> python -m compileall -q ai_manga_workflow tests
COMPILEALL: passed

python -I -B -c "<explicit repo path>; ai_manga_workflow.cli --help"
exit 0; complete 22-command surface includes final-import and delivery-build

PYTHONDONTWRITEBYTECODE=1 python -m ai_manga_workflow.cli --help
exit 0; same complete command surface
```

The requested legacy-name scan has four remaining matches, all deliberate
negative fixtures named `subtitles.srt` in Task 3/4/5 tests. Each adds a
forbidden file and asserts rejection; no `.srt` exists in the repository.
There are no `selected_cell`, `select-first-candidate`,
`audio-subtitle-pack`, `publish-pack`, or `jimeng` matches. Boundary terms in
runtime/docs are exclusively prohibitions, suffix rejection checks, or the
statement that independent TTS is forbidden; no API/SDK/login/upload/polling,
browser/GUI, database, TTS, editing or publishing integration exists.

Final file listing contains only:

```text
ai_manga_workflow/{__init__.py,cli.py,kernel/,services/}
tests/{__init__.py,helpers.py,test_kernel.py,test_discussion_and_stages.py,
test_segments_storyboards_seedance.py,test_video_roughcut.py,
test_delivery_e2e.py}
docs/superpowers/plans/2026-07-22-segment-production-kernel.md
docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md
```

Git checkpoint:

```text
git rev-parse --is-inside-work-tree
fatal: not a git repository (or any of the parent directories): .git
```

Git was not initialized, no commit was attempted, and the final checkpoint is
the verified filesystem state above.
