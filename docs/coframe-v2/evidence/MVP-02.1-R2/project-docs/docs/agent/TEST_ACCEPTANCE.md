# CoFrame 测试与验收记录

更新时间：2026-12-13（MVP-02.1-R2 缓存身份与重复分析测试追加）

## 000R2. 2026-12-13 MVP-02.1-R2 定向测试与全量回归

| 项 | 命令 / 文件 | 结果 | 证据 |
| --- | --- | --- | --- |
| 正式全量（`workbench/package.json`） | `cd workbench && npm test`（`node --test --test-concurrency=1 "tests/*.test.mjs"`） | **393 tests / 393 pass / 0 fail / 0 cancelled / 0 skipped / 0 unimplemented**，exit 0；2026-12-13T19:50:51.131+08:00 → 19:54:06.778+08:00；194064.3078 ms；Node v24.22.2，npm 11.19.1，Windows NT 10.0.26300.0 | `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log` |
| A 缓存身份绑定 | `understanding-provider-safety.test.mjs` | A10–A15 共 6 项：缓存 projectId 不一致、assetId 不一致、manifest 身份不一致、跨项目 Fetch=0、跨素材 Fetch=0、正常缓存/外发不受影响 | 同上 |
| B 重复语义分析 | `understanding-service.test.mjs` | B10–B14 共 5 项：连续两次成功分析、同镜头重复分析无 ID 冲突、部分镜头覆盖状态、第二次失败保留本地分析与时间线、重开项目后可再分析 | 同上 |
| A07 修正 | `understanding-provider-safety.test.mjs` | `fetchCount` 在真实 Mock Fetch 入口累加；恶意缓存拒绝时 Fetch=0；安全重分析只发送当前合法素材 | 同上 |
| 回归 | 原有 382 项 | 全部保留并通过；393 = 382 + 11 | 同上 |

结论：**工程回归 PASS；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；`REAL_MODEL_TEST=NOT_RUN/BLOCKED`；人工验收 `PENDING_MANUAL`。**
未执行真实模型调用，未设置真实 API Key；所有 Provider 测试只使用 Mock Fetch/本地测试服务。
首轮全量 391/393，两条失败仅为旧测试断言固定证据 ID；修正测试断言后 393/393，未关闭重复证据检测，首轮日志保留。

## 000R1. 2026-12-13 MVP-02.1-R1 定向测试与全量回归

| 项 | 命令 / 文件 | 结果 | 证据 |
| --- | --- | --- | --- |
| 正式全量（`workbench/package.json`） | `cd workbench && npm test`（`node --test --test-concurrency=1 "tests/*.test.mjs"`） | **382 tests / 382 pass / 0 fail / 0 cancelled / 0 skipped / 0 unimplemented**，exit 0；2026-12-13T17:07:05.955+08:00 → 17:10:20.353+08:00；192778.0194 ms；Node v24.22.2，npm 11.19.1，Windows NT 10.0.26300.0 | `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log` |
| A 缓存/关键帧路径 | `understanding-store-server.test.mjs` | A01–A09 共 9 项：缓存 relativePath 越界、关键帧外部路径、指向外部 JPEG 的符号链接、Junction/reparse（Windows）、篡改 bytes 的超限文件、SHA-256 不一致、恶意缓存不外发、正常缓存命中、正常关键帧读取 | 同上 |
| B 外发授权 | `understanding-provider.test.mjs` | B01–B09 共 9 项：仅 prompt/仅 keyframes 拒绝、完整授权正常构造 Mock 请求、配置范围不足拒绝、未授权 Fetch=0、授权与请求字段不一致拒绝、Key 不出现在日志/错误、取消不重试、默认外发关闭 | 同上 |
| C 语义契约 | `understanding-contract.test.mjs` | C01–C09 共 9 项：仅 shotId+confidence 拒绝、缺 scene/camera/objects/actions 拒绝、非法枚举拒绝、显式 unknown 接受、部分镜头 partial、完整镜头 complete、全 unknown 不伪造确定语义 | 同上 |
| D 视觉证据镜头 | `understanding-local.test.mjs` | D01–D05 共 5 项：未发送图片 shotId 拒绝、剩余镜头 not_run、全片时间覆盖、选择可重复、maxKeyframes 有效 | 同上 |
| E 外发状态 | `understanding-provider.test.mjs` | E01–E05 共 5 项：读取失败 FAILED_BEFORE_DISPATCH、授权失败 NOT_STARTED、Fetch 后超时 OUTCOME_UNKNOWN、成功 RESPONSE_RECEIVED、取消不伪造成功 | 同上 |
| 回归 | 原有 345 项 | 全部保留并通过；382 = 345 + 37 | 同上 |

