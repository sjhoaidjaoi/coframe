# 下一阶段开发任务建议

更新日期：2026-12-13（MVP-02.1-R2 缓存身份与重复分析修复完成：下一步是独立审核，不是继续写代码）
状态：**建议，未授权**。在负责人书面授权前，任何 Agent 不得按本文件开工。
当前门禁：MVP-02.1-R2 独立审核；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；D `BLOCKED_PENDING_OWNER_MODEL_DECISION`；`REAL_MODEL_TEST=NOT_RUN`；MVP-02.2+ **未授权**。

## 00R2. 当前下一步（2026-12-13，按顺序）

1. **负责人与 ChatGPT 独立审核 R2**：审阅 `fix/mvp-02.1-provider-safety-r1` 的 R2 diff、
   A10–A15/B10–B14 共 11 项定向测试、全量 **393/393** 日志
   （`docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`）与 R2 审核 ZIP。
   重点核对：缓存 `projectId/assetId/sourceHash` 与 manifest/预期路径绑定、跨项目/跨素材 Fetch=0、
   重复分析证据 ID、部分镜头覆盖状态、失败保留本地分析与时间线、A07 真实 Fetch 计数。
2. **审核通过后再处理 D**：负责人明确供应商、模型 ID、端点、专用 Key、授权素材与允许外发字段；
   未明确前不得发真实请求，`REAL_MODEL_TEST` 保持 `NOT_RUN`。
3. **停止**：不进入 MVP-02.2、不合并 `main`、不强推、不关闭历史 OPEN 风险。

## 00MVP. 当前下一步（2026-12-13，按顺序）

1. **负责人做模型/外发决策**（不是 Agent 自选）：从 `docs/coframe-v2/mvp-02.1/MVP-02.1-MODEL-PROVIDER-ASSESSMENT.md` 明确
   供应商、模型 ID、端点、专用环境变量 Key、授权测试素材、允许外发字段、数据留存/跨境/费用与验收标准。
   未明确前，D 阶段保持 `BLOCKED`，不得发真实请求。
2. **只接入一个真实模型**：复用 `workbench/src/understanding/provider.mjs` 的 OpenAI-compatible 适配器；禁止把供应商写进业务逻辑，禁止使用其他项目 Key，禁止上传完整 MP4/音频。
3. **补真实证据**：Provider 正常/错误/超时/取消/非法 JSON/缺字段/重试边界；语义时间越界/虚构对象/缺证据；授权外发记录与取消。真实调用结果写入 `MVP-02.1-TEST-EVIDENCE.md`，不得用 mock 冒充。
4. **G 人工验收**：核对工作台只读展示、原时间线/手动剪辑/保存/导出回归；负责人书面确认后才能谈 MVP-02.1 完成。
5. **停止**：不进入 MVP-02.2、不做自动成片/自然语言批量剪辑/多人协同/Android、不合并 `main`、不强推。

## 0R2.1R1. 当前下一步（2026-12-13，按顺序）

1. **负责人与 ChatGPT 独立复核 R1**：审阅 `fix/r00.2.5-t02-r2.1-r1-path-guard` 的 diff
   （基线 `66b9213a76e7350fa54e1725cb196af0854f9945`）、14 项新增测试、全量 **312/312** 日志
   （`docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/full-suite-npm-test-20261213-115016.log`）与
   审核包 `.tools/CoFrame-T02-R2.1-R1-review-package.zip`。
   重点核对：coframe 自身/祖先链检查是否覆盖全部恢复路径、coframe 缺失的合法恢复是否保留、
   dangling symlink 是否在 load/write 都 fail-closed、外部目录是否零新增文件。
2. **复核后再谈阶段收口**：只能由负责人书面确认 R00.2.5 是否关闭；不得由 Agent 自行升级 `IN_PROGRESS_NOT_PASS`。
3. **MVP-02 仍需另行书面授权**；不得合并 `main`；不得开始 R00.2.6。

> 以下 R2.1 及更早章节是历史建议与记录，保留不改；与 R1 冲突时以 R1 报告和实际代码为准。

## 0R2.1. 2026-12-13 R2.1 修订（历史快照，已被 R1 段取代）

1. **负责人与 ChatGPT 独立复核 R2.1**：审阅 `fix/r00.2.5-t02-r2.1-plan-binding-audit` 的 diff
   （工程提交 `ad0ff32`）、27 项新增测试、全量 **298/298** 日志与审核包 `.tools/CoFrame-T02-R2.1-review-package.zip`。
   重点核对：计划纳入/排除项、started/succeeded 失败关闭、`RECOVERY_COMPLETED_AUDIT_INCOMPLETE`、Owner Key 父目录链接。
2. **复核后再谈阶段收口**：只能由负责人书面确认 R00.2.5 是否关闭；不得由 Agent 自行升级 `IN_PROGRESS_NOT_PASS`。
3. **MVP-02 仍需另行书面授权**；不得合并 `main`；不得开始 R00.2.6。

> 以下 R2 及更早章节是历史建议与记录，保留不改；与 R2.1 冲突时以 R2.1 报告和实际代码为准。

