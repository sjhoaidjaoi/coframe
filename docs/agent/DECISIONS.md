# CoFrame 重要技术决策索引

更新日期：2026-12-13（新增 DEC-AGENT-007：MVP-02.1 真实模型门禁）

## 000MVP. 2026-12-13 MVP-02.1 模型接入门禁

### DEC-AGENT-007：无负责人批准的供应商/模型/Key/素材时，D 阶段停止，不以本地结果冒充真实理解

- 决策时间：2026-12-13
- 问题背景：负责人直接授权 MVP-02.1，但仓库没有已批准的真实多模态供应商/模型 ID/端点/Key/授权外发素材；旧文档仍写 MVP-02 `NOT_GRANTED`，需要按最新书面任务书覆盖旧门禁，但不能伪造模型调用。
- 最终选择：完成 Provider 抽象、契约、本地分析、持久化与只读工作台；`EXTERNAL_MODEL_ENABLED=false` 默认；真实模型 D 标 `BLOCKED_PENDING_OWNER_MODEL_DECISION`，`REAL_MODEL_TEST=NOT_RUN`。外发只允许经 `--external --consent-purpose` 的逐次确认，不建立持久化项目级 consent。
- 可选方案：擅自用环境中的其他 Key/模型试跑；或先接一个供应商再补授权；或停在 D 提交决策。
- 选择原因：任务书明确禁止使用其他项目 Key、禁止未授权外发、禁止伪造真实模型结果；先完成不依赖真实 API 的工作符合任务书允许的停止点。
- 影响范围：`workbench/src/understanding/`、`docs/coframe-v2/mvp-02.1/`、状态文档、测试证据。
- 状态：ACTIVE（D 待负责人决策）
- 负责人确认：MVP-02.1 任务书 m00625 已授权开工；真实模型供应商/素材尚未确认。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

### DEC-AGENT-006：R00.2 范围收口依据负责人书面授权，PASS_WITH_SCOPE ≠ 阶段全量通过

- 决策时间：2026-12-11
- 问题背景：R00.2.1–R00.2.4 与 R00.2-R1 的工程与证据已齐备，但部分人工验收项缺少完整逐次记录；若继续标 `IN_PROGRESS_NOT_PASS` 会掩盖“已授权范围可收口”的事实，若直接标阶段 PASS 又会把延期项虚构成通过。
- 最终选择：依负责人书面授权（任务书 m01105），以 **PASS_WITH_SCOPE** 收口已授权范围；延期项 P-1..P-6 显式登记为“负责人批准延期”，风险保持 OPEN；阶段字段 `stage_pass=false`。
- 可选方案：继续 `IN_PROGRESS_NOT_PASS`；或直接 `PASS`；或只写口头结论不改状态 JSON。
- 选择原因：PASS_WITH_SCOPE 同时表达“范围已验收”和“存在批准延期”，与状态文件、签署文档、交接文档一致，且不构成 R00.2.5/R01/Phase 08 的授权。
- 影响范围：`R00.2-status.json`、`R00.2-owner-scope-signoff.md`、`R00.2-R1-acceptance-closure-status.json`、`R00.2-R1-status.json`、`docs/agent/*`。
- 状态：ACTIVE
- 负责人确认：m01105 书面授权，视为 APPROVED。

```text
R00_2_STAGE_STATUS=PASS_WITH_SCOPE
R00_2_R1_OWNER_ACCEPTANCE=PASS_WITH_SCOPE
R00_2_5_AUTHORIZATION=APPROVED
R00_2_5_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_5_T01_AUTHORIZATION=APPROVED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING=UNVERIFIED
```

详细 ADR 仍位于 `docs/adr/`。本文件只记录入口、状态和当前 Agent 必须知道的新增治理决策，避免复制全部历史。

## 1. 已存在 ADR

| ID | 主题 | 当前处理 |
| --- | --- | --- |
| ADR-001 | 系统架构 | 以 MySQL + FastAPI + Android + 算法包为基线 |
| ADR-002 | MySQL 与存储 | MySQL 为正式元数据库，媒体独立存储 |
| ADR-003 | 媒体渲染 | FFmpeg 固定工具链、参数化运行 |
| ADR-004 | 模型适配器 | 外部模型可替换、版本/许可/隐私显式 |
| ADR-005 | Android Phase 01 工具链 | Kotlin/Compose/AGP/JDK 基线 |
| ADR-006 | 媒体工具链 | FFmpeg 9.1、GPLv3 内部使用边界 |
| ADR-007 | Phase 02 验收门禁 | 原始媒体/格式缺口分阶段关闭 |
| ADR-008 | 本地媒体 scope | SHA-256、原子导入和本地隔离 |
| ADR-009 | 派生媒体时间与色彩 | 统一时间基、旋转、CFR、色彩处理 |
| ADR-010 | Phase 02.3 单次渲染 | 精确裁剪、拼接和 MP4 硬切 |
| ADR-011 | MySQL 任务队列 | 持久任务、租约、重试、取消 |
| ADR-012 | Phase 07 自动编辑 | AutoEdit/StoryRender/可执行计划 |
| ADR-013 | Phase 07.1 故事与质量 | 故事节拍、效果、音乐和质量门 |
| ADR-014 | R00.2 时间线与命令契约 | FreeCut 唯一权威编辑状态；`CoFrameTimeline/v1` 只读投影；微秒 + 有理数帧率；revision 侧车 |