结论：**工程回归 PASS；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；`REAL_MODEL_TEST=NOT_RUN/BLOCKED`；人工验收 `PENDING_MANUAL`。**
未执行真实模型调用，未设置真实 API Key；所有 Provider 测试只使用 Mock Fetch/本地测试服务。A03 在受限 DSH 沙箱下会因禁止创建符号链接而 skip，正式全量在授权环境真实创建并通过（0 skip）。

## 000MVP. 2026-12-13 MVP-02.1 单视频理解闭环测试

| 项 | 命令 / 文件 | 结果 | 证据 |
| --- | --- | --- | --- |
| 全量（`workbench/package.json`） | `node --test --test-isolation=none --test-reporter=tap workbench/tests/*.test.mjs` | **345 tests / 345 pass / 0 fail / 0 skip**，exit 0，315273.5309 ms；Node v24.22.2，Windows 10.0.26300 | `.tools/mvp-02.1/logs/full-suite-final.log` |
| 新增理解套件 | `node --test --test-isolation=none --test-reporter=tap workbench/tests/understanding-*.test.mjs` | **33/33 PASS**，0 fail/skip，8633.6333 ms | 定向日志；`docs/coframe-v2/mvp-02.1/MVP-02.1-TEST-EVIDENCE.md` |
| 契约 | `understanding-contract.test.mjs` | 版本/时间范围/置信度/未知语义/路径/证据引用校验；非法时间戳、越界、虚构证据拒绝 | 同上 |
| 本地分析 | `understanding-local.test.mjs` | 真实 FFmpeg 合成 MP4：320x180 横屏/竖屏、无音轨、24/30 fps、损坏/空文件、取消/进度；不修改源文件 | 同上 |
| Provider | `understanding-provider.test.mjs` | 正常、HTTP 错误、超时、取消、非法 JSON、缺字段、有限重试、请求 ID、统计、外部禁用；无真实 Key | 同上 |
| 持久化/服务 | `understanding-store-server.test.mjs` / `understanding-service.test.mjs` | 保存/重开、`latest.json`、源哈希变化失效、失败保留、路径遍历拒绝、只读 HTTP、CSP、GET-only、未改 `edit-state.json` | 同上 |
| UI | 真实 Chrome（非沙箱） | FreeCut + 右侧理解面板真实截图；原时间线/手动编辑未改；API 200 | `.tools/mvp-02.1/understanding-ui-with-freecut.png` |
| 真实外发拒绝 | `coframe-understanding analyze ... --external` | exit 1，`EXTERNAL_MODEL_DISABLED`；本地结果保留 | `.tools/mvp-02.1/logs/external-denied.log` |
| 真实模型 | — | **NOT_RUN / BLOCKED**：无批准供应商/模型/Key/授权素材；禁止伪造 | 负责人决策待提交 |

