# AI 漫剧分段生产内核设计

> **2026-07-29 supersession note：** 本文是历史设计记录。以下条款已由
> [`2026-07-29 Seedance 分镜与任务包工作流优化设计`](/docs/superpowers/specs/2026-07-29-seedance-package-workflow-optimization-design.md)
> 取代：固定 15 秒分组、FFmpeg 分镜预演、以 `ANIMATIC` 作为门禁证据、
> 六文件 Seedance 任务包，以及独立 `audio_intent`。其余历史验收结论保留
> 原貌。对应条款名为 `fixed 15-second grouping`、`FFmpeg storyboard
> animatic`、`ANIMATIC gate evidence`、`six-file Seedance package` 和
> `independent audio_intent`。

- 日期：2026-07-22
- 状态：待用户书面审阅
- 适用范围：全新项目，不提供旧项目迁移或兼容层

## 1. 目标

将现有命令行项目重构为一个本地文件驱动、由 Codex 主代理推进的 AI 漫剧生产工作台，完整覆盖：

1. 项目与单集讨论；
2. 剧本创作、专业审查与人工确认；
3. 角色、场景、道具等标准视觉资产生产；
4. 按内容量拆分不超过 15 秒的生产分段；
5. 连续分镜宫格、分镜预演与人工确认；
6. Seedance 原生音画一体任务提示词输出；
7. 外部生成视频的导入、审看和逐段修复；
8. 本地 FFmpeg 自动粗剪；
9. 剪映精剪交接、成片回收、终审和本地交付。

系统必须真实反映生产状态：没有真实产物或有效批准，就不能跨越阶段；任何上游变更都必须使受影响的下游批准失效。

## 2. 设计边界

### 2.1 保持不变

- 交互界面仍是命令行与本地文件。
- Python 运行时优先使用标准库，媒体处理调用本机 FFmpeg/ffprobe。
- Codex 主代理负责理解意图、组织讨论、派发真实专业子代理并验证结果。
- Seedance 和剪映仍由人工在外部产品中操作。
- 所有生产记录、产物、批准与修复均存放在项目目录内。

### 2.2 经批准的能力调整

- 允许真实专业子代理调用 Codex 内置 `imagegen` 能力生产视觉资产和连续分镜。
- 该能力只能通过 Codex 工具环境使用；仓库代码不得接入图片生成 API、保存 API Key 或伪装成远程生成客户端。
- 当 `imagegen` 不可用时，工作台输出本地任务包并等待人工导入产物。

### 2.3 明确不做

- 不集成 Seedance、剪映、TTS、发布平台或图片生成服务的外部 API。
- 不自动登录或自动操作 Seedance、剪映。
- 不以单独 TTS 或配音轨作为声音主版本；采用 Seedance 原生音画一体。
- 不生成 SRT；字幕完全交给剪映。
- 不做 OCR/字幕专项大模型 QC。
- 不把同一组图片作为候选交给用户逐张挑选。
- 不使用静帧平移缩放替代正式图生视频镜头。
- 不提供旧项目数据迁移、旧目录兼容或旧命令兼容承诺。

## 3. 当前系统需要解决的问题

现有实现存在以下结构性问题：

- 剧情与镜头生成混入固定示例内容，不能可靠承接讨论结果。
- 图片阶段按“生成候选、用户选一张”组织，而不是专业团队内部迭代后提交标准版本。
- 九宫格语义不明确，没有保证每一格都是时间连续的故事节拍。
- 缺少以不超过 15 秒为单位的生产分段，脚本、提示词、原片和成片难以一一追溯。
- 预检、视频导入、粗剪、终版导入存在“没有真实文件也能推进”的风险。
- 专业代理运行缺乏可验证的输入范围、输出范围和运行记录。
- 导入操作缺少原子性、幂等性和内容哈希绑定。
- 没有统一的讨论、批准、修复、版本和事件模型。
- 声音状态可能在没有真实音频的情况下前进。

本设计不在旧状态机上继续打补丁，而是以“生产分段”为内核重新建立领域模型。

## 4. 核心原则

### 4.1 分段是最小闭环

`Segment` 是脚本、分镜、Seedance 任务、原片、批准片和修复记录之间的一对一追踪单元。每段最多 15 秒，且只产生一个最终批准视频。

### 4.2 宫格代表连续时间，不代表候选

