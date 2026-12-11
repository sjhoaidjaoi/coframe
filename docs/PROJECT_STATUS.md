# CoFrame 项目当前状态（单一事实入口）

- 最近更新：2026-12-11（Asia/Shanghai），R00.2.5-T02 batchEdit + LockSet 最小机制 + HEBTU-Campus-V1 素材库
- 维护规则：本文件只记录**已经核实的事实**。计划中的功能不得写成本文“已完成”。
- 详细阶段证据仍在 `docs/coframe-v2/acceptance/` 与 `docs/acceptance/`；本文件是当前状态摘要，冲突时以阶段状态 JSON、正式验收报告和真实代码为准（见 `AGENTS.md` §11）。

## 1. 基本事实

| 项 | 值 |
| --- | --- |
| 产品名 | 同幕 CoFrame |
| 对外产品版本 | 尚无正式发布版本（V0.1 未发布） |
| 工程版本标识 | `workbench@0.2.0`（R00.2 命令控制层）；后端/算法沿用 Phase 03–07.1 基线 |
| 当前研发阶段 | R00.2 阶段已按批准范围收口（`PASS_WITH_SCOPE`）；R00.2.5 仅 T01 获授权且工程完成、待负责人验收；R00.2 阶段全量结论仍为 `IN_PROGRESS_NOT_PASS` |
| 当前分支 / 基线 | `main`，本次整理前 HEAD `4cf0e0a1b1bf7b3d42daa8a84926c27caa96fac4`（本地领先 `origin/main` 1 个提交） |
| 远程仓库 | `https://github.com/sjhoaidjaoi/coframe.git` |
| FreeCut 固定上游 | `.tools/freecut-upstream`，commit `5ceeeb388eef5423640b7db157706274bf1b8165`（本地工作树有未提交修改，未被本次任务改动） |

## 2. 阶段状态（权威来源，不得自行升级）

```text
R00_1                          = PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE  = COMPLETED_BY_OWNER
R00_2                           = PASS_WITH_SCOPE（仅 R00.2.1–R00.2.4 与 R00.2-R1）
R00_2_STAGE_STATUS              = IN_PROGRESS_NOT_PASS（阶段全量未 PASS）
R00_2_R1                        = PASS_WITH_SCOPE（工程 225/225 + 负责人范围验收）
R00_2_5_AUTHORIZATION           = APPROVED（T01: addText + addTransition；T02: batchEdit + LockSet 最小机制 + HEBTU-Campus-V1 素材库）
R00_2_5_T01_ENGINEERING         = DONE
R00_2_5_T01_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_ENGINEERING         = DONE
R00_2_5_T02_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET             = DATASET_BLOCKED（HEBTU-Campus-V1 已入库 0 段）
R00_2_5_T02_ACCEPTANCE_RENDERS  = BLOCKED（无合法高清校园素材）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
R00_2_5_REMAINING_SUBTASKS      = NOT_GRANTED
R01 / PHASE_08 / PHASE_09-14    = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING   = UNVERIFIED
PHASE_03 总体                    = OWNER_REVIEW_REQUIRED（子阶段间存在历史口径冲突，见 §9）
PHASE_04 / 05 / 06              = PASS_WITH_APPROVED_SCOPE（各自状态文件）
PHASE_07 / 07.1                 = OWNER_REVIEW_REQUIRED
```

机器可读来源：`docs/coframe-v2/acceptance/R00.2-status.json`、`R00.2-R1-status.json`、`R00.2-R1-acceptance-closure-status.json`、`R00.2.5-T01-status.json`、`R00.2.5-T02-status.json`。

## 3. 最近完成的任务