结论：**工程回归 PASS，阶段 `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；`REAL_MODEL_TEST=NOT_RUN/BLOCKED`，人工验收 `PENDING_MANUAL`。**
真实 Chrome 用例在 DSH 文件沙箱内会 `EPERM`，提权仅用于测试，不改变产品权限边界。

## 000R2.1R1. 2026-12-13 R00.2.5-T02-R2.1-R1 测试

| 项 | 命令 / 文件 | 结果 | 证据 |
| --- | --- | --- | --- |
| 正式全量（`workbench/package.json`） | `cd workbench && npm test`（`node --test --test-concurrency=1 "tests/*.test.mjs"`） | **312 tests / 312 pass / 0 fail / 0 cancelled / 0 skipped / 0 unimplemented**，exit 0；2026-12-13T11:50:16.442+08:00 → 11:52:35.462+08:00；138031.561 ms（墙钟 139.02 s）；Node v24.22.2，Windows NT 10.0.26300.0 | `docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/full-suite-npm-test-20261213-115016.log` |
| 新增：父目录安全 | `workbench/tests/recovery-plan-binding.test.mjs` | A13–A18 共 6 项：coframe Junction 拒绝、目录符号链接拒绝、父链接下全子文件 missing 仍拒绝、正常 coframe 计划、coframe 缺失仍可恢复、真实 executor 零外部写入 | 同上 |
| 新增：Owner Key 最终组件 | `workbench/tests/owner-key-path-safety.test.mjs` | C08–C15 共 8 项：dangling 链接写入/读取拒绝且仓库内无文件、正常外部键、父 Junction、仓库内路径、大小写别名、正常签名授权、仅临时随机密钥 | 同上 |
| 回归 | 原有 298 项 | 全部保留并通过；312 = 298 + 14 | 同上 |

测试在真实 Windows 文件系统上执行：Junction 与目录符号链接真实创建，dangling 文件链接真实创建；C08/C09/A14 未使用跳过。Audit/Key 测试只使用临时目录与随机密钥。

## 000R2.1. 2026-12-13 R00.2.5-T02-R2.1 测试（历史快照）

| 项 | 命令 | 结果 | 证据 |
| --- | --- | --- | --- |
| 正式全量（`workbench/package.json`） | `cd workbench && npm test`（`node --test --test-concurrency=1 "tests/*.test.mjs"`） | **298 tests / 298 pass / 0 fail / 0 cancelled / 0 skipped / 0 unimplemented**，exit 0；2026-12-13T10:40:01.884+08:00 → 10:42:20.160+08:00；137572.5447 ms（墙钟 138276 ms）；Node v24.22.2，Windows NT 10.0.26300.0 | `docs/coframe-v2/evidence/R00.2.5-T02-R2.1/logs/full-suite-npm-test-20261213-104220.log` |
| 直接命令复核 | `node --test workbench/tests/*.test.mjs` | 298/298 pass，0 skip，exit 0；62029.533 ms | `.../logs/full-suite-node-test-20261213-103852.log` |
| 新增：计划绑定 | `workbench/tests/recovery-plan-binding.test.mjs` | A01–A12 共 12 项：pending/report/backup 修改失效、存在性变化、journal 增删、排序确定、符号链接/非普通文件拒绝、正常恢复、篡改后零写入、旧授权不可复用 | 同上 |
| 新增：审计失败关闭 | `workbench/tests/recovery-audit-failure.test.mjs` | B01–B09 共 8 个测试（B01/B03 合并）：审计不可写停止、started 失败不 reconcile、工程零写入、nonce 失败不恢复、failed 审计、succeeded 失败显式状态、异常不转 PASS、nonce 防重放、正常流程成功 | 同上 |
| 新增：Owner Key 路径 | `workbench/tests/owner-key-path-safety.test.mjs` | C01–C07 共 7 项：仓库内拒绝、仓库外允许、最终链接拒绝、父目录 Junction 拒绝、Windows 大小写、正常加载签名、write 不穿透父链接 | 同上 |
| 文档检查 | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1` | PASS，exit 0，296 个 Markdown，0 failure | `.../logs/check-docs-20261213-104233.log` |

原 271 项全部保留；本轮新增 27 项，298 = 271 + 27。未删除、未跳过、未弱化历史断言。

## 000R2H. 2026-12-12 R00.2.5-T02-R2 测试（历史快照）

| 项目 | 命令 / 方式 | 结果 | 证据 |
| --- | --- | --- | --- |
| workbench 全量（37 个测试文件） | `node --test workbench/tests/*.test.mjs`（具备子进程权限的环境） | **271 tests / 271 pass / 0 fail / 0 skipped**，exit 0；两次独立全量：18:31:24 → 57921.3843 ms，18:42:10 → 61965.905 ms（Node v24.22.2） | `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`（第一次）、`.tools/r00.2.5-t02-r2/logs/full-suite-20261212-184210.log`（第二次，最新） |
| 新增：恢复写操作授权 | `workbench/tests/recovery-authorization.test.mjs`（11 项） | 含于 271/271：AI CLI `recover`/`migrate` 被拒且不改 project/edit-state/journal/revision；错误 key、过期、plan 篡改、错误 workspace/projectId、nonce 重放全拒；正确 owner 授权可恢复；审计追加；恢复后项目可重开 | 同日志；`workbench/src/recovery-authorization.mjs` |
| 适配：真实进程崩溃 | `workbench/tests/real-process-crash.test.mjs`（1 项，多步断言） | 含于 271/271：子进程 `--fault-at after-journal --fault-mode exit` 退出码 **137**；fresh-process 恢复改经 owner 控制台签发授权；幂等重放只执行一次；LockSet 重启后仍有效 | 同日志 |
| 适配：信任边界 | `workbench/tests/trusted-authority.test.mjs`（8 项） | 含于 271/271：固定字符串 `RESTORE-VERIFIED-HISTORY` 不再授予 owner 权限（改为 `OWNER_AUTHORIZATION_REQUIRED`），其余 7 项保持 | 同日志 |
| 适配：批次回滚 | `workbench/tests/batch-edit.test.mjs`（7 项） | 含于 271/271：新增“AI batch 不触碰恢复写路径”断言；原字节/业务态回滚断言保留 | 同日志 |
| 文档检查 | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1` | **PASS**（295 个 Markdown 文件，0 错误），exit 0 | `.tools/r00.2.5-t02-r2/logs/check-docs-20261212-184502.log`（全量文档更新后复检；首次 294 篇为 18:41 运行） |
| 沙箱首跑（不计为 PASS） | 同一命令在 DSH workspace-write 沙箱内 | 266/271，5 项失败均为 `spawn EPERM`（沙箱禁止子进程管道），属环境阻断而非代码缺陷；该次输出未落盘，仅作过程记录，**不冒充测试证据** | 会话记录；提升权限后的两次全量日志见上一行 |

负责人人工验收（2026-12-12，非自动化）：

| 维度 | 结论 | 证据 |
| --- | --- | --- |
| T01 人工验收（4 份视频） | **`PASS_WITH_NOTES`**（画质保留说明，不升级 PASS） | `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md` §11 |
| T02-R1 人工验收（5 份视频 + 真实工作台 10 步操作） | **`PASS_WITH_NOTES`** | `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` §11 |
| R00.2.5 阶段（截至 R2 记录时） | 当时为 `IN_PROGRESS_NOT_PASS`；2026-12-13 负责人已确认 `PASS_WITH_SCOPE`（仅已确认范围） | `R00.2.5-T02-status.json` |
| 素材库 HEBTU-Campus-V1 | **`DATASET_BLOCKED`**（5 份原件均低于 1080p） | `docs/acceptance/HEBTU-Campus-V1.md` |

## 000. 2026-12-11 22:20 R00.2.5-T02-R1 测试与验收

| 项目 | 命令/口径 | 结果 | 证据 |
| --- | --- | --- | --- |
| workbench 全量（36 个测试文件） | `node --test --test-reporter=tap workbench/tests/*.test.mjs` | **259 tests / 259 pass / 0 fail / 0 skipped**，exit 0，56190.942 ms | `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log` |
| 新增：可信权威 | `workbench/tests/trusted-authority.test.mjs`（8 用例） | 含于 259/259：伪造 human 解锁/force/建锁、伪造 principal 被拒；真实 owner key 加锁/解锁；覆盖审计；普通 AI 编辑可执行；AI 批次触碰锁定项整批拒绝 | 同日志；`workbench/src/principal.mjs` |
| 新增：真实进程崩溃 | `workbench/tests/real-process-crash.test.mjs`（1 用例，多步断言） | 含于 259/259：子进程 `--fault-at after-journal --fault-mode exit` 退出码 137；全新进程恢复为合法已提交状态、无半批；幂等重放只执行一次；LockSet 可读；重启后锁定仍生效 | 同日志 |
| 批回滚 | `workbench/tests/batch-edit.test.mjs` | 含于 259/259：第三命令失败后 `project.json` 字节相等、`edit-state.json` 业务状态相等（失败审计 journal 允许）、LockSet 空、revision 不变、无新增 applied 命令、无重复字幕/片段/过渡；`batchId` 复用有覆盖 | 同日志 |
| 素材库画质 | `node tools/media-quality-check.mjs` | 5 份真实原件全部低于 1920×1080（4×1280×720、1×960×544），3 份带第三方水印；**0/8 达标入库** | `media_data/acceptance/HEBTU-Campus-V1/quality-report.json` |
| 5 份验收成片 | ffprobe / 真实工作台导出 UI | 5/5 存在：14.912/14.912/14.912/20.672/14.912 s，均 1280×720 h264 yuvj420p 30fps + aac；worker 回退主线程（`renderWorkerFallbackObserved`）；heb04 含真实键盘删除 12→10 并持久化 | `media_data/acceptance/HEBTU-Campus-V1/renders/`；SHA-256 见状态 JSON |
| T02 工程状态 | — | `DONE` | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json` |
| T02 负责人验收 | — | **PENDING_MANUAL**（`PENDING_OWNER_ACCEPTANCE`，无书面结论） | 状态 JSON；5 份成片待观看 |
| 素材库 HEBTU-Campus-V1 | — | **BLOCKED**（`DATASET_BLOCKED`：5 份原件、389.26 s、0 段达 1080p、0 段正式入库） | `docs/acceptance/HEBTU-Campus-V1.md` |
| T01 负责人验收 | — | **PENDING_MANUAL**（仓库内无书面确认；交接曾称 `PASS_WITH_NOTES`，无证据） | `R00.2.5-T01-acceptance.md` |

- 测试数量：T02 249 → R1 **259（+10）**；无删除、无降低断言、无跳过。
- 真实重跑史（全部保留）：22:00 258/259（integration-six-ops 从 AI 执行器错称 `source.kind=human`，改测试为 `ai`）；
  22:09 218 pass/41 skip（authoritative-hash fixture 缺失，由集成测试重新生成）；22:11 258/259（lock-race 脚本
  `''` 拼接导致 `//` 注释吞程序，换行 + 就绪屏障修复，未削弱断言）。lock-race 间歇风险仍 OPEN。
- `NOT_RUN`：FreeCut 上游 5107 测试（负责人此前明确不重跑）；Android 与后端套件（本轮未触及）；
  worker 导出路径；1080p 正式验收成片（无达标素材）。
- 本节取代 20:40 段的素材/成片/测试数字；**不宣布阶段 PASS，T01/T02 人工验收均未发生**。

## 000. 2026-12-11 20:40 R00.2.5-T02 测试与验收（历史）

| 项目 | 命令/口径 | 结果 | 证据 |
| --- | --- | --- | --- |
| workbench 全量（34 个测试文件） | `node --test` | **249 tests / 249 pass / 0 fail / 0 skipped**，exit 0，67278ms | `.tools/r00.2.5-t02/full-test.log` |
| 新增：原子批量 | `workbench/tests/batch-edit.test.mjs`（6 用例） | 含于 249/249 | 同日志；覆盖 12 条混合命令批次、失败回滚、幂等重放、并发/revision 冲突、真实子进程崩溃恢复 |
| 新增：锁定保护 | `workbench/tests/lock-protection.test.mjs`（7 用例） | 含于 249/249 | 同日志；覆盖 item/range 锁、`LOCKED_RANGE_CONFLICT`、持久化与人工/AI 权限 |
| 画质检测工具 | `node tools/media-quality-check.mjs` | 工具可运行；**无真实 HEBTU 素材**，未产出 `PASS_CANDIDATE` | `media_data/acceptance/HEBTU-Campus-V1/quality-report.json` |
| T02 工程状态 | — | `DONE` | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json` |
| T02 负责人验收 | — | **PENDING_OWNER_ACCEPTANCE** | `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` |
| 素材库 HEBTU-Campus-V1 | — | **DATASET_BLOCKED**：0 段入库 / 0 秒，5 条候选未授权未下载 | `docs/acceptance/HEBTU-Campus-V1.md` |
| E-01..E-05 高清验收成片 | — | **BLOCKED**（未生成，不用低清冒充） | 同上 |

- 测试数量变化：T01 全量 236 → T02 全量 **249（+13）**；无删除、无降低断言、无跳过。
- flaky 说明：曾有一次单进程并行跑出 lock-race（`two reclaimers cannot both move the same stale lock`）
  失败；该文件单独运行 5/5 通过，正式记录的全量运行为 249/249。失败与重跑事实均保留，未隐藏。
- `NOT_RUN`：FreeCut 上游 5107 测试（负责人此前明确不重跑）；Android 与后端套件（T02 未触及）；
  真实 HEBTU 素材的画质检测（无素材）。
- 本节取代 §5 中“仅 T01 已授权”的过期表述：T02 已获授权且工程 `DONE`，负责人验收仍待完成；
  **不宣布阶段 PASS**。

## 000. 2026-12-11 18:50 R00.2.5-T01 测试与验收

| 项目 | 命令 | 结果 | 证据 |
| --- | --- | --- | --- |
| 命令契约单测 | `node --test workbench/tests/command-schema.test.mjs` | 8/8 PASS | `workbench/tests/command-schema.test.mjs` |
| addText/addTransition 计划单测 | `node --test workbench/tests/add-text-transition.test.mjs` | 10/10 PASS | `workbench/tests/add-text-transition.test.mjs` |
| 真实集成（真实 Chrome + 真实上游） | `node --test workbench/tests/integration-t01.test.mjs` | 1/1 PASS | `.tools/r00.2.5-t01/full-test.log` |
| workbench 全量 | `node --test "tests/**/*.test.mjs"` | **236/236 PASS，exit 0** | `.tools/r00.2.5-t01/full-test.log` |
| MP4 属性 | ffprobe 4/4 | 1920×1080 / 30fps / 170 帧 / h264+aac | `.tools/r00.2.5-t01/renders/media-probe.json` |
| 帧级效果 | ffmpeg PSNR 对比 | PASS（帧 42 过渡差异 19.14 dB；文本帧与基线不同） | `.tools/r00.2.5-t01/renders/frame-psnr.json` |
| 负责人人工验收 | 4 份 MP4 逐一观看 | **PENDING_OWNER_ACCEPTANCE** | `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md` |

