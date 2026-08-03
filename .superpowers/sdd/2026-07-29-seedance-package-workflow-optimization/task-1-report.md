# Task 1 report — Segment and visual-reference contract migration

## Status

DONE. The segment contract no longer has `audio_intent`; character visual
assets now carry a required stable `reference_name`; redraw counters are
initialized by the manifest; and the required three-file test group passes.

## User-confirmed scope expansion

The user confirmed that the global contract and complete Task 1 test group
take precedence over the original production-file list.  The minimal extension
therefore updates only these existing audio consumers:

- `ai_manga_workflow/services/storyboards.py`, to reconstruct the new
  `SegmentManifest` shape.
- `ai_manga_workflow/services/seedance.py`, to remove its import and use of
  `validate_audio_intent` and its old audio field serialization/prompt text.

No Task 2 panel-grid/redraw behavior or Task 4 package slimming was added.

## RED evidence

Command:

```powershell
python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py -k "audio_plan or variable_duration or reference_name" -q
```

Pre-implementation result: `2 failed, 128 deselected in 2.82s` (exit 1).

- The no-audio 9-second segment was rejected with `INVALID_INPUT: segment is
  missing required fields`, proving `audio_intent` was still mandatory.
- A real local visual-stage completion with a character missing
  `reference_name` returned success instead of `INVALID_INPUT`.

The tests exercise the real segment validator and local stage-completion CLI;
they do not assert mocks or source text.

## GREEN evidence

Focused regression command after the implementation:

```powershell
python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py -k "audio_plan or variable_duration or reference_name" -q
```

Result: `2 passed, 128 deselected in 1.85s` (exit 0).

Required complete Task 1 group:

```powershell
python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py -q
```

Result: `125 passed in 89.75s (0:01:29)` (exit 0).

Final targeted contract scan found no `audio_intent` or
`validate_audio_intent` in the Task 1 production files, and confirmed the new
redraw, reference-name, and `dialogue_feasibility` fields are present.

## Implementation

- `SegmentManifest` now has the specified field order, imports
  `dataclasses.field`, has no audio field, and initializes
  `full_auto_redraws_used=0` and `panel_auto_redraws_used={}`.
- Segment planning no longer validates, accepts, or emits planning-audio data;
  the approved project duration list remains the duration authority.
- The segment-plan task packet no longer requests audio and its review check is
  `dialogue_feasibility`.
- Visual catalog validation requires a non-empty `reference_name` only for
  character entries.  Completion persists it as character `VISUAL_ASSET`
  metadata, recovery uses the same exact metadata projection, and VISUAL_GATE
  compares it against the catalog.
- Storyboard and Seedance consumers no longer read the removed audio contract.
- Segment, visual, and manifest fixtures were mechanically migrated; old audio
  compatibility/legacy-inference tests were removed rather than preserved.

## Changed files

- `ai_manga_workflow/kernel/models.py`
- `ai_manga_workflow/services/segments.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/approvals.py`
- `ai_manga_workflow/services/storyboards.py` (user-confirmed minimal extension)
- `ai_manga_workflow/services/seedance.py` (user-confirmed minimal extension)
- `tests/helpers.py`
- `tests/test_kernel.py`
- `tests/test_segments_storyboards_seedance.py`
- `tests/test_visual_references.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-1-report.md`

## Self-review

- New regression tests observed expected RED failures before the production
  changes and passed afterward.
- Character-name validation is behavioral: completion rejects a real malformed
  catalog and succeeds once the name is supplied.
- No external generation, editing, TTS, publishing, browser, GUI, credential,
  database, legacy directory, command, or compatibility layer was added.
- The eight human gates and local-file authority model remain unchanged.
- The workspace has no `.git`; no repository was initialized.

## Problems

None remaining for Task 1's required test scope.

## Commits

`none (non-Git workspace per plan)`
