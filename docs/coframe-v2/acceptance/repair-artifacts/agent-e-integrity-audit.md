# Agent E — Git / 安全 / 许可证 / 工程完整性独立审查（R00.2-R1 第二轮）

- 角色：Agent E，独立只读审查
- 执行时间：2026-12-10 20:15–20:40（+08:00）= 12:15–12:40Z
- 约束遵守：未创建、修改、移动或删除仓库内任何文件；未执行任何 Git 写操作。
- 说明：本文件是 MAIN 对 Agent E 原始结论的**逐字归档**，仅补充了后续处理结果一节。

环境限制（原始记录）：Windows 沙箱禁止子进程管道捕获；`git` 需裸命令执行；`npm` 需
`cmd /c` 调用；`node --test` 需 `--test-isolation=none` 与显式文件路径。禁止递归扫描
`.tools/phase-*`、`.tools/python`、`.venv`。

---

## 1. Git 状态 — PASS（附证据陈旧风险，见 B2）

**根仓库** — 分支 `main`；`git rev-parse HEAD` → `4cf0e0a1b1bf7b3d42daa8a84926c27caa96fac4`。

`git status --short --branch`（完整输出）见
`.tools/r00.2-r1/repair-runs/second-review-repair/git-status-short-branch.txt`。

- **tracked 修改：28；untracked：31；状态条目合计：59。**
- `git diff --stat` → `28 files changed, 3409 insertions(+), 623 deletions(-)`
  （另有 `workbench/bin/coframe-edit.mjs`、`workbench/src/executor.mjs` 的 CRLF 警告）。
- 分支 `ahead 1`（一个未推送提交 `feat: checkpoint phases 03-07.1 and R00.2 control layer`，
  提交时间 `2026-12-10T11:10:22+08:00`）。

**FreeCut 工作树** — HEAD `5ceeeb388eef5423640b7db157706274bf1b8165`，**与固定基线完全一致**；
分支 `main`。`git status --porcelain --untracked-files=all` → **20 modified + 3 untracked = 23 项**，
与 `R00.2-R1-repair-report.md` §2 记录的 23 项一致；路径清单与
`repair-evidence/git-final-status.txt` 的 23 条**完全相同**。

- **本轮未修改任何 FreeCut 文件 — PASS（mtime 证据）**：23 个 dirty 路径的
  `LastWriteTimeUtc` 全部为 **2026-12-09**（10:27:43Z … 12:37:23Z），早于本轮备份
  （2026-12-10T04:18Z / 11:29Z）。FreeCut 下唯一的近期写入是 vitest 构建缓存
  `node_modules/.vite/vitest/...`（2026-12-09T09:34:53Z），非源文件。
- **无进行中的 Git 写操作**：`.git/MERGE_HEAD`、`rebase-merge`、`rebase-apply`、
  `CHERRY_PICK_HEAD`、`BISECT_LOG`、`index.lock` 均不存在；`git stash list` 为空
  （根仓库与 FreeCut 均空）。仅存在 `FETCH_HEAD`（fetch 痕迹，非写操作）。

## 2. 备份完整性 — PASS

`.tools/r00.2-r1/repair-backups` 下正好两套：`20261210T041835071Z`、
`20261210T112920060Z`。

| 项 | `20261210T041835071Z`（历史） | `20261210T112920060Z`（本轮） |
| --- | ---: | ---: |
| 递归文件总数 | **73** | **56** |
| 备份载荷文件 | **72** | **55** |
| `SHA256SUMS.txt` 条目 | 72 | 55 |
| 含 manifest 总字节 | **857,564** | **792,879** |
| 不含 manifest 字节 | **849,822** | **787,143** |
| `SHA256SUMS.txt` SHA-256 | `421f2b233dc92cd22b3544cb7a5566556050532d3a6d25fa9ffae2db466faa8d` | `b0ed46320e7e8dab85c923adeea7292361340f62ab35c8885cb210836843004c` |

- (a) 历史集存在，73 文件 = 72 备份 + manifest，与报告 §2 的 72 文件 / 849,822 字节 /
  manifest 哈希 `421f2b23…a8d` **逐字节一致**。