- R00.2.5-T01 工程状态 `DONE`，负责人验收 `PENDING_OWNER_ACCEPTANCE`；**不宣布阶段 PASS**。
- 未运行：FreeCut 全量 5107 测试（负责人此前明确不重跑）、Android/后端套件（T01 未触及）。
- 测试数量变化：T01 前 225 → 236（+10 单元/契约，+1 集成）。无删除、无降低断言、无跳过。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；已有真实测试与证据支持的项认可，缺少完整记录的人工验收项列为负责人批准延期（P-1..P-6），不得视为 PASS。
- 收口签署与延期明细：`docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md`。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：不改变“自动化 PASS ≠ 人工验收 ≠ 阶段 PASS”的原则，不包含 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- R00.2.5-T01（addText + addTransition）已授权并已完成工程验证：单元 18/18、集成 1/1、全量 236/236 PASS；负责人验收 `PENDING_OWNER_ACCEPTANCE`（见顶部最新段）。
- 风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN。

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

状态只使用：`PASS`、`FAIL`、`NOT_RUN`、`BLOCKED`、`PENDING_MANUAL`、`DEFERRED`。

## 1. 本次 Agent 治理任务

本次 `META-AGENT-01` 未修改业务代码，也不是产品阶段验收。将执行：

- Markdown 必选文件与相对链接检查；
- JSON 解析；
- Git 状态/HEAD 事实核对；
- 敏感信息模式扫描；
- 全新 Agent 恢复模拟。

