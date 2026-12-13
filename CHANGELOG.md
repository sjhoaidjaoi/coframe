# 变更日志（CHANGELOG）

本文件记录**已进入仓库的实质变更**。阶段验收结论不在此宣布，只登记“发生了什么改动”；
阶段是否 PASS 以 `docs/coframe-v2/acceptance/*.json` 与负责人书面结论为准。

格式：日期 · 类型 · 摘要 · 证据/相关文档。历史条目按仓库提交回溯整理，未改写既有事实。

## [未发布] 2026-12-13 — MVP-02.1-R2 缓存身份绑定与重复语义分析修复

分支 `fix/mvp-02.1-provider-safety-r1`（在 R1 修复分支追加，不新建分支）；R2 起点 `3ac6b9e102a41b4044c0a178d46e950097eee6f7`。
只修复独立复核确认的缓存身份与重复分析问题，不重做 MVP-02.1，不进入 MVP-02.2，未调用真实模型，未合并 `main`。

### 安全

- 缓存命中现在绑定当前请求身份：`document.projectId/assetId/sourceHash` 必须与请求一致；manifest 的
  `projectId/assetId/sourceHash` 同样校验。
- manifest 的 `relativePath` 必须精确等于 `<sourceHash>/analysis.json`，解析路径必须等于预期 analysis 文件，
  并执行词法包含与 realpath 包含检查。
- 关键帧安全边界由可信请求身份决定，不再使用缓存文档自称的 `projectId/assetId`；读取前再次校验身份、
  实际大小与 SHA-256。
- 身份不一致返回 `STORE_IDENTITY_MISMATCH`，不读取其他项目素材，不向其他项目目录写入分析结果。

### 修复

- 模型证据 ID 改为 `ev-model-<runToken>-<shotId>`，`runToken` 由本次 `requestId` 派生；重复分析不再产生
  `evidenceReferences contains duplicate ids`。
- 合并前剔除旧 `model_observation` 证据，保留本地镜头/关键帧/质量/音频证据；本次未返回的镜头清除旧模型语义并
  标记 `not_run`，不伪装成本轮新结果。
- A07 的 `fetchCount` 改为在真实 Mock Fetch 入口累加，并校验发送图片均来自当前素材、外部 JPEG 未被读取或发送。

### 测试

- 新增 11 项：A10–A15（缓存身份/跨项目/跨素材）、B10–B14（连续分析/重复证据/部分覆盖/失败保留/重开再分析）。
- `understanding-provider-safety.test.mjs` 现为 48 项；原 382 项全部保留。
- 正式 `cd workbench && npm test`：**393/393 PASS，0 fail，0 skip，exit 0，194064.3078 ms**（Node v24.22.2，
  Windows NT 10.0.26300.0）；日志 `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`。
- 首轮全量 391/393，两条失败仅为旧测试仍断言固定证据 ID；修正断言后 393/393，未关闭重复证据检测。首轮日志保留。

### 文档

- 新增 `MVP-02.1-R2-REPAIR-REPORT.md`、`MVP-02.1-R2-status.json` 与 R2 证据目录。
- 在基线 `66e29e4` 的临时工作树运行 `check_docs.ps1`：基线 18 条断链，当前 3 条，当前无新增；3 条均为
  Phase 03 历史 ZIP 引用，记为历史文档债，不修改历史结论。
- 同步状态入口与交接文档；历史 R1 的 382/382 记录保留。

## [未发布] 2026-12-13 — MVP-02.1-R1 Provider 安全、缓存路径与语义契约修复

分支 `fix/mvp-02.1-provider-safety-r1`；基线 `66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`（父 `a8e216af4...`）。
仅定向修复独立复核发现的 A–F；未重做 MVP-02.1，未真实调用模型，未外发视频/音频/关键帧，未合并 `main`。

### 安全

- 缓存命中不再只看 `sourceHash`/`schemaVersion`：重新执行 `validateUnderstanding()`，篡改 `analysis.json` 的
  `relativePath`、`bytes`、`sha256` 均会被拒绝。
- 新增 `resolveKeyframeFile()`：词法路径包含 + `realpath` 真实包含双检；拒绝符号链接、Junction/reparse、
  非普通文件、超限大小；`keyframesForProvider()` 统一走该函数。
