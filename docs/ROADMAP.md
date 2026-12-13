# CoFrame 研发路线图（V0.1 产品化版）

- 更新日期：2026-12-13（MVP-02.1 单视频理解闭环工程完成；真实模型 D 阶段等待负责人决策）
- 本文件是**当前有效路线**。
- 历史 Phase 路线（`docs/agent/ROADMAP.md`、`docs/11-development-roadmap.md`）与 R00.x 路线
  （`docs/coframe-v2/roadmap.md`）作为历史事实保留，**不得删除或改写**；
  两者与 Phase 08 的映射仍为 `UNVERIFIED`。
- 本文件取代 2026-12-11 早先的“MVP-01 编辑工具层收尾”版本；旧编号语义已作废，
  避免与历史 R00.x 命名混淆。

## 1. 策略

**可用产品原型优先 → 真实用户体验 → 功能扩展 → 功能优化 → 自主核心算法深化 → 完整竞赛产品。**

- 复用优先：FreeCut 工作台、`EditCommand/v1` 命令层、算法包、渲染能力。
- 不重复开发、不为潜在问题提前大重构。
- 优先打通 `AI 素材理解 → 自动剪辑 → 可编辑时间线 → 局部精修 → 导出` 闭环。
- 不降低数据安全、真实运行、可撤销、人工审核要求。
- 不按日期倒推；每个里程碑以“真实跑通用户闭环 + 可复现证据”为验收标准。

产品范围与验收标准见 [V0.1 产品规格](V0.1_PRODUCT_SPEC.md)，
引擎方案见 [V0.1 AI 剪辑引擎](V0.1_AI_EDITING_ENGINE.md)，
评测口径见 [V0.1 评测方案](V0.1_EVALUATION_PLAN.md)。

## 2. 路线总览

| 里程碑 | 目标 | 当前状态 |
| --- | --- | --- |
| MVP-00 | 产品需求、开源治理、当前验收准备 | `IN_PROGRESS`（本次交付） |
| MVP-01 | 原子批量编辑与可靠执行 | `IN_PROGRESS`（T02-R2 工程完成、负责人 2026-12-12 人工验收 `PASS_WITH_NOTES`；待独立复核；素材库 `DATASET_BLOCKED`） |
| MVP-02 | 真实 AI 模型接入与产品 API | `IN_PROGRESS`（仅 MVP-02.1 获授权；A/B/C/E/F 完成，D BLOCKED，G 人工 PENDING；02.2+ 未授权） |
| MVP-03 | 多模态素材理解与分析整合 | `NOT_STARTED`（算法已存在，未接入） |
| MVP-04 | 自主 AI 剪辑引擎 | `NOT_STARTED`（StoryOpt 未编译到时间线） |
| MVP-05 | 人工审核、自然语言局部修改、手动精修 | `NOT_STARTED` |
| MVP-06 | 智能质量复核、渲染与端到端闭环 | `NOT_STARTED` |
| V0.1 | 真实可用原型 | `NOT_STARTED` |
| V0.2 | 成片质量与能力深化 | 计划 |
| V1.0 | 完整竞赛版本 | 计划 |

## 3. 各阶段输入 / 输出 / 测试 / 验收

> 通用要求：每个阶段结束必须产出（1）真实测试记录（命令、环境、时间、退出码、数量、失败原因、证据路径）+
> （2）功能矩阵更新 +（3）已知问题更新 +（4）交接文档更新。阶段结论只能由负责人书面确认。

### MVP-00 产品需求、开源治理与当前验收准备

- **前置**：无（当前阶段）
- **输入**：现有代码、算法、验收证据、开源依赖现状
- **输出**：
  - `docs/V0.1_PRODUCT_SPEC.md`
  - `docs/V0.1_AI_EDITING_ENGINE.md`
  - `docs/V0.1_EVALUATION_PLAN.md`
  - `docs/V0.1_ALGORITHM_REUSE.md`
  - `docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`
  - 更新后的 `README.md`、本路线图与状态文档
  - R00.2.5-T01 人工验收指南（不改变验收结论）
- **测试**：文档一致性检查（路径/版本/哈希与真实来源核对）；`scripts/check_docs.ps1`
- **验收**：负责人确认文档可用；T01 四份 MP4 进入人工验收；开源分类无“未集成写成已采用”
- **禁止**：修改业务源码、宣布 T01 通过、提交上游修改

### MVP-01 原子批量编辑与可靠执行

- **前置**：R00.2.5-T01 负责人 PASS + 负责人书面授权 T02
- **输入**：`EditCommand/v1`、`batchEdit` 设计、T01 证据
- **输出**：
  - `batchEdit`：原子批量、全量回滚、部分失败不落盘
  - `removeTransition` planner、`setTransform`/`addEffect`（按授权）
  - **锁定校验**：`LockSet` 与 `LOCKED_RANGE_CONFLICT`（V0.1 硬需求，建议在 T02 一并落地）
  - 前端批量选中与撤销接入
