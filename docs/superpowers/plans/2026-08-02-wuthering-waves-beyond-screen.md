# 《鸣潮：屏幕之外》本地建项实施计划

> **执行约束：** 用户明确要求 `superpowers` 只用于规划阶段。执行本计划时不调用任何 `superpowers` 技能，使用当前会话的普通文件与终端工具逐项完成。当前目录不是 Git 仓库，因此不创建 commit。

**目标：** 初始化 `wuthering-waves-beyond-screen` 项目及 `ep001`，登记已确认的讨论、决策和单集 brief 候选，校验达妮娅参考图源文件，然后真实停在 `PROJECT_GATE`。

**架构：** 不修改 Python 源码或测试。使用现有 `ai_manga_workflow.cli` 生成事件驱动的本地项目；所有正式状态来自 `events/workflow.jsonl`，讨论、决策和 brief 通过现有命令复制到不可变版本路径并登记 SHA-256。参考图在本轮只做只读校验，因为正式导入只允许发生在 `SCRIPT_REVIEW` 或 `VISUAL_DRAFT`。

**技术栈：** PowerShell、Python 3、`python -m ai_manga_workflow.cli`、JSON、Markdown、SHA-256。

## 全局约束

- 工作区：`E:\codex\workFlow`
- 项目根：`E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen`
- 暂存根：`E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init`
- 第一集：`ep001`，标题 `达妮娅｜第一次见面`，目标时长 60 秒。
- 默认画幅与分辨率：16:9，1920×1080。
- Seedance 允许时长：1–15 秒；单段最长 15 秒。
- 用户确认的设计文件：`docs/superpowers/specs/2026-08-02-wuthering-waves-beyond-screen-design.md`。
- 达妮娅源图：`C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png`。
- 源图预期属性：PNG、854×1320、1,056,011 bytes、SHA-256 `45B257E4EB0E640774FEC221AD64820CBEE698D999BD4E2DEFD2C4BF1D572DB9`。
- 不接入外部生成、编辑、TTS 或发布 API；不操作浏览器或 GUI。
- 本轮不得执行 `approve`、`stage-prepare`、`stage-complete` 或 `visual-reference-import`。
- 规划确认不是 `PROJECT_GATE` 的人工批准；只有真实 brief artifact 生成后，用户才能单独审阅并决定门禁。

---

### 任务 1：创建并校验建项证据源文件

**文件：**

- 创建：`staging/wuthering-waves-beyond-screen-init/discussion.md`
- 创建：`staging/wuthering-waves-beyond-screen-init/decision.md`
- 创建：`staging/wuthering-waves-beyond-screen-init/brief.md`
- 创建：`staging/wuthering-waves-beyond-screen-init/brief.json`
- 读取：`C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png`

**接口：**

- 输入：用户确认的设计规格与现有达妮娅 PNG。
- 输出：四个可由 CLI 登记的 UTF-8 证据文件；源图只读属性验证结果。

- [ ] **步骤 1：验证目标与源图前置条件**

运行：

```powershell
Test-Path -LiteralPath 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen'
Get-Item -LiteralPath 'C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png' | Select-Object FullName,Length
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png'
Add-Type -AssemblyName System.Drawing
$image = [System.Drawing.Image]::FromFile('C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png')
try { '{0}x{1}' -f $image.Width,$image.Height } finally { $image.Dispose() }
```

预期：项目路径返回 `False`；源图长度为 `1056011`；SHA-256 为 `45B257E4EB0E640774FEC221AD64820CBEE698D999BD4E2DEFD2C4BF1D572DB9`。任一值不匹配即停止，不覆盖目标，也不登记旧哈希。

- [ ] **步骤 2：用 `apply_patch` 创建 `discussion.md`**

写入以下完整内容：