- Provider 读取关键帧前再次 `lstat`/`realpath`；以 `O_NOFOLLOW` 打开、`fstat` 普通文件与大小、读取后重算
  实际 SHA-256 并复验字节数，不信任文档 `bytes`。
- 单视频视觉请求必须同时授权 `keyframes` + `prompt`；授权对象规范化后传入 Provider 二次校验，实际请求字段与
  授权字段不一致即拒绝；默认 `EXTERNAL_MODEL_ENABLED=false` 与 Key 脱敏保持。
- 模型镜头结果强制完整版本化字段（`description/scene/objects/actions/camera/creative/confidence`）；允许显式
  `null`/`unknown`，禁止缺字段、非法枚举、静默补齐、未返回镜头伪造成已分析。
- 关键帧选择改为首/中/尾确定性全时长覆盖；Prompt 只列实际发送的镜头；只接受实际发送过视觉证据的 `shotId`，
  其余保持 `not_run` 并标记 `partial`。
- 外发审计改为 `NOT_STARTED / PREPARED / REQUEST_DISPATCHED / RESPONSE_RECEIVED / FAILED_BEFORE_DISPATCH /
  OUTCOME_UNKNOWN` 六态；读取/授权失败不记已外发，只有响应到达才 `RESPONSE_RECEIVED`。

### 测试

- 新增 37 项：`understanding-store-server.test.mjs` A01–A09、`understanding-provider.test.mjs` B01–B09/E01–E05、
  `understanding-contract.test.mjs` C01–C09、`understanding-local.test.mjs` D01–D05；原 345 项全部保留。
- 正式 `cd workbench && npm test`：**382/382 PASS，0 fail，0 skip，exit 0，192778.0194 ms**（Node v24.22.2，
  Windows NT 10.0.26300.0）；日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- 所有 Provider 测试只使用 Mock Fetch/本地测试服务；未设置真实 API Key。

### 文档

- 新增 A–E 修复前后报告、外发安全审计、单帧语义边界说明；修订 `MVP-02.1-EXISTING-CAPABILITIES-AUDIT.md`
  的 Phase 03 复用成本/适配器/Worker/API/双路径结论。
- 同步 `AGENTS.md`、`PROJECT_STATUS`、`CURRENT_STATE`、`HANDOFF`、`AGENT_HANDOVER`、`PROJECT_PROGRESS_REPORT`、
  `FEATURE_MATRIX`、`NEXT_TASK`、`TASKS`、`KNOWN_ISSUES`、`TEST_ACCEPTANCE` 与状态 JSON；新增负责人签收记录。
