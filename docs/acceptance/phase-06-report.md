# 同幕 CoFrame Phase 06 StoryOpt 工程报告

2026-12-07，Asia/Shanghai

> **2026-12-08 状态覆盖：** 负责人条件授权后的必要入场修复已完成，StoryOpt
> 发布 `coframe.storyopt/v0.2`，原 v0.1 与公共归档保持。负责人实际指出的
> 硬约束、时间线身份、转场、多视角、裁剪证据、意图、音乐授权和搜索状态
> 反例均已关闭，Phase 06 更新为 `PASS_WITH_APPROVED_SCOPE`，并据此执行
> Phase 07。详见 [必要入场修复 R2](phase-06-entry-repair-r2.md)。

```text
PHASE_05_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_06_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_07_AUTHORIZATION=APPROVED
```

## 1. Phase 05 入场修复

Phase 05 负责人提出的六类必要正确性问题以及发布依赖风险已实际复现、修复和
回归：

- 同源不同时间片段不再因文件身份被列为重复；
- 同源重叠、显式衍生和跨源视觉近重复分开；
- 重复组阻止单链传递误合并，并按源身份计算真实独立视角；
- 增量入口在等价证明前使用全量安全回退；
- CoAlign 有效源支持范围外不再外推精确时间；
- Worker 使用局部音频锚点、ASR、关键帧和质量窗口；
- EventGraph v1 保留，新增 StoryOpt-ready v2 候选；
- 评测器失败、无预测和漏关联不再得到满分；
- 发布事务重新锁定 EventGraph、CoAlign、FeatureBundle、prior graph 和授权。

EventGraph 补丁版本为 `coframe.eventgraph/v0.1.1`，原 v0.1、归档和实验保留。
详见 [Phase 05 入场修复](phase-05-entry-repair-r1.md)。

## 2. 意图理解

规则解析器支持中英文时长、主题、风格、叙事模式、画幅、重点/排除内容、
原声、音乐、字幕、转场和滤镜偏好，并输出：

- 可验证硬约束；
- 软偏好；
- 未指定字段；
- 冲突；
- 澄清问题；
- 规则/模型版本和降级原因。

没有 API key 时规则解析器仍可工作。授权文本模型输出必须有
`CreationIntent` JSON 和允许字段；非法 JSON、未知字段或 schema 错误会被拒绝。

## 3. StoryOpt 算法

`coframe.storyopt/v0.1` 实现：

- EventGraph/v2 候选到精确裁剪候选；
- 授权、排除、目标时长、音乐和字幕预检；
- 事件级 Beam Search；
- 目标时长方向约束的边际补足；
- 相关度、质量、事件覆盖、多样性、多视角互补、重复惩罚和节奏目标；
- 时间顺序、主题、旅行回顾、活动记录和高光集锦排序；
- 多视角只在同一 `EXACT_SYNC` 分量且有可信独立视角时声明；
- 结构化视频、原声、音乐、字幕、滤镜和转场计划；
- 硬约束失败原因、调整建议、入选理由和未选理由；
- 独立时间线验证器。

算法没有证明全局最优，结果明确标记 `HEURISTIC_APPROXIMATION`、
`model_scope=REDUCED` 和 `optimality_proven=false`。

## 4. 时间线与预览

`StoryTimeline/v1` 保存 canonical 微秒、源区间、输出区间、稳定 clip ID、
转场重叠、源音频流、音乐、字幕、滤镜、EventGraph/授权依赖和解释。

Phase 02 渲染预览只把当前可执行能力投影为硬切和源音频；音乐、字幕、滤镜和
非零转场明确为后续阶段。实际预览结果：

- 1280×720，H.264 `yuv420p`，AAC 48 kHz stereo；
- 612 帧，20.4 秒；
- 完整视频/音频解码、帧数、采样数和 SHA-256 校验通过；
- 输出摘要 `fd188fed6bfb0ce18c9a8ef093379ea15c893e59acd715e6983b46e6384e7a0f`。

MP4 含公开工程衍生素材，只保留在本机 `.tools`，不进入公共审查 ZIP。

## 5. MySQL、Worker 与 API

新增 Alembic `0010_phase060`：

