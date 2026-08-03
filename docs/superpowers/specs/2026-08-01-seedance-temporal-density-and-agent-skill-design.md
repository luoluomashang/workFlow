# Seedance 动态时长、信息密度与专业 Agent Skill 修复设计

- 日期：2026-08-01
- 状态：用户已书面批准，进入实施计划阶段
- 适用范围：整集分段规划、动态分镜、Seedance 提示词、专业子代理任务包、节奏审查及相关门禁
- 当前验证项目：`phibee-nuonu-chengdu-v2`
- 后续新验收项目：`phibee-nuonu-chengdu-v3`

## 1. 背景与问题

当前菲比成都验收项目的第一段视频暴露了一个贯穿上游规划的问题：帽子在
片段前段已经被吹走，后续主要剩下两个角色持续追跑，导致长时间没有新的
可见状态变化。该问题并非单纯的提示词措辞错误，而是以下因素共同造成：

1. 整集被机械规划为五个 15 秒片段；
2. 分段数量主要由文字 story beat 数决定，没有评估动作实际需要的屏幕时间；
3. 分镜只描述关键画面，没有表达格内的入口、演进、受阻、结果和出口；
4. 提示词编译器按数组顺序拼接动作，但没有信息点、结果落点或空档证据；
5. 审查只验证结构和映射，不验证提前完成、重复运动和尾部死区；
6. 专业子代理任务包只有通用角色名，没有足够的专业身份、知识、工作流和
   决策边界。

此前建议把镜内过程写成“前2秒、随后2秒、最后1秒”，但这种制作调度语言
会被视频模型当成生成内容的一部分。本设计把精确时序保留在内部规划和审查
产物中，最终 Seedance 提示词只输出自然、连续、可拍摄的视听动作链。

## 2. 目标

本次修复必须实现：

1. 在整集范围内根据信息密度规划片段数量、边界和时长；
2. 单个生成片段可使用 4–15 秒的任意整数时长，15 秒只是上限；
3. 所有片段时长之和必须等于已批准的整集目标时长；
4. 在分镜内部建立不对 Seedance 输出的精确时序与信息点计划；
5. 让每个专业子代理获得与阶段对应的岗位身份、专业知识和输出契约；
6. 在上游不足时阻止下游，系统只给出候选微动作或信息点，由用户决定；
7. 复用现有 `SCRIPT_GATE`、`SEGMENT_GATE` 和 `STORYBOARD_GATE`，不新增门禁；
8. 将当前已知失败案例转化为回归测试；
9. 保持本地文件工作台边界，不集成真实外部生成、剪辑、TTS 或发布 API。

## 3. 不变边界

- 仓库不登录、不上传、不下载、不轮询、不计费，也不自动操作即梦或其他 GUI。
- Seedance 任务包继续只包含 `Seedance提示词.txt`、`多宫格分镜.png` 和
  `角色图/`。
- 最终提示词继续使用当前批准的四段结构：`基础设定`、`氛围与画质`、
  `画面内容`、`生成限制`。
- 角色设定只保留稳定身份、外观、材质、比例和性格，不加入变化描述、关键
  道具或本段状态。
- 氛围与画质继续使用 `风格核心`、`视觉基调`、`色彩与影调`。
- 每个分镜继续分开表达 `景别`、`构图`、`运镜手法`、`画面内容`，不恢复
  `镜头功能` 字段。
- 面板数量仍只允许 `1、2、3、4、6、9`，story beat 数必须等于面板数。
- 画面内字幕、标题、可读文字、Logo 和水印继续禁止。
- 不建立旧 schema、旧任务包或旧验收项目的迁移兼容层。

## 4. 总体架构

```text
已批准剧本
    ↓
整集内容负载评估
    ↓ 内容不足或过载：阻止并退回 SCRIPT_GATE
segment_plan：动态段数、边界、片长、信息点预算
    ↓ 分配失败：阻止 SEGMENT_GATE，给候选方案
storyboard：入口—演进—受阻/变化—结果—出口
    ↓ 格内演进失败：阻止 STORYBOARD_GATE，给候选微动作
prompt_source：绑定信息点与自然语言 beat
    ↓
Seedance提示词.txt：剥离镜内秒数和内部规划术语
    ↓
seedance_review：独立模拟结果落点、无进展区间和尾部死区
    ↓ 不合格：退回真正负责的最上游阶段
复用现有门禁并重新绑定 artifact ID 与 SHA-256
```

