# Task 2 第四轮复审报告

## 结论

- **规格符合性：MAJOR_FIX。Task 2 仍不应通过，也不得进入下一任务。**
- **代码与测试质量：MAJOR_FIX。**
- **问题计数：Critical 0，Important 4，Minor 0。**
- 复审依据：未变更的 Task 2 brief、完整设计、实施计划 Task 2、更新后的实现报告、第三轮报告、完整 fresh baseline diff `task-2-review-4.diff`，以及 fresh snapshot。
- 快照核对：fresh snapshot 的 9 个变更文件与当前工作区逐文件 SHA-256 一致。
- 测试说明：本轮未重跑完整 pytest。主代理报告的 Task 2 `39 passed` 和 fresh full suite `96 passed` 仅作为已有证据；本轮另外执行了四个最小定向探针，分别确认下面四条未覆盖路径。

第三轮报告的四项 Important 修复本身均已确认：

- 新产物和审批记录带有精确 artifact ID，替换传播使用 ID 闭包；无歧义旧记录仍有 hash fallback。
- source-less repair 在提交时解析并持久化唯一 `verification_gate`，匹配门禁 PASS 可公开完成。
- `attempts/**` 是唯一剩余文件时，视觉原完成命令可重放。
- 已提交事件后的普通重放会调用 `restore_committed_command` 重建投影并清除 intent。

以下四项是全量审查中新确认的独立边界，不重复第三轮已修复问题。

## Important 问题

### I1 — 精确 approval ID 语义没有贯穿阶段门禁，仍会被同哈希无关产物破坏

失效传播已经改用 `reviewed_artifact_ids`，但阶段门禁仍按 `reviewed_artifact_hashes` 扫描作用域内的全部当前产物。`_gate_passed` 收集每个同哈希产物，再把产物数量与审批哈希数量比较，见 `ai_manga_workflow/services/stages.py:37-48`。

因此，一个审批精确审核了产物 A 后，只要同一 episode 出现无关产物 B 且字节与 A 相同，`matched` 数量就会增大，合法审批被错误视为未通过。阶段准备随后返回 `GATE_NOT_PASSED`。本轮最小探针使用带 `reviewed_artifact_ids=["brief-a"]` 的审批和同哈希无关兄弟，直接确认 `_gate_passed(...)` 返回 `False`。

准备前的字节复核也仍按哈希扫描全部产物，见 `ai_manga_workflow/services/stages.py:215-221`。若 B 的登记哈希与 A 相同、但 B 自身文件后来损坏，A 的审批会被错误报告为 `APPROVAL_STALE`，尽管 B 从未被该审批审核。

新增同哈希测试只验证替换传播后兄弟产物/下游/审批保持 current，见 `tests/test_discussion_and_stages.py:1223-1272`；它没有继续调用依赖该审批的 `stage-prepare`。

**要求修正：** 阶段门禁和批准文件复核应优先使用 `reviewed_artifact_ids` 精确解析审核集合；只有旧审批缺少 ID 时才使用与投影一致的无歧义 hash fallback。增加同哈希兄弟存在时门禁仍通过，以及未审核兄弟损坏不污染审批的回归。

### I2 — 视觉首次完成接受的任意未引用证据，只有放在 `attempts/**` 才能幂等重放

视觉首次完成不会拒绝 `actual - allowed`；目录中任何未被 catalog 声明的额外文件都会保留为本地运行证据。见 `ai_manga_workflow/services/stages.py:373-379`。这与 brief 的“未引用尝试文件保留在 run evidence directory”一致，且 brief 没有规定必须使用 `attempts/` 子目录。

原命令重放却只在所有剩余文件首段目录名都是 `attempts` 时走 evidence-only 恢复，见 `ai_manga_workflow/services/stages.py:320-327`。例如首次完成接受根目录 `unused.png` 或 `scratch/unused.png`；正式 catalog 和声明资产被移动后，重放看到的剩余集合非空、又缺少 required output，遂在 `ai_manga_workflow/services/stages.py:366-372` 返回 `CONFLICT`。

本轮通过公开工作流定向复现：

- 首次 visual complete：exit `0`
- 完全相同 `command_id` 重放：exit `5`, `CONFLICT`

现有视觉回归只使用 `attempts/unused.png`，见 `tests/test_discussion_and_stages.py:625-671`，因此恰好避开该路径。

**要求修正：** 二选一并保持首次完成与重放契约一致：要么首次完成稳定拒绝 `attempts/**` 之外的所有未声明视觉文件；要么重放把所有首次合法保留、且不属于正式输出的文件识别为 evidence-only。补根目录和嵌套非 `attempts` 证据回归。

### I3 — discussion、brief 和 stage completion 的文件已发布/事件未发布窗口仍无法同命令恢复

