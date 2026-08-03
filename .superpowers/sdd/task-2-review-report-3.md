# Task 2 第三轮复审报告

## 结论

- **规格符合性：MAJOR_FIX。Task 2 不应通过，也不得进入下一任务。**
- **代码与测试质量：MAJOR_FIX。**
- **问题计数：Critical 0，Important 4，Minor 0。**
- 复审依据：未变更的 Task 2 brief、更新后的实现报告（含 “Main-agent systematic-debugging completion”）、基线至当前 Task 2 快照的完整新 diff `task-2-review-3.diff`，以及当前工作区中与该快照 SHA-256 完全一致的 8 个变更文件。
- 测试执行：本轮未重跑测试。实现报告所述 Task 2 `36 passed`、完整套件 `93 passed` 可作为已有回归证据；以下缺陷均由未覆盖的确定性控制流直接成立。

上一轮六个 Major 问题已确认得到实质修复：原完成命令现在绑定输出哈希；包已发布但事件未发布的准备事务可以恢复；替换命令会显式写 `APPROVAL_STALE`；修复验证绑定来源门禁；`PROJECT_GATE` 区分 project/episode 类型；script-review 在写包前校验完整输入。本轮问题均为修复后仍存在或新暴露的独立边界。

## Important 问题

### I1 — 仅按 SHA-256 传播会误伤内容相同但无依赖关系的产物和审批

`dependency_hash_closure` 把来源哈希本身放入闭包；`_invalidate_dependents` 随后把自身 `sha256` 位于闭包中的每个当前产物都标记为 `STALE`，而不是只沿 `input_artifact_hashes` 依赖边传播。见 `ai_manga_workflow/kernel/projections.py:25-41`、`:57-67`。`ARTIFACT_SUPERSEDED` 和 `ARTIFACT_REJECTED` 均调用这条路径，见 `ai_manga_workflow/kernel/projections.py:91-104`。

因此，只要两个相互无关的当前产物恰好具有相同字节和 SHA-256，替换其中一个就会：

1. 把另一个无关产物错误标为 `STALE`；
2. 继续沿另一个产物的真实下游扩散；
3. 把审核另一个产物的无关审批错误标为过期。

新增的显式事件帮助函数也只接收来源哈希，并把所有审核同哈希内容的已批准审批列为受影响对象，见 `ai_manga_workflow/kernel/projections.py:44-54`。所以 brief/stage 替换还会把这些误伤写成不可变的 `APPROVAL_STALE` 事件，而不仅是错误的物化投影。非 PASS 审批路径同样只按哈希选取既有审批，且没有作用域过滤，见 `ai_manga_workflow/services/approvals.py:195-205`；跨 episode/project 的同内容产物也可能互相使审批过期。

现有替换回归只使用内容为 `"unrelated"` 的不同哈希产物，见 `tests/test_discussion_and_stages.py:1050-1067`、`:1087-1110`、`:1157-1169`；它没有覆盖“相同内容、不同 artifact_id、无依赖边”的合法情况。Task 2 要求只让受影响审批过期，整体设计也要求依赖传播精确且不影响无关产物。

**要求修正：** 传播必须保留被替换产物的身份/作用域，并仅从该产物的出边开始计算下游；不能把所有具有同一内容哈希的产物视为同一依赖节点。审批失效计算也必须使用精确受影响产物集合，并增加同哈希无关兄弟产物与审批保持 current/approved 的回归。

### I2 — `source_approval_id=None` 的公开修复任务提交后永远无法 VERIFIED

Task 2 明确暴露 `source_approval_id: str | None`；`create_repair` 也接受 `None` 并正常创建修复任务，见 `ai_manga_workflow/services/approvals.py:69-107`。`submit_repair` 随后允许它进入 `SUBMITTED`，见 `ai_manga_workflow/services/approvals.py:111-132`。

但 PASS 对提交中修复的相关性判断强制要求能解析出 `source_approval`，并要求新审批使用来源审批的同一门禁和作用域，见 `ai_manga_workflow/services/approvals.py:174-194`。来源为 `None` 时该条件永远为假；同时任何未被判为 relevant 的已提交修复都会阻止 PASS。公开 CLI 又没有取消、拒绝或补绑来源审批的生命周期操作。结果是一个合法创建并合法提交的人工修复任务会永久阻塞该作用域。

现有“八个 mutation 重放”测试正好创建并提交了无来源修复，但没有再尝试 PASS，见 `tests/test_discussion_and_stages.py:264-296`。另一测试只能通过直接调用内部 `store.commit` 人工写入 `CANCELLED` 才清除一个无来源修复，见 `tests/test_discussion_and_stages.py:864-894`；这不是公开工作流的可完成路径。

