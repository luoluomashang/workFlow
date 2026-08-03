# Task 3 second independent review

## Verdict

- Specification compliance: **MAJOR_FIX**
- Code quality: **MAJOR_FIX**
- Critical: **0**
- Important: **4**
- Reviewed immutable diff SHA-256: `79F9D2D8BF62D9AB33D807CB3E2D9F830E04E7CE6D2797C068B427361ABAA24F`
- Frozen review tree: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review2\task-3-head-review2-clean`

The previous two Critical defects are closed, and most of the first review's
Important defects have solid fixes and focused regression coverage. The
candidate is not ready for PASS because three required runtime contracts remain
broken and the focused tests still omit those acceptance paths.

## Critical findings

None.

## Important findings

### Important 1 — approved visual bytes are not locked or rehashed at segment-plan completion

Status: **OPEN; this is the still-open part of previous Important 2.**

Files/lines:

- `ai_manga_workflow/services/stages.py:20`
- `ai_manga_workflow/services/stages.py:320-354`
- `ai_manga_workflow/services/stages.py:1206-1216`
- `ai_manga_workflow/services/stages.py:1375-1390`

`prepare_stage` rehashes all artifacts reviewed by `VISUAL_GATE`, but the
segment-plan run locks only `SCRIPT` and `VISUAL_CATALOG`. At completion,
`complete_stage` obtains approved asset IDs from the approval projection without
rehashing the approved `VISUAL_ASSET` files. The publication-gap recovery path
has the same omission.

Narrow reproduction:

1. Create a valid approved visual project.
2. Prepare `segment_plan` and write a valid `segments.json` plus review.
3. Change one approved formal `VISUAL_ASSET` after preparation.
4. Complete the run.

Observed:

```text
complete_stage: SUCCEEDED
SEGMENT_PLAN registered: yes
recorded visual hash: 33b20a2c...
current visual hash:  47d79c1c...
store.validate().ok: false
error: ARTIFACT_HASH_MISMATCH
```

This violates the explicit acceptance condition that formal files, locked
inputs, and approved facts are rehashed before replay/use. It also allows a
segment plan to be committed from approval facts whose registered bytes are no
longer true.

Minimum fix:

- Include the exact `VISUAL_GATE` catalog and every reviewed visual asset in
  the segment-plan run's locked IDs/hashes, or maintain an equivalent explicit
  immutable approval lock.
- Rehash the complete approved set immediately before validation/commit and in
  `_recover_task3_completion`.
- Add an atomicity test which tampers with a visual asset between prepare and
  complete and asserts no completion events, formal plan, segment projections,
  or episode order update.

### Important 2 — valid episode-scoped STORYBOARD_GATE approvals are unusable by segment consumers

Status: **OPEN; the segment-scoped half of previous Important 3 is fixed, but
its required episode-resolution half is not.**

Files/lines:

- `ai_manga_workflow/services/approvals.py:330-338`
- `ai_manga_workflow/services/stages.py:102-125`
- `ai_manga_workflow/services/stages.py:316-335`
- `ai_manga_workflow/services/seedance.py:95-115`
- `tests/test_segments_storyboards_seedance.py:620-636`

Approval recording explicitly supports an episode `STORYBOARD_GATE` and checks
that every active ordered segment contributes `STORYBOARD`, `ANIMATIC`, and
`STORYBOARD_REVIEW`. However, `_gate_scope` resolves a segment
`STORYBOARD_GATE` only against segment scope, while `_storyboard_approval`
hard-codes `scope_type == "segment"`.

Narrow reproduction used the canonical stage path:

1. Complete one segment's storyboard, silent animatic, and storyboard review.
2. PASS `STORYBOARD_GATE` at episode scope with all three artifacts.
3. Prepare `seedance_review` for that segment.
4. Build the segment Seedance package.

Observed:

```text
episode STORYBOARD_GATE PASS: SUCCEEDED
prepare_stage(seedance_review): GATE_NOT_PASSED
build_seedance_package: GATE_NOT_PASSED
```

The Task 3 brief requires both segment- and episode-scoped storyboard-gate
completeness. A complete episode approval cannot currently authorize either of
the consumers it exists to gate.

Minimum fix:

- Prefer a current segment approval when present; otherwise resolve the parent
  episode approval.
- For an episode approval, prove that it is complete for every active ordered
  segment, then select and rehash the exact current segment's storyboard,
  animatic, and review facts without allowing another segment's artifacts to
  hide omissions.
- Exercise both `seedance_review` preparation and package creation from valid
  segment and episode approvals, including a multi-segment negative case with
  one incomplete segment.

### Important 3 — stale derived outputs cannot be regenerated after a valid storyboard revision

Status: **NEW.**

Files/lines:

- `ai_manga_workflow/services/storyboards.py:339-348`
- `ai_manga_workflow/services/storyboards.py:565-610`
- `ai_manga_workflow/services/seedance.py:598-622`
- `ai_manga_workflow/services/seedance.py:797-800`
- `ai_manga_workflow/kernel/store.py:351-361`

Both builders calculate a new artifact version, but their formal destinations
are fixed. The animatic always targets
`04_storyboards/{segment_id}/animatic.mp4`; the package always targets the same
six files under `05_seedance_tasks/{segment_id}/`. When a new storyboard makes
the old derived artifacts `STALE`, the old bytes correctly remain on disk, but
the existence guards treat them as current and reject regeneration.

Narrow animatic reproduction:

1. Create the canonical prechecked storyboard fixture, including animatic v1.
2. Complete a valid storyboard v2.
3. Confirm the v1 animatic projection becomes `STALE`.
4. Build animatic v2 with a new command ID.

Observed:

```text
old animatic status: STALE
new storyboard version: 2
build_animatic: CONFLICT "a current animatic already exists for this segment"
```

The same fixed-destination problem was reached for packages by creating package
v1, completing storyboard v2 (which made the old `SEEDANCE_TASK` `STALE`),
restoring the downstream approval prerequisites, and requesting package v2:

```text
old Seedance task status: STALE
build_seedance_package: CONFLICT "a package already exists for this segment"
```

The package reproduction removed the old animatic file solely to bypass the
already-proven animatic guard and reach the package guard; the package conflict
itself is deterministic from the fixed directory check.

Minimum fix:

- Define a version-safe physical layout or an immutable version archive plus a
  stable current projection, so a new build does not overwrite bytes referenced
  by an old artifact record.
- Distinguish a current registered output from an old `STALE`/`SUPERSEDED`
  output or recoverable orphan; do not decide currentness from path existence
  alone.
- Preserve transaction recovery, exact-six package validation, and one-current-
  artifact semantics across regeneration.
- Add end-to-end tests that revise a storyboard and successfully create
  animatic/package v2 while old artifact bytes and hashes remain valid.

### Important 4 — focused tests still omit required acceptance and regression paths

Status: **OPEN; previous Important 9 is substantially improved but not closed.**

Files/lines:

- `tests/test_segments_storyboards_seedance.py:620-636`
- `tests/test_segments_storyboards_seedance.py:792-1116`

The focused file has expanded to 53 tests and now covers most first-review
failures, including canonical visual bijection, exact panel mapping, panel
rehashing, replay semantics, package tampering, and publication-gap recovery.
It still has no test for:

- consuming a complete episode-scoped `STORYBOARD_GATE`;
- rejecting approved visual-asset byte changes in the prepare/complete window;
- regenerating an animatic and Seedance package after upstream revision.

All three missing paths fail in narrow reproductions above. The required
"segment and episode scoped STORYBOARD_GATE completeness" acceptance bullet is
therefore still untested, and the focused suite's green result masks runtime
contract failures.

Minimum fix: add the negative and revision tests described in Important 1–3,
including zero durable mutation assertions on every rejected command.

## Previous-review closure matrix

| Previous finding | Status | Review-2 evidence |
|---|---|---|
| Critical 1: wrong episode/cross-owner segment-plan commit | **CLOSED** | Scope equality and cross-owner checks run before commit; focused wrong-episode and cross-owner tests pass. |
| Critical 2: Seedance phase/artifact committed before invalid-audio precheck | **CLOSED** | Context/audio validation precedes staging and commit; normal and dry-run atomicity tests pass. |
| Important 1: visual catalog not canonical one-to-one | **CLOSED** | Canonical-path rejection, duplicate-key rejection, formal versioned catalog rewrite, hash/metadata bijection, and recovery implementation are present; eight focused visual/panel-binding tests pass. |
| Important 2: partial VISUAL_GATE/unapproved asset use | **OPEN (partial)** | Approval now requires the complete catalog/assets bijection and rehashes at PASS, but segment-plan completion still uses approved asset IDs after byte tampering without a fresh rehash. |
| Important 3: storyboard-gate scope routing | **OPEN (partial)** | Segment-scoped gate consumption now works, but a valid complete episode approval is rejected by `seedance_review` and package creation. |
| Important 4: panel ID/path mapping | **CLOSED** | Unique IDs and exact `panel_NNN.png` sequence mapping are enforced and tested independently. |
| Important 5: panel artifact binding and before-use rehash | **CLOSED** | Formal storyboard binds panel artifact ID/hash; animatic and Seedance consumers resolve and rehash registered panels and gate facts. |
| Important 6: changed semantic replay payload | **CLOSED** | Actor/segment/FFmpeg/dry-run payload and input IDs/hashes are compared; focused replay tests pass. |
| Important 7: incomplete/non-bound Seedance precheck | **CLOSED** | Exact-six set, aggregate manifest, current facts, approval bindings, registered formal manifest, and all tested tamper cases are checked. |
| Important 8: Task 3 publication-gap recovery | **CLOSED** | Task 3-specific recovery reconstructs deterministic formal artifacts/metadata/drafts; selected segment, storyboard, animatic, and package recovery tests pass. |
| Important 9: focused acceptance coverage | **OPEN (partial)** | Coverage is much stronger, but the three failing paths in this report have no focused tests. |

Thus, **8 of the previous 11 findings are fully closed; 3 are partially open**.

## Verification performed

No source files in the frozen candidate were changed. Per the review request,
the full suite was not rerun.

Fresh checks:

```text
Selected Task 3 closure/recovery tests:
20 passed, 33 deselected

Canonical visual/panel-binding tests:
8 passed, 45 deselected

ruff on affected services/helpers/focused tests:
All checks passed!
```

The selected 28 tests included wrong/cross-episode rejection, partial visual
approval rejection, segment gate routing, panel identity/tamper rejection,
semantic replay conflict, invalid-audio atomicity, exact-six package tampering,
and Task 3 recovery.

A boundary search of the changed Task 3 services found no real generation,
Seedance submission, login, upload/download, polling, credential, database, GUI,
TTS, editing, or publishing integration. The only external process remains
local FFmpeg for a silent animatic, and package code states the manual local-only
contract. No SRT generation was introduced.

## Conditions for PASS

1. Close Important 1 by locking and rehashing the exact approved visual set at
   segment-plan completion and recovery.
2. Close Important 2 by making complete episode storyboard approvals usable by
   segment consumers without weakening per-segment completeness or hash checks.
3. Close Important 3 with revision-safe animatic/package storage and successful
   v2 regeneration.
4. Add the missing focused tests, including atomic failure assertions.
5. Rerun the required focused and full suites plus lint/compile/boundary checks.

Only a result with Critical `0` and Important `0` should be marked PASS.
