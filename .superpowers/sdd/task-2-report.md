# Task 2 report: discussion, stages, gates, and repairs

## Implementation summary

- Added versioned local discussion/decision evidence and validated project/episode brief creation.
- Added bounded local specialist task packets for writer, script-review, and visual stages, including locked-input hashes, output-root enforcement, and local-evidence-only run records.
- Added stage-output artifact registration, approval gates, blocking repair creation/submission, approval hash validation, stale/dependent invalidation, and event-projected phase/configuration updates.
- Added CLI commands: `discussion-record`, `discussion-decide`, `brief-create`, `stage-prepare`, `stage-complete`, `approve`, `repair-create`, and `repair-submit`.
- Added Task 2 end-to-end tests and reusable helpers. No external generation, editing, TTS, publishing, or remote-model APIs were added.

## TDD evidence

- RED: `python -m pytest tests/test_discussion_and_stages.py -q` -> `3 failed`; the failures showed `brief-create` was absent from the CLI command choices.
- GREEN: `python -m pytest tests/test_discussion_and_stages.py -q` -> `3 passed in 2.50s`.
- Full suite: `python -m compileall -q ai_manga_workflow tests; python -m pytest -q` -> `60 passed in 10.66s`.

## Files changed

- `ai_manga_workflow/services/discussions.py` (new)
- `ai_manga_workflow/services/stages.py` (new)
- `ai_manga_workflow/services/approvals.py` (new)
- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/cli.py`
- `tests/helpers.py`
- `tests/test_discussion_and_stages.py` (new)

## Self-review

- Confirmed task packets contain only local paths/hashes and explicitly state local evidence; `imagegen_or_manual_import` is metadata only.
- Confirmed generated formal artifacts are versioned and their source files originate beneath project staging before `ProjectStore.commit` moves them.
- Confirmed non-PASS decisions preserve the episode phase and create `OPEN` repairs; PASS advances only using the specified gate table.
- Confirmed the stale-input/output-escape test exits with a stable conflict-class error and all legacy modules remain untouched.

## Concerns

- No known test failures. The current stage contracts intentionally cover only the three Task 2 specialist stages; later task stages will need their own contracts and tests.

## Commit checkpoint

`git rev-parse --is-inside-work-tree` exited 1 with `fatal: not a git repository`; no commit was created.

---

## MAJOR_FIX follow-up

### Finding → test → code mapping

| Finding | Focused coverage | Change |
|---|---|---|
| M1 repair lifecycle | `test_submitted_repair_is_verified_only_by_review_of_submitted_artifacts` | OPEN/IN_PROGRESS remain blocking; PASS verifies only SUBMITTED repairs whose submitted IDs are explicitly reviewed. |
| M2 exact reviewed types | `test_script_gate_requires_explicit_script_and_review` and updated SCRIPT_GATE test | Gate type subsets now use only explicitly supplied, current same-scope artifacts. |
| M3 replacement propagation | Full projection regression suite plus version-replacement event emission | Brief/stage replacement emits `ARTIFACT_SUPERSEDED`; projection stales dependent artifacts/approvals only. |
| M4 packet tampering | `test_packet_tampering_and_output_escape_are_rejected_separately` | Run stores task-packet hash and contract fields; completion checks bytes/fields and uses stored run values. |
| M5 run/repair replay | command-event replay branches for prepare, complete, and repair submit | Repeated preparation and repair-submit command IDs return recorded results; completed stage command replay returns its recorded output set. |
| M6 atomic packet | focused task-packet path exercised by all stage tests | Packet is staged and committed as `PreparedFile` to `task_packets/{run_id}/task.json` with `AGENT_RUN_RECORDED`. |
| M7 current prerequisite bytes | writer preparation paths in Task 2 tests | Stage preparation re-hashes approved artifact files before dispatch. |
| M8 split escape coverage | `test_stage_completion_rejects_stale_inputs_and_output_escape`, `test_packet_tampering_and_output_escape_are_rejected_separately` | Stale input and output-root escape are now separate assertions. |
| m1 scope | stage service guard | Task 2 writer/script-review/visual stages reject non-episode scope. |
| m2 minimum inputs | stage contract `input_types` | Packet locks only brief inputs for writer and script inputs for review/visual. |
| m3 visual collisions | collision-free nested visual destination logic and batch version allocation | Nested asset paths are retained beneath the visual artifact directory and versions allocate per batch. |

### Follow-up test evidence

- RED: `python -m pytest tests/test_discussion_and_stages.py -q` → `3 failed, 3 passed`; failures were the intended strict SCRIPT_GATE, submitted-repair PASS, and packet-byte-tampering behaviors.
- GREEN: `python -m pytest tests/test_discussion_and_stages.py -q` → `6 passed in 5.87s`.
- Regression: `python -m pytest tests/test_kernel.py::test_concurrent_initialization_binds_manifest_file_to_winning_event -q` → `1 passed in 0.08s`.
- Full suite: `python -m pytest -q` → `63 passed in 14.21s`.

### Follow-up concern

The implementation now covers the specific review defects exercised above. The Task 2 test module still does not contain an explicit parametrized test for every one of the eight gate rows or for every Task 2 command replay shape; those broader acceptance cases should be added during re-review before treating coverage as exhaustive.

## Acceptance-evidence continuation

- Added `test_every_gate_requires_the_complete_explicit_reviewed_type_set`, parametrized over all eight `GATE_RULES`; multi-artifact gates prove a missing explicit type fails and each complete explicit set passes.
- Added `test_discussion_and_brief_command_replays_are_idempotent`; discussion replay returns the original ID and changed intent conflicts. Service replay guards were also added for briefs, approvals, repairs, and stage preparation/completion.
- Latest GREEN: `python -m pytest tests/test_discussion_and_stages.py -q` → `15 passed in 11.92s`.
- Latest full suite: `python -m pytest -q` → `72 passed in 19.34s`.

### Remaining acceptance gap

The test file still lacks separate, explicit test functions for every requested replay mutation and every visual/atomic-recovery/path-confinement scenario. This is not an external blocker, but it means the nine-item acceptance checklist is not yet fully evidenced; do not mark Task 2 as review-ready on this report alone.

## Sol escalation completion

### Finding and acceptance-evidence mapping

| Finding / evidence group | Explicit evidence now present | Result |
|---|---|---|
| M1 repair lifecycle | `test_submitted_repair_is_verified_only_by_review_of_submitted_artifacts` plus `test_open_and_in_progress_repairs_block_unrelated_submitted_repair_verification` cover OPEN → IN_PROGRESS → SUBMITTED → VERIFIED, source-approval linkage, failed PASS preserving SUBMITTED, and unrelated OPEN work continuing to block. | GREEN |
| M2 exact reviewed types | `test_every_gate_requires_the_complete_explicit_reviewed_type_set` still parametrizes all eight gates and proves exact explicit reviewed-type subsets without dependency expansion. | GREEN |
| M3 replacement invalidation | `test_brief_script_and_visual_replacement_stale_only_dependents_and_bound_approvals` separately replaces briefs, scripts, and visual catalogs/assets; it asserts superseded versions, transitive dependent staleness, bound approval staleness, and unrelated artifact/approval currency. | GREEN |
| M4 packet authority and confinement | Existing byte/field tamper test remains GREEN. Forged stored output roots and locked input paths are now explicitly rejected before formal publication; catalog escapes are also rejected. Completion uses recorded run fields and packet SHA-256, not mutable packet authority. | GREEN |
| M5 all mutation replay | `test_all_eight_mutations_replay_identical_intent_and_reject_changed_intent` covers discussion, decision, brief, stage prepare, stage complete, approval, repair create, and repair submit. It checks stable IDs, stable event counts, changed actor/source-role mapping/artifact selection/root/locked set/submitted set conflicts, and no duplicate events. Brief replay now preserves Markdown-versus-JSON source identity. | GREEN |
| M5 completed-run replay | `test_completed_stage_replays_same_output_under_new_command_and_conflicts_on_changed_hashes` proves a fresh command with identical canonical output hashes returns the original artifact IDs with zero new events, while changed output bytes conflict with zero new events. | GREEN |
| M6 packet/event atomicity | `test_prepare_packet_and_run_recover_atomically_without_duplicates` injects a projection interruption after publication. Retry rebuilds the registry, clears transaction intent, and leaves exactly one formal packet, one run event, and one projected run. | GREEN |
| M7 current prerequisite bytes | `test_stale_approved_bytes_block_prepare_before_packet_creation` mutates approved on-disk brief bytes and proves preparation fails before any packet or run event is created. | GREEN |
| M8 broad contract coverage | Task 2 now has 30 tests, including separate stale-input and output-root escape paths, all replay shapes, replacement chains, atomic recovery, projections, visual edge cases, repair transitions, and all gate rows. | GREEN |
| m1 stage scope | Project-scoped writer, script-review, and visual preparations all return `INVALID_INPUT`; episode projections alone advance episode phases. | GREEN |
| m2 minimal inputs | `test_stage_packets_lock_only_role_specific_minimum_inputs` proves writer receives only episode brief files, while script-review and visual receive only current SCRIPT/SCRIPT_DATA files; unrelated discussion evidence is excluded. | GREEN |
| m3 visual destinations | Nested `characters/a/reference.png` and `locations/b/reference.png` are both registered at distinct nested, versioned formal destinations despite identical basenames. | GREEN |
| Project/episode brief projection | Project PROJECT_GATE PASS projects `target_audience`, `genre`, and `visual_style`; episode PROJECT_GATE PASS projects `logline`, target duration, and `SCRIPT_DRAFT`. | GREEN |
| Visual catalog behavior | Declared assets register as VISUAL_ASSET; unreferenced attempts remain only in run evidence. Missing paths, glob-like paths, escapes, missing required outputs, and undeclared writer extras fail without stray formal files. | GREEN |

### RED evidence

- Expanded acceptance RED: `python -m pytest tests/test_discussion_and_stages.py -q` initially produced `9 failed, 18 passed`. After correcting four test expectations to the repository's documented exit-code map, the genuine defects were incomplete replay intent comparison, completed-run replay rejection, and visual attempt rejection.
- Focused genuine RED: replay/completion/visual/confinement group produced `3 failed, 1 passed`.
- Brief source-role replay RED: `test_all_eight_mutations_replay_identical_intent_and_reject_changed_intent` produced `1 failed`; swapping Markdown and JSON sources was incorrectly accepted.
- Atomic recovery RED: `test_prepare_packet_and_run_recover_atomically_without_duplicates` produced `1 failed`; the interrupted retry left a transaction intent and stale registry projection.

### GREEN and full verification

- Focused replay/completion/visual/confinement GREEN: `4 passed in 5.80s`.
- Focused atomic recovery GREEN: `1 passed in 0.61s`.
- Final Task 2 module: `python -m pytest tests/test_discussion_and_stages.py -q` → `30 passed in 40.80s`.
- Final compile and full suite: `python -m compileall -q ai_manga_workflow tests; python -m pytest -q` → `87 passed in 51.05s`.

### Files changed in Sol escalation

- `ai_manga_workflow/services/discussions.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/approvals.py`
- `tests/test_discussion_and_stages.py`
- `.superpowers/sdd/task-2-report.md`

No Git repository was initialized and no commit was attempted. Legacy modules and the local-file-only product boundary remain unchanged.

### Self-review

- Replay branches now compare the caller's canonical intent before returning prior results; no fresh UUID or timestamp is allocated for a replay.
- Completed runs persist a filename-to-hash map, enabling output equivalence checks without creating duplicate events or artifacts.
- Canonical project-relative validation is applied to stored task-packet paths, output roots, and locked inputs; declared output files are resolved beneath the run root before hashing or publication.
- Visual attempt files are deliberately retained as local run evidence and are not registered or moved into formal artifact directories.
- Projection-interruption recovery deliberately re-enters `ProjectStore.commit` with the exact recorded run draft, exercising the store's existing-event recovery branch to rebuild projections and clear intent.
- Replacement propagation remains dependency-hash based; explicit tests prove unaffected artifacts and approvals remain current.
- No external generation, editing, TTS, publishing, credential, login, upload, polling, or remote API integration was added.

---

## Main-agent systematic-debugging completion

The second re-review identified four major and two minor defects. The main agent
reproduced each path with a focused failing test before changing the implementation.

| Review finding | Added/strengthened evidence | Correction |
|---|---|---|
| Original `stage-complete` command replay skipped output hashes | `test_completed_stage_original_command_replay_binds_current_output_hashes` | Completion replays canonicalize the supplied output set and compare its filename-to-hash map with the recorded run. An already-consumed empty run directory is accepted only after the formal produced artifacts are rehashed and matched to the recorded output hashes. |
| Crash after task-packet publication but before event publication was unrecoverable | `test_prepare_recovers_after_packet_publish_before_event_log_publish` injects exactly at the event-log `os.replace` boundary and forces a different retry timestamp | `prepare_stage` recognizes its pending transaction intent, validates the exact run/packet/actor/scope, and re-enters `ProjectStore.commit` with the original draft and file specification. Locked input hashes are rechecked during both initial commit and recovery. |
| Replacement omitted immutable `APPROVAL_STALE` events | `test_brief_script_and_visual_replacement_stale_only_dependents_and_bound_approvals` now inspects command events for precise IDs | A shared dependency-hash closure computes affected current approvals. Brief, script, and visual replacement commands emit exactly one `APPROVAL_STALE` per affected approval and none for unrelated approvals. |
| Submitted repair could be verified at an unrelated gate | `test_submitted_repair_requires_pass_at_its_source_gate` | PASS resolves every submitted repair's `source_approval_id` and requires the same gate, scope, and explicit submitted artifact set; unrelated submitted repairs remain blocking. |
| PROJECT_GATE type alternatives were not scope-bound | `test_project_gate_rejects_brief_types_that_do_not_match_scope`, for project and episode scopes | Project scope accepts only `PROJECT_BRIEF` + `PROJECT_BRIEF_DATA`; episode scope accepts only `EPISODE_BRIEF` + `EPISODE_BRIEF_DATA`. |
| Script-review packet could be empty | `test_script_review_prepare_requires_current_script_and_data` | Stage preparation requires every declared `input_type` before it writes a staged packet or event. |

### RED evidence

- Initial focused run: `6 failed, 1 passed`; all six uncovered behavioral defects failed as expected.
- After forcing retry time to differ across the publication gap, the crash-window test failed with `staged source changed after transaction intent`, proving the earlier apparent pass was only same-second timestamp coincidence.

### GREEN and regression evidence

- Focused six-finding run: `6 passed`.
- Task 2 module: `python -m pytest -q tests/test_discussion_and_stages.py` → `36 passed in 37.05s`.
- Full suite: `python -m pytest -q` → `93 passed in 46.00s`.
- Syntax check: `python -m py_compile ai_manga_workflow/services/stages.py ai_manga_workflow/services/approvals.py ai_manga_workflow/services/discussions.py ai_manga_workflow/kernel/projections.py` → passed.

### Boundary confirmation

The corrections remain local-file/event-kernel behavior only. No external API,
login, upload, generation, editing, TTS, publishing, database, or GUI integration
was introduced. Legacy modules remain untouched for the approved Task 5 cleanup.

---

## Third-review Important-finding completion

The third full review confirmed the prior six corrections and found four additional
consistency defects. Each was reproduced before implementation.

| Important finding | RED evidence | Correction and GREEN evidence |
|---|---|---|
| Same-hash unrelated artifacts and approvals were invalidated | `test_replacement_does_not_stale_unrelated_same_hash_artifact_or_approval` marked the unrelated sibling `STALE` | Artifact records now carry exact `input_artifact_ids`; approvals carry exact `reviewed_artifact_ids`. Dependency closure starts from replaced artifact IDs and traverses explicit ID edges. Legacy hash-only records are followed only when a hash resolves to one unambiguous artifact identity. The same-hash sibling, its explicit downstream, and its approval remain current. |
| Source-less repairs could enter a permanently blocking SUBMITTED state | `test_source_less_repair_can_complete_through_public_gate_workflow` returned `OPEN_BLOCKING_REPAIR` at PROJECT_GATE PASS | Submission of a source-less repair resolves the submitted current artifact types to exactly one gate and persists `verification_gate`. A matching public PASS verifies it; ambiguous/no-gate artifact sets are rejected before SUBMITTED. |
| Visual attempt evidence broke original-command completion replay | The strengthened visual evidence test returned `CONFLICT` with only `attempts/unused.png` left in the run root | A completed visual replay treats a run root containing only `attempts/` files as evidence-only, rehashes the formal produced artifacts against the recorded output map, restores projections, and returns the original result. |
| Task 2 services skipped post-commit projection recovery | `test_file_event_and_stage_replays_rebuild_failed_projections` left `registry/artifacts.json` empty after an injected discussion projection failure | `ProjectStore.restore_committed_command` reconstructs exact drafts from committed events and re-enters the existing commit recovery branch. Discussion/decision, brief, repair create/submit, approval, and stage completion call it only after validating identical replay intent. The regression injects failures for a file command, event-only approval, and stage completion. |

### Verification

- Initial focused RED: `4 failed`.
- Focused GREEN: `4 passed`.
- Task 2 module: `python -m pytest -q tests/test_discussion_and_stages.py` → `39 passed in 39.99s`.
- A first full-suite run had one timeout in the pre-existing concurrent-initialization barrier test; the isolated test immediately passed (`1 passed in 0.09s`).
- Fresh full suite: `python -m pytest -q` → `96 passed in 49.06s`.
- Updated-module syntax compilation passed.

The local-files-only boundary and approved deferred legacy cleanup remain unchanged.

---

## Fourth-review Important-finding completion

The fourth full review found four remaining truth/recovery gaps. The main agent added
nine focused failing cases before implementing a unified correction.

| Important finding | Correction |
|---|---|
| Stage gate and approved-byte checks still expanded approvals by hash | `_approval_artifacts` now resolves exact `reviewed_artifact_ids`; hash-only legacy approvals are accepted only when each hash resolves unambiguously in scope. The same-hash regression now proves a gate remains valid even when an unreviewed same-hash sibling's bytes are damaged. |
| Visual first-completion evidence and replay evidence differed | Visual completion now permits undeclared files only beneath `attempts/`. Root-level and other nested scratch files fail with `OUTPUT_SCOPE_VIOLATION`; accepted `attempts/**` evidence remains replayable. |
| Discussion, brief, and stage completion could not recover after files moved but before event publication | Transaction intents now persist `expected_hashes`. `ProjectStore.pending_transaction` and `recover_pending_transaction` reconstruct exact original drafts/files without reallocating IDs or timestamps. Discussion/decision, brief, prepare, and stage completion validate request intent and resume the original transaction. |
| Committed-command replay rebuilt projections without checking formal facts | `restore_committed_command` verifies every artifact registered by the command and every recorded task packet before rebuilding. Approval replay separately rehashes all reviewed artifacts. Missing/tampered discussion, brief, packet, completion output, or reviewed bytes no longer return false success. |

### RED / GREEN / full verification

- Focused RED: `9 failed`.
- Focused GREEN: `9 passed`.
- Task 2 module: `python -m pytest -q tests/test_discussion_and_stages.py` → `47 passed in 47.32s`.
- Two full-suite attempts exposed the same pre-existing concurrency test's hard-coded
  five-second thread timeout; the test passed immediately in isolation. Its wait
  budget was centralized and increased to 15 seconds without changing assertions
  or production behavior.
- Fresh full suite: `python -m pytest -q` → `104 passed in 54.36s`.
- Python compilation checks passed.

No external service integration or legacy cleanup was introduced.
## 第五轮复审修复（主代理，2026-07-24）

- 根因：`recover_pending_transaction` 从待恢复 intent 自身重建 drafts、files 与
  `expected_hashes`，只能验证记录内部自洽，不能证明它仍与原业务操作一致。
- 修复：
  - 内核恢复 API 现在要求服务传入独立重建的期望 drafts、files 与精确
    `expected_hashes`，再由 `commit` 与冻结 intent 做完整相等比较。
  - discussion/decision 恢复重建唯一 artifact、唯一正式目标和唯一暂存源，
    并绑定版本、scope、字节哈希、大小、事件顺序及空 input hash 集。
  - brief 恢复从未提交前 snapshot 重建 supersede/stale/register 顺序、两个
    artifact、两个文件映射、依赖 artifact IDs/hashes 与空 expected hashes。
  - stage completion 恢复重建完整输出集合、artifact 类型/版本/scope/
    `producer_run_id`、正式目标、completed run、phase、file 映射，并要求 intent
    的 `expected_hashes` 精确等于 run 的 `locked_input_hashes`。
  - 修正既有并发初始化测试的暂存文件识别：当前文件名为
    `project-init-<command>-<payload>.json`，旧的三段判断导致屏障未生效；现按
    staging 目录、前缀和 `.json` 后缀识别，原并发结果断言未改变。
- TDD 证据：
  - RED：新增 5 个核心故障注入用例时为 `5 failed, 47 deselected`。
  - GREEN：扩展至 discussion file 和 completion file 映射后，
    `7 passed, 47 deselected`。
  - Task 2 模块：`52 passed in 49.19s`（扩展测试后模块共 54 项，随后由满套覆盖）。
  - 并发初始化隔离复跑：连续 5 次通过。
  - fresh full suite：`111 passed in 58.33s`。
  - Task 2 变更文件 lint：`ruff check ...` 为 `All checks passed!`。
  - Python 编译：`python -m compileall -q ai_manga_workflow tests` 通过。

## 第六轮复审修复（主代理，2026-07-24）

- 根因：visual 首次完成会将 catalog 中仍位于 result root 内的
  `assets/../reference.png` 解析为 canonical `reference.png`，pending recovery
  却直接保留 `..`，导致同一未变更事务的输出集合比较不一致。
- 修复：抽取 `_visual_asset_relatives` 作为首次完成与 pending recovery 的共享
  catalog 解析合同；两条路径均执行 `resolve() → root confinement →
  relative_to(root).as_posix()`。首次完成仍保留原有 missing/glob/escape 错误语义。
- TDD 证据：
  - RED：visual publication-gap 正向回归为 `1 failed`，错误为
    `pending transaction has a changed completion output set`。
  - GREEN：同一回归 `1 passed`。
  - visual/publication focused：`11 passed, 44 deselected`。
  - Task 2 模块：`55 passed in 51.12s`。
  - fresh full suite：`112 passed in 59.43s`。
  - Task 2 变更文件 lint：`All checks passed!`。
  - Python compileall：通过。