```markdown
# 《鸣潮：屏幕之外》第一集建项讨论

日期：2026-08-02

用户希望建立一个可扩展的《鸣潮》二创单元短片项目。每集由一位《鸣潮》角色进入现实世界，与玩家第一视角中的漂泊者相遇；不同角色可采用不同基调，首集只聚焦达妮娅。

首集承接达妮娅失踪、失落于虚空的剧情状态。玩家在写实卧室中游玩《鸣潮》，说出“终于抽到达妮娅了”和“达妮娅，我一定会找到你的”。随后虚空裂缝在床铺上方出现，达妮娅跌落到床上。

讨论明确：达妮娅不知道“玩家”概念，会直接把现实中的第一视角人物认作漂泊者。她把现实理解为漂泊者来自群星之外的真正故乡，把电脑游戏理解为漂泊者在此观测索拉里斯的方式，而不是立即认为自己是虚构角色。

用户要求玩家必须以画外音和第一视角动作真实参与互动，包括震惊地喊出达妮娅名字、解释现实与游戏、回应“终于抽到我”的追问、担心裂缝关闭后无法返回并提供住处。结尾达妮娅暂时留在现实，并围绕“喜欢”直白承认对漂泊者的心动。

用户确认 60 秒、16:9、写实卧室、二转三或游戏 CG 质感达妮娅、全程玩家第一视角。概念分镜秒数不直接作为正式切段依据，后续必须按对白语速、反应停顿和动作连续性重新校准。
```

- [ ] **步骤 3：用 `apply_patch` 创建 `decision.md`**

写入以下完整内容：

```markdown
# 《鸣潮：屏幕之外》第一集决策

日期：2026-08-02

- 项目标题：鸣潮：屏幕之外
- 项目目录名：wuthering-waves-beyond-screen
- 项目形式：鸣潮二创第一视角单元短片
- 第一集：ep001，达妮娅｜第一次见面
- 目标受众：《鸣潮》玩家、角色向二创观众、第一视角恋爱短片观众
- 类型：奇幻相遇、第一视角恋爱、轻喜剧
- 画幅与分辨率：16:9，1920×1080
- 目标时长：60 秒；正式片段最长 15 秒
- 场景：傍晚或夜间的写实玩家卧室，电脑桌与床处于同一空间
- 角色表现：达妮娅保留立绘特征，采用精致二转三或游戏 CG 建模质感，不真人化
- 玩家表现：不露脸，只使用第一视角、手部、身体晃动和中文画外音
- 世界认知：达妮娅直接认出漂泊者，不知道“玩家”概念，不把自己理解成虚构角色
- 结尾状态：裂缝关闭，达妮娅暂时留在现实并直白承认喜欢漂泊者
- 源图：C:\Users\qwert147\Desktop\素材\鸣潮\达妮娅\QQ20260802-181931.png
- 源图属性：PNG，854×1320，1056011 bytes
- 源图 SHA-256：45B257E4EB0E640774FEC221AD64820CBEE698D999BD4E2DEFD2C4BF1D572DB9
- 当前停止点：创建真实 brief 候选后停在 PROJECT_GATE；本轮不批准门禁、不导入角色图、不开始专业生产
```

- [ ] **步骤 4：用 `apply_patch` 创建 `brief.md`**

写入以下完整内容：

```markdown
# 达妮娅｜第一次见面

## 单集目的

失落在虚空中的达妮娅意外进入现实玩家的卧室，第一次在漂泊者真正的故乡与其面对面相遇。短片通过奇幻穿越、认知误解、轻松调侃和直白心动，建立《鸣潮：屏幕之外》单元剧的基础形式。

## 剧情信息顺序

1. 玩家在卧室玩《鸣潮》，说“终于抽到达妮娅了”和“达妮娅，我一定会找到你的”。
2. 粉蓝回音包裹黑色虚空，在床铺上方撕开裂缝；达妮娅跌落到床上。
3. 玩家震惊地喊出达妮娅名字。她认出玩家就是漂泊者，并追问所在世界。
4. 达妮娅在显示器中看到自己。玩家把游戏解释为在现实世界观察索拉里斯的方式。
5. 她追问“终于抽到我”的意思，并调侃漂泊者很希望自己来到身边。
6. 裂缝关闭。玩家为暂时无法返回的达妮娅提供住处。
7. 达妮娅握住玩家的手，回收“把所有的讨厌都换成喜欢”，明确说自己已经喜欢上漂泊者。

## 视觉与声音

全程 16:9 玩家第一视角。现实卧室使用写实材质和真实物理反馈；达妮娅采用二转三或游戏 CG 质感并保留粉色长发、主体服装轮廓、红手套、黑白粉蓝配色和主要配饰。使用中文现场感对白、卧室底噪、游戏异常声、裂缝声、跌落和床垫受力声。Seedance 目标为原生音画一体片段。

## 共同限制

不展示玩家正脸；不让达妮娅知道“玩家”概念；不让她把自己理解成虚构角色；不把现实误写成索拉里斯；不把达妮娅真人化；不出现字幕、标题、可读文字、Logo 或水印；不接入外部生成、编辑、TTS 或发布 API；不在本集解释完整穿越机制或加入未确认角色群像。
```

