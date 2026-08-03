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