**要求修正：** 明确定义无来源修复的门禁归属并让对应 PASS 可验证它，或在提交前稳定拒绝缺少来源门禁的修复；不得允许公开 API 产生无法退出的 `SUBMITTED` 状态。增加使用公开 CLI 完成 source-less repair 生命周期的回归。

### I3 — 保留的视觉尝试文件会让原完成命令失去幂等重放能力

视觉完成会把 `visual_catalog.json` 和声明的视觉资产移动到正式目录，同时按规格把未引用尝试文件留在运行证据目录，见 `ai_manga_workflow/services/stages.py:361-377`、`:419-452`，测试也明确断言尝试文件仍存在，见 `tests/test_discussion_and_stages.py:623-669`。

原 `command_id` 重放时，代码只有在输出根目录完全没有文件时才从已注册正式产物恢复并验证，见 `ai_manga_workflow/services/stages.py:315-353`。视觉运行因保留尝试文件而使 `actual` 非空，于是不会进入该分支；正式的必需输出已经被移动，不在 `actual` 中，紧接着的必需集合检查便返回 `CONFLICT`，见 `ai_manga_workflow/services/stages.py:354-359`。

也就是说，一个成功的视觉完成命令，只要遵循“保留未引用尝试文件”的规定，立刻以完全相同参数重试就会失败。原命令重放测试只覆盖 writer，其成功依赖输出根目录被移动后恰好为空，见 `tests/test_discussion_and_stages.py:329-355`；视觉尝试证据测试没有重放完成命令。

**要求修正：** 已完成命令重放应把剩余未引用视觉尝试文件识别为非正式运行证据，并从事件/正式产物验证已提交输出；仅当正式输出身份或哈希改变时冲突。增加“带未引用尝试文件的 visual complete 原命令重放”回归。

### I4 — 多数 Task 2 写服务绕过提交后的投影视图恢复分支

设计规定事件追加/fsync 是逻辑提交点，提交点后的缺失物化视图可从事件重建，见 `docs/superpowers/specs/2026-07-22-segment-production-kernel-design.md:596-615`。`ProjectStore.commit` 已为完整同命令重试实现了这一恢复：重放事件、重建 projections、清除 transaction intent，见 `ai_manga_workflow/kernel/store.py:485-518`。

Task 2 服务却在看到已有 `command_id` 时直接返回，并不重新进入 `store.commit`：

- discussion/decision：`ai_manga_workflow/services/discussions.py:70-78`
- brief：`ai_manga_workflow/services/discussions.py:100-124`
- repair create/submit：`ai_manga_workflow/services/approvals.py:70-85`、`:113-123`
- approval：`ai_manga_workflow/services/approvals.py:136-159`
- stage complete：`ai_manga_workflow/services/stages.py:378-418`

如果事件日志已成为事实、但 `_write_projections` 随后失败，初次调用会报错；同命令重试却可能直接报告成功，同时保留过期 registry 和 transaction intent。`complete_stage` 甚至在检查已有命令前依赖旧 registry 查找 run，见 `ai_manga_workflow/services/stages.py:270-278`，所以投影缺失时可能连恢复重试都无法识别。

`prepare_stage` 已专门修正为重进 commit 并有两种故障窗口测试，但“八个 mutation 重放”只验证正常成功后的重复调用和事件计数，见 `tests/test_discussion_and_stages.py:179-296`；它没有对其余写命令注入事件提交后、投影写入前后的失败。

**要求修正：** 所有 Task 2 写服务的合法同命令重试都应通过能够重建投影并清理 intent 的提交恢复路径，且先从事件事实识别重放，不应依赖可能过期的 registry。至少为一条带文件写入的服务、一条仅事件服务和 `stage-complete` 增加提交点后投影失败回归。

## 已确认符合的部分

- 任务包仍只包含本地路径、哈希和输出约束；`imagegen_or_manual_import` 只是元数据。
- 未发现数据库、GUI、真实外部生成/编辑/TTS/发布 API、SDK、凭证、登录、上传或轮询集成。
- 未发现 Task 2 提前删除 legacy 模块，也未初始化 Git。
- 上轮六项 Major 修复均有相应实现和定向回归；本轮没有重新提出已修复问题。

## 通过前最低条件

1. 修复同哈希无依赖产物/审批的误失效，并用 artifact identity 驱动精确传播。
2. 让无来源修复任务无法进入永久阻塞状态，并补公开 CLI 生命周期回归。
3. 让保留尝试证据的视觉完成支持原命令幂等重放。
4. 统一所有 Task 2 写服务在事件已提交、投影未完成时的同命令恢复。
5. 重新运行 Task 2 模块与完整测试套件；只有新回归和全套测试全部通过后，Task 2 才可进入下一轮 PASS 复审。
