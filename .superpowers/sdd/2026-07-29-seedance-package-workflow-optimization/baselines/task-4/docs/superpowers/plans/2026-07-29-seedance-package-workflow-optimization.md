# Seedance Storyboard and Package Workflow Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove storyboard animatic video generation, reuse versioned storyboard images, compile and review time-coded Seedance prompts, and export a three-content-type operator package.

**Architecture:** Keep the event-backed local workbench and eight human gates. Add deterministic storyboard-grid and redraw-budget services, add structured prompt/compiler/reviewer artifacts before `STORYBOARD_GATE`, then rebuild the existing Seedance package service as a lean exporter. External Seedance generation, native-video import, rough cut, CapCut handoff, and final delivery remain downstream and unchanged in purpose.

**Tech Stack:** Python 3.11+, pytest, Pillow for deterministic PNG grid assembly, local JSONL events and SHA-256 artifact registry.

## Global Constraints

- The repository remains local-only and must not integrate Seedance, image-generation, TTS, CapCut, publishing, browser, or GUI APIs.
- A segment duration is variable, must be project-allowed, and must remain in `(0, 15]`; it is not fixed at 15 seconds.
- Panel count remains exactly one of `1, 2, 3, 4, 6, 9`, with one story beat and one prompt shot per panel.
- Prompt time ranges must be ordered and stay within segment duration; continuity and full-duration coverage are not required.
- Dialogue is stored structurally but compiled into the action chain with `{actual dialogue}` syntax.
- The final operator folder contains exactly one prompt, one storyboard grid, and character images used by the segment.
- The prompt must not refer to storyboard cells with `@图片N`; character names are bound manually by the user in Dreamina.
- No standalone audio plan, TTS, BGM plan, subtitle file, SRT, or animatic video is created.
- Initial storyboard generation consumes no redraw budget. Panel and full-set automatic redraw budgets are separate and each allow two attempts; every later attempt requires explicit user authorization.
- `STORYBOARD_GATE` remains a human gate and binds actual artifact IDs and SHA-256 values. `VIDEO_GATE`, `ROUGH_CUT_GATE`, and `FINAL_GATE` remain active downstream.
- No old-directory, old-command, or old-data compatibility layer is added.
- Online inspiration research is not part of this implementation.
- The workspace currently has no `.git` directory. Do not initialize Git during execution. Run every listed verification; if execution later occurs in a real worktree, use the supplied commit command.

---

## File Structure Map

### New focused modules

- `ai_manga_workflow/services/storyboard_revisions.py`: deterministic grid assembly, redraw reservation, budget checks, targeted/full redraw merge rules.
- `ai_manga_workflow/services/seedance_prompts.py`: prompt-source schema, deterministic compiler, timing/dialogue/mapping validation, specialist-review validation.
- `tests/test_storyboard_revisions.py`: redraw limits, reuse, grid order, and no-animatic behavior.
- `tests/test_seedance_prompts.py`: prompt compiler, non-contiguous timing, dialogue placement, and review binding.

### Existing modules with changed responsibility

- `ai_manga_workflow/kernel/models.py`: segment contract without `audio_intent`; redraw counter projection fields.
- `ai_manga_workflow/kernel/projections.py`: project redraw reservation events and precise dependent invalidation.
- `ai_manga_workflow/kernel/store.py`: validate nested lean-package files and their registered hashes.
- `ai_manga_workflow/services/segments.py`: validate variable-duration segment plans without an audio planning object.
- `ai_manga_workflow/services/stages.py`: new storyboard redraw, Seedance prompt, and Seedance prompt review stage contracts.
- `ai_manga_workflow/services/storyboards.py`: keep storyboard validation/bundle lookup; remove FFmpeg animatic implementation.
- `ai_manga_workflow/services/approvals.py`: bind grid, prompt, prompt review, storyboard review, and relevant character assets at `STORYBOARD_GATE`.
- `ai_manga_workflow/services/seedance.py`: export and precheck the lean operator folder.
- `ai_manga_workflow/services/media.py`: consume the new package manifest and remove animatic evidence.
- `ai_manga_workflow/cli.py`: remove the animatic command and add redraw preparation arguments.
- `tests/helpers.py`: build test projects through prompt review and the revised storyboard gate.
- `tests/test_segments_storyboards_seedance.py`: replace legacy animatic/six-file/audio-plan assertions.
- `tests/test_discussion_and_stages.py`: update explicit gate type sets.
- `tests/test_kernel.py`, `tests/test_video_roughcut.py`, `tests/test_delivery_e2e.py`: update segment construction and preserve downstream behavior.
- `pyproject.toml`: declare Pillow.
- `agent.md`, `README.md`, and the two superseded workflow specs: align written contracts with the approved design.

---

### Task 1: Update Segment and Visual Reference Contracts