- [ ] **步骤 5：用 `apply_patch` 创建 `brief.json`**

写入以下完整 JSON：

```json
{
  "logline": "失落在虚空中的达妮娅意外跌入现实玩家的卧室，把第一视角中的玩家认作漂泊者；在好奇地理解这个陌生故乡后，她暂时留下并直白承认自己的喜欢。",
  "audience": "《鸣潮》玩家、角色向二创观众、第一视角恋爱短片观众",
  "genre": "奇幻相遇、第一视角恋爱、轻喜剧",
  "visual_style": "写实傍晚或夜间卧室，二转三游戏 CG 质感达妮娅，沉浸式玩家第一视角，粉蓝回音与黑色虚空裂缝",
  "aspect_ratio": "16:9",
  "target_duration_seconds": 60,
  "prohibitions": [
    "不展示玩家正脸",
    "不让达妮娅知道或使用玩家概念",
    "不让达妮娅把自己直接理解成虚构角色",
    "不把现实世界误写成索拉里斯",
    "不把达妮娅真人化",
    "不出现字幕、标题、可读文字、Logo 或水印",
    "不接入外部生成、编辑、TTS 或发布 API",
    "不在本集解释完整穿越机制或加入未确认角色群像"
  ],
  "open_questions": []
}
```

- [ ] **步骤 6：校验四个源文件**

运行：

```powershell
python -m json.tool 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.json'
$brief = Get-Content -Raw -LiteralPath 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.json' | ConvertFrom-Json
if ($brief.open_questions.Count -ne 0) { throw 'open_questions must be empty' }
$incompletePattern = [string]::Concat('T','BD|T','ODO|','待','定')
rg -n $incompletePattern 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init'
```

预期：JSON 格式化成功；搜索不出现占位符，`open_questions` 为 `[]`。

---

### 任务 2：dry-run 并正式初始化项目与单集

**文件：**

- 创建：`production_projects/wuthering-waves-beyond-screen/project.json`
- 更新：`production_projects/wuthering-waves-beyond-screen/registry/status.json`，其中保存 `ep001` 的事件投影；工作台不创建独立 `episode.json`。
- 创建并追加：`production_projects/wuthering-waves-beyond-screen/events/workflow.jsonl`
- 创建：五个由事件投影生成的 registry JSON。

**接口：**

- 输入：任务 1 验证通过的目标路径与设计常量。
- 输出：`PROJECT_INITIALIZED` 与 `EPISODE_CREATED` 事件，以及 `BRIEF_DRAFT` 状态的 `ep001`。

- [ ] **步骤 1：执行项目初始化 dry-run**

运行：

```powershell
python -m ai_manga_workflow.cli project-init --root 'E:\codex\workFlow\production_projects' --name 'wuthering-waves-beyond-screen' --title '鸣潮：屏幕之外' --format '鸣潮二创第一视角单元短片' --target-audience '《鸣潮》玩家、角色向二创观众、第一视角恋爱短片观众' --genre '角色驱动的奇幻、恋爱与轻喜剧' --visual-style '写实傍晚或夜间卧室，二转三游戏 CG 质感角色，沉浸式玩家第一视角' --aspect-ratio '16:9' --resolution '1920x1080' --seedance-durations '1,2,3,4,5,6,7,8,9,10,11,12,13,14,15' --video-duration-tolerance 1 --command-id 'wwbs-project-init-20260802' --actor 'user' --dry-run --json
```

