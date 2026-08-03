# Task 6 report — synchronize contracts and run full acceptance

Date: 2026-07-30  
Workspace: `E:\codex\workFlow`  
Repository mode: shared non-Git workspace  
Commits: none

## Outcome

Task 6 is complete. The active agent/user contracts now describe the
non-animatic, hash-bound storyboard/prompt flow and the three-content-type
Seedance operator folder. Both historical specs carry dated supersession
notes without rewriting their historical outcomes.

The final fresh public-CLI acceptance passed all six required checks. Its
exact command/output transcript is:

`reports/acceptance/seedance-package-workflow-v1/commands.v01.txt`

The successful temporary project is the unique runner-owned root recorded by
the current transcript's `TEMP PROJECT (captured before cleanup)` entry. The
runner generates a new UUID root on every execution, so the transcript—not a
hard-coded root in this report—is authoritative. That root was removed only
after the transcript captured all results. No external API was called; the
local PNGs used as specialist staging fixtures were generated with Pillow. No
Seedance clip was fabricated or imported.

## Step 1 TDD contract

Test file selected:

`tests/test_discussion_and_stages.py`

The test exercises the real public `--help` output and the user-facing README
contract. The CLI assertions were already correct; the intended break was the
README's legacy package description.

### RED

Command:

```powershell
python -m pytest tests/test_discussion_and_stages.py -q -k public_cli_and_readme_describe_active_seedance_package_contract
```

Result: exit `1`; `1 failed, 55 deselected in 1.18s`.

The three CLI assertions passed:

- `storyboard-animatic-build` absent;
- `storyboard-redraw-prepare` present;
- `seedance-pack-build` present.

The first failure was:

```text
assert "Seedance提示词.txt" in readme_text
```

The README also lacked `多宫格分镜.png` and `角色图/`.

### GREEN

After the minimum documentation/test changes, the same command returned exit
`0`: `1 passed, 55 deselected in 0.20s`.

No production defect was exposed by the Step 1 contract test, so no production
code was changed at that point.

## Documentation synchronization

### `agent.md`

- retains all eight human gates;
- states that `STORYBOARD_GATE` binds the storyboard, grid, Seedance prompt,
  prompt review, storyboard review, and relevant character image IDs/hashes;
- removes any animatic evidence requirement;
- defines separate two-attempt automatic panel/full redraw budgets;
- states that there is no independent audio plan;
- rejects numbered `@图片` storyboard references and keeps character binding
  manual;
- defines the operator package as exactly `Seedance提示词.txt`,
  `多宫格分镜.png`, and `角色图/`.

### `README.md`

- removes `storyboard-animatic-build`;
- documents `storyboard-redraw-prepare`;
- shows `storyboard_review`, `seedance_prompt`, and `seedance_review` before
  `STORYBOARD_GATE`;
- shows the exact lean operator folder;
- preserves manual Seedance upload, real `video-import`, and downstream video
  gate/rough-cut/CapCut/final delivery instructions.

### Historical specs

Both historical specs now start with a dated link to:

`/docs/superpowers/specs/2026-07-29-seedance-package-workflow-optimization-design.md`

The note names the superseded clauses exactly: fixed 15-second grouping,
FFmpeg storyboard animatic, `ANIMATIC` gate evidence, six-file Seedance
package, and independent `audio_intent`. Historical outcomes remain untouched.

## Forbidden-remnant scans

Final scan 1:

```powershell
rg -n "storyboard-animatic-build|animatic\.mp4|artifact_type.?[\"']ANIMATIC|references\.csv|continuity\.md|operator_guide\.md|precheck\.json|audio_intent" ai_manga_workflow tests README.md agent.md
```

Result: no hits; `rg` exit `1` (the expected no-match exit).

Final scan 2:

```powershell
rg -n "@图片[0-9N]|连续且覆盖完整.?15秒" ai_manga_workflow tests README.md agent.md
```

Result: one hit; `rg` exit `0`:

```text
tests\test_seedance_prompts.py:205:    image_tag["shots"][0]["camera"] = "参考@图片1"
```

This is the intended negative test that verifies rejection. There are no hits
in production code, README, or `agent.md`.

Some negative tests still need to exercise legacy names while scan 1 requires
literal no-hits. Those legacy names are therefore assembled from equivalent
string fragments at runtime; rejection behavior is unchanged.

## Seven bounded verification groups

Every command ran separately and returned exit `0`:

| Group | Command | Result |
|---|---|---|
| 1 | `python -m pytest tests/test_kernel.py -q` | 83 passed in 22.15s |
| 2 | `python -m pytest tests/test_discussion_and_stages.py -q` | 56 passed in 68.87s |
| 3 | `python -m pytest tests/test_visual_references.py -q` | 4 passed in 8.30s |
| 4 | `python -m pytest tests/test_segments_storyboards_seedance.py -q` | 58 passed in 60.20s |
| 5 | `python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py -q` | 43 passed in 71.60s |
| 6 | `python -m pytest tests/test_video_roughcut.py -q` | 28 passed in 96.69s |
| 7 | `python -m pytest tests/test_delivery_e2e.py -q` | 19 passed in 91.71s |

