# 同幕 CoFrame Phase 07.1 高质量智能剪辑工程报告

2026-12-08，Asia/Shanghai

```text
PHASE_07_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_1_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

## 1. 结论

Phase 07.1 已根据负责人真实观看反馈实际修改叙事、镜头选择、节奏、转场、
调色、动态效果、标题、音乐和成片质量检查，并生成四部新版可播放 MP4。

新版不是只输出报告或时间线，也不是对旧 MP4 换文件名。最终工程链真实运行：

```text
公开授权原始视频
  -> 分析与局部证据
  -> CoAlign / EventGraph
  -> 规则意图
  -> StoryNarrativePlan
  -> StoryOpt v0.3.2
  -> StoryRenderPlan
  -> Worker + Render v2.1
  -> 音视频完整验证 + 轻量质量检查
  -> 本地负责人审查页面
```

人工观看结论仍为空。工程质量检查通过不等于负责人 `PASS`。

## 2. 旧版真实问题

详细诊断见 [原成片质量诊断](phase-07-1-diagnosis.md)。

| 指标 | Phase 07 旧版 | Phase 07.1 新版 |
| --- | ---: | ---: |
| 旅游片段 | 24 | 10 |
| 旅游中位镜头 | 1.2s | 3.2s |
| 旅游 `<1.2s` 比例 | 29.17% | 0% |
| 轻快片段 | 16 | 8 |
| 轻快 `<1.2s` 比例 | 43.75% | 0% |
| 舒缓片段 | 22 | 6 |
| 舒缓中位镜头 | 1.2s | 4.8s |
| 舒缓 `<1.2s` 比例 | 31.82% | 0% |

旧版旅游主要使用 `FADE` 而非叠化，滤镜较弱，没有故事包装；新版使用 9 个
真实 `DISSOLVE`、增强暖色、4 个文字层、开场推入和结尾推出。

## 3. 高质量测试数据

### 旅行

使用 `commons-hoian-market.webm` 的同一条 CC0 原始录像中的三个连续窗口：

- 市场入口；
- 市场行走与人物活动；
- 蔬果和鱼类摊位。

三个资产共享同一原始来源，不是三台独立设备。原始录像音轨为静音，因此
“保留原声”的真实结果是静音源加音乐，不伪造现场声音。

### 校园

使用两份公共领域活动视频：

- U.S. Army Global Apsan Campus；
- U.S. Navy UMGC Commencement。

两者不是同一次活动，画面带原始机构水印/字幕。字幕使用本地 ASR，低可信
结果保留“待确认”标记；文字准确率仍有明确缺口。

### 音乐

新增两首项目自产、确定性编排音乐：

| 音乐 | 估计 BPM | 节拍置信度 | 许可 |
| --- | ---: | ---: | --- |
| `music-light-v2` | 117.188 | 0.947 | `PROJECT_OWNED_COMPOSITION_V1` |
| `music-calm-v2` | 72.115 | 0.937 | `PROJECT_OWNED_COMPOSITION_V1` |

音乐包含鼓/打击、和弦、低音、旋律和段落能量变化，不再使用单个持续正弦测试音。
输出清单使用编码后的真实容器时长，绑定 SHA-256、MediaAsset、音频流、导出和撤回。

## 4. 算法与视听增强

StoryOpt `v0.3.2`：

- 内容价值、技术质量、信息密度、重点匹配、意义声音和风险惩罚；
- 景别代理、动作完整度、事件连续性和突兀切换；
- 低价值道路/等待/静止画面惩罚；
- 风格最小时长与目标镜头长度；
- 最终时长按转场后的有效时长计算；
- 开场、环境、展开、活动/情绪高光和收束；
- 轻快、舒缓、电影感、纪录片不同节奏；
- 音乐 BPM、节拍、重拍和能量；
- 搜索仍为启发式，不宣称全局最优。

Render `v2.1`：

- 更明显的暖色/冷色/自然/黑白固定映射；
- 硬切、真实叠化、淡黑和音轨交叉淡化；
- 开场 `PUSH_IN`、高光推入、结尾 `PUSH_OUT`；
- 片头、章节和收尾文字层；
- 原声、静音、音乐、语音下降音、limiter 和最终响度归一；
- 黑场、冻结、极短镜头和响度质量报告。

## 5. 实际新版 MP4

| 成片 | 时长/帧数 | 片段 | 转场 | 效果 | SHA-256 |
| --- | --- | ---: | --- | --- | --- |
| 市场旅行 | 27.566667s / 827 | 10 | 9 叠化 | 暖色、2 推拉、4 文字层 | `3076675f0c79cf4fe3e29c069ab6e772db098ab0b020c577fdc31b8971bf3e12` |
| 轻快高光 | 29.133333s / 874 | 8 | 7 硬切 | 暖色、2 推拉 | `553fbc4b403fbe36512a7a31bab970ff1982428254cd5c4bd7da30daf004e1eb` |
| 舒缓回顾 | 28.000000s / 840 | 6 | 5 叠化 | 冷色、2 推拉 | `deb7cd988ed43e40427f3566a933ed4bb7b5572641fa6c20789bdc73e90e6a2e` |
| 校园竖屏 | 40.366667s / 1211 | 10 | 8 硬切 + 1 叠化 | 冷色、2 推拉、13 字幕 | `69e462544b4fffcd6baafa8d421af6cb986c6be02a7ebd72d94f20a14ff8893a` |

本地路径：

- `.tools/phase-07-1/review/phase071-market-travel.mp4`
- `.tools/phase-07-1/review/phase071-market-fast.mp4`
- `.tools/phase-07-1/review/phase071-market-calm.mp4`
- `.tools/phase-07-1/review/phase071-campus.mp4`

四部均通过 H.264/AAC、1280×720 或 720×1280、完整音视频解码、实际帧数、
采样数和 SHA-256 校验。工程质量报告均为 `PASS`，无超短片段、黑场或长冻结。

## 6. 旧版/新版和风格对照

原 Phase 07 旅游素材的相同提示词在新规则下为 `INFEASIBLE`：

- 原始要求约 28 秒；
- 三段旧素材总源时长约 28 秒；
- 1.5 秒实用镜头和叠化预留后不足 26 秒下限；
- 旧版使用大量 0.0667s 片段与紧凑边界达到 26.1 秒。

新版没有通过重复内容、冻结画面或伪造源文件强凑时长，而是记录真实不可行原因。
新版高质量旅行使用主题连贯的独立 120 秒市场素材窗口生成 27.57 秒成片。

同素材、同目标时长的轻快/舒缓对照：

- 轻快：8 片段，中位 3.15s，7 硬切，暖色，轻快音乐；
- 舒缓：6 片段，中位 4.8s，5 叠化，冷色，舒缓音乐；
- 两版输入素材集合一致、输出 SHA-256 不同。

## 7. 音频真实对照

市场原始视频音轨实测为静音。使用同一最终 RenderPlan 生成仅原声控制片：

| 条件 | RMS | 峰值 | PCM |
| --- | ---: | ---: | --- |
| 最终原声 + 音乐 | -17.979 dBFS | -1.961 dBFS | `42d565…c1bc` |
| 仅原声 | 静音 | 静音 | `90c86f…1328` |

PCM 不同，差异 RMS 为 `-17.979 dBFS`。这证明音乐真实进入输出；不能证明音乐
审美一定令负责人满意。

控制证据：`.tools/phase-07-1/review/phase071-audio-control.json`。

## 8. 工程正确性修复

Phase 07.1 新复现并修复：

- 旧候选保留过短补时长变体；
- 搜索按转场前时长计算；
- 音乐清单变化时父/子任务错误复用；
- StoryRender 身份未包含渲染版本；
- 同 attempt 的失败 RenderRun 无法幂等恢复；
- 质量检查把音频滤镜当视频滤镜；
- “叠化与硬切结合”被解析为硬切；
- Worker 未预期算法错误只停留在 RUNNING；
- AutoInput 未绑定当前音乐清单；
- 发布前后音乐、算法、渲染版本一致性。

最新统一缺陷登记：132 项，P0 为 0，81 项关闭，51 项非关闭；负责人观看质量项
保持 `OPEN`，字幕质量与自然多设备数据如实保留。

## 9. 回归

| 检查 | 结果 |
| --- | --- |
| 全仓非 MySQL | 670 passed，1 skipped，0 failed |
| StoryOpt/EventGraph targeted | 31 passed |
| 真实 MySQL/Worker/API | 1 passed，68.91s |
| Ruff | PASS |
| Mypy strict | 240 个源码文件通过 |
| Alembic test/development | `0011_phase070`，无 schema drift |
| 新成片 | 4/4 FULLY_VALIDATED |
| 音频控制 | FULLY_VALIDATED，混合与原声 PCM 不同 |

原始和脱敏 JUnit、哈希与失败重跑原因由公共包清单记录。

## 10. 人工审查

入口：`.tools/phase-07-1/review/owner-review/index.html`

页面支持播放/暂停/拖动/音量和全屏：

- 5 段原始素材参考；
- 原 Phase 07 四部旧版；
- Phase 07.1 四部新版；
- 轻快/舒缓对照；
- 每部联系表、转场前中后、波形、字幕截图和质量报告；
- 负责人结论和自由反馈只写入浏览器本地存储，无自动 PASS。

## 11. 限制

- 负责人尚未观看 Phase 07.1 成片，主观质量仍为 `PENDING_REVIEW`。
- 旅行材料来自同一条公开录像，不是同一活动多手机独立拍摄。
- 校园字幕仍有明显低置信 ASR 错误。
- 没有独立人工参考成片或 Ground Truth。
- 技术评分和观众指标不能替代真实用户满意度。
- Android Media3、生产级渲染、高级稳定/变速和完整分享仍属后续阶段。
- FFmpeg/H.264/AAC 正式发行许可审计仍为 `OPEN`。

## 12. 最终状态

```text
PHASE_07_1_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW
PHASE_08_AUTHORIZATION=NOT_GRANTED
```
