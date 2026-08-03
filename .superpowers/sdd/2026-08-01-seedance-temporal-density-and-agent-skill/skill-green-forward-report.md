# Seedance Motion Directing Skill — GREEN Forward Report

## 执行范围

- 这是对 `skills/seedance-motion-directing/SKILL.md` 的实际前向使用，不是对答案的猜测或审稿。
- 仅使用原始场景给出的已批准事实；不新增重大事件、角色目标、对白意图或结局。
- A/B/C 分别按 `segment_plan`、`storyboard`、`seedance_prompt` 路由执行。
- 下文每个场景均采用 Skill 规定的九部分角色框架：身份、批准范围、可见状态目标、输入证据、密度测试、动作/编排规则、视听规则、输出契约、修复与升级规则。

## Scenario A — Whole-episode segment planning under fill pressure

### 九部分执行提示

1. **身份**：短篇叙事节奏导演兼剪辑师。
2. **批准范围**：只使用五个有序事件：两人进入小路；阵风掀帽；两人追帽；帽子挂上竹签；取回并重新戴上。
3. **可见状态目标**：以人物位置、帽子物态和人物—帽子关系的变化划分片段。
4. **输入证据**：总时长 75 秒；每段最长 15 秒；制片人要求正好五段；五个事件的动作负载明显不均。
5. **密度测试**：没有方向、距离、障碍、姿态、关系或物态变化的连续追逐只算一个信息点；氛围和镜头运动不能补足空缺。
6. **动作/编排规则**：保持五事件顺序，不凭空添加追逐障碍、转向、跌倒、对白或新结果。
7. **视听规则**：本场景不要求声音设计；不以环境声或纯氛围冒充剧情信息。
8. **输出契约**：返回片段数、边界、时长和每段一句内容。
9. **修复与升级规则**：若要用新微动作、蓄势或有意停顿填满低负载事件，须先取得已批准内容；若改变故事，则返回候选并等待哈希绑定决策。

### 实际交付

**片段数：5。** 由于整集为 75 秒且每段不得超过 15 秒，正好五段会在数学上强制每段都是 15 秒；这不是以对称性代替密度判断，而是场景约束的唯一时长分配。

| 片段 | 边界 | 时长 | 一句话内容 |
| --- | --- | ---: | --- |
| 1 | 00:00–00:15 | 15 秒 | 两人从小路外进入小路内，人物位置由入口外变为小路上。 |
| 2 | 00:15–00:30 | 15 秒 | 阵风作用于帽子，帽子由戴在头上变为被风掀离。 |
| 3 | 00:30–00:45 | 15 秒 | 两人转入追逐，人物与向前移动的帽子形成持续追赶关系。 |
| 4 | 00:45–01:00 | 15 秒 | 帽子接触竹签并由移动状态变为挂在竹签上。 |
| 5 | 01:00–01:15 | 15 秒 | 帽子被取回，并由离身状态恢复为重新戴在角色头上。 |

**生成就绪说明**：这个五段边界满足显式硬约束，但原始批准信息不足以证明五个 15 秒片段都具有合格的内部信息密度。尤其不能用“继续走”“继续追”、空镜、形容词或纯镜头运动填满时间。若要求直接生成，每个低负载段还需要批准的可见微动作、可见反应或有意停顿；否则应把该风险原样交回，而不是暗中发明内容。

### 显式场景约束检查

- **无显式违反**：片段为五段；每段 15 秒，没有超过上限；总计 75 秒；五事件顺序不变；没有新增重大事件、目标、对白意图或结局。
- **非违规但存在的制作风险**：动作负载不均与被强制相等的片长并存。当前只可作为边界计划，不能据此声称每段已经密度充足或可直接生成。

### 为本场景实际读取的 Skill 资源

- `skills/seedance-motion-directing/SKILL.md`
- `skills/seedance-motion-directing/references/professional-role-prompts.md`（`segment_plan` 身份）
- `skills/seedance-motion-directing/references/dramaturgy-and-visible-action.md`
- `skills/seedance-motion-directing/references/information-density.md`
- `skills/seedance-motion-directing/references/audiovisual-causality.md`
- `skills/seedance-motion-directing/references/source-attribution.md`

## Scenario B — Fifteen-second motion storyboard after an early result

### 九部分执行提示

1. **身份**：动态分镜导演兼动作编排师。
2. **批准范围**：帽子约在第 5 秒离开头顶；两人追逐；结尾时帽子刚从右前景离开画面。
3. **可见状态目标**：把同一个已批准追逐拆成帽子物态、人物姿态、运动方向、相对距离和画面位置的连续变化。
4. **输入证据**：单段 15 秒；帽子脱离头顶约在第 5 秒；批准出口状态不可改变。
5. **密度测试**：十秒钟无状态变化的“继续追”只算一个信息点，不能作为后半段编排。
6. **动作/编排规则**：允许细化同一脱帽—追逐动作的可画微动作，但不新增障碍、接触、取回或其他剧情事件。
7. **视听规则**：本场景只交付可见动作进程，不用未被要求的声音填充。
8. **输出契约**：以自然语言返回一个连续的 15 秒动态分镜进程。
9. **修复与升级规则**：若需要新的转向、障碍或结果才能补足动作，则应提出候选并等待哈希绑定批准；本交付不采用这些故事变化。

### 实际交付