预期：退出码 0，JSON 表示 dry-run 成功；`production_projects/wuthering-waves-beyond-screen` 仍不存在。

- [ ] **步骤 2：正式初始化项目**

运行：

```powershell
python -m ai_manga_workflow.cli project-init --root 'E:\codex\workFlow\production_projects' --name 'wuthering-waves-beyond-screen' --title '鸣潮：屏幕之外' --format '鸣潮二创第一视角单元短片' --target-audience '《鸣潮》玩家、角色向二创观众、第一视角恋爱短片观众' --genre '角色驱动的奇幻、恋爱与轻喜剧' --visual-style '写实傍晚或夜间卧室，二转三游戏 CG 质感角色，沉浸式玩家第一视角' --aspect-ratio '16:9' --resolution '1920x1080' --seedance-durations '1,2,3,4,5,6,7,8,9,10,11,12,13,14,15' --video-duration-tolerance 1 --command-id 'wwbs-project-init-20260802' --actor 'user' --json
```

预期：退出码 0；事件流首条为 `PROJECT_INITIALIZED`；`project.json` 中标题、画幅、分辨率和 1–15 秒允许时长与命令一致。

- [ ] **步骤 3：执行单集初始化 dry-run**

运行：

```powershell
python -m ai_manga_workflow.cli episode-init --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --episode 'ep001' --title '达妮娅｜第一次见面' --duration 60 --command-id 'wwbs-ep001-init-20260802' --actor 'user' --dry-run --json
```

预期：退出码 0；dry-run 不追加事件，也不创建 `episodes/ep001`。

- [ ] **步骤 4：正式初始化单集**

运行：

```powershell
python -m ai_manga_workflow.cli episode-init --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --episode 'ep001' --title '达妮娅｜第一次见面' --duration 60 --command-id 'wwbs-ep001-init-20260802' --actor 'user' --json
```

预期：退出码 0；事件流追加 `EPISODE_CREATED`；`ep001` 的 `current_phase` 为 `BRIEF_DRAFT`，`target_duration_seconds` 为 `60.0`。

- [ ] **步骤 5：校验初始化结果**

运行：

```powershell
python -m ai_manga_workflow.cli validate --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --json
python -m ai_manga_workflow.cli status --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --episode 'ep001' --json
```

预期：`validate` 成功；状态显示 `ep001` 位于 `BRIEF_DRAFT`，尚无任何批准。

---

### 任务 3：登记讨论、决策与单集 brief 候选

**文件：**

- 创建：`production_projects/wuthering-waves-beyond-screen/discussions/episode/ep001/discussion.v01.md`
- 创建：`production_projects/wuthering-waves-beyond-screen/discussions/decisions/episode_ep001_decision.v01.md`
- 创建：`production_projects/wuthering-waves-beyond-screen/episodes/ep001/00_brief/episode_brief.v01.md`
- 创建：`production_projects/wuthering-waves-beyond-screen/episodes/ep001/00_brief/episode_brief.v01.json`
- 追加：`production_projects/wuthering-waves-beyond-screen/events/workflow.jsonl`

**接口：**

- 输入：任务 1 的四个已验证源文件，任务 2 的项目与 `ep001`。
- 输出：`DISCUSSION`、`DECISION`、`EPISODE_BRIEF`、`EPISODE_BRIEF_DATA` 四类真实 artifact；brief 输入哈希绑定讨论与决策 artifact。

- [ ] **步骤 1：登记讨论证据**

运行：

```powershell
python -m ai_manga_workflow.cli discussion-record --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --scope episode --scope-id ep001 --source 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\discussion.md' --command-id 'wwbs-discussion-ep001-20260802' --actor 'user' --json
```

预期：退出码 0，返回一个已验证的 `DISCUSSION` artifact，目标版本为 `discussion.v01.md`。

