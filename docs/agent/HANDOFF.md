# CoFrame 当前跨 Agent 交接

## 000R2. 2026-12-13 19:55 MVP-02.1-R2 缓存身份与重复语义分析修复（最新；等待独立审核）

```text
CURRENT_BRANCH                  = fix/mvp-02.1-provider-safety-r1
R2_START_COMMIT                 = 3ac6b9e102a41b4044c0a178d46e950097eee6f7
MVP_02_1_R2_IDENTITY            = DONE
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（393/393）/ MANUAL_PENDING
MVP_02_1_STATUS                 = IN_PROGRESS_NOT_PASS
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
R00_2_5_STAGE_STATUS            = PASS_WITH_SCOPE
R2_1_R1_INDEPENDENT_REVIEW      = PASS_WITH_SCOPE
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 修复范围：缓存 `projectId/assetId/sourceHash` 与当前请求、manifest、预期 `analysis.json` 路径绑定；关键帧安全边界改由可信请求身份决定，身份不一致返回 `STORE_IDENTITY_MISMATCH`；模型证据 ID 按本次 `requestId` 派生，重复分析不再产生重复 ID；未返回镜头清除旧语义并 `not_run`；A07 改为真实 Mock Fetch 计数。
- 新增 11 项测试（A10–A15、B10–B14），原 382 项全部保留；正式全量 **393/393 PASS，0 fail / 0 skip，exit 0，194064.3078 ms**，日志 `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`。
- 交付：`docs/coframe-v2/mvp-02.1/MVP-02.1-R2-REPAIR-REPORT.md`、`docs/coframe-v2/acceptance/MVP-02.1-R2-status.json`、R2 证据目录、SHA256SUMS 与独立审核 ZIP。
- 文档检查：基线 `66e29e4` 临时工作树 18 条断链，当前 3 条，无新增；3 条均为 Phase 03 历史 ZIP 引用，记为历史文档债，不伪造 PASS。
- **下一位 Agent 的第一个任务**：只做独立审核，不开发。核对 R2 diff、393/393 日志、A10–A15/B10–B14 全部 11 项测试、缓存身份与重复分析证据、审核包；审核前不得合并 `main`、不得进入 MVP-02.2。
- 明确禁止：真实模型外发、上传真实视频/音频/用户关键帧、伪造 `REAL_MODEL_TEST`、宣称阶段 PASS、关闭历史 OPEN 风险。

## 000R1. 2026-12-13 16:48 MVP-02.1-R1 Provider 安全与语义契约修复（历史）

- R1 修复缓存契约复验、关键帧安全读取、外发双字段授权、严格语义契约、视觉证据 shotId 与六态外发审计。
- 新增 37 项测试，原 345 项保留；正式全量 **382/382 PASS，0 fail / 0 skip，exit 0，192778.0194 ms**，日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- R1 历史记录保留，不再作为当前交接口径。

## 000MVP. 2026-12-13 15:10 MVP-02.1 单视频理解闭环（最新；D 阶段阻塞）

```text
CURRENT_BRANCH                  = feature/mvp-02.1-multimodal-understanding
BASE_COMMIT                     = a8e216af4b72fd8d282f6927dbd05cf3bc600cfa
MVP_02_1_A_CAPABILITY_AUDIT     = DONE
MVP_02_1_B_CONTRACT_PROVIDER    = DONE
MVP_02_1_C_LOCAL_ANALYSIS       = DONE
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_1_E_PERSISTENCE          = DONE
MVP_02_1_F_WORKSPACE_UI         = DONE
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（345/345）/ MANUAL_PENDING
MVP_02_1_STATUS                 = IN_PROGRESS_NOT_PASS
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 交付事实：新增 `workbench/src/understanding/`（contracts/errors/ffmpeg/media-analyzer/store/provider/service/server/cli）、`workbench/bin/coframe-understanding.mjs`、5 个定向测试文件；复用 durable-fs/workspace，未改 FreeCut 上游、时间线、EditCommand、batchEdit、`edit-state.json`、数据库或 Android。
- 本地链路：FFprobe 元数据 + SHA-256 → FFmpeg 镜头边界/关键帧/质量 → 音频特征 → `CoFrameClipUnderstanding/v1` 落盘；默认不做语义推断，`semanticStatus=not_run`、`confidence=0`。真实合成 MP4 结果在 `.tools/mvp-02.1/local-smoke/`。
- Provider：OpenAI-compatible 可替换适配器，配置/超时/取消/有限重试/请求 ID/结构校验/错误分类/统计；默认 `EXTERNAL_MODEL_ENABLED=false`。未授权外发已实测 exit 1，本地结果保留。
- 工作台：`node workbench/bin/coframe-understanding.mjs serve --workspace <ws> --project <id> --freecut-url http://127.0.0.1:5173/`；只在 FreeCut 右侧增加只读面板，不自动修改时间线。
- 测试：`node --test --test-isolation=none --test-reporter=tap workbench/tests/*.test.mjs` → **345/345 PASS，0 fail/skip，exit 0，315273.5309 ms**；新增 33 项全通过；真实 Chrome 用例需脱离 DSH 沙箱。日志 `.tools/mvp-02.1/logs/full-suite-final.log`。
- 证据：`docs/coframe-v2/mvp-02.1/MVP-02.1-{EXISTING-CAPABILITIES-AUDIT,TECHNICAL-DESIGN,MODEL-PROVIDER-ASSESSMENT,TEST-EVIDENCE}.md`。
- **下一位 Agent 的第一个任务**：不要继续写业务代码。先核对分支/工作树与 345/345 日志，再把 `MVP-02.1-MODEL-PROVIDER-ASSESSMENT.md` 的 8 项决策提交负责人；只有负责人明确供应商、模型 ID、端点、专用 Key、授权素材与允许外发字段后，才可进入 D。
- 明确禁止：把本地无模型结果说成“AI 理解完成”、伪造真实模型测试、默认开启外发、上传完整 MP4/音频、使用其他项目 Key、改时间线/batchEdit/数据库、合并 main、进入 MVP-02.2。

