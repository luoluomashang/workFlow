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
