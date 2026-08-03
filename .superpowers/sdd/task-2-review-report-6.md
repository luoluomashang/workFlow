# Task 2 第六轮最终复审报告

## 结论

- **规格符合性：MAJOR_FIX。Task 2 仍不满足最终 PASS 条件。**
- **代码与测试质量：MAJOR_FIX。**
- **问题计数：Critical 0，Important 1，Minor 0。**
- 输入核对：`task-2-review-6.diff` SHA-256 为 `35A1B21018EE832004309AD94BC25E2064CFB9BBBEF7E61FB64F012A1F0CAE43`，与给定值一致。
- 快照核对：冻结快照中 10 个 Task 2 相关文件与当前工作区逐文件 SHA-256 一致。
- 测试说明：实施报告的 fresh full suite `111 passed`、focused `7 passed`、并发隔离连续 5 次通过及 lint/compile 通过作为已有证据。本轮没有重复完整测试；因代码审查发现具体可疑点，另在临时项目执行了一个定向 publication-gap 探针并稳定复现下述问题。

第五轮 Important 的主体修复已经确认：

- `ProjectStore.recover_pending_transaction` 不再从 intent 自身构造请求，而是要求服务传入独立重建的 drafts、files 与 `expected_hashes`，再由 `commit` 对冻结 intent 做完整相等比较，见 `ai_manga_workflow/kernel/store.py:399-435`、`:625-687`。
- discussion/decision 恢复重建单一完整 artifact draft、单一 file spec 和空 expected hashes；额外 draft、变化 file/hash 会拒绝，见 `ai_manga_workflow/services/discussions.py:140-216`。
- brief 恢复从当前未提交 snapshot 重建 supersede、approval stale、两个 registration 的顺序和完整 payload，并重建两个 file spec 与空 expected hashes，见 `ai_manga_workflow/services/discussions.py:264-422`。
- completion 对 canonical 输出路径已绑定 actor、完整 draft 顺序、locked inputs、packet、输出集合、artifact 类型/版本/scope/`producer_run_id`、正式目标、completed run、phase、file 映射和精确 expected hashes，见 `ai_manga_workflow/services/stages.py:308-594`。
- 新增负向回归覆盖 discussion 额外 draft、discussion file hash 变化、brief 额外 draft、completion 缺失 expected hashes，以及 artifact/phase/file 映射变化，见 `tests/test_discussion_and_stages.py:1500-1696`。

## Important 问题

### I1 — visual completion 恢复与首次完成使用不同的 catalog 路径规范化规则

首次 visual completion 通过 `_visual_assets` 将 catalog 中的资产路径与 run root 拼接并 `resolve()`，只要解析结果仍位于 run root 且文件存在就接受；返回的也是解析后的实际路径，见 `ai_manga_workflow/services/stages.py:290-305`。随后正式输出集合使用 `path.relative_to(supplied_root).as_posix()`，因此会把仍在根内的 `assets/../reference.png` 规范化为 `reference.png`，见 `:700-730`。

pending completion 恢复却读取同一个 catalog 后，直接执行 `Path(relative).as_posix()` 加入 `expected_relatives`，没有采用首次完成的 `resolve() → relative_to(root)` 规则，见 `ai_manga_workflow/services/stages.py:375-420`。`Path.as_posix()` 不消除 `..`，于是恢复期望集合包含 `assets/../reference.png`，而冻结 completed run 的 `output_file_hashes` 键是 `reference.png`，正常事务被误报为 `pending transaction has a changed completion output set`。

本轮定向探针使用公开 Task 2 工作流：

1. 准备合法 visual run；
2. 在 run root 写入 `reference.png`，catalog 声明 `assets/../reference.png`；
3. 在“正式文件已发布、事件日志尚未发布”的 `os.replace` 边界注入一次中断；
4. 以相同 run、result root、command ID 和 actor 重试。

首次调用已通过所有范围、catalog、输出和 hash 校验，并准确中断在事件发布点；同命令重试返回：

```text
CONFLICT: pending transaction has a changed completion output set
```

transaction intent 仍残留，事件数为 0。该 catalog 路径没有逃离 run root，且初次完成明确接受，因此恢复不能把它解释为不同输出。这违反设计中“同一 `command_id` 重试不得重复创建事件或版本”以及失败后优先重试同命令恢复的要求，见设计 `:596-621`、`:648-668`。

现有新增 7 个 focused 用例都是 intent 变化后的负向拒绝，正常 completion publication-gap 仅覆盖 writer，见 `tests/test_discussion_and_stages.py:1615-1632`；visual 测试覆盖嵌套 canonical 路径和已提交重放，但没有覆盖 visual publication-gap。因此 full suite `111 passed` 未触达首次/恢复规范化不一致。

**要求修正：** 二选一并保持首次完成与恢复契约完全一致：

1. 恢复时复用与 `_visual_assets` 相同的解析方式，将 catalog 路径 `resolve()` 后验证仍在 expected root，再以 `relative_to(expected_root).as_posix()` 形成输出键；或
2. 首次完成稳定拒绝所有非 canonical catalog 路径，并补明确错误。

增加 visual publication-gap 正向回归，至少包含一个会在根内规范化的路径；断言相同 command 恢复成功、事件与 artifact 不重复、intent 被清除。若选择拒绝非 canonical 路径，还应断言首次调用在移动正式文件前稳定失败。

## 其余核对结果

- discussion/decision、brief 的正常 publication-gap 恢复和新增负向 intent 变化拒绝均与第五轮要求一致。
- writer completion 的正常 publication-gap 恢复、expected hashes、artifact、phase 和 file 映射负向回归与实现一致。
- completion 的 draft 总数及顺序虽由筛选构造辅助数据，但最终通过 `commit` 的完整 intent 相等比较拒绝额外、缺失或重排 draft。
- `tests/test_kernel.py` 相对第五轮只修改并发测试暂存文件识别条件：由不符合当前四段文件名的 `len(path.stem.split("-")) == 3` 改为 staging 父目录、`project-init-` 前缀和 `.json` 后缀；15 秒等待、屏障顺序以及最终 `["CONFLICT", "ok"]` 和 manifest/event 相等断言均未放宽。
- `cli.py` 与 `approvals.py` 的额外变化仅为移除未使用的异常变量、import 和无效局部变量，未改变业务语义。
- 未发现真实外部生成、编辑、TTS、发布 API，外部 SDK、凭证、登录、上传、下载、轮询、数据库或 GUI 集成；实现保持本地文件 CLI 边界。
- legacy 内容继续按批准的后续任务安排保留；未初始化 Git。

## 最终 PASS 前最低条件

1. 统一 visual catalog 路径在首次完成与 pending recovery 中的规范化/拒绝规则。
2. 补 visual publication-gap 正向回归并确认同命令恢复清除 intent、不重复事件和 artifact。
3. 重新运行 focused、Task 2 模块及 fresh full suite，通过后再做最终 PASS 复审。