- 阶段结论保持 `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，等待负责人与 ChatGPT 独立审核；不进入 MVP-02.2。

## [未发布] 2026-12-13 — MVP-02.1 真实多模态接入与单视频理解闭环（工程部分）

分支 `feature/mvp-02.1-multimodal-understanding`；基线 `a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`。
仅完成 A/B/C/E/F 与 G 工程回归；D 真实模型因无负责人批准的供应商/模型/Key/素材而 `BLOCKED`，未发真实请求。

### 新增

- `workbench/src/understanding/`：`contracts.mjs`（`CoFrameClipUnderstanding/v1`）、`errors.mjs`、`ffmpeg.mjs`、
  `media-analyzer.mjs`、`provider.mjs`（OpenAI-compatible、超时/取消/重试/请求 ID/JSON 校验/错误分类/统计）、
  `service.mjs`、`store.mjs`（独立目录 + `latest.json` + 源哈希失效）、`server.mjs`（只读本地服务）、`cli.mjs`。
- `workbench/bin/coframe-understanding.mjs`（`analyze`/`serve`/`provider-status`）。
- `workbench/tests/understanding-{contract,local,provider,service,store-server}.test.mjs` 共 33 项。
- `ffprobe-static@3.1.0`、`ffmpeg-static@5.3.0`（exact pin，仅本地媒体处理）。
- `docs/coframe-v2/mvp-02.1/`：能力盘点、技术设计、模型 Provider 评估、测试证据。

### 行为

- 单视频本地分析：SHA-256/时长/分辨率/帧率/音轨/镜头/关键帧/质量/音频特征；支持无音轨、竖屏、异帧率、损坏/空文件、取消。
- 关键帧记录实际缩放后的 JPEG 宽高（最大 960 宽）；1080p 素材回归验证为 960×540，避免把原片尺寸误写入证据。
- 默认 `EXTERNAL_MODEL_ENABLED=false`；未授权外发返回 `EXTERNAL_MODEL_DISABLED`，本地结果保留；不记录/打印 Key。
- 工作台在 FreeCut 右侧增加只读理解面板；未改时间线、`edit-state.json`、`EditCommand/v1`、`batchEdit` 语义、FreeCut 上游。

### 测试

- 定向：33/33 PASS（8633.6333 ms）。
- 全量：`node --test --test-isolation=none --test-reporter=tap workbench/tests/*.test.mjs` → **345/345 PASS，0 fail/skip，exit 0，315273.5309 ms**，日志 `.tools/mvp-02.1/logs/full-suite-final.log`。
- 真实 Chrome 用例需脱离 DSH 文件沙箱；沙箱内 `EPERM` 属环境限制，已如实记录。

### 限制

- `REAL_MODEL_TEST=NOT_RUN`；没有项目级签名外发 consent，只有逐次 CLI 确认。
- 语义字段默认 `not_run/unknown/0%`；ASR 未接入；4K/VFR/超长未压测；只读面板未与时间线定位联动。
- 阶段状态 `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；未合并 `main`、未强推、未进入 MVP-02.2。

## [未发布] 2026-12-13 — R00.2.5-T02-R2.1-R1 父目录链接与 dangling Owner Key 链接修复

分支 `fix/r00.2.5-t02-r2.1-r1-path-guard`；基线 `66b9213a76e7350fa54e1725cb196af0854f9945`（R2.1 最终 HEAD）。
未合并 `main`，未强推，未改写 R2.1 历史。

### 安全

- `workbench/src/recovery-authorization.mjs`：新增 `assertPlanAncestorChain()` / `assertPlanDirectoryPath()`；
  `buildRecoveryPlan()` 显式检查 `projects/<id>/coframe/` 自身为真实普通目录，`readPlanFile()` 与
  `listPlanDirectory()` 先校验祖先链。符号链接、Junction/reparse、非目录、realpath 与词法不一致一律
  `RECOVERY_PLAN_UNSAFE`；`coframe/` 缺失但最近存在祖先安全时仍允许记录 missing 并恢复。
- `workbench/src/principal.mjs`：新增 `lstatOwnerKeyTarget()` / `assertOwnerKeyFinalComponent()`；
  `loadOwnerKey()` 与 `writeOwnerKey()` 对最终组件始终执行 `lstat`，dangling symlink 与非普通文件一律拒绝；
  删除以 `existsSync()` 判断链接的逻辑；`writeOwnerKey()` 在 mkdir 前后各检查一次，文件不存在时以 `wx` 独占创建。

### 测试

- `recovery-plan-binding.test.mjs` 新增 A13–A18（6 项）；`owner-key-path-safety.test.mjs` 新增 C08–C15（8 项）；
  共新增 14 项，原 298 项全部保留。
- 正式 `cd workbench && npm test`：**312/312 PASS，0 skip，exit 0，138031.561 ms**；
  日志 `docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/full-suite-npm-test-20261213-115016.log`。
- `scripts/check_docs.ps1` PASS（299 篇 Markdown，31 个必需文件，0 failure，exit 0，见证据日志）。

### 文档

- 修正 R2.1 审核包 `BEFORE-AFTER.md`：排序为 UTF-16 code unit、started 错误码为 `RECOVERY_AUDIT_FAILED`、
  审计不完整返回结构改为实际 `status/code/audit/authorization` 字段、B01–B09 为 8 个测试、C01–C07 为 7 项、
  TOCTOU 表述区分“签发后/锁内重算前”与“锁内重算后非合作写入”。
- 新增 `docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-R1-report.md`；同步状态 JSON、PROJECT_STATUS、
  CURRENT_STATE、HANDOFF、KNOWN_ISSUES、NEXT_TASK、TEST_ACCEPTANCE、ROADMAP、FEATURE_MATRIX；
  R2.1 历史报告与审核记录保留，仅更正测试计数。

## [未发布] 2026-12-13 — R00.2.5-T02-R2.1 恢复计划全量绑定、审计失败关闭与 Owner Key 路径安全（历史）

分支 `fix/r00.2.5-t02-r2.1-plan-binding-audit`；基线 `b76574d532e312dbc746ba5b055d00b2f408032e`（远程实测一致）；
工程提交 `ad0ff32dac80c98eca887aa1d5a7586ea01c6530`。未合并 `main`，未强推，未改写历史。

### 安全

- `workbench/src/recovery-authorization.mjs`：恢复计划升级为 `coframe.recovery-plan/v2`，覆盖 `project.json`、
  `edit-state.json`、`oplog.jsonl`、`idempotency.jsonl`、journal 目录与每个 journal 文件、
  `legacy-migration-pending.json`、`legacy-migration-report.json`、`legacy-backups/` 目录与每个备份文件；
  记录存在性/类型/大小/SHA-256，确定性排序；签发前与锁内各算一次，变化即拒绝。明确排除
  `recovery-nonces.jsonl`（防重放状态）与 `recovery-audit.jsonl`（审计输出），二者单独严格处理。
- `workbench/src/executor.mjs`：顺序固定为 lock → plan → grant → nonce → started → 恢复写 → succeeded；
  started 失败抛 `RECOVERY_AUDIT_FAILED` 且不调用 `reconcileLocked`/`loadEditState`；succeeded 失败返回
  `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`。
- `workbench/src/principal.mjs`：Owner Key 与 repoRoot 使用 realpath，检查最终文件与最近存在祖先，
  拒绝符号链接/Junction/非普通文件；`writeOwnerKey` 在 mkdir 后复检。
- `workbench/src/recovery-authorization.mjs`：workspace 统一 realpath + Windows 小写，plan/grant/verify/audit 共用。
- `workbench/src/command-schema.mjs`：新增 `RECOVERY_PLAN_UNSAFE`、`RECOVERY_NONCE_UNRECORDED`、
  `RECOVERY_AUDIT_FAILED`、`RECOVERY_COMPLETED_AUDIT_INCOMPLETE`；owner 控制台对审计不完整结果 exit 3。

### 测试

- 新增 `recovery-plan-binding.test.mjs`（A01–A12）、`recovery-audit-failure.test.mjs`（B01–B09）、
  `owner-key-path-safety.test.mjs`（C01–C07），共 27 项。
- 正式 `cd workbench && npm test`：**298/298 PASS，0 skip，exit 0，137572.5447 ms**；直接命令复核 298/298；
  原 271 项全部保留。日志 `docs/coframe-v2/evidence/R00.2.5-T02-R2.1/logs/`。
- `scripts/check_docs.ps1` PASS（296 篇 Markdown，exit 0）。

### 文档

- 新增 `docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-report.md`；更新状态 JSON 与项目/交接/风险/测试文档；
  R2 历史报告加“R2.1 更正”说明，旧证据保留。
- `R00_2_5_STAGE_STATUS` 仍为 `IN_PROGRESS_NOT_PASS`；`MVP_02=NOT_GRANTED`；`MAIN_MERGE=NOT_GRANTED`。

## [未发布] 2026-12-12 — R00.2.5-T02-R2 恢复权限安全修复、负责人验收归档与独立审核包

分支 `fix/r00.2.5-t02-r2-recovery-auth`（基线 `8786e2fca72df4aaf3da94f948643b276e1901e2`）；
真实提交/推送 SHA 见 `docs/coframe-v2/acceptance/R00.2.5-T02-status.json -> git`。未合并 `main`，未强推，未改写历史。

### 安全（恢复权限）

- 删除 `workbench/bin/coframe-edit.mjs` 中的固定确认字符串 `RESTORE-VERIFIED-HISTORY`；AI CLI 的 `recover` 与 `migrate`
  在规划、加锁、写 journal 之前直接 `fail-closed`（`RECOVERY_OWNER_INTERACTION_REQUIRED`），修改 JSON/伪造
  `actor|operator|human|force` 均无效；`migrate` 不再映射为 `recover`，明确返回不支持。
- 新增 `workbench/src/recovery-authorization.mjs`：owner HMAC-SHA256 一次性恢复授权，绑定 `schemaVersion`、`action`、
  `operator`、`keyId`、`workspace`、`projectId`、`recoveryPlanDigest`、`issuedAt`、`expiresAt`、`nonce`、`signature`；
  恢复前重新计算实际 plan 摘要，摘要/workspace/projectId/action 不符、过期、重复 nonce、错误 keyId 全部拒绝。
- `workbench/src/executor.mjs`：`recover(projectId)` 只能由 `caller: "owner-console"` 发起并携带通过校验的授权；
  `workbench/bin/coframe-owner-console.mjs` 新增 `recover` 子命令（`--workspace/--timestamp/--ttl-seconds`），
  恢复审计追加写入 `recovery-audit.jsonl`（含授权摘要与恢复前后状态，失败也记录）。
- `workbench/bin/coframe-recover.mjs` 严格只读：不再输出可直接复制的确认字符串，输出 `nextAction` 与 owner 控制台命令。

### 测试

- 新增 `workbench/tests/recovery-authorization.test.mjs`（11 项：AI recover/migrate 拒绝且不写项目/journal/revision、
  错误 key、过期、plan 篡改、错误 workspace/projectId、nonce 重放、正确授权恢复、审计追加、恢复后重开）。
- 适配 `real-process-crash`（fresh-process 恢复改经 owner 控制台，仍保留退出码 137）、`batch-edit`（owner 授权）、
  `trusted-authority`（固定字符串不再授予 owner 权限）、`recover-locking`、`fault-injection`（真实 owner key 签发授权）。
- 全量 **271/271 PASS，0 skip，exit 0，57921.3843 ms**，Node v24.22.2，
  日志 `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log` 与 `...-184210.log`（两次独立全量 271/271）；`scripts/check_docs.ps1` PASS（295 个 Markdown，exit 0）。

### 文档与验收

- 负责人 2026-12-12 人工验收正式归档：T01 4 份视频、T02-R1 5 份视频、真实工作台 10 步操作，结论 `PASS_WITH_NOTES`
  （不升级 PASS，不虚构逐帧结果）；R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`。
- `R00.2.5-T01-acceptance.md`、`R00.2.5-T02-acceptance.md`、`R00.2.5-T02-status.json`（revision R2）及
  `AGENTS.md`、`docs/PROJECT_STATUS.md`、`docs/AGENT_HANDOVER.md`、`docs/agent/{CURRENT_STATE,HANDOFF,TASKS}.md`、
  `docs/FEATURE_MATRIX.md`、`docs/ROADMAP.md`、`docs/NEXT_TASK.md`、`docs/ARCHITECTURE.md`、`README.md` 同步。
- 新增 `docs/coframe-v2/security/windows-owner-key-acl.md`：Windows ACL 实测记录，安全假设记为
  `LOCAL_TRUSTED_OPERATOR_ONLY`（同账户进程无 OS 级隔离，不虚构生产级隔离）。
- 素材库 `HEBTU-Campus-V1` 仍 `DATASET_BLOCKED`；5 份 720p 成片为本地功能验收件，非高清演示件。

## [未发布] 2026-12-11 — R00.2.5-T02-R1 可信人类权限、真实崩溃恢复与 720p 验收渲染

分支 `feat/r00.2.5-t02`（HEAD `eca1e00`），R1 成果在当前工作树（未提交）。

### 新增（可信人类权限）

- `workbench/src/principal.mjs`：ai|owner 双通道（默认 ai，失败关闭），owner-grant `coframe.owner-grant/v1`
  为 HMAC-SHA256 签名，绑定 command digest + nonce + 120 s TTL；owner key 以 0600 持久化且必须位于仓库外。
- `workbench/bin/coframe-owner-console.mjs`：owner 签名入口；`executor.mjs:248` 对每条命令调用
  `authorizeCommand`，AI 通道不能声明 human / force / 锁定覆盖；审计写入
  `projects/<id>/coframe/owner-authorizations.jsonl`。
- `sourcePassThrough`：规范化命令只复制已知 `source` 字段，阻断伪造 `source.kind` / actor / force /
  overrideReason / lockedBy；锁定与解锁需已验证 owner-grant。

### 新增（真实恢复与回滚证据）

- `workbench/tests/real-process-crash.test.mjs`：真实子进程 `process.exit(3)`（崩溃点
  `COFRAME_CRASH_POINT=journal:append:temp-write`），fresh-process recover、幂等重放、LockSet 重启存活、
  重启后锁保护仍生效；不再以 in-process FaultInjection 代替真实进程重启。
- `workbench/tests/batch-edit.test.mjs`：回滚后断言 `project.json` 字节一致、`edit-state.json` 业务态一致、
  LockSet 为空、revision 不变、无新增 applied 命令、无部分时间线编辑；journal 保留失败记录供审计。
- 真实工作台闭环：打开 `heb04`、UI 键盘删除 2 个片段（12→10，含关联音频）、刷新后持久化、导出 620 帧。

### 新增（素材与渲染）

- HEBTU-Campus-V1 收到 5 份负责人提供原件（共 389.26 s：四份 1280×720、一份 960×544；3 份带第三方抖音水印），
  0 份达 1920×1080、0/8 段正式入库，仍 `DATASET_BLOCKED`；负责人需接受 720p 功能测试例外或补 ≥8 段干净 1080p。
- 五份 720p 本地验收成片：`media_data/acceptance/HEBTU-Campus-V1/renders/`（HEBTU-01 baseline 14.912 s、
  HEBTU-02 text 14.912 s、HEBTU-03 transition 14.912 s、HEBTU-04 batch-edit 20.672 s、HEBTU-05 locked-edit 14.912 s；
  1280×720 h264 yuvj420p 30fps + aac），由真实工作台 UI 导出，状态 `PENDING_MANUAL`；仅本地功能验收，
  不作为产品级画质展示。导出 worker 在本机回退主线程（`renderWorkerFallbackObserved`）。

### 测试

- `node --test --test-reporter=tap workbench/tests/*.test.mjs`：**259 tests / 259 pass / 0 fail / 0 skipped**，
  exit 0，56190.942 ms，日志 `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`。
- 新增 `workbench/tests/trusted-authority.test.mjs`（8 项）与 `workbench/tests/real-process-crash.test.mjs`（1 项）；
  较 T02 的 249 本次 +10。
- 前序失败如实记录：`integration-six-ops` 从 AI 执行器声称 human（改为 `kind=ai`）、哈希 fixture 缺失
  （重新生成）、lock-race 争用脚本被单行 `//` 注释吞掉后半段（改为换行拼接 + readiness barrier）；
  lock-race 风险记录仍 OPEN。

### 文档同步

- 同步 `docs/PROJECT_STATUS.md`、`FEATURE_MATRIX.md`、`ROADMAP.md`、`NEXT_TASK.md`、`AGENT_HANDOVER.md`、
  `PROJECT_PROGRESS_REPORT.md`、`V0.1_EVALUATION_PLAN.md` 与 `README.md`；T01 仍 `PENDING_OWNER_ACCEPTANCE`
  （仓库内无书面确认，此前声称的 `PASS_WITH_NOTES` 无证据）。

### 未变更 / 未做

- 未进入 MVP-02 / R01 / Phase 08；未宣布任何阶段 PASS；未实现锁定 UI；未重写 FreeCut；未新增第三方依赖。
- 已知限制：`moveClip` 不校验重叠；浏览器人工编辑不持有项目锁；导出 worker 路径未验证；
  输出画布仅 720p（拒绝放大）。

## [未发布] 2026-12-11 — R00.2.5-T02 原子批量、LockSet 最小机制与 HEBTU-Campus-V1 素材库

分支 `feat/r00.2.5-t02`（基线 `4a3f2924f23bb4f94dc35422cc9735ef6f03960d`），**仅工作树成果，未提交**。

### 新增（命令层）

- `EditCommand/v1` 新增 `operationType: batchEdit`（单批最多 200 条，`BATCH_MAX_OPERATIONS=200`）与
  `lockItems` / `unlockItems`；空批次、嵌套批次、重复 `opId` → `BATCH_INVALID`，超限 → `BATCH_TOO_LARGE`。
- 原子语义：同一事务、一次 preflight、全部成功才提交、失败整批回滚且 `revision`/`project.json` 字节不变、
  journal 保留失败记录；提交前复核权威 revision 与 project hash，带外改动 → `CONCURRENT_MODIFICATION`。
- 批次内跨操作引用 `@opId.clipIds.N`（只能引用更早操作）；批次内禁止夹带锁命令（`LOCK_REQUIRES_HUMAN`）。
- 幂等：同 `commandId` + 同内容重放 → `replay.marker=idempotent_replay`；同 `commandId` + 不同内容 →
  `DUPLICATE_COMMAND` / `IDEMPOTENCY_HISTORY_UNVERIFIABLE`；已提交 `batchId` 换 `commandId` 再用 → `DUPLICATE_COMMAND`。
- `workbench/src/lock-set.mjs`（本任务开始前已在未提交工作树，本次为接线 + 断言 + 测试）：
  item / range 两类锁，覆盖视频、字幕、音频片段与 `trackId+startFrame+endFrame` 时间范围；
  冲突 → `LOCKED_RANGE_CONFLICT`（含 conflicts 明细），批次任一操作命中锁定则整批拒绝；
  持久化于项目 sidecar `edit-state.json` 的 `locks`（`coframe.lock-set/v1`），重开/重启后仍在。
- AI 建档与覆盖均为人类专属：AI 创建锁 → `LOCK_REQUIRES_HUMAN`，AI force → `LOCK_OVERRIDE_REQUIRES_HUMAN`；
  锁定界面未实现（按任务书留到 MVP-05）。

### 新增（标准素材库）

- HEBTU-Campus-V1：状态 `DATASET_BLOCKED`，已入库 **0 段 / 0 秒**，登记 **5 条候选**（全部 `UNKNOWN` 授权、
  未购买、未下载，仅作候选登记）；本机本次无外网（HTTP 代理 `127.0.0.1:7688` 拒绝连接），未伪造下载或授权。
- 新增登记与检测文件：`media_data/acceptance/HEBTU-Campus-V1/{manifest,quality-report}.json`、`README.md`，
  权威记录 `docs/acceptance/HEBTU-Campus-V1.md`，检测工具 `tools/media-quality-check.mjs`
  （ffprobe + 全片解码 + blackdetect/freezedetect/blurdetect + SHA-256 + 关键帧，永不自动入库）。
- `.gitignore` 仅放行上述三个登记文件，`originals/proxies/renders/previews` 全部忽略。
- E-01..E-05 五份高清验收成片（`HEBTU-01-baseline.mp4` 等）状态 `BLOCKED`，未生成，不允许用旧低清素材冒充。

### 测试

- `node --test` 全部 34 个 workbench 测试文件：**249 tests / 249 pass / 0 fail / 0 skipped**，退出码 0，
  耗时 67278ms，日志 `.tools/r00.2.5-t02/full-test.log`。
- 新增 `workbench/tests/batch-edit.test.mjs`（6 测试）与 `workbench/tests/lock-protection.test.mjs`（7 测试）；
  相对 T01 全量 236 本次 **+13**。
- 曾有一次单进程并行跑出 lock-race flaky 失败，单文件 5/5 通过，已如实记录，未删除或放宽用例。

### 未变更 / 未做

- 未进入 MVP-02 / R01 / Phase 08；未宣布任何阶段 PASS；未实现锁定 UI；未重写 FreeCut；未新增第三方依赖。
- 已知限制：`moveClip` 不校验片段重叠（既有执行器缺口，未改）；浏览器人工编辑不持有项目锁
  （AI 与人工写入互斥是 MVP-05 硬前置）；`removeTransition` / `removeTrack` 上游不支持。
- 权威文件：`docs/coframe-v2/acceptance/R00.2.5-T02-status.json`、`R00.2.5-T02-acceptance.md`、
  `docs/acceptance/HEBTU-Campus-V1.md`、`docs/coframe-v2/edit-command-protocol.md`（已新增批量协议章节）。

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
