# Project Agent Rules

本文件适用于所有主 Agent、专业子代理和后续自动化任务。

## Local-only product boundary

本仓库是本地文件制片工作台，不是外部平台客户端。

- 不集成图片生成、Seedance、剪映、TTS、发布平台或其他外部 API/SDK。
- 不保存凭证，不登录，不上传、下载、轮询、计费，不操作浏览器或 GUI，
  不引入数据库。
- 只允许本地任务包、提示词、素材清单、人工说明、真实素材导入、校验报告、
  本机 FFmpeg/ffprobe 和事件记录。
- 真实 Codex 专业子代理可在 Codex 工具环境调用内置 `imagegen` 并把结果写入
  允许的本地暂存根；这不构成仓库 API 集成。
- `imagegen` 不可用时必须停在任务包或等待人工导入，禁止伪造图片、视频、
  音频、批准或交付结果。

## Production contract

- 分段最长 15 秒，只使用项目声明的允许时长。
- 每段面板数只允许 `1、2、3、4、6、9`，阅读顺序代表连续时间；故事节拍
  数必须等于面板数。宫格不是候选选择。
- 初次分镜生成不消耗重绘预算。单格自动重绘和整组自动重绘使用彼此独立的
  两次限额；超过对应限额后的每一次重绘都必须获得新的显式用户授权。
- Seedance 目标是原生音画一体片段，不建立独立音频规划或 TTS 管线。
- Seedance 提示词不得使用 `@图片` 加序号的语法引用分镜格；角色名由用户在即梦中
  手工绑定到对应角色图。
- 仓库不生成、接受、复制或交付 SRT；字幕识别、编辑、样式和烧录由剪映
  人工完成。
- 八个人工门禁必须按流程执行：
  `PROJECT_GATE`、`SCRIPT_GATE`、`VISUAL_GATE`、`SEGMENT_GATE`、
  `STORYBOARD_GATE`、`VIDEO_GATE`、`ROUGH_CUT_GATE`、`FINAL_GATE`。
- 总导演或专业预审只检查规则、风险、完整性和可生成性，不能代替人工放行。
  决策保留 `PASS`、`MINOR_FIX`、`MAJOR_FIX`、`REJECT`。
- 批准绑定实际 artifact ID 与 SHA-256。没有真实产物或当前有效批准就不能
  推进；上游变化必须使实际依赖的下游批准和产物失效。
- `STORYBOARD_GATE` 的核心必需证据是当前 `STORYBOARD`、
  `STORYBOARD_REVIEW`、`SEEDANCE_PROMPT` 和
  `SEEDANCE_PROMPT_REVIEW`；还必须绑定该分段使用的相关角色图。所有这些
  artifact 都以实际 artifact ID 与 SHA-256 绑定。`STORYBOARD_GRID` 是可选证据：
  人工门禁绑定它时继续哈希校验并进入任务包，未绑定时不得阻塞门禁、打包或
  视频导入；不要求或接受分镜预演视频作为门禁证据。
- 在 `SEGMENT_GATE` 与 `VISUAL_GATE` 通过后，允许先运行
  `seedance_prompt_preflight`。它只产出
  `SEEDANCE_PROMPT_PREFLIGHT_SOURCE` 与 `SEEDANCE_PROMPT_PREFLIGHT` 草稿，
  绑定当前分段节拍和相关角色图。二者可以作为后续分镜和正式提示词的参考，
  但不得作为 `STORYBOARD_GATE` 证据或 Seedance 操作任务包输入；分镜完成后仍须
  单独完成 `seedance_prompt` 与 `seedance_review`。

## Event and filesystem authority

- `events/workflow.jsonl` 是不可变追加的事实来源，registry 是事件投影。
- 正式产物必须登记、哈希绑定、不可变版本化；不得通过手改状态文件推进。
- import/build 必须先在安全暂存中检查，完整提交或完整失败。
- `--dry-run` 不得写事件、投影、正式目录、staging 或 pending intent。
- `rebuild-status` 只能从已验证的事件链重建五个 registry JSON，不能从目录
  或文件名推断阶段成功。
- 不为旧目录、旧命令或旧项目创建迁移/兼容层。

## Real subagent rule

涉及专业 Agent 工作时，主 Agent 必须真实调用 subagent 工具，不能在主回复
中扮演 specialist 后声称已执行。

- 主 Agent 负责讨论、上下文、任务拆分、派发、汇总、确定性校验和最终责任。
- 编剧、剧本审查、视觉设计、分镜设计、Seedance 提示词设计、视频审看和
  修复诊断等专业输出必须由真实对应子代理完成。
- 每次运行使用 `stage-prepare → dispatch → stage-output → stage-complete`：
  子代理只读取 task packet 允许的输入，只写 `allowed_output_root`。
- 子代理不得越权修改锁定上游；主 Agent 必须复验输出范围、格式、哈希、
  必需文件和目标，不把“已完成”文本视为验证。
- 当前环境缺少 subagent 工具时必须报告阻塞，不能伪造运行记录。

## Seedance references

Seedance 任务必须参考：

- `docs/references/seedance_official_reference.md`
- `docs/references/即梦视频模型创作手册整合 (1).md`
- `docs/references/丧尸清道夫作者分享提示词.docx`

Seedance 操作任务包必须包含 `Seedance提示词.txt` 和 `角色图/`，可选包含
`多宫格分镜.png`。不得把报告、预检文件或生成媒体放入任务包；
提示词必须明确禁止画面内字幕、标题、可读文字、Logo 和水印。

`segment_plan`、`storyboard`、`seedance_prompt_preflight`、`seedance_prompt` 和
`seedance_review` 的专业
任务包还必须绑定仓库本地 `skills/seedance-motion-directing/` 中按阶段路由的不可变
Skill 快照、SHA-256 和专业身份；Skill 文件不是 artifact，不得为它们分配 artifact ID。

## Long-form series

长篇项目必须先确认项目定位、系列设定、分集策略和每集目标，再创建具体
分集。不得用默认剧情填充未决项。每集必须明确时长、钩子、核心事件、结尾
悬念和角色/场景范围，先经用户确认，再进入剧本与分镜生产。
