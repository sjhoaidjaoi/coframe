# 工程同步验证记录（2026-12-11 19:00–19:25 Asia/Shanghai）

> 本记录只登记**本次真实执行**的命令与结果。未执行的项一律标 `NOT_RUN` 并说明原因。
> 自动化结果不等于人工验收，更不等于阶段 PASS。

## 1. 环境

| 项 | 实测值 |
| --- | --- |
| 操作系统 | Windows（`C:\Users\wangiii\Desktop\coframe`） |
| Shell | PowerShell 7（`pwsh -Command`），受文件沙箱 `workspace-write` 约束 |
| Node | `v24.22.2` |
| Git | 仓库根 `main`，`origin` = `https://github.com/sjhoaidjaoi/coframe.git` |
| Python | 未在本次验证中使用（仅清理 mypy 缓存，未运行后端测试） |
| MySQL / FFmpeg | 本次未启动后端与渲染链路（见 §4） |

## 2. 清理后的运行性验证

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| Node 可用 | `node --version` | `v24.22.2`，exit 0 |
| 命令层入口可运行 | `node workbench/bin/coframe-edit.mjs --help` | 打印完整用法，exit 0（日志 `.tools/engineering-sync-20261211/cli-help.txt`） |
| 依赖完整性 | `workbench/package-lock.json` 存在；`.tools/freecut-upstream/node_modules` 与 `dist` 未被清理 | 未因清理而改变 |
| 配置检查 | `.env`、`.env.test`、`.env.example` 均在位且未被提交 | 通过 |

## 3. 自动化测试

### 3.1 真实 PASS

| 用例 | 命令 | 结果 |
| --- | --- | --- |
| 时间线基础单测 | `node --test --test-isolation=none tests/time.test.mjs`（工作目录 `workbench`） | **10/10 PASS，exit 0** |

### 3.2 无法确定性执行（BLOCKED）

| 用例 | 现象 | 判定 |
| --- | --- | --- |
| `tests/concurrency.test.mjs` | pass 0 / fail 5，失败来自 `spawn EPERM` | `BLOCKED`（沙箱禁止 Node 子进程管道） |
| `tests/fault-injection.test.mjs` | pass 0 / fail 10，同上 | `BLOCKED`（同上） |
| `tests/edit-state-hash.test.mjs` | pass 20 / fail 21；`AssertionError: fixture must contain a video item`（`workbench/tests/edit-state-hash.test.mjs:34`） | `BLOCKED`（共享 fixture 被前序测试清空：`.tools/r00.2/workspace/projects/r002-itest/project.json` 当前 `timeline.items` 为空） |
| 其余已单文件执行项 | `acceptance-closure` 15/15、`add-text-transition` 10/10、`command-schema` 8/8、`corrupt-ledger-init` 6/6、`history-consistency` 7/7、`idempotency` 12/12（各自 fail 0，但退出码未能被脚本正确捕获） | 断言全通过，**记为“断言通过、退出码未取证”**，不作为 PASS 依据 |
| `workbench` 全量套件 | `node --test --test-isolation=none "tests/**/*.test.mjs"` 在 `journal.test.mjs` 的 “a real child process exit after a partial append remains repairable exactly once” 处挂起，进程不退出 | `BLOCKED`，已终止（日志 `.tools/engineering-sync-20261211/workbench-full-isolation-none.log`） |
| `tests/integration-t01.test.mjs`（真实 Chrome + 真实上游渲染） | 本次未重跑 | `NOT_RUN`：需完整 FreeCut 构建与浏览器环境，且会写真实渲染产物；本轮不重复历史集成 |

### 3.3 结论

- 本机**无法复现** `TEST_ACCEPTANCE.md` 记载的 `236/236 PASS`。原因已定位为**测试环境与共享 fixture 的状态依赖**，
  不是本轮清理引入的回归：
  1. 沙箱禁止 Node `child_process` 管道（`spawn EPERM`）——影响所有需要起子进程的用例；
  2. `acceptance-closure` 等用例会重置 `.tools/r00.2/workspace/projects/r002-itest/`，导致后续 `edit-state-hash` 读到空 fixture。