设计把事件 append/fsync 规定为逻辑提交点，并要求恢复优先重试同一 `command_id`。`ProjectStore.commit` 会先移动 prepared files，再替换事件日志，见 `ai_manga_workflow/kernel/store.py:663-673`。Task packet preparation已通过读取原 transaction intent 修复这个窗口，但其他 Task 2 文件型命令没有同等恢复入口。

以 discussion 为例，事件发布失败后：

1. 正式 versioned 文件和原 intent 已存在，但该命令没有事件；
2. 重试不进入已有事件分支；
3. `_record_source` 创建新的随机 staging 路径、Artifact ID 和时间，见 `ai_manga_workflow/services/discussions.py:68-88`；
4. `commit` 将新请求与旧 intent 比较并返回 `CONFLICT`。

本轮在 event-log `os.replace` 边界注入失败，结果为：

- 首次调用：`OSError: event publication interruption`
- 同命令重试：`CONFLICT: retry does not match transaction intent`

`create_brief`同样重新分配 staging、artifact IDs 和时间；`complete_stage` 的正式输出已经从 run root 移走，重试甚至会在重新构造原事务前因 required files 缺失而失败。现有 publication-gap 测试只覆盖 `prepare_stage`，见 `tests/test_discussion_and_stages.py:403-457`；投影恢复测试覆盖的是事件已经提交后的另一个窗口，见 `tests/test_discussion_and_stages.py:1275-1371`。

**要求修正：** 为 discussion/decision、brief 和 stage completion 实现与 prepare 相同的 request-bound intent 恢复：验证 command、actor、业务意图、drafts、files、hashes 与目标后，用原事务重入 commit；不得重新生成身份或时间。至少为单文件、双文件和 stage completion 三种形态注入“文件 move 后、event replace 前”故障。

### I4 — `restore_committed_command` 可重建投影，却会在正式文件或 task packet 缺失时仍报告重放成功

`restore_committed_command` 从事件重建 drafts 后进入 `commit`。完整已有命令分支只重建 projections 并删除 intent，除 `project.json` 外不验证事件引用的正式文件，见 `ai_manga_workflow/kernel/store.py:496-518`、`:683-712`。

调用方也未补齐验证：

- discussion/decision 只比较调用者 source 与事件哈希，不检查登记的正式 destination，见 `ai_manga_workflow/services/discussions.py:72-81`；
- brief 只比较两个调用者 source，不检查两个正式 brief 文件，见 `ai_manga_workflow/services/discussions.py:103-128`；
- `prepare_stage` 已提交重放不检查 `task_packet_path` 是否存在、是否仍匹配 `packet_sha256`，见 `ai_manga_workflow/services/stages.py:171-199`；
- approval replay 从事件投影读取登记哈希，不重新检查被审核文件当前字节，见 `ai_manga_workflow/services/approvals.py:180-204`。

本轮定向删除一个已登记 discussion 正式文件后，以完全相同命令重放：命令 exit `0`，正式文件在重放后仍不存在。也就是说恢复会重新生成“看似完成”的 registry，却没有恢复或拒绝不可重建的正式事实，违反本地文件真实性和失败状态不得伪装完成的要求。

**要求修正：** 在调用恢复前验证该命令所有不可重建正式文件/任务包的存在、规范路径和记录哈希。若调用者仍提供相同 source 且该命令的原 intent 能安全证明目标，可原子恢复文件；否则返回稳定的 missing/hash/divergence 错误，不能仅重建 registry 后成功。增加 discussion/brief 正式文件缺失、task packet 缺失/篡改及 approval 审核文件篡改的 replay 回归。

## 其余核对结果

- 新 `input_artifact_ids` / `reviewed_artifact_ids` 置于 dataclass 尾部并带空元组默认值，现有 Task 1 构造保持兼容；旧 hash-only 依赖在全局唯一解析时仍能传播。
- `restore_committed_command` 只从已提交事件重建 draft，并重新经过 `commit` 的 actor/payload/锁检查；正常的事件已提交、投影失败窗口可以恢复。
- source-less repair 的 gate 解析在进入 `SUBMITTED` 前要求恰好一个匹配门禁，且 PASS 复核 gate、scope 与 submitted artifact IDs。
- `attempts/**` only 的视觉重放会重新哈希正式产物，并调用恢复分支。
- 未发现数据库、GUI、真实外部生成/编辑/TTS/发布 API、SDK、凭证、登录、上传、下载或轮询集成；`imagegen_or_manual_import` 仍只是元数据。
- legacy 模块仍按批准计划保留至 Task 5；未初始化 Git。

## 通过前最低条件

1. 让阶段门禁和批准文件复核使用精确 artifact IDs，并保留安全的 legacy fallback。
2. 统一 visual 首次接受的 evidence 范围与原命令重放识别范围。
3. 恢复所有 Task 2 文件型命令的文件已发布/事件未发布窗口。
4. 重放恢复前验证或安全恢复正式文件与 task packet，禁止缺失事实下返回成功。
5. 为四条路径补回归后，重新运行 Task 2 模块与 fresh full suite；全部通过后再进行下一轮 PASS 复审。
