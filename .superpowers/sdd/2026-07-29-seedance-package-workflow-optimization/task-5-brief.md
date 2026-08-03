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

Otherwise retain the passing targeted output without initializing Git.
