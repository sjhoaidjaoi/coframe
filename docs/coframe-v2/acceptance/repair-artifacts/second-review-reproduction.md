# 第二次独立审核六项缺陷：复现记录与证据索引

更新时间：2026-12-10（Asia/Shanghai）

## 0. 复现原则

**先写脚本、先跑失败、再改生产代码。** 本轮 6 个回归测试文件在修改生产代码之前就已写好并真实执行，
在旧代码上取得 27 项真实失败（11 项为正向对照，旧代码本就应通过）。因此这些测试不是
"为迎合新实现而写"，而是缺陷的可执行证明。

复现命令（旧代码，生产文件尚未修改）：

```powershell
cd C:\Users\wangiii\Desktop\coframe\workbench
node --test --test-isolation=none tests/journal-afterhash.test.mjs tests/lock-exclusive-create.test.mjs `
  tests/ledger-large-append.test.mjs tests/history-consistency.test.mjs `
  tests/legacy-revision-conflict.test.mjs tests/corrupt-ledger-init.test.mjs
```

日志：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-all-six.log`

旧代码下结果：`tests 38 / pass 11 / fail 27`，`EXIT=1`。

## 1. A01 — v2 sidecar 与 ledger/oplog/journal 历史一致性

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 6 |
| 关键断言 | `the FreeCut bridge must not be called` → 实测 `1 !== 0`（bridge 被调用 1 次） |
| 失败用例 | `a missing ledger never turns a recorded command into a new edit`；`a valid but empty ledger file …`；`a ledger missing only the claimed record is repaired instead of re-executed`；`a ledger record with the same identity but a different request fingerprint fails closed`；`new commands are blocked while the history source is incomplete`；`a sidecar claiming history with no ledger and no op log still blocks new writes` |
| 正向对照（旧代码即通过） | `a fully consistent sidecar, ledger and op log still allows a new command` |
| 复现要点 | 写 schema 合法的 v2 sidecar（revision 1，`appliedCommands` 含完整 `EditResult`），`idempotency.jsonl` 不存在；提交同一命令 → `resolveIdempotency` 返回 `new`，命令进入执行链并真实调用 bridge |
| 修复后 | `7/7 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-a01.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/history-consistency.log`

## 2. A02 — v1 迁移 revision 冲突

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 5 |
| 关键断言 | 迁移必须 `MIGRATION_CONFLICT` 且 v1 sidecar 字节不变 → 实测迁移成功并采用 `revision=2`，丢失 oplog 的 revision 6 |
| 失败用例 | oplog 更高 revision；ledger 更高 revision；committed journal 更高 revision；`revisionBefore > revisionAfter` 反转；"冲突后不得采纳最大值" |
| 正向对照 | `agreeing history sources still migrate at their shared revision` |
| 复现要点 | v1 sidecar `revision=2` + `appliedCommands`；oplog `command-applied` 到 `revisionAfter=6`；调用 `loadEditState` |
| 修复后 | `6/6 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-all-six.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/legacy-revision-conflict.log`

## 3. A03 — 损坏 / 空 ledger 初始化 revision 0

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 5 |
| 关键断言 | 必须 `STATE_CORRUPTED` 且不生成 sidecar/oplog → 实测写出 revision 0 sidecar 与 `state-initialized` |
| 失败用例 | 损坏 ledger 无 sidecar；有效空 ledger 文件；部分有效 ledger；损坏 oplog 无 sidecar；有可读 sidecar 时损坏 ledger 不被静默覆盖 |
| 正向对照 | `a truly new project still initializes at revision zero` |
| 复现要点 | 删除 sidecar；写入损坏行到 `idempotency.jsonl`（或 0 字节文件）；调用 `loadEditState` |
| 修复后 | `6/6 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-all-six.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/corrupt-ledger-init.log`

## 4. B01 — Journal 目标文档与 afterHash

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 4 |
| 关键断言 | 篡改 `steps[0].document` 后必须抛 `RECOVERY_CONFLICT` 且 `project.json` 字节不变 → 实测被篡改文档写盘并"成功" |
| 失败用例 | 文档哈希 ≠ afterHash；篡改 journal 应生成 1 个 conflict 记录；journal 级与 step 级 afterHash 不一致；sidecar 的 projectId/revision 关联 |
| 正向对照（旧代码即通过） | 正常 before 应用；正常 after 不重写；第三种人工 hash 冲突；中途中断恢复 |
| 复现要点 | `makeTransaction()` 后把 `steps[0].document.timeline.masterBusDb` 改为 `-77`，保留原 `projectHashAfter`；调用 `applyTransaction` |
| 修复后 | `8/8 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-b01.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/journal-afterhash.log`

## 5. C01 — 不安全 rename 锁降级

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 2 |
| 关键断言 | 硬链接不可用时必须 fail-closed；竞争者锁不得被替换 → 实测 `fs.renameSync` 降级覆盖了竞争者锁并返回成功 |
| 失败用例 | `lock acquisition fails closed when the filesystem cannot hard-link`；`a competing lock created inside the exclusive-create window is never replaced` |
| 正向对照（旧代码即通过） | 正常原子路径；活锁阻断；stale 锁回收；跨主机 fail-closed；release 只删自己 token |
| 复现要点 | 打补丁令 `fs.linkSync` 抛 `EPERM`，并钩住 `fs.renameSync` 检测锁是否经 rename 发布 |
| 修复后 | `8/8 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-all-six.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/lock-exclusive-create.log`

## 6. C02 — 64 MiB 账本追加限制

| 项 | 内容 |
| --- | --- |
| 复现失败项 | 3 |
| 关键断言 | >64 MiB 账本必须可追加 → 实测 `FILE_TOO_LARGE`（`appendGuarded` 整读文件） |
| 失败用例 | >64 MiB 正常追加；>64 MiB 重复身份冲突检测；>64 MiB 且无末尾换行 |
| 复现规模 | 72 条合法记录，文件 > 64 MiB（断言 `bytes > 64*1024*1024`） |
| 修复后 | `3/3 PASS` |

证据：`.tools/r00.2-r1/repair-runs/baseline-before-fix/repro-all-six.log`、
`.tools/r00.2-r1/repair-runs/second-review-repair/per-file/ledger-large-append.log`

## 7. 汇总

| 缺陷 | 旧代码失败 | 旧代码通过（对照） | 修复后 | 修复文件 |
| --- | ---: | ---: | --- | --- |
| A01 | 6 | 1 | 7/7 PASS | `state-store.mjs` |
| A02 | 5 | 1 | 6/6 PASS | `state-store.mjs` |
| A03 | 5 | 1 | 6/6 PASS | `state-store.mjs` |
| B01 | 4 | 4 | 8/8 PASS | `journal.mjs` |
| C01 | 2 | 6 | 8/8 PASS | `journal.mjs`、`command-schema.mjs` |
| C02 | 3 | 0 | 3/3 PASS | `durable-fs.mjs`、`journal.mjs` |
| **合计** | **27** | **11** | **38/38 PASS** | 4 个源文件 |

## 8. 相关 artifacts

| 文件 | 内容 |
| --- | --- |
| `agent-d-independent-review.md` | Agent D 独立只读复核（六项是否真正修复、是否有回归、断言是否有效） |
| `agent-e-integrity-audit.md` | Agent E Git / 安全 / 许可证 / 完整性审查 |
| `../../../../.tools/r00.2-r1/repair-runs/baseline-before-fix/` | 旧代码复现日志（未删除） |
| `../../../../.tools/r00.2-r1/repair-runs/second-review-repair/` | 修复后全部日志 |