- 因此本项目“全量自动化测试可通过”这一结论**只能在具备完整子进程权限、且测试串行/隔离的机器上成立**，
  本记录不宣称通过。已登记为环境依赖风险（见 `docs/agent/KNOWN_ISSUES.md` 待补条目与
  `docs/PROJECT_STATUS.md` §8）。
- 本轮清理**未触及** `workbench/src`、`workbench/tests`、上游仓库与 fixture 内容，故不构成代码回归。

## 4. 未执行（NOT_RUN）与原因

| 项 | 原因 |
| --- | --- |
| 后端 `pytest` | 需要 MySQL 8.x 实例与后端依赖环境；本轮为工程整理任务，未启动服务 |
| 类型检查（mypy / tsc） | 未安装/未配置在本次路径内；mypy 缓存已清理，重新运行需完整 Python 依赖 |
| 前端构建（Vite） | 需 `.tools/freecut-upstream` 完整安装后构建；本轮不重复上游构建 |
| 真实启动工作台并导入/预览/导出 | 需浏览器自动化与真实素材；历史证据已有 R00.2.4/T01 的 MP4 渲染，本次未重放 |
| FreeCut 全量 5,107 项测试 | 负责人此前已明确不重跑，保持 `NOT_RUN` |

## 5. 人工验收

全部 `OWNER_REVIEW_REQUIRED`。本次为工程整理，不产生任何人工验收结论，
也不修改 `docs/coframe-v2/acceptance/` 下任何既有验收判定。

## 6. 事实更正：`removeTransition` 能力误判（只改文档，不改代码）

### 6.1 证据

| 位置 | 实测内容 |
| --- | --- |
| `.tools/freecut-upstream/src/headless/edit-op-support.ts:29` | `EditOperationName` 联合类型中**包含** `'removeTransition'` |
| `.tools/freecut-upstream/src/headless/edit-ops.ts:199-205,461` | 存在 `applyRemoveTransition(op)` 并注册进 `OP_HANDLERS` |
| `workbench/src/op-plans.mjs` | `PLANNERS` 仅 8 项：`addClip`/`moveClip`/`splitClip`/`trimClip`/`removeClip`/`setVolume`/`addText`/`addTransition`；**无 `removeTransition`** |
| `workbench/src/op-plans.mjs:1163` | `operationType: 'removeTransition'` 只出现在 `addTransition` 的 `inverse` 声明里，不是 planner |
| `workbench/src/command-schema.mjs` | `OPERATION_TYPES` 不含 `removeTransition` → 命令层按设计返回 `UNSUPPORTED_OPERATION` |

### 6.2 结论

- **上游具备 `removeTransition` 能力**；“上游没有”属误判。
- **真实缺口在 CoFrame 命令层**：缺 planner，所以命令层拒绝是正确行为（不做伪造“已撤销”）。
- 由此，`T01-TRANSITION-UNDO-01` / `RISK-039` 的性质从“上游不可修复”变为“命令层可补齐，需授权”，风险**保持 OPEN**。

### 6.3 本次改动范围

- 更正：`docs/coframe-v2/t01-edit-command-contract.md`（§1、§3.3 附近两处）、
  `docs/agent/KNOWN_ISSUES.md`（`T01-TRANSITION-UNDO-01`）、`docs/10-risk-register.md`（`RISK-039`）、
  `docs/agent/CURRENT_STATE.md`、`docs/agent/TASKS.md`、`docs/agent/HANDOFF.md` 中的同源表述。
- **未修改**：`docs/coframe-v2/acceptance/` 下任何验收记录与状态 JSON（历史证据保持原样，其原始表述作为
  “当时的判断”保留），也未改动任何源码或测试。

## 7. 复现命令清单

```powershell
node --version
node workbench/bin/coframe-edit.mjs --help
cd workbench; node --test --test-isolation=none tests/time.test.mjs
# 全量（本机 BLOCKED，会挂在 journal.test.mjs 的子进程用例）
node --test --test-isolation=none "tests/**/*.test.mjs"
```

> 在具备完整子进程权限的机器上，建议按 `workbench/tests/` 的隔离方式串行运行，并在每次运行前复原
> `.tools/r00.2/workspace/projects/r002-itest/project.json` 的真实 fixture，否则 `edit-state-hash` 会因共享状态失败。
