# 成都新版验收项目问题记录

- 新项目：`acceptance_runs/phibee-nuonu-chengdu-v2`
- 旧素材项目：`acceptance_runs/phibee-nuonu-chengdu`
- 日期：2026-07-30
- superpowers：未调用

## ISSUE-001：BRIEF_DRAFT 阶段无法导入视觉参考

新项目创建并复用旧 `episode_brief.v01.md/json` 后，项目处于
`BRIEF_DRAFT`。此时分别尝试导入以下旧项目正式参考素材：

- `phibee.v01.jpeg`，角色参考
- `nuonu.v02.jpeg`，角色参考
- `live-action-composite.v03.mp4`，风格参考

三个公开 CLI 调用均返回：

```json
{
  "ok": false,
  "error_code": "GATE_NOT_PASSED",
  "message": "visual references can only be imported before VISUAL_GATE",
  "context": {
    "current_phase": "BRIEF_DRAFT",
    "episode_id": "ep001"
  }
}
```

问题表现为错误消息与阶段判断不一致：`BRIEF_DRAFT` 明显早于
`VISUAL_GATE`，但导入仍被拒绝。

影响：

- 旧参考素材没有丢失，仍保留在旧项目。
- 新项目尚未登记任何 `VISUAL_REFERENCE`。
- 三次失败没有追加事件。
- 失败后 `validate` 仍为 PASS（0 errors，0 warnings）。

临时处理：先执行并取得 `PROJECT_GATE`、剧本阶段和 `SCRIPT_GATE` 的新项目
显式批准，再在视觉阶段重试导入；不手改 registry，不直接复制到正式目录。

### 后续复测

在 `PROJECT_GATE PASS` 且编剧阶段完成、项目进入 `SCRIPT_REVIEW` 后，三份
参考素材均通过相同公开 CLI 成功导入，文件 SHA-256 与旧项目完全一致。

因此此问题当前归类为阶段守卫可用性/错误信息问题：命令实际不允许
`BRIEF_DRAFT` 或 `SCRIPT_DRAFT`，但错误消息只说“在 VISUAL_GATE 前”，没有
指出最早允许阶段为 `SCRIPT_REVIEW`。未采用代码绕过。

## ISSUE-002：视觉任务包契约未提示角色 reference_name 必填

视觉子代理按 task packet 中列出的 catalog 字段完成 7 份旧资产逐字节复用，
主代理复核所有 PNG 的源/输出 SHA-256 一致。首次运行 `stage-complete` 时返回：

```json
{
  "ok": false,
  "error_code": "INVALID_INPUT",
  "message": "character visual assets require a non-empty reference_name"
}
```

影响：

- 失败发生在提交前，没有正式登记视觉 catalog 或 7 份输出 PNG。
- task packet 的字段要求未明确列出 `character_sheet` 专属的
  `reference_name` 必填约束。
- 已把唯一一次修复限制为：仅给两个角色条目分别补充“菲比啾比”和“糯糯”，
  不改动任何 PNG 或其他 catalog 内容。

### 修复复测

补充两个 `reference_name` 后，第二次 `stage-complete` 成功。7 份正式
`VISUAL_ASSET` 的 SHA-256 仍与旧项目资产逐项一致，`VISUAL_CATALOG` 已登记；
随后项目 `validate` 为 PASS（0 errors，0 warnings）。

## ISSUE-003：Seedance 提示词任务包缺少必需参考文档和输出 schema

为 `ep001-s01` 执行 `stage-prepare --stage seedance_prompt` 后，生成的
task packet 只包含分段计划、两张角色图、三张面板、storyboard JSON 和 grid。

缺少：

- `docs/references/seedance_official_reference.md`
- `docs/references/即梦视频模型创作手册整合 (1).md`
- `docs/references/丧尸清道夫作者分享提示词.docx`
- `prompt_source.json` 的字段、枚举、时间范围和对白 beat schema

这与 `agent.md` 中“Seedance 任务必须参考三份文档”的规则不一致，也使真实
子代理仅凭 task packet 无法知道 `stage-complete` 的严格结构化校验契约。

临时处理：

- 不允许子代理越权读取未列入 `allowed_input_paths` 的项目文件。
- 主代理在派发消息中只补充当前公开阶段校验所要求的数据结构，不提供或伪造
  三份参考文档的内容。
- 继续把这一点作为任务包契约缺陷记录。

## ISSUE-004：首次提示词源使用了未校验字段名并出现材质漂移

`ep001-s01` 的提示词子代理首次输出后，`stage-complete` 返回：

