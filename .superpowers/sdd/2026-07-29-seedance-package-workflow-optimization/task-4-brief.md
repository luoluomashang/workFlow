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