## 000. 2026-12-13 11:55 R00.2.5-T02-R2.1-R1 定向安全补丁（历史快照，已被 MVP-02.1 段取代）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2.1-r1-path-guard
BASE_COMMIT                     = 66b9213a76e7350fa54e1725cb196af0854f9945（R2.1 最终 HEAD）
R00_2_5_T02_REVISION            = R00.2.5-T02-R2.1-R1
R00_2_5_T02_R2_1_COFRAME_DIR    = DONE（coframe 自身 + 祖先链真实目录检查）
R00_2_5_T02_R2_1_OWNER_KEY_LINK = DONE（lstat 判定；dangling 链接拒绝）
R00_2_5_T02_TESTS               = PASS（312/312，0 skip，exit 0，138031.561 ms；新增 14）
R2_1_INDEPENDENT_REVIEW         = BLOCKED_PENDING_R1_FIX
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 本次只做两个定向安全补丁：① `buildRecoveryPlan()` 显式检查 `coframe/` 自身与全部关键路径祖先链，Junction/符号链接/非目录/realpath 不一致一律失败关闭，coframe 缺失但祖先安全时仍合法；② `writeOwnerKey()`/`loadOwnerKey()` 始终 `lstat` 最终组件，dangling symlink 一律拒绝，不再用 `existsSync()` 判定链接。
- 新增 A13–A18、C08–C15 共 14 项；原 298 项未删除、未弱化；正式 `cd workbench && npm test` **312/312 PASS**（0 skip，exit 0）。
- 证据：`docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-R1-report.md`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/`、`.tools/CoFrame-T02-R2.1-R1-review-package.zip`。
- **下一位 Agent 的第一个任务**：只做独立复核，不开发。核对 R1 diff、312/312 日志、A13–A18/C08–C15 用例与审核包；复核前不得开始 MVP-02、不得合并 `main`、不得进入 R00.2.6。
- 执行恢复前必须关闭工作台中的项目编辑，并确认没有其他非合作写入者；本补丁不消除同一账户窗口或锁内重算后的非合作写入，仍为 `LOCAL_TRUSTED_OPERATOR_ONLY`。
- 明确禁止：宣称阶段 PASS、关闭 KEYLOSS/CRASH/TOCTOU/ACL 风险、把 720p 当 1080p、把 Owner Key 或媒体放入仓库/审核包。

## 000R2.1. 2026-12-13 10:45 R00.2.5-T02-R2.1 安全修复（历史快照，已被 R1 段取代）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2.1-plan-binding-audit
BASE_COMMIT                     = b76574d532e312dbc746ba5b055d00b2f408032e（远程实测一致）
ENGINEERING_COMMIT              = ad0ff32dac80c98eca887aa1d5a7586ea01c6530
R00_2_5_T02_REVISION            = R00.2.5-T02-R2.1
R00_2_5_T02_R2_1_PLAN_BINDING   = DONE（coframe.recovery-plan/v2）
R00_2_5_T02_R2_1_AUDIT          = DONE（started/succeeded 失败关闭）
R00_2_5_T02_R2_1_OWNER_KEY_PATH = DONE（realpath + 祖先 + 链接拒绝）
R00_2_5_T02_TESTS               = PASS（298/298，0 skip，exit 0，137572.5447 ms）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 本次只做 R2.1 安全修复：恢复计划覆盖全部影响恢复的输入（含 legacy pending/report/backups 与 journal 集合），
  签发后任意关键输入变化旧授权失效；恢复审计 started/succeeded 失败关闭；Owner Key 与 workspace 使用 realpath，
  拒绝最终文件链接与父目录 Junction。
- 新增 `workbench/tests/{recovery-plan-binding,recovery-audit-failure,owner-key-path-safety}.test.mjs` 共 27 项；
  原 271 项未删除、未弱化。
- 证据：`docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-report.md`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1/`、
  `.tools/CoFrame-T02-R2.1-review-package.zip`。
- **下一位 Agent 的第一个任务**：只做独立复核，不开发。核对 R2.1 diff、298/298 日志、A/B/C 用例与审核包；
  复核前不得开始 MVP-02、不得合并 `main`、不得进入 R00.2.6。
- 明确禁止：宣称阶段 PASS、关闭 KEYLOSS/CRASH/ACL 风险、把 720p 当 1080p、把 Owner Key 或媒体放入仓库/审核包。

