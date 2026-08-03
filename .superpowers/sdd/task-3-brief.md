# Task 3: Segment Planning, Canonical Visuals, Sequential Storyboards, and Seedance Packages

## Deliverable

Approved scripts and canonical assets lead to a validated segment plan,
variable sequential panels, silent FFmpeg animatics, and one prechecked
native-audio Seedance package per segment.

This remains a local file-based CLI workbench. Do not add real image/video
generation, Seedance submission, login, polling, TTS, editing, publishing,
database, GUI, SDK, credentials, upload, or download integration. `imagegen`
is only task metadata for a real Codex specialist subagent or manual import.
Do not generate SRT. Seedance provides native audio/video; prompt text must
explicitly forbid subtitles and readable text.

## Files

- Create `ai_manga_workflow/services/segments.py`
- Create `ai_manga_workflow/services/storyboards.py`
- Create `ai_manga_workflow/services/seedance.py`
- Create `tests/test_segments_storyboards_seedance.py`
- Modify `tests/helpers.py`
- Modify `ai_manga_workflow/services/stages.py`
- Modify `ai_manga_workflow/services/approvals.py`
- Modify `ai_manga_workflow/cli.py`
- Modify `ai_manga_workflow/kernel/projections.py`

Do not delete legacy modules in this task; cleanup is reserved for Task 5.

## Required interfaces

- `validate_segment_plan(data: dict, project: dict) -> tuple[SegmentManifest, ...]`
- `register_segment_plan(store, source, episode_id, command_id, actor) -> CommandResult`
- `validate_storyboard(data: dict, segment: SegmentManifest, approved_asset_hashes: set[str]) -> None`
- `build_animatic(store, segment_id, command_id, actor, ffmpeg_bin="ffmpeg") -> CommandResult`
- `build_seedance_package(store, segment_id, command_id, actor, dry_run=False) -> CommandResult`
- `precheck_seedance_package(store, segment_id) -> ValidationReport`
- Test model `WorkflowFixture(root: Path, episode_root: Path, store: ProjectStore, manifest: dict, segment: SegmentManifest | None, asset_hashes: set[str])`
- Test builders `write_valid_png_fixture`, `segment_plan`,
  `sequential_storyboard`; fixtures `approved_visual_project`,
  `approved_segment_project`, `prechecked_storyboard_project`

Use the Task 1/2 event store, projections, bounded stage packets, artifact
registration, approval and replay/recovery contracts. Do not create a second
state system.

## Stage contracts and artifact mappings

Add:

```python
{
    "segment_plan": {
        "role": "segment_director",
        "required_gates": ("SCRIPT_GATE", "VISUAL_GATE"),
        "required_outputs": ("segments.json", "segment_review.md"),
        "next_phase": "SEGMENT_DRAFT",
    },
    "storyboard": {
        "role": "storyboard_designer",
        "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
        "required_outputs": ("storyboard.json", "contact_sheet.png"),
        "required_output_globs": ("panels/panel_*.png",),
        "next_phase": "STORYBOARD_DRAFT",
        "required_tool": "imagegen_or_manual_import",
    },
    "storyboard_review": {
        "role": "storyboard_director",
        "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
        "required_outputs": ("storyboard_review.md",),
        "next_phase": "STORYBOARD_DRAFT",
    },
    "seedance_review": {
        "role": "seedance_prompt_director",
        "required_gates": ("STORYBOARD_GATE",),
        "required_outputs": ("generation_feasibility.md",),
        "next_phase": "VIDEO_PRODUCTION",
    },
}
```

Map:

- `segments.json` → `SEGMENT_PLAN`
- `segment_review.md` → `SEGMENT_REVIEW`
- `storyboard.json` → `STORYBOARD`
- `contact_sheet.png` → `STORYBOARD_CONTACT_SHEET`
- `panels/panel_*.png` → `STORYBOARD_PANEL`
- `storyboard_review.md` → `STORYBOARD_REVIEW`
- `generation_feasibility.md` → `SEEDANCE_FEASIBILITY`

Visual catalog entries require `asset_id`, `asset_type`, `canonical_file`,
`fixed_traits`, `variable_traits`, `forbidden_drift`, and
`applicable_segments`. Register one canonical version per asset. Retain
`attempts/**` only as run evidence; never register it as a selectable artifact.

## Segment validation

`segments.json` contains `episode_id` and ordered `segments`. Every segment
contains:

```text
segment_id, order, target_duration_seconds, panel_count, story_beats,
dialogue_intent, audio_intent, visual_continuity, entry_state, exit_state,
character_asset_ids, location_asset_ids, prop_asset_ids
```