- **测试**：单元（planner/校验/回滚）+ 集成（并发、崩溃恢复、锁定冲突）+ 真实渲染对照
- **验收**：负责人确认批量编辑可用、失败零残留、锁定不可被 AI 命令触碰；`PENDING_MANUAL` 明确列出

#### 当前进展（2026-12-12 R2：工程 DONE + 负责人人工验收 PASS_WITH_NOTES，待独立复核）

- 已完成：`batchEdit`（上限 200 条、一次 preflight、失败整批回滚）、幂等重放、`CONCURRENT_MODIFICATION` 复核、
  `lockItems`/`unlockItems` 与 `LOCKED_RANGE_CONFLICT`（item/range 两类，持久化 `edit-state.json`）。
- R1：`workbench/src/principal.mjs` 可信人类权限边界（ai|owner 双通道，owner-grant 绑定命令摘要 + nonce + 120 s TTL，
  owner key 0600 且在仓库外）、`sourcePassThrough` 阻断伪造权限字段、真实子进程崩溃恢复
  （`--fault-at after-journal --fault-mode exit` → exit 137 → fresh-process recover）、批次回滚字节/业务态证据、
  真实工作台开工程/手动删段/UI 导出闭环。
- R2：删除固定恢复确认字符串，AI CLI `recover`/`migrate` 在规划前 fail-closed；新增
  `workbench/src/recovery-authorization.mjs`（owner HMAC-SHA256 + plan 摘要/workspace/projectId/action/nonce/TTL 绑定 +
  追加式恢复审计），`coframe-owner-console.mjs recover` 为唯一恢复写入口，`coframe-recover.mjs` 严格只读；
  Windows ACL 实测记为 `LOCAL_TRUSTED_OPERATOR_ONLY`。
- 测试：workbench 全量 **271/271 PASS**（0 skip，exit 0，57921.3843 ms，日志
  `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`）；新增 11 项恢复授权测试。
- 验收：负责人 2026-12-12 观看 T02-R1 5 份视频并实际操作真实工作台（打开/播放/拖动/检查/编辑/保存/刷新重开/导出），
  结论 `PASS_WITH_NOTES`（细则见 `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` §11）。
- 素材：HEBTU-Campus-V1 仍 `DATASET_BLOCKED`（5 份原件 389.26 s，均低于 1080p，3 份带抖音水印，0/8 段入库）；
  五份 720p 成片仅本地功能验收，非高清演示件。