系统不得在提示词层通过自动补戏掩盖上游缺陷。跨层问题只返回最上游根因，
避免同时产生互相冲突的修改任务。

## 5. 整集时长规划

### 5.1 整集目标

整集目标时长来自已经批准的分集目标或剧本数据。菲比成都新验收项目的目标
保持 75 秒。

规划结果必须满足：

```text
sum(segment.target_duration_seconds) == episode.target_duration_seconds
4 <= segment.target_duration_seconds <= 15
segment.target_duration_seconds 为整数
```

底层引擎仍以项目声明的 `seedance_allowed_durations_seconds` 为事实来源，并
继续执行单段不超过 15 秒的全局上限。`phibee-nuonu-chengdu-v3` 明确声明
`[4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0]`；
其他项目可以声明更小的实际可选集合，规划器不得选择集合之外的时长。

片段数量不预设。75 秒内容至少需要五个片段，但如果五个 15 秒片段造成空档，
规划器必须增加片段数量或调整边界，而不是强迫每段填满 15 秒。

### 5.2 规划优先级

1. 保持已批准剧本的事件顺序和因果关系；
2. 保证每段具有完整、可生成的微型动作弧；
3. 根据内容选择合适片长；
4. 保证整集总时长；
5. 减少无意义切段，但不能为了减少片段数量强行使用 15 秒。

如果某段内容只支撑 9 秒，规划器应把它规划为 9 秒，并尝试通过移动已有段落
边界，把剩余时间分配给确实需要更多演进的事件。若整集其他内容也无法承接，
则说明剧本内容不足。

### 5.3 剧本负载失败

- `EPISODE_UNDERWRITTEN`：现有剧本不足以自然支撑目标时长；
- `EPISODE_OVERLOADED`：现有剧本无法在目标时长内保持可读性和动作稳定性。

这两种情况都阻止进入正式分段。系统可提出删减、合并、扩展或重排建议，但
凡是会改变角色目标、主要事件、对白意图或剧情结果的方案都必须由用户决定，
并重新通过 `SCRIPT_GATE`。

## 6. 信息点与内部时序

### 6.1 信息点定义

有效信息点必须产生至少一种可见变化：

- 位置、距离或方向改变；
- 姿态、表情、视线或手部动作改变；
- 道具状态改变；
- 人物关系、控制权或压力改变；
- 环境对角色动作产生可见反馈；
- 镜头关注对象因新信息而改变。

持续跑、走、拖动或保持同一姿势默认只算一个信息点。只有出现距离、方向、
障碍、姿态、关系或物体状态变化后，才构成新的推进。

声音只有与可见原因或可见反应同步时才参与信息点。纯风声、纯脚步声、纯运镜
和氛围形容词不能单独填补画面空档。

### 6.2 初始时间预算

以下数值是项目校准规则，不是 Seedance 官方参数：

| 信息点类型 | 建议时间 |
|---|---:|
| 身体微反应、环境反馈 | 0.5–1.5 秒 |
| 单一步态、手部或道具动作 | 1–3 秒 |
| 包含受阻或关系变化的互动 | 1.5–4 秒 |
| 核心结果或镜头衔接 | 0.5–2 秒 |
| 有明确目的的停顿 | 0.5–2.5 秒 |
| 对白 | 实际朗读估时，再加 0.3–1 秒反应空间 |

项目 Skill 每次调整这些范围都必须升级版本，并保留相应实测依据。

中文对白的初始确定性估时规则为：普通语气每秒 4 个汉字，舒缓或迟疑语气每秒
3 个汉字，急促语气每秒 5 个汉字；逗号增加 0.25 秒，句号、问号和感叹号增加
0.5 秒。对白结束后由规划器在 0.3–1 秒范围内分配可见反应。专业审查仍需判断
所选语速是否符合角色和语气，不能仅因算术通过就判定对白可生成。

### 6.3 结果落点

规划器为每段选择一个目标区间：

- `middle`：片段进度 40%–65%；
- `late`：60%–85%；
- `end`：80%–100%。

审查器验证实际表达是否落入计划区间，不对所有片段强制同一个比例。

### 6.4 时间精度

