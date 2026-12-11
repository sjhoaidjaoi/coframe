# CoFrame 跨 Agent 交接文档

更新日期：2026-12-11（V0.1-PRE-01 产品化文档冻结后更新）
读者：从未接触本项目的新 Agent / 新会话 / ChatGPT。
读完后你应当能：说明项目背景、启动项目、找到关键代码、判断真实进度、遵守规范、知道下一步做什么。

> **本次（V0.1-PRE-01）只新增/更新文档与仓库介绍，未修改任何业务源码，未改变任何验收结论。**
> 新增：`docs/V0.1_PRODUCT_SPEC.md`、`V0.1_AI_EDITING_ENGINE.md`、`V0.1_EVALUATION_PLAN.md`、
> `V0.1_ALGORITHM_REUSE.md`、`docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`、
> `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`；重写 `README.md` 与 `docs/ROADMAP.md`。

## 1. 项目一句话

同幕 CoFrame：以 AI 为主要生产力的专业可视化视频剪辑平台，基于 FreeCut 开源工作台二次开发，当前目标是尽快形成**真实可用**的 V0.1 产品原型。

## 2. 最新开发策略（2026-12-11 起）

**可用产品原型优先 → 真实用户体验 → 功能扩展 → 功能优化 → 自主核心算法深化 → 完整竞赛产品。**

复用优先、不做无必要重构、不重复开发已有功能、优先打通“素材理解 → 自动剪辑 → 可编辑时间线 → 局部精修 → 导出”闭环。

## 3. 当前开发阶段（必须记住的三句话）

1. R00.2 已按批准范围收口（`PASS_WITH_SCOPE`），但**阶段全量结论仍是 `IN_PROGRESS_NOT_PASS`**。
2. R00.2.5 **只有 T01（`addText` + `addTransition`）**获授权，工程 `DONE`，`PENDING_OWNER_ACCEPTANCE`。
3. R01、Phase 08+、R00.2.5 其余子任务均 `NOT_GRANTED`。**不得**在 T01 验收前开始 T02。

## 4. 当前分支与基线

- 分支：`main`
- 远程：`https://github.com/sjhoaidjaoi/coframe.git`
- 基线：本次整理推送后的最新 commit（见 `docs/PROJECT_STATUS.md` 与 `git log -1`）
- FreeCut 上游：`.tools/freecut-upstream`（commit `5ceeeb38…`，**有未提交修改，禁止 reset/clean**）

## 5. 已完成工作（摘要）

| 领域 | 成果 | 证据 |
| --- | --- | --- |
| 工作台 | FreeCut 多轨时间线/预览/手动编辑/导出真实可用 | Chrome UI 自动化 |
| 命令层 | `EditCommand/v1` 8 个 planner | `workbench/tests/`，236 项历史全绿 |
| 事务 | journal/quarantine/幂等/项目锁/只读 state | R00.2-R1 故障注入测试 |
| 时间基 | 有理数帧率、微秒精度、只读投影 | `workbench/tests/time.test.mjs` |
| 后端 | FastAPI + MySQL + Worker + 11 组路由 | 各 Phase 状态 JSON |
| 算法 | coshot/cokey/coquality/coaudio/cosense/coalign/eventgraph/storyopt | `algorithms/src/`，阶段验收 |
| Android | Kotlin/Compose 骨架 | 历史构建/lint 通过 |
| T01 | addText/addTransition 真实执行 + 4 份真实 MP4 | `.tools/r00.2.5-t01/` |

## 6. 未完成工作（V0.1 缺口）

1. `batchEdit` 原子批量（T02 建议）。
2. AI 模型真实接入层 + 剪辑助手。
3. 素材理解接入工作台。
4. StoryOpt 输出 → 可编辑工作台时间线（**AI 剪辑引擎整体未实现**，见 `docs/V0.1_AI_EDITING_ENGINE.md`）。
5. DeltaEdit 局部精修产品化 + 片段锁定（`LockSet`/`LOCKED_RANGE_CONFLICT` 均未实现）。
6. 工作台 ↔ 后端统一项目模型与 HTTP API。
7. 参考作品理解、多人协同、Android 端到端。
8. 9:16 导出预设未验证；V0.1 评测集与盲评未建立。

## 7. 关键技术决策（不要推翻）

