# CoFrame R00.2-R1 最终定向修复审核包 — 复现说明

> 包名：`CoFrame-R00.2-R1-final-repair-review.zip`
> 轮次：R00.2-R1 第二次独立审核定向修复（**不是新阶段**）
> 阶段状态：`R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS`、
> `R00_2_R1_OWNER_ACCEPTANCE=PENDING_OWNER_ACCEPTANCE`

**本包不宣称"完全离线复现全部真实 FreeCut 集成"。** 包内不含完整 FreeCut 上游源码树和真实 MP4，
原因与替代方案见第 4 节。

## 1. 包内结构

```text
CoFrame-R00.2-R1-final-repair-review/
├── README-REPRODUCE.md              本文件
├── MACHINE-STATE.json               完整机器状态（Node/npm/OS/CPU/内存/Git/阶段门禁/备份哈希）
├── FREE-CUT-WORKTREE.json           FreeCut 固定 commit 与 23 项 dirty/untracked 清单
├── SHA256SUMS.txt                   包内每个条目的 SHA-256（本文件自身除外）
├── workbench/                       完整第一方源码、测试、bin、package.json、package-lock.json
│   ├── src/                         13 个模块
│   ├── tests/                       29 个 *.test.mjs + 2 个 helper
│   ├── bin/coframe-edit.mjs         开发者 CLI
│   └── package.json / package-lock.json / README.md
├── scripts/r00_2_r1/                复现/复核/打包脚本（安全扫描、P1 重审、SBOM、基准、打包）
├── docs/
│   ├── coframe-v2/acceptance/       全部验收文档（历史 + 本轮 R00.2-R1-final-*）
│   │   └── repair-artifacts/        本轮六项复现记录、Agent D/E 独立意见
│   ├── coframe-v2/edit-command-protocol.md、r002.1-fusion-matrix.md、third-party-compliance.md
│   ├── adr/014-freecut-single-source-of-truth-and-timeline-contract.md
│   ├── acceptance/phase-03-1-2-4-deferred-issues.json   唯一权威缺陷登记（160 条）
│   └── agent/                       CURRENT_STATE / TASKS / HANDOFF / KNOWN_ISSUES 等
├── .tools/r00.2-r1/
│   ├── repair-evidence/             供应链、P1 重审、静态安全、媒体 22 项、账本基准、审核包结果
│   ├── repair-runs/baseline-before-fix/   旧代码复现日志 + 首次并行全量失败日志
│   ├── repair-runs/second-review-repair/  修复后全部测试日志、逐文件计数、Git 实况
│   └── repair-backups/*/SHA256SUMS.txt    两套备份的哈希清单（备份载荷本身不重复打包）
├── .tools/r00.2/workspace/projects/r002-itest/   edit-state-hash 测试所需的真实工程 fixture
├── freecut-bootstrap/
│   ├── freecut-status.txt           FreeCut 23 项 dirty/untracked 实际清单
│   ├── freecut-local-changes.patch  FreeCut 本地已跟踪修改的完整 patch
│   ├── untracked/                   3 个 FreeCut 未跟踪文件（model-policy 相关）
│   ├── freecut-package-lock.json    FreeCut lockfile（SBOM 依据，sha256 见供应链证据）
│   └── worktree-manifest.json       commit / 分支 / 计数
└── git-state/                       根仓库与 FreeCut 的实时 Git 输出
```

## 2. 全新目录校验（必须执行）

```powershell
# 1) 解压到全新临时目录
$tmp = Join-Path $env:TEMP ("coframe-r1-final-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
Expand-Archive -Path .\CoFrame-R00.2-R1-final-repair-review.zip -DestinationPath $tmp
Set-Location $tmp

# 2) 逐文件校验哈希
$bad = 0
Get-Content SHA256SUMS.txt | ForEach-Object {
  if ($_ -match '^([0-9a-f]{64})  (.+)$') {
    $expected = $Matches[1]; $rel = $Matches[2]
    $actual = (Get-FileHash -LiteralPath (Join-Path $tmp $rel.Replace('/','\')) -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected) { $bad++; Write-Host "MISMATCH $rel" }
  }
}
Write-Host "hash mismatches: $bad"
```

期望：`hash mismatches: 0`。

## 3. 包内可执行的测试

```powershell
Set-Location <解压目录>\workbench

# 全量（顺序执行，避免两个测试文件竞争同一真实 fixture）
npm test                      # 期望 210 项：通过 208、跳过 2（FreeCut harness 缺失时的集成项）
```

**实际期望值必须现场读取，不要照抄本文档。** 本包不含 FreeCut 构建产物
(`.tools/freecut-upstream/dist/headless.html`)，因此：

