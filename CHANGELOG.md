# 变更日志（CHANGELOG）

本文件记录**已进入仓库的实质变更**。阶段验收结论不在此宣布，只登记“发生了什么改动”；
阶段是否 PASS 以 `docs/coframe-v2/acceptance/*.json` 与负责人书面结论为准。

格式：日期 · 类型 · 摘要 · 证据/相关文档。历史条目按仓库提交回溯整理，未改写既有事实。

## [未发布] 2026-12-11 — V0.1-PRE-01 产品化立项与文档冻结

### 新增（产品与引擎）

- `docs/V0.1_PRODUCT_SPEC.md`：V0.1 产品需求冻结（用户群、场景、九步流程、F-01..F-16、锁定语义、
  延期项、AI 能力要求、时间线与保存、导出、AC-01..AC-10 验收标准）。
- `docs/V0.1_AI_EDITING_ENGINE.md`：AI 剪辑引擎方案（L0 素材分析 → L9 人工审核分层、
  “LLM 理解规划 + 自主算法约束 + 真实命令层执行”混合架构、10 个新契约、失败降级、MVP-01..06 实施顺序）。
- `docs/V0.1_EVALUATION_PLAN.md`：成片质量评测（12 套真实素材、D1–D11 维度、盲评与 ICC、
  60 条修改任务、门槛与防作弊）。
- `docs/V0.1_ALGORITHM_REUSE.md`：算法复用表（13 个模块的路径/输入输出/入口/依赖/测试/复用判断/价值）。
- `docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`：开源采用四分类（已采用 / 已用依赖 /
  候选集成 / 仅参考）、许可证兼容性、保留方式与待决策项。
- `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`：T01 人工验收指南（4 份 MP4 绝对路径、
  哈希复核、5 张预览图、V-01..V-08 判定表）；**未改变任何验收结论**。

### 更新（导航与状态）

- `README.md`：整体重写为 13 节产品级 README（含“AI 闭环尚未打通”的明确声明、真实状态、架构、
  开源致谢、本地运行、许可证）。
- `docs/ROADMAP.md`：改为 MVP-00（需求/开源治理/验收准备）→ MVP-01（原子批量）→ MVP-02（模型接入）→
  MVP-03（理解整合）→ MVP-04（自主剪辑引擎）→ MVP-05（审核/局部修改）→ MVP-06（质量复核/闭环）→
  V0.1 → V0.2 → V1.0，每阶段含输入/输出/测试/验收。
- `docs/PROJECT_STATUS.md`、`docs/FEATURE_MATRIX.md`（新增 §F AI 引擎能力表）、`docs/NEXT_TASK.md`
  （T02 纳入锁定校验 + Codex 提示词）、`docs/AGENT_HANDOVER.md`、`docs/agent/{CURRENT_STATE,TASKS,HANDOFF}.md`：
  同步本次交付与门禁（T01 仍待负责人验收）。

### 未变更

- 业务源码、FreeCut 上游、数据库迁移、`EditCommand/v1` 契约、`CoFrameTimeline/v1` schema 均未改动。
- 未新增任何第三方依赖。
- 未修改任何历史验收结论；T01 仍为 `PENDING_OWNER_ACCEPTANCE`。

### 已知限制

- GitHub About/Topics 未更新：`gh` 已安装但未登录（`gh auth status` 失败），需认证后手动执行。
- 端到端 AI 剪辑闭环仍不存在；L3（storyopt）与 L6（命令层）有真实实现，其余层为设计或未接入。

## [未发布] 2026-12-11 — 工程整理与跨 Agent 文档体系同步

### 新增（文档体系）

- `docs/PROJECT_OVERVIEW.md`：产品背景、定位、目标用户、创新方向、底座与许可证、原型优先策略。
- `docs/PROJECT_STATUS.md`：当前真实状态单一入口（阶段、授权、功能、测试、风险、运行方式）。
- `docs/FEATURE_MATRIX.md`：28 项功能矩阵（P0–P3 × 状态 × 路径 × 测试 × 验收）。
- `docs/ROADMAP.md`：MVP-01…MVP-05 / V0.1 / V0.2 / V0.3 / V1.0 路线，并映射既有 R00/Phase 阶段（不重复安排已完成工作）。
- `docs/NEXT_TASK.md`：下一任务建议（R00.2.5-T02 原子批量 `batchEdit`，**建议不等于授权**）。
- `docs/AGENT_HANDOVER.md`：跨 Agent 交接摘要与接手检查清单。
- `docs/DEVELOPMENT_GUIDELINES.md`：原型优先开发规范、接口/AI 调用/安全/测试/Git/协作/授权要求。
- `docs/ARCHITECTURE.md`：当前真实架构摘要（含“AI 模型层尚不存在”的明确说明）。
- `docs/PROJECT_PROGRESS_REPORT.md`：面向负责人与 ChatGPT 的研发进度交接报告。
- `docs/maintenance/CLEANUP_REPORT.md`、`docs/maintenance/ENGINEERING_SYNC_20261211.md`：本次清理与验证记录。

### 更新（治理与导航）