每个分镜宫格中的面板按阅读顺序表达连续故事节拍。面板数只能是：

`1 / 2 / 3 / 4 / 6 / 9`

系统根据动作变化、人物调度、情绪转折、台词轮次、空间变化和镜头衔接自动建议面板数，导演可在分镜批准前调整。

### 4.3 专业内部迭代，人工批准标准版本

图像或视频生产过程中可以出现多次尝试，但尝试文件属于内部运行记录。人工门禁只接收一个标准版本或经过整理的审看包，不承担原始候选筛选工作。

### 4.4 事件是真相，状态是投影

`events/workflow.jsonl` 是不可变追加的事实来源。清单中的当前阶段和状态文件是由事件重建的物化视图，不允许只修改状态文件而不记录事件。

### 4.5 批准绑定内容

批准记录必须绑定所有被审查产物的 SHA-256。只要相关产物发生改变，批准立即变为 `STALE`，受影响的下游产物也必须标记为过期或待重建。

### 4.6 确定性检查由代码完成

文件存在性、JSON Schema、哈希、时长、分辨率、编解码信息、路径映射、FFmpeg 拼接可行性等由 Python/ffprobe 检查。大模型只处理叙事、表演、视觉连续性和制作判断，避免无意义 token 消耗。

## 5. 总体架构

```text
CLI commands
    ↓
Application services
    ├── discussion service
    ├── script service
    ├── visual asset service
    ├── segment planning service
    ├── storyboard service
    ├── Seedance task service
    ├── media import/review service
    ├── rough-cut service
    └── delivery service
    ↓
Domain model and gates
    ├── manifests
    ├── artifact registry
    ├── approvals
    ├── repairs
    └── event log
    ↓
Local adapters
    ├── atomic filesystem writes
    ├── SHA-256
    ├── FFmpeg / ffprobe
    └── Codex subagent task packets
```

CLI 不直接拼接业务文件；每条写命令都调用应用服务，由服务执行预检、暂存、验证、提交、登记和事件追加。

## 6. 领域模型

### 6.1 ProjectManifest

至少包含：

- `schema_version`
- `project_id`
- `title`
- `format`
- `target_audience`
- `genre`
- `visual_style`
- `default_aspect_ratio`
- `default_resolution`
- `seedance_allowed_durations_seconds`
- `video_duration_tolerance_seconds`
- `created_at`
- `updated_at`

`seedance_allowed_durations_seconds` 中的所有值必须大于 0 且不超过 15。
`video_duration_tolerance_seconds` 必须大于等于 0 且不超过 2，所有视频导入命令统一使用该值，不能自行设置隐式容差。

### 6.2 EpisodeManifest

至少包含：

- `episode_id`
- `project_id`
- `episode_number`
- `title`
- `logline`
- `target_duration_seconds`
- `current_phase`
- `active_script_artifact_id`
- `segment_order`
- `created_at`
- `updated_at`

### 6.3 SegmentManifest

至少包含：

- `segment_id`
- `episode_id`
- `order`
- `time_range`
- `target_duration_seconds`
- `panel_count`
- `story_beats`
- `dialogue_intent`
- `audio_intent`
- `visual_continuity`
- `entry_state`
- `exit_state`
- `active_storyboard_artifact_id`
- `active_seedance_task_artifact_id`
- `active_raw_video_artifact_id`
- `active_approved_video_artifact_id`
- `current_phase`

约束：

- `0 < target_duration_seconds <= 15`
- `target_duration_seconds` 必须属于项目配置的 `seedance_allowed_durations_seconds`
- `panel_count ∈ {1, 2, 3, 4, 6, 9}`
- `story_beats` 数量必须与 `panel_count` 一致
- 相邻分段的 `exit_state` 和 `entry_state` 必须经过连续性检查

分段阶段枚举：

- `PLANNED`
- `STORYBOARD_DRAFT`
- `STORYBOARD_APPROVED`
- `VIDEO_TASK_PRECHECKED`
- `VIDEO_IMPORTED`
- `VIDEO_APPROVED`
- `REPAIRING`
- `SUPERSEDED`

### 6.4 ArtifactRecord

所有正式文件都登记为产物：

- `artifact_id`
- `artifact_type`
- `owner_type`
- `owner_id`
- `version`
- `relative_path`
- `sha256`
- `byte_size`
- `media_metadata`
- `producer_run_id`
- `input_artifact_hashes`
- `status`
- `created_at`

