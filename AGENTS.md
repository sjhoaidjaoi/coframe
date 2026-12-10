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

截至 2026-12-09：

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER
R00_2_AUTHORIZATION=APPROVED
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_1=DONE
R00_2_2=DONE
R00_2_3=DONE
R00_2_4=DONE（工程范围，待负责人人工验收）
R00_2_5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

R00.2 的授权范围严格限于 R00.2.1–R00.2.4。**不得**进入 R00.2.5、R01 或 Phase 08，除非负责人另行书面授权。

`R00.2.4=DONE` 只表示六种剪辑工具已实现并通过真实测试，**不表示 R00.2 阶段 PASS**；阶段结论只能由负责人按 `docs/coframe-v2/acceptance/R00.2-manual-checklist.md` 确认。

## 3. 新 Agent 强制接手协议

任何新 Agent 或新会话必须按顺序执行：

1. 确认当前项目根目录和实际工作目录。
2. 读取本 `AGENTS.md`。
3. 读取 `docs/agent/CURRENT_STATE.md`。
4. 读取 `docs/agent/HANDOFF.md`。
5. 读取 `docs/agent/TASKS.md`。
6. 读取 `docs/agent/DEVELOPMENT_RULES.md`。
7. 读取 `docs/agent/PROJECT_CONTEXT.md` 和 `docs/agent/ROADMAP.md`。
8. 按当前任务读取相关架构、决策、测试、缺陷和正式阶段状态。
9. 执行 `git status --short --branch`、`git rev-parse HEAD`，检查近期提交；存在 FreeCut/Worktree 时分别检查。
10. 打开与任务相关的实际源代码、迁移、契约和测试，不得只看文件名或旧报告。
11. 核对文档、代码、Git 工作树和真实测试证据是否一致。
12. 确认当前任务已有负责人授权，且没有上一阶段未关闭门禁。
13. 确认任务依赖、允许修改范围、禁止修改范围和验收标准。
14. 完成上下文恢复并先向用户报告当前事实，之后才能修改代码。

未完成上述步骤，禁止直接开发。

## 4. 必读文档

| 文档 | 用途 |
| --- | --- |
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

并按影响更新架构、决策、测试和缺陷文档。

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
