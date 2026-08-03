# Task 2 Review Report

## Verdict

- **Spec compliance: MAJOR_FIX — does not approve or advance Task 2.**
- **Code/test quality: MAJOR_FIX.**
- **Finding count: 8 major, 3 minor.**
- Review basis: `task-2-brief.md`, `task-2-report.md`, and the authoritative `task-2-review.diff`.
- Test execution: not rerun. The reported `60 passed` is treated as evidence only, per the review instruction; the blocking defects below are directly established by control flow and missing coverage.

## Blocking findings

### M1 — Submitted repairs can never be verified by the required new PASS

`_open_repairs` classifies `SUBMITTED` as blocking, and every PASS is rejected whenever that list is non-empty. The only code that changes repairs to `VERIFIED` is inside the now-unreachable PASS branch. Consequently, `repair-submit` leaves the scope permanently unable to pass. If the guard were merely removed, the same branch would incorrectly verify every OPEN/IN_PROGRESS/SUBMITTED repair in the scope rather than only the submitted repair(s) covered by the successful review. See `ai_manga_workflow/services/approvals.py:39-40`, `ai_manga_workflow/services/approvals.py:112-113`, and `ai_manga_workflow/services/approvals.py:130-132`.

Required correction: OPEN/IN_PROGRESS work remains blocking; a PASS may resolve only the relevant SUBMITTED repair whose submitted artifacts/hashes were actually reviewed, while unrelated blocking repairs remain blocking.

### M2 — Gate type-set rules are evaluated against unreviewed dependency artifacts

The implementation starts with the explicitly reviewed artifact types, then adds types for every hash listed in those artifacts' inputs before evaluating `required_type_sets`. This violates the contract that one required type set must be a subset of the **reviewed artifact types**. It lets a SCRIPT_GATE review containing only `SCRIPT_REVIEW` pass because that artifact happens to depend on a `SCRIPT`; the approval remains bound only to the explicitly supplied review artifact. See `ai_manga_workflow/services/approvals.py:98-110`.

The Task 2 helper/test bakes in this bypass: the helper returns only the `SCRIPT_REVIEW` artifact, and the test submits only that ID to SCRIPT_GATE. See `tests/helpers.py:132-136` and `tests/test_discussion_and_stages.py:37-42`.

Required correction: evaluate the exact required type sets only against explicitly reviewed, same-scope, current artifact versions. Dependencies may be validated separately, but must not silently expand the reviewed set.

### M3 — New artifact versions do not supersede old versions or stale affected approvals

Brief creation computes a higher version and registers two new artifacts, but emits neither `ARTIFACT_SUPERSEDED` for the replaced pair nor `APPROVAL_STALE` for approvals affected through dependency hashes. See `ai_manga_workflow/services/discussions.py:102-116`.

Stage completion has the same problem: it calculates new version numbers and records new artifacts, but never supersedes replaced same-type artifacts or explicitly stales affected approvals. See `ai_manga_workflow/services/stages.py:127-141`.

Because `_current_artifacts` rejects only artifacts already marked STALE/SUPERSEDED/REJECTED, every prior version remains reviewable as “current.” See `ai_manga_workflow/services/approvals.py:43-55`.

This breaks precise upstream-replacement invalidation, keeps old PASS approvals active, prevents MINOR_FIX dependents from becoming stale when the repaired version arrives, and permits gates to approve obsolete versions.

### M4 — A modified task packet is trusted instead of being detected as stale

Preparation records the authoritative task type, input paths/hashes, output root, and required outputs in `AgentRunRecord`. See `ai_manga_workflow/services/stages.py:61-71`. Completion then reloads mutable `task.json` and trusts its `allowed_output_root`, `locked_input_hashes`, `stage`, `scope`, and `required_outputs` without comparing them to the stored run record or a packet hash. See `ai_manga_workflow/services/stages.py:93-116`.

This allows packet tampering to redirect a run to another in-project staging root, change the stage/output contract, change artifact ownership scope, or introduce `..` input paths. The resulting artifact type, owner, dependencies, and phase are all derived from the mutable packet. See `ai_manga_workflow/services/stages.py:129-141`.

Required correction: bind the packet bytes or canonical fields to the run event, reject any mismatch as `TASK_PACKET_STALE`, validate every packet path as canonical and beneath the project root, and use the stored run contract—not mutable packet values—as completion authority.

### M5 — Task 2 commands are not idempotent by `command_id`, and completed runs reject identical replay

The store can replay only when the newly supplied drafts exactly match existing events; otherwise it raises `CONFLICT`. See `ai_manga_workflow/kernel/store.py:483-516`. Task 2 services generate fresh UUIDs and timestamps before every commit, so a retry with the same command ID produces different drafts:

- discussion/brief artifacts: `ai_manga_workflow/services/discussions.py:47-61`, `ai_manga_workflow/services/discussions.py:69-75`
- stage preparation: `ai_manga_workflow/services/stages.py:61-71`
- approvals and repairs: `ai_manga_workflow/services/approvals.py:72-74`, `ai_manga_workflow/services/approvals.py:115-128`

`submit_repair` also rejects replay after the first submission based on the new status before reaching the store (`ai_manga_workflow/services/approvals.py:78-87`). `complete_stage` rejects every completed run before comparing output hashes, so it cannot accept an identical-output replay and distinguish it from a different-output reuse (`ai_manga_workflow/services/stages.py:112-113`).

Required correction: resolve an existing command before allocating IDs/timestamps or staging files and return the original result for identical intent. For agent runs, compare canonical output hashes: identical completion is idempotent; different hashes are a conflict.

### M6 — Task packet creation is outside the atomic commit

