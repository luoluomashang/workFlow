# 提示词优先预演模式

## 决策

在既有八门禁合同不变的前提下，新增分段级专业阶段
`seedance_prompt_preflight`。阶段只在 `SEGMENT_GATE` 与 `VISUAL_GATE` 均已通过后
开放，用于在正式分镜前验证动作、运镜与视听提示词方向。

## 输入与输出

- 必需输入：当前 `SEGMENT_PLAN`、分段绑定的当前角色 `VISUAL_ASSET`。
- 输出文件：`prompt_source.json`、`Seedance提示词.txt`。
- 登记类型：`SEEDANCE_PROMPT_PREFLIGHT_SOURCE`、
  `SEEDANCE_PROMPT_PREFLIGHT`。
- 草稿使用由分段 `story_beats` 与 `rhythm_plan` 确定性生成的
  `preflight-beat-NNN` 和 `preflight-beat-NNN-info-NN` 绑定。

## 合同边界

- 预演 artifact 永远不是 `STORYBOARD_GATE` 证据。
- 预演 artifact 永远不进入 Seedance 操作任务包。
- 后续 `storyboard` 与正式 `seedance_prompt` 任务包可读取当前预演草稿。
- 正式 `seedance_prompt` 仍必须绑定当前 `STORYBOARD`、`STORYBOARD_GRID`、全部
  `STORYBOARD_PANEL`、`SEGMENT_PLAN` 与角色图，并接受独立 `seedance_review`。
- 完成预演不推进门禁，分段仍处于 `STORYBOARD_DRAFT`。

## 版本与兼容

专业 Skill 快照版本升至 `1.1.0`。这是只增不改的本地阶段；不为旧项目或旧产物
创建迁移与兼容层。
