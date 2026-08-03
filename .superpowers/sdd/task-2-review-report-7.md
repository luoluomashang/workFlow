# Task 2 第七轮最终复审报告

## 结论

- **规格符合性：PASS。**
- **代码与测试质量：PASS。**
- **问题计数：Critical 0，Important 0，Minor 0。**
- **Task 2 满足最终 PASS 条件。**
- 输入核对：`task-2-review-7.diff` SHA-256 为 `1FB45DF723F9EDE48AA8B76745BB2A2497EEB299F45CF4D62C1E63050FA2D417`，与给定值一致。
- 快照核对：冻结快照中 10 个 Task 2 相关文件与当前工作区逐文件 SHA-256 一致。
- 测试证据：实施报告已有 fresh full suite `112 passed`、Task 2 `55 passed`、focused `11 passed` 及 lint/compile 通过。本轮独立复跑新增 visual publication-gap 用例和 missing/glob/escape 参数化用例，结果为 `4 passed in 5.47s`。

## 第六轮 I1 修复核验

### 首次完成与 pending recovery 使用同一 catalog 路径合同

新 `_visual_asset_relatives` 是两条路径共用的唯一 catalog 路径解析入口，见 `ai_manga_workflow/services/stages.py:290-311`：

1. 解析 `assets` 数组并要求每个 path 为字符串；
2. 将 root 自身 `resolve()`；
3. 对 `root / relative` 执行 `resolve()`；
4. 要求解析结果仍在 root 内；
5. 用 `relative_to(root).as_posix()` 生成 canonical relative key。

首次 visual completion 通过 `_visual_assets` 调用该 helper，再额外要求每个 canonical 路径对应真实文件，见 `:313-321`、`:703-731`。pending recovery 读取暂存或已发布的正式 catalog 后，直接用同一 helper 重建 `expected_relatives`，见 `:375-423`。因此 `assets/../reference.png` 在两条路径都稳定归一为 `reference.png`，不再产生冻结 `output_file_hashes` 与恢复集合的假冲突。

恢复路径没有错误地要求 run-root 源文件仍存在；helper 只重建 canonical 相对集合，随后每个输出按“源文件仍在 run root，否则正式 destination”选择事实文件，并核对记录哈希、大小、artifact payload 与 file mapping，见 `:427-496`。这与“文件已发布、事件未发布”的恢复窗口一致。

### missing、glob、escape 语义未放宽

- missing path：helper 生成 canonical relative 后，首次 `_visual_assets` 的 `is_file()` 检查仍返回 `ARTIFACT_MISSING`。
- glob-like path：仍作为字面路径处理，不做 glob 展开；不存在时返回 `ARTIFACT_MISSING`。
- escape path：`resolve()` 后不在 root 内时立即返回 `ARTIFACT_MISSING`。
- 非字符串和无效 JSON 的既有输入错误语义保持不变。

本轮独立复跑 `test_visual_catalog_rejects_missing_glob_and_escape_paths` 的三个参数和新增 publication-gap 用例，四项全部通过。

### 新增 publication-gap 回归满足完整幂等断言

`test_visual_completion_recovers_canonicalized_catalog_path_after_publication_gap` 见 `tests/test_discussion_and_stages.py:1635-1711`，明确覆盖：

- catalog 声明 `assets/../reference.png`，实际文件为 canonical `reference.png`；
- 在正式文件发布后、事件日志发布前注入中断；
- 相同 run、result root、command ID、actor 重试成功；
- 恢复后该命令恰有 4 个事件、2 个产物；
- transaction intent 被清除；
- 再次重放返回相同 artifact 映射；
- 事件数保持 4，按 `producer_run_id` 查询仍只有 2 个产物。

该测试同时证明恢复成功、事件不重复、artifact 不重复和 intent 清理，完整满足第六轮通过条件。

## 第五轮 intent 完整绑定回归核验

- 相对第六轮冻结快照，只有 `services/stages.py` 的共享 visual helper/调用点和对应测试发生变化；`kernel/store.py`、`services/discussions.py` 及其他 Task 2 实现文件未变化。
- `recover_pending_transaction` 仍要求调用服务提供独立重建的 drafts、files 与 expected hashes，再由 `commit` 与冻结 intent 做完整相等比较。
- discussion/decision、brief 的 actor、draft 顺序/总数/完整 payload、file source/destination/hash 与空 expected hashes 绑定保持不变。
- completion 的 locked inputs、输出集合、artifact 类型/版本/scope/`producer_run_id`、正式目标、completed run、phase、file mapping 和精确 expected hashes 绑定保持不变；本轮只统一 catalog relative key 的确定性构造。
- 第五轮新增的额外 draft、变化 file/hash、缺失 expected hashes、artifact/phase/file 映射变化负向回归全部保留。

## 其余最终核对

- `tests/test_kernel.py` 与第六轮快照完全一致；并发测试仍只修复当前暂存文件名识别，15 秒等待、屏障顺序和最终结果断言未放宽。
- 未发现真实外部生成、编辑、TTS、发布 API，外部 SDK、凭证、登录、上传、下载、轮询、数据库或 GUI 集成；实现保持本地文件 CLI 边界。
- 正式 artifact 仍来自受限本地 staging，事件日志仍是提交事实来源。
- legacy 内容继续按已批准的后续任务安排保留；未初始化 Git。

## 最终判定

第六轮唯一 Important 已修复并有正向 publication-gap 回归；第五轮完整 intent 绑定未回退；现有规格、实现和测试证据之间未发现 Critical、Important 或 Minor 差异。Task 2 可以通过并进入下一项计划工作。