`prepare_stage` creates directories and writes the final `task_packets/{run_id}/task.json` directly, then commits only the `AGENT_RUN_RECORDED` event. See `ai_manga_workflow/services/stages.py:65-71`. A crash or conflicting/reused command can therefore leave an unregistered packet, while an event/projection failure can diverge packet state from the event stream. This bypasses the repository's `PreparedFile` transaction mechanism used for versioned artifacts.

Required correction: write the packet to project staging and publish it atomically with the run event, with recovery/idempotency tied to `command_id`.

### M7 — Stage prerequisite checks do not verify that an APPROVED gate still binds current bytes

`_gate_passed` checks only gate/scope/status and never verifies that the approval's bound hashes still correspond to current registered artifact bytes. See `ai_manga_workflow/services/stages.py:37-38`. `prepare_stage` immediately treats that status as sufficient and builds a packet from registry hashes without hashing the files before dispatch. See `ai_manga_workflow/services/stages.py:52-63`.

Thus an externally modified approved brief/script can still authorize specialist work; the mismatch is discovered only at completion, after the restricted stage has already been dispatched. This does not satisfy “approvals bind current SHA-256 hashes.”

Required correction: prerequisite resolution must confirm the approval is current and each reviewed hash still matches a current, same-scope artifact and its on-disk bytes before preparing a stage.

### M8 — The tests do not exercise most Task 2 contracts, and the escape test never reaches the escape check

The new test file contains only three tests: PROJECT_GATE PASS, one MINOR_FIX case, and one combined stale-input/output-root case. See `tests/test_discussion_and_stages.py:16`, `tests/test_discussion_and_stages.py:37`, and `tests/test_discussion_and_stages.py:51`.

The combined test mutates a locked input and supplies an outside root, but completion checks the locked hash before checking the output root. See `tests/test_discussion_and_stages.py:51-61` and `ai_manga_workflow/services/stages.py:103-110`. Therefore it passes on `TASK_PACKET_STALE` without testing output-root rejection at all.

There is no Task 2 coverage for discussion/decision versioning, project-scoped briefs/configuration, replacement staleness, all eight gate type sets, MAJOR_FIX, REJECT, repair submission/verification, packet tampering, extra-file/glob rejection, visual asset registration, same/different agent-run replay, command replay, or task-packet atomicity. The reported 60-pass suite does not provide evidence for these required contracts.

## Non-blocking findings

### m1 — Episode specialist contracts accept project scope and return a phase that is not projected

The generic scope check accepts either project or episode for every stage, including `episode_writer`, and project-scoped outputs are sent to `reports/`. See `ai_manga_workflow/services/stages.py:28-34`, `ai_manga_workflow/services/stages.py:45-55`. Completion sets an episode phase only for episode scope but always returns the contract's `current_phase`, so a project-scoped writer run claims `SCRIPT_REVIEW` without any matching projection update. See `ai_manga_workflow/services/stages.py:139-142`.

Define and enforce the permitted scope per stage; the three Task 2 specialist stages should not silently change storage and phase semantics when invoked at project scope.

### m2 — Stage packets expose every current artifact in the scope instead of stage-specific minimum inputs

Preparation includes all non-stale artifacts owned by the scope in every packet. See `ai_manga_workflow/services/stages.py:62-63`. This is bounded by scope but not minimal or role-specific; a writer can receive unrelated current visual/review/discussion artifacts. Define input artifact types per stage and lock only those necessary for that contract.

### m3 — Valid visual catalogs can collide at formal destinations

Visual asset paths may be nested, but `_destination` discards parent directories and uses only the basename stem. Completion also calculates every VISUAL_ASSET version from the unchanged pre-commit snapshot. See `ai_manga_workflow/services/stages.py:45-48` and `ai_manga_workflow/services/stages.py:129-136`. Two declared assets such as `characters/a/reference.png` and `locations/b/reference.png` map to the same formal destination and cause the transaction to fail. Preserve a canonical collision-free path or allocate distinct versioned destinations.

## Confirmed compliant areas

- The authoritative diff adds no database, GUI, credential, login, upload, polling, external generation/editing/TTS/publishing SDK, or API integration.
- `imagegen_or_manual_import` is stored as task metadata only (`ai_manga_workflow/services/stages.py:16-19`, `ai_manga_workflow/services/stages.py:66`).
- Run evidence explicitly avoids claiming remote identity proof (`ai_manga_workflow/services/stages.py:70`).
- The eight gate names/type tables and three Task 2 stage output mappings match the brief (`ai_manga_workflow/services/approvals.py:14-23`, `ai_manga_workflow/services/stages.py:16-25`).
- Non-PASS decisions do not emit a phase-advance event; phase advancement is in the PASS branch only (`ai_manga_workflow/services/approvals.py:119-148`).
- The diff does not delete the legacy modules that must remain through Task 4.
- The unmodified-packet completion path rejects a different result root and undeclared files (`ai_manga_workflow/services/stages.py:109-110`, `ai_manga_workflow/services/stages.py:116-126`).

## Required re-review evidence

Before Task 2 can receive PASS, add focused tests demonstrating:

1. exact reviewed-type-set enforcement for all eight gates;
2. OPEN/IN_PROGRESS/SUBMITTED repair transitions and successful submitted-repair verification by a new PASS;
3. precise stale propagation on brief/script/visual replacement, including unaffected approvals remaining current;
4. packet byte/field tamper rejection and canonical input/output path confinement;
5. repeated identical `command_id` replay for every Task 2 command;
6. same-output agent-run replay succeeds idempotently while different output hashes conflict;
7. task packet and run event atomic recovery;
8. project/episode scope restrictions and project/episode configuration projections;
9. visual catalog assets, undeclared attempt files, glob/path escape cases, and destination collisions.