结果记录到 `docs/agent/VALIDATION.md`。测试环境：Windows、PowerShell、当前 dirty worktree。

## 2. R00.2 授权范围本次真实测试（2026-12-09 22:10–23:00）

本次实际执行，命令、退出码与日志路径均可复核：

| 检查 | 命令 | 结果 | 状态 | 证据 |
| --- | --- | --- | --- | --- |
| workbench 全量 | `cd workbench && npm test` | 30/30（29 单元 + 1 集成），EXIT=0 | PASS | `.tools/r00.2/logs/workbench-tests.log` |
| 时间与帧率 | `node --test tests/time.test.mjs` | 10/10 | PASS | 同上（TAP 分组） |
| 时间线投影 | `node --test tests/timeline-v1.test.mjs` | 6/6 | PASS | 同上 |
| 命令契约 | `node --test tests/command-schema.test.mjs` | 8/8 | PASS | 同上 |
| 状态侧车 | `node --test tests/state-store.test.mjs` | 5/5 | PASS | 同上 |
| 六操作集成 | `node --test tests/integration-six-ops.test.mjs` | 1/1（16 段，85 断言），rev 0→10 | PASS | `.tools/r00.2/evidence/integration-summary.json`、`workspace/projects/r002-itest/coframe/oplog.jsonl` |
| 演示命令序列 | `node scripts/r00_2/run_demo_commands.mjs` | 9 条命令，rev 9，7 片段 | PASS | `.tools/r00.2/evidence/demo-command-summary.json` |
| 命令产物成片 | `scripts/r00_2/validate_exports.ps1` | 10/10 检查 | PASS | `.tools/r00.2/evidence/export-validation.json` |
| 命令+手剪成片 | 同上 | 10/10 检查 | PASS | `.tools/r00.2/evidence/export-validation-ui-continued.json` |
| 真实 UI 观察 | `node scripts/r00_2/ui_observation.mjs` | 7→10→7→10→10 条目，persisted，0 控制台错误 | PASS | `.tools/r00.2/evidence/ui-observation.json` |
| FreeCut 定向回归 | `npx vitest run <6 文件>` | 80/80，EXIT=0 | PASS | `.tools/r00.2/logs/freecut-targeted-tests.log` |
| 模型合规隔离 | 隔离探针 | 605 文件 / 0 受限权重 / 0 外部请求 | PASS | `.tools/r00.2/logs/model-isolation.log` |
| FreeCut 全量 5,107 | `npm run test:run` | — | NOT_RUN | 负责人明确要求不重跑 |

