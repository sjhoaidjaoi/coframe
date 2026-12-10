# 同幕 CoFrame Phase 07 端到端自动成片工程报告

2026-12-08，Asia/Shanghai

```text
PHASE_06_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_07_STATUS=OWNER_REVIEW_REQUIRED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

## 1. 结论

Phase 07 已形成可运行的核心原型：

```text
授权素材
  -> 多模态分析
  -> CoAlign
  -> EventGraph/v2
  -> 规则创作意图
  -> StoryOpt/v0.2
  -> StoryTimeline/v1
  -> StoryRenderPlan/v1
  -> MySQL TaskService + 独立 Worker
  -> FFmpeg H.264/AAC
  -> 完整音视频解码校验
  -> 本地 API/UI 播放与下载
```

真实执行不是预置时间线或预制 MP4：每次任务从指定 `MediaAsset`、提示词和
音乐请求开始，重新运行真实分析、对齐、事件图、StoryOpt 和 FFmpeg。

本报告只声明 Phase 07 批准的工程范围。自然独立多手机验证、真实用户满意度、
Android 正式页面和生产级渲染仍为未完成事项。

## 2. Phase 06 必要修复

负责人列出的反例已转为自动测试并关闭：

- 所有 `ConstraintKind` 使用统一逐项硬约束验证；
- 必须事件、必须内容、音频、音乐、字幕、画幅、时长和预算均基于实际选择；
- 独立时间线验证检查事件、候选、素材、源流、输出映射、转场、授权和重复；
- 明确硬切优先，多视角非零转场要求独立视角和可信参考区间交集；
- 裁剪变体只携带真实局部证据；
- 规则意图区分不要字幕、避免重复、时长上下限、必须保留和重点；
- 音乐与字幕绑定真实文件、摘要、流、`MediaAsset`、scope、授权版本和导出许可；
- 搜索区分可行、证明不可行、搜索耗尽、超时和无效；
- StoryOpt 发布 `coframe.storyopt/v0.2`，原 v0.1 和归档保留。

详见 [Phase 06 入场修复 R2](phase-06-entry-repair-r2.md)。

## 3. 自动剪辑编排

新增 MySQL `0011_phase070`：

- `auto_edit_runs` 保存父任务、素材、提示词、阶段、进度、子任务/结果身份、
  错误、授权和阶段耗时；
- `story_render_runs` 保存不可变 RenderPlan、来源授权、输出摘要、完整验证和耗时。

Worker 任务类型：

- `AUTO_EDIT`；
- `STORY_RENDER`。

父任务每次只推进当前阶段，子任务未完成时以不消耗重试预算的
`AUTO_EDIT_WAITING` 协调退避释放租约。没有嵌套等待占满 Worker。

已实际验证：

- 阶段依赖推进；
- 父任务进度；
- 新 TaskService 实例继续读取 MySQL 状态并恢复执行；
- 相同请求去重为同一任务；
- 父/子任务取消；
- 失败保存；
- Worker 租约和心跳；
- 最终模板结果发布。

## 4. 可执行渲染计划

`StoryRenderPlan/v1` 从独立验证通过的 `StoryTimeline/v1` 构建，并记录：

- 实际素材、源 SHA-256、视频/音频流索引；
- 精确源区间、输出时间、输出帧号和总帧数；
- 横屏 `1280×720` 或竖屏 `720×1280`；
- 硬切、叠化、淡黑和实际重叠帧；
- 原声、静音、授权音乐、音量、淡入淡出和语音期间音乐下降；
- 授权 ASR 字幕、待确认标记和固定样式；
- 自然、暖色、冷色和黑白固定滤镜；
- 授权引用、支持/不支持能力和量化误差。

SQUARE 明确返回不支持，不会自动改成横屏。字幕不足一帧时只在所属片段内扩展
到最小可见帧，最终视频仍以量化后的输出帧网格为准。

## 5. FFmpeg 真实执行

实际实现：

- 精确源裁剪、CFR/VFR 处理、非零首 PTS、旋转、SAR 和统一画布；
- 极短片段、连续转场、不同输入帧率、缺失音轨和音视频时长不一致；
- H.264 `yuv420p` 和 AAC 48 kHz stereo；
- 硬切 concat、`xfade` 叠化/淡黑和音轨 `acrossfade`；
- 源原声、无音源静音、授权音乐、音量、淡入淡出、sidechain ducking 和 limiter；
- ASS 字幕安全转义、已审查 Noto Sans CJK SC 字体和许可；
- 禁用无音频计划中未连接的 `[aout]` 分支；
- 暂存、原子发布、输出上限、取消、超时和完整解码验证。

字体：

```text
license=OFL-1.1
sha256=2c76254f6fc379fddfce0a7e84fb5385bb135d3e399294f6ee8b6680d0365b74b
```

## 6. 真实自动成片实验

实验材料来自已审查的合法公开工程衍生件，并明确标记为
`REAL_PUBLIC_ENGINEERING_DERIVATIVES`，不是独立手机自然采集。

| 实验 | 实际输出 | 片段 | 转场 | 色彩 | 音频/字幕 |
| --- | --- | ---: | --- | --- | --- |
| A 旅游横屏 | 26.1 秒，783 帧，1280×720 | 24 | 17 硬切 + 6 淡黑 | 暖色 | 原声 + 项目自产音乐 |
| B 校园竖屏 | 44.7 秒，1341 帧，720×1280 | 36 | 35 硬切 | 冷色 | 原声，41 条授权字幕，无音乐 |
| C 轻快高光 | 21.3 秒，639 帧，1280×720 | 16 | 15 硬切 | 暖色 | 原声 + 音乐 |
| C 舒缓回顾 | 26.066667 秒，782 帧，1280×720 | 22 | 16 硬切 + 5 淡黑 | 冷色 | 原声 + 音乐 |
| 叠化控制 | 15.666667 秒，470 帧，1280×720 | 12 | 1 硬切 + 10 真实叠化 | 自然 | 原声 |

C 两组使用完全相同的输入素材集合，输出 SHA-256、镜头数量、顺序、时长、
转场、色彩和音频参数不同，证明意图进入算法和成片，而非只修改文件名。

全部 MP4 记录：

- 文件存在、大小、SHA-256；
- H.264、AAC、分辨率、帧率、实际帧数和音频样本数；
- 完整视频/音频解码；
- 首尾和转场附近帧；
- 字幕实际可见帧；
- 实际音频统计。

本机播放/审查 MP4：

| 文件 | SHA-256 |
| --- | --- |
| `experiment-a-travel.mp4` | `f2e089dc3f98d94e81e63f136f5af3959a1f5dddcbd2fbfa4f139f286a014845` |
| `experiment-b-campus.mp4` | `600749c7432eb7de568d1e305f6e771c7f4d44b540ab55302343683dd9928d8c` |
| `experiment-c-fast.mp4` | `ee35fbca2438cb2593b1661c0de23c26d427e9402ab26ce93eddb9fbd331d5ce` |
| `experiment-c-calm.mp4` | `88ad14d6b3b243530ff7bcc6ee3d7032083c3fc1eca3893af059567a5dba0227` |
| `transition-dissolve-control.mp4` | `a717bbd8600c3a107a8370165b23a5edb17bb69578bb326df863d784d1e9916e` |

MP4 仅保存在 `.tools/phase-07/review/`，不进入公共 ZIP。

公共脱敏证据：

- [实验证据](evidence/phase-07/experiments.json)；
- [效果对照](evidence/phase-07/effect-controls.json)；
- [验证摘要](evidence/phase-07/verification.json)。

## 7. 同源效果可观察性

为避免用不同素材的差异冒充效果证据，另行从同一源镜头渲染控制组：

| Preset | 500 ms RGB 均值 | 结果 |
| --- | --- | --- |
| NATURAL | 103.445, 103.757, 105.516 | 基准 |
| WARM | 101.889, 101.981, 98.506 | 红/绿相对蓝升高 |
| COOL | 99.365, 103.744, 105.454 | 蓝相对红升高 |
| MONO | 100.382, 100.382, 100.382 | 三通道完全相等 |

同一 2 秒镜头的音频对照：

| 条件 | PCM SHA-256 | RMS | Peak |
| --- | --- | --- | --- |
| 仅原声 | `060e2e1fb877773394d27a5f8cf01e57de4f54f5e7b443e3c64aa482af93f7c5` | -22.146 dBFS | -6.681 dBFS |
| 原声 + 音乐、ducking、limiter | `1639fe9165950fe0c1507ff1a0034280d92d9b96aa12473f7bfa35becb669f45` | -21.974 dBFS | -7.197 dBFS |

PCM 摘要不同，差异 RMS 为 `-35.449 dBFS`。这证明音乐混音实际进入输出，
不证明音乐审美或用户满意度。

## 8. 授权、安全与撤回

- 提交、Worker checkpoint、发布和成片读取重新验证当前素材授权；
- 音乐必须是当前版本清单中的真实文件，摘要、音频流、`MediaAsset`、
  scope、衍生和导出许可一致；
- 发布时重新锁定 StoryOpt、EventGraph、CoAlign、FeatureBundle、字幕和音乐依赖；
- 只读身份复核使用不取行锁的验证路径，发布继续使用 `lock=True`；
- 音乐撤回后，已发布成片读取返回
  `403 STORYOPT_MUSIC_NOT_AUTHORIZED`；
- 逻辑失效与物理删除分开；已下载副本不能承诺远程删除；
- API 仅 loopback，拒绝非本机 Host、跨域 Origin 和生产环境；
- FFmpeg 使用固定参数数组、`file` 协议白名单、路径边界、超时和资源限制；
- 公共材料不包含访问令牌、密码、完整私人路径、原始音频转写或人脸身份。

## 9. 实际回归

| 检查 | 结果 |
| --- | --- |
| 全仓非 MySQL | 664 passed，1 既有受控媒体 skipped，0 failed |
| Phase 06/07 MySQL/Worker/API | 2 passed，0 failed |
| Ruff | 退出 0 |
| Mypy strict | 238 个配置源文件通过 |
| Alembic test | `0011_phase070 (head)`，无 schema drift |
| Alembic development | `0011_phase070 (head)`，无 schema drift |
| 真实自动成片 | 5 个 MP4 完整校验 |
| 同源效果控制 | 4 个视觉 + 2 个音频输出完整校验 |

原始 JUnit、脱敏 JUnit、原始/脱敏 SHA-256 和失败重跑记录由审查包清单记录。
历史 Worker/MySQL 模块隔离方式不被表述为“单个 pytest 进程的完整历史 MySQL
套件通过”。

## 10. 统一缺陷登记

[统一登记](phase-03-1-2-4-deferred-issues.json) 当前：

```text
issues=123
P0=0
P1=61
P2=52
P3=10
CLOSED=75
nonclosed=48
```

Phase 07 新复现并修复的 P1：

- `PHASE07-MUSIC-READ-LOCK-01`：音乐读取复核与 Worker 授权锁重入；
- `PHASE07-EMPTY-AUDIO-FILTER-01`：无音轨计划生成未连接 FFmpeg 音频输出。

未关闭项包括自然多手机、生产渲染、真实用户研究、正式许可、Android
播放和后续 Project 权限工作，没有被伪装成 Phase 07 已通过。

## 11. 限制

- 没有自然独立多手机同事件素材。
- 没有独立人工叙事质量真值或真实用户满意度。
- 项目自产测试音乐不是商业音乐库。
- 公开视频衍生件不冒充手机原件。
- Android Media3 成片播放为 `NOT_RUN`。
- FFmpeg/H.264/AAC 正式发行审计为 `OPEN`。
- 生产级渲染、高级效果、多轨编辑和分享属于 Phase 09/10/11。
- NumPy RGB/PCM 统计为工程可观察性证据，不是审美评价。

## 12. 审查材料

- [Phase 06 入场修复](phase-06-entry-repair-r2.md)
- [Phase 07 状态](phase-07-status.json)
- [Phase 08 门禁](phase-08-next-stage-gate.md)
- [自动剪辑与渲染 ADR](../adr/012-phase-07-auto-edit-and-executable-render.md)
- 公共审查 ZIP：`.tools/phase-07-auto-edit/Phase-07-Auto-Edit-review.zip`
- 最终 SHA-256：同目录 `.zip.sha256`
- 归档清单：[phase-07-archive-release.json](phase-07-archive-release.json)

公共 ZIP 不包含 MP4、原始/私有媒体、字体二进制、模型权重、密钥和私人转写。

最终状态：

```text
PHASE_07_STATUS=OWNER_REVIEW_REQUIRED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```
