# Task 2 Re-review Report

## Verdict

- **Spec compliance: MAJOR_FIX — Task 2 is not approved and must not advance.**
- **Code/test quality: MAJOR_FIX.**
- **Finding count: 4 major, 2 minor.**
- Review basis: the unchanged Task 2 brief, the updated implementation report including “Sol escalation completion,” and the fresh full baseline diff `task-2-review-2.diff`.
- Test execution: no tests rerun. The reported `30 passed` Task 2 module and `87 passed` full suite are accepted as evidence, but the remaining defects are established directly by uncovered control-flow paths.

## Major findings

### M1 — Reusing the original stage-complete command ID bypasses output-hash comparison

When `command_id` already exists, `complete_stage` checks only that the stored completion belongs to the run, the actor matches, and the supplied root is the expected root. It then returns success immediately. It does not inspect the current output files or compare them with the recorded `output_file_hashes`. See `ai_manga_workflow/services/stages.py:174-185`.

The correct hash comparison exists only later in the non-existing-command path. See `ai_manga_workflow/services/stages.py:226-240`. Therefore:

1. complete a run successfully;
2. recreate different bytes beneath the same allowed output root;
3. call `stage-complete` again with the original command ID;
4. receive the original successful result instead of `CONFLICT`.

This violates both command-intent idempotency and the requirement that a reused run with different output hashes be rejected.

The tests cover a changed root with the same command ID, and changed bytes only under a **new** command ID; they do not cover changed bytes with the original command ID. See `tests/test_discussion_and_stages.py:241-253` and `tests/test_discussion_and_stages.py:290-317`.

Required correction: canonicalize/hash the supplied output set before returning any completion replay. The original command ID must return the original result only when the current canonical output hashes are identical; different bytes must conflict without new events.

### M2 — Task packet recovery still fails in the file-published/event-not-published crash window

`prepare_stage` derives a deterministic run ID but puts a fresh `utc_now()` into the packet/run draft on every no-event invocation, then writes a new staged packet. See `ai_manga_workflow/services/stages.py:135-147`.

`ProjectStore.commit` persists the transaction intent, moves prepared files to their final destinations, and only then publishes the event log. See `ai_manga_workflow/kernel/store.py:639-668`. If execution stops after the packet move at line 667 but before the event-log replace at line 668:

- the formal packet and old transaction intent exist;
- no command event exists, so `prepare_stage` does not enter its recorded-event recovery branch;
- retry creates a different packet/draft because `created_at` changed;
- the retry conflicts with the stored intent/destination instead of completing the original transaction.

The new recovery test injects failure only in `_write_projections`, which occurs after both the packet and event log have been published. See `tests/test_discussion_and_stages.py:320-360`. It proves the final recovery branch, not atomic recovery across the earlier publication boundary.

Required correction: recover the stored transaction intent/final packet when no event is present, or make every packet/draft field deterministic for the command and re-enter `commit` with the exact original intent. Add fault injection between prepared-file publication and event-log publication.

### M3 — Artifact replacement still does not emit the required APPROVAL_STALE events

Brief replacement emits `ARTIFACT_SUPERSEDED` and new registrations only. See `ai_manga_workflow/services/discussions.py:150-152`. Stage replacement likewise emits superseded/registered/run/phase events but no `APPROVAL_STALE` events for approvals affected by the replacement. See `ai_manga_workflow/services/stages.py:274-279`.

Approval status appears stale only because the projection reducer mutates its derived in-memory status while processing `ARTIFACT_SUPERSEDED`. See `ai_manga_workflow/kernel/projections.py:25-40`. That produces the expected snapshot but omits the explicit immutable `APPROVAL_STALE` audit event required by the Task 2 brief: “When a new version supersedes an artifact … emit `APPROVAL_STALE` for only affected approvals.”

The replacement tests assert projected statuses only, not the required stale events. See `tests/test_discussion_and_stages.py:858`, `tests/test_discussion_and_stages.py:900`, and `tests/test_discussion_and_stages.py:958`.

Required correction: compute precisely affected approvals from dependency hashes and append one `APPROVAL_STALE` event per affected current approval in the same atomic command. Keep projection derivation deterministic, but do not substitute an implicit projection side effect for the required event trail.

### M4 — A submitted repair can be verified by PASS at an unrelated gate

Repair verification selects every submitted repair in the scope whose submitted artifact IDs are a subset of the current review IDs. It never resolves `source_approval_id` or requires the new PASS to use the same gate as the review that created the repair. See `ai_manga_workflow/services/approvals.py:157-163` and `ai_manga_workflow/services/approvals.py:180-182`.