## 0H. 2026-12-12 R2 修订（历史快照）

1. **负责人与 ChatGPT 独立复核 R2**：审阅 `fix/r00.2.5-t02-r2-recovery-auth` 的 diff、`workbench/tests/recovery-authorization.test.mjs`
   （11 项）、全量 **271/271** 日志（`.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`）、Windows ACL 报告
   （`docs/coframe-v2/security/windows-owner-key-acl.md`）与审核包 `.tools/CoFrame-T02-R2-review-package.zip`。
2. **负责人决定 R00.2.5 是否收口**：人工验收（`PASS_WITH_NOTES`，2026-12-12）已归档，但阶段 PASS 只能由负责人书面确认；
   素材库仍 `DATASET_BLOCKED`（5 份原件均低于 1080p，3 份带抖音水印），720p 仅作本地功能验收例外。
3. **素材决策**：书面接受 720p 作为功能测试例外，或补 ≥8 段干净 1080p 校园素材
   （解阻条件见 `docs/acceptance/HEBTU-Campus-V1.md`），再重做高清验收渲染。
4. **MVP-02 授权判断**：只有在上述复核/决策完成、且负责人另行书面授权后，才可讨论 MVP-02
   （一个真实多模态模型 + 复用素材理解算法 + 最小 API + 意图解析 → 结构化剪辑计划 → `batchEdit` → 可编辑工程 → 质量迭代）。
   授权前唯一可做的是文档维护与素材授权路线调研（不导入、不处理、不外发）。

**AI CLI 不能执行 `recover`/`migrate`**：恢复写操作只能由 owner 经 `workbench/bin/coframe-owner-console.mjs recover` 签发一次性授权完成；
诊断只读入口为 `workbench/bin/coframe-recover.mjs`。

> 说明：以下 §1–§14 是 T02 开工前的原始建议，T02（含 R1/R2）已按该范围执行完成（工程 `DONE`），
> 本节保留作历史依据与验收对照，**不再**作为新的开发指令。

## 1. 建议任务（T02，已执行）

| 项 | 内容 |
| --- | --- |
| 任务编号 | `R00.2.5-T02` |
| 任务名称 | `batchEdit` 原子批量编辑 + 全量回滚 + 锁定校验最小实现 |
| 所属路线 | **MVP-01（原子批量编辑与可靠执行）** → MVP-04 |
| 编号说明 | `docs/ROADMAP.md` 的 MVP-00..06 为当前有效编号；`docs/coframe-v2/mvp-prototype-roadmap.md` 的旧 MVP 编号保留为历史 |

## 2. 推荐原因

1. AI 自动剪辑一次会产出几十到上百条编辑；没有原子批量，任何中段失败都会留下半成品时间线。
2. 现有 `executor.mjs` + journal + 幂等键已具备事务基础，批量是在既有能力上做组合，**不是**架构重构。
3. 批量是 MVP-02（模型接入）与 MVP-04（自动成片）的硬前置：没有它，AI 方案无法安全落盘。
4. 与 T01 无冲突，可独立验收。

## 3. 对 V0.1 的价值

打通“AI 生成剪辑方案 → 一次性安全应用到时间线”的关键一步，直接决定自动成片能否真实可用。

## 4. 前置条件

- T01 负责人验收通过（`R00.2.5-T01-acceptance.md`）。
- 负责人书面授权 T02 范围。
- 基线：`main` 上本次整理后的提交（见 `docs/PROJECT_STATUS.md` §1）。
- 本地可运行 `node --test`（注意：沙箱内需 `--test-isolation=none`；涉及子进程的用例需在非沙箱环境执行）。

## 5. 开发范围（允许修改）

- `workbench/src/command-schema.mjs`（新增 `batchEdit` 命令 schema，版本化）
- `workbench/src/op-plans.mjs`（批量规划与顺序约束）
- `workbench/src/executor.mjs`（事务包裹、失败回滚、锁定前置校验）
- `workbench/src/lock-set.mjs`（新增：`LockSet` 读写与冲突判定）
- `workbench/src/state-store.mjs` / `journal.mjs`（仅限批量事务所需的最小扩展）
- `workbench/tests/batch-edit.test.mjs`、`workbench/tests/lock-set.test.mjs`（新增）
- `docs/coframe-v2/` 下对应设计与验收文档

## 6. 禁止修改的范围

- FreeCut 上游任何文件（`.tools/freecut-upstream/`）。
- 既有 8 个单操作命令的语义与错误码（只能新增，不能改旧）。
- `CoFrameTimeline/v1` schema。
- 数据库迁移、Android、后端领域模块。
- 历史验收报告与状态 JSON 的历史结论。
- 不得把批量合并进 FreeCut UI 撤销栈（批量≠一次 UI 撤销，这一点须在文档中写明）。

## 7. 预期交付物

