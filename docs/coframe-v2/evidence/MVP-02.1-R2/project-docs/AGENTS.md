# CoFrame 跨 Agent 强制入口

本文件适用于整个仓库。任何新的 Agent、模型、贡献者或新会话必须先完成本文件规定的接手协议，才能修改代码。

## 1. 项目定位

项目名称：同幕 CoFrame。

CoFrame 面向朋友旅行、校园活动和朋友聚会，处理多人真实拍摄素材，目标是形成跨设备素材理解、事件组织、AI 辅助叙事、可编辑时间线、真实预览和 MP4 导出的专业创作系统。

不得扩张为文生视频、社交平台、直播、支付或无授权的私人数据处理系统。

## 2. 当前事实入口

- 当前动态状态：[CURRENT_STATE](docs/agent/CURRENT_STATE.md)
- 当前跨 Agent 交接：[HANDOFF](docs/agent/HANDOFF.md)
- 当前任务清单：[TASKS](docs/agent/TASKS.md)
- 当前缺陷摘要：[KNOWN_ISSUES](docs/agent/KNOWN_ISSUES.md)
- 测试与验收：[TEST_ACCEPTANCE](docs/agent/TEST_ACCEPTANCE.md)
- 当前阶段门禁：[ROADMAP](docs/agent/ROADMAP.md)

