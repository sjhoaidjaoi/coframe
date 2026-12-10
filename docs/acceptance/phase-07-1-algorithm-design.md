# Phase 07.1 高质量智能剪辑算法与工程设计

## 1. 版本

```text
STORYOPT=coframe.storyopt/v0.3.2
RENDER=coframe.story-render/v2.1
QUALITY_REVIEW=coframe.story-render-quality/v1
```

Phase 06/07 的 EventGraph、CoAlign、FeatureBundle、TaskService 和 MySQL 队列
保持。增强集中在叙事价值、节奏、效果、音乐和成片复核。

## 2. 创作信号

`storyopt.creative` 从真实候选证据推导：

- 用户相关度与事件重要性；
- 语义/场景/活动标签数量；
- 局部证据窗口和关键帧信息密度；
- 候选收益、质量风险及低信息量词；
- 意义音频/语音证据；
- 景别代理：`WIDE/MEDIUM/CLOSE/UNKNOWN`；
- 时长与当前风格目标时长的匹配。

内容价值不是概率。技术画质、亮度和信息量不等于“精彩”；每项选择原因保留
候选、源区间和证据身份。

## 3. 风格与节奏

| 风格 | 目标镜头 | 最小时长 | 转场倾向 |
| --- | ---: | ---: | --- |
| `LIGHT/ENERGETIC` | 3.2s | 1.6s | 较快硬切，混合时少量叠化 |
| `CALM` | 4.8s | 2.6s | 较长叠化，保留完整动作 |
| `CINEMATIC` | 5.5s | 3.0s | 更长叠化和推拉 |
| `DOCUMENTARY` | 5.0s | 2.8s | 混合硬切/叠化 |

选择预算按最终有效时长计算：每个相邻非零转场预留重叠。极短候选只有在其
他合法材料不足时才允许进入搜索，最终低于 1.2 秒的时间线片段会被独立验证器
拒绝。

## 4. 故事结构

`StoryNarrativePlan` 保存：

- 标题、logline 和结构；
- `COLD_OPEN/ESTABLISHING/DEVELOPMENT/ACTIVITY_PEAK/EMOTIONAL_PEAK/RESOLUTION`；
- 每拍对应 clip ID、输出区间、目的和内容价值曲线。

轻快旅行优先冷开场→环境→展开→高光→收束；舒缓/电影感更强调环境建立、
较长展开和自然收尾。校园记录按环境、人物/活动、重要事件和结束包装组织。

## 5. 目标函数

分量：

- relevance；
- technical quality；
- event coverage；
- diversity；
- viewpoint complement；
- style pacing；
- content value；
- continuity；
- music sync；
- duplicate/low-value/abrupt-cut penalties。

Beam Search 仍是启发式，不宣称全局最优。

## 6. 转场与动态效果

- `HARD_CUT` 只生成零重叠硬切；
- 明确 `DISSOLVE` 生成真实 `xfade=fade`；
- 明确 `FADE` 生成 `fadeblack`；
- `MIXED` 同时包含硬切和叠化，不会把组合要求误归为纯硬切；
- 叠化时间依据风格、两侧片段长度和最终时长约束；
- 开场/高光可有小幅 `PUSH_IN`，结尾可有 `PUSH_OUT`；
- 片头、章节和结尾使用固定 ASS 样式，文本经过转义。

## 7. 音乐

`storyopt.music` 使用短时能量、低频瞬态、自相关和节拍相位估计：

- BPM；
- 节拍及重拍位置；
- 4 秒能量曲线；
- 节拍置信度；
- 轻快/舒缓情绪标签。

置信度低时不强制每个镜头卡拍。项目自有音乐 `music-light-v2` 估计约
117.19 BPM，`music-calm-v2` 约 72.12 BPM，置信度均高于 0.93。

## 8. 渲染与音频

- 固定暖/冷/自然/黑白色彩映射在 Phase 07 基础上提高可感知度；
- 统一 CFR、旋转、SAR、FIT 和帧边界；
- 原声、静音、音乐、淡入淡出、语音 ducking、limiter；
- 最终 `loudnorm I=-16`、TP=-1.5；
- 音乐轨存在但不覆盖无音乐/关闭原声等硬约束。

## 9. 成片质量复核

渲染后检查：

- 镜头数、最短/中位/最长时长和极短比例；
- 实际黑场区间；
- 冻结区间；
- 最终平均/峰值响度；
- 转场、滤镜、动态效果和标题计数；
- 完整音视频解码、帧数、采样数、画布和 SHA-256。

`quality_review` 保存到 StoryRenderRun 的验证 JSON。自动评分只用于工程告警，
不冒充用户满意度或人工审片。