状态枚举：

- `DRAFT`
- `VALIDATED`
- `APPROVED`
- `STALE`
- `REJECTED`
- `SUPERSEDED`

### 6.5 AgentRunRecord

记录真实专业子代理工作，而不是在主代理文本中模拟角色：

- `run_id`
- `role`
- `task_type`
- `task_packet_path`
- `allowed_input_paths`
- `allowed_output_root`
- `locked_input_hashes`
- `required_outputs`
- `started_at`
- `completed_at`
- `result_status`
- `output_artifact_hashes`
- `validation_report_path`
- `notes`

该记录可以证明本地任务包、允许范围、产物和验证结果的一致性，但不能声称提供远程模型身份或执行过程的密码学证明。

### 6.6 ApprovalRecord

- `approval_id`
- `gate_type`
- `scope_type`
- `scope_id`
- `decision`
- `reviewed_artifact_hashes`
- `reviewer`
- `review_notes`
- `created_at`
- `superseded_by`

`decision` 语义：

- `PASS`：批准并允许推进。
- `MINOR_FIX`：创建小修任务，不批准、不推进；修复后必须重新审查。
- `MAJOR_FIX`：创建大修任务，阻塞当前阶段并使相关下游失效。
- `REJECT`：拒绝当前版本，将其标记为被拒绝或被后续版本取代。

### 6.7 RepairTask

- `repair_id`
- `scope_type`
- `scope_id`
- `source_approval_id`
- `severity`
- `problem_statement`
- `required_changes`
- `locked_unaffected_artifacts`
- `status`
- `submitted_artifact_ids`
- `created_at`
- `updated_at`

状态枚举：

- `OPEN`
- `IN_PROGRESS`
- `SUBMITTED`
- `VERIFIED`
- `REJECTED`
- `CANCELLED`

### 6.8 WorkflowEvent

每个事件至少包含：

- `event_id`
- `event_type`
- `aggregate_type`
- `aggregate_id`
- `occurred_at`
- `actor`
- `command_id`
- `payload`
- `previous_event_hash`
- `event_hash`

`previous_event_hash` 与 `event_hash` 形成可校验的本地哈希链，用于发现日志被意外改写，不将其描述为防恶意篡改的安全系统。

## 7. 人工门禁

系统设置八类人工门禁：

| 门禁 | 范围 | 审查对象 | 通过后解锁 |
| --- | --- | --- | --- |
| `PROJECT_GATE` | project / episode | 项目圣经或单集 brief | 剧本创作 |
| `SCRIPT_GATE` | episode | 标准剧本与审查报告 | 分段规划和视觉生产 |
| `VISUAL_GATE` | project / episode | 角色、场景、道具标准资产 | 正式分镜 |
| `SEGMENT_GATE` | episode | 分段表、时长、节拍、衔接 | 分镜生产 |
| `STORYBOARD_GATE` | segment / episode | 连续分镜与预演片 | Seedance 任务包 |
| `VIDEO_GATE` | segment | 单段原片与审看信息 | 批准视频集合 |
| `ROUGH_CUT_GATE` | episode | FFmpeg 真实粗剪 | 剪映交接 |
| `FINAL_GATE` | episode | 剪映回收的最终成片 | 本地交付 |

门禁不可由“文件名存在”自动通过，只能由显式批准命令创建 `ApprovalRecord`。

## 8. 本地目录结构

```text
project-root/
├── project.json
├── registry/
│   ├── artifacts.json
│   ├── approvals.json
│   ├── repairs.json
│   └── agent_runs.json
├── events/
│   └── workflow.jsonl
├── discussions/
│   ├── project/
│   └── decisions/
├── task_packets/
├── staging/
├── reports/
└── episodes/
    └── ep-001/
        ├── episode.json
        ├── 00_brief/
        ├── 01_script/
        ├── 02_segments/
        ├── 03_visual_assets/
        ├── 04_storyboards/
        ├── 05_seedance_tasks/
        ├── 06_videos_raw/
        ├── 07_videos_approved/
        ├── 08_rough_cut/
        ├── 09_capcut/
        ├── 10_final/
        ├── 11_repairs/
        └── 12_delivery/
```

不维护旧目录别名。新建项目从上述结构开始。

## 9. 完整生产工作流

### 9.1 项目和单集讨论

