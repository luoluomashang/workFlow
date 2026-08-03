# Task 5 one-round fix report

## Scope and process

- Read `AGENTS.md`, `agent.md`, the approved 2026-07-22 spec/plan, Task 5
  brief/report, and independent review round 1 before editing.
- Applied systematic debugging, TDD, code-review verification, and fresh
  completion verification.
- No subagent was delegated, no Git repository was initialized, and no
  deleted legacy path was restored.
- All runtime behavior remains local filesystem CLI plus local
  FFmpeg/ffprobe. No external platform API, SDK, credential, browser, GUI,
  database, TTS, editing, or publishing integration was added.

## RED evidence and root causes

The first focused run covered one minimal reproduction for each review item:

```text
python -m pytest \
  tests/test_delivery_e2e.py::test_final_gate_requires_the_exact_current_final_only \
  tests/test_delivery_e2e.py::test_replacing_final_pass_invalidates_delivery_and_rolls_phase_back \
  tests/test_delivery_e2e.py::test_failed_final_import_cleans_staging_and_staging_orphans_are_errors \
  tests/test_delivery_e2e.py::test_final_import_rejects_non_mp4_suffix_and_non_mp4_container \
  tests/test_segments_storyboards_seedance.py::test_animatic_cli_dry_run_is_deterministic_and_read_only \
  -q -p no:cacheprovider

5 failed in 26.11s
```

Expected failures:

1. FINAL_GATE accepted a type-set superset because generic approval
   validation used subset matching and had no exact final-specific check.
2. Delivery depended only on the final artifact; `APPROVAL_STALE` neither
   invalidated approval-bound delivery artifacts nor changed a non-PASS
   episode back from `DELIVERED`.
3. Final import copied before preflight but had no operation-wide cleanup;
   validation classified every unregistered file as a warning.
4. Final import preserved the external suffix and media facts did not expose
   the probed container.
5. Animatic parser/service had no dry-run path.

Two additional TDD cycles found and closed edge cases:

- A publication-gap test first failed because a formal final already moved
  by a valid pending transaction was reported as `ARTIFACT_ORPHAN`.
- A failed final import tree comparison first failed because the empty
  `staging/final-imports` category directory remained.

## Corrections

### Exact FINAL_GATE and delivery authority

- FINAL_GATE now requires episode scope, one sole current `FINAL_VIDEO`, and
  the exact ordered singleton artifact ID for PASS and non-PASS decisions,
  including dry-run.
- Delivery package and payload records bind the exact final approval ID.
- Event projection now stales that package and all its payload files whenever
  the bound approval becomes stale.
- A replacement PASS returns the episode to `FINAL_APPROVED`; MINOR_FIX,
  MAJOR_FIX, and REJECT return it to `FINAL_REVIEW` while preserving the
  repair record. Event-only rebuild reproduces the same state.

### Final import, MP4, staging, and validation

- Final import rejects every non-`.mp4` source with stable `INVALID_INPUT`.
- ffprobe facts now include the container name; final import requires the
  MP4 container family and always registers exact `final.vNN.mp4`.
- Operation-wide final staging cleanup covers copy/probe/preflight/replay,
  success, dry-run, and commit-before-intent failures.
- A real pending intent is preserved. Validation exempts only intent-bound
  staged/formal bytes whose command ID, actor, drafts, canonical paths, and
  hashes are recoverable; arbitrary staging content remains an error.
- `ARTIFACT_ORPHAN` maps to exit 4. Orphans under `staging/` and numbered
  episode production roots are errors; unrelated generic files remain
  warnings.
- Seedance files declared and hash-bound by the registered aggregate manifest
  are recognized as registered payloads rather than false orphans.
- Successful animatic and rough-cut builds remove their uncommitted FFmpeg
  scratch. The complete two-segment workflow leaves no staging files.

### Animatic dry-run

- `storyboard-animatic-build` exposes `--dry-run`.
- The service performs the same storyboard/current-version/FFmpeg preflight in
  a system temporary directory, constructs the real deterministic artifact
  plan, and returns deterministic artifact ID, path, and event types.
- Repeated dry-run output is byte-equivalent at the JSON level and leaves
  project events, registries, pending intents, files, staging, and directory
  tree unchanged.

## Fresh verification

Focused and regression suites:

```text
Task 5:
python -m pytest tests/test_delivery_e2e.py -q -p no:cacheprovider
13 passed in 75.23s

Task 3:
python -m pytest tests/test_segments_storyboards_seedance.py -q -p no:cacheprovider
58 passed in 62.86s

Task 4:
python -m pytest tests/test_video_roughcut.py -q -p no:cacheprovider
26 passed in 92.40s

Tasks 1-2:
python -m pytest tests/test_kernel.py tests/test_discussion_and_stages.py -q -p no:cacheprovider
112 passed in 67.07s

Final full suite after every production change:
python -m pytest -q -p no:cacheprovider
209 passed in 297.13s
```

Static/runtime evidence:

```text
python -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<external task temp> python -B -m compileall -q ai_manga_workflow tests
exit 0

python -I -B -c "<explicit repo path>; ai_manga_workflow.cli --help"
exit 0; 22 commands, including storyboard animatic, final import, and delivery
```

Final scans:

```text
forbidden legacy imports: 0
forbidden legacy terms: 0
repository .srt files: 0
external integration imports: 0
legacy targets remaining: 0
protected targets missing: 0
repository __pycache__ directories: 0
repository .pyc files: 0
git rev-parse --is-inside-work-tree: 128 (not a Git repository)
```

Boundary-word matches are only explicit prohibitions in `README.md` /
`agent.md` and the local Seedance operator guide's prohibition of subtitles
and independent TTS.

The four pytest-generated `__pycache__` directories were moved, not
irreversibly deleted, to:

```text
C:\Users\qwert147\AppData\Local\Temp\codex-workflow-task5-fix-pycache-20260724
```

No user-created project outside the repository was touched.