## 000H. 2026-12-12 18:35 R00.2.5-T02-R2 恢复权限修复（历史快照，已被 R2.1 段取代）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2-recovery-auth（基线 8786e2f）
R00_2_5_T02_REVISION            = R00.2.5-T02-R2
R00_2_5_T02_ENGINEERING         = DONE
R00_2_5_T01_OWNER_ACCEPTANCE    = PASS_WITH_NOTES（负责人 2026-12-12）
R00_2_5_T02_R1_OWNER_ACCEPTANCE = PASS_WITH_NOTES（负责人 2026-12-12）
R00_2_5_T02_RECOVERY_AUTH       = DONE（owner HMAC；AI recover/migrate fail-closed）
R00_2_5_T02_DATASET             = DATASET_BLOCKED（720p 仅本地功能验收）
R00_2_5_T02_ACCEPTANCE_RENDERS  = PASS_WITH_NOTES（5 份 720p 功能验收，非高清）
R00_2_5_T02_TESTS               = PASS（271/271，0 skip，exit 0，57921.3843 ms）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 本次真实交付：
  - 负责人人工验收归档：T01 4 份视频、T02-R1 5 份视频与真实工作台 10 步操作，结论均 `PASS_WITH_NOTES`；
    记录在 `R00.2.5-T01-acceptance.md` §11、`R00.2.5-T02-acceptance.md` §5、`R00.2.5-T02-status.json`
    `owner_manual_acceptance_2026_12_12`。没有代填逐帧结论、没有升级为 PASS、没有改动历史日志。
  - 恢复权限修复：删除固定字符串 `RESTORE-VERIFIED-HISTORY`；AI CLI `recover`/`migrate` 在规划与锁之前拒绝
    （`RECOVERY_REQUIRES_OWNER` / `MIGRATION_NOT_SUPPORTED`，exit 2）；恢复只经 owner 控制台
    `coframe-owner-console.mjs recover` 签发 `coframe.recovery-grant/v1`（HMAC-SHA256，绑定
    action/operator/keyId/workspace/projectId/recoveryPlanDigest/issuedAt/expiresAt/nonce/signature），
    锁内重算计划摘要、nonce 单次、默认 300 s TTL；审计追加 `coframe/recovery-audit.jsonl`
    （started/succeeded/rejected/failed + 恢复前后状态）。
  - `workbench/src/recovery-authorization.mjs`（新）+ `executor.recover(projectId, { principal })`；
    `coframe-recover.mjs` 保持只读诊断，不再输出可直接复制的授权串。
  - Windows ACL 实测：用户目录/桌面/仓库存在 `Everyone FullControl`，仓库另有 `CodexSandboxUsers Modify`；
    记为 `LOCAL_TRUSTED_OPERATOR_ONLY`，不宣称 OS 级隔离。证据
    `.tools/r00.2.5-t02-r2/windows-acl.txt`、`docs/coframe-v2/security/windows-owner-key-acl.md`。
- 未提交/待提交文件：`workbench/src/{recovery-authorization,executor,command-schema}.mjs`、
  `workbench/bin/{coframe-edit,coframe-owner-console,coframe-recover}.mjs`、
  `workbench/tests/{recovery-authorization,real-process-crash,batch-edit,trusted-authority,recover-locking,fault-injection}.test.mjs`、
  `docs/coframe-v2/{acceptance/*,security/*,edit-command-protocol.md}`、`AGENTS.md`、`docs/*`、`CHANGELOG.md`。
  提交与推送后以 `R00.2.5-T02-status.json -> git` 和审核包 `GIT-STATE.md` 为准。
- 测试：`node --test --test-reporter=tap workbench/tests/*.test.mjs` → **271/271 PASS，0 skip，exit 0，57921.3843 ms**，
  日志 `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`；`check_docs` PASS。真实崩溃用例仍用独立子进程
  （退出码 137），未用 mock。
- **下一位 Agent 的第一个任务**：无代码开发任务。等待负责人与 ChatGPT 独立复核 T02-R2 diff、测试和审核包
  （`.tools/CoFrame-T02-R2-review-package.zip`）。复核前不得开始 MVP-02、不得合并 `main`。
- 明确禁止：宣称 R00.2.5 阶段 PASS、把 `PASS_WITH_NOTES` 升级成 `PASS`、把 720p 当 1080p、把 owner key 或媒体放进仓库/审核包、
  未经书面授权进入 MVP-02 及之后。

## 000. 2026-12-11 22:20 R00.2.5-T02-R1 工程完成（历史快照，已被 R2 段取代）