- `storyopt_runs`；
- `storyopt_dependencies`；
- `storyopt_timeline_clips`。

`STORY_OPT` 已接入统一 TaskInput、TaskService、Worker、结果身份、进度、取消、
租约、失败和发布版本。

只读 API：

- detail；
- timeline；
- clips；
- reasons；
- unmet；
- visualization。

API 仅 loopback、JSON、来源摘要和大小限制，发布后每次读取重新验证
EventGraph、CoAlign、FeatureBundle、特征版本和授权。

## 6. 真实工程闭环

使用三个公开工程衍生件：

- 10 秒公开视频重编码；
- 同源 2 秒起点 8 秒变体；
- 无关 10 秒公开片段。

真实链路结果：

- StoryOpt 状态：`FEASIBLE`；
- 片段：6；
- 结构化时间线：18.65 秒；
- 6 个只读 API 全部 200；
- 预览 MP4 已完整验证；
- 撤回 Event-A 视觉分析授权后，EventGraph 和 StoryOpt API 均 404。

最新证据：

- [真实时间线](evidence/phase-06/real-timeline.json)
- [预览渲染](evidence/phase-06/preview-render.json)
- [诊断 HTML](evidence/phase-06/storyopt-diagnostic.html)
- [MySQL JUnit](evidence/phase-06/phase05-phase06-mysql.junit.xml)

## 7. 基线与消融

15 个受控创作场景覆盖 30 秒旅行、60 秒校园、轻快 vlog、重点事件、排除内容、
原声、无音轨、无合法音乐、重复、多视角、未知时间、目标不可满足、冲突、
模型不可用和授权撤回。

结果：

- 11 个场景生成合法时间线；
- 4 个场景按预期不可行并给出原因；
- 无重复补时长、无虚构音乐、无伪造原声、无伪造事件顺序。

公平基线：

- 原始顺序；
- 均匀采样；
- 质量 Top-K；
- 相关度 Top-K；
- 固定模板；
- 无事件覆盖约束。

消融覆盖事件覆盖、相关度、重复惩罚、多视角和节奏。详见
[受控实验](evidence/phase-06/storyopt-experiments.json)。

## 8. 测试

- StoryOpt/EventGraph/评测器/契约定向测试：43 passed。
- 全仓非 MySQL：654 passed、1 skipped、0 failed；原始 JUnit
  [full-nonmysql.junit.xml](evidence/phase-06/full-nonmysql.junit.xml)。
- MySQL/Worker/API EventGraph 与 StoryOpt：2 passed；原始 JUnit
  [phase05-phase06-mysql.junit.xml](evidence/phase-06/phase05-phase06-mysql.junit.xml)。
- Ruff：通过。
- mypy strict：225 个配置源文件通过。
- Alembic：`0010_phase060 (head)`，`alembic check` 无 drift。

跳过项为既有受控媒体访问限制，不是本轮失败。FastAPI TestClient 仅产生
`httpx` 弃用 warning。

## 9. 未完成与限制

- 没有真实用户满意度实验。
- 没有独立人工叙事质量 Ground Truth。
- 自然手机多人事件图准确率仍无数据。
- Beam Search 是启发式，不证明全局最优。
- LLM 直接时间线基线因无授权模型/密钥为 `NOT_RUN`。
- 无内置授权商业音乐库。
- 正式音乐、字幕、滤镜和非零转场渲染属于 Phase 07/11。
- Android StoryOpt 产品页面属于 Phase 09。
- 完整非破坏编辑和固定片段属于 Phase 10。

## 10. 结论

Phase 06 原审查状态为 `OWNER_REVIEW_REQUIRED`。负责人条件授权后的必要修复
已完成，当前状态为 `PASS_WITH_APPROVED_SCOPE`，Phase 07 已按授权执行。

集中公共审查包位于
`.tools/phase-06-storyopt/Phase-06-StoryOpt-review.zip`，最终 SHA-256 以同目录
`.zip.sha256` 和 [公共归档清单](phase-06-archive-release.json)为准。
公共包包含脱敏 JUnit、源码、契约、文档、受控实验、真实时间线和预览验证 JSON，
不包含原始媒体、MP4、私人转写、密钥或本机用户路径。