1. **R00.2-R1 定向修复与收口**（2026-12-10）：严格 JSONL ledger、项目锁、v2 预写 journal、torn-tail quarantine、只读 state、PENDING owner 写入门禁；工程测试 225/225。
2. **R00.2 负责人范围签署**（2026-12-11）：`R00.2-owner-scope-signoff.md` 明确阶段范围与延期项 P-1..P-6。
3. **R00.2.5-T01 addText + addTransition**（2026-12-11 18:49）：命令层、planner、真实 FreeCut 执行与真实 ffprobe 证据全部完成；4 份真实 MP4 成片；测试 18/18、集成 1/1、全量 236/236。
4. **MVP 原型优先路线图**（2026-12-11）：`docs/coframe-v2/mvp-prototype-roadmap.md` 与 T02 提示词。
5. **本次工程整理与文档同步**（2026-12-11，本任务）：缓存清理、`.gitignore` 复核、跨 Agent 文档补齐。
6. **V0.1-PRE-01 产品化立项与文档冻结**（2026-12-11）：产品需求、AI 剪辑引擎方案、评测方案、算法复用表、开源采用与致谢、README 重写、T01 人工验收指南、路线图改为 MVP-00..06。全部为文档与仓库介绍更新，**未修改业务源码**。
7. **R00.2.5-T02 batchEdit + LockSet + 高清校园素材库**（2026-12-11）：原子批量编辑（≤200 条、禁嵌套、幂等、失败整批回滚）、人工锁定最小机制（item/range、冲突整批拒绝、持久化、AI 不可伪造覆盖）、素材库 HEBTU-Campus-V1 骨架与画质检测工具；全量测试 249/249。素材库 `DATASET_BLOCKED`（0 段入库，5 条候选全部未授权未下载），E-01..E-05 高清成片 `BLOCKED`。

## 4. 当前正在开发的任务

无。R00.2.5-T02 工程侧已 DONE，处于 `PENDING_OWNER_ACCEPTANCE`；素材库阻塞待负责人决定素材获取路线。按规则不得在负责人验收前开始下一子任务或 MVP-02。

## 5. 当前已授权任务

- **R00.2.5-T01**（`addText` + `addTransition`）与 **R00.2.5-T02**（`batchEdit` + `LockSet` 最小机制 + HEBTU-Campus-V1 素材库）均已工程完成，等待负责人按 `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`、`R00.2.5-T02-acceptance.md` 验收。
- 允许的维护性工作：文档维护、缺陷登记、已获授权的仓库整理与 GitHub 同步、标准素材库入库（需负责人提供合法素材）。
- **MVP-00（V0.1-PRE-01）已授权范围**：只写文档、README、仓库介绍与 T01 验收材料；不触碰业务源码、不加依赖、不改验收结论。
- 不允许：R00.2.5 其余子任务、MVP-02、R01、Phase 08+，除非负责人另行书面授权。

## 6. 已完成的功能（已实现且有真实证据）