**Files:**
- Modify: `ai_manga_workflow/kernel/models.py:9-153`
- Modify: `ai_manga_workflow/services/segments.py:44-255`
- Modify: `ai_manga_workflow/services/stages.py:16-68,670-725,830-940,1870-1993`
- Modify: `ai_manga_workflow/services/approvals.py:90-179`
- Modify: `tests/helpers.py:96-124`
- Modify: `tests/test_kernel.py:74-102`
- Modify: `tests/test_segments_storyboards_seedance.py:116-360,711-829,1481-1645`
- Modify: `tests/test_visual_references.py:237-262`

**Interfaces:**
- Produces: `SegmentManifest` without `audio_intent`.
- Produces: character `VISUAL_ASSET.media_metadata["reference_name"]: str`.
- Produces: segment records with `full_auto_redraws_used: int` and `panel_auto_redraws_used: dict[str, int]`, both initialized empty/zero.
- Consumes: project `seedance_allowed_durations_seconds` and approved visual asset IDs.

- [ ] **Step 1: Write failing contract tests**

Add tests that remove `audio_intent`, use a non-15-second allowed duration, and require a character reference name:

```python
def test_segment_plan_needs_no_audio_plan_and_accepts_variable_duration():
    project = {
        "seedance_allowed_durations_seconds": [9.0],
        "approved_visual_assets": {"character-phibee", "location-panda"},
    }
    data = {
        "episode_id": "ep001",
        "segments": [{
            "segment_id": "seg-001",
            "order": 1,
            "target_duration_seconds": 9.0,
            "panel_count": 2,
            "story_beats": ["建立场景", "角色反应"],
            "dialogue_intent": "菲比啾比只说自己的名字",
            "visual_continuity": "真实熊猫基地，二维角色保持原画风",
            "entry_state": "戴帽",
            "exit_state": "摘帽",
            "character_asset_ids": ["character-phibee"],
            "location_asset_ids": ["location-panda"],
            "prop_asset_ids": [],
        }],
    }

    (segment,) = validate_segment_plan(data, project)

    assert segment.target_duration_seconds == 9.0
    assert not hasattr(segment, "audio_intent")
    assert segment.full_auto_redraws_used == 0
    assert segment.panel_auto_redraws_used == {}
```

Add a visual-catalog test whose character entry lacks `reference_name` and assert `INVALID_INPUT`; add the field `"reference_name": "菲比啾比"` and assert completion succeeds.

- [ ] **Step 2: Run the new tests and verify the old contract fails**

Run:

```powershell
python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py -k "audio_plan or variable_duration or reference_name" -q
```

Expected: FAIL because `audio_intent` is still required and character metadata has no `reference_name`.

- [ ] **Step 3: Remove the planning-audio object and add redraw/reference fields**

Change the model to this field order:

```python
@dataclass(frozen=True, slots=True)
class SegmentManifest:
    segment_id: str
    episode_id: str
    order: int
    time_range: str
    target_duration_seconds: float
    panel_count: int
    story_beats: tuple[str, ...]
    dialogue_intent: str
    visual_continuity: str
    entry_state: str
    exit_state: str
    active_storyboard_artifact_id: str | None
    active_seedance_task_artifact_id: str | None
    active_raw_video_artifact_id: str | None
    active_approved_video_artifact_id: str | None
    current_phase: str
    full_auto_redraws_used: int = 0
    panel_auto_redraws_used: dict[str, int] = field(default_factory=dict)
```

Import `field` from `dataclasses`. Delete `validate_audio_intent`, `_structured_audio_intent`, and audio-specific segment-plan validation. Remove `audio_intent` from `SEGMENT_PLAN_OUTPUT_CONTRACT`; replace the segment review check `"audio"` with `"dialogue_feasibility"`.

Require a non-empty `reference_name` only when `asset_type == "character"`. Preserve it in visual artifact metadata and include it in `_validate_visual_gate_catalog`’s exact metadata comparison.

- [ ] **Step 4: Update all segment and visual fixtures mechanically**

Delete `audio_intent` from segment JSON fixtures and calls to `SegmentManifest`. Add stable character names such as:

```python
{
    "asset_id": "character-phibee",
    "asset_type": "character",
    "reference_name": "菲比啾比",
    "canonical_file": "assets/phibee.png",
    "fixed_traits": ["identity"],
    "variable_traits": ["expression"],
    "forbidden_drift": ["hair", "costume"],
    "applicable_segments": ["seg-001"],
}
```

Do not add an audio compatibility inference path.

- [ ] **Step 5: Run the contract test group**

Run:

```powershell
python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py -q
```

Expected: PASS with no test requiring `audio_intent`.

- [ ] **Step 6: Create a checkpoint**

If running in a Git worktree:

```powershell
git add ai_manga_workflow/kernel/models.py ai_manga_workflow/services/segments.py ai_manga_workflow/services/stages.py ai_manga_workflow/services/approvals.py tests/helpers.py tests/test_kernel.py tests/test_segments_storyboards_seedance.py tests/test_visual_references.py
git commit -m "refactor: simplify segment and character reference contracts"
```