详细报告：`docs/coframe-v2/acceptance/R00.2-test-results.md`。

## 3. R00.1-R1 真实测试（历史记录，本次未重跑）

以下为仓库已有真实记录：

| 检查 | 命令 | 结果 | 状态 | 证据 |
| --- | --- | --- | --- | --- |
| FreeCut unit | `npm run test:run` | 700 files / 5,107 passed | PASS | `.tools/r00.1-r1/logs/final-freecut-unit-final-alone.log` |
| Headless Node | `npm run headless:test:node` / coverage | 114/114 passed | PASS | `.tools/r00.1-r1/logs/final-freecut-headless-node.log` |
| Chrome 总命令 | `npm run headless:test:chrome` | render/layout、19/19 edits、lifecycle、media export | PASS | `.tools/r00.1-r1/logs/final-freecut-headless-chrome-final-retry.log` |
| lint | `npm run lint` | 443 warnings / 0 errors / 0 new keys | PASS | `docs/coframe-v2/evidence/r001-r1-lint-audit.json` |
| CoFrame build | `npm run build:coframe` | built in 10.60s | PASS | `final-freecut-build-coframe-final.log` |
| Architecture | 8 项边界检查 | 全部 exit 0 | PASS | `final-freecut-boundaries.exit.json` |
| UI E2E | `node scripts/r00_1/ui_workbench_e2e.mjs` | 17 阶段，导出 2,510,131 bytes | PASS | `r001-r1-ui-workbench-e2e.json` |
| R1 export | `validate_exports.ps1` | 3/3 | PASS | `r001-r1-export-validation.json` |
| Legacy pytest | 定向 5 文件 | 59 passed | PASS | `final-legacy-pytest.log` |
| Ruff | 全目标目录 | All checks passed | PASS | `final-legacy-ruff.log` |
| Alembic | `alembic current` | `0011_phase070 (head)` | PASS | `final-legacy-alembic-current.log` |

