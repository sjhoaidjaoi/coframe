# 下一阶段开发任务建议

更新日期：2026-12-11
状态：**建议，未授权**。在负责人书面授权前，任何 Agent 不得按本文件开工。
当前门禁：R00.2.5-T01 处于 `PENDING_OWNER_ACCEPTANCE`，验收完成前不得进入 T02。

## 1. 建议任务

| 项 | 内容 |
| --- | --- |
| 任务编号 | `R00.2.5-T02` |
| 任务名称 | `batchEdit` 原子批量编辑与全量回滚 |
| 建议依据 | `docs/coframe-v2/mvp-prototype-roadmap.md` §4（MVP-01 工具层收尾） |
| 所属路线 | MVP-01 → V0.1 |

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
- `workbench/src/executor.mjs`（事务包裹、失败回滚）
- `workbench/src/state-store.mjs` / `journal.mjs`（仅限批量事务所需的最小扩展）
- `workbench/tests/batch-edit.test.mjs`（新增）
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