If the workspace remains non-Git, do not initialize it; retain the passing test output in the execution handoff.

---

### Task 2: Replace Animatics with Deterministic Grids and Budgeted Redraws

**Files:**
- Create: `ai_manga_workflow/services/storyboard_revisions.py`
- Create: `tests/test_storyboard_revisions.py`
- Modify: `pyproject.toml`
- Modify: `ai_manga_workflow/services/storyboards.py:1-818`
- Modify: `ai_manga_workflow/services/stages.py:70-158,247-279,328-364,470-667,770-1210,1513-2060`
- Modify: `ai_manga_workflow/kernel/projections.py:166-252`
- Modify: `ai_manga_workflow/cli.py:20-30,222-239,430-444`
- Modify: `tests/test_segments_storyboards_seedance.py:414-567,987-1480,1802-2022`
- Modify: `tests/helpers.py:308-391,421-592`

**Interfaces:**
- Produces: `STORYBOARD_GRID` artifact generated from current `STORYBOARD_PANEL` images.
- Produces: `reserve_storyboard_redraw(store, segment_id, mode, panel_id, reason, user_authorized, command_id, actor) -> CommandResult`.
- Produces: `build_storyboard_grid(panel_paths: Sequence[Path], output: Path) -> None`.
- Produces events: `STORYBOARD_REDRAW_RESERVED` with `mode`, `panel_id`, `automatic`, `user_authorized`, `reason`, and resulting counters.
- Consumes: current storyboard JSON, panels, segment redraw counters, and approved visual inputs.

- [ ] **Step 1: Add Pillow and failing grid/redraw tests**

Add:

```toml
dependencies = ["Pillow>=10.0"]
```

Test row-major assembly with four single-color 8×8 PNGs:

```python
def test_grid_is_row_major_without_labels(tmp_path):
    colors = ("red", "green", "blue", "yellow")
    panels = []
    for index, color in enumerate(colors, 1):
        path = tmp_path / f"panel_{index:03d}.png"
        Image.new("RGB", (8, 8), color).save(path)
        panels.append(path)
    output = tmp_path / "多宫格分镜.png"

    build_storyboard_grid(panels, output)

    with Image.open(output) as grid:
        assert grid.size == (16, 16)
        assert grid.getpixel((4, 4)) == (255, 0, 0)
        assert grid.getpixel((12, 4)) == (0, 128, 0)
        assert grid.getpixel((4, 12)) == (0, 0, 255)
        assert grid.getpixel((12, 12)) == (255, 255, 0)
```

Add parameterized tests proving:

- panel redraw reservations 1 and 2 succeed automatically;
- the third fails with `REDRAW_AUTHORIZATION_REQUIRED`;
- the third succeeds only with `user_authorized=True`;
- full-set and per-panel counters do not reset or consume each other;
- preparing initial `storyboard` again after a current storyboard exists fails with `REDRAW_REQUIRED`.

- [ ] **Step 2: Verify the tests fail before implementation**

Run:

```powershell
python -m pytest tests/test_storyboard_revisions.py -q
```

Expected: FAIL because the module and redraw events do not exist.

- [ ] **Step 3: Implement deterministic grid assembly**

Use these exact layouts:

```python
GRID_LAYOUTS = {
    1: (1, 1),
    2: (2, 1),
    3: (3, 1),
    4: (2, 2),
    6: (3, 2),
    9: (3, 3),
}
```

`build_storyboard_grid` must:

- reject unsupported counts;
- open every panel with Pillow and call `verify()`;
- require identical width, height, and image mode;
- create a canvas with no labels, borders, captions, or unused cells;
- paste panels in sequence order;
- save a deterministic PNG to the supplied staging path.

Remove `build_animatic`, `_animatic_commit_plan`, recovery/report helpers, subprocess/tempfile imports, and `ANIMATIC`/`FFMPEG_REPORT` registration from `storyboards.py`.

- [ ] **Step 4: Implement redraw reservation and stage contracts**

Add `storyboard_redraw` as a segment-scoped specialist stage. `storyboard-redraw-prepare` must require:

```text
--segment-id
--mode panel|full
--reason
--command-id
--actor
--panel-id       required only for panel mode
--user-authorized
```

The reservation rules are:

```python
limit = 2
used = (
    segment["full_auto_redraws_used"]
    if mode == "full"
    else segment["panel_auto_redraws_used"].get(panel_id, 0)
)
if used >= limit and not user_authorized:
    raise CommandFailure(
        "REDRAW_AUTHORIZATION_REQUIRED",
        "automatic storyboard redraw limit reached",
        {"mode": mode, "panel_id": panel_id, "used": used},
    )
```

Require a non-empty reason. Reserve and increment before dispatch so concurrent preparations cannot exceed the automatic limit. Every over-limit attempt requires a fresh `user_authorized=True` reservation.

For `mode=panel`, the packet requires `panel_update.json` and exactly
`panels/panel_NNN.png`. For `mode=full`, it requires `storyboard.json` and the full exact panel sequence. Neither mode asks the agent to produce a grid.