- 未实现：锁定 UI（MVP-05）、前端批量选中与撤销接入；`moveClip` 仍不校验重叠；导出 worker 在本机回退主线程。
- 本节不改变任何阶段授权状态：R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`；MVP-02 仅 02.1 获直接授权，02.2+ 未授权。

### MVP-02 真实 AI 模型接入与产品 API

- **前置**：MVP-01 验收
- **输入**：模型网关设计（引擎文档 §4）、外发授权策略
- **输出**：provider 抽象（可切换/可降级/超时重试、prompt 版本化、JSON Schema 校验、
  缓存、审计、脱敏）、项目级 API、自然语言 → 结构化意图
- **测试**：契约测试、失败注入（超时/限流/非法 JSON）、无网络兜底、隐私开关默认关闭
- **验收**：无阻断性隐私问题；模型失败不破坏工程；审计可追溯

#### 当前进展（2026-12-13 MVP-02.1：本地闭环完成，真实模型待决策）

- 已完成：`CoFrameClipUnderstanding/v1` 契约、FFprobe/FFmpeg 本地镜头/关键帧/质量/音频分析、独立持久化与源哈希失效、
  可替换 OpenAI-compatible Provider（超时/取消/重试/请求 ID/结构校验/错误分类）、默认外发关闭、FreeCut 右侧只读理解面板。
- 测试：新增 33 项，全量 **345/345 PASS**（0 fail/skip，exit 0，315273.5309 ms）；真实 Chrome UI 与真实 FFmpeg。
- 阻塞：D 阶段无负责人批准的供应商/模型 ID/端点/专用 Key/授权素材；`REAL_MODEL_TEST=NOT_RUN`，不得伪造。
- 下一步：负责人按 `docs/coframe-v2/mvp-02.1/MVP-02.1-MODEL-PROVIDER-ASSESSMENT.md` 决策后，才接一个真实模型；
  完成 D 再做 G 人工验收。阶段不宣布 PASS，不合并 `main`，不进入 MVP-02.2。

### MVP-03 多模态素材理解与分析整合

- **前置**：MVP-02 验收
- **输入**：coshot/cokey/coquality/coaudio/cosense/coalign 现有输出
- **输出**：`AnalysisBundle/v1` 落库 + Worker 任务 + 工作台素材面板（镜头可看、质量标签、
  语音要点、跨设备分组）
- **测试**：单素材端到端、20 素材批量、失败隔离与重跑、幂等
- **验收**：导入 5–20 段真实素材后，工作台能看到镜头/关键帧/质量/音频摘要且可解释

### MVP-04 自主 AI 剪辑引擎

- **前置**：MVP-03 验收
- **输入**：`AnalysisBundle` + `CreativeBrief` + StoryOpt/候选排序
- **输出**：`NarrativeDirective` → `StoryPlan/v1` → `TimelinePlan` → `EditCommandBatch/v1` →
  一次 `batchEdit` 生成真实可编辑时间线（含镜头理由与被拒候选）
- **测试**：12 套素材端到端；时长 ±2s；锁定冲突必拒；失败可诊断；同一输入 deterministic
- **验收**：生成结果是可编辑工程，不是 MP4；负责人抽检 3 套认可“可用初剪”

### MVP-05 人工审核、自然语言局部修改与手动精修

- **前置**：MVP-04 验收
- **输入**：审核视图、`DeltaEdit` 研究产物
- **输出**：接受/拒绝/部分接受、锁定 UI、自然语言局部修改（`ModificationRequest`）、
  修改失败解释、接受记录持久化
- **测试**：60 条修改任务成功率 ≥70%；锁定片段保持率 100%；拒绝/撤销可恢复
- **验收**：用户能看懂 AI 为什么这样剪，并能在不重建工程的前提下改坏/改好一段

### MVP-06 智能质量复核、渲染与端到端闭环

- **前置**：MVP-05 验收
- **输入**：QC 检查项、渲染管线
- **输出**：低清预览 → QC 报告（镜头衔接/重复/节奏/字幕/音乐/技术）→ 局部重规划 →
  最终 1080p 导出（16:9 + 9:16）
- **测试**：12 套素材全链路；技术失败 0；导出可复现；9:16 单独验证
- **验收**：负责人可独立完成“导入 → AI 初剪 → 审核 → 局部修改 → 导出”无需开发者介入

### V0.1 真实可用原型

- **前置**：MVP-00..06 全部验收
- **输出**：可安装/可运行的 V0.1、完整文档、盲评报告、已知问题清单、许可证合规
- **验收**：`V0.1_PRODUCT_SPEC.md` §10 的 AC-01..AC-10 全部 PASS 或书面豁免

### V0.2 能力与质量深化

- 更细节奏控制、更多转场/效果、模板与风格、长视频稳定性、性能优化、质量预检增强。
- 验收：在 V0.1 测试集上盲评分数提升，且无回归。

### V1.0 完整竞赛版本

- Android 端到端、多人协同、规模化评测、开源与许可完整合规、真实用户试用。
- 验收：竞赛/发布口径由负责人另行制定。

## 4. 与已完成阶段的映射（不重复安排）

| 历史成果 | 覆盖 | 处理 |
| --- | --- | --- |
| FreeCut 工作台 + 手动编辑 + 导出 | MVP-01 基础 | 已完成，不重做 |
| `EditCommand/v1` 8 planner | MVP-01 主体 | 已完成；MVP-01 只补批量、锁定与缺失 planner |
| R00.2-R1 原子提交/恢复/journal | MVP-01/MVP-06 数据安全 | 已完成，不重做 |
| 旧后端 media/analysis/alignment/eventgraph/storyopt/storyrender | MVP-03/04 | 已实现，缺“接入工作台 + 编译到命令” |
| coshot/cokey/coquality/coaudio/cosense/coalign 算法包 | MVP-03 | 已实现并有测试，不重写 |
| Android 骨架 | V1.0 | 骨架完成，功能未接 |

## 5. 阶段门禁

1. 未获授权不得跨里程碑并行开工。
2. **当前门禁**：R00.2.5-T01 与 T02-R1 已由负责人 2026-12-12 完成人工验收并归档为 `PASS_WITH_NOTES`（不升级 PASS）；
   T02-R2 恢复权限修复待负责人与 ChatGPT 独立复核；T02 素材库 `DATASET_BLOCKED`（5 份原件均低于 1080p）。
   R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`；MVP-02、R00.2.5 其余子任务、R01、Phase 08 均未授权，`main` 合并未授权。
3. 独立复核通过后，需负责人**书面授权 MVP-02**，才可开始模型接入业务代码。
4. Agent 只能声明“工程完成”，不得声明“阶段 PASS”。
5. 任何里程碑若发现“靠假数据/mock 才能演示”，立即降级为 `BLOCKED` 并记录。

## 6. 明确的非目标（当前）

- 不重构 FreeCut 内部架构、不替换技术栈、不换底座、不迁移数据库。
- 不做微服务、不引入 Redis/图数据库。
- 不做 4K/HDR/多机位实时协作/生成式配乐/TTS/社交/支付/直播/文生视频。
- 不为“参考开源项目”而新增依赖；新增依赖必须证明对成片质量有实际贡献。