```json
{
  "ok": false,
  "error_code": "INVALID_INPUT",
  "message": "character requires name, visual_asset_id and persistent_rule",
  "context": {
    "path": "characters[0]"
  }
}
```

检查发现：

- 子代理使用了 `artifact_id`，实际校验字段名为 `visual_asset_id`。
- `persistent_rule` 把批准的 Q 版 2D 平面角色误写为“毛绒材质”，存在风格漂移。

影响：失败发生在提交前，未登记提示词产物。唯一一次修复限制为字段改名、纠正
材质描述，并从修订后的 JSON 重新确定性编译文本；不改变镜头节拍。

### 主代理确定性收口

子代理修复字段后仍未使用仓库编译器的精确文本格式，第二次提交返回
`ARTIFACT_HASH_MISMATCH`。按“一次修复仍失败则交回主代理”的规则停止继续
派发。主代理只调用 `compile_seedance_prompt` 计算期望文本并做逐字节机械同步，
未改动 `prompt_source.json` 的专业镜头内容。同步后期望/实际 SHA-256 均为：

`e1aefb225b9a0a3159d634d3a5f8661f8c5b5059d7adcff40c9caf5f4e89e281`

随后 `stage-complete` 成功，提示词源和编译文本均已正式登记。

## ISSUE-005：单格重绘 task packet 未提供 panel_update schema

`ep001-s04` 专业审查发现第 2 格把糯糯的介入动作提前，结论为
`REVISE`。工作流正确预留了第一次单格自动重绘：

- `panel_id`: `ep001-s04-p02`
- `panel_auto_redraws_used`: 1
- `full_auto_redraws_used`: 0

重绘代理只输出了目标 PNG 和 `panel_update.json`，但首次
`stage-complete` 返回：

```json
{
  "ok": false,
  "error_code": "INVALID_STORYBOARD_SEQUENCE",
  "message": "panel_update.json must bind exactly one panel to the prepared segment"
}
```

task packet 只列出文件名，没有说明清单必须采用顶层
`{"segment_id": "...", "panel": {...}}`，也没有列出完整 `PANEL_FIELDS`，因此
代理产出了扁平清单并改写了必须保持不变的 `story_beat`。

唯一一次修复限制为：

- 不改重绘 PNG。
- 只把 JSON 重构为精确顶层 schema。
- 从锁定 storyboard 原样复制 `panel_id`、`sequence_index`、`story_beat` 和
  `visual_asset_hashes`。
- 仅更新与新图相关的构图、位置、动作、表情、镜头和连续性描述。

此外，首次重绘提交失败后主代理误准备了一次基于旧 s04 分镜的
`storyboard_review` task packet（run `run-91ce49da46bd52be8e2191739c48b4eb`）。
该 run 没有专业输出、没有完成事件，后续不会用于门禁证据。

### 修复复测与回归

清单按实际 schema 修正后，第一次单格重绘提交成功，工作流创建了新版
`STORYBOARD`、`STORYBOARD_GRID` 和 `STORYBOARD_PANEL`，并自动让被替换的
旧产物失效；未修改的第 1、3 格保持复用。

新版专业复审确认原缺陷已修复：糯糯在第 2 格保持后方观察，介入只发生在
第 3 格。但复审同时发现新图弱化了另一条锁定动作要求：菲比啾比的双手没有
明确接触竹签，与“**双手拖住竹签**”不一致。工作流因此预留同一格的第二次、
也是最后一次自动重绘，只允许补回菲比啾比的双手握持动作，并要求糯糯继续
不介入。该回归说明局部修复必须同时复核同格内全部锁定动作，而不能只验证
上一轮缺陷是否消失。

第二次单格重绘提交成功并生成 s04 分镜/宫格 v03。最终专业复审同时确认两条
锁定动作，结论为 `PASS`；该格的两次自动重绘额度已全部使用。

## ISSUE-006：派发提示词任务时给出了错误的编译器导入路径

为避免 ISSUE-004 再现，主代理要求提示词子代理直接调用仓库的确定性编译器，
但首次派发消息误写为：

`ai_manga_workflow.domain.seedance_prompt.compile_seedance_prompt`

实际公开函数位于：

`ai_manga_workflow.services.seedance_prompts.compile_seedance_prompt`

发现子代理只写出 `prompt_source.json`、未继续生成文本后，主代理检索本地代码
并及时纠正导入路径。未手工仿写文本，未提交任何不完整提示词产物。

## ISSUE-007：Seedance 审查派发未明确 allowed_input_paths 的相对根

