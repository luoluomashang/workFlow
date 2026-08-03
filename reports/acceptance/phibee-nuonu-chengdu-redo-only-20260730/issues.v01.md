# 成都项目功能重做部分重跑问题记录

- 项目：`acceptance_runs/phibee-nuonu-chengdu`
- 日期：2026-07-30
- 执行范围：仅重做后的分镜宫格、Seedance 提示词、提示词审查、`STORYBOARD_GATE` 新证据绑定和三类内容精简任务包
- 明确未执行：brief、剧本、视觉设计、分段、原始分镜生成、视频导入、粗剪、剪映交接和最终交付
- 外部调用：无
- superpowers：未调用

## 结论

本次重跑在第一个新版专业阶段之前被旧项目与新版事件契约不兼容阻塞，未生成或登记任何新版产物。失败探测前后 `events/workflow.jsonl` 均为 362 条，最后一个事件未变化。

仓库规则明确规定不为旧项目建立迁移或兼容层，因此没有通过手改 registry、复制旧文件、伪造宫格、伪造专业审查或伪造人工门禁来绕过阻塞。

## 遇到的问题

### 1. 新版提示词阶段缺少分镜宫格

命令：

```powershell
python -m ai_manga_workflow.cli stage-prepare `
  --project E:\codex\workFlow\acceptance_runs\phibee-nuonu-chengdu `
  --stage seedance_prompt `
  --scope segment `
  --scope-id ep001-s01 `
  --command-id redo-probe-prompt-s01-20260730 `
  --actor codex `
  --json
```

结果：

```json
{
  "ok": false,
  "error_code": "ARTIFACT_MISSING",
  "message": "required stage inputs are missing",
  "context": {
    "missing_artifact_types": [
      "STORYBOARD_GRID"
    ]
  }
}
```

影响：无法准备 `seedance_prompt` 任务包，后续真实提示词子代理、提示词审查、`STORYBOARD_GATE` 和精简任务包均不能启动。

### 2. 不能用初次分镜入口补建宫格

命令：

```powershell
python -m ai_manga_workflow.cli stage-prepare `
  --project E:\codex\workFlow\acceptance_runs\phibee-nuonu-chengdu `
  --stage storyboard `
  --scope segment `
  --scope-id ep001-s01 `
  --command-id redo-probe-storyboard-s01-20260730 `
  --actor codex `
  --json
```

结果：

```json
{
  "ok": false,
  "error_code": "REDRAW_REQUIRED",
  "message": "a current storyboard exists; prepare a storyboard redraw instead"
}
```

影响：旧分镜被识别为已存在，初次分镜完成时自动生成新版 `STORYBOARD_GRID` 的路径不可用。

### 3. 不能用新版重绘入口补建宫格

命令：

```powershell
python -m ai_manga_workflow.cli storyboard-redraw-prepare `
  --project E:\codex\workFlow\acceptance_runs\phibee-nuonu-chengdu `
  --segment-id ep001-s01 `
  --mode full `
  --reason "重做功能验收：生成新版分镜宫格" `
  --command-id redo-probe-redraw-s01-20260730 `
  --actor codex `
  --json
```

结果：

```json
{
  "ok": false,
  "error_code": "ARTIFACT_MISSING",
  "message": "exactly one current storyboard grid is required"
}
```

影响：形成闭环阻塞——初次入口因已有分镜拒绝，重绘入口又因没有新版宫格拒绝。

### 4. 事件重建不能消除旧事件与新版投影的不一致

`rebuild-status` 成功从 362 条事件重建五个 registry，事件数和最后一个事件均未变化；随后 `validate` 仍失败，共 65 个错误、0 个警告：

- 5 个 `REDRAW_COUNTER_INVALID`：五个旧分段没有与新版重绘计数一致的 reservation 事件。
- 5 个 `SEEDANCE_TASK_INVALID`：旧六文件 Seedance 任务不符合新版三类内容包契约。
- 5 个 `ARTIFACT_HASH_MISMATCH`：旧任务包不符合新版内部 manifest 校验。
- 50 个 `ARTIFACT_ORPHAN`：五个分段的两个旧包版本各含五个新版不再接受的成员文件。

旧文件包括：

- `continuity.md`
- `operator_guide.md`
- `prompt.md`
- `references.csv`
- `segment.json`

## 已验证的安全性

- 失败探测没有追加事件。
- 未调用任何外部生成、编辑、TTS、发布 API、浏览器或 GUI。
- 未调用 superpowers。
- 未修改旧正式产物或手工推进状态。
- 未派发专业子代理，因为新版专业阶段尚未成功生成受限 task packet。

## 需要的后续决策

在保持“只跑重做部分”的前提下，当前公开 CLI 没有可执行路径。可选方向只有：

1. 批准单独设计并实现一次性的事件化迁移/宫格回填命令，然后从 `seedance_prompt` 继续；这会改变当前“不为旧项目创建迁移/兼容层”的项目规则。
2. 新建验收项目并从新版初次分镜完成开始跑；但旧项目的上游正式产物不能直接作为新项目当前事件证据，实际执行范围将超过“只跑重做部分”。
3. 接受本次结果为兼容性缺陷复现，仅保留问题记录，不推进产物。