注意：这些 PASS 是自动门禁。R00.1 已由负责人在完成人工操作后给出 `PASS_WITH_APPROVED_SCOPE`，但 7 项延期事项仍未关闭。

## 4. 人工验收

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| R00.1-R1 原生工作区选择 | PASS（负责人自述） | 负责人已完成；Codex 未独立验证 |
| 鼠标手感/播放流畅度 | PASS（负责人自述） | 负责人报告"基本流畅" |
| R00.1-R1 四份成片主观检查 | PASS（负责人自述） | 无黑屏/明显音画不同步/严重音质问题；已导入剪映识别 |
| 常见播放器/NLE | PASS（负责人自述，仅剪映） | 未覆盖其他播放器 |
| R00.2 命令工程可见性与续剪 | PENDING_MANUAL | `R00.2-manual-checklist.md` |
| R00.2 两份成片主观质量 | PENDING_MANUAL | 含与剪映对照 |
| Phase 07.1 负责人视觉审查 | PENDING_MANUAL | `PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW` |

详细步骤：`docs/coframe-v2/acceptance/R00.1-R1-manual-checklist.md`、`docs/coframe-v2/acceptance/R00.2-manual-checklist.md`

## 5. 阶段正式状态

- R00.1：`PASS_WITH_APPROVED_SCOPE`（负责人条件授权；`OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER`）
- R00.2：`IN_PROGRESS_NOT_PASS`（R00.2.1–R00.2.4 工程完成，阶段结论待人工）
- R00.2.5：阶段 `IN_PROGRESS_NOT_PASS`；仅 T01（`addText` + `addTransition`）已授权，工程 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`；其余子任务 `NOT_GRANTED`（2026-12-11 更新）
  - 2026-12-11 T02 追加：T02（`batchEdit` + LockSet 最小机制 + HEBTU-Campus-V1）亦已授权且工程 `DONE`，
    负责人验收 `PENDING_OWNER_ACCEPTANCE`；素材库 `DATASET_BLOCKED`；其余子任务仍 `NOT_GRANTED`（见本节顶部记录）。
- Phase 07：`OWNER_REVIEW_REQUIRED`
- Phase 07.1：`OWNER_REVIEW_REQUIRED`
- Phase 08：`NOT_GRANTED`
- R01：`NOT_GRANTED`

不得因为任务 DONE 或自动测试 PASS 自动升级阶段。

## 6. 被批准延期

延期入口和负责人范围：

- Phase 02 原生设备格式覆盖：`docs/acceptance/phase-02-4-owner-signoff.md`
- Phase 03 人工真值/设备范围：对应状态 JSON 与统一缺陷登记
- Phase 07/07.1 自然多设备和视觉质量：Phase 08 门禁
- R00.1 保留的 7 项延期：VideoSample GC 警告、未复现 FONTS_NOT_APPLIED、上游 lint warnings、长视频/大规模素材性能、更广设备与播放器兼容、正式商业化许可证审计、专业成片质量对照实验
- R00.2 新增延期 7 项：见 `docs/coframe-v2/acceptance/R00.2-status.json` 的 `deferred_not_closed`

延期不是 CLOSED；后续 Agent 必须继续携带。

## 7. 测试记录规则

- 每个真实执行必须记录命令、环境、时间、退出码、数量、失败和日志。
- 只记录成功测试不合法。
- 环境阻断写 `BLOCKED`，不可写 PASS。
- 重跑必须保留首次失败和重跑原因。

## 8. R00.2-R1 定向修复最终证据（2026-12-10）

| 门禁 | 命令 | 结果 | 证据 |
| --- | --- | --- | --- |
| workbench 全量 | `cd workbench && npm test` | 172/172 PASS，EXIT=0 | `.tools/r00.2-r1/repair-evidence/logs/npm-test-workbench.log` |
| 真实集成 | `npm run test:integration` | 2/2 PASS，EXIT=0 | `.tools/r00.2-r1/repair-evidence/logs/npm-run-test-integration.log` |
| FreeCut 定向 | 6 文件直接 Vitest | 80/80 PASS，EXIT=0 | `logs/freecut-targeted-80.log` |
| 真实故障 | `node --test tests/fault-injection.test.mjs` | 10/10 PASS，EXIT=0 | `logs/fault-injection.log` |
| 多进程 | `node --test tests/concurrency.test.mjs` | 5/5 PASS，EXIT=0 | `logs/concurrency-after-lock-fix.log` |
| 真实媒体 | 三份原 MP4 独立副本 | 22/22 PASS，EXIT=0 | `media/render-change-verification-22.json` |
| 模型隔离 | `verify_model_isolation.mjs` | PASS，605/0/0 | `logs/model-isolation-rerun.log` |
| 新解压复现 | ZIP 解压后 `npm test` | 172/172 PASS，0 skipped | `logs/package-extraction-v2-npm-test.log` |
| 静态安全 | `security_scan.mjs` | PASS_WITH_BOUNDARY，20 文件 / 0 finding | `security/static-security-scan.json` |
| 依赖漏洞 | `npm audit` | NOT_EVALUATED | 未联网 |
| P1 | `reaudit_p1_registry.mjs` | PASS_WITH_BOUNDARY，原 71 条单独复核 | `p1/p1-reaudit.json` |
| 许可证/SBOM | `generate_supply_chain.mjs` | REVIEW_READY，601 依赖 | `supply-chain/` |

最终整体：`PENDING_OWNER_ACCEPTANCE`。R00.2 阶段仍为 `IN_PROGRESS_NOT_PASS`。

## 9. 2026-12-11 第三轮：7 片段工程“完整撤销”验收的只读产物核对

- 性质：**产物核对 + 真实编辑器无头加载核对**，不替代负责人人工验收；未执行分割/拖动/撤销/重做/保存。
- 命令：`node .tools\r00.2\owner-acceptance\tools\verify-saved-state.mjs`
- 结果：**12/12 PASS**；标题栏 `1920x1080 | 30 fps | 8s | 13 个片段 | 2 个媒体 | 缺失 0 个`；
  轨道 `V1 5 / A1 5 / A2 3`；A2 三段逐个选中显示 `-6.0dB`；DOM 条目与 `project.json` 完全一致。
- 证据：`.tools/r00.2/owner-acceptance/06-review/evidence-turn3/saved-state-check.json`（含截图）。
- 结构：分割点 30、100；联动拖动使末段 100→170；时间线唯一空档 100–170 由手动拖动产生；
  45、80 的源区间跳变为原始 7 片段工程固有。
- 记录：`.tools/r00.2/owner-acceptance/07-acceptance/R00.2-R1-OWNER-ACCEPTANCE-RECORD-20261211-turn3.md`。
- 未完成：撤销序列 13→13→10→7、重做序列 7→10→13→13 的过程计数，以及播放/45 帧连续性/−6 dB 听感/A1 跟随的书面观察 → `PENDING_MANUAL`。