- ADR-014：FreeCut 是唯一权威可写编辑状态，`CoFrameTimeline/v1` 只读；不存在第二套时间线/撤销栈。
- 时间基：有符号 64 位微秒，区间左闭右开；帧率用有理数。
- AI 输出必须落为版本化、可验证、可撤销的结构化命令，不能直接改 store/DOM。
- 模块化单体 + MySQL 8.x + 独立 Worker，不拆微服务。
- FFmpeg/FFprobe 参数数组调用，禁止字符串拼接。
- 批量编辑不得并入 FreeCut UI 撤销栈（批量 ≠ 一次 UI 撤销）。

## 8. 重要文件路径

| 用途 | 路径 |
| --- | --- |
| Agent 强制入口 | `AGENTS.md` |
| 当前状态 | `docs/agent/CURRENT_STATE.md`、`docs/PROJECT_STATUS.md` |
| 功能矩阵 | `docs/FEATURE_MATRIX.md` |
| 路线 | `docs/ROADMAP.md`（当前 MVP-00..06）、`docs/coframe-v2/mvp-prototype-roadmap.md`（历史编号） |
| 产品规格 | `docs/V0.1_PRODUCT_SPEC.md` |
| AI 引擎方案 | `docs/V0.1_AI_EDITING_ENGINE.md` |
| 评测方案 | `docs/V0.1_EVALUATION_PLAN.md` |
| 算法复用 | `docs/V0.1_ALGORITHM_REUSE.md` |
| 开源合规 | `docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md` |
| T01 人工验收 | `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md` |
| 下一任务建议 | `docs/NEXT_TASK.md` |
| 架构 | `docs/ARCHITECTURE.md`、`docs/agent/ARCHITECTURE.md` |
| 规范 | `docs/DEVELOPMENT_GUIDELINES.md`、`docs/agent/DEVELOPMENT_RULES.md` |
| 缺陷 | `docs/agent/KNOWN_ISSUES.md`、`docs/acceptance/phase-03-1-2-4-deferred-issues.json` |
| 验收 | `docs/coframe-v2/acceptance/` |
| 命令层 | `workbench/src/` |
| 后端 | `backend/src/coframe_backend/` |
| 算法 | `algorithms/src/` |
| 环境 | `docs/agent/ENVIRONMENT.md` |

## 9. 运行与测试命令

```powershell
# 工作台单测（沙箱内必须加 --test-isolation=none，否则 node:test 子进程 spawn 会 EPERM）
cd workbench
node --test --test-isolation=none --test-concurrency=1 "tests/*.test.mjs"

# 单文件
node --test --test-isolation=none tests/command-schema.test.mjs

# 后端（需 .venv + MySQL，未在本次任务验证）
python -m uvicorn coframe_backend.main:app --reload
```

环境变量模板：`.env.example`。实际 `.env` 不入库、不得外传。

## 10. 已知问题与风险（Top）

1. T01 待负责人验收 → 阻塞 T02。
2. `removeTransition` 曾被误记为“上游缺失”；上游**已有**处理器，缺的是命令层 planner（已更正）。
3. R00.2 延期项 P-1..P-6、风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 仍 OPEN。
4. Phase 03 历史口径冲突（总体 OWNER_REVIEW_REQUIRED vs 子阶段 PASS_WITH_APPROVED_SCOPE）未解决，禁止自行升级。
5. 旧 Phase 路线与 R00.x 路线映射 `UNVERIFIED`。
6. 沙箱内无法运行真实子进程测试，涉及 spawn 的用例记 BLOCKED 而非 FAIL。

## 11. 当前授权范围

- 允许：T01 的负责人验收准备、文档维护、缺陷登记、本次已授权的整理与同步。
- 不允许：T02 及之后任何功能开发、R01、Phase 08+、FreeCut 上游修改、数据库迁移。

## 12. 下一步

1. 负责人按 `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md` 验收 T01。
2. 验收通过后书面授权 T02（见 `docs/NEXT_TASK.md`）。
3. 同时决策旧 Phase 路线与 R00.x 路线的正式映射。

## 13. 接手后必须执行的检查（按顺序）

1. `pwd`，确认在 `C:\Users\wangiii\Desktop\coframe`。
2. 读 `AGENTS.md` → `docs/PROJECT_STATUS.md` → 本文件 → `docs/agent/CURRENT_STATE.md` → `docs/NEXT_TASK.md`。
3. `git status --short --branch`、`git log -3`、`git rev-parse HEAD`。
4. 检查 `.tools/freecut-upstream` 的 `git status`（独立仓库）。
5. 打开与任务相关的真实源码与测试，不看文件名猜结论。
6. 核对文档、代码、Git、测试证据是否一致；有冲突先记录再问负责人。
7. 确认本次任务已有负责人授权与明确文件范围，再开始修改。