- [ ] **Step 5: Merge revisions and register immutable artifacts**

On initial storyboard completion and full redraw completion:

- validate all panels;
- build the grid locally;
- register new `STORYBOARD`, `STORYBOARD_PANEL`, and `STORYBOARD_GRID` versions;
- supersede the prior full set only for an actual full redraw.

On targeted completion:

- validate the unchanged `panel_id`, `sequence_index`, and `story_beat`;
- register one new `STORYBOARD_PANEL`;
- reuse the exact artifact IDs/hashes of every unaffected panel;
- write a new `STORYBOARD` JSON that binds the mixed current set;
- rebuild and register one new `STORYBOARD_GRID`;
- supersede only the replaced panel plus the prior storyboard/grid.

Extend `apply_event` so `STORYBOARD_REDRAW_RESERVED` updates the counters in the segment projection. Do not infer counters from directories.

- [ ] **Step 6: Remove the animatic CLI and replace legacy tests**

Delete `storyboard-animatic-build` and `_handle_animatic_build`. Remove tests whose sole purpose is FFmpeg animatic building, recovery, or audio-stream inspection. Replace them with:

- grid replay is content-idempotent;
- same input panels do not create new image artifacts;
- targeted redraw preserves unaffected hashes;
- full redraw produces a complete new set;
- dry-run/reservation behavior writes nothing when validation fails;
- no current artifact has type `ANIMATIC`.

- [ ] **Step 7: Run storyboard tests**

Run:

```powershell
python -m pytest tests/test_storyboard_revisions.py tests/test_segments_storyboards_seedance.py -q
```

Expected: PASS and no FFmpeg executable is required by storyboard tests.

- [ ] **Step 8: Create a checkpoint**

If running in Git:

```powershell
git add pyproject.toml ai_manga_workflow/services/storyboard_revisions.py ai_manga_workflow/services/storyboards.py ai_manga_workflow/services/stages.py ai_manga_workflow/kernel/projections.py ai_manga_workflow/cli.py tests/test_storyboard_revisions.py tests/test_segments_storyboards_seedance.py tests/helpers.py
git commit -m "feat: replace storyboard animatics with reusable grids"
```

Otherwise retain the targeted passing output without initializing Git.

---

### Task 3: Add Structured Seedance Prompt Compilation and Specialist Review

**Files:**
- Create: `ai_manga_workflow/services/seedance_prompts.py`
- Create: `tests/test_seedance_prompts.py`
- Modify: `ai_manga_workflow/services/stages.py:139-158,470-667,770-1210,1513-2060`
- Modify: `ai_manga_workflow/kernel/store.py:1750-1855`
- Modify: `tests/test_segments_storyboards_seedance.py:868-986`

**Interfaces:**
- Produces artifacts: `SEEDANCE_PROMPT_SOURCE`, `SEEDANCE_PROMPT`, `SEEDANCE_PROMPT_REVIEW`.
- Produces: `compile_seedance_prompt(source: dict[str, Any]) -> str`.
- Produces: `validate_prompt_source(source, segment, storyboard, character_assets) -> ValidationReport`.
- Produces: `validate_prompt_review(review, source_artifact, prompt_artifact, grid_artifact, character_assets) -> ValidationReport`.
- Consumes: `SEGMENT_PLAN`, `STORYBOARD`, `STORYBOARD_GRID`, `STORYBOARD_PANEL`, and the segment’s relevant `VISUAL_ASSET` records.

- [ ] **Step 1: Write failing compiler tests**

Use this minimum source shape:

```python
source = {
    "schema_version": "1.0",
    "segment_id": "seg-001",
    "duration_seconds": 9.0,
    "scene": "真实世界的成都大熊猫繁育研究基地竹林步道",
    "look_and_feel": "真实摄影背景，二维角色保持原画风",
    "characters": [{
        "name": "菲比啾比",
        "visual_asset_id": "artifact-phibee",
        "persistent_rule": "约20—30厘米高，戴帽时礼貌、自信、行动派",
    }],
    "shots": [
        {
            "shot_number": 1,
            "panel_id": "panel-001",
            "start_seconds": 0.0,
            "end_seconds": 3.0,
            "framing_and_composition": "中景，菲比啾比位于画面左侧",
            "camera": "固定机位",
            "beats": [{
                "kind": "action",
                "character": "菲比啾比",
                "description": "戴着帽子礼貌地点头",
            }],
        },
        {
            "shot_number": 2,
            "panel_id": "panel-002",
            "start_seconds": 5.0,
            "end_seconds": 8.0,
            "framing_and_composition": "近景，背景可见竹林",
            "camera": "轻微推近",
            "beats": [{
                "kind": "dialogue",
                "speaker": "菲比啾比",
                "tone": "礼貌而自信",
                "text": "菲比啾比",
                "synchronous_action": "右手轻触帽檐",
            }],
        },
    ],
}
```