1. `project init` 只创建空结构和基础标识，不填入示例剧情。
2. Codex 主代理与用户讨论题材、受众、平台、画幅、风格、角色关系、集数策略、禁区和交付标准。
3. 讨论结论保存为可读 Markdown 和结构化 JSON；未确认事项必须显式标记为未决，不能用示例内容代填。
4. 形成项目圣经或单集 brief 后进入 `PROJECT_GATE`。
5. 只有 `PASS` 才能创建正式剧本任务。

### 9.2 剧本创作和专业审查

1. CLI 生成编剧任务包，只包含已批准 brief、项目圣经、允许的参考资产和输出契约。
2. 主代理派发真实编剧子代理，产出剧本草稿与结构数据。
3. 主代理派发导演/剧本审查子代理执行 `Critique → Correct → Verify`：
   - 检查冲突、节奏、角色动机、可视化程度、台词长度和单集完成度；
   - 只针对明确问题修订；
   - 验证修订没有破坏锁定内容。
4. 标准剧本、修订说明和审查报告进入 `SCRIPT_GATE`。
5. `PASS` 后剧本哈希成为分段规划和视觉资产任务的锁定输入。

### 9.3 标准视觉资产

1. 从批准剧本提取角色、服装、场景、关键道具和风格锚点。
2. CLI 生成视觉任务包，主代理派发真实视觉设计子代理。
3. 子代理可使用 Codex 内置 `imagegen` 在暂存目录内部迭代。
4. 每个对象最终提交一个标准版本，并附：
   - 正视/必要角度或表情说明；
   - 固定特征；
   - 可变特征；
   - 禁止漂移项；
   - 适用分段。
5. 内部尝试不会成为用户选择列表；用户在 `VISUAL_GATE` 审查标准版本集合。
6. 视觉标准资产一旦批准，其哈希进入每个相关分镜任务包。

### 9.4 分段规划

导演子代理把剧本拆为不超过 15 秒的连续生产分段。每段包含：

- 目标时长；
- 连续故事节拍；
- 台词和声音意图；
- 人物、服装、场景和道具引用；
- 入场状态和出场状态；
- 建议面板数；
- 与上一段、下一段的连续性约束。

面板数指导：

| 面板数 | 适用内容 |
| --- | --- |
| 1 | 单一稳定动作、短反应或氛围建立 |
| 2 | 明确前后变化或问答两拍 |
| 3 | 起因、动作、结果 |
| 4 | 小型表演段或简单空间调度 |
| 6 | 多轮表演、明显镜头变化或复杂动作 |
| 9 | 接近 15 秒且包含多个连续节拍的高密度段落 |

面板越多不代表质量越高。若内容无法在 9 个连续节拍和 15 秒内清楚表达，必须继续拆段。完整分段表通过 `SEGMENT_GATE` 后才能生产正式分镜。

### 9.5 连续分镜和预演片

1. 每段生成一张或一组顺序明确的连续分镜，面板与 `story_beats` 一一对应。
2. 每个面板必须引用已批准视觉资产，并注明构图、人物位置、动作、表情、镜头运动意图和声音节拍。
3. 相邻面板必须保持人物身份、服装、左右关系、道具状态、光线方向和动作因果连续。
4. 相邻分段以“上一段出场状态 → 下一段入场状态”桥接。
5. CLI 使用 FFmpeg 将分镜面板生成无对白、无字幕、无音轨的技术预演片；该预演片不是正式视频。
6. 连续分镜、面板说明和预演片进入 `STORYBOARD_GATE`。
7. 只有批准后的分镜哈希可用于生成 Seedance 任务包。

### 9.6 Seedance 任务包

每个分段只生成一个任务包，至少包含：

- `segment.json`
- `prompt.md`
- `references.csv`
- `continuity.md`
- `operator_guide.md`
- `precheck.json`

提示词结构：

1. 叙事目标与时长；
2. 角色、服装、场景和道具锚点；
3. 按时间顺序展开的动作和表演；
4. 镜头构图、机位、运动和节奏；
5. 原生对白、环境音、拟音、音乐氛围和混音意图；
6. 连续性与出场状态要求；
7. 硬性负面约束。

所有正式提示词必须明确包含等价约束：

> 禁止生成任何字幕、标题、文字、字母、数字、对话框、台词卡、标志、Logo 或水印；画面内不得出现可读文本。