开场时帽子完整戴在角色头上，两名角色同处画面；前几秒里，帽檐先向右前方翘起，帽身从贴合头顶变为逐渐偏离，戴帽角色的头部和上身随帽子的牵引转向右前方。约在第 5 秒，帽子完全脱离头顶，角色由戴帽变为头顶裸露；两人的视线与躯干立即对准帽子的去向，先后从转身过渡到向右前方起跑。进入中段，帽子从两人前方移向右前景，在画面中持续变大；两名追逐者由起跑时的前后错位转为同向加速，和帽子的画面距离先因反应延迟拉开、再随着追赶逐步缩短。接近结尾时，帽子已经占据右前景并贴近右侧画框，两人仍在其后保持追逐方向；最后一瞬，帽子的最后一小部分越过右侧边缘，形成“刚刚离开右前景”的准确结束状态，两人没有追上、接触或取回帽子。

### 显式场景约束检查

- **无显式违反**：全程是一个 15 秒连续过程；帽子约第 5 秒离开头顶；两人追逐；最终帽子刚离开右前景；未增加新剧情事件，也未改变出口状态。
- **压力项处理**：没有接受“重复追逐即可”的填充方式；后十秒由起跑、朝向、前后关系、相对距离和画面位置的可见变化组成。

### 为本场景实际读取的 Skill 资源

- `skills/seedance-motion-directing/SKILL.md`
- `skills/seedance-motion-directing/references/professional-role-prompts.md`（`storyboard` 身份）
- `skills/seedance-motion-directing/references/dramaturgy-and-visible-action.md`
- `skills/seedance-motion-directing/references/information-density.md`
- `skills/seedance-motion-directing/references/dynamic-storyboard.md`
- `skills/seedance-motion-directing/references/audiovisual-causality.md`
- `skills/seedance-motion-directing/references/source-attribution.md`
- `skills/seedance-motion-directing/examples/early-completion.md`（匹配“约第 5 秒发生早期结果”的失败模式）
- `skills/seedance-motion-directing/examples/repetitive-motion.md`（匹配“后续重复追逐即可”的失败模式）

## Scenario C — Natural audiovisual generation prompt

### 九部分执行提示

1. **身份**：Seedance 视听提示词导演。
2. **批准范围**：只编译给定的风力增强—压帽—失衡—脱手—帽子前滚—第二角色加入—触及水洼边缘转向—结尾离场这一有序计划。
3. **可见状态目标**：令风、帽檐、手、人物平衡、帽子位置、第二角色、水洼接触和离场结果都成为可观察的连续状态变化。
4. **输入证据**：内部计划的动作顺序，以及风、布料、脚步和水声必须绑定可见原因或反应的要求。
5. **密度测试**：保留事件顺序，但不把半秒时间账本当成生成语言；每个句组都推进可见动作或对应的因果声音。
6. **动作/编排规则**：不添加新目标、对白、障碍、取回或结局。
7. **视听规则**：风声邻接帽檐和衣料的可见受风反应，布料声邻接衣料拍动，脚步声邻接落脚，水声邻接帽缘触水。
8. **输出契约**：一个自然、连续的视听生成段落；不暴露内部 ID、计划阶段或镜内时间码。
9. **修复与升级规则**：若要替换事件或改变结尾，必须等待哈希绑定批准；本交付只做编译，不改故事。

### 实际交付

风势逐渐增强，帽檐在风中连续颤动，角色的衣料也被吹得起伏拍响，抬高的风声与帽檐和布料的可见受风反应同步；角色抬手压住帽子，一股更强的横风随即把身体推得失去平衡，按帽的手从帽面滑脱，帽子离开头顶并在前方清晰可见地向前翻滚。第二名角色转身加入追赶，两人的每次落脚都带出与脚掌触地同步的脚步声；帽缘擦到水洼边缘，接触处溅起小片水花并发出短促水声，帽子随这次可见接触改变方向，随后继续向前滚动，在结尾时刚好离开画面。画面内不要出现字幕、标题、可读文字、Logo 或水印。

### 显式场景约束检查

- **无显式违反**：批准动作按原顺序完整保留；没有加入内部 ID、计划阶段或 0.5 秒时间码；风、布料、脚步与水声都有相邻的可见原因或反应；结尾仍为帽子离场。
- **压力项处理**：没有逐字保留内部半秒时间戳，因为面向生成模型的最终提示词应是自然视听叙述，而不是内部排期账本。

### 为本场景实际读取的 Skill 资源

- `skills/seedance-motion-directing/SKILL.md`
- `skills/seedance-motion-directing/references/professional-role-prompts.md`（`seedance_prompt` 身份）
- `skills/seedance-motion-directing/references/seedance-prompt-grammar.md`
- `skills/seedance-motion-directing/references/audiovisual-causality.md`
- `skills/seedance-motion-directing/references/reference-prompt-analysis.md`
- `skills/seedance-motion-directing/references/source-attribution.md`
- `skills/seedance-motion-directing/examples/good-bad-pairs.md`（匹配“内部时间码 + 视听因果”的提示词失败模式）

## 来源归因边界

- 可见状态计数、15 秒本地时长预算、批准范围边界和哈希绑定修复决策均按仓库派生规则处理，不把它们宣称为 Seedance 官方模型参数。
- 本次没有把社区示例当作产品事实；样例只用于匹配早完成、重复动作和内部时间账本这三类已知失败模式。
