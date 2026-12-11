# Agent D — 独立只读缺陷复核（R00.2-R1 第二轮）

- 角色：Agent D，独立只读审核（六项缺陷是否真正修复、是否存在回归、断言是否有效）
- 约束遵守：不创建/修改/移动/删除仓库文件；不执行 Git 写操作；探针脚本只写在 `%TEMP%`
- 说明：第 1 节是 MAIN 对 Agent D 原始结论的归档；第 2 节是 MAIN 对其**阻断项**的复核与定性，
  两者都保留，不互相覆盖。

## 1. Agent D 原始结论（归档）

### 方法与限制

先静态读生产源码（`state-store.mjs` 1602 行、`journal.mjs` 1055 行、`durable-fs.mjs` 433 行、
`executor.mjs` 732 行等），再用六个新测试文件佐证，并写 `%TEMP%` 探针做可执行验证。

**测试运行限制**：`node --test ...` 在沙箱内 `spawn EPERM`（runner 每个文件 spawn 子进程）。
Agent D 改为逐文件进程内执行 `node tests/<file>.mjs`。需要真实子进程的用例无法运行
（见 NOT_RUN）。

### 逐项判定

| 缺陷 | 判定 | 关键证据（生产源码） |
| --- | --- | --- |
| A01 | **FIXED** | `state-store.mjs:1315` 调用 `auditV2History`；`:941-961` 按稳定身份 + fingerprint 对照；`:962-974` 缺失/领先即置门禁；`:1329-1339` 只追加并持久化标志；`executor.mjs:391-413` 门禁在 bridge 之前，`:365-368` replay 在门禁之前。探针：删除 ledger 后已知命令 → `coframe.edit-result-replay/v1`、`bridgeCalls: 0`；新命令 → `rejected RECOVERY_REQUIRED`、`bridgeCalls: 0` |
| A02 | **FIXED** | `state-store.mjs:490-496` 审计在 marker/ledger 导入/v2 sidecar 写入之前；`:1011-1074` 五类问题；`:536,566-592` 抛 `MIGRATION_CONFLICT` + 只读报告 `legacyRevisionConflict`；`:602` 非冲突时 `maximum === v1-sidecar.revision`，不是 min/max 仲裁。测试断言 v1 sidecar 字节不变 |
| A03 | **FIXED** | `state-store.mjs:781-787` `classifyHistorySource`；`:1412-1426` `chronicDamage` 在写文件前抛 `STATE_CORRUPTED`；`:1435-1449` 仅当全部来源 `absent` 才允许 revision 0。测试固定了分类词汇并断言字节保留 |
| B01 | **FIXED** | `journal.mjs:798` `assertTransactionConsistency` 在 `targetsFor`（`:799`）与写循环（`:802`）之前；`:708-784` 六项校验；`:1017-1025` 转成一个 `*.conflict-*.json`。探针：3 次 reconcile 均 `RECOVERY_CONFLICT`、恰好 1 个 conflict 文件、原 journal 仍 `prepared`、project 字节不变 |
| C01 | **FIXED** | `journal.mjs:151` 唯一发布原语是 `fs.linkSync`；`:156-166` 无任何 rename 降级，直接 `LOCK_EXCLUSIVE_CREATE_UNSUPPORTED`；`:318-339` stale reclaim guard + inode 复核保留；`executor.mjs:146,214` 与 `bin/coframe-edit.mjs:183` 同一锁。测试用 patch 证明"锁从不经 rename 发布" |
| C02 | **FIXED** | `durable-fs.mjs:233-237` `appendNeedsNewlineSeparator` 只读末尾 1 字节（含 dev/ino 复核）；`journal.mjs:650` 改用它；严格 JSONL 解析、append-only、重复身份冲突均保留。测试用真实 71,368,760 字节账本 |

### Agent D 的回归扫描结论

"逐行比对了 `journal.mjs`（139 行删除）、`state-store.mjs`（277 行）、`executor.mjs`（11 行）等
的每一处删除，**全部是替换为更弱实现之外的等价或更强实现**，没有移除任何安全检查。"
保留确认项：v1 sidecar 逐字节备份、tombstone、`recoveryUnverified` 门禁、journal 前后置哈希、
journal schema 校验、oplog `txnId+seq`、torn-tail quarantine、stale reclaim guard、
`package.json` 的 `--test-concurrency=1` 顺序化修复。

Agent D 还确认了三项必需检查：
- **replay 先于门禁**：`executor.mjs:365-368` 在 `:391-413` 之前；探针在被门禁阻断的工程上
  已知命令仍返回 replay、`bridgeCalls: 0`，新命令 `RECOVERY_REQUIRED`、ledger 不变。
- **conflict 记录**：文档篡改 → 恰好 1 个 `*.conflict-*.json`，原 journal 不变。
  但**哈希字段篡改**只抛 `JOURNAL_SCHEMA_INVALID`，产生 0 个 conflict 记录。