截至 2026-12-13（与 `docs/coframe-v2/acceptance/*.json` 核对一致）：

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER
R00_2_STATUS=PASS_WITH_SCOPE（仅 R00.2.1–R00.2.4 与 R00.2-R1）
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_1=DONE
R00_2_2=DONE
R00_2_3=DONE
R00_2_4=DONE
R00_2_R1=PASS_WITH_SCOPE（工程 225/225 + 负责人范围验收）
R00_2_5_AUTHORIZATION=APPROVED（T01: addText + addTransition；T02: batchEdit + LockSet 最小机制 + HEBTU-Campus-V1 素材库）
R00_2_5_T01_ENGINEERING=DONE
R00_2_5_T01_OWNER_ACCEPTANCE=PASS_WITH_NOTES（负责人 2026-12-12 观看 4 份视频；画质保留说明）
R00_2_5_T02_ENGINEERING=DONE（R1 工程 + R2 恢复权限修复 + R2.1 计划绑定/审计/路径安全修复 + R2.1-R1 父目录与 dangling Owner Key 链接修复）
R00_2_5_T02_OWNER_ACCEPTANCE=PASS_WITH_NOTES（负责人 2026-12-12 观看 5 份视频 + 实际操作工作台）
R00_2_5_T02_R1_TRUSTED_HUMAN_AUTHORITY=DONE（workbench/src/principal.mjs + workbench/bin/coframe-owner-console.mjs + 8 项定向测试）
R00_2_5_T02_R1_REAL_PROCESS_CRASH=DONE（workbench/tests/real-process-crash.test.mjs，真实子进程退出码 137 + fresh-process recover）
R00_2_5_T02_R2_RECOVERY_AUTH=DONE（owner HMAC 恢复授权 + 单次 nonce + 追加审计；AI recover/migrate fail-closed；R2 历史）
R00_2_5_T02_R2_1_PLAN_BINDING=DONE（coframe.recovery-plan/v2 全量恢复输入绑定，含 legacy 与 journal 集合）
R00_2_5_T02_R2_1_AUDIT=DONE（started/succeeded 审计失败关闭；审计不完整显式返回）
R00_2_5_T02_R2_1_PATH_SAFETY=DONE（Owner Key/workspace realpath，拒绝符号链接与 Junction）
R00_2_5_T02_R2_1_R1=DONE（coframe 自身与祖先链检查；dangling 最终组件 lstat 拒绝）
R00_2_5_T02_R2_WINDOWS_ACL=ASSESSED（LOCAL_TRUSTED_OPERATOR_ONLY，不宣称 OS 级隔离）
R00_2_5_T02_DATASET=DATASET_BLOCKED（HEBTU-Campus-V1 实际 5 份原件，总计 389.26 s；0 份达 1080p，0 段正式入库）
R00_2_5_T02_ACCEPTANCE_RENDERS=PASS_WITH_NOTES（5 份 720p 功能验收成片，非高清演示件）
R00_2_5_T02_TESTS=PASS（R2.1-R1：312/312，0 skip，exit 0，138031.561 ms；R2.1 298/298、R2 271/271 保留为历史）
R2_1_R1_INDEPENDENT_REVIEW=PASS_WITH_SCOPE（负责人 2026-12-13 确认）
R00_2_5_REMAINING_SUBTASKS=NOT_GRANTED
R00_2_5_STAGE_STATUS=PASS_WITH_SCOPE
MVP_02=AUTHORIZED（仅 MVP-02.1 获直接授权；02.2+ NOT_GRANTED）
MVP_02_1=IN_PROGRESS_NOT_PASS
MVP_02_1_A_CAPABILITY_AUDIT=DONE
MVP_02_1_B_CONTRACT_PROVIDER=DONE
MVP_02_1_C_LOCAL_ANALYSIS=DONE
MVP_02_1_D_REAL_MODEL=BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_1_E_PERSISTENCE=DONE
MVP_02_1_F_WORKSPACE_UI=DONE
MVP_02_1_G_REGRESSION=ENGINEERING_PASS（393/393）/ MANUAL_PENDING
MVP_02_1_R1_PROVIDER_SAFETY=DONE（缓存/关键帧路径、外发授权、严格语义契约、视觉证据镜头、外发状态审计）
MVP_02_1_R2_IDENTITY_AND_REANALYSIS=DONE（缓存 projectId/assetId/sourceHash 与 manifest 绑定、重复语义分析证据 ID、A07 真实 Fetch 计数；11 项定向测试）
REAL_MODEL_TEST=NOT_RUN / BLOCKED
MVP_02_2_AND_LATER=NOT_GRANTED
MAIN_MERGE=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING=UNVERIFIED
```

授权范围严格限于：R00.2.1–R00.2.4、R00.2-R1、R00.2.5-T01 与 R00.2.5-T02（含 R2、R2.1 与 R2.1-R1 定向安全修复），以及负责人 2026-12-13 任务书直接授权的 **MVP-02.1**（含 R1 安全修复）。**不得**进入 R00.2.5 其余子任务、R00.2.6 及之后、MVP-02.2 及之后、R01 或 Phase 08，除非负责人另行书面授权；不得合并 `main`，不得强推。

`R00.2.4=DONE`、`R00.2.5-T01/T02=DONE` 只表示工程实现与真实测试完成；阶段结论只能由负责人按对应验收清单确认。负责人 2026-12-12 的人工验收结论为 `PASS_WITH_NOTES`，覆盖 T01 4 份视频、T02-R1 5 份视频与真实工作台 10 步操作；2026-12-13 负责人进一步书面确认 `R00_2_5_STAGE_STATUS=PASS_WITH_SCOPE` 与 `R2_1_R1_INDEPENDENT_REVIEW=PASS_WITH_SCOPE`，范围仅限已确认的 T01/T02/R2/R2.1/R2.1-R1，**不表示** R00.2.5 其余子任务完成，也不授权 R00.2.6。R00.2.5-T02 的素材库仍为 `DATASET_BLOCKED`（5 份原件均低于 1080p、其中 3 份带第三方抖音水印，0 段正式入库），720p 仅被负责人接受用于本地功能验收；详见 `docs/acceptance/HEBTU-Campus-V1.md` 与 `docs/coframe-v2/acceptance/R00.2.5-T02-status.json`。

## 2.0 长期标准素材集（2026-12-11 起）

`HEBTU-Campus-V1` 是 CoFrame 长期校园场景标准验收素材集，后续 AI 模型接入、素材理解、自动成片、局部精修与质量优化必须优先使用同一版本校园素材做横向对比；同时保留旅行、聚会、日常生活等场景，避免算法只适配校园。素材集当前只有 720p/960x544 候选，正式 1080p 版本待负责人提供。

## 2.1 当前开发策略（2026-12-11 起）

**可用产品原型优先 → 真实用户体验 → 功能扩展 → 功能优化 → 自主核心算法深化 → 完整竞赛产品。**

复用优先、不做无必要重构、不重复开发已有功能、优先打通 AI 素材理解 → 自动剪辑 → 可编辑时间线 → 局部精修 → 导出闭环。详见 `docs/PROJECT_OVERVIEW.md` 与 `docs/ROADMAP.md`。

## 2.2 文档映射（两套文档，避免重复维护）

| 主题 | 当前权威文件 |
| --- | --- |
| 产品概览与策略 | `docs/PROJECT_OVERVIEW.md` |
| 当前真实状态 | `docs/PROJECT_STATUS.md`（摘要）+ 阶段状态 JSON（权威） |
| 功能矩阵 | `docs/FEATURE_MATRIX.md` |
| 路线图 | `docs/ROADMAP.md`（当前策略）+ `docs/agent/ROADMAP.md`（Phase 历史）+ `docs/coframe-v2/mvp-prototype-roadmap.md`（MVP 细化） |
| 下一任务建议 | `docs/NEXT_TASK.md`（**建议，非授权**） |
| 开发规范 | `docs/DEVELOPMENT_GUIDELINES.md` + `docs/agent/DEVELOPMENT_RULES.md` |
| 架构 | `docs/ARCHITECTURE.md`（摘要）+ `docs/agent/ARCHITECTURE.md`（细节） |
| 交接 | `docs/AGENT_HANDOVER.md` + `docs/agent/HANDOFF.md` |
| 已知问题 | `docs/agent/KNOWN_ISSUES.md` + 唯一机器登记 JSON |
| 测试与验收 | `docs/agent/TEST_ACCEPTANCE.md` + `docs/coframe-v2/acceptance/` |
| 决策日志 | `docs/agent/DECISIONS.md` + `docs/adr/` |
| 维护记录 | `docs/maintenance/` |

两套文档只做“摘要 ↔ 细节”分工，**同一事实不得写两个互相矛盾的版本**。新增状态事实只写入权威文件，摘要文件引用即可。

## 3. 新 Agent 强制接手协议

任何新 Agent 或新会话必须按顺序执行：

1. 确认当前项目根目录和实际工作目录。
2. 读取本 `AGENTS.md`。
3. 读取 `docs/PROJECT_STATUS.md` 与 `docs/AGENT_HANDOVER.md`（当前状态与交接摘要）。
4. 读取 `docs/agent/CURRENT_STATE.md`。
5. 读取 `docs/agent/HANDOFF.md`。
6. 读取 `docs/agent/TASKS.md`。
7. 读取 `docs/agent/DEVELOPMENT_RULES.md` 与 `docs/DEVELOPMENT_GUIDELINES.md`。
8. 读取 `docs/agent/PROJECT_CONTEXT.md`、`docs/PROJECT_OVERVIEW.md`、`docs/agent/ROADMAP.md`、`docs/ROADMAP.md`、`docs/NEXT_TASK.md`。
9. 读取 `docs/FEATURE_MATRIX.md` 与 `docs/agent/KNOWN_ISSUES.md`。
10. 按当前任务读取相关架构、决策、测试、缺陷和正式阶段状态。
11. 执行 `git status --short --branch`、`git rev-parse HEAD`，检查近期提交；存在 FreeCut/Worktree 时分别检查。
12. 打开与任务相关的实际源代码、迁移、契约和测试，不得只看文件名或旧报告。
13. 核对文档、代码、Git 工作树和真实测试证据是否一致。
14. 确认当前任务已有负责人授权，且没有上一阶段未关闭门禁。
15. 确认任务依赖、允许修改范围、禁止修改范围和验收标准。
16. 完成上下文恢复并先向用户报告当前事实，之后才能修改代码。

未完成上述步骤，禁止直接开发。

## 4. 必读文档

| 文档 | 用途 |
| --- | --- |
| `docs/PROJECT_OVERVIEW.md` | 产品背景、定位、目标用户、底座与许可证、原型优先策略 |
| `docs/PROJECT_STATUS.md` | 当前真实状态摘要（阶段、授权、测试、风险、运行方式） |
| `docs/FEATURE_MATRIX.md` | 功能矩阵（优先级 / 状态 / 路径 / 测试 / 验收） |
| `docs/ROADMAP.md` | 当前 MVP→V0.1→V1.0 路线与历史映射 |
| `docs/NEXT_TASK.md` | 下一任务建议（**建议，非授权**） |
| `docs/AGENT_HANDOVER.md` | 跨 Agent 交接摘要与接手检查清单 |
| `docs/DEVELOPMENT_GUIDELINES.md` | 原型优先开发规范与阶段授权要求 |
| `docs/ARCHITECTURE.md` | 当前真实架构摘要（含 AI 层现状） |
| `docs/agent/PROJECT_CONTEXT.md` | 产品背景、目标、边界和负责人要求 |
| `docs/agent/DEVELOPMENT_RULES.md` | 技术栈、目录、数据库、API、安全、测试、Git 规范 |
| `docs/agent/ARCHITECTURE.md` | 当前真实架构与未来架构边界 |
| `docs/agent/ROADMAP.md` | Phase 00–14 与 R00/R01 双路线状态 |
| `docs/agent/CURRENT_STATE.md` | 当前阶段、任务、Git 和运行状态 |
| `docs/agent/TASKS.md` | 可追踪任务和授权范围 |
| `docs/agent/HANDOFF.md` | 当前有效交接 |
| `docs/agent/DECISIONS.md` | ADR 与治理决策入口 |
| `docs/agent/TEST_ACCEPTANCE.md` | 真实测试、人工验收和阶段结论 |
| `docs/agent/KNOWN_ISSUES.md` | 当前缺陷导航 |
| `docs/agent/ENVIRONMENT.md` | 可复现环境、启动和测试命令 |
| `docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md` | R00.2：唯一权威编辑状态与 `CoFrameTimeline/v1` 契约 |
| `docs/coframe-v2/edit-command-protocol.md` | R00.2：`EditCommand/v1` 命令协议与错误码 |
| `docs/coframe-v2/r002.1-fusion-matrix.md` | R00.2.1：源码级融合矩阵与上游陷阱 |
| `docs/coframe-v2/acceptance/R00.2-status.json` | R00.2 机器可读阶段状态（阶段未 PASS） |
| `workbench/README.md` | R00.2 命令控制层的运行入口与操作说明 |
| `docs/acceptance/phase-03-1-2-4-deferred-issues.json` | 唯一机器缺陷与技术债务登记 |

## 5. 强制研发要求

- 正确性、安全性、数据完整性、隐私和真实可用性优先于速度。
- 上一阶段未正式验收，不得进入下一阶段。
- Android 必须保持 Kotlin/Compose/CameraX/Media3 原生路线。
- 后端必须保持 Python 3.12、FastAPI、SQLAlchemy、Alembic、Pydantic 模块化单体。
- 正式服务端主数据库必须是 MySQL 8.x。
- 耗时媒体、算法和渲染任务必须由独立 Worker 执行。
- FFmpeg/FFprobe 必须按参数数组调用，禁止字符串拼接和任意滤镜/协议。
- 原始、代理、缩略图、特征、转写和成片必须独立存储。
- 算法包不得读取 MySQL、FastAPI 配置或用户文件路径。
- AI 输出必须经过版本化、可验证、可撤销的结构化命令，不能直接操作 UI store。
- 未经授权，不得把私人视频、音频、关键帧、转写和位置发给外部模型。
- 不得用空实现、固定结果、假数据、mock 真实运行或界面外观冒充完成。

## 6. 测试与验收

- 只允许 `PASS`、`FAIL`、`NOT_RUN`、`BLOCKED`、`PENDING_MANUAL`、`DEFERRED`。
- 必须记录真实命令、环境、时间、退出码、测试数量、失败原因和证据路径。
- 不得删除失败测试、降低断言、跳过困难用例或隐藏重跑原因。
- 禁止伪造测试结果、人工验收记录、负责人授权、日志、截图或性能数据。
- 自动化 PASS 不等于人工验收或阶段 PASS。
- 阶段 PASS 只能由负责人书面确认，并在正式状态 JSON、报告和测试记录中一致更新。
- 当前“工程通过”与“正式阶段通过”必须分开表述。

## 7. Git 操作规范

- 未经负责人明确授权，不 commit、push、stash、切换/删除分支或改写历史。
- 严禁 `git reset --hard`、`git clean -fd`、强制推送或覆盖未知修改。
- 根仓库和 `.tools/freecut-upstream` 当前都可能有未提交工作，必须分别检查。
- 不得只根据 HEAD 判断项目完整状态；大量成果位于工作树。
- 多 Agent 并行必须使用独立 worktree/分支并划分文件范围；默认串行接力。
- 若获授权提交，应按任务小粒度提交，并记录 commit 和变更范围。

## 8. 禁止擅自修改

- 正式需求、阶段顺序、验收标准和负责人授权。
- MySQL、模块化单体、Android 原生和四项核心算法边界。
- 已批准 ADR、时间线 schema、数据库迁移和公开契约。
- 历史阶段报告、验收证据、归档 ZIP 和历史交接快照。
- 其他 Agent 或负责人未提交的修改。
- `.env` 实际值、数据库密码、Token、私钥和未授权媒体。

## 9. 持续检查点

每完成一个独立子任务，或发生接口、数据库、算法、测试、缺陷、决策、阻塞、阶段变化时，至少同步更新：

- `docs/agent/CURRENT_STATE.md`
- `docs/agent/TASKS.md`
- `docs/agent/HANDOFF.md`

并按影响同步更新：

- `docs/PROJECT_STATUS.md`（状态变化）
- `docs/FEATURE_MATRIX.md`（功能状态变化）
- `docs/NEXT_TASK.md`（下一步建议变化）
- `docs/AGENT_HANDOVER.md`（交接内容变化）
- `docs/agent/KNOWN_ISSUES.md` 与唯一缺陷登记 JSON（缺陷变化）
- `docs/agent/TEST_ACCEPTANCE.md`（测试/验收变化）
- `docs/maintenance/`（清理、迁移、维护记录）

## 9.1 多 Agent 长期协作要求

**每个 Agent 开始开发前必须阅读**（顺序）：`AGENTS.md`、`docs/PROJECT_OVERVIEW.md`、`docs/PROJECT_STATUS.md`、`docs/DEVELOPMENT_GUIDELINES.md`、`docs/ROADMAP.md`、`docs/NEXT_TASK.md`、`docs/AGENT_HANDOVER.md`、`docs/agent/KNOWN_ISSUES.md`，随后检查当前 Git 分支、工作树、未提交修改与真实代码状态。

**每个 Agent 完成开发任务后必须**：

1. 执行相关自动化测试。
2. 更新项目研发进度（`CURRENT_STATE.md`、`PROJECT_STATUS.md`）。
3. 更新功能矩阵（`FEATURE_MATRIX.md`）。
4. 更新已知问题与风险（`KNOWN_ISSUES.md` + 缺陷登记 JSON）。
5. 更新变更日志（`CHANGELOG.md`）。
6. 更新跨 Agent 交接文档（`HANDOFF.md`、`AGENT_HANDOVER.md`）。
7. 更新下一步任务建议（`NEXT_TASK.md`）。
8. 在获得相应授权后完成 Git 提交及推送。
9. 输出最新研发进度报告（`docs/PROJECT_PROGRESS_REPORT.md`）。
10. 停止在当前阶段验收节点，不擅自开始下一阶段。

任何 Agent 不得仅依赖聊天记录判断项目进度。以真实代码、Git 提交、测试证据、负责人授权及当前有效研发文档为依据。发生冲突时必须明确记录，不能擅自选择有利于宣称任务完成的证据。

## 10. 开发结束强制交接

结束任务或切换 Agent 前必须：

1. 检查 Git 状态和本次 diff。
2. 执行修改范围匹配的必要测试。
3. 如实记录成功、失败、跳过和未运行项。
4. 更新 `CURRENT_STATE.md`。
5. 更新 `TASKS.md`。
6. 更新 `HANDOFF.md`。
7. 更新相关 ADR、架构、测试和缺陷。
8. 将重要旧交接归档到 `docs/agent/history/`。
9. 明确下一位 Agent 的第一个具体任务和文件范围。
10. 明确是否需要负责人授权。
11. 核对文档与实际代码、Git 和证据一致。

无法执行时记录原因，不得伪造完成。

## 11. 文档冲突处理

1. 负责人最新明确书面指令最高。
2. 正式需求文档决定“应该做什么”。
3. 实际源代码、运行结果和真实测试决定“当前做到什么”。
4. 正式阶段状态 JSON、验收报告和唯一缺陷登记决定阶段门禁。
5. `docs/agent` 文档是导航和当前状态，不得覆盖领域事实。
6. 历史快照只作证据，不得当作当前状态。

发现冲突时：

- 不假定文档正确；
- 不假定代码满足需求；
- 查明差异并在 `CURRENT_STATE.md` 或 `VALIDATION.md` 记录；
- 重大冲突必须请求负责人确认。

## 12. 最终权限

项目负责人拥有需求、技术边界、阶段验收、延期和下一阶段授权的最终决定权。

Agent 只能执行已授权任务，不得自行宣布项目完成、阶段 PASS 或进入下一阶段。