Assert that the 3–5 second gap is accepted, the compiled prompt contains
`说：{菲比啾比}` inside shot 2’s action content, and it contains neither
`@图片` nor a separate dialogue list.

- [ ] **Step 2: Add failing negative tests**

Assert validation failure for:

- shot count different from panel count;
- panel IDs or shot numbers out of order;
- `start_seconds >= end_seconds`;
- end time above `duration_seconds`;
- dialogue without speaker, tone, text, or synchronous action;
- braces in non-dialogue fields;
- any `@图片N`;
- review status `PASS` whose prompt/grid/character hashes do not match current artifacts.

Run:

```powershell
python -m pytest tests/test_seedance_prompts.py -q
```

Expected: FAIL because the compiler module does not exist.

- [ ] **Step 3: Implement the source validator and compiler**

Support beat kinds:

```python
BEAT_KINDS = frozenset({"action", "dialogue", "reaction", "event"})
```

Compile dialogue exactly as:

```python
def _compile_dialogue(beat: dict[str, Any]) -> str:
    return (
        f'{beat["speaker"]}以{beat["tone"]}说：'
        f'{{{beat["text"]}}}，说话时{beat["synchronous_action"]}'
    )
```

Compile the four sections:

```text
【基础设定】
【氛围与画面】
【画面内容】
【生成限制】
```

Hardcode the approved end constraints in the compiler so a specialist cannot omit them. Keep character rules once at the top, use `分镜N｜MM:SS-MM:SS`, and compile each beat into the corresponding `画面内容` paragraph.

Return a prompt-length warning when the configured recommendation is exceeded; do not silently truncate content.

- [ ] **Step 4: Add two real specialist stage contracts**

Add:

```python
"seedance_prompt": {
    "role": "seedance_prompt_designer",
    "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
    "input_types": (
        "SEGMENT_PLAN", "STORYBOARD", "STORYBOARD_GRID",
        "STORYBOARD_PANEL", "VISUAL_ASSET",
    ),
    "required_outputs": ("prompt_source.json", "Seedance提示词.txt"),
    "next_phase": "STORYBOARD_DRAFT",
},
"seedance_review": {
    "role": "seedance_prompt_reviewer",
    "required_gates": ("SEGMENT_GATE", "VISUAL_GATE"),
    "input_types": (
        "STORYBOARD", "STORYBOARD_GRID", "STORYBOARD_PANEL",
        "VISUAL_ASSET", "SEEDANCE_PROMPT_SOURCE", "SEEDANCE_PROMPT",
    ),
    "required_outputs": ("prompt_review.json",),
    "next_phase": "STORYBOARD_DRAFT",
},
```

On `seedance_prompt` completion, validate the JSON and require the submitted TXT bytes to equal `compile_seedance_prompt(source)`. On `seedance_review` completion, require one of:

```text
PASS
NEEDS_PROMPT_REVISION
NEEDS_PANEL_REDRAW
NEEDS_FULL_REDRAW
BLOCKED_BY_USER_AUTHORIZATION
```

A `PASS` review must contain one mapping entry per shot and exact prompt, grid, and character hashes. Register all three artifacts with exact input artifact IDs/hashes.

- [ ] **Step 5: Run prompt and stage tests**

Run:

```powershell
python -m pytest tests/test_seedance_prompts.py tests/test_segments_storyboards_seedance.py -k "prompt or seedance_review or storyboard_task" -q
```

Expected: PASS, including non-contiguous timing and dialogue-in-action tests.

- [ ] **Step 6: Create a checkpoint**

If running in Git:

```powershell
git add ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py ai_manga_workflow/kernel/store.py tests/test_seedance_prompts.py tests/test_segments_storyboards_seedance.py
git commit -m "feat: compile and review structured Seedance prompts"
```

Otherwise retain the passing test output without initializing Git.

---

### Task 4: Rebind STORYBOARD_GATE and Export the Lean Operator Package

**Files:**
- Modify: `ai_manga_workflow/services/approvals.py:15-45,315-465`
- Modify: `ai_manga_workflow/services/stages.py:230-319`
- Rewrite: `ai_manga_workflow/services/seedance.py`
- Modify: `ai_manga_workflow/kernel/store.py:320-383,1815-1845`
- Modify: `ai_manga_workflow/services/media.py:275-364,716-732`
- Modify: `tests/test_discussion_and_stages.py:111-150,987-1088`
- Modify: `tests/test_segments_storyboards_seedance.py:1192-1801,1937-2065`

**Interfaces:**
- `STORYBOARD_GATE` exact core types:
  `STORYBOARD`, `STORYBOARD_GRID`, `STORYBOARD_REVIEW`,
  `SEEDANCE_PROMPT`, `SEEDANCE_PROMPT_REVIEW`.
- The gate additionally binds every current character `VISUAL_ASSET` referenced by the segment.
- `build_seedance_package(store, segment_id, command_id, actor, dry_run=False) -> CommandResult` remains the public package API.
- `precheck_seedance_package(store, segment_id) -> ValidationReport` remains the downstream integrity API.