- (b) 本轮集存在，55 备份 + `SHA256SUMS.txt`。
- (c) 本轮集哈希复验：**55/55 一致，0 不符，0 缺失**。
- 追加检查历史集：**72/72 一致，0 不符，0 缺失**。
- **快照漂移（风险，非哈希失败）**：本轮集 manifest 与**当前**工作树比对，
  **51 相同 / 4 不同** —— `workbench/src/command-schema.mjs`、`workbench/src/durable-fs.mjs`、
  `workbench/src/journal.mjs`、`workbench/src/state-store.mjs`（修改时间
  2026-12-10T11:39:15Z–11:42:43Z，晚于 11:29:20Z 快照）；11:31:26Z–11:42:54Z 新建的
  6 个测试文件不在该集合内。哈希完整性 PASS；"保护快照等于最终状态"**不成立**。

## 3. 许可证 / SBOM — 证据齐全且内部自洽；状态 `REVIEW_READY`（非法律或正式 PASS）

| 文件 | 存在 | 大小 | mtime (UTC) | 本轮来源 |
| --- | --- | ---: | --- | --- |
| `docs/coframe-v2/third-party-compliance.md` | 是 | 6,063 B | 2026-12-09T12:32:56Z | **沿用（R00.1 文档，日期 2026-12-09），本轮未修改** |
| `.tools/r00.2-r1/repair-evidence/supply-chain/THIRD-PARTY-LICENSES.md` | 是 | 795 B | 2026-12-10T04:56:51Z | **本轮重新生成** |
| `.tools/r00.2-r1/repair-evidence/supply-chain/third-party-licenses.json` | 是 | 3,955 B | 2026-12-10T04:56:51Z | **本轮重新生成** |
| `.tools/r00.2-r1/repair-evidence/supply-chain/freecut-sbom.cdx.json` | 是 | 392,477 B | 2026-12-10T04:56:51Z | **本轮重新生成** |

- 三个供应链制品由 `scripts/r00_2_r1/generate_supply_chain.mjs` 在
  `generatedAt: 2026-12-10T04:56:51.328Z` 生成——晚于 04:18Z 的修改前备份、早于 11:29Z 快照，
  之后未被改动（mtime 核实）。
- **SBOM 组件数（数组实际长度）：602** = 601 个 npm 组件 + 1 个第一方 `CoFrame Workbench`
  应用组件。JSON/MD 中 `installedPackages` / "SBOM components … 601" 为生成器设计
  （`components.length - 1`）。CycloneDX `specVersion 1.5`、serial
  `urn:uuid:6b820d29-680f-565f-06b7-f111d2ba9cc0`、`metadata.timestamp 2026-12-10T04:56:51Z`、
  `metadata.component = freecut 0.0.0 (application, MIT)`。
- **提交与 SPDX（Agent E 独立复核）**：
  - FreeCut `5ceeeb388eef5423640b7db157706274bf1b8165` — HEAD 一致；LICENSE sha256 `af5b32e7…3373` 一致；SPDX **MIT**。
  - MakeMyClip Editor `a64efe20dab55a426213d4cc2e1a76776e10020f` — 一致；LICENSE sha256 `88c12910…9326` 一致；SPDX **MIT**。
  - OpenCut Classic `cf5e79e919144200294fb9fed22a222592a0aeea` — 一致；LICENSE sha256 `8117f9bb…9d3d` 一致；SPDX **MIT**。
  - `commitVerified: true` ×3，`status: REVIEW_READY` ×3，`unresolvedLicenses: []`；
    引用的 FreeCut lockfile sha256 `65093050…c115` 经重算**完全一致**。
- **缺失 license 字段：602 个组件中 0 个**。1 个组件 `license.id = "NOASSERTION"`，即合成的
  第一方 `CoFrame Workbench` 条目（刻意，非未解决依赖）。分布：MIT 453、Apache-2.0 47、
  MPL-2.0 30、ISC 23、BSD-3-Clause 18、LGPL-3.0-or-later 10、BlueOak 7，其余 ≤3。
