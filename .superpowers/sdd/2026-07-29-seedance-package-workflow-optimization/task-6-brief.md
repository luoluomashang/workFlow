# Task 6 brief — synchronize contracts and run full acceptance

Source of truth:
`docs/superpowers/plans/2026-07-29-seedance-package-workflow-optimization.md`,
Task 6.

This is a non-Git workspace. Do not initialize Git and do not create commits.
Do not add external generation, editing, TTS, publishing, browser, GUI, or
database integrations. Preserve the local file-based workbench and all eight
human gates.

## Required changes

Modify only the planned documentation plus the smallest necessary tests and
acceptance transcript:

- `agent.md`
- `README.md`
- `docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md`
- `docs/superpowers/specs/2026-07-27-chengdu-pilot-acceptance-design.md`
- the smallest existing CLI/help or contract test files needed for Step 1
- `reports/acceptance/seedance-package-workflow-v1/commands.v01.txt`

Do not change production behavior unless a new Step 1 assertion exposes a
true Task 1–5 implementation defect. If that happens, stop and report the
defect before editing production code.

## TDD/documentation assertions

First add/update assertions that fail for the active contract:

```python
assert "storyboard-animatic-build" not in help_text
assert "storyboard-redraw-prepare" in help_text
assert "seedance-pack-build" in help_text
```

Require the README/package contract to contain:

```text
Seedance提示词.txt
多宫格分镜.png
角色图/
```

Record the RED and GREEN commands/results in
`.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-6-report.md`.

## Active documentation contract

In `agent.md`:

- retain all eight human gates;
- state that `STORYBOARD_GATE` binds the storyboard grid, prompt, prompt
  review, storyboard review, and relevant character images;
- replace the old six-file Seedance preference with exactly three content
  types: `Seedance提示词.txt`, `多宫格分镜.png`, and `角色图/`;
- remove any animatic requirement;
- document separate two-attempt panel/full automatic redraw limits;
- state there is no independent audio planning and no `@图片N` storyboard
  reference.

In `README.md`:

- remove `storyboard-animatic-build`;
- document `storyboard-redraw-prepare`;
- show prompt and review stage preparation before `STORYBOARD_GATE`;
- show the lean task folder;
- preserve manual Seedance upload and downstream video-import instructions.

At the top of both historical specs, add a dated supersession note linking
`docs/superpowers/specs/2026-07-29-seedance-package-workflow-optimization-design.md`.
Name the exact superseded clauses: fixed 15-second grouping, FFmpeg storyboard
animatic, `ANIMATIC` gate evidence, six-file Seedance package, and independent
`audio_intent`. Do not rewrite historical acceptance outcomes and do not
delete the historical files.

## Forbidden-remnant scans

Run:

```powershell
rg -n "storyboard-animatic-build|animatic\.mp4|artifact_type.?[\"']ANIMATIC|references\.csv|continuity\.md|operator_guide\.md|precheck\.json|audio_intent" ai_manga_workflow tests README.md agent.md
```

Expected: no hits. The two explicitly superseded historical specs are outside
this scan and may retain historical text.

Run:

```powershell
rg -n "@图片[0-9N]|连续且覆盖完整.?15秒" ai_manga_workflow tests README.md agent.md
```

Expected: hits only in negative tests that assert rejection. Record exact
results, including an explicit "no hits" where applicable.

## Bounded verification

Run separately and require exit code 0:

```powershell
python -m pytest tests/test_kernel.py -q
python -m pytest tests/test_discussion_and_stages.py -q
python -m pytest tests/test_visual_references.py -q
python -m pytest tests/test_segments_storyboards_seedance.py -q
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py -q
python -m pytest tests/test_video_roughcut.py -q
python -m pytest tests/test_delivery_e2e.py -q
```

Record exact counts and durations in `task-6-report.md`.

## Fresh public-CLI acceptance

Create a fresh temporary project only through public CLI commands and verify:

1. a 9-second segment with two non-contiguous prompt ranges passes;
2. grid and prompt/reviews are hash-bound at `STORYBOARD_GATE`;
3. `seedance-pack-build` outputs exactly the lean folder;
4. replaying unchanged prompt/package commands creates no panel/redraw event;
5. status stops truthfully at video import until a real Seedance clip exists;
6. `validate` and `rebuild-status` agree before and after registry rebuild.

Store the exact commands, exit codes, and key checks at:
`reports/acceptance/seedance-package-workflow-v1/commands.v01.txt`.
Do not put generated media or reports inside the operator package. Clean up
only temporary acceptance project data after the transcript has captured the
results; never delete shared workspace or user files.

## Deliverables

- `task-6-report.md` with RED/GREEN, scans, seven test results, acceptance
  checks, changed-file list, self-review, and `Commits: none`.
- the acceptance transcript at the exact planned path.
- no Git initialization or commit.