- 片段总时长使用 4–15 秒的整数；
- 内部 `temporal_plan` 使用 0.5 秒粒度；
- 除显式批准的停顿外，内部时间轴不得出现未覆盖的空档或重叠；
- 最后一次有效变化距离片段结束不得超过
  `max(1 秒, 片段时长 × 15%)`；
- 有目的停顿必须记录目的、持续时间、前置状态和后置状态。

## 7. 数据契约

### 7.1 `segments.json`

保留 `story_beats`，新增与 story beat 顺序对应的 `rhythm_plan`。每项包含：

- `duration_seconds`
- `narrative_function`
- `required_information_points`
- `result_target_phase`
- `intentional_hold`

`narrative_function` 仅用于内部专业判断，不编译为最终提示词中的“镜头功能”。
`rhythm_plan` 项数必须等于 panel 数，各项 `duration_seconds` 之和必须等于该
segment 的 `target_duration_seconds`。

### 7.2 `storyboard.json`

每个 panel 新增 `temporal_plan`：

```json
{
  "start_seconds": 5.0,
  "end_seconds": 10.0,
  "information_points": [
    {
      "information_point_id": "ip-001",
      "phase": "setup",
      "start_seconds": 5.0,
      "end_seconds": 6.5,
      "visible_change": "风势增强，帽檐连续颤动",
      "causal_link": "横风作用于帽檐",
      "audio_visual_link": "风声随帽檐颤动增强"
    }
  ],
  "result_information_point_id": "ip-003",
  "intentional_hold": null
}
```

panel 仍是一格正式分镜，不是候选图。`temporal_plan` 描述该格代表的动态过程。
其中所有 start/end 秒数均以所属 segment 的起点为 0 计算，而不是整集绝对时间。

### 7.3 `prompt_source.json`

自然语言 beat 必须绑定一个或多个 `information_point_id`。校验器据此检查：

- 所有批准信息点都进入提示词；
- 提示词没有擅自增加剧情；
- 动作、反应、对白和同期声保持原有因果顺序；
- 核心结果没有在翻译时被提前。

编译器忽略内部时序、信息点 ID 和规划阶段，只输出自然语言。

### 7.4 审查证据

现有 review 产物增加：

- `estimated_result_position`
- `longest_no_progress_seconds`
- `last_effective_change_before_end`
- `repeated_motion_risk`
- `audio_visual_causality`
- `upstream_owner`
- `issues`
- `suggestions`

每条建议必须说明插入阶段、可见变化、解决的空档、预计时间成本、连续性影响和
剧情影响。

## 8. 最终 Seedance 提示词

允许保留分镜外层范围，例如：

```text
分镜一｜00:00-00:09
```

禁止输出：

- “本镜前2秒”“随后2秒”“最后1秒”等镜内调度语言；
- `temporal_plan`、信息点 ID、结果比例和规划阶段；
- 独立声音区块；
- `@图片` 序号引用；
- 花括号、字幕、可读文字、Logo 或水印要求。

合格的画面内容使用自然因果表达：

```text
风势逐渐增强，帽檐连续颤动。菲比啾比一手压住帽子，突来的横风令他身体
失衡，帽子这才脱离头顶。帽子仍在前方低空翻滚，菲比啾比伸手追近却没有
够到，糯糯随即加入追赶；帽子擦过水洼边缘改变方向，最后越过右前景出画。
```

## 9. 项目内专业 Skill

新增：

```text
skills/seedance-motion-directing/
├── SKILL.md
├── references/
│   ├── professional-role-prompts.md
│   ├── dramaturgy-and-visible-action.md
│   ├── information-density.md
│   ├── dynamic-storyboard.md
│   ├── seedance-prompt-grammar.md
│   ├── audiovisual-causality.md
│   ├── review-rubric.md
│   ├── reference-prompt-analysis.md
│   └── source-attribution.md
├── examples/
│   ├── early-completion.md
│   ├── repetitive-motion.md
│   ├── intentional-hold.md
│   └── good-bad-pairs.md
└── scripts/
    └── lint_temporal_plan.py
```

`SKILL.md` 是薄入口，只负责触发条件、资源路由、标准流程和禁止事项。详细
知识按需从 references 加载。校验脚本只处理确定性规则，不替代专业语义审查。

`source-attribution.md` 区分：

1. 字节官方模型能力和示例；
2. OpenAI、Google、Anthropic 的 agent/prompt 设计原则；
3. 公开社区 Skill 的可迁移经验；
4. 本项目通过真实生成和验收形成的规则。