- **陈旧文档风险**：`docs/coframe-v2/third-party-compliance.md` 仍写"实际安装 425 个包"与
  R00.1 结论，未引用新的 601 组件 SBOM，未重新生成。

## 4. 静态安全扫描 — 记录结果 `PASS_WITH_BOUNDARY`；**未重跑**；只读等价复检 PASS

**`scripts/r00_2_r1/security_scan.mjs` 实际检查内容**（已完整阅读）：
1. 文件发现：递归 `workbench/src`、`workbench/bin`、`scripts/r00_2_r1`，扩展名
   `.mjs/.js/.ts/.tsx`（去重排序）。**不含 tests 与 docs。**
2. 仅对 `.mjs` 执行 `node --check` 语法检查。
3. 四条确定性正则：`DYNAMIC_CODE_EXECUTION`（`eval(` / `new Function(`）、
   `SHELL_STRING_EXECUTION`（`execSync|exec` 紧跟引号）、`UNREVIEWED_NETWORK_API`
   （`fetch(` / `http(s).request(` / `WebSocket(`）、`POSSIBLE_SECRET_LITERAL`
   （`api_key|secret|password|token` `:`/`=` 后接 ≥12 字符字符串字面量）。
4. 写 `.tools/r00.2-r1/repair-evidence/security/static-security-scan.json`，
   `NEEDS_FIX` 时 `exitCode 2`。**不检查** `spawn/execFile`、绝对路径、路径穿越、
   symlink/junction 滥用、原型污染、ReDoS、不安全随机、TOCTOU；
   `dependencyVulnerabilityAudit` 硬编码 `NOT_EVALUATED`。

**决定：不重跑** —— 该脚本会写仓库内文件并 `mkdirSync` 输出目录，违反只读授权。
改为在当前树上以相同四条正则做只读等价检查：
- 对 `workbench/src/*.mjs`、`workbench/bin/*.mjs`、`scripts/r00_2_r1/*.mjs`（21 文件）
  用相同 4 条正则扫描 → **四条规则全部 0 命中**；
- 21 个 `.mjs` 全部 `node --check` → **checked=21 syntaxFailures=0**。

**上一轮记录结果**（`static-security-scan.json`，生成
`2026-12-10T04:56:41.179Z`，node v24.22.2）：`status: PASS_WITH_BOUNDARY`；
**覆盖 20 文件**；**语法 20 条全部 `exitCode 0`**；**`findings: []` → 0 finding**；
`dependencyVulnerabilityAudit: { status: "NOT_EVALUATED", reason: "No repository-local npm command
is available in this execution environment; no network install was attempted." }`。
**陈旧（风险）**：04:56:41Z 之后有 6 个文件被修改，且 `register_directed_repairs.mjs` 从未在范围内，
故该制品不覆盖最终代码——但对相同规则的只读复检仍为 PASS。

## 5. 依赖漏洞扫描 — **NOT_RUN**

- 磁盘上的离线 advisory 数据：**只有 Maven**。
  `.tools/phase-03-1-gt-01-r1/osv-offline` 仅含 `osv-scalibr/Maven/all.zip`（10,589,383 B）。
  `.tools` 下（浅层递归）**无 npm、无 PyPI** advisory 数据；存在
  `osv-maven.zip`、`osv-scanner_windows_amd64.exe`、`osv-candidate-maven-matches.json` 与 3 份
  Maven 扫描 JSON。
- `pip-audit`：**不在 PATH**（`cmd /c "pip-audit --version"` → not recognized），
  `.venv/Scripts/pip-audit.exe` 不存在。内置副本在
  `.tools/phase-03-1-gt-01/pip-audit-tool`（`pip_audit-2.10.1.dist-info`），但
  `python -m pip_audit --version` 报 `PermissionError: [Errno 13] …pip_audit\__init__.py`
  （`.tools/phase-*` 已知 ACL 问题）；且仍需联网 advisory 数据。