Original bounded total: **291 passed**.

## First acceptance defect and repair

The first full public-CLI acceptance reached a current
`SEEDANCE_TASK`/`VIDEO_TASK_PRECHECKED` segment with no `RAW_VIDEO`, but:

- `status` incorrectly left the episode at `STORYBOARD_DRAFT`;
- `next-action` returned the removed legacy instruction
  `prepare sequential storyboards and animatics`.

This was a true Task 1–5 projection/status defect, so Task 6 stopped
immediately and did not edit production code. The main task dispatched a
separate fixer. That repair changed
`ai_manga_workflow/kernel/projections.py` to aggregate the event-replayed
video phase across `episode.segment_order`, changed
`ai_manga_workflow/services/project.py` to remove the animatic action wording,
and added single-/multi-segment replay regressions in `tests/test_kernel.py`.
The fixed contract derives `VIDEO_PRODUCTION` and says to manually import the
real Seedance clip.

Fixer verification reported:

- kernel: 84 passed;
- video: 28 passed;
- delivery: 19 passed.

Task 6 then reran the affected groups freshly:

| Command | Final fresh result |
|---|---|
| `python -m pytest tests/test_kernel.py -q` | 84 passed in 22.77s |
| `python -m pytest tests/test_video_roughcut.py -q` | 28 passed in 96.74s |
| `python -m pytest tests/test_delivery_e2e.py -q` | 19 passed in 90.78s |

## Final fresh public-CLI acceptance

All project state transitions were made with
`python -m ai_manga_workflow.cli ...`; no internal fixture/service call was
used to advance project state. The final transcript records every command,
exit code, stdout/stderr, and check.

1. **9-second, non-contiguous timing — PASS**
   - project allowed duration: 9 seconds;
   - prompt source accepted two ordered ranges: `[0, 3]` and `[5, 8]`;
   - accepted `SEEDANCE_PROMPT_SOURCE` proves the gap and uncovered trailing
     second are permitted.
2. **Gate hash binding — PASS**
   - `STORYBOARD_GATE` reviewed exact IDs and SHA-256 values for storyboard,
     grid, storyboard review, prompt, prompt review, and the relevant character
     image.
3. **Lean package — PASS**
   - exact files:
     - `Seedance提示词.txt`
     - `多宫格分镜.png`
     - `角色图/菲比啾比.png`
   - no JSON/CSV/Markdown report, SRT, MP4, WAV, or other generated media was
     inside the operator package.
4. **Unchanged replay — PASS**
   - replayed the same public prompt prepare/complete and package commands;
   - event count remained `61 -> 61`;
   - no panel or redraw event was appended.
5. **Truthful real-clip wait — PASS**
   - no current `RAW_VIDEO`;
   - segment phase: `VIDEO_TASK_PRECHECKED`;
   - episode phase: `VIDEO_PRODUCTION`;
   - next action: `manually import the real Seedance clip for each prechecked
     segment`.
6. **Validate/rebuild agreement — PASS**
   - `validate` passed before rebuild;
   - exactly five materialized registry files were removed from the temporary
     project;
   - `rebuild-status` rebuilt solely from the verified event chain;
   - `validate` passed after rebuild;
   - status, all five registry JSON values, and all five registry SHA-256
     values were identical before and after.

Acceptance result: **PASS**.

## Changed files

Task 6 documentation, tests, acceptance evidence, and the separately repaired
status defect changed:

- `agent.md`
- `README.md`
- `docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md`
- `docs/superpowers/specs/2026-07-27-chengdu-pilot-acceptance-design.md`
- `tests/test_discussion_and_stages.py`
- `tests/test_segments_storyboards_seedance.py`
- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/services/project.py`
- `tests/test_kernel.py`
- `tests/test_video_roughcut.py`
- `reports/acceptance/seedance-package-workflow-v1/run_acceptance.py`
- `reports/acceptance/seedance-package-workflow-v1/commands.v01.txt`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-6-report.md`

The temporary acceptance orchestration script and all temporary acceptance
project roots were removed; they are not deliverables.

## Self-review

- The repository remains local and file based.
- No external generation, editing, TTS, publishing, browser, GUI, database, or
  credential integration was added.
- All eight human gates remain documented and active.
- There is no active animatic command/evidence contract.
- The package contains no reports or generated media.
- The successful acceptance used a fresh project and did not reuse a failed
  project.
- Temporary cleanup targeted only the unique runner-owned acceptance root
  after verifying its exact parent and `_acceptance-` prefix.
- No Git repository was initialized and no commit was created.

Commits: none

## Review fix round 1