Reject duplicate IDs/orders, order gaps, duration absent from
`seedance_allowed_durations_seconds`, duration above 15, panel count outside
`1/2/3/4/6/9`, beat-count mismatch, unknown/unapproved assets, and adjacent
`exit_state`/`entry_state` mismatch. Register the full plan and segment
projections only after the complete file validates. `SEGMENT_GATE` reviews the
complete plan artifact; partial plans cannot pass.

```python
def recommend_panel_count(beat_count: int) -> int:
    for allowed in (1, 2, 3, 4, 6, 9):
        if beat_count <= allowed:
            return allowed
    raise CommandFailure(
        "INVALID_INPUT",
        "More than nine beats must be split into multiple segments",
    )
```

Panels are consecutive time beats, never candidates.

## Storyboard validation and animatic

`storyboard.json` has exactly one panel per segment beat. Each panel requires:

```text
panel_id, sequence_index, story_beat, composition, character_positions,
action, expression, camera_intent, continuity_state, visual_asset_hashes,
image_path
```

Reject `candidate_label`, duplicate/missing sequence indices, paths outside the
storyboard root, wrong panel count, or any unapproved asset hash.

`build_animatic` reads panels in sequence and writes
`04_storyboards/{segment_id}/animatic.mp4`. It is a technical preview with no
dialogue, subtitles, or audio stream. Use real FFmpeg:

```python
command = [
    ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path),
    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
    "-r", "24", "-an", "-c:v", "libx264", str(output_path),
]
```

Panel durations sum to the target segment duration. Capture argv, return code,
stdout/stderr, input hashes and output hash in
`reports/ffmpeg/{run_id}.json`. Nonzero exit raises `FFMPEG_FAILED`, registers
no animatic and advances nothing.

`STORYBOARD_GATE` requires storyboard, animatic and storyboard-review for the
same scope. Segment PASS approves one segment. Episode PASS requires valid
artifacts for every active ordered segment and records every reviewed hash.
Seedance package creation must verify the current segment's hash-bound approval;
an episode approval cannot hide missing segment artifacts.

## Seedance package

Write exactly one package per segment under
`05_seedance_tasks/{segment_id}/`:

- `segment.json`
- `prompt.md`
- `references.csv`
- `continuity.md`
- `operator_guide.md`
- `precheck.json`

Packages reference approved hashes, not a selected grid cell. Prompt order:
narrative goal, anchors, timed performance, camera, native audio, continuity,
hard negatives.

Use this exact substring:

```python
NO_TEXT_CONSTRAINT = (
    "禁止生成任何字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印；"
    "画面内不得出现可读文本。"
)
```

Precheck verifies all six files, duration, segment/storyboard hashes,
reference existence/hash, sequential panel mapping,
`audio_intent.mode == "native_audio_video"`, non-empty dialogue/environment/
SFX/music intent fields, and the exact hard-negative constant. Record
`VIDEO_TASK_PRECHECKED` only after every check passes. `operator_guide.md`
must state that the CLI does not submit to Seedance.

Add CLI commands:

- `storyboard-animatic-build`
- `seedance-pack-build`

Segment and visual/storyboard registration remains through `stage-complete`.

## Required tests and acceptance

Follow TDD. At minimum cover:

- Legal panel counts `1, 2, 3, 4, 6, 9`
- Illegal counts `0, 5, 7, 8, 10` return `INVALID_PANEL_COUNT`
- Duplicate sequence index or any `candidate_label` returns
  `INVALID_STORYBOARD_SEQUENCE`
- Segment duration is positive, permitted by the manifest and at most 15
- Adjacent segment state continuity and exact beat/panel count
- Unknown or unapproved canonical assets
- A real valid-PNG FFmpeg animatic with no audio stream
- FFmpeg failure atomicity
- Segment and episode scoped STORYBOARD_GATE completeness
- Package native audio mode and non-empty audio intent
- Exact no-text constraint appears in prompt
- No `.srt` exists anywhere in the package
- Package precheck is deterministic, hash-bound and one-to-one per segment
- Command replay does not duplicate events, artifacts, versions, packages or
  precheck records; changed payload with reused command ID conflicts
- Formal files, locked inputs and approved facts are rehashed before replay/use

Run:

```powershell
python -m pytest tests/test_segments_storyboards_seedance.py -q
python -m pytest -q
rg -n -i "selected_cell|candidate|select-first|subtitles\.srt" ai_manga_workflow/kernel ai_manga_workflow/services tests
```

The final search must find no runtime contract that treats panels as candidates
and no SRT generation. Tests may mention forbidden strings only to assert
rejection.

Write the implementation and TDD report to
`.superpowers/sdd/task-3-report.md`. Return one of `DONE`,
`DONE_WITH_CONCERNS`, `NEEDS_CONTEXT`, or `BLOCKED`, plus the exact test
commands/results and concern summary. Do not initialize Git.