- `npm` **可用**：`cmd /c "npm --version"` → **11.19.1**，缓存
  `C:\Users\wangiii\AppData\Local\npm-cache`。未发现 npm `audit` 缓存/DB，未尝试联网
  `npm audit`（无离线 npm advisory 源、未授权联网、只读授权）。
- **状态：NOT_RUN。** 与项目自记录 `dependency_vulnerability_scan_status: NOT_EVALUATED`
  一致；但扫描 JSON 中存储的原因文案（"无 repository-local npm"）与 npm 11.19.1 实际可用**矛盾**。

## 6. 密钥 / 凭据卫生 — PASS（0 条凭据命中）

仅扫描授权路径：`workbench/src`、`workbench/tests`、`workbench/bin`、
`scripts/r00_2_r1`、`docs/coframe-v2/acceptance`。

- `sk-…`、`ghp_…`、`xox[bap]-`、`AKIA…`、`BEGIN … PRIVATE KEY` →
  `workbench/**`、`scripts/r00_2_r1`、`docs/coframe-v2/acceptance` **零命中**（三次独立 grep）。
- `(api_key|secret|password|passwd|token|credential)\s*[:=]\s*['"]…{6,}['"]`：
  - `workbench/` → 4 处，全部为测试 fixture 的**锁所有权 token**，非凭据：
    `workbench/tests/lock-exclusive-create.test.mjs:68` `token: 'competitor-token'`、
    `:94` `token: 'windows-race-competitor'`、`:178` `token: 'remote'`、
    `workbench/tests/lock-race.test.mjs:88` `token: 'remote'`。
  - `scripts/r00_2_r1` 与 `docs/coframe-v2/acceptance` → **零命中**。
- `.env`：仓库根存在（344 B，mtime 2026-11-30T13:06:22Z），已被 git 忽略
  （`git check-ignore -v .env` → `.gitignore:2:.env`），未暂存、未修改
  （`git status --porcelain .env` 为空），`workbench` / `scripts/r00_2_r1` /
  `docs/coframe-v2/acceptance` 下**不存在任何 `.env*` 副本**。**未读取其内容**；
  未在任何交付物中观测到 `.env` 值。

## 7. 依赖面 — PASS

`workbench/package.json` 声明 **无 `dependencies`、无 `devDependencies`**
（控制层仅用 Node 内建模块）。scripts 原文：

```json
"scripts": {
  "test": "node --test \"tests/*.test.mjs\"",
  "test:integration": "node --test tests/integration-*.test.mjs",
  "state": "node bin/coframe-edit.mjs state",
  "apply": "node bin/coframe-edit.mjs apply"
}
```

另：`"name": "@coframe/workbench"`、`"version": "0.2.0"`、`"private": true`、
`"type": "module"`、`"engines": { "node": ">=22" }`。

`workbench/package-lock.json` 存在（untracked `??`），`lockfileVersion: 3`、
`"requires": true`，`packages` 对象**只含根条目 `""`**（`@coframe/workbench`, engines），
**未声明任何外部包**。

---

## 8. Agent E 的阻断级发现

1. **B1 — 上一轮"最终"审核包不含当前最终源码/测试。**
   `R00.2-R1-repair-package.md` 声称交付
   `CoFrame-R00.2-R1-directed-repair-review.zip`（473,932 B，sha256
   `c216954a…831ce`，"128 entries"，含"`workbench/` 全部第一方源码、测试"）。
   Agent E 重算该 zip：sha256 一致（确为该交付物），但构建于
   **2026-12-10T05:14:26Z**、**130 条目**、**25 个测试/helper 条目**，而当前工作树有
   **29 个 `*.test.mjs`**。缺 `corrupt-ledger-init`、`history-consistency`、
   `journal-afterhash`、`ledger-large-append`、`legacy-revision-conflict`、
   `lock-exclusive-create`（均创建于 11:31:26Z–11:42:54Z），且包内
   `journal.mjs`（35,795 B vs 40,155 B）、`state-store.mjs`（47,285 vs 64,126）、
   `command-schema.mjs`（13,464 vs 13,887）、`durable-fs.mjs`（13,390 vs 15,104）均为旧版本。
   因此报告"包内含 workbench 全部源码/测试"与"解压后 172/172 PASS"的证据**不覆盖当前最终树**。