预检分两层：

- Python 确定性预检：必填字段、引用文件、哈希、时长、面板映射和负面约束。
- 导演可生成性预检：动作量、时间可实现性、镜头复杂度、原生声音清晰度和视觉连续性。

未通过预检不得交给 Seedance 操作员。

### 9.7 外部生成与原片导入

1. 人工依据任务包在 Seedance 中生成原生音画一体视频。
2. 系统不自动登录、提交或轮询 Seedance。
3. 操作员将文件导出到指定收件目录，并使用分段 ID 或导入映射文件建立归属。
4. `video import` 在提交前执行：
   - 文件存在和非零大小检查；
   - ffprobe 可解码检查；
   - 视频流和音频流检查；
   - 时长容差检查；
   - 分辨率、画幅、帧率信息提取；
   - SHA-256 计算；
   - segment 映射唯一性检查。
5. 导入成功后保留原始文件内容，登记为 `VIDEO_IMPORTED`；不能因为目录中出现文件名就自动批准。

### 9.8 单段审看和修复

CLI 为每段生成轻量审看信息：首尾帧、媒体元数据、任务包链接、连续性锚点和问题记录。专业审查关注：

- 剧情与动作是否完成；
- 角色和场景是否稳定；
- 原生对白和声音是否可用；
- 首尾状态是否能与相邻段衔接；
- 是否有严重文字、字幕、Logo 或水印问题；
- 是否存在明显生成故障。

系统不做逐帧 OCR 或高耗 token 的 QC。发现问题时为单个分段创建版本化 `RepairTask`，锁定未受影响的资产。修复片重新导入并重新进入 `VIDEO_GATE`。禁止用“一键全部通过”绕过未完成分段。

### 9.9 自动粗剪

满足以下条件后才允许生成粗剪：

- 所有活动分段均为 `VIDEO_APPROVED`；
- 分段顺序完整且没有重复/缺失；
- 所有批准绑定哈希仍有效；
- 所有媒体可被 ffprobe 读取；
- 没有开放的阻塞修复任务。

FFmpeg 根据分段顺序执行真实拼接，必要时按项目规格统一封装、分辨率、帧率、像素格式和音频采样参数。命令、标准输出、标准错误、输入哈希和输出哈希都写入运行报告。FFmpeg 失败时不得创建成功产物或推进状态。

粗剪及其连续性审看表进入 `ROUGH_CUT_GATE`。

### 9.10 剪映交接与终版

`ROUGH_CUT_GATE` 通过后生成剪映交接包：

- 批准的逐段视频；
- 粗剪参考片；
- 分段顺序与时间信息；
- 音量、节奏、转场和字幕制作说明；
- 问题清单与锁定项；
- 导入校验清单。

不生成 SRT。字幕识别、编辑、样式和烧录全部由剪映完成。

剪映导出的 `final.mp4` 通过 `final import` 回收，执行真实媒体检查和哈希登记，然后进入 `FINAL_GATE`。只有 `PASS` 才能复制到 `12_delivery/`，并生成交付清单和校验文件。

## 10. 专业子代理协议

每次专业工作采用四步协议：

1. `prepare-stage`：CLI 生成最小任务包、锁定输入哈希、输出契约和允许目录。
2. `dispatch`：Codex 主代理通过真实子代理工具派发专业子代理，不能在主回复中假扮专业角色。
3. `stage-output`：子代理只把产物写入该运行的暂存根目录。
4. `complete-stage`：主代理验证范围、必需文件、格式、哈希和任务目标；CLI 再原子登记正式产物和事件。

主代理必须对专业产物负责，不能把子代理的“已完成”文本当成通过依据。

角色按需调用，不固定同时运行：

- 编剧
- 导演/剧本审查
- 视觉设计
- 分镜设计
- Seedance 提示词设计
- 视频审看/修复诊断

默认最多两个并行子代理，禁止递归委派和重复扫描。确定性验证保留在主进程。

## 11. CLI 设计

命令名称在实现计划阶段可以做轻微语法统一，但语义必须保持：

```text
manga project init
manga discussion record
manga discussion decide
manga brief create
manga stage prepare
manga stage complete
manga approve
manga repair create
manga repair submit
manga video import
manga roughcut build
manga capcut package
manga final import
manga delivery build
manga status
manga next-action
manga validate
manga rebuild-status
```

所有读取型和主要写入型命令支持：