```text
CURRENT_BRANCH                 = feat/r00.2.5-t02（HEAD 4d7225b，已推送 origin）
WORKTREE                       = 脏：R1 代码、测试与证据尚未提交
R00_2_5_T02_REVISION           = R00.2.5-T02-R1
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED（5 份真实原件，0 段达 1080p，0 段正式入库）
R00_2_5_T02_ACCEPTANCE_RENDERS = PENDING_MANUAL（5 份 720p 本地功能验收成片）
R00_2_5_T02_TESTS              = PASS（259/259，0 skip，exit 0，56190.942 ms）
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（仓库内无书面确认）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

- 本次真实交付：
  - 信任的人为权威：`workbench/src/principal.mjs`（`ai`/`owner` 通道、默认 AI 最小权限、`coframe.owner-grant/v1`
    HMAC-SHA256 + nonce + 120 s TTL、owner 私钥 0600 且强制仓库外）与 `workbench/bin/coframe-owner-console.mjs`
    （init-key / apply）；`executor.mjs:248` 在指纹与锁前调用 `authorizeCommand`，`command-schema.mjs` 新增
    `SOURCE_NOT_AUTHORIZED` / `OWNER_GRANT_REQUIRED` / `OWNER_GRANT_INVALID`，owner 签名操作写
    `projects/<id>/coframe/owner-authorizations.jsonl`。信任假设：持有本机 0600 私钥的 owner 控制台即操作者，
    AI 入口拿不到密钥；未来 HTTP API 必须在服务端绑定角色。
  - 真实进程崩溃恢复：`workbench/tests/real-process-crash.test.mjs` 用真实子进程（`--fault-at after-journal
    --fault-mode exit`）以退出码 137 死亡，再由全新进程恢复，验证无半批、幂等重放一次、LockSet 可读、锁定仍生效。
  - 5 份验收 MP4 与 `HEBTU-Campus-V1` 真实素材登记（5 份原件、合计 389.26 s、全部 <1080p、3 份带抖音水印）。
- 已解决缺陷（按缺陷记录，不作为成果）：信任边界接入初期，锁命令在命令规范化/计划转换中丢失授权材料，真实 owner
  锁定被误判为无授权（`LOCK_REQUIRES_HUMAN` / `OWNER_GRANT_REQUIRED`）；修复为显式保留 `ownerGrant` 并统一由
  `authorizeCommand` 判定，`trusted-authority.test.mjs` 8 项回归锁定该边界。
- 未提交文件：
  - 修改：`workbench/bin/{coframe-edit,coframe-recover}.mjs`、`workbench/src/{command-schema,executor,idempotency}.mjs`、
    `workbench/tests/{batch-edit,integration-six-ops,lock-protection,lock-race}.test.mjs`、`AGENTS.md`、
    `docs/coframe-v2/acceptance/R00.2.5-T02-status.json`、素材库 `quality-report.json`、`docs/agent/*`
  - 新增：`workbench/src/principal.mjs`、`workbench/bin/coframe-owner-console.mjs`、
    `workbench/tests/{trusted-authority,real-process-crash}.test.mjs`、
    `scripts/r00_2/{build_t02_r1_workspace,render_t02_r1_acceptance}.mjs`、`media_data/acceptance/HEBTU-Campus-V1/renders/`
- 测试：`node --test --test-reporter=tap workbench/tests/*.test.mjs` → **259/259 PASS，0 skip，exit 0，56190.942 ms**，
  日志 `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`。三次失败重跑均已记录，未删测试、未降断言。
- **下一位 Agent 的第一个任务**：仍无代码任务。等负责人（1）观看 5 份 720p 成片并确认 T01/T02 人工验收，
  （2）就素材库作出书面决定（接受 720p 功能验收例外，或补齐 ≥8 段干净 1080p 校园素材），（3）审阅 T02-R1 证据。
- 明确禁止：把 5 份 720p 成片当 1080p 验收、宣称 T02/阶段 PASS、代填 T01 `PASS_WITH_NOTES`、未经授权进入 MVP-02/R01/Phase 08。

## 000. 2026-12-11 20:55 R00.2.5-T02 工程完成（历史，已被 R1 段取代）

```text
CURRENT_BRANCH                 = feat/r00.2.5-t02（基线 4a3f292）
WORKTREE                       = 已提交并推送（R1 HEAD 4d7225b；工作树仅剩记录 SHA 的收尾提交）
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED（HEBTU-Campus-V1 已入库 0 段）
R00_2_5_T02_ACCEPTANCE_RENDERS = BLOCKED（无合法高清校园素材）
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（未改变）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

- 本次真实交付：`batchEdit` 原子批量（≤200 条、禁嵌套、禁夹带锁命令、`@opId.clipIds.N` 跨操作引用、
  单事务一次 preflight、失败整批回滚、提交前 revision+权威 hash 复核）；`lockItems`/`unlockItems` 最小锁定
  （item/range、`LOCKED_RANGE_CONFLICT`、批次命中整批拒绝、`edit-state.json` 持久化、AI 建锁与覆盖均被拒）；
  素材库 HEBTU-Campus-V1 骨架 + `tools/media-quality-check.mjs`。
- 未提交文件：
  - 修改：`workbench/src/{command-schema,executor,op-plans,state-store}.mjs`、`workbench/tests/{command-schema,edit-state-hash}.test.mjs`、`.gitignore`、`AGENTS.md`、`README.md`、`CHANGELOG.md`、`docs/**`
  - 新增：`workbench/src/lock-set.mjs`（任务前已在工作树）、`workbench/tests/{batch-edit,lock-protection}.test.mjs`、`tools/media-quality-check.mjs`、`media_data/acceptance/HEBTU-Campus-V1/*`、`docs/acceptance/HEBTU-Campus-V1.md`、`docs/coframe-v2/acceptance/R00.2.5-T02-{status.json,acceptance.md}`
- 测试：`node --test` 34 文件 **249/249 PASS**（退出码 0，日志 `.tools/r00.2.5-t02/full-test.log`）。新增 13 个测试。
- **下一位 Agent 的第一个任务**：无代码任务。等负责人（1）书面签署 T01、（2）验收 T02、（3）决定素材获取路线。
  拿到合法素材后先按 `docs/acceptance/HEBTU-Campus-V1.md` §5 入库，再补 E-01..E-05 成片。
- 明确禁止：用旧低清素材顶替高清校园成片、把候选素材当已授权素材、宣称 T02 或阶段 PASS、未经授权进入 MVP-02。

## 000. 2026-12-11 19:50 V0.1-PRE-01 产品化文档冻结（历史）

```text
R00_2_5_T01_ENGINEERING_STATUS = DONE
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（唯一门禁，未改变）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_REMAINING_SUBTASKS     = NOT_GRANTED
R01_AUTHORIZATION              = NOT_GRANTED
PHASE_08_AUTHORIZATION         = NOT_GRANTED
MVP_00_DOCS                    = DONE
GITHUB_ABOUT_UPDATE            = NOT_DONE（gh 未登录）
```

- 本轮只做文档与仓库介绍：产品规格、AI 引擎方案、评测方案、算法复用表、开源采用与致谢、
  README 重写、路线图改为 MVP-00..06、T01 人工验收指南。**未动业务源码，未改任何验收结论。**
- 必读新文档（顺序）：`docs/V0.1_PRODUCT_SPEC.md` → `docs/V0.1_AI_EDITING_ENGINE.md` →
  `docs/V0.1_EVALUATION_PLAN.md` → `docs/V0.1_ALGORITHM_REUSE.md` →
  `docs/OPEN_SOURCE_ADOPTION.md` → `THIRD_PARTY_NOTICES.md`。
- 负责人当前唯一要做的事：按 `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`
  观看 4 份 MP4（`.tools/r00.2.5-t01/renders/`，哈希已复核），填写 `R00.2.5-T01-acceptance.md` 结论。
- **下一位 Agent 的第一个任务**：无（等负责人 T01 结论）。若负责人 PASS 并书面授权 T02，按
  `docs/NEXT_TASK.md` §13/§14 的提示词执行（含锁定校验）；未授权前只能做 §0 的非代码准备。
- 明确禁止：代填 PASS、提交 FreeCut 上游修改、把“规划中的 AI 能力”写成已完成。

## 000. 2026-12-11 18:50 R00.2.5-T01 工程完成（待负责人验收）

```text
R00_2_STAGE_STATUS             = PASS_WITH_SCOPE（仅已授权范围，非阶段全量）
R00_2_R1_OWNER_ACCEPTANCE      = PASS_WITH_SCOPE
R00_2_5_AUTHORIZATION          = APPROVED（仅 T01）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_T01_ENGINEERING_STATUS = DONE
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R01_AUTHORIZATION              = NOT_GRANTED
PHASE_08_AUTHORIZATION         = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING  = UNVERIFIED
```

- 本轮完成了 `addText` 与 `addTransition` 的真实执行、4 份 MP4 渲染、ffprobe/PSNR 帧级验证、单元+契约+真实集成测试（全量 236/236 PASS）、契约文档、验收记录与证据索引。
- 产物：`docs/coframe-v2/t01-edit-command-contract.md`、`docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`、`R00.2.5-T01-status.json`、`R00.2.5-T01-evidence-index.json`；证据在 `.tools/r00.2.5-t01/`（三个真实执行工作区 + renders + 命令 JSON + 测试日志）。
- 已知边界（写进交接，不要当缺陷偷偷修）：**命令层无 `removeTransition` planner**（2026-12-11 事实更正：上游 `edit-ops.ts:199-205,461` 已有 `applyRemoveTransition`，缺的是 `workbench/src/op-plans.mjs` 的 planner）→ 命令返回 `UNSUPPORTED_OPERATION`，过渡撤销只能 UI `Ctrl+Z`；命令层无 `removeTrack` → 撤销 `addText` 后空 overlay 轨残留；文本/音频不参与画面过渡；关键字撤销不持久化（R00.2-R1 addendum）。
- **本任务不宣布 PASS**。负责人验收前保持 `PENDING_OWNER_ACCEPTANCE`；不得进入 R00.2.5 其余子任务、R01 或 Phase 08，不得 commit/push。
- **下一位 Agent 的第一个任务：无（等待负责人对 4 份 MP4 的书面结论）。** 如负责人报 FAIL，先按 `R00.2.5-T01-acceptance.md` §5 定位是上游边界、渲染器截断还是命令层缺陷，再决定是否需要新授权。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；有证据支持的验收项予以认可，缺少完整记录的人工验收项列为负责人批准延期，不伪造 PASS。
- 收口签署文档：`docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md`；延期项 P-1..P-6 与风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN，不因收口关闭。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：仅覆盖已授权范围，不含 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- 下一步授权：R00.2.5-T01（addText + addTransition），工程状态 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`（见顶部最新段）；R00.2.5 阶段状态 `IN_PROGRESS_NOT_PASS`。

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

## 000. 2026-12-11 17:50 第三轮交接（R00.2-R1 负责人验收核对：只读）

```text
R00_2_R1_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（未变）
R00_2_STAGE_STATUS          = IN_PROGRESS_NOT_PASS（未变）
R00_2_5 / R01 / PHASE_08    = NOT_GRANTED（未变）
R00_OLD_PHASE08_ROUTE_MAPPING = UNVERIFIED（未变）
```

- 负责人已完成 7 片段工程的播放、两次分割、联动拖动、撤销、重做、保存（`m00909`），但未提供每步计数与观察值。
- 只读核对已确认：保存的 `r002-owner-undo-7` 为 **13 片段**（V1 5 / A1 5 / A2 3），分割点 30、100，
  联动拖动至 170，A2 三段 `-6 dB`；真实编辑器重开显示 `8s | 13 个片段 | 缺失 0 个`（12/12 PASS）。
- 时间线唯一空档 100–170（70 帧）由手动拖动产生；45/80 的源区间跳变为原始工程固有，非空档、非缺陷。
- 未完成：撤销三次的计数序列（13→13→10→7，首次撤销只还原拖动）与重做序列（7→10→13→13）；播放、45 帧连续性、−6 dB 听感、A1 跟随的书面观察。
- 记录：`.tools/r00.2/owner-acceptance/07-acceptance/R00.2-R1-OWNER-ACCEPTANCE-RECORD-20261211-turn3.md`
  （JSON 同名目录 `record-20261211-turn3.json`）；证据 `06-review/evidence-turn3/saved-state-check.json`。
- D-1…D-6 与 RISK-18/19/20/21-R1 均**未关闭**；D-6 仅补记录。
- **下一位 Agent 的第一个任务：无。** 等待负责人补齐上述记录并书面给出 R00.2-R1 结论；
  不得自行宣布 PASS，不得开始 R00.2.5 / R01 / Phase 08，不得 commit/push 或改写历史证据。

## 00. 2026-12-11 交接（R00.2-R1 证据一致性补正）

```text
R00_2_R1_EVIDENCE_ADDENDUM  = DONE（只补证据/文档一致性）
R00_2_STAGE_STATUS          = IN_PROGRESS_NOT_PASS
R00_2_R1_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5 / R01 / PHASE_08    = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING = UNVERIFIED
```

- 权威测试：225/225 PASS（`…/20261211-evidence-addendum/workbench-tests-addendum.log`），
  历史 222/222 保留未改。
- 新增测试 3 项（junction root / coframe junction / RISK-22 重复步骤零写入），未跳过任何用例。
- 交付 ZIP `CoFrame-R00.2-R1-acceptance-closure-review.zip` 外部核验：452013 字节，
  SHA256 `16ceb746…5e63`，141 条目；ZIP 内旧 `package-result-closure.json` 为历史，不作为自身哈希声明。
- 下一位 Agent 的第一个任务：等待负责人独立验收；**不得**自行开始 R00.2.5 / R01 / Phase 08，
  不得 commit/push/改写历史证据。需要负责人授权的事项见 addendum 第 10 节。

## 0. 2026-12-10 第二轮交接（R00.2-R1 第二次独立审核定向修复）

```text
R00_2_R1_SECOND_REVIEW      = NEEDS_FIX
R00_2_R1_SECOND_REPAIR      = COMPLETED（工程范围）
R00_2_STAGE_STATUS          = IN_PROGRESS_NOT_PASS
R00_2_R1_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5 / R01 / PHASE_08    = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING = UNVERIFIED
```

**下一位 Agent 的第一个具体任务：无。必须等待负责人独立验收。**
本轮工作是"现有 R00.2-R1 定向修复任务"，不是新阶段；不得自动进入 R00.2.5、R01 或 Phase 08。

### 0.1 本轮完成

六项缺陷全部在旧代码上复现并修复：

| 缺陷 | 生产代码 | 回归测试 |
| --- | --- | --- |
| A01 v2 sidecar 与 ledger/oplog/journal 历史一致性 | `workbench/src/state-store.mjs` | `tests/history-consistency.test.mjs`（7） |
| A02 v1 迁移 revision 冲突阻断 | `workbench/src/state-store.mjs` | `tests/legacy-revision-conflict.test.mjs`（6） |
| A03 损坏/空 ledger 不得初始化 revision 0 | `workbench/src/state-store.mjs` | `tests/corrupt-ledger-init.test.mjs`（6） |
| B01 journal 目标文档与 afterHash 一致性 | `workbench/src/journal.mjs` | `tests/journal-afterhash.test.mjs`（8） |
| C01 移除 rename 锁降级，改 fail-closed | `workbench/src/journal.mjs`、`src/command-schema.mjs` | `tests/lock-exclusive-create.test.mjs`（8） |
| C02 账本追加不再整读文件 | `workbench/src/durable-fs.mjs`、`src/journal.mjs` | `tests/ledger-large-append.test.mjs`（3） |

实测：`npm test` 210/210 PASS（172 既有 + 38 新增）、集成 2/2、FreeCut 80/80、
故障注入 10/10、24 进程锁竞争 5/5、媒体 22/22、安全扫描 0 finding、P1 登记 160 条一致。

### 0.2 本轮产生的文件范围

- 修改：`workbench/src/{state-store,journal,durable-fs,command-schema}.mjs`、
  `workbench/package.json`、`scripts/r00_2_r1/reaudit_p1_registry.mjs`、
  `docs/acceptance/phase-03-1-2-4-deferred-issues.json`、`docs/agent/{CURRENT_STATE,TASKS,HANDOFF,KNOWN_ISSUES}.md`。
- 新增：6 个 `workbench/tests/*.test.mjs`、`scripts/r00_2_r1/register_second_review_repairs.mjs`、
  `scripts/r00_2_r1/package_final_repair_review.ps1`、7 份
  `docs/coframe-v2/acceptance/R00.2-R1-final-*`、`docs/coframe-v2/acceptance/repair-artifacts/`。
- **未移动、未删除任何既有文件**；历史报告、历史日志、旧备份、FreeCut、真实 MP4 全部保持原位。

### 0.3 需负责人决定的事项

1. 独立复核本轮报告、状态、测试矩阵、Git 实况、风险登记与审核包。
2. 决定是否接受 **RISK-18**（junction 路径包含；建议下一轮改用 `fs.realpathSync` 包含性比较）——
   这是下一轮的**第一优先加固项**，需单独授权。
3. 决定 **RISK-24**：是否删除死文件 `workbench/src/state-store-r0024.mjs`。
4. 决定 **RISK-19**：是否为 A01 的单向门禁提供人工解除流程。
5. 决定 R00.2 授权范围结论（PASS / PASS_WITH_SCOPE / FAIL）。
6. 是否授权 R00.2.5；如需 R01 或 Phase 08 请单独书面授权。
7. 决定双路线（旧 Phase 08 ↔ R00/R01）正式映射。
8. 决定 v1 侧车历史 `legacy-record-unverifiable` 的处置方式。
9. 决定导出主线程回退的性能修复是否立项。
10. 决定测试是否允许继续改写 `.tools/r00.2/workspace`（RISK-03）。

### 0.4 禁止事项（下一轮开始前仍有效）

不得 commit / push / reset / clean / stash / checkout / rebase / add；
不得清理任务开始前已存在的 dirty / untracked 文件；
不得修改 FreeCut 上游；不得删除历史证据、旧备份、原始 MP4 或原始 sidecar/ledger/journal；
不得开发 CoDirector、素材理解、自主叙事等后续业务功能。

---

以下为上一轮（第一轮 R00.2-R1 定向修复）交接记录，保留原文不改。

交接时间：2026-12-10 13:10（Asia/Shanghai）

## 1. 当前阶段与任务

```text
R00.1_STATUS                 = PASS_WITH_APPROVED_SCOPE
R00.1_OWNER_MANUAL_ACCEPTANCE= COMPLETED_BY_OWNER
R00.2_AUTHORIZATION          = APPROVED
R00.2_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00.2.1 / R00.2.2 / R00.2.3 / R00.2.4 = DONE
R00.2-R1                     = DONE（工程范围，等待负责人人工验收）
R00_2_R1_REPAIR_STATUS       = PENDING_OWNER_ACCEPTANCE
R00.2.5_AUTHORIZATION        = NOT_GRANTED
R01_AUTHORIZATION            = NOT_GRANTED
PHASE_08_AUTHORIZATION       = NOT_GRANTED
```

- 当前任务：R00.2 授权范围 + R00.2-R1 定向审核修复的工程交付（已完成，等待人工验收）。
- 是否允许继续业务开发：**否**。R00.2.5 需负责人另行授权。
- 是否必须等待负责人：**是**。

## 2. 本次实际完成

### 2.1 R00.1 最终复核与收口

- 逐项完成 11 项复核，未发现阻断问题。
- 更正 R00.1-R1 记录中的一处错误分类：第二条控制台错误不是 VideoSample GC 警告，而是 `WORKER_REQUIRES_MAIN_THREAD:audio-context`（导出 worker 回退主线程）。
- 正式写入 `R00.1_STATUS=PASS_WITH_APPROVED_SCOPE`、`OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER`、`R00_2_AUTHORIZATION=APPROVED`、`R01_AUTHORIZATION=NOT_GRANTED`。
- 负责人人工结论作为负责人自述记录，明确标注**未经 Codex 独立验证**。

### 2.2 R00.2.1 源码级融合审计

- 审计 FreeCut `5ceeeb38`、MakeMyClip `a64efe20`、OpenCut Classic `cf5e79e9` 的真实源码。
- 结论：不做双编辑器合并；FreeCut 为唯一可写底座。
- 识别 4 个上游陷阱 + 1 个额外 linked 对错位风险。

### 2.3 R00.2.2 统一时间线契约

- 新增 ADR-014：FreeCut 唯一权威可写状态，CoFrameTimeline/v1 只读投影。
- 微秒 canonical + 有理数帧率，29.97/23.976 一小时零漂移。

### 2.4 R00.2.3 命令控制层

- `EditCommand/v1` + `EditResult/v1` + revision 侧车 + 幂等 + append-only oplog + verify-before-commit。

### 2.5 R00.2.4 六种真实工具

- `addClip` / `moveClip` / `splitClip` / `trimClip` / `removeClip` / `setVolume` 全部经真实 FreeCut 动作层执行。
- 产出两份真实 MP4，均通过 10 项检查。

## 3. 本次新增/修改文件

新增代码：

- `workbench/package.json`、`workbench/README.md`
- `workbench/src/{time,timeline-v1,command-schema,workspace,state-store,freecut-bridge,op-plans,executor}.mjs`
- `workbench/bin/coframe-edit.mjs`、`workbench/bin/README.txt`
- `workbench/tests/{time,timeline-v1,command-schema,state-store,integration-six-ops}.test.mjs`
- `scripts/r00_2/{run_demo_commands.mjs,ui_observation.mjs,validate_exports.ps1}`

新增文档：

- `docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md`
- `docs/coframe-v2/r002.1-fusion-matrix.md`
- `docs/coframe-v2/edit-command-protocol.md`
- `docs/coframe-v2/r002.4-originality-matrix.md`
- `docs/coframe-v2/acceptance/R00.1-final-review-and-acceptance.md`
- `docs/coframe-v2/acceptance/R00.2-test-results.md`
- `docs/coframe-v2/acceptance/R00.2-manual-checklist.md`
- `docs/coframe-v2/acceptance/R00.2-status.json`

修改文档：

- `docs/coframe-v2/acceptance/R00.1-R1-status.json`（状态 + 负责人验收 + 复核记录）
- `docs/acceptance/phase-03-1-2-4-deferred-issues.json`（新增 1 缺陷，`issue_count` 141→142，授权记录更新）
- `docs/agent/{CURRENT_STATE,TASKS,HANDOFF,KNOWN_ISSUES,TEST_ACCEPTANCE,ROADMAP,DECISIONS}.md`
- `docs/coframe-v2/{roadmap,product-requirements,upstream-registry}.md`

删除：无。

### 3.1 R00.2-R1 新增/修改（2026-12-10）

新增：

- `workbench/src/{edit-state-hash,idempotency,journal}.mjs`
- `workbench/tests/{helpers/workspace,idempotency,edit-state-hash,sidecar-recovery,journal,integration-r1,concurrency,fault-injection}.*`
- `scripts/r00_2_r1/{render_change_verification,export_render_path_probe}.mjs`
- `docs/coframe-v2/acceptance/R00.2-R1-{acceptance,idempotency-design,edit-state-hash-design,commit-recovery-architecture,p1-classification}.md`
- `docs/coframe-v2/acceptance/R00.2-R1-status.json`

修改：

- `workbench/src/{state-store,executor,command-schema,workspace}.mjs`
- `workbench/bin/coframe-edit.mjs`（新增 `recover` 子命令与 `--fault-at` / `--fault-mode` / `--lock-wait`）
- `workbench/tests/{state-store,integration-six-ops}.test.mjs`
- `.tools/r00.2/owner-review-package/REVIEW-INDEX.md`（仅修正 `videos/videos` 路径重复与行数；**两个 ZIP 未重建**，SHA256 不变）
- `docs/agent/{CURRENT_STATE,HANDOFF,TASKS}.md`

**未修改**：FreeCut 上游源码；后端、算法、Android、契约与历史阶段报告。

## 4. 未提交修改（必须保护）

```text
root HEAD    : 3666415631fa69bd3626950915fa22d86ab11859
FreeCut HEAD : 5ceeeb388eef5423640b7db157706274bf1b8165
root worktree: DIRTY（Phase 03–07.1 + 本批新增）
FreeCut      : DIRTY 23 项
```

不要只看 HEAD；大量成果在工作树。禁止 `reset --hard`、`clean -fd`、强制推送或覆盖未知修改。

## 5. 未执行测试（如实记录）

| 项 | 状态 |
| --- | --- |
| FreeCut 全量 5,107 项 | `NOT_RUN`（负责人明确要求不重跑） |
| 旧 CoFrame 全量 pytest / MySQL 集成 | `NOT_RUN`（本批未改这些模块） |
| 长视频 / 大规模素材性能 | `NOT_RUN`（无素材） |
| 真实 29.97 / 23.976 工程导出 | `NOT_RUN`（仅换算层有单测） |
| 多端并发写同一工程 | **命令进程之间已验证**（`concurrency.test.mjs` 5/5，真实子进程）；**浏览器 UI 与命令并发仍为"检测并拒绝"，非互斥** |
| 真实断电下的提交恢复 | `NOT_RUN`（故障注入为真实进程终止，非断电） |
| 成片主观质量与剪映对比 | `NOT_RUN`（待负责人） |

R00.2-R1 实测（2026-12-10）：workbench 119/119、FreeCut 定向回归 80/80、模型隔离 PASS、成片变化验证 22 项断言 PASS、导出 renderPath 实测 `main-thread`。证据在 `.tools/r00.2-r1/`。

## 6. 已知问题

- 新增 OPEN（P2）：`R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01` → R00.2-R1 已实测记录 `renderPath=main-thread` / `fallbackReason=WORKER_REQUIRES_MAIN_THREAD:audio-context`，**性能修复仍延期**。
- 存量 OPEN：`R001-FREECUT-VIDEOSAMPLE-GC-WARN-01`、`R001-FREECUT-FONT-FALLBACK-01`。
- Phase 07.1 视觉验收未完成。
- 双路线映射 `UNVERIFIED`。
- ~~侧车与 project.json 双写窗口无 reconcile~~ → **已由 R00.2-R1 解决**（预写事务日志 + `reconcile` + `recover`）。
- **浏览器编辑器不遵守项目锁**：不得宣称支持 AI 与人工同时修改同一工程。
- v1 侧车历史无内容指纹 → `legacy-record-unverifiable` fail closed，待负责人决定处置。
- 幂等账本无上限，本轮未实现清理策略。

## 7. 需要保护的证据

- `.tools/r00.2/{logs,evidence,artifacts,workspace}`：R00.2 全部证据与成片。
- `.tools/r00.2-r1/{logs,evidence,artifacts,ui,workspace}`：**R00.2-R1 全部证据**（三份真实 MP4、帧/音频对照、导出 renderPath 探针、截图、测试日志）。
- `.tools/r00.1-r1/`：R00.1-R1 成片、截图、owner-review-package。
- `.tools/freecut-upstream/`：未提交 FreeCut 修改。
- `docs/acceptance/phase-03-1-2-4-deferred-issues.json`：唯一机器缺陷登记。
- `docs/coframe-v2/acceptance/`：阶段状态与验收记录（含 R00.2-R1 五份文档与状态 JSON）。

## 8. 下一位 Agent 的第一个具体任务

**不要开始开发。** 先：

1. 读 `AGENTS.md` → `docs/agent/CURRENT_STATE.md` → 本文件 → `TASKS.md` → `DEVELOPMENT_RULES.md`。
2. 执行 `git status --short --branch` 与 `git rev-parse HEAD`（根仓库与 `.tools/freecut-upstream` 分别执行）。
3. 核对 `docs/coframe-v2/acceptance/R00.2-status.json` 与 `workbench/` 实际代码是否一致。
4. **核对 `docs/coframe-v2/acceptance/R00.2-R1-status.json` 的 15 项门禁与 `.tools/r00.2-r1/` 证据是否一致**；复跑 `cd workbench && npm test`（应为 119/119）。
5. 检查负责人是否已在 `R00.2-manual-checklist.md` 与 `R00.2-R1-acceptance.md` §11 给出结论。
6. 若负责人只给验收结论 → 更新 `R00.2-status.json`、`R00.2-R1-status.json` 与 `CURRENT_STATE.md`，不进入新阶段。
7. 若负责人书面授权 R00.2.5 → 先写授权记录，再拆分任务；建议首个子任务为 `addText` + `addTransition`（含转场与片段边界的原子性验证）。

文件范围（若获 R00.2.5 授权）：`workbench/src/op-plans.mjs`、`workbench/src/command-schema.mjs`、`workbench/tests/`、新增 `docs/coframe-v2/` 文档；不得改 FreeCut 上游语义。

**是否需要负责人授权**：当前**需要**。R00.2-R1 已停止，等待负责人验收；任何新阶段（R00.2.5 / R01 / Phase 08）均需单独书面授权。

## 9. 下一步验收要求

- 任何测试结论必须附真实命令、退出码、日志路径。
- 任何阶段 PASS 只能由负责人书面确认，Agent 不得代填。
- 新 Agent 必须核对文档与实际代码，不能只信本文件。
- 关键安全与一致性门禁不得用 Mock 测试标记为生产路径 PASS；本轮并发、故障注入、幂等均使用真实子进程与真实动作层。

## 10. R00.2-R1 定向审核修复交接（2026-12-10）

R1-FIX-01 至 R1-FIX-12 已按负责人任务书实施：

- legacy v1 历史逐字节备份、可验证 ledger 导入与不可重放 tombstone；
- revision 全历史来源恢复、`recoveryUnverified` 写入门禁和纯只读 `state`；
- journal before/after 指纹、人工保存冲突保护、partial append/torn-tail 修复；
- 原子完整锁载荷、stale guard、同机限制、apply/recover/migrate 统一锁；
- journal 路径/schema/symlink 安全、严格 v2 sidecar、原始 EditResult replay envelope；
- 24 进程竞争、7 个迁移中断边界、10 个真实故障点、100k 账本、22 项真实媒体断言；
- P1/P2 重新计算、许可证清单/CycloneDX SBOM、静态安全边界、新解压目录复现。

最终测试：`npm test 172/172`、`npm run test:integration 2/2`、FreeCut `80/80`、模型隔离 PASS、新解压包 `172/172` 且 0 skipped。

首个复现包解压运行曾在缺少真实工程 fixture 时跳过 41 项；补齐 fixture 后最终通过，失败/跳过日志保留。首个 ZIP 与第二版 ZIP 均存于 `.tools/r00.2-r1/repair-evidence/review-package/history/` 或生成过程记录中，最终 ZIP 以 `package-result.json` 为准。

下一位 Agent 第一任务：负责人书面给出结论前不得修改业务代码，只核对 `R00.2-R1-repair-status.json`、测试矩阵、审核包 manifest 和负责人结论。R00.2.5/R01/Phase 08 仍需单独授权。