1. `batchEdit` 命令契约（schema 版本、失败语义、部分成功策略）。
2. 实现：顺序校验、原子提交、失败全量回滚、幂等重放。
3. 测试：≥12 条混合操作用例，覆盖空批次、单条、重复 ID、未知操作、中段失败零写盘、重放同一批次、并发批次、崩溃恢复。
4. 证据：真实执行日志 + `project.json` 前后指纹 + oplog 片段。
5. 文档：验收清单、状态 JSON、KNOWN_ISSUES 更新、CURRENT_STATE/HANDOFF 更新。

## 8. 自动化测试要求

- 单文件可直接 `node --test --test-isolation=none tests/batch-edit.test.mjs` 运行。
- 全量回归：`node --test --test-isolation=none "tests/*.test.mjs"`（沙箱受限用例单独标注 BLOCKED）。
- 必须有“失败后 `project.json` 与 `edit-state.json` 字节级不变”的断言。
- 禁止用 mock 替代真实执行层验证关键路径。

## 9. 人工验收要求

负责人按验收清单确认：

1. 一批含 ≥5 条混合操作真实执行成功，成片可预览、可导出。
2. 人为让第 3 条失败，时间线保持执行前状态，且无残留 journal。
3. 同一批次重放不产生重复效果。
4. 失败原因可读、可定位。

## 10. PASS / FAIL 标准

- **PASS**：上述 4 条人工验收全部通过 + 自动化全绿 + 无新增 P0/P1 缺陷。
- **FAIL**：出现部分写入、回滚不彻底、重放产生重复、或任一验收项未通过。
- 工程完成但未验收 → 只能记 `DONE` / `PENDING_OWNER_ACCEPTANCE`，不得记 `PASS`。

## 11. 潜在风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 批量事务与现有单操作锁冲突 | 死锁或超时 | 复用同一项目锁，批次内串行 |
| 大批次内存/耗时 | 命令超时 | 设批次上限并显式拒绝超限 |
| journal 事务粒度不当 | 崩溃后无法区分批次 | 批次内单事务 + 批次级标记 |
| 与 T01 未验收改动耦合 | 回滚困难 | 先完成 T01 验收再开工 |

## 12. 授权要求

**需要负责人书面授权**，并明确：允许文件范围、批次上限、是否允许改动 `journal.mjs`、验收人。未获授权前本文件仅为建议。

## 13. 交付物补充（锁定校验）

在原 §7 的 5 项之外，T02 若被授权包含锁定校验，还必须交付：

- `LockSet` 数据结构：`{ clipId | subtitleId | audioClipId, source, start, end, timelineStart, lockedAt, lockedBy }`。
- 冲突语义：任何 planner 命中锁定区间 → 整批拒绝，错误码 `LOCKED_RANGE_CONFLICT`，返回冲突清单。
- 测试：锁定片段被 `removeClip`/`trimClip`/`moveClip`/`batchEdit` 触及时必须整批失败且零写盘；
  未锁定片段不受影响；锁跨保存/重开保持；手动编辑需显式 `force=true` 且留审计记录。

## 14. Codex 开发提示词（T02，授权后直接可用）

```text
你是 CoFrame 仓库（C:\Users\wangiii\Desktop\coframe）的开发者。请先完整阅读：
AGENTS.md、docs/agent/DEVELOPMENT_RULES.md、docs/coframe-v2/edit-command-protocol.md、
docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md、workbench/README.md、
workbench/src/{command-schema,op-plans,executor,state-store,journal,time,timeline-v1}.mjs 及对应测试。

任务：实现 R00.2.5-T02 batchEdit（原子批量 + 全量回滚）与锁定校验最小实现。

硬约束：
1. 只允许修改 docs/NEXT_TASK.md §5 列出的文件；禁止改动 .tools/freecut-upstream 与既有 8 个单操作命令的语义/错误码。
2. AI/调用方只能通过 EditCommand/v1 写工程，禁止直接改 FreeCut 内部状态。
3. 批次全成功才落盘；任一命令失败必须字节级零写入（project.json / edit-state.json 不变、无残留 journal）。
4. 幂等：同一 batchId 重放不得产生重复效果。
5. 锁定：命中锁定区间的批次整批拒绝，错误码 LOCKED_RANGE_CONFLICT，并返回冲突列表。
6. 批次上限默认 200 条，超限显式拒绝（BATCH_TOO_LARGE）。
7. 不得用 mock 替代真实执行层验证关键路径；不得编造测试结果。

测试要求：
- workbench/tests/batch-edit.test.mjs、lock-set.test.mjs 可单文件运行。
- 覆盖：空批次、单条、重复 ID、未知操作、中段失败零写盘、重放、并发批次、崩溃恢复、锁定冲突、未锁定不受影响。
- 全量回归：node --test --test-isolation=none "tests/*.test.mjs"；沙箱内子进程用例记 BLOCKED 并说明原因。

交付：代码 + 测试 + 真实执行日志 + 前后指纹证据 + 验收清单 + 状态 JSON + 更新 CURRENT_STATE/TASKS/HANDOFF/KNOWN_ISSUES/CHANGELOG。
结束条件：工程完成即停，等待负责人人工验收；不得自行宣布 PASS，不得开始 R01 或 Phase 08。
```