- `--json`：机器可读输出；
- `--debug`：详细诊断；
- 对适用写命令提供 `--dry-run`：只做预检和变更预览，不提交。

通用退出语义：

- `0`：成功；
- `2`：用户输入或参数无效；
- `3`：工作流门禁未满足；
- `4`：文件/媒体验证失败；
- `5`：冲突、锁或内容已变化；
- `6`：外部本地工具失败；
- `10`：内部错误。

`status` 显示事实状态，`next-action` 给出满足门禁所需的最小下一步，两者不得把缺失产物描述为已完成。

## 12. 原子性、幂等性和并发

所有写操作遵循：

```text
preflight
→ write to unique staging directory
→ validate complete staged result
→ acquire .project.lock
→ recheck locked inputs and current state
→ atomic replace/move into versioned destination
→ append and fsync event as the commit point
→ rebuild artifact registry and materialized status from events
→ release lock
```

规则：

- 同一 `command_id` 重试不得重复创建事件或版本。
- 正式事件追加是逻辑提交点；提交点之前遗留的目标文件视为可清理孤立文件，提交点之后缺失的物化视图可从事件重建。
- 相同内容哈希的重复导入返回已有产物；不同内容不得静默覆盖。
- 每次修订创建新版本，旧版本标记为 `SUPERSEDED`，不物理删除。
- 只有 CLI 主进程可以提交 registry 和 event log；子代理只能写暂存目录。
- `.project.lock` 只保护短提交区间，不覆盖外部人工操作或长时间代理运行。
- 锁获取失败返回冲突，不等待无限时间。
- 提交中断后，`validate`/恢复命令必须能识别未登记暂存、孤立文件和事件/注册表不一致。

## 13. 上游变更与失效传播

最低失效规则：

- brief 改变：剧本及全部下游过期。
- 剧本改变：分段、剧本派生视觉资产、分镜、任务包、视频、粗剪和终版过期。
- 标准视觉资产改变：引用它的分镜及其全部下游过期。
- 分段节拍或时长改变：该段分镜、任务包、视频，以及集级粗剪和终版过期。
- 分镜改变：该段任务包和视频，以及集级粗剪和终版过期。
- 批准视频改变：粗剪、剪映交接和终版过期。
- 粗剪改变：剪映交接和终版过期。
- 终版改变：旧交付包过期。

系统按实际依赖图传播，不应无差别废弃完全无关的分段。

## 14. Token 与人工成本控制

- 专业子代理只读取任务包列出的最小文件，不扫描整个项目。
- 输入文件以哈希锁定，未变化时复用确定性分析结果。
- JSON/媒体/时长/哈希/路径验证由代码完成。
- 不让用户筛原始图片候选；专业内部收敛后再提交标准版本。
- 不生成 SRT，不做逐帧 OCR，不为字幕增加大模型审查阶段。
- 视频问题以单段修复为单位，避免整集重做。
- 代理并行只用于互不依赖且可单独验收的工作。

## 15. 错误与恢复

错误输出包含稳定的 `error_code`、人类说明、受影响对象和可执行的下一步。至少覆盖：

- `GATE_NOT_PASSED`
- `APPROVAL_STALE`
- `ARTIFACT_MISSING`
- `ARTIFACT_HASH_MISMATCH`
- `INVALID_SEGMENT_DURATION`
- `INVALID_PANEL_COUNT`
- `REFERENCE_NOT_APPROVED`
- `TASK_PACKET_STALE`
- `MEDIA_PROBE_FAILED`
- `VIDEO_AUDIO_STREAM_MISSING`
- `SEGMENT_MAPPING_CONFLICT`
- `FFMPEG_FAILED`
- `PROJECT_LOCKED`
- `OPEN_BLOCKING_REPAIR`
- `EVENT_REGISTRY_DIVERGED`

失败命令不得留下“看似完成”的正式状态。恢复优先采用重试同一 `command_id`、验证暂存区、重建物化状态和重新导入，不依赖人工编辑 registry。

## 16. 测试策略

### 16.1 单元测试

- manifest/schema 校验；
- 分段时长与面板数约束；
- 批准的哈希绑定和失效；
- 依赖图传播；
- 事件哈希链；
- 原子提交和幂等重试；
- 修复任务状态机；
- 提示词必含禁止字幕/文字约束；
- `status` 与 `next-action` 的事实一致性。