Because extra current same-scope artifacts are allowed in a review, a SCRIPT_GATE repair can be marked VERIFIED by a PROJECT_GATE PASS that includes the project/episode brief type set plus the submitted script artifacts as extras. The new approval then also applies PROJECT_GATE's phase transition. This breaks gate-specific repair ownership and makes the stored `source_approval_id` informational rather than an enforced lifecycle link.

The repair tests use the same SCRIPT_GATE for the fix review and only assert that the source ID remains stored; they do not test cross-gate rejection. See `tests/test_discussion_and_stages.py:86-98` and `tests/test_discussion_and_stages.py:713-773`.

Required correction: resolve each submitted repair's source approval and allow verification only by a PASS for the same gate and scope, reviewing the submitted artifact IDs/hashes. Unrelated submitted repairs remain blocking.

## Minor findings

### m1 — PROJECT_GATE's project/episode artifact alternatives are not tied to gate scope

`PROJECT_GATE` contains both project-brief and episode-brief type sets, but type-set selection is independent of `scope_type`. See `ai_manga_workflow/services/approvals.py:15` and `ai_manga_workflow/services/approvals.py:154-156`. `_current_artifacts` verifies only that artifact ownership matches the requested scope (`ai_manga_workflow/services/approvals.py:43-52`).

Normal `brief-create` calls generate matching type/scope pairs, but the approval boundary itself would accept project-owned artifacts typed as EPISODE_BRIEF/EPISODE_BRIEF_DATA or episode-owned PROJECT_BRIEF artifacts. Enforce PROJECT types for project scope and EPISODE types for episode scope.

### m2 — Script-review preparation can produce an empty specialist packet

The script-review stage requires PROJECT_GATE and declares SCRIPT/SCRIPT_DATA input types, but preparation merely filters current artifacts by those types and never requires each role-specific input type to be present. See `ai_manga_workflow/services/stages.py:16-19`, `ai_manga_workflow/services/stages.py:120-137`.

Consequently, immediately after PROJECT_GATE PASS—before writer completion—`stage-prepare --stage script_review` succeeds with no script inputs. A restricted director-review packet with nothing to review is not a valid stage contract. Require the stage's input type set before packet creation, with a focused missing-input test.

## Confirmed resolved/compliant areas

- Explicit gate type sets are now evaluated only from explicitly reviewed current artifacts (`ai_manga_workflow/services/approvals.py:147-156`).
- OPEN/IN_PROGRESS repairs block PASS, while submitted repairs can be verified after their submitted artifacts are reviewed (`ai_manga_workflow/services/approvals.py:157-163`, `ai_manga_workflow/services/approvals.py:180-182`), subject to M4's missing same-gate link.
- Packet bytes and recorded contract fields are bound and checked; stored input/output paths are canonical and confined (`ai_manga_workflow/services/stages.py:187-211`).
- A completed run replay under a new command ID compares filename-to-hash mappings and rejects changed bytes (`ai_manga_workflow/services/stages.py:226-254`), subject to M1's original-command bypass.
- Task packets are published through `PreparedFile` with their run event (`ai_manga_workflow/services/stages.py:141-147`), subject to M2's earlier crash window.
- Stage preparation verifies the bytes covered by required approved gates before creating a packet (`ai_manga_workflow/services/stages.py:116-134`).
- Task 2 stages are episode-only and packets use role-specific input filters (`ai_manga_workflow/services/stages.py:120-137`), subject to m2's missing presence check.
- Nested visual assets receive distinct versioned destinations and unreferenced attempts remain only as run evidence (`ai_manga_workflow/services/stages.py:221-225`, `ai_manga_workflow/services/stages.py:257-266`).
- Project and episode brief projections are event-derived, and only PASS enters the phase/configuration branch (`ai_manga_workflow/services/approvals.py:180-198`).
- Non-PASS decisions remain non-approved and do not advance phase (`ai_manga_workflow/services/approvals.py:169-179`).
- No database, GUI, external generation/editing/TTS/publishing API, SDK, credential, login, upload, or polling integration appears in the fresh diff. `imagegen_or_manual_import` remains metadata only (`ai_manga_workflow/services/stages.py:19`, `ai_manga_workflow/services/stages.py:140`).
- No Git repository was initialized, and the legacy modules scheduled for Task 5 remain present.

## Required re-review evidence

1. Same `stage-complete` command ID + same root + changed output bytes returns `CONFLICT`; identical bytes replay with no new events.
2. Fault injection after packet publication but before event-log publication recovers the exact original packet/run/intent without duplicates or orphan state.
3. Brief, script, and visual replacements emit precise `APPROVAL_STALE` events for affected approvals and none for unrelated approvals.
4. A submitted repair can be verified only by PASS at its source approval's gate; a different gate remains blocked.
5. PROJECT_GATE rejects project/episode brief type sets that do not match the declared scope.
6. Script-review preparation fails before packet creation when current SCRIPT and SCRIPT_DATA inputs are absent.