- [ ] **步骤 2：登记决策证据**

运行：

```powershell
python -m ai_manga_workflow.cli discussion-decide --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --scope episode --scope-id ep001 --source 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\decision.md' --command-id 'wwbs-decision-ep001-20260802' --actor 'user' --json
```

预期：退出码 0，返回一个已验证的 `DECISION` artifact，目标版本为 `episode_ep001_decision.v01.md`。

- [ ] **步骤 3：创建 brief 候选**

运行：

```powershell
python -m ai_manga_workflow.cli brief-create --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --scope episode --scope-id ep001 --markdown 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.md' --data 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.json' --command-id 'wwbs-brief-ep001-20260802' --actor 'user' --json
```

预期：退出码 0；返回 `EPISODE_BRIEF` 和 `EPISODE_BRIEF_DATA` 两个已验证 artifact；两者的输入 artifact ID 和哈希均绑定步骤 1、2 的讨论与决策。

- [ ] **步骤 4：核对复制内容和哈希绑定**

运行：

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.md'
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen\episodes\ep001\00_brief\episode_brief.v01.md'
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\codex\workFlow\staging\wuthering-waves-beyond-screen-init\brief.json'
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen\episodes\ep001\00_brief\episode_brief.v01.json'
```

预期：Markdown 源与登记副本哈希相同；JSON 源与登记副本哈希相同。

---

### 任务 4：完成建项验收并停在 `PROJECT_GATE`

**文件：**

- 读取：`production_projects/wuthering-waves-beyond-screen/events/workflow.jsonl`
- 读取：项目与单集投影 JSON。
- 不创建：任何 approval、stage packet、visual reference 或专业生产 artifact。

**接口：**

- 输入：任务 2、3 的完整事件链和 artifact。
- 输出：可供用户审阅的真实 brief artifact ID、SHA-256、状态与下一动作。

- [ ] **步骤 1：运行完整性校验**

运行：

```powershell
python -m ai_manga_workflow.cli validate --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --json
```

预期：退出码 0，事件链、artifact 哈希和五个 registry 投影全部有效。

- [ ] **步骤 2：检查状态与下一动作**

运行：

```powershell
python -m ai_manga_workflow.cli status --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --episode 'ep001' --json
python -m ai_manga_workflow.cli next-action --project 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen' --episode 'ep001' --json
```

预期：`ep001` 仍处于 `BRIEF_DRAFT`；下一动作要求用户审阅或决定 `PROJECT_GATE`，而不是开始剧本或视觉阶段。

- [ ] **步骤 3：证明没有越过门禁**

运行：

```powershell
rg -n 'APPROVAL_RECORDED|STAGE_PREPARED|VISUAL_REFERENCE' 'E:\codex\workFlow\production_projects\wuthering-waves-beyond-screen\events\workflow.jsonl'
```

预期：无匹配，命令以“未找到匹配”结束；这正是本轮应有状态。

- [ ] **步骤 4：向用户交付门禁审阅信息**

从 `brief-create --json` 输出或 artifact registry 中提取 `EPISODE_BRIEF` 与 `EPISODE_BRIEF_DATA` 的真实 artifact ID、相对路径和 SHA-256；同时报告源图只读校验通过、尚未正式导入。请用户基于这两个真实 artifact 决定 `PROJECT_GATE`，不得把此前对规划文档的确认冒充门禁批准。

## 完成标准

- `production_projects/wuthering-waves-beyond-screen` 是新建且可验证的事件驱动项目。
- `ep001` 标题、时长和状态与规格一致。
- 讨论、决策、brief Markdown 与 brief JSON 均为真实、不可变版本 artifact。
- `open_questions` 为空，brief 两个 artifact 均绑定讨论与决策输入哈希。
- 达妮娅源图当前 SHA-256 与设计记录一致，但项目中尚无 `VISUAL_REFERENCE` artifact。
- 没有 `PROJECT_GATE` 批准、专业 stage、分镜、提示词或媒体产物。
- `validate` 成功，`next-action` 停在真实人工门禁。