## 10. 专业子代理提示结构

所有相关任务包采用统一九段式说明：

1. 专业身份；
2. 任务目标；
3. 成功标准；
4. 权威输入；
5. 专业判断原则；
6. 工作流程；
7. 决策边界；
8. 禁止行为；
9. 输出契约与升级条件。

### 10.1 `segment_plan`

身份为短篇叙事节奏导演兼剪辑师。先评估整集内容负载，再规划动态段数、边界、
时长和信息点预算。不得平均分配时间，也不得通过新增未批准剧情填满时长。

### 10.2 `storyboard`

身份为动态分镜导演兼动作编排师。把每格设计为入口、演进、变化或受阻、结果、
出口的时间过程。情绪必须落在姿态、表情、视线、手部、距离或环境反馈上；运镜
必须由动作、视线、新信息或压力变化触发。

### 10.3 `seedance_prompt`

身份为 Seedance 视听提示词导演。只翻译已经批准的信息点，不重新编剧。按发生
顺序把动作、反应、对白、语气和同期声写成自然语言，禁止泄漏镜内秒数。

### 10.4 `seedance_review`

身份为独立成片节奏审查导演兼生成可行性审查员。只依据锁定正式产物和 Skill
规则判断，不接受创作代理自我解释。失败时先确定最上游责任阶段，再给候选修复。

## 11. 任务包绑定

相关 task packet 在现有 `role` 之外增加：

- `professional_identity`
- `skill_version`
- `skill_inputs`
- `skill_input_hashes`
- `professional_principles`
- `decision_rules`
- `forbidden_behaviors`
- `output_contract`

`stage-prepare` 把本次使用的 Skill 文件作为只读输入锁定，并记录 SHA-256。
创作代理和审查代理共享客观定义，但使用不同工作说明和输出契约。审查代理不得
读取创作代理的自评或隐藏推理。

## 12. 失败处理与用户决定

### 12.1 确定性失败

- `TEMPORAL_PLAN_INVALID`
- `DURATION_ALLOCATION_INVALID`
- `INFORMATION_POINT_UNBOUND`
- `EARLY_RESULT`
- `TAIL_DEAD_ZONE`
- `UNAUTHORIZED_STORY_CHANGE`
- `INTERNAL_TIMING_LEAKED`

确定性失败阻止 stage completion。

### 12.2 专业审查失败

专业审查判断信息点是否真实、动作是否推进、声音是否具有可见因果、停顿是否有
目的，以及建议是否改变剧本。结论为 `REVISE` 时阻止对应门禁。

### 12.3 候选建议

每个问题必须提供 2–3 个候选。系统不得自动选择，也不得把候选写入正式产物。

用户选择候选或提供自定义方案后，复用现有 `DECISION` artifact，记录并绑定：

- 问题 review artifact ID 与 SHA-256；
- 选择的 suggestion ID 或用户自定义内容；
- 允许修改的阶段和时长范围；
- 必须保持的入口状态、出口状态和剧情结果。

新版专业子代理任务包必须锁定该决定。决定只授权修订，不等于门禁批准。

### 12.4 回退层级

- 整集内容不足或过载 → `SCRIPT_GATE`
- 片段数量、边界或时长分配错误 → `segment_plan / SEGMENT_GATE`
- 格内动作演进错误 → `storyboard / STORYBOARD_GATE`
- 自然语言遗漏、顺序或翻译错误 → `seedance_prompt / STORYBOARD_GATE`

## 13. 失效范围

- 新版 script：使 segment、storyboard、prompt、review 和所有相关下游批准失效；
- 新版 segment plan：使相关 storyboard、prompt、review 和下游批准失效；
- 新版 storyboard：使对应 prompt、prompt review 和 `STORYBOARD_GATE` 失效；
- 新版 prompt：使 prompt review 和 `STORYBOARD_GATE` 失效；
- 仅生成新版 review：不得伪造正式内容变化，批准必须绑定当前内容和新版 review。

## 14. 文件职责