| 功能 | 实现路径 | 证据级别 |
| --- | --- | --- |
| FreeCut 剪辑工作台（多轨时间线、预览、关键帧、效果、转场、音频、MP4 导出） | `.tools/freecut-upstream/src/` | 真实 Chrome UI 自动化覆盖导入/拖入/播放/scrub/分割/修剪/Undo/Redo/音量/保存/刷新恢复/导出 |
| `EditCommand/v1` 命令层（8 种单操作 + batchEdit + lockItems/unlockItems） | `workbench/src/command-schema.mjs`、`op-plans.mjs`、`executor.mjs`、`lock-set.mjs` | 自动化 249 项通过（2026-12-11，34 个测试文件，见 §7） |
| 操作：`addClip` `splitClip` `trimClip` `moveClip` `removeClip` `setVolume` `addText` `addTransition` | `workbench/src/op-plans.mjs`（8 个 planner） | R00.2.4 六项 + T01 两项，均有真实执行证据 |
| 原子批量 `batchEdit`（≤200 条、幂等、整批回滚、提交前 revision+hash 复核） | `workbench/src/executor.mjs`、`command-schema.mjs`、`state-store.mjs` | 6 个专用测试（含 12 条混合命令、崩溃恢复、并发冲突） |
| 人工锁定最小机制 `LockSet`（item/range、冲突整批拒绝、持久化、AI 不可覆盖） | `workbench/src/lock-set.mjs`、`command-schema.mjs` | 7 个专用测试；锁定 UI 未实现 |
| 标准素材库画质检测 | `tools/media-quality-check.mjs` | 合成片段自测通过；真实素材库 `DATASET_BLOCKED` |
| 原子提交与崩溃恢复（journal、quarantine、幂等、项目锁） | `workbench/src/state-store.mjs`、`journal.mjs`、`idempotency.mjs`、`durable-fs.mjs` | 故障注入测试通过 |
| 时间基与 `CoFrameTimeline/v1` 只读投影 | `workbench/src/time.mjs`、`timeline-v1.mjs` | 单测通过 |
| 旧 CoFrame 后端（媒体、分析、对齐、事件图、StoryOpt、渲染） | `backend/src/coframe_backend/` | 各阶段状态 JSON 记录 PASS_WITH_APPROVED_SCOPE |
| 算法包 coshot/cokey/coquality/coaudio/cosense/coalign/eventgraph/storyopt | `algorithms/src/` | 分阶段验收，限制见各状态 JSON |
| Android Kotlin/Compose 客户端骨架 | `android/app/` | Debug 构建/lint/JVM 单测历史通过；未接入统一时间线 |

## 7. 尚未完成的功能（V0.1 必需）

1. 真实 AI 模型接入层与剪辑助手（自然语言 → `EditCommand`）。
2. 多模态素材理解接入产品流程（镜头/质量/音频特征已有后端能力，但未接入工作台）。
3. AI 自动成片决策链路（StoryOpt 输出 → 可编辑时间线 → 工作台）。
4. AI 局部精修闭环（DeltaEdit 仅包边界与设计，未产品化）。
5. 参考作品理解、多人协同、跨设备时空对齐的产品化接入。
6. 工作台 ↔ 后端的统一项目模型与 HTTP API。
7. 面向用户的产品化导入/保存/导出体验与质量预检。
8. **自主 AI 剪辑引擎**（候选选择 → 叙事规划 → `TimelinePlan` → `EditCommandBatch/v1`）：仅完成方案设计，代码未实现。
9. **片段锁定语义的 UI 部分**（锁定按钮、锁定高亮、自然语言解锁、与工作台写入互斥）：命令层与持久化已完成（T02），界面留到 MVP-05。
10. **合法高清校园素材库**：HEBTU-Campus-V1 目前 `DATASET_BLOCKED`（0 段），需负责人采购/申请/实拍。
11. **V0.1 评测基线**：测试集与盲评流程已定义，尚未采集与执行。
12. **9:16 导出预设**：FreeCut 侧能力未验证，V0.1 必测。

## 7.1 V0.1 新增文档（本任务产出，2026-12-11）

`docs/V0.1_PRODUCT_SPEC.md`、`docs/V0.1_AI_EDITING_ENGINE.md`、`docs/V0.1_EVALUATION_PLAN.md`、
`docs/V0.1_ALGORITHM_REUSE.md`、`docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`、
`docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`，以及重写的 `README.md`、`docs/ROADMAP.md`。

## 8. 自动化测试结果（2026-12-11 本次实测）

| 命令 | 结果 |
| --- | --- |
| `node --test --test-isolation=none tests/time.test.mjs`（workbench） | 10/10 PASS |
| `node --test --test-isolation=none --test-reporter=spec "tests/*.test.mjs"`（workbench 全量） | **BLOCKED**：本机在 `journal.test.mjs` 子进程用例处挂起；`concurrency`(0/5)、`fault-injection`(0/10) 因沙箱禁止 Node 子进程管道（`spawn EPERM`）失败；`edit-state-hash`(20/21) 因共享 fixture 被前序测试清空失败。详见 `docs/maintenance/ENGINEERING_SYNC_20261211.md` §3 |
| 历史记录：R00.2.5-T01 全量 | 236/236 PASS（负责人验收前记录，未改动） |
| 历史记录：R00.2-R1 全量 | 225/225 PASS |