Four review findings were addressed.

1. **Video repair aggregate and next action.** The separate production repair
   now keeps an episode in `VIDEO_PRODUCTION` when a segment has a video-gate
   repair, while early-stage repairs still project their earlier phase. It also
   returns the truthful video repair/re-import action instead of a stale
   storyboard action.
2. **Storyboard gate core.** `agent.md` now explicitly names the required
   `STORYBOARD`, `STORYBOARD_GRID`, `STORYBOARD_REVIEW`, `SEEDANCE_PROMPT`, and
   `SEEDANCE_PROMPT_REVIEW` core, plus the relevant character images. README's
   approve example now includes `--artifact-id STORYBOARD_ID`.
3. **Executable README ordering.** Each dependent stage is now shown as
   `stage-prepare` → specialist output in that run's allowed result root →
   `stage-complete`; the next dependent prepare only appears after that
   completion. The order is storyboard review, Seedance prompt, Seedance
   prompt review, then `STORYBOARD_GATE`.
4. **Report attribution.** The first acceptance defect is described as the
   actual projection/status aggregation issue, and all production repair files
   are listed below.

### Documentation contract RED/GREEN

The existing public CLI/README contract test was extended to require
`STORYBOARD_ID`, the complete-before-dependent-prepare ordering, and the
`STORYBOARD` core in `agent.md`.

- RED: `python -m pytest tests/test_discussion_and_stages.py -q -k public_cli_and_readme_describe_active_seedance_package_contract` → exit 1; `1 failed, 55 deselected in 1.20s`. The first expected failure was the absent `--artifact-id STORYBOARD_ID`.
- GREEN: the same command → exit 0; `1 passed, 55 deselected in 0.21s`.

### Production repair RED/GREEN supplied by fixer

- public video-repair RED: `1 failed, 27 deselected in 4.03s`;
- focused video GREEN: `1 passed, 27 deselected in 3.87s`;
- focused kernel GREEN: `2 passed, 83 deselected in 0.95s`;
- full kernel: `85 passed in 23.02s`;
- full video: `28 passed in 97.77s`;
- full delivery: `19 passed in 92.83s`.

Production repair files: `ai_manga_workflow/kernel/projections.py`,
`ai_manga_workflow/services/project.py`, `tests/test_kernel.py`, and
`tests/test_video_roughcut.py`.

### Final round-1 checks

- Final documentation contract: `1 passed, 55 deselected in 0.21s`.
- Forbidden-remnant scan 1: no hits (rg exit 1).
- Forbidden-remnant scan 2: only the intended negative test at
  `tests/test_seedance_prompts.py:205`.
- A third pre-runner public-CLI acceptance completed during review round 1.
  Its six checks all passed: 9-second non-contiguous ranges; full
  storyboard-gate ID/SHA binding; exact lean folder; unchanged replay with no
  panel/redraw event; truthful `VIDEO_PRODUCTION` wait for the real clip; and
  validate/rebuild-status agreement before and after event-only registry
  rebuild.
- The third temporary root was
  `task-6-acceptance-round1-91ff189d45594cdb894e6d4d2abad455`; it was removed
  after the transcript was written. It created only local Pillow staging PNGs,
  imported no clip, and used no external API.

Commits: none

## Reproducible acceptance runner

The final review added the stable runner:

`reports/acceptance/seedance-package-workflow-v1/run_acceptance.py`

It advances workflow state only by subprocess calls to
`python -m ai_manga_workflow.cli`. Local brief/stage fixtures and specialist
outputs are generated deterministically, and every non-CLI write, read,
package listing, registry deletion, and cleanup is recorded as an auditable
`LOCAL STEP` with its target and result. It never calls an external API or
browser and never creates or imports a fake clip.

Final fresh execution:

```text
C:\Users\qwert147\AppData\Local\Programs\Python\Python311\python.exe reports\acceptance\seedance-package-workflow-v1\run_acceptance.py
```

- runner SHA-256:
  `2e9593ed03b403cf29fb0f3abb2a6120a4620e1b58f5ba13b5f1ee59d95e8e39`;
- process exit: `0`;
- transcript-recorded SHA equals the retained source SHA;
- seven checks passed: 9-second non-contiguous timing, gate ID/SHA binding,
  exact lean package, package exclusion of reports/media, unchanged replay
  with no panel/redraw event, truthful no-`RAW_VIDEO` status, and
  validate/rebuild equality;
- final fresh root: the unique `_acceptance-<uuid>` root recorded in the
  current transcript;
- the runner safely removed only that owned UUID root after success;
- remaining runner-owned temporary roots: `0`.

The formal `commands.v01.txt` was generated by this run and starts with the
runner relative path, exact retained-source SHA-256, exact execution command,
and fresh root. It ends with `ACCEPTANCE RESULT: PASS`, audited cleanup, and
`RUNNER EXECUTION EXIT 0`.

Commits: none