## 2. 治理决策

### DEC-AGENT-001：Agent 文档单一入口

- 决策时间：2026-12-09
- 问题背景：历史信息分散在根 AGENTS、PROJECT-HANDOFF、CoFrame v2 handoff 和多个阶段状态中。
- 最终选择：根 `AGENTS.md` 作为强制入口；`docs/agent/` 承载静态规范、动态状态和交接；正式阶段状态 JSON、ADR 和唯一缺陷登记继续作为领域事实来源。
- 可选方案：继续维护多个 handoff、只把上下文写入聊天、建立第二套状态 JSON。
- 选择原因：保持 Agent 无关、可追溯，并避免平行事实源。
- 影响范围：所有后续 Agent 和新会话。
- 当前状态：ACTIVE
- 负责人确认：本次任务由负责人明确书面要求，视为 APPROVED。

### DEC-AGENT-002：历史文档不删除，旧入口降级为引用

- 决策时间：2026-12-09
- 问题背景：旧 PROJECT-HANDOFF 已滞后，但包含历史迁移信息。
- 最终选择：原文件归档并保留旧入口，只增加当前状态提示；原 AGENTS 完整快照存入 history。
- 可选方案：删除旧文档、直接覆盖、保留多个并行 handoff。
- 选择原因：满足可追溯和保护历史要求，同时避免旧状态被误认当前状态。
- 状态：ACTIVE
- 负责人确认：本次书面要求。

### DEC-AGENT-003：双路线暂不合并

- 决策时间：2026-12-09
- 问题背景：R00/R01 与 Phase 00–14 并存，映射不清。
- 最终选择：保留两套路线，显式标记映射 `UNVERIFIED`，等待负责人书面决定。
- 可选方案：自行把 R00.1 当作 Phase 08、删除旧路线、宣称新路线取代旧路线。
- 选择原因：未授权重构会改变阶段门禁和历史验收含义。
- 状态：UNRESOLVED / OWNER_DECISION_REQUIRED
- 负责人确认：尚未确认。

### DEC-AGENT-004：R00.2 阶段状态与工程状态分离表述

- 决策时间：2026-12-09
- 问题背景：R00.2.1–R00.2.4 四个子任务全部 DONE 且测试 PASS，容易被误读为 R00.2 阶段 PASS。
- 最终选择：`R00.2_STAGE_STATUS=IN_PROGRESS_NOT_PASS` 与子任务 DONE 同时存在；`engineering_result=PASS` 必须附 `engineering_scope_note` 说明只覆盖授权范围；阶段 PASS 只能由负责人书面确认后写入 `R00.2-status.json` 的 `owner_acceptance`。
- 可选方案：把 R00.2 直接标 PASS；或把子任务也标成 PENDING 以免误读。
- 选择原因：两者都违背事实。子任务确实完成，阶段确实未验收，必须在同一份状态里同时表达。
- 影响范围：`docs/coframe-v2/acceptance/R00.2-status.json`、`CURRENT_STATE.md`、`HANDOFF.md`、`TEST_ACCEPTANCE.md`。
- 状态：ACTIVE
- 负责人确认：本次书面要求"R00.2 整体阶段尚未结束，不得标记为正式 PASS"，视为 APPROVED。

### DEC-AGENT-005：项目文档格式不得被 CoFrame 侧车侵入

- 决策时间：2026-12-09
- 问题背景：R00.2 需要 revision 才能拒绝陈旧命令，但 FreeCut 的 `project.json` 没有 revision 字段。
- 最终选择：不修改 FreeCut 文档格式；revision 与 op log 放在 `projects/{projectId}/coframe/` 侧车。
- 可选方案：在 `project.json` 里加 `_coframeRevision`；或自建一份可写时间线。
- 选择原因：加字段会破坏上游兼容与升级路径；自建时间线会形成双真值（ADR-014 第 1 条）。
- 影响范围：`workbench/src/state-store.mjs`、`workbench/src/workspace.mjs`。
- 状态：ACTIVE
- 负责人确认：属 ADR-014 派生决策。

## 3. 后续 Agent 规则

- 已批准 ADR 不得被 Agent 单方面推翻。
- 新架构决策必须先新增 ADR，说明替代方案、影响和迁移。
- 文档冲突不自动构成新决策。
- 负责人最新明确书面指令可以覆盖旧决策，但必须记录来源、日期和影响。