2. **B2 — "最终"Git 证据制品陈旧。**
   `.tools/r00.2-r1/repair-evidence/git-final-status.txt` 与 `git-summary.json`
   （采集于 2026-12-10T05:10:08Z）记录 **25 untracked / 53 条目**，实际为
   **28 modified / 31 untracked / 59 条目**。FreeCut 部分仍一致，根仓库部分不一致。

## 9. Agent E 的非阻断风险

1. 静态安全制品陈旧（04:56:41Z、20 文件）——对相同规则的只读复检仍为 0 命中 / 21 文件语法 OK。
2. 依赖漏洞扫描 `NOT_RUN`（离线 OSV 仅 Maven；内置 `pip-audit` 不可读；需联网）。
3. 备份快照 ≠ 最终状态：`20261210T112920060Z` 哈希完美（55/55）但 4 文件漂移、6 测试缺失。
4. SBOM 格式小瑕：组件用 `bomRef` 而非 CycloneDX `bom-ref`；无 `dependencies` 图；
   第一方组件 `purl` 为空；`metadata.component` 名为 `freecut` 0.0.0；组件计数口径含糊（601 vs 602）。
5. `docs/coframe-v2/third-party-compliance.md` 沿用 2026-12-09 R00.1 口径（"425 个包"）。
6. 测试中的良性 token 字面量（`lock-exclusive-create`、`lock-race`）非凭据，且在静态扫描范围外。
7. 根仓库有 1 个未推送提交（`ahead 1`）。

状态汇总：1 PASS、2 PASS、3 证据齐全（`REVIEW_READY`）、4 `PASS_WITH_BOUNDARY`（制品陈旧但只读复检 PASS）、
5 `NOT_RUN`、6 PASS、7 PASS；2 项阻断级发现（B1 包陈旧、B2 Git 证据陈旧）+ 7 项非阻断风险。

---

## 10. MAIN 的后续处理（本轮已执行，供负责人核对）

| Agent E 发现 | 处理 | 结果 |
| --- | --- | --- |
| B1 审核包陈旧 | 重新打包 `CoFrame-R00.2-R1-final-repair-review.zip`，含当前最终源码 + 全部 29 个测试文件 + 本轮 6 项证据；在全新临时目录解压、校验哈希、实跑可运行测试 | 见 `R00.2-R1-final-repair-package.md` |
| B2 Git 证据陈旧 | 本轮重新采集 `git status` / `HEAD` / `diff --stat` / FreeCut 状态 / stash，并写成 `R00.2-R1-final-git-state.md` 与 `repair-artifacts/final-git-status.txt` | 见该文件 |
| 风险 1 静态安全制品陈旧 | 本轮重新执行 `security_scan.mjs`：21 文件、21/21 syntax OK、0 finding、`PASS_WITH_BOUNDARY` | `.tools/r00.2-r1/repair-evidence/security/static-security-scan.json`（`generatedAt` 已更新） |
| 风险 2 依赖漏洞 `NOT_RUN` | 不改状态，仅在报告与本登记中把原因更正为"本地无 npm/PyPI advisory 数据且未授权联网" | `R00.2-R1-final-risk-register.md` RISK-11、RISK-17 |
| 风险 3 备份快照漂移 | 本轮备份保持 55/55 哈希一致；最终状态以审核包内 `SHA256SUMS.txt` 为准，不把备份集当作最终状态快照 | `R00.2-R1-final-file-move-manifest.md` §2 |
| 风险 5 `third-party-compliance.md` 陈旧 | 未擅自改写历史合规文档（AGENTS.md 禁止修改历史结论）；登记为 RISK-12 待负责人处理 | `R00.2-R1-final-risk-register.md` |
| 风险 7 未推送提交 | 未执行 push（任务书禁止）；保持 `ahead 1` | `R00.2-R1-final-git-state.md` |