| 测试 | 包内是否可运行 | 说明 |
| --- | --- | --- |
| `npm test` 全部单元/故障注入/锁竞争用例 | ✅ 可运行 | 仅用 Node 内建模块，无需 `npm install` |
| `tests/edit-state-hash.test.mjs` | ✅ 可运行 | 依赖包内 `.tools/r00.2/workspace/projects/r002-itest/project.json` |
| `tests/fault-injection.test.mjs` | ✅ 可运行 | 用真实子进程 `process.exit(137)` |
| `tests/lock-race.test.mjs`（24 进程） | ✅ 可运行 | 真实多进程 |
| `tests/concurrency.test.mjs` | ❌ **跳过** | 需要真实 FreeCut harness（`dist/headless.html`） |
| `tests/integration-r1.test.mjs` | ❌ **跳过** | 同上 |
| `tests/integration-six-ops.test.mjs` | ❌ **跳过** | 同上 |
| `npm run test:integration` | ❌ **跳过** | 同上 |
| 真实媒体 22 项断言 | ❌ 不可运行 | 需真实 MP4（见第 4 节），本包只含测量结果 JSON |
| FreeCut 定向 80 项 | ❌ 不可运行 | 需完整 FreeCut 源码树与 `node_modules` |

## 4. 需要真实开发环境的测试

以下测试**必须在真实开发环境**执行，本包只提供结果与证据：

1. **真实 FreeCut 集成（2 项）**、**FreeCut 定向回归（6 文件 / 80 项）**、**跨进程并发（5 项）**
   需要按第 5 节 bootstrap 出真实 FreeCut 工作树并 `npm install` + 构建 `dist/headless.html`。
2. **真实媒体 22 项断言** 需要三份真实 MP4
   （`.tools/r00.2-r1/artifacts/r1-before.mp4`、`r1-after-commands.mp4`、`r1-after-manual.mp4`）
   与 FFmpeg 9.1。包内只含 `repair-evidence/media/render-change-verification-22.json`
   （22/22 PASS 的实测结果与逐项测量值）。
3. **模型合规隔离** 需要运行中的预览服务 `http://127.0.0.1:4174/`。本轮该门禁为 `NOT_RUN`。
4. **依赖漏洞 advisory 扫描** 需要 npm/PyPI 离线 advisory 数据或联网授权。本轮 `NOT_RUN`。

## 5. FreeCut 环境 bootstrap（从固定 commit 精确重建）

```powershell
# 固定基线
git clone <FreeCut 远端> .tools/freecut-upstream
git -C .tools/freecut-upstream checkout 5ceeeb388eef5423640b7db157706274bf1b8165

# 应用本地修改与未跟踪文件
git -C .tools/freecut-upstream apply <解压目录>\freecut-bootstrap\freecut-local-changes.patch
Copy-Item -Recurse -Force <解压目录>\freecut-bootstrap\untracked\* .tools\freecut-upstream\

# 校验
git -C .tools/freecut-upstream rev-parse HEAD          # 必须是 5ceeeb388eef5423640b7db157706274bf1b8165
git -C .tools/freecut-upstream status --porcelain --untracked-files=all   # 必须与 freecut-status.txt 一致（23 项）

# 安装并构建 harness
Set-Location .tools\freecut-upstream
npm ci
npm run build:headless     # 或仓库既有构建命令；需生成 dist/headless.html
```

## 6. 本轮修复内容速查

| 缺陷 | 一句话 | 生产代码 | 回归测试 |
| --- | --- | --- | --- |
| A01 | v2 sidecar 历史未与 ledger 对照，已执行命令被判 new 并重复执行 | `workbench/src/state-store.mjs` | `tests/history-consistency.test.mjs` |
| A02 | v1 迁移采用较低 revision，忽略更高来源 | `workbench/src/state-store.mjs` | `tests/legacy-revision-conflict.test.mjs` |
| A03 | 损坏/空 ledger 被当作无历史 → revision 0 | `workbench/src/state-store.mjs` | `tests/corrupt-ledger-init.test.mjs` |
| B01 | journal 文档未与 afterHash 校验，篡改可覆盖人工成果 | `workbench/src/journal.mjs` | `tests/journal-afterhash.test.mjs` |
| C01 | 硬链接不可用时 rename 降级会替换竞争者锁 | `workbench/src/journal.mjs`、`src/command-schema.mjs` | `tests/lock-exclusive-create.test.mjs` |
| C02 | 为查末尾换行整读账本，>64 MiB 永久不可追加 | `workbench/src/durable-fs.mjs`、`src/journal.mjs` | `tests/ledger-large-append.test.mjs` |

详细结论见 `docs/coframe-v2/acceptance/R00.2-R1-final-repair-report.md`，
测试事实见 `R00.2-R1-final-test-matrix.md`，风险见 `R00.2-R1-final-risk-register.md`。

## 7. 边界声明

- 本包是**工程交付物**，不是负责人验收结论。
- 阶段状态保持 `IN_PROGRESS_NOT_PASS`；R00.2.5 / R01 / Phase 08 均未授权。
- 旧 Phase 与 R00/R01 的正式映射仍为 `UNVERIFIED`。
- 许可证/SBOM 为证据完整性（`REVIEW_READY`），不替代法律或负责人正式合规结论。
- 包内不含 `.env` 值、Token、私钥或私人媒体。