- **未发现上一轮修复回归**。

### Agent D 的测试质量判定

| 测试文件 | 结果 | 判定 |
| --- | --- | --- |
| `history-consistency.test.mjs` | 7/7 | MEANINGFUL（bridge stub 会抛异常，断言 `calls.length === 0`；旧代码 6 项失败）。第 7 项为正向对照。轻微宽松：接受 4 种错误码 |
| `journal-afterhash.test.mjs` | 8/8 | MEANINGFUL。哈希字段篡改用例接受两种错误码，归因不够精确 |
| `lock-exclusive-create.test.mjs` | 8/8 | MEANINGFUL（2/8 为判别性）。第 3 项旧代码也会通过，属纵深防御 |
| `ledger-large-append.test.mjs` | 3/3 | 上限判别有效（真实 71.4 MB），但**"不整读文件"属性未被断言**（`appendMs` 只作 diagnostic） |
| `legacy-revision-conflict.test.mjs` | 6/6 | 4 项为判别性；**第 4 项（revision 反转）近乎空断言**，因为 `revisionAfter=4 > sidecar=2` 已由另一规则命中 |
| `corrupt-ledger-init.test.mjs` | 6/6 | MEANINGFUL，六个文件中最强（固定了新分类词汇与字节保留） |

### Agent D 提出的残余风险（生产代码）

1. **A01 门禁是单向/粘性的**：`auditV2History:887-888` 从已存标志重新播种，一旦为 true
   永不回到 false；`recover()` 也无法清除；只能人工改 sidecar 解除。fail-closed 但没有文档化出口。
2. **A01 交叉校验窗口 = 200**：`appliedCommands` 上限 200，超过窗口的 ledger 记录被删除无法发现
   （ledger 无哈希链锚点）。
3. **A02 审计是单向的**：来源 revision **低于** sidecar 时不报冲突，历史被截断会被静默采纳；
   报告里"只有全部来源一致时才迁移"的措辞强于代码。
4. **oplog torn tail 被归类为 `damaged`**：`historySources` 把 `corruptLines`（含 `tornTail`）
   传给 `hardCorruption`，使 `'torn'` 对 oplog 不可达；`executor.mjs:309-322` 的
   `JSONL_TORN_TAIL_UNVERIFIABLE` 分支对 oplog 成为死代码，孤立 torn tail 无法被 journal 修复。
   仍 fail-closed，但比文档宣称的"容忍末尾残行"更严格。
5. **B01 step 顺序未约束**：当前工程哈希前置检查在写循环内，手工构造 `[ledger, sidecar, project]`
   顺序的 v2 journal 会先写 ledger/sidecar 再抛冲突（探针已复现）。CoFrame 自身从不产生该顺序，
   可利用性需要已能写 journal 目录的权限。
6. **B01 哈希字段篡改不产生 conflict 记录**（`JOURNAL_SCHEMA_INVALID` 不在捕获列表）。
7. **C02 上限只是 64 MiB → 256 MiB**：`parseJsonLines` 的 `maxBytes` 仍是整读上限，>256 MiB 仍不可追加；
   每次追加两次全量解析（O(n)），无性能断言。
8. **`workbench/src/state-store-r0024.mjs` 是修复前的逻辑副本**，全仓库无引用（死文件），
   但若将来被 import 会静默重新引入 A02/A03。
9. 审计期间有其他 Agent 并发写入 `docs/`（本轮文档），`src/`、`tests/` 在 19:42 后未变。

### Agent D 的 NOT_RUN

- 文档化的 `node --test` / `npm test` 调用（沙箱 `spawn EPERM`）；
- `concurrency`、`fault-injection`、`legacy-migration`（7 项真实子进程退出）、
  `torn-tail-repair`（1 项）、`recover-locking`（1 项）、`lock-race`（2 项多进程）；
- `integration-*`（会改写真实 fixture，违反只读授权）；
- 真实目录符号链接拒绝（沙箱无法创建）。

**Agent D 结论**：六项缺陷全部 `FIXED`；无上一轮修复回归；1 项阻断级发现（见下）+ 9 项非阻断风险。

### Agent D 的阻断级发现（原文要点）

> 新增测试 `workbench/tests/journal-security.test.mjs` 在本机失败：
> "a symlinked project directory is rejected before any journal write"。
> 根因：Windows/Node v24.22.2 下 `lstatSync` 把目录 **junction** 报告为
> `isSymbolicLink() === false`，因此 `ensureSafeDirectory` / `assertSafeDirectoryPath`
> 接受它。Agent D 复现了 **workspace 根部逃逸**：`projects/<id>` → junction，
> `writeJournal` 成功并把 `coframe/journal/…` 写到 junction 目标（workspace 根之外）。
> 建议：在 `assertSafeDirectoryPath` / `ensureSafeDirectory` 中用
> `fs.realpathSync` 做包含性比较，或直接拒绝 reparse point。

## 2. MAIN 对该阻断项的独立复核与定性（新增）

