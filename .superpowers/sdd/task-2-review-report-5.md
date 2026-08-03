# Task 2 第五轮复审报告

## 结论

- **规格符合性：MAJOR_FIX。Task 2 仍不应通过。**
- **代码与测试质量：MAJOR_FIX。**
- **问题计数：Critical 0，Important 1，Minor 0。**
- 复审依据：Task 2 brief、完整设计、实施计划 Task 2、`task-2-review-5.diff`、fresh snapshot、实施报告及第四轮复审报告。
- 快照核对：fresh snapshot 涉及的 10 个变更文件与当前工作区逐文件 SHA-256 一致。
- 独立测试：`python -m pytest -q tests/test_discussion_and_stages.py` 为 `47 passed`；`python -m pytest -q` 为 `104 passed`。

第四轮的四项 Important 修复均已确认：

- 阶段门禁及准备前字节复核优先使用精确 `reviewed_artifact_ids`；旧 hash-only 审批只在同 scope 唯一解析时回退，见 `ai_manga_workflow/services/stages.py:37-66`。同哈希无关产物测试现已继续损坏未审核兄弟并成功准备 writer 阶段。
- visual 首次完成与 evidence-only 重放都只允许 `attempts/**` 下的未声明文件；根目录和其他子目录的未声明文件稳定拒绝，见 `ai_manga_workflow/services/stages.py:525-535` 及对应回归。
- discussion/decision、brief 和 stage completion 已能在文件发布、事件发布前中断后，用原 `command_id` 找到 transaction intent 并恢复正常未变更事务。
- 已提交命令重放前，`restore_committed_command` 会校验命令登记的正式 artifact 文件和 task packet；approval 重放也会重新哈希被审核文件，见 `ai_manga_workflow/kernel/store.py:741-794` 和 `ai_manga_workflow/services/approvals.py:183-211`。

## Important 问题

### I1 — pending transaction 恢复仍未完整绑定原操作的 drafts、files 和 expected hashes

设计要求提交时重新检查 locked inputs，并要求中断恢复优先重试同一 `command_id`、验证暂存区，见设计 `:596-621`、`:648-668`。实现现在把 intent 自身重新反序列化为 drafts、files 和 `expected_hashes`，再以这些值调用 `commit`，见 `ai_manga_workflow/kernel/store.py:399-454`。由于调用方没有把完整 intent 与当前业务操作独立比较，`commit` 在该路径比较的是 intent 与由同一 intent 重建出的请求，只能证明记录内部自洽，不能证明它仍是原操作。

具体表现有两类，属于同一根因：

1. discussion/decision 恢复只从所有 drafts 中选出唯一 `ARTIFACT_REGISTERED` 并核对其核心 artifact 字段；它没有要求 drafts 总数为 1，也没有逐项绑定 file destination/hash 或要求 `expected_hashes` 为空，见 `ai_manga_workflow/services/discussions.py:82-103`。brief 恢复同样只要求能筛出两个登记 artifact，见 `ai_manga_workflow/services/discussions.py:152-193`。因此 intent 中存在额外 draft 时，相同 discussion/brief 重试仍会一并提交该额外事件。
2. completion 恢复会核对 completed run、packet 和已发布输出文件，但没有要求完整 draft/file 集合与该 run 的合同一致，也没有比较 `pending["expected_hashes"]` 与 `run["locked_input_hashes"]`，见 `ai_manga_workflow/services/stages.py:308-390`。随后 `recover_pending_transaction` 直接采用 intent 内的 `expected_hashes`。若该集合在中断后不完整，重试就不会重新检查全部锁定输入。

本轮在临时项目中做了两组只读审查用故障注入：

- discussion 在“文件已发布、事件未发布”中断后，给 intent 增加一个 `EPISODE_PHASE_SET` draft；原 discussion 重试成功，并同时提交了 `ARTIFACT_REGISTERED` 和额外 phase 事件。
- writer completion 在同一中断窗口后，先修改已锁定 brief，再把 intent 的两个 `expected_hashes` 清空；原 completion 重试仍成功并提交 4 个事件。

现有 publication-gap 回归只覆盖未修改 intent 的正常恢复，见 `tests/test_discussion_and_stages.py:1468-1532`，所以 `47 passed` 与 `104 passed` 未覆盖上述一致性边界。

**要求修正：** 各服务必须用当前调用参数和已提交前的稳定业务事实，完整重建并比较预期 intent，至少逐项绑定 command、actor、draft 顺序和总数、每个 event 的完整 payload、file source/destination/hash，以及精确 `expected_hashes`。completion 必须要求 intent 的 `expected_hashes` 等于该 run 的 `locked_input_hashes`，并验证全部产物的类型、scope、`producer_run_id`、正式目标和输出哈希映射。不得仅把待恢复 intent 自身重新交给 `commit`。增加额外 draft/file、缺失或改变 expected hash、completion artifact/phase/file 映射不一致的负向回归。

## 其余核对结果

- 精确 artifact ID 的 gate 语义已贯穿 `_gate_passed` 和准备前正式文件复核；legacy fallback 只接受唯一 scope 内解析。
- visual `attempts/**` 规则在首次完成和重放路径一致，新增根目录及嵌套非 `attempts` 测试覆盖拒绝行为。
- 正常、未改变 intent 的 discussion、brief、completion publication-gap 恢复均有单独回归并通过。
- 已提交 discussion/brief 正式文件缺失、task packet 篡改、completion 正式输出缺失及 approval 审核字节变化的重放均会拒绝。
- `tests/test_kernel.py` 的 fresh diff 只把同一个并发测试的五处等待从字面量 `5` 秒改为 `race_timeout_seconds = 15`；最终结果断言和并发顺序断言未删除、放宽或改写。
- 未发现数据库、GUI、真实外部生成/编辑/TTS/发布 API、外部 SDK、凭证、登录、上传、下载或轮询集成；实现仍保持本地文件 CLI 边界。
- legacy 内容继续按已批准的后续任务安排保留；仓库仍未初始化 Git。

## 通过前最低条件

1. 让 discussion/decision、brief 和 completion 的 pending recovery 完整绑定原操作的 drafts、files 与 expected hashes。
2. 为 intent 中额外/缺失/变化字段补负向 publication-gap 回归。
3. 重新运行 Task 2 模块和 fresh full suite，全部通过后再进行 PASS 复审。