- [ ] **Step 1: Write failing gate and package tests**

For a two-character segment, assert the approved gate requires the five core types plus the two exact character asset IDs. Then assert the package tree is:

```python
assert relative_files(package_root) == {
    "Seedance提示词.txt",
    "多宫格分镜.png",
    "角色图/菲比啾比.png",
    "角色图/糯糯.png",
}
```

Assert it contains none of:

```text
segment.json
prompt.md
references.csv
continuity.md
operator_guide.md
precheck.json
*.mp4
*.json
*.csv
*.srt
```

Assert package build fails if prompt review is not `PASS`, the gate is stale, a character name is duplicated/unsafe, or any source hash changed.

- [ ] **Step 2: Verify the old gate/package fails**

Run:

```powershell
python -m pytest tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py -k "storyboard_gate or seedance_package" -q
```

Expected: FAIL because the gate still requires `ANIMATIC` and the package still has six files.

- [ ] **Step 3: Implement exact gate evidence**

Change the core rule to:

```python
"STORYBOARD_GATE": {
    "required_type_sets": (frozenset({
        "STORYBOARD",
        "STORYBOARD_GRID",
        "STORYBOARD_REVIEW",
        "SEEDANCE_PROMPT",
        "SEEDANCE_PROMPT_REVIEW",
    }),),
    "pass_phase": "VIDEO_PRODUCTION",
},
```

Allow a segment storyboard approval to include episode/project-owned character visual artifacts only when their `media_metadata["asset_id"]` appears in that segment’s `character_asset_ids` and they are current members of the approved visual catalog. Require the exact complete set, not a subset.

For episode-scope storyboard approval, validate the exact core set and relevant character set independently for every active segment.

- [ ] **Step 4: Rewrite package context and staging**

`build_seedance_package` must resolve the current approved gate and copy:

- current `SEEDANCE_PROMPT` bytes to `Seedance提示词.txt`;
- current `STORYBOARD_GRID` bytes to `多宫格分镜.png`;
- each bound character asset to `角色图/{reference_name}{original_suffix}`.

Reject `reference_name` values containing path separators, control characters, Windows reserved names, trailing dots/spaces, or case-insensitive duplicates.

Keep precheck data internal in `SEEDANCE_TASK.media_metadata`:

```python
{
    "segment_id": segment_id,
    "package_root": package_root,
    "formal_package_manifest": {
        "files": {
            "Seedance提示词.txt": prompt_hash,
            "多宫格分镜.png": grid_hash,
            "角色图/菲比啾比.png": character_hash,
        },
        "aggregate_sha256": aggregate_hash,
    },
}
```

Do not write a manifest or precheck file into the operator folder. Continue staging, validating, committing immutable versions, and registering `SEEDANCE_TASK`.
Every formal package root must be
`episodes/{episode_id}/05_seedance_tasks/{segment_id}/v{version:02d}` including
the first version (`v01`); never overwrite an earlier root.

- [ ] **Step 5: Update store and downstream media checks**

Permit the exact nested `角色图/<safe-name>.<ext>` destinations under the versioned Seedance package root. Update orphan/manifest validation to accept canonical nested relative paths instead of requiring `Path(filename).name == filename`.

In `media._task_context`, hash-check every lean-package file from the internal manifest. Remove the `ANIMATIC` branch from `storyboard_artifact_ids`; retain current gate IDs, prompt/grid IDs, package aggregate hash, and native-audio video import requirements.

- [ ] **Step 6: Run gate/package tests**

Run:

```powershell
python -m pytest tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py tests/test_video_roughcut.py -q
```

Expected: PASS; video import still requires one current, prechecked `SEEDANCE_TASK`.

- [ ] **Step 7: Create a checkpoint**

If running in Git:

```powershell
git add ai_manga_workflow/services/approvals.py ai_manga_workflow/services/stages.py ai_manga_workflow/services/seedance.py ai_manga_workflow/kernel/store.py ai_manga_workflow/services/media.py tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py tests/test_video_roughcut.py
git commit -m "feat: export lean hash-bound Seedance packages"
```

Otherwise retain the passing test output without initializing Git.

---

### Task 5: Verify Caching, Invalidation, and Downstream Compatibility

**Files:**
- Modify: `ai_manga_workflow/kernel/projections.py:25-165,166-252`
- Modify: `ai_manga_workflow/kernel/store.py:1100-1855`
- Modify: `tests/helpers.py:308-592,998-1168`
- Modify: `tests/test_delivery_e2e.py:112-158,1073-1160`
- Modify: `tests/test_video_roughcut.py:41-330,1046-1201`
- Extend: `tests/test_storyboard_revisions.py`
- Extend: `tests/test_seedance_prompts.py`