- `AGENTS.md`：状态块更新至 2026-12-11；新增 §2.1 当前开发策略、§2.2 文档映射、§9.1 多 Agent 长期协作要求；
  接手协议扩为 16 步；必读文档表纳入新文档。
- `README.md`：修正过期的阶段摘要（原写“R00.2/R01/Phase 08 均未授权”），改为当前真实状态并指向新文档入口。
- `docs/agent/CURRENT_STATE.md`、`docs/agent/KNOWN_ISSUES.md`、`docs/agent/TEST_ACCEPTANCE.md`：
  更正 `R00.2.5` 授权与 T01 状态的过期表述（历史段保留原文并就地标注更正时间）。
- `docs/agent/ARCHITECTURE.md`：本次复核命令层工具清单，确认其表述正确，未改动。
- **事实更正（2026-12-11）**：`docs/coframe-v2/t01-edit-command-contract.md`、`docs/agent/KNOWN_ISSUES.md`（`T01-TRANSITION-UNDO-01`）、
  `docs/10-risk-register.md`（`RISK-039`）、`docs/agent/CURRENT_STATE.md`、`docs/agent/TASKS.md`、`docs/agent/HANDOFF.md` 中
  “上游无 `removeTransition`”的表述被更正为“**上游已有 `applyRemoveTransition`，CoFrame 命令层缺 planner**”
  （证据：`.tools/freecut-upstream/src/headless/edit-op-support.ts:29`、`edit-ops.ts:199-205,461`；`workbench/src/op-plans.mjs` 的 `PLANNERS` 无该项）。
  仅修正文档事实，未改代码，也未改动任何验收判定。
- `.gitignore`：新增 `/*.zip`、`node_modules/`、`.pnpm-store/`、`*.tsbuildinfo`、`.eslintcache`。

### 变更（清理）

- 删除可重建缓存 `.mypy_cache/`、`.ruff_cache/`、`.tools/__pycache__/`，共 310 个文件、33.83 MB。
- 未删除任何源码、上游代码、许可证、迁移、测试、验收证据、媒体素材或数据库。

### 验证

- `node --version` → `v22.14.0`；`workbench` 命令层可启动。
- 单测 `workbench/tests/time.test.mjs` → 10/10 PASS（真实执行）。
- **`workbench` 全量套件在本机无法确定性完成**：逐文件运行显示 `concurrency`/`fault-injection` 因沙箱禁止
  Node 子进程管道（`spawn EPERM`）失败，`edit-state-hash` 因共享 fixture 被前序测试清空失败。
  该项记为 `BLOCKED`（环境限制），**不记为 PASS 或 FAIL**。详见 `docs/maintenance/ENGINEERING_SYNC_20261211.md`。

## 2026-12-10 — R00.2-R1 定向修复与收口证据

- 新增 `workbench/src/durable-fs.mjs`、`journal.mjs`、`idempotency.mjs`、`state-store.mjs` 的事务化持久化改造，
  以及 `coframe-recover.mjs` 恢复子命令；新增 `R1-FIX-01…12` 定向修复与对应测试
  （`corrupt-ledger-init`、`history-consistency`、`partial-append-repair`、`torn-tail-repair`、
  `prepared-journal-conflict`、`lock-race`、`legacy-migration` 等）。
- 新增 R00.2-R1 验收/审阅文档族（`docs/coframe-v2/acceptance/R00.2-R1-*`），收口签署
  `R00.2-owner-scope-signoff.md`（PASS_WITH_SCOPE，延期项 P-1..P-6、风险 D-1..D-6 保持 OPEN）。

## 2026-12-09 — R00.2 命令控制层与六种剪辑工具（未提交前的工作树成果）

- 新增 `workbench/` 命令控制层：`command-schema.mjs`、`workspace.mjs`、`op-plans.mjs`、`executor.mjs`、
  `freecut-bridge`、`timeline-v1.mjs`、`edit-state-hash.mjs`；`EditCommand/v1` 协议与 `CoFrameTimeline/v1` 契约（ADR-014）。
- 实现 `addClip`/`removeItem`/`moveItem`/`trimItem`/`splitItem`/`removeTransition`/`addText`/`addTransition` 八种工具。

## 2026-12-08 — Phase 07.1 与 R00.1 收口

- `docs/coframe-v2/` 阶段状态 JSON 体系建立；Phase 07.1 视觉验收保持 `OWNER_REVIEW_REQUIRED`。

## 2026-12-06 及以前 — Phase 02–07 归档

- Phase 02.0–02.3 媒体引擎与编辑渲染、Phase 03 算法研究、Phase 03.1.1.5-R1 验收、GT-01/GT-02 审阅包；
  对应提交 `640ec13`、`a69792f`、`e219811`、`b12c217`、`165377f`、`4d28cb4`、`3666415`、`4cf0e0a`
  （`4cf0e0a` 为“checkpoint phases 03-07.1 and R00.2 control layer”，即当前 `main` 提交前基线）。

> 说明：`docs/coframe-v2/archive/`、根目录审阅 ZIP、`PROJECT-HANDOFF.md` 等历史快照保持原样，
> 仅作证据，不代表当前状态。