`seedance_review` task packet 中的 `allowed_input_paths` 均为相对路径，但
派发 s05 审查时主代理只要求“读取 allowed_input_paths”，没有像提示词任务那样
明确它们相对新版验收项目根解析。审查子代理按仓库根解析后找不到全部输入，
因此正确停止，没有扫描替代目录，也没有伪造审查结论。

主代理随后明确相对根为：

`acceptance_runs/phibee-nuonu-chengdu-v2`

此问题没有产生错误产物或事件提交，但表明 task packet 本身若能携带绝对
`project_root`（或明确的路径解析说明），可减少跨代理派发歧义。

## 本轮重做收口结果

用户批准五段 `STORYBOARD_GATE` 后，系统为 s01—s05 分别登记了绑定当前
`STORYBOARD`、`STORYBOARD_GRID`、`STORYBOARD_REVIEW`、
`SEEDANCE_PROMPT`、`SEEDANCE_PROMPT_REVIEW` 和两张角色图的批准事件。

五份 `seedance-pack-build` 均一次成功。每份操作包严格只有：

- `Seedance提示词.txt`
- `多宫格分镜.png`
- `角色图/菲比啾比.png`
- `角色图/糯糯.png`

逐文件 SHA-256 均与批准所绑定的源产物一致；未出现 `@图片N`、SRT、报告、
预检文件或生成媒体。事件链共 202 条，其中 9 条批准事件、5 条
`VIDEO_TASK_PRECHECKED`；项目内 SRT 数量为 0。

从事件链执行 `rebuild-status` 后，五份 registry 文件的 SHA-256 与重建前
完全一致。最终 `validate` 为 PASS（0 errors，0 warnings），下一步明确为人工
导入每段真实 Seedance 视频。本轮未调用 superpowers，也未修改旧验收项目。

## ISSUE-008：成品提示词把结构化 beats 直接序列化，内容主次混乱

用户检查首次整合包后指出提示词内容混乱。对照
`丧尸清道夫作者分享提示词.docx` 与 s01 v01 后确认：问题不是篇幅过长，
而是编译器把每个 event/action/dialogue beat 作为同等权重片段，用分号直接
串接在一行，并反复输出“角色：动作”和固定对白模板。

s01 v01 约 1267 个字符，参考提示词约 1620 个字符；但前者有 23 个分号，
后者只有 3 个，说明主要问题是碎片密度和层级，而不是字数。

根因位于 `compile_seedance_prompt`：旧实现将构图与镜头合并在同一行，并以
`'；'.join(...)` 直接拼接全部 beat。二次重做将输出改为：

- `景别与构图`
- `运镜手法`
- `画面内容`
- `声音`

视觉 beat 被整理为自然完整句；对白独立到声音行；角色设定只保留全段恒定
身份、造型、材质、尺度和性格。单元测试同步更新，提示词/分镜相关 102 项
回归测试全部通过。

### 二次重做中的 schema 复发

五段内容子代理首次仍把角色绑定字段写成 `artifact_id`，复现 ISSUE-004 的
schema 错误；校验器在正式提交前拦截，没有登记错误产物。主代理只把十处字段
机械改名为 `visual_asset_id`，未修改专业镜头内容；确定性编译文本逐字节不变，
随后五段 v02 提示词均成功登记。该复发说明 `seedance_prompt` task packet 仍应
内置机器可读的完整输出 schema，而不能依赖派发文字提醒。

### v02 审查与 v03 收口

独立审查确认 v02 的镜头内容已经清楚，但发现混合视觉风格的范围表达不明确：
“Q版2D原画、平面材质”看起来作用于全画面，容易把批准的摄影级成都实景也
卡通化。五段审查均登记为 `NEEDS_PROMPT_REVISION`。

首次审查输出还出现两个契约问题：使用了不受支持的 `REVISE` 状态，并把修复
对象写成分镜格。主代理指出当前分镜格的“Q版角色＋摄影级实景”是正确批准
风格后，审查代理将状态改为 `NEEDS_PROMPT_REVISION`，并明确只修提示词。

v03 将风格范围收敛为：

- 角色保持 Q版2D 原画、平面材质、描边、既有造型和 20—30 厘米尺度；
- 成都环境保持摄影级真实材质、自然光、真实景深和反光；
- 二者通过接触阴影和环境光融合；禁止背景卡通化或角色写实化。

抽查 v03 时又发现对白同步动作若本身以“时”结尾，编译器仍追加一个“时”，
产生“侧身示意时时”。编译器现会检测末尾“时”并避免重复；新增回归测试后，
相关提示词/分镜测试共 110 项全部通过。五段内容进一步降噪：场景段只写地点
与道具，角色段只写恒定特征，混合风格只在氛围段完整陈述一次。最终 v03 的
五段独立审查均为 `PASS`。