**Interfaces:**
- Consumes artifact `input_artifact_ids`/`input_artifact_hashes` from Tasks 2–4.
- Produces precise `STALE`/`SUPERSEDED` projections without invalidating unrelated panels.
- Preserves current `SEEDANCE_TASK` contract for `video-import`, `VIDEO_GATE`, rough cut, CapCut, final import, and delivery.

- [ ] **Step 1: Add failing invalidation matrix tests**

Add three end-to-end state tests:

```python
def test_prompt_only_revision_keeps_storyboard_images_current(project):
    before = current_panel_hashes(project)
    revise_prompt_and_complete_review(project)
    after = current_panel_hashes(project)

    assert after == before
    assert current_artifact(project, "STORYBOARD_GRID")["status"] != "STALE"
    assert no_current_artifact(project, "SEEDANCE_TASK")
    assert no_current_pass(project, "STORYBOARD_GATE", "seg-001")
```

```python
def test_one_panel_redraw_preserves_other_panel_hashes(project):
    before = current_panel_hashes(project)
    complete_panel_redraw(project, "panel-002")
    after = current_panel_hashes(project)

    assert after["panel-001"] == before["panel-001"]
    assert after["panel-002"] != before["panel-002"]
    assert no_current_artifact(project, "SEEDANCE_PROMPT_REVIEW")
    assert no_current_artifact(project, "SEEDANCE_TASK")
```

```python
def test_same_inputs_replay_without_new_storyboard_generation(project):
    before_runs = completed_storyboard_generation_runs(project)
    before_panels = current_panel_hashes(project)
    replay_prompt_review_and_package(project)

    assert completed_storyboard_generation_runs(project) == before_runs
    assert current_panel_hashes(project) == before_panels
```

- [ ] **Step 2: Add downstream truthfulness tests**

Update `prechecked_storyboard_project` so it creates:

1. storyboard and deterministic grid;
2. storyboard review;
3. structured prompt and exact compiled TXT;
4. `PASS` prompt review;
5. human `STORYBOARD_GATE`;
6. lean `SEEDANCE_TASK`.

Run the existing real-media fixture through:

```text
video-import
VIDEO_GATE
roughcut-build
ROUGH_CUT_GATE
capcut-package
final-import
FINAL_GATE
delivery-build
```

Assert no stage requires an animatic and the imported video still requires a real audio stream.

- [ ] **Step 3: Fix dependency registration and projections**

Ensure:

- `STORYBOARD_GRID` inputs are the exact ordered panel IDs/hashes;
- `SEEDANCE_PROMPT` inputs include prompt source, storyboard, grid, panels, segment plan, and relevant character assets;
- `SEEDANCE_PROMPT_REVIEW` inputs include prompt, grid, source, and relevant character assets;
- `SEEDANCE_TASK` inputs include approved prompt, grid, and relevant character assets;
- superseding a prompt never supersedes a storyboard or panel;
- superseding one panel stales the dependent grid/prompt/review/Gate/package;
- full redraw stales all prior panels and all their dependents;
- a character visual change stales only segments that reference that asset.

Use the existing transitive artifact dependency graph; do not add directory-name invalidation.

- [ ] **Step 4: Update project validation**

Extend `ProjectStore.validate()` to report stable errors for:

- redraw counters below zero or inconsistent with reservation events;
- multiple current grids/prompts/reviews/packages for one segment;
- current prompt review bound to non-current prompt/grid/characters;
- package internal manifest missing or containing an extra path;
- a current `STORYBOARD_GATE` whose reviewed hashes no longer match.

Keep `rebuild-status` event-only: the rebuilt registries must exactly reproduce counters, current artifacts, approvals, and phases.

- [ ] **Step 5: Run the affected end-to-end groups**

Run:

```powershell
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py -q
```

Expected: PASS, including real audio/video import and final delivery tests.

- [ ] **Step 6: Create a checkpoint**

If running in Git:

```powershell
git add ai_manga_workflow/kernel/projections.py ai_manga_workflow/kernel/store.py tests/helpers.py tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py
git commit -m "test: verify prompt and storyboard invalidation boundaries"
```

Otherwise retain the passing test output without initializing Git.

---

### Task 6: Synchronize Contracts and Run Full Acceptance

