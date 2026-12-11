# 下一阶段开发任务建议

更新日期：2026-12-11（T02-R1 完成后修订：下一步为验收/素材决策/MVP-02 授权判断，不再提交新开发任务）
状态：**建议，未授权**。在负责人书面授权前，任何 Agent 不得按本文件开工。
当前门禁：R00.2.5-T01 无负责人书面确认、T02-R1 待负责人验收；素材库 `DATASET_BLOCKED`；MVP-02 **未获授权**。

## 0. 当前下一步（2026-12-11 R1 修订，按顺序）

1. **负责人审阅五份 720p 验收成片**：`media_data/acceptance/HEBTU-Campus-V1/renders/` 下五份 MP4
   （HEBTU-01..05，14.912–20.672 s，1280×720 h264/aac，SHA-256 见状态 JSON），确认功能链路与手动编辑闭环。
   这些是**本地功能验收**材料，不是产品级画质展示，仍记 `PENDING_MANUAL`。
2. **负责人决定素材例外或补拍**：HEBTU-Campus-V1 已收到 5 份真实原件（共 389.26 s；四份 1280×720、
   一份 960×544；3 份带第三方抖音水印），0 份达 1920×1080、0/8 段正式入库，仍 `DATASET_BLOCKED`。
   负责人需二选一：书面接受 720p 作为功能测试例外；或补 ≥8 段干净 1080p 校园素材
   （解阻条件见 `docs/acceptance/HEBTU-Campus-V1.md`）。
3. **负责人验收 T02-R1**：按 `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` 核对可信人类权限边界、
   真实进程崩溃恢复、批次回滚字节证据与测试证据（**259/259，0 skip，exit 0，56190.942 ms**，
   `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`）。
4. **负责人签署 T01**：仓库内仍无负责人书面确认，此前声称的 `PASS_WITH_NOTES` 无证据支持；
   T01 记 `PENDING_OWNER_ACCEPTANCE`。旧验收素材画质差属于素材质量判断，不等于 `addText`/`addTransition` 功能错误。

**MVP-02 未获授权，不得开始。** 只有在上述审阅/验收完成、且负责人另行书面授权后，才可讨论 MVP-02：
一个真实多模态模型接入，复用现有素材理解算法，最小工作台/后端 API，意图解析 → 结构化剪辑计划 →
`batchEdit` → 真实可编辑工程 → 质量迭代。授权前唯一可做的是文档维护与素材授权路线调研（不导入、不处理、不外发）。

> 说明：以下 §1–§14 是 T02 开工前的原始建议，T02 已按该范围执行完成（工程 `DONE`），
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