## ISSUE-009：提示词结构问题实际来自底层 1.0 契约，而非单次成品文案

继续对照参考提示词后确认，v03 虽已降低分号密度，但底层
`prompt_source` 仍把氛围压在 `look_and_feel`，把角色恒定设定与剧情变化混在
`persistent_rule`，把景别和构图混在 `framing_and_composition`。编译器还会先
拼完所有非对白 beat，再把对白集中输出到独立“声音”行，破坏原始的
“动作—对白—反应—同期声”顺序。

本轮没有只手改五份 TXT，而是把永久模板升级为 schema `2.0`：

- 角色只允许 `name`、`visual_asset_id`、`character_design`，旧状态字段和额外
  字段直接拒绝；`character_design` 只写稳定身份、外观、材质、尺度和性格。
- `氛围与画质` 固定拆为 `风格核心`、`视觉基调`、`色彩与影调`。
- 每镜固定拆为 `景别`、`构图`、`运镜手法`、`画面内容`，明确拒绝
  `shot_function` 和旧合并字段。
- action、reaction、event、dialogue、sound beat 按源顺序共同编入“画面内容”，
  不再生成独立“声音”块。
- 镜头时间必须从 0 秒连续覆盖到分段总时长，不允许空洞或重叠。
- `seedance_prompt` task packet 现内置机器可读的完整 2.0 输出契约；以后新项目
  和新分段会自动使用同一模板。

五段 v04 首次专业输出中，s04、s05 把批准的 Q版2D 平面原画误写成
“Q版玩偶/手办材质”。结构校验虽通过，主代理语义复核在正式提交前拦截；原
专业代理只修角色恒定设定和氛围材质，重新编译后通过。该问题说明机器 schema
只能阻止字段漂移，仍需要独立内容审核阻止语义风格漂移。

### 审核 task packet 路径与字段契约复发

新版审核首次再次遇到 ISSUE-007：`allowed_input_paths` 没有声明相对根，s01—s03
审核代理按仓库根解析后正确返回 `BLOCKED_BY_USER_AUTHORIZATION`，没有伪造
PASS。明确项目根后，它又把输出写到仓库级 `staging/agent-runs`，而不是验收
项目内的 allowed root。主代理仅做逐字节机械同步到已准备的正式暂存根，成功
提交后删除了三份仓库级错误临时 JSON；正式副本和哈希均保留。

底层 task packet 现新增 `path_resolution`，明确输入和输出都相对包含
`task_packets` 的项目根解析，并给出从绝对 task.json 路径确定项目根的方法。

s04、s05 审核代理则使用了自创的 `decision`、
`seedance_prompt_artifact_id` 和数组式角色哈希。问题同样在正式提交前被拦截。
`seedance_review` 输出契约现明确列出实际校验器要求的 `status`、prompt/grid
artifact ID 与 SHA-256、对象式 `character_hashes`、精确二字段
`shot_mappings`、`checks` 和 `issues`。机械改字段后两份审核均通过真实
`validate_prompt_review`。

### 验证结果

- 提示词与分镜定向测试：65 项通过。
- 阶段流程测试：56 项通过。第一次合并运行因 184 秒命令上限中断，无失败
  输出；拆分后完整通过。
- 最终模板与 task packet 针对性复测：8 项通过。
- 五段 `Seedance提示词.v04.txt`、`prompt_source.v04.json` 和
  `prompt_review.v04.json` 均通过正式 `stage-complete` 登记，独立审核均为
  `PASS`。
- 项目 `validate`：0 errors、0 warnings。

由于 v04 提示词及审核替换了 STORYBOARD_GATE 的必需证据，旧门禁批准已失效。
在用户重新批准前不重建即梦整合包。

### 用户重新批准后的收口

用户随后明确批准五段 `STORYBOARD_GATE`。系统分别创建五条新批准记录，逐段
绑定当前 `STORYBOARD`、`STORYBOARD_GRID`、`STORYBOARD_REVIEW`、
`SEEDANCE_PROMPT v04`、`SEEDANCE_PROMPT_REVIEW v04` 和两张当前角色图。

五份即梦整合包已重建为各段 `v02/`。逐包检查确认只包含四个文件：

- `Seedance提示词.txt`
- `多宫格分镜.png`
- `角色图/菲比啾比.png`
- `角色图/糯糯.png`

五份包的每个文件 SHA-256 均与本次批准绑定的正式源产物完全一致。重建后项目
`validate` 仍为 PASS（0 errors、0 warnings）。