### 16.2 集成测试

使用测试专用 FFmpeg 技术素材验证：

- 新项目从空 brief 开始，不含示例剧情；
- 未批准不能越过门禁；
- 缺视频不能生成粗剪；
- 无音频流的正式 Seedance 视频导入被拒绝；
- ffprobe/FFmpeg 失败不推进状态；
- 多段批准视频能按序生成可播放粗剪；
- 上游修改使相关下游批准失效；
- 剪映终版未导入或未通过终审不能交付；
- 重复导入和重复命令保持幂等；
- 并发提交由项目锁阻止冲突。

测试生成的色块、静音或合成音媒体只能位于测试夹具中，不得被登记为真实项目产物。

### 16.3 代理与 imagegen 验证

- 常规 `pytest` 不调用在线或交互式图像生成。
- 提供人工触发的 smoke workflow，验证真实子代理可读取受限任务包、调用 `imagegen`、写入暂存目录，并由主代理完成登记。
- smoke 失败必须回退为任务包导出/人工导入，不能生成占位图片冒充成功。

## 17. 完成验收标准

全新临时项目必须满足以下端到端条件：

1. 初始化后没有硬编码剧情或伪造媒体。
2. 讨论结论能形成可版本化 brief，并通过项目或单集范围的 `PROJECT_GATE`。
3. 编剧和导演审查通过真实子代理任务包运行，输入输出可追踪。
4. 未通过 `SCRIPT_GATE` 不能进入正式分段和视觉生产。
5. 标准视觉资产由专业内部迭代后提交单一标准版本，不要求用户筛原始候选。
6. 每段时长大于 0 且不超过 15 秒，面板数只允许 1/2/3/4/6/9。
7. 每个分镜面板对应连续故事节拍，不被解释为候选图。
8. 分镜批准前可播放本地 FFmpeg 技术预演片。
9. 每段只对应一个 Seedance 任务和一个活动批准视频。
10. 每个任务包包含原生声音意图和明确的禁止字幕/文字/Logo/水印约束。
11. 缺失、损坏、映射冲突、无音频流或超出时长容差的视频不能导入成功。
12. 每段必须单独通过 `VIDEO_GATE`；问题通过版本化修复任务闭环。
13. 只有全部活动分段视频通过后才能生成真实 FFmpeg 粗剪。
14. FFmpeg 失败不产生成功状态。
15. 剪映交接不包含 SRT 生成步骤。
16. 最终成片必须真实导入、探测、哈希登记并通过 `FINAL_GATE` 后才能交付。
17. 任一上游正式产物变化都会精确使依赖它的批准和下游产物过期。
18. 事件日志、注册表、清单状态可由 `validate` 检查，并可从事件重建物化状态。

## 18. 实施范围与阶段建议

后续实施计划应按垂直闭环拆分，而不是按目录机械重写：

1. 新领域模型、事件日志、原子存储和 CLI 骨架；
2. 讨论、brief、批准与剧本任务闭环；
3. 标准视觉资产、分段与连续分镜闭环；
4. Seedance 任务包、预检、视频导入和逐段审看闭环；
5. FFmpeg 粗剪、剪映交接、终版和交付闭环；
6. 失效传播、恢复工具、端到端测试和使用文档。

每个阶段必须先有失败测试，再实现最小功能，通过测试和人工验收后才进入下一阶段。

## 19. 参考依据

设计吸收以下公开实践，但不把任何外部产品能力假定为仓库内置 API：

- [Codex image generation](https://learn.chatgpt.com/docs/image-generation)
- [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [OpenAI Image generation prompting guide](https://developers.openai.com/cookbook/examples/multimodal/image-gen-models-prompting-guide)
- [Seedance 2.0 official launch](https://seed.bytedance.com/en/blog/seedance-2-0-official-launch)
- [MovieAgent](https://arxiv.org/abs/2503.07314)
- [FilmAgent](https://arxiv.org/abs/2501.12909)
- [StoryAgent](https://arxiv.org/abs/2411.04925)
- [Adobe Firefly storyboard workflow](https://helpx.adobe.com/uk/firefly/how-to/create-commercial-storyboard-firefly-boards.html)

这些资料主要支持分层导演制、专业代理协作、资产先行、连续分镜、迭代审查和人工门禁等方向；本项目的具体状态、目录和命令以本设计为准。