- `agent.md`：新增动态时长、专业 Skill、信息密度和禁止空镜补时规则；
- `ai_manga_workflow/services/segments.py`：整集时长预算、动态段数和 4–15 秒验证；
- `ai_manga_workflow/services/storyboards.py`：内部时序和信息点验证；
- `ai_manga_workflow/services/seedance_prompts.py`：绑定、编译和内部信息剥离；
- `ai_manga_workflow/services/stages.py`：任务契约、专业身份、Skill 哈希和
  `DECISION` 锁定；
- 现有 discussion、event、projection 和 approval 服务继续作为唯一事实系统。

不进行无关重构，不增加第二套状态管理，也不引入外部服务依赖。

## 15. 测试设计

### 15.1 单元测试

- 片段时长必须是 4–15 的整数；
- 全部片段时长之和必须等于已批准整集时长；
- 片段数量允许变化；
- 内部时序不得空档、重叠或越界；
- 信息点必须完整绑定到提示词 beat；
- 编译结果不得包含镜内秒数、信息点 ID 或规划阶段；
- 未经 `DECISION` 授权的剧情补充必须失败；
- Skill 输入和哈希缺失或变化时任务包必须失效。

### 15.2 回归案例

- 当前 s01 原方案必须触发提前完成、重复追跑和尾部信息不足；
- 修订后的 s01 必须通过；
- 有叙事目的的安静停顿必须通过；
- 纯风声、纯运镜或形容词冒充信息点必须失败；
- 对白超过自然可读时长必须失败；
- 内容不足却强行规划为 15 秒必须失败。

### 15.3 全流程测试

- 一集可以由不同数量、不同长度的片段组成，并精确合计 75 秒；
- 整集内容不足或过载时不能完成正式分段；
- 用户选择候选后产生版本化 `DECISION`，新版任务包锁定其 ID 与哈希；
- script、segment、storyboard 和 prompt 修订触发正确下游失效；
- 最终任务包仍只包含提示词、多宫格分镜和角色图。

## 16. 验收落地

1. 先完成底层功能与测试；
2. 用 `phibee-nuonu-chengdu-v2` 的原始 s01 作为只读已知失败回归样本；
3. 创建 `phibee-nuonu-chengdu-v3`，不覆盖 v2；
4. 复用仍有效的已批准角色图和场景素材；
5. 从整集内容负载评估和动态分段重新开始；
6. 所有门禁继续逐项获得用户批准；
7. 只对实际出现提前完成、循环、死区或其他失败的视频重新生成。

## 17. 参考依据

官方和行业资料：

- [Seedance 1.5 Pro 官方发布与提示示例](https://seed.bytedance.com/en/blog/sound-and-vision-all-in-one-take-the-official-release-of-seedance-1-5-pro)
- [Seedance 2.0 官方发布](https://seed.bytedance.com/en/blog/seedance-2-0-official-launch)
- [Adobe Firefly 视频提示指南](https://helpx.adobe.com/firefly/web/work-with-audio-and-video/work-with-video/writing-effective-text-prompts-for-video-generation.html)
- [Runway Gen-4 视频提示指南](https://help.runwayml.com/hc/en-us/articles/39789879462419-Gen-4-Video-Prompting-Guide)
- [Google Prompt Design](https://ai.google.dev/gemini-api/docs/prompting-strategies)
- [OpenAI Agent 构建指南](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/)
- [Anthropic Effective Context Engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [Anthropic Agent Evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)

社区资料只作为方法参考，不视为官方规范：

- [MapleShaw Seedance Prompt Skill](https://github.com/MapleShaw/seedance2.0-prompt-skill)
- [Serge Shima visual-skills](https://github.com/smixs/visual-skills)，CC BY 4.0，引用或衍生具体内容时保留署名
- 项目本地参考：`docs/references/seedance_official_reference.md`
- 项目本地参考：`docs/references/即梦视频模型创作手册整合 (1).md`
- 项目本地参考：`docs/references/丧尸清道夫作者分享提示词.docx`

## 18. 完成标准

本设计实施完成的判定条件为：

1. 动态片长和整集时长约束由测试覆盖；
2. s01 已知失败能够在生成提示词前被阻止；
3. 系统能给候选建议但不能自动修改正式剧情；
4. 用户决定被登记、哈希绑定并进入新版任务包；
5. 最终提示词没有镜内秒数但保留自然的动作推进；
6. 专业子代理任务包绑定项目内 Skill 版本与哈希；
7. 全部既有测试和新增测试通过；
8. 新版验收项目不覆盖旧项目和旧证据。