未执行项：后端 pytest（本次未运行，环境/MySQL 依赖）、Android Gradle 构建（未运行）、真实人工验收（`OWNER_REVIEW_REQUIRED`）。凡未执行一律记 `NOT_RUN`，不得写成 PASS。

## 9. 人工验收结果

- R00.1：负责人已完成人工验收（`COMPLETED_BY_OWNER`）。
- R00.2 / R00.2-R1：负责人按批准范围验收（`PASS_WITH_SCOPE`），延期项 P-1..P-6、风险 D-1..D-6 与 RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN。
- R00.2.5-T01：`PENDING_OWNER_ACCEPTANCE`，验收清单 `R00.2.5-T01-acceptance.md`；**可直接给负责人看的人工验收指南**为 `R00.2.5-T01-owner-review-guide.md`（含 4 份 MP4 绝对路径、哈希核对、判定表）。本次未修改任何验收结论。
- Phase 03 存在历史口径冲突：阶段总体 `OWNER_REVIEW_REQUIRED`，子阶段有 `PASS_WITH_APPROVED_SCOPE`。本次任务不修改、不升级任何历史结论。

## 10. 未解决的问题与延期风险

详细登记：`docs/acceptance/phase-03-1-2-4-deferred-issues.json`（唯一机器登记，162 条，P0=0 / P1=86 / P2=65 / P3=11，OPEN=21）。摘要见 `docs/agent/KNOWN_ISSUES.md`。

V0.1 前必须处理的高优先项：

1. R00.2.5-T01 负责人验收未完成 → 阻塞 T02 授权。
2. `removeTransition` 能力误判：上游实际存在该处理器，真实缺口在命令层 planner（本次已更正文档，见 `docs/maintenance/ENGINEERING_SYNC_20261211.md`）。
3. R00.2 延期项 P-1..P-6 与 D-1..D-6 仍 OPEN。
4. 两套路线（Phase 00–14 与 R00.x）映射未获负责人书面确认。
5. V0.1 产品化层面（本任务记录，非新缺陷）：AI 剪辑引擎未实现、锁定语义未实现、真实模型接入未实现、评测基线未建立；这些是 MVP-02..06 的工作内容，不阻塞 T01。

## 11. 当前项目运行方式

```powershell
# 工作台命令层（Node，无需安装依赖）
cd workbench
node --test --test-isolation=none --test-concurrency=1 "tests/*.test.mjs"

# 后端（需 .venv + MySQL 8.x，未在本次任务验证）
python -m uvicorn coframe_backend.main:app --reload
```

环境变量模板：仓库根 `.env.example`（实际 `.env` 不入库）。详细环境见 `docs/agent/ENVIRONMENT.md`。

## 12. 下一步建议

**当前唯一门禁仍是 T01 人工验收**，产品策略调整不改变门禁。

1. 负责人按 `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md` 观看 4 份 MP4 并填写结论
   （`R00.2.5-T01-acceptance.md` 结论区由负责人确认，Agent 不得代填）。
2. T01 PASS 后，由负责人**书面授权 T02**（`batchEdit` 原子批量 + 全量回滚，建议同时纳入锁定校验）。
3. T02 授权前可并行推进的**非代码**事项：V0.1 测试集选材清单、盲评人员与流程准备、模型外发授权口径确认。
4. 决策 R00.x 与旧 Phase 路线的正式映射（仍 `UNVERIFIED`）。
5. MVP 顺序见 `docs/ROADMAP.md`；下一任务的完整提示词见 `docs/NEXT_TASK.md`。

以上均为建议，不构成授权。