### 2.1 复核方法与结果

MAIN 用两个环境分别重跑同一场景。

**A. 默认 `workspace-write` 沙箱（Agent D 的环境）**

```text
created=junction
isSymbolicLink=false
isDirectory=true
realpath=C:\Users\...\Temp\...\link          ← 未解析到目标
containsOutsideTarget=false
writeJournal=SUCCEEDED ...\projects\linked-project\coframe\journal\txn-history-1.json
outsideEntries= ["coframe"]
```

→ **Agent D 的复现成立**：在默认沙箱下确实发生了写出 workspace 根之外。

**B. `danger-full-access`（正常 Windows 语义，也是交付代码真实运行的语义）**

```text
JUNCTION_CREATED
THREW=SYMLINK_REJECTED:directory component must not be a symbolic link
OUTSIDE_ENTRIES=[]
```

→ `lstatSync(junction).isSymbolicLink()` 在正常 Windows 语义下为 **true**，
`ensureSafeDirectory` 正确抛出 `SYMLINK_REJECTED`，**没有任何文件被写到根之外**。

同一场景下 `journal-security.test.mjs` 全量结果：

| 环境 | 结果 |
| --- | --- |
| 默认沙箱（Agent D） | 4 pass / 1 fail / 1 skip |
| `danger-full-access`（MAIN 最终验收运行） | 6 pass / 0 fail / 0 skip |

日志：`.tools/r00.2-r1/repair-runs/second-review-repair/journal-security-detail.log`

### 2.2 MAIN 的定性

1. **不是本轮六项修复引入的缺陷，也不是上一轮修复的回归。** `ensureSafeDirectory` /
   `assertSafeDirectoryPath` 的 reparse-point 判定逻辑本轮未被修改（本轮未改这两个函数）。
2. **差异来自执行环境的文件系统虚拟化**，不是 CoFrame 逻辑差异：默认沙箱的 FS 垫片不向
   Node 暴露 junction 的 reparse 位，`lstatSync` 因此报告为普通目录。
3. **交付代码在正常 Windows 语义下行为正确**：junction 被拒绝，无越界写入。
   本轮全部验收测试（`npm test` 210/210）即在正常语义下执行。
4. **但仍保留为需处理的风险**：包含性判定依赖 `isSymbolicLink()`，而该判定的可靠性取决于
   宿主/文件系统/重定向器的实现。使用 `fs.realpathSync` 做包含性比较可以消除这一依赖，
   属**纵深加固**，不属本轮六项缺陷范围。

### 2.3 MAIN 的决定

- **本轮不修改** `durable-fs.mjs` 的路径包含语义。理由：不是六项缺陷、不是回归；在修复轮末尾
  改安全不变量属扩大范围；且当前正常环境下行为已验证正确。
- 登记为 **RISK-18**（`PENDING_MANUAL`），并把"用 `realpath` 做包含性比较 / 拒绝 reparse point"
  列为下一轮（需负责人单独授权）的第一优先加固项。
- 交付说明中明确：**审核包内 `journal-security.test.mjs` 需在正常 Windows 语义下运行**；
  在本会话默认沙箱下运行会因 FS 垫片而失败，属环境行为而非代码行为。

### 2.4 其他 Agent D 残余风险的处置

| Agent D 风险 | MAIN 处置 | 去向 |
| --- | --- | --- |
| A01 门禁粘性（无法解除） | 确认存在；本轮不新增"清除"接口（会引入新的写路径，需授权）。已在报告与行为说明中列为已知边界 | RISK-19 |
| A01 200 条窗口 | 确认为设计上限；本轮未改 | RISK-20 |
| A02 审计单向 | 确认为刻意保守取舍；已写进 A02 说明与风险登记 | RISK-05（既有） |
| oplog torn tail 归为 damaged | 确认；比文档更严格，仍 fail-closed。本轮未改（属既有 E1-FIX 行为范围） | RISK-21 |
| B01 step 顺序未约束 | 确认探针可复现；利用前提是已能写 journal 目录。本轮不加固 | RISK-22 |
| B01 哈希字段篡改无 conflict 记录 | 确认；项目仍被阻断（`RECOVERY_FAILED`），只是缺人工评审物 | RISK-23 |
| C02 上限 256 MiB / 两次全量解析 | 确认；C02 只承诺解除 64 MiB 限制 | RISK-04（既有，扩展说明） |
| 死文件 `state-store-r0024.mjs` | 确认无引用。**不删除**（任务书禁止清理既有未跟踪文件） | RISK-24 |
| 并发文档写入 | 由 MAIN 自身产生，非第三方；最终哈希以 `SHA256SUMS.txt` 为准 | — |

**MAIN 对 Agent D 阻断项的最终定性**：`ENVIRONMENT_DEPENDENT`，不等于 `FIXED`，
也不等于交付代码缺陷；已登记 RISK-18 并列为下一轮第一优先加固项。
