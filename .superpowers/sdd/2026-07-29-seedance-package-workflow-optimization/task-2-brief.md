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