**Files:**
- Modify: `agent.md`
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md`
- Modify: `docs/superpowers/specs/2026-07-27-chengdu-pilot-acceptance-design.md`
- Verify: all `ai_manga_workflow/**/*.py`
- Verify: all `tests/**/*.py`

**Interfaces:**
- Produces: one consistent written contract for future agents and users.
- Consumes: the implemented CLI, artifact types, gate rules, package layout, and acceptance behavior from Tasks 1–5.

- [ ] **Step 1: Write failing documentation/CLI assertions**

Add or update a CLI help test to assert:

```python
assert "storyboard-animatic-build" not in help_text
assert "storyboard-redraw-prepare" in help_text
assert "seedance-pack-build" in help_text
```

Add a README/package-contract assertion that requires these names:

```text
Seedance提示词.txt
多宫格分镜.png
角色图/
```

- [ ] **Step 2: Update the active agent and user documentation**

In `agent.md`:

- retain all eight human gates;
- state that `STORYBOARD_GATE` binds storyboard grid, prompt, prompt review, storyboard review, and relevant character images;
- replace the old six-file Seedance preference with the exact three-content-type folder;
- remove any animatic requirement;
- state separate two-attempt panel/full automatic redraw limits;
- state no independent audio planning and no `@图片N` storyboard reference.

In `README.md`:

- remove `storyboard-animatic-build`;
- document `storyboard-redraw-prepare`;
- show prompt/review stage preparation before `STORYBOARD_GATE`;
- show the lean task folder;
- preserve manual Seedance upload and downstream video-import instructions.

- [ ] **Step 3: Mark superseded specification clauses explicitly**

At the top of both older specs, add a dated supersession note linking:

```text
docs/superpowers/specs/2026-07-29-seedance-package-workflow-optimization-design.md
```

List the exact superseded clauses: fixed 15-second grouping, FFmpeg storyboard animatic, `ANIMATIC` gate evidence, six-file Seedance package, and independent `audio_intent`. Do not rewrite historical acceptance outcomes or delete their files.

- [ ] **Step 4: Scan for forbidden active-contract remnants**

Run:

```powershell
rg -n "storyboard-animatic-build|animatic\.mp4|artifact_type.?[\"']ANIMATIC|references\.csv|continuity\.md|operator_guide\.md|precheck\.json|audio_intent" ai_manga_workflow tests README.md agent.md
```

Expected: no hits. References inside the two explicitly superseded historical specs are allowed.

Run:

```powershell
rg -n "@图片[0-9N]|连续且覆盖完整.?15秒" ai_manga_workflow tests README.md agent.md
```

Expected: hits only in negative tests that assert rejection.

- [ ] **Step 5: Run the full test suite in bounded groups**

Run each separately and require exit code 0:

```powershell
python -m pytest tests/test_kernel.py -q
python -m pytest tests/test_discussion_and_stages.py -q
python -m pytest tests/test_visual_references.py -q
python -m pytest tests/test_segments_storyboards_seedance.py -q
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py -q
python -m pytest tests/test_video_roughcut.py -q
python -m pytest tests/test_delivery_e2e.py -q
```

- [ ] **Step 6: Run one fresh local acceptance project**

Create a temporary project through public CLI commands and verify:

1. a 9-second segment with two non-contiguous prompt ranges passes;
2. the grid and prompt are reviewed and hash-bound at `STORYBOARD_GATE`;
3. `seedance-pack-build` outputs exactly the lean folder;
4. rerunning unchanged prompt/package commands creates no panel/redraw event;
5. status stops truthfully at video import until a real Seedance clip is supplied;
6. `validate` and `rebuild-status` agree before and after registry rebuild.

Store the command transcript as
`reports/acceptance/seedance-package-workflow-v1/commands.v01.txt`; do not
place generated media or reports in the operator package.

- [ ] **Step 7: Create a final checkpoint**

If running in Git:

```powershell
git add agent.md README.md docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md docs/superpowers/specs/2026-07-27-chengdu-pilot-acceptance-design.md
git commit -m "docs: align workflow with lean Seedance handoff"
```

If the workspace remains non-Git, deliver the seven grouped test results, acceptance transcript path, and changed-file list without initializing Git.

---

## Plan Self-Review

### Spec coverage

- Animatic and FFmpeg preview removal: Task 2.
- No repeated image generation and deterministic grid reuse: Tasks 2 and 5.
- Separate two-attempt panel/full redraw budgets with per-attempt authorization: Task 2.
- Variable, non-contiguous, non-covering shot timing: Tasks 1 and 3.
- One panel to one prompt shot: Tasks 2 and 3.
- Dialogue embedded in action using braces: Task 3.
- No independent audio planning; no BGM/subtitles: Tasks 1 and 3.
- Agent prompt generation plus agent review and one user gate: Tasks 3 and 4.
- Storyboard names instead of `@图片N`, manual character binding: Tasks 3, 4, and 6.
- Package contains only prompt, character images, and grid: Task 4.
- Hash binding, invalidation, event rebuild, downstream gates: Tasks 4 and 5.
- No online inspiration feature: Global Constraints and Task 6 documentation.

### Placeholder scan

The placeholder scan is clean: every task names concrete files, public
interfaces, test commands, and expected outcomes.

### Type consistency

- `STORYBOARD_GRID` is used consistently by prompt generation, prompt review, gate approval, package export, and invalidation tests.
- `SEEDANCE_PROMPT_SOURCE`, `SEEDANCE_PROMPT`, and `SEEDANCE_PROMPT_REVIEW` names are identical across stage, gate, package, and test tasks.
- `build_seedance_package` and `precheck_seedance_package` retain their existing public signatures for downstream callers.
- Redraw counters use `full_auto_redraws_used` and `panel_auto_redraws_used` throughout the model, projection, service, and tests.
