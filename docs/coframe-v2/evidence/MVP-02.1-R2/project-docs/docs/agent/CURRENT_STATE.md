# CoFrame 当前开发状态

最后更新：2026-12-13 19:55（Asia/Shanghai）— MVP-02.1-R2 缓存身份绑定与重复语义分析修复完成；等待独立审核

## 000R2. 2026-12-13 19:55 MVP-02.1-R2 缓存身份与重复分析修复（最新；D 仍阻塞）

```text
CURRENT_BRANCH                  = fix/mvp-02.1-provider-safety-r1
R2_START_COMMIT                 = 3ac6b9e102a41b4044c0a178d46e950097eee6f7
MVP_02_1_R2_IDENTITY            = DONE
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（393/393）/ MANUAL_PENDING
MVP_02_1_STATUS                 = IN_PROGRESS_NOT_PASS
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
EXTERNAL_MODEL_ENABLED          = FALSE（默认）
R00_2_5_STAGE_STATUS            = PASS_WITH_SCOPE
R2_1_R1_INDEPENDENT_REVIEW      = PASS_WITH_SCOPE
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 修复 A：`loadLatestUnderstanding()` 校验 document/manifest 的 `projectId/assetId/sourceHash`，并要求 manifest `relativePath` 精确等于 `<sourceHash>/analysis.json`；`resolveVerifiedKeyframe()` 使用可信请求身份解析关键帧；身份不一致返回 `STORE_IDENTITY_MISMATCH`，不读取其他项目素材。
- 修复 B：模型证据 ID 改为 `ev-model-<runToken>-<shotId>`，`runToken` 由本次 `requestId` 派生；合并前剔除旧 `model_observation`，未返回镜头清除旧语义并标记 `not_run`；本地镜头/关键帧/质量证据保留。
- 修复 C：A07 的 `fetchCount` 在真实 Mock Fetch 入口累加；恶意缓存拒绝时 Fetch=0，安全重分析只发送当前合法素材。
- 新增测试 11 项：A10–A15、B10–B14；原 382 项全部保留；`understanding-provider-safety.test.mjs` 现为 48 项。
- 正式全量：`cd workbench && npm test` → **393/393 PASS，0 fail，0 skip，exit 0，194064.3078 ms**；Node v24.22.2 / npm 11.19.1 / Windows NT 10.0.26300.0；日志 `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`。
- 基线 `66e29e4` 临时工作树 `check_docs.ps1` 为 18 条断链，当前 3 条，当前无新增；3 条均为 Phase 03 历史 ZIP 引用，记为历史文档债。
- 仍开放：D 真实模型未获授权/未运行；G 人工验收未开始；历史 R00.2.5 OPEN 风险与 `DATASET_BLOCKED` 不因本轮关闭。
- 下一步：负责人与 ChatGPT 独立审核 R2 diff、11 项新增测试、393/393 日志与审核包；审核前不得合并 `main`、不得进入 MVP-02.2。

## 000R1. 2026-12-13 16:48 MVP-02.1-R1 定向安全修复（最新；D 仍阻塞）

```text
CURRENT_BRANCH                  = fix/mvp-02.1-provider-safety-r1
BASE_COMMIT                     = 66e29e4dd56964b26b09c3a81b1b91ce4c0e386c
HEAD_PARENT_COMMIT              = 728a9eebaa8353677268e88e33a27088ab179250
DECLARED_BASELINE_PARENT        = a8e216af4b72fd8d282f6927dbd05cf3bc600cfa（任务书标签；实际为 HEAD~2）
MVP_02_1_R1_PROVIDER_SAFETY     = DONE
MVP_02_1_A_CAPABILITY_AUDIT     = DONE
MVP_02_1_B_CONTRACT_PROVIDER    = DONE
MVP_02_1_C_LOCAL_ANALYSIS       = DONE
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_1_E_PERSISTENCE          = DONE
MVP_02_1_F_WORKSPACE_UI         = DONE
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（382/382）/ MANUAL_PENDING
MVP_02_1_STATUS                 = IN_PROGRESS_NOT_PASS
MVP_02                           = AUTHORIZED（仅 02.1）
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
EXTERNAL_MODEL_ENABLED          = FALSE（默认）
R00_2_5_STAGE_STATUS            = PASS_WITH_SCOPE（负责人 2026-12-13 确认，仅已确认范围）
R2_1_R1_INDEPENDENT_REVIEW      = PASS_WITH_SCOPE
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- Git 事实核对：`66e29e4` 的直接父提交是 `728a9ee`；任务书所称“父提交 `a8e216`”在本仓库实际是 HEAD~2（`a8e216 -> 728a9ee -> 66e29e4`）。未 rebase、未 reset、未改写历史；本文按实际对象图记录，避免把“基线祖先”误写成“直接父提交”。
- 修复 A：缓存命中重新执行 `validateUnderstanding()`；新增 `resolveKeyframeFile()` 统一做词法包含 + realpath 包含 + 链接/Junction/普通文件/大小检查；Provider 读取前再次 realpath/lstat，打开后 `fstat` + 实际字节 SHA-256 + 大小上限复核，不信任文档 `bytes`/`sha256`（未使用 Windows 不可用的 `O_NOFOLLOW`）。
- 修复 B：单视频视觉请求必须同时授权 `keyframes` 与 `prompt`，授权对象规范化后传入 Provider 并再次校验；请求字段与授权字段不一致时拒绝。默认外发关闭不变。
- 修复 C：每个模型镜头结果必须显式包含 `shotId/description/scene/objects/actions/camera/creative/confidence`；`description` 可显式 null，`scene/camera` 可显式 unknown，`objects/actions` 必须数组，非法枚举/缺字段/静默补齐拒绝。
- 修复 D：关键帧选择改为首/中/尾分桶的确定性覆盖，Prompt 只含实际发送镜头；验证器只接受实际发送过视觉证据的 shotId，未发送镜头保持 `not_run` 并标记 partial。
- 修复 E：外发审计状态拆为 `NOT_STARTED/PREPARED/REQUEST_DISPATCHED/RESPONSE_RECEIVED/FAILED_BEFORE_DISPATCH/OUTCOME_UNKNOWN`；读取失败/授权失败不记已外发，超时记 OUTCOME_UNKNOWN，成功响应才记 RESPONSE_RECEIVED。
- 新增测试 37 项：A01–A09、B01–B09、C01–C09、D01–D05、E01–E05；原 345 项全部保留。
- 正式全量：`cd workbench && npm test` → **382/382 PASS，0 fail，0 skip，exit 0，192778.0194 ms**；Node v24.22.2 / npm 11.19.1 / Windows NT 10.0.26300.0；日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- 仍开放：D 真实模型未获授权/未运行；G 人工验收未开始；A03 在受限沙箱下因禁止创建符号链接而 skip，正式全量在授权环境真实创建并通过；历史 R00.2.5 OPEN 风险与 `DATASET_BLOCKED` 不因本轮关闭。
- 下一步：负责人与 ChatGPT 独立审核 R1 diff、37 项定向测试、382/382 日志与审核包；审核前不得合并 `main`、不得进入 MVP-02.2。

## 000MVP. 2026-12-13 15:10 MVP-02.1 真实多模态接入（工程 A/B/C/E/F 完成，D 阻塞）

```text
CURRENT_BRANCH                  = feature/mvp-02.1-multimodal-understanding
BASE_COMMIT                     = a8e216af4b72fd8d282f6927dbd05cf3bc600cfa
MVP_02_1_A_CAPABILITY_AUDIT     = DONE
MVP_02_1_B_CONTRACT_PROVIDER    = DONE
MVP_02_1_C_LOCAL_ANALYSIS       = DONE（本地闭环，合成 MP4 实测）
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_1_E_PERSISTENCE          = DONE
MVP_02_1_F_WORKSPACE_UI         = DONE（最小只读展示；未改时间线）
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（345/345）；MANUAL_PENDING
MVP_02_1_STATUS                 = IN_PROGRESS_NOT_PASS
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
EXTERNAL_MODEL_ENABLED          = FALSE（默认；真实拒绝已记录）
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 负责人 2026-12-13 任务书正式授权 MVP-02.1，但明确 `MVP_02_2_AND_LATER=NOT_GRANTED`；本轮只做单视频理解，未做自动成片、自然语言批量剪辑、多人协同或 Android。
- 新增 `workbench/src/understanding/{contracts,errors,ffmpeg,media-analyzer,provider,service,store,server,cli}.mjs`、`workbench/bin/coframe-understanding.mjs` 与 5 个 `workbench/tests/understanding-*.test.mjs`；复用 `workbench/src/{durable-fs,workspace}.mjs`，未修改 FreeCut 上游、`CoFrameTimeline/v1`、`EditCommand/v1`、`batchEdit` 语义或 `edit-state.json`。
- 契约 `CoFrameClipUnderstanding/v1` 落盘到 `projects/<projectId>/coframe/understanding/<assetId>/<sourceHash>/`；`latest.json` 指向当前哈希，源文件哈希变化后旧结果不再被视为最新；分析失败保留本地结果和 job 状态。
- 本地分析真实运行：FFprobe + FFmpeg 镜头检测/关键帧/质量指标，单视频输出 1 个镜头、3.000 s、320x180、24 fps、aac；默认 `semanticStatus=not_run`、`confidence=0`，没有伪造语义。
- Provider 为可替换 OpenAI-compatible 适配器；默认关闭，要求 `COFRAME_EXTERNAL_MODEL_ENABLED=true`、专用环境变量 Key、显式 `--external --consent-purpose`；未授权运行时真实返回 `EXTERNAL_MODEL_DISABLED`，且不删除本地结果。没有项目级签名 consent 文件，这是本轮明确边界。
- 工作台 `coframe-understanding serve` 在 FreeCut 右侧增加只读素材面板，展示媒体信息、镜头、关键帧、质量/音频、证据；保留 FreeCut 原布局与手动剪辑，不自动改时间线，不做时间线定位联动。
- 测试：新增 33 项全部通过；完整套件 **345/345 PASS，0 fail/skip，exit 0，315273.5309 ms**（日志 `.tools/mvp-02.1/logs/full-suite-final.log`）。真实 Chrome 用例需脱离 DSH 沙箱运行，提权仅用于测试。
- 阻塞：没有负责人批准的模型供应商、模型 ID、端点、专用 Key 和授权外发素材；仓库内 LFM2.5-VL-450M-ONNX 仍为 `POLICY_REVIEW_REQUIRED`。真实模型测试 `NOT_RUN`，不得伪造。
- 证据：`docs/coframe-v2/mvp-02.1/MVP-02.1-{EXISTING-CAPABILITIES-AUDIT,TECHNICAL-DESIGN,MODEL-PROVIDER-ASSESSMENT,TEST-EVIDENCE}.md`、`.tools/mvp-02.1/`。
- 下一步：负责人选择模型/供应商并授权素材与数据范围；之后才能进入 D 的真实调用。阶段不宣布 PASS，不合并 `main`。

## 000. 2026-12-13 11:55 R00.2.5-T02-R2.1-R1 定向安全补丁（历史快照，已被 MVP-02.1 段取代；阶段仍不 PASS）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2.1-r1-path-guard
BASE_COMMIT                     = 66b9213a76e7350fa54e1725cb196af0854f9945（R2.1 最终 HEAD）
R00_2_5_T02_REVISION            = R00.2.5-T02-R2.1-R1
R00_2_5_T02_R2_1_COFRAME_DIR    = DONE（coframe 自身 + 祖先链真实目录检查；缺失时仍可记录 missing）
R00_2_5_T02_R2_1_OWNER_KEY_LINK = DONE（lstat 判定最终组件；dangling 链接 fail-closed）
R00_2_5_T02_TESTS               = PASS（312/312，0 skip，exit 0，138031.561 ms；新增 14）
R2_1_INDEPENDENT_REVIEW         = BLOCKED_PENDING_R1_FIX（原结论保留；待 R1 审核包复核后更新）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 问题 A：`buildRecoveryPlan()` 原先不检查 `projects/<id>/coframe/` 自身；coframe 为 Junction/目录符号链接时计划把所有子文件记为 missing，恢复写入仍可能跟随父目录。R1 新增 `assertPlanDirectoryPath()`/`assertPlanAncestorChain()`，逐级校验 root→父目录：符号链接、Junction/reparse、非目录、realpath 与词法不一致一律 `RECOVERY_PLAN_UNSAFE`；`readPlanFile()`/`listPlanDirectory()` 也先校验祖先链。coframe 缺失且最近存在祖先安全时仍合法记录 missing。
- 问题 B：`writeOwnerKey()` 用 `existsSync()` 判断最终文件链接，dangling symlink 被判为“不存在”后可能被 `writeFileSync()` 跟随写入仓库。R1 改为始终 `lstat`：最终组件只要 lstat 为链接（无论目标是否存在）即拒绝；`loadOwnerKey()` 使用同一规则；`writeOwnerKey()` 在 mkdir 前后各检查一次，不存在时以 `wx` 独占创建。
- 测试：新增 A13–A18（6 项）与 C08–C15（8 项）共 14 项；原 298 项全部保留；正式 `cd workbench && npm test` 312/312，0 skip，exit 0，138031.561 ms。
- 文档：修正 R2.1 审核包 `BEFORE-AFTER.md` 的排序算法（UTF-16 code unit）、审计错误码（`RECOVERY_AUDIT_FAILED`）、审计不完整返回结构、B/C 测试计数与 TOCTOU 表述；R2.1 原始审核记录保留。
- 证据：`docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-R1-report.md`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/`、`.tools/CoFrame-T02-R2.1-R1-review-package.zip`。
- 仍开放：`LOCAL_TRUSTED_OPERATOR_ONLY`、`T02-R2-KEYLOSS-01`、`T02-R2-CRASH-DURING-RECOVER-01`、`T02-R2.1-TOCTOU-01`、`HEBTU-Campus-V1=DATASET_BLOCKED`、浏览器人工编辑不持项目锁。
- 下一步：负责人与 ChatGPT 独立复核 R1；复核前不得开始 MVP-02、不得合并 `main`、不得进入 R00.2.6。**阶段不宣布 PASS。**

## 000R2.1. 2026-12-13 10:45 R00.2.5-T02-R2.1 安全修复（历史快照，已被 R1 段取代）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2.1-plan-binding-audit
BASE_COMMIT                     = b76574d532e312dbc746ba5b055d00b2f408032e（远程 R2 分支实测一致）
ENGINEERING_COMMIT              = ad0ff32dac80c98eca887aa1d5a7586ea01c6530
R00_2_5_T02_REVISION            = R00.2.5-T02-R2.1
R00_2_5_T02_R2_1_PLAN_BINDING   = DONE（coframe.recovery-plan/v2）
R00_2_5_T02_R2_1_AUDIT          = DONE（started/succeeded 失败关闭）
R00_2_5_T02_R2_1_OWNER_KEY_PATH = DONE（realpath + 祖先检查 + 链接拒绝）
R00_2_5_T02_TESTS               = PASS（298/298，0 skip，exit 0，137572.5447 ms；新增 27）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 恢复计划：`coframe.recovery-plan/v2` 覆盖 project/edit-state/oplog/idempotency、journal 目录与每个 journal 文件、`legacy-migration-pending.json`、`legacy-migration-report.json`、`legacy-backups/` 目录与每个备份文件；记录存在性/类型/大小/SHA-256，确定性排序。`recovery-nonces.jsonl` 与 `recovery-audit.jsonl` 明确排除并单独严格处理。
- 审计：顺序为 lock → plan → grant → nonce → started → 恢复写 → succeeded。started 失败抛 `RECOVERY_AUDIT_FAILED`，nonce 已消费且不执行 `reconcileLocked`/`loadEditState`；恢复成功但 succeeded 失败返回 `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`，控制台退出码 3。
- 路径：Owner Key 与 workspace 使用 realpath；最终文件、父目录 Junction/符号链接、非普通文件均拒绝；Windows 小写比较。
- 测试：新增 A01–A12、B01–B09、C01–C07 共 27 项；原 271 项全部保留；正式 `cd workbench && npm test` 298/298；直接命令复核 298/298；文档检查 PASS（296 篇）。
- 证据：`docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-report.md`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1/logs/`、`.tools/CoFrame-T02-R2.1-review-package.zip`。
- 仍开放：`LOCAL_TRUSTED_OPERATOR_ONLY`、`T02-R2-KEYLOSS-01`、`T02-R2-CRASH-DURING-RECOVER-01`、`HEBTU-Campus-V1=DATASET_BLOCKED`、浏览器人工编辑不持项目锁。
- 下一步：负责人与 ChatGPT 独立复核 R2.1；复核前不得开始 MVP-02、不得合并 `main`、不得进入 R00.2.6。**阶段不宣布 PASS。**

## 000H. 2026-12-12 18:35 R00.2.5-T02-R2 恢复权限修复（历史快照，已被 R2.1 段取代）

```text
CURRENT_BRANCH                  = fix/r00.2.5-t02-r2-recovery-auth（基线 8786e2f）
R00_2_5_T02_REVISION            = R00.2.5-T02-R2
R00_2_5_T02_ENGINEERING         = DONE
R00_2_5_T01_OWNER_ACCEPTANCE    = PASS_WITH_NOTES（负责人 2026-12-12 亲自观看 4 份视频）
R00_2_5_T02_R1_OWNER_ACCEPTANCE = PASS_WITH_NOTES（负责人 2026-12-12 亲自观看 5 份视频 + 实际操作工作台）
R00_2_5_T02_RECOVERY_AUTH       = DONE（owner HMAC + plan 绑定 + 单次 nonce + 追加审计；AI 入口 fail-closed）
R00_2_5_T02_DATASET             = DATASET_BLOCKED（720p 仅限本地功能验收，不因人工验收升级）
R00_2_5_T02_ACCEPTANCE_RENDERS  = PASS_WITH_NOTES（5 份 720p 功能验收，非高清演示件）
R00_2_5_T02_TESTS               = PASS（271/271，0 skip，exit 0，57921.3843 ms）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 负责人人工验收（2026-12-12）已正式归档：T01 4 份视频 + T02-R1 5 份视频 + 真实工作台 10 步操作，结论均为
  `PASS_WITH_NOTES`；记录见 `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md` §11 与
  `R00.2.5-T02-acceptance.md` §5，机器状态见 `R00.2.5-T02-status.json -> owner_manual_acceptance_2026_12_12`。
  负责人明确：原始素材画质不理想 / 多为 720p 且部分带抖音水印，**不构成高清成片或专业剪辑质量验收**，不升级为 `PASS`。
- R2 恢复权限修复：`workbench/bin/coframe-edit.mjs` 删除固定字符串 `RESTORE-VERIFIED-HISTORY`，AI CLI 的 `recover`/`migrate`
  在拿锁前直接拒绝（`RECOVERY_REQUIRES_OWNER` / `MIGRATION_NOT_SUPPORTED`，退出码 2，不映射）；
  恢复写操作只经 `workbench/bin/coframe-owner-console.mjs recover`，授权为 `coframe.recovery-grant/v1`
  （HMAC-SHA256，绑定 action/operator/keyId/workspace/projectId/recoveryPlanDigest/issuedAt/expiresAt/nonce/signature），
  锁内重算真实计划摘要、nonce 一次性、默认 300 s 有效期；`executor.recover` 写
  `coframe/recovery-audit.jsonl`（started/succeeded/rejected/failed，含恢复前后状态）。诊断 CLI 保持只读，不再输出可复制的授权串。
- Windows 权限边界：实测 `Everyone | FullControl` 存在于用户目录/桌面/仓库，且仓库有 `CodexSandboxUsers | Modify`；
  `chmod 0600` 仅 best-effort，因此记录为 `LOCAL_TRUSTED_OPERATOR_ONLY`，不宣称 OS 级隔离、不宣称 Codex 进程读不到 key。
  证据 `.tools/r00.2.5-t02-r2/windows-acl.txt`，说明 `docs/coframe-v2/security/windows-owner-key-acl.md`。本机当前无 owner key 文件。
- 测试：`node --test --test-reporter=tap workbench/tests/*.test.mjs` → **271/271 PASS，0 fail、0 skip，exit 0，57921.3843 ms**，
  日志 `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`。R1 的 259/259 日志保留未改。
  新增 11 项 `recovery-authorization.test.mjs` + 1 项 batch-edit 授权测试；`real-process-crash.test.mjs` 仍用真实子进程
  （退出码 137 证据保留），恢复步骤改为通过 owner 控制台子进程执行。
  真实重跑史：18:20 266/271（3 个 CLI 拒绝用例仅因 DSH 沙箱禁止 spawn/piped stdio 报 EPERM；另 2 个断言按“拒绝也要审计”和
  “计划摘要先于 nonce 校验”修正，均未弱化），18:27 沙箱外同代码 271/271。
- 文档同步：`AGENTS.md`、`PROJECT_STATUS`、`AGENT_HANDOVER`、`CURRENT_STATE`、`HANDOFF`、`TASKS`、`FEATURE_MATRIX`、`ROADMAP`、
  `NEXT_TASK`、`TEST_ACCEPTANCE`、`KNOWN_ISSUES`、`CHANGELOG`、`PROJECT_PROGRESS_REPORT` 与验收文件；
  T02 验收文档中未验证的 `workspace/OpenCutProjects/` 路径已按真实目录修正为 `workspace/projects/`。
- Git：所有改动只在 `fix/r00.2.5-t02-r2-recovery-auth`；提交/推送后由状态 JSON 的 `git` 段与 `GIT-STATE.md` 记录真实 SHA。
  未改 `main`、未强推、未改写历史。
- 仍开放：同账户 ACL 隔离缺失（`LOCAL_TRUSTED_OPERATOR_ONLY`）、owner key 丢失即无法再签发恢复授权、
  `removeTransition`/`removeTrack` 缺失、`moveClip` 不校验重叠、浏览器人工编辑不持项目锁、导出 worker 路径未验证、720p 画布限制。
- 下一步：负责人与 ChatGPT 独立复核 R2 diff、测试与审核包；复核通过后才讨论 R00.2.5 收口，MVP-02 仍需另行书面授权。
  **阶段不宣布 PASS。**

## 000. 2026-12-11 22:20 R00.2.5-T02-R1 工程完成（历史快照，已被 R2 段取代）

```text
CURRENT_BRANCH                  = feat/r00.2.5-t02（HEAD 4d7225b，已推送 origin）
R00_2_5_T02_REVISION            = R00.2.5-T02-R1
R00_2_5_T02_ENGINEERING         = DONE
R00_2_5_T02_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET             = DATASET_BLOCKED（5 份真实原件，0 段达 1080p，0 段正式入库）
R00_2_5_T02_ACCEPTANCE_RENDERS  = PENDING_MANUAL（5 份 720p 本地功能验收成片）
R00_2_5_T02_TESTS               = PASS（259/259，0 skip，exit 0，56190.942 ms）
R00_2_5_T01_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE（仓库内仍无负责人书面确认）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION            = NOT_GRANTED
```

- 信任的人为权威（R1 新增）：`workbench/src/principal.mjs` 定义 `ai` / `owner` 两个可信通道，默认 `ai`、最小权限、失败关闭；
  owner 授权为 `coframe.owner-grant/v1` 的 HMAC-SHA256 签名（含 nonce、120 s TTL，绑定 commandId/projectId/内容摘要），
  私钥由 `workbench/bin/coframe-owner-console.mjs` 管理，0600、放在仓库之外，AI 入口永远拿不到；
  `workbench/src/executor.mjs:248` 在指纹与加锁之前调用 `authorizeCommand`：命令自称 `source.kind=human` 而通道为 AI 时返回
  `SOURCE_NOT_AUTHORIZED`，AI 行使 `lockItems`/`unlockItems` 或 `force` 分别返回 `LOCK_REQUIRES_HUMAN` /
  `LOCK_OVERRIDE_REQUIRES_HUMAN`。`workbench/src/command-schema.mjs` 只保留来源字段并新增授权错误码，判定权在宿主 principal，
  不从命令信封读取身份。owner 签名操作写入 `projects/<id>/coframe/owner-authorizations.jsonl`（含 principal/channel/keyId/commandId）。
  信任假设：本机持有 0600 私钥的 owner 控制台即操作者；未来 HTTP API 必须在服务端绑定角色，不得信任请求体。
- 已解决缺陷（按缺陷记录，不作为成果）：信任边界接入初期，锁命令在命令规范化/计划转换中丢失授权材料，真实 owner 锁定被误判为
  无授权而失败（`LOCK_REQUIRES_HUMAN` / `OWNER_GRANT_REQUIRED`）；修复为显式保留 `ownerGrant` 并统一由 `authorizeCommand` 判定。
  `workbench/tests/trusted-authority.test.mjs` 8 项回归覆盖伪造 human 解锁/force/建锁、伪造 principal、真实 owner 加锁解锁、
  覆盖审计、普通 AI 编辑可执行、AI 批次触碰锁定项整批拒绝。
- 真实进程崩溃恢复：`workbench/tests/real-process-crash.test.mjs` 让真实子进程以 `--fault-at after-journal --fault-mode exit`
  退出码 137 死亡，再由全新进程 `coframe-recover.mjs` 恢复；断言不留下半批、幂等重放只执行一次、新进程可读 LockSet、
  重启后锁定仍生效。R00.2-R1 的 journal 故障注入口径继续复用。
- 批量回滚证据：第三条命令失败时 `project.json` 字节相等、`edit-state.json` 业务状态相等（允许并记录失败审计 journal）、
  LockSet 为空、revision 不变、无新增 applied 命令、无半截时间线/重复字幕/片段/过渡；不删除合法 journal 伪造“零残留”；
  同批幂等重放与 `batchId` 被另一 `commandId` 复用均有覆盖。
- 测试：`node --test --test-reporter=tap workbench/tests/*.test.mjs` → **259 tests / 259 pass / 0 fail / 0 skipped，exit 0，56190.942 ms**，
  日志 `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`。真实重跑史：22:00 258/259（integration-six-ops 从 AI 执行器
  错称 `source.kind=human`，改测试为 `ai`）；22:09 218 pass/41 skip（authoritative-hash fixture 缺失，由集成测试重新生成）；
  22:11 258/259（lock-race “two reclaimers”双双 ACQUIRED，根因是竞争者脚本用 `''` 拼接行导致新增 `//` 注释吞掉程序，
  以换行拼接 + 就绪屏障修复，未削弱断言）。lock-race 间歇性风险仍保持 OPEN。
- 素材库 HEBTU-Campus-V1：收到 5 份负责人真实原件，合计 389.26 s，全部低于 1920×1080（4 份 1280×720、1 份 960×544），
  其中 3 份带第三方抖音水印；8 份要求中 **0 份达标入库**，状态 `DATASET_BLOCKED`。需负责人决定：接受 720p 作为有记录的
  功能验收例外，或补充 ≥8 段干净的 1080p 校园素材。长期策略：HEBTU-Campus-V1 为校园场景标准验收集，同时保留旅行、聚会、
  日常生活场景，避免算法只适配校园。
- 验收成片：5 份 MP4 已输出到 `media_data/acceptance/HEBTU-Campus-V1/renders`（时长 14.912/14.912/14.912/20.672/14.912 s，
  均 1280×720 h264 yuvj420p 30fps + aac；SHA-256 见状态 JSON）。全部经真实工作台导出 UI 产出；导出 worker 回退到主线程渲染
  （`renderWorkerFallbackObserved`）；heb04 含真实 UI 键盘删除的人工编辑（12→10 片段）并在刷新后保持。因源素材仅 720p，
  5 份均只能作本地功能验收，不能替代 1080p 验收。
- T01 口径：交接材料曾声称 `R00_2_5_T01_OWNER_ACCEPTANCE=PASS_WITH_NOTES`，但仓库内没有任何负责人书面确认，权威文件仍是
  `PENDING_OWNER_ACCEPTANCE`；本轮保持 PENDING 并记录该不一致，需负责人观看新增 720p 对照成片后确认。
- 仍开放的边界：命令层无 `removeTransition`/`removeTrack`；`moveClip` 不校验重叠；浏览器人工编辑不持项目锁（当前靠人工串行，
  互斥是 MVP-05 硬前置）；无锁定 UI；worker 导出路径未验证；720p 画布限制。
- 下一步：负责人查看 5 份成片、就素材例外作出决定并审阅 T02 证据；之后才讨论 MVP-02（一个真实多模态模型、复用素材理解算法、
  最小工作台/后端 API、意图解析、结构化剪辑计划、`batchEdit` 产出真实可编辑工程，再做质量迭代）。**MVP-02 尚未授权，阶段不宣布 PASS。**

## 000. 2026-12-11 20:55 R00.2.5-T02 工程完成（历史，已被 R1 段取代）

```text
CURRENT_BRANCH                 = feat/r00.2.5-t02（基线 4a3f2924f23bb4f94dc35422cc9735ef6f03960d）
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED（HEBTU-Campus-V1 已入库 0 段）
R00_2_5_T02_ACCEPTANCE_RENDERS = BLOCKED（无合法高清校园素材）
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（未变）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
```

- batchEdit：单批 ≤200 条、禁止嵌套、禁止夹带锁命令、`@opId.clipIds.N` 跨操作引用、同一事务一次 preflight、
  全部成功才提交、失败整批回滚且 revision 与 `project.json` 字节不变、journal 保留失败记录、
  提交前复核 revision + 权威 hash（`CONCURRENT_MODIFICATION`）。
- LockSet：`lockItems`/`unlockItems`（item / range），冲突 `LOCKED_RANGE_CONFLICT`，批次命中锁定整批拒绝，
  持久化于 `edit-state.json` 的 `locks`，AI 建锁/覆盖被拒（`LOCK_REQUIRES_HUMAN` / `LOCK_OVERRIDE_REQUIRES_HUMAN`）。
  锁定 UI 未实现（按任务书留到 MVP-05）。
- 新增 `tools/media-quality-check.mjs`（ffprobe + 全片解码 + blackdetect/freezedetect/blurdetect + SHA-256 + 关键帧），
  素材库登记 `media_data/acceptance/HEBTU-Campus-V1/{manifest.json,quality-report.json,README.md}`，
  权威记录 `docs/acceptance/HEBTU-Campus-V1.md`。
- 测试：`node --test` 34 文件 **249/249 PASS**，退出码 0，日志 `.tools/r00.2.5-t02/full-test.log`（新增 13 个测试）。
- Git：`feat/r00.2.5-t02` 已提交并推送（`3261093`、`9249dfe`、`f09343e`、`94d25e0` + 收尾文档提交），本地与 `origin/feat/r00.2.5-t02` 一致、工作树干净；未强推、未改写历史、未进入 MVP-02/R01/Phase 08。
- 阻塞：本机无外网（HTTP 代理 `127.0.0.1:7688` 拒绝连接），5 条候选素材均 `UNKNOWN` 授权且未下载，
  因此 E-01..E-05 高清验收成片未生成，也不允许用旧低清素材顶替。

## 000. 2026-12-11 19:50 V0.1-PRE-01 产品化文档冻结（历史）

**本次不是功能开发**：只新增/更新文档、README、开源致谢与 T01 验收材料；
未修改任何业务源码、FreeCut 上游、数据库或既有验收判定。

- 新增产品文档：
  - `docs/V0.1_PRODUCT_SPEC.md`（用户群/场景/九步流程/F-01..F-16/锁定语义/延期表/AI 能力/保存/导出/AC-01..AC-10）
  - `docs/V0.1_AI_EDITING_ENGINE.md`（L0–L9 分层、混合架构三硬规则、10 个新契约、MVP-01..06 实施顺序）
  - `docs/V0.1_EVALUATION_PLAN.md`（12 套测试集、D1–D11 维度、盲评与修改成功率门槛）
  - `docs/V0.1_ALGORITHM_REUSE.md`（13 个模块的路径/输入输出/入口/测试/复用判断）
  - `docs/OPEN_SOURCE_ADOPTION.md`、根 `THIRD_PARTY_NOTICES.md`（A 已采用 / B 已用依赖 / C 候选 / D 仅参考四分类）
  - `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`（4 份 MP4 绝对路径、哈希核对、V-01..V-08 判定表）
- 重写：`README.md`（13 节，含真实状态与“闭环未打通”声明）、`docs/ROADMAP.md`（MVP-00..06 → V0.1 → V0.2 → V1.0，
  每阶段含输入/输出/测试/验收）。
- 更新：`docs/PROJECT_STATUS.md`、`docs/FEATURE_MATRIX.md`（新增 §F AI 引擎能力表）、
  `docs/NEXT_TASK.md`（T02 纳入锁定校验 + Codex 提示词）、`docs/AGENT_HANDOVER.md`、本文件、`TASKS.md`、`HANDOFF.md`、`CHANGELOG.md`。
- 关键事实（未改变）：
  - **T01 仍是唯一门禁**：`R00_2_5_T01_OWNER_ACCEPTANCE=PENDING_OWNER_ACCEPTANCE`，本次**未**改验收结论。
  - T02 `batchEdit`、R00.2.5 其余子任务、R01、Phase 08 **均未授权**。
  - 端到端 AI 剪辑闭环**仍不存在**（算法层 L3/L6 有实现，其余为设计或未接入）。
- 4 份 MP4 已核实仍存在且与证据索引哈希一致（`.tools/r00.2.5-t01/renders/`），
  已生成 5 张预览图（`docs/coframe-v2/acceptance/evidence-t01-preview/`）作为查看辅助。
- 开源核验：FFmpeg 为本机 GPLv3 构建（`--enable-gpl --enable-version3`）；FreeCut MIT（未复制入库）；
  mediabunny MPL-2.0；PySceneDetect 仅评测基线。**未新增任何依赖**。
- GitHub：`gh` 已安装但**未登录**，About/Topics 无法由 CLI 更新；待办已写入 `docs/OPEN_SOURCE_ADOPTION.md` 与最终报告。
- 本次未运行新的自动化测试（无代码改动）；引用历史测试记录时均标注为历史。

## 000. 2026-12-11 19:20 工程整理、文档体系同步与安全清理

**本次任务不是新功能开发**，未改动任何业务逻辑、FreeCut 上游、迁移或既有验收判定。

- 新增文档体系：`docs/PROJECT_OVERVIEW.md`、`docs/PROJECT_STATUS.md`、`docs/FEATURE_MATRIX.md`、
  `docs/ROADMAP.md`、`docs/NEXT_TASK.md`、`docs/AGENT_HANDOVER.md`、`docs/DEVELOPMENT_GUIDELINES.md`、
  `docs/ARCHITECTURE.md`、`docs/PROJECT_PROGRESS_REPORT.md`、`docs/maintenance/CLEANUP_REPORT.md`、
  `docs/maintenance/ENGINEERING_SYNC_20261211.md`、根目录 `CHANGELOG.md`。
- `AGENTS.md`：状态块更新至 2026-12-11，新增 §2.1 当前开发策略、§2.2 文档映射、§9.1 多 Agent 长期协作要求。
- 事实更正：`README.md` 过期阶段摘要；本文件旧代码块中的 `R00.2.5_AUTHORIZATION=NOT_GRANTED`；
  `KNOWN_ISSUES.md` 中 T01 `IN_PROGRESS`；`TEST_ACCEPTANCE.md` 阶段状态表；
  `removeTransition` 的“上游无此能力”误判（更正为“上游已有处理器、命令层缺 planner”，涉及
  `t01-edit-command-contract.md`、`KNOWN_ISSUES.md`、`10-risk-register.md`、本文件、`TASKS.md`、`HANDOFF.md`；
  证据见 `docs/maintenance/ENGINEERING_SYNC_20261211.md` §6）。
- 安全清理：删除 `.mypy_cache/`、`.ruff_cache/`、`.tools/__pycache__/`（310 文件、33.83 MB）；
  未删除任何源码/证据/素材/数据库；`.gitignore` 新增 `/*.zip`、`node_modules/`、`.pnpm-store/`、`*.tsbuildinfo`、`.eslintcache`。
- 验证：`node --version` = `v24.22.2`；`node workbench/bin/coframe-edit.mjs --help` exit 0；
  `tests/time.test.mjs` 10/10 PASS；全量套件本机 `BLOCKED`（沙箱 `spawn EPERM` + 共享 fixture 被前序测试清空）。
  详见 `docs/maintenance/ENGINEERING_SYNC_20261211.md`。**不宣称阶段 PASS，不进入 T02。**
- Git：`80197e5`（文档同步与清理）、`39eb26e`（R00.2-R1/T01 工程成果）已提交并推送
  `origin/main`（`3666415..39eb26e`）；报告提交见 `git log -1`。未使用强推、未改写历史、未合并到其他分支。
- 研发进度交接报告：`docs/PROJECT_PROGRESS_REPORT.md`（面向负责人与 ChatGPT，14 节）。

## 000. 2026-12-11 18:50 R00.2.5-T01 工程完成（待负责人验收）

```text
R00_2_STAGE_STATUS             = PASS_WITH_SCOPE（仅 R00.2.1–R00.2.4 与 R00.2-R1，非阶段全量）
R00_2_R1_OWNER_ACCEPTANCE      = PASS_WITH_SCOPE
R00_2_5_AUTHORIZATION          = APPROVED（仅 T01）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_T01_ENGINEERING_STATUS = DONE
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R01_AUTHORIZATION              = NOT_GRANTED
PHASE_08_AUTHORIZATION         = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING  = UNVERIFIED
```

- `addText` 与 `addTransition` 已通过真实 FreeCut headless 动作层执行，不是 mock：文本 rev 9→10（自动新建 overlay 轨），过渡 rev 10→11（crossfade 10 帧 @剪切点 45，startFrame 40），继续拖动 rev 11→12。
- 产出 4 份真实 MP4（基线 / 仅文本 / 仅过渡 / 文本+过渡+拖动），全部 1920×1080、30fps、170 帧；`ffprobe` 4/4 一致，帧级 PSNR 证明效果真实可见且不是重复导出。
- 测试：单元+契约 18/18 PASS，真实集成 1/1 PASS，全量 workbench **236/236 PASS**（T01 前 225）。
- 交付文档：`docs/coframe-v2/t01-edit-command-contract.md`、`docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`、`R00.2.5-T01-status.json`、`R00.2.5-T01-evidence-index.json`。
- 已知边界：**命令层无 `removeTransition` planner**（上游 `applyRemoveTransition` 已存在，2026-12-11 更正）故返回 `UNSUPPORTED_OPERATION`、过渡撤销只能 UI `Ctrl+Z`；命令层无 `removeTrack`（撤销 addText 后空 overlay 轨残留）、文本不参与画面过渡、关键字撤销不持久化。
- 本任务**不宣布 PASS**：负责人看完 4 份 MP4 并把验收记录填为 PASS 之前，保持 `PENDING_OWNER_ACCEPTANCE`；不得启动 R00.2.5 其余子任务、R01 或 Phase 08。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；有证据支持的验收项予以认可，缺少完整记录的人工验收项列为负责人批准延期，不伪造 PASS。
- 收口签署文档：`docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md`（延期项 P-1..P-6，风险台账 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN）。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：仅覆盖 R00.2 已授权范围，不含 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- R00.2.5-T01（addText + addTransition）已授权；截至 18:50 工程状态 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`（见顶部最新段）；R00.2.5 阶段状态 `IN_PROGRESS_NOT_PASS`。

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

## 000. 2026-12-11 17:50 R00.2-R1 负责人验收记录核对（最新）

```text
R00_2_STAGE_STATUS           = IN_PROGRESS_NOT_PASS（未改变）
R00_2_R1_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE（未改变）
R00_2_5 / R01 / PHASE_08     = NOT_GRANTED（未改变）
R00_OLD_PHASE08_ROUTE_MAPPING = UNVERIFIED（未改变）
```

- 负责人已保存 `r002-owner-undo-7` 的 13 片段工程（两次联动分割 → 13；联动拖动末段 100→170；A2 三段 −6 dB）。
- 只读核对（未改工程）：真实编辑器重开显示 `8s | 13 个片段 | 2 个媒体 | 缺失 0 个`，轨道 5/5/3，
  A2 逐个选中均 `-6.0dB`；`saved-state-check.json` 12/12 PASS。
- 空档归因：100–170（70 帧）由手动拖动产生；45、80 的源区间跳变为原始 7 片段工程固有，非程序空档。
- 缺记录：撤销三次的计数序列（13→13→10→7，首次撤销只还原拖动）与重做序列（7→10→13→13）；播放/45 帧连续性/−6 dB 听感/拖动后 A1 跟随的书面观察。
- 记录：`.tools/r00.2/owner-acceptance/07-acceptance/R00.2-R1-OWNER-ACCEPTANCE-RECORD-20261211-turn3.md`。
- D-1…D-6 与 RISK-18/19/20/21-R1 均未关闭；本轮不宣布 PASS、不进入 R00.2.5。

## 00. 2026-12-11 证据一致性补正

```text
R00_2_R1_EVIDENCE_ADDENDUM   = DONE（仅补证据与文档一致性，未改生产逻辑）
R00_2_STAGE_STATUS           = IN_PROGRESS_NOT_PASS（未改变）
R00_2_R1_OWNER_ACCEPTANCE    = PENDING_OWNER_ACCEPTANCE（未改变）
R00_2_5 / R01 / PHASE_08     = NOT_GRANTED（未改变）
R00_OLD_PHASE08_ROUTE_MAPPING = UNVERIFIED（未改变）
```

- 最后一次完整测试：`node --test --test-concurrency=1 "tests/*.test.mjs"` → **225/225 PASS，exit 0**，
  日志 `.tools/r00.2-r1/repair-runs/20261211-evidence-addendum/workbench-tests-addendum.log`。
- 新增 3 项测试（workspace root junction、`coframe` 目录 junction、RISK-22 重复 ledger/sidecar/非法顺序）；
  `acceptance-closure.test.mjs` 由 12 项增至 15 项，全部通过。
- 修正报告与源码不一致：RISK-18 实际符号、`coframe/journal`（单数）路径、RISK-20 实际 `historyAnchor` 字段、
  RISK-19 确认串非认证属性；未修改生产逻辑或断言来让测试通过。
- 交付 ZIP 外部核验：452013 字节，SHA256 `16ceb746…5e63`，141 条目 / 140 内容文件 / 140 manifest 行，
  0 缺失 0 额外 0 哈希不符；ZIP 未重打包。
- 证据：`docs/coframe-v2/acceptance/R00.2-R1-owner-acceptance-evidence-addendum.md` / `.json`。

## 0. 本轮追加（2026-12-10，R00.2-R1 第二轮定向修复）

```text
R00_2_R1_SECOND_REVIEW          = NEEDS_FIX（第二轮审核发现六项缺陷）
R00_2_R1_SECOND_REPAIR          = COMPLETED（工程范围）
R00_2_R1_OWNER_ACCEPTANCE       = PENDING_OWNER_ACCEPTANCE
R00_2_STAGE_STATUS              = IN_PROGRESS_NOT_PASS（未改变）
R00_2_5_AUTHORIZATION           = NOT_GRANTED
R01_AUTHORIZATION               = NOT_GRANTED
PHASE_08_AUTHORIZATION          = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING   = UNVERIFIED
```

六项缺陷（A01 v2 sidecar/ledger 历史一致性、A02 v1 迁移 revision 冲突、A03 损坏 ledger
初始化 revision 0、B01 journal afterHash 一致性、C01 rename 锁降级、C02 64 MiB 账本追加限制）
已在旧代码上逐项复现（27 项真实失败），修复后新增 38 项回归测试全部通过。

本轮实测：

```text
workbench npm test              210/210 PASS（172 既有 + 38 新增），EXIT=0
npm run test:integration        2/2 PASS，EXIT=0
FreeCut 定向回归 6 文件          80/80 PASS，EXIT=0
真实故障注入                    10/10 PASS，EXIT=0
多进程幂等 / 24 进程锁竞争        5/5 + 5/5 PASS，EXIT=0
真实媒体 22 项断言               22/22 PASS，EXIT=0
静态安全扫描（21 文件）          PASS_WITH_BOUNDARY，0 finding
P1 登记复核（160 条）            PASS_WITH_BOUNDARY，0 缺证据 closure
许可证 / SBOM（601 包）          REVIEW_READY，0 缺失 license
账本基准 1k/10k/100k             PASS
模型合规隔离                     NOT_RUN（需 127.0.0.1:4174 服务）
依赖漏洞 advisory 扫描           NOT_RUN（无 npm/PyPI 离线数据，未授权联网）
FreeCut 全量 5,107               NOT_RUN（未授权）
```

本轮验收文档（**新增，未覆盖任何历史报告**）：

- `docs/coframe-v2/acceptance/R00.2-R1-final-repair-report.md`
- `docs/coframe-v2/acceptance/R00.2-R1-final-repair-status.json`
- `docs/coframe-v2/acceptance/R00.2-R1-final-test-matrix.md`
- `docs/coframe-v2/acceptance/R00.2-R1-final-git-state.md`
- `docs/coframe-v2/acceptance/R00.2-R1-final-file-move-manifest.md`
- `docs/coframe-v2/acceptance/R00.2-R1-final-risk-register.md`
- `docs/coframe-v2/acceptance/R00.2-R1-final-repair-package.md`
- `docs/coframe-v2/acceptance/repair-artifacts/`（复现记录 + Agent D/E 独立意见）

变更源码：`workbench/src/{state-store,journal,durable-fs,command-schema}.mjs`、
`workbench/package.json`（`--test-concurrency=1`）、
`scripts/r00_2_r1/reaudit_p1_registry.mjs`、
`docs/acceptance/phase-03-1-2-4-deferred-issues.json`（+6 P1）。
新增测试 6 个（38 项）。**未修改 FreeCut 上游**，**未执行任何 Git 写操作**。

本轮新发现、需负责人决定的残余风险：RISK-18（junction 路径包含，`PENDING_MANUAL`，
下一轮第一优先加固项）、RISK-19…RISK-24。详见 `R00.2-R1-final-risk-register.md`。

审核包：仓库根 `CoFrame-R00.2-R1-final-repair-review.zip`，
数值见 `.tools/r00.2-r1/repair-evidence/review-package/package-result-final.json`。

**Agent 不宣布 R00.2 或 R00.2-R1 通过。**

---

以下为上一轮（第一轮 R00.2-R1 定向修复）记录，保留原文不改。

## 1. 当前阶段

```text
R00.1_STATUS=PASS_WITH_APPROVED_SCOPE
R00.1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER
R00.2_AUTHORIZATION=APPROVED
R00.2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00.2.1=DONE
R00.2.2=DONE
R00.2.3=DONE
R00.2.4=DONE（工程范围，等待负责人人工验收）
R00.2-R1=DONE（工程范围，等待负责人人工验收；2026-12-10）
R00_2_R1_REPAIR_STATUS=PENDING_OWNER_ACCEPTANCE
R00.2.5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

`R00.2.4=DONE` 只表示"六种工具已实现并通过真实测试"，**不表示 R00.2 阶段 PASS**。阶段结论需负责人按 `docs/coframe-v2/acceptance/R00.2-manual-checklist.md` 人工确认。

> **2026-12-11 19:20 状态同步（对上方历史代码块的更正）**：上方代码块是 2026-12-10 的历史快照，其
> `R00.2.5_AUTHORIZATION=NOT_GRANTED` 已被后续书面授权取代。当前权威值见本文件顶部 `## 000` 段与
> `docs/coframe-v2/acceptance/R00.2.5-T01-status.json`：`R00.2.5-T01_AUTHORIZATION=APPROVED`、
> `R00_2_5_T01_ENGINEERING=DONE`、`R00_2_5_T01_OWNER_ACCEPTANCE=PENDING_OWNER_ACCEPTANCE`、
> 其余子任务与 R01/Phase 08 仍 `NOT_GRANTED`。

## 2. Git 状态

| 项 | 实测 |
| --- | --- |
| 根仓库分支 | `main` |
| 根仓库 HEAD | `3666415631fa69bd3626950915fa22d86ab11859` |
| 根工作树 | DIRTY：R00.2-R1 定向修复修改，加上既有未提交成果；HEAD 未变 |
| FreeCut 分支 | `main` |
| FreeCut HEAD | `5ceeeb388eef5423640b7db157706274bf1b8165` |
| FreeCut 工作树 | DIRTY：23 项（20 修改 + 3 新增），R00.1-R1 修复与模型隔离 |
| commit/push/reset/clean/stash | 本次未执行 |

## 3. 本批新增内容（R00.2 授权范围）

新增代码（全部为本团队自研，行数为实测）：

```text
workbench/src/time.mjs              155   canonical 时间与有理数帧率
workbench/src/timeline-v1.mjs       260   CoFrameTimeline/v1 只读投影
workbench/src/command-schema.mjs    324   EditCommand/v1 校验
workbench/src/workspace.mjs         126   workspace 布局与原子写
workbench/src/state-store.mjs       194   revision 侧车 + oplog
workbench/src/freecut-bridge.mjs     94   FreeCut 单页长驻桥
workbench/src/op-plans.mjs          757   语义命令 → 上游 wire op
workbench/src/executor.mjs          399   十步执行链
workbench/bin/coframe-edit.mjs      153   开发者 CLI
workbench/tests/                  5 文件  29 单元 + 1 端到端
scripts/r00_2/                    3 文件  演示 / UI 观察 / 导出验证
```

新增文档：

- `docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md`
- `docs/coframe-v2/r002.1-fusion-matrix.md`
- `docs/coframe-v2/edit-command-protocol.md`
- `docs/coframe-v2/r002.4-originality-matrix.md`
- `docs/coframe-v2/acceptance/R00.1-final-review-and-acceptance.md`
- `docs/coframe-v2/acceptance/R00.2-test-results.md`
- `docs/coframe-v2/acceptance/R00.2-manual-checklist.md`
- `docs/coframe-v2/acceptance/R00.2-status.json`
- `workbench/README.md`

## 4. 当前模块（功能状态分层）

| 分类 | 当前内容 |
| --- | --- |
| 已实现且实际验证 | FreeCut 编辑底座（R00.1）；`CoFrameTimeline/v1` 投影；`EditCommand/v1`；revision 侧车；六种真实剪辑工具；真实 MP4 导出 |
| 已实现但未完全验证 | 非整数帧率真实工程导出；长视频/大规模素材性能；多写入者并发（**命令进程之间已用真实子进程验证**；浏览器编辑器不遵守项目锁，AI 与人工并发仍只是"检测并拒绝"） |
| 正在开发 | 无（本批已停在 R00.2.4 完成点） |
| 尚未实现 | `addText`/`addTransition`/`setTransform`/批量事务；素材理解接入；Android 完整产品；Phase 08 权限 |
| 仅设计/规划 | CoDirector/CoEdit/CoSkill/CoStyle/CoAssist/CoReview/CoMemory/CoCollab 八个自主模块 |
| 已获负责人正式验收 | Phase 00–07.x 按各自状态 JSON；R00.1（`PASS_WITH_APPROVED_SCOPE`） |
| 自动测试通过但待人工 | R00.2 授权范围；Phase 07.1 视觉与主观质量 |

## 5. 已验证功能（本批实测）

```text
workbench 全量          30/30 PASS（29 单元 + 1 集成），EXIT=0
FreeCut 定向回归        80/80 PASS（6 文件），EXIT=0
模型合规隔离            PASS（605 文件 / 0 受限权重 / 0 外部请求）
六操作端到端            PASS（rev 0→10，9 applied / 9 rejected / 1 external）
UI 可见与续剪           PASS（7→10→7→10→10 条目，persisted，0 控制台错误）
成片验证                2/2 PASS（1920×1080 H.264 High / AAC 48k，音画差 8ms，全解码 0 错误）
```

证据：`.tools/r00.2/logs/`、`.tools/r00.2/evidence/`、`.tools/r00.2/artifacts/`。

### 5.1 R00.2-R1 定向修复实测（2026-12-10）

```text
修改前 workbench 基线   119/119 PASS（12 文件），EXIT=0
最终 workbench          172/172 PASS（`npm test`），EXIT=0
真实 FreeCut 集成       2/2 PASS（`npm run test:integration`），EXIT=0
FreeCut 定向回归        80/80 PASS（6 文件），EXIT=0
故障注入                10/10 PASS（真实 process.exit(137)），EXIT=0
多进程幂等/锁           5/5 PASS，EXIT=0
模型合规隔离            PASS（605 文件 / 0 受限权重 / 0 外部请求），EXIT=0
真实成片变化验证        22/22 PASS（三份真实 MP4）
新解压目录复现          172/172 PASS，0 skipped
导出 renderPath 实测    main-thread / WORKER_REQUIRES_MAIN_THREAD:audio-context
R1-FIX-01…12            工程修复完成；整体等待负责人验收
```

证据：`.tools/r00.2-r1/`（logs / evidence / artifacts / ui）。

## 6. 实际成片

| 文件 | 字节 | 说明 |
| --- | --- | --- |
| `.tools/r00.2/artifacts/r002-command-demo-1080p.mp4` | 4,968,953 | 9 条结构化命令产物（revision 9） |
| `.tools/r00.2/artifacts/r002-ui-continued-1080p.mp4` | 4,968,911 | 命令产物 + 真实 UI 手工续编 |

## 7. 运行状态

```text
预览地址  http://127.0.0.1:4174/   （vite preview:coframe，R00.1 期间由负责人启动）
开发地址  http://127.0.0.1:5173/
```

本次未重新确认 4174 端口占用者；`R00.1-final-review-and-acceptance.md` 记录该端口在 18:37 由负责人启动。实时服务状态以实际探测为准，不得依据旧日志宣称运行中。

## 8. 当前阻塞与风险

- R00.2 授权范围等待负责人人工验收（`R00.2-manual-checklist.md`）；
- R00.2-R1 工程范围已完成，等待负责人人工验收（`docs/coframe-v2/acceptance/R00.2-R1-acceptance.md`）；
- R00.2-R1 定向修复 `R1-FIX-01`…`R1-FIX-12` 已完成并停在 `PENDING_OWNER_ACCEPTANCE`；
- R00.2.5-T01 已授权并工程 `DONE`，等待负责人验收（`docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`）；`R00.2.5` 其余子任务、R01、Phase 08 均未授权；
- Phase 07.1 视觉验收仍未完成；
- 根仓库与 FreeCut 大量未提交工作需要保护；
- ~~侧车与 project.json 之间存在"写文档成功、写侧车失败"窗口，尚未实现 reconcile~~ → **R00.2-R1 已实现预写事务日志 + `reconcile` + `recover` 子命令**（真实进程终止测试 10/10）；
- 导出 worker 音视频回退主线程（`R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01`，P2）→ R00.2-R1 已实测记录 `renderPath=main-thread` 与 `fallbackReason`，**性能修复仍延期**；
- **浏览器编辑器不遵守项目锁**：AI 与人工并发当前是"检测并拒绝"，不得宣称支持同时修改同一工程；
- 双路线映射仍为 `UNVERIFIED`（DEC-AGENT-003）。

## 9. 最近测试

见第 5 节。全量 FreeCut 5,107 项按负责人要求未重跑（`NOT_RUN`），以 80 项定向回归替代。

## 10. 负责人确认

当前需要负责人：

1. 按 `R00.2-manual-checklist.md` 完成人工验收；
2. 给出 R00.2 授权范围结论（PASS / PASS_WITH_SCOPE / FAIL）；
3. **独立复核 R00.2-R1 定向修复报告、状态、测试矩阵、审核包与人工边界**（`R00.2-R1-repair-*`）；
4. ~~明确是否授权 R00.2.5~~ → 已于 2026-12-11 授权 T01（`addText` + `addTransition`）；如需 `setTransform`/批量事务/质量预检/素材分析接入，仍需另行书面授权；
5. 如需 R01 或 Phase 08，单独书面授权；
6. 决定双路线正式映射；
7. 决定 v1 侧车历史记录（`legacy-record-unverifiable`）的处置方式；
8. 决定导出主线程回退的性能修复是否立项。

## 11. 下一步允许执行的任务

允许：

- 文档维护与证据整理；
- 负责人要求的人工验收支持；
- 在不改业务语义前提下修复文档冲突。

不允许：

- 自动进入 R00.2.5、R01 或 Phase 08；
- 未授权修改业务逻辑、数据库、API 或正式时间线契约；
- commit、push、reset、clean、stash 或清理工作树。

## 12. R00.2-R1 定向修复（2026-12-10）

授权范围：仅 R00.2-R1。R00.2 阶段状态**未**改变（`IN_PROGRESS_NOT_PASS`）。

| 子任务 | 内容 | 状态 |
| --- | --- | --- |
| R1.1 | 幂等内容指纹 `coframe.request-fingerprint/v1`、无上限账本、完整重放契约 | DONE |
| R1.2 | 权威状态指纹 `coframe.edit-state-hash/v2`（整文档排除名单式） | DONE |
| R1.3 | 损坏侧车 fail-closed、隔离保留、oplog 验证恢复、revision 不倒退 | DONE |
| R1.4 | 项目级锁 + 预写事务日志 + 幂等 apply + reconcile + 提交前带外检测 | DONE |
| R1.5 | 11 个故障点、真实 `process.exit(137)`、8 个提交中断点恢复 | DONE |
| R1.6 | 三份真实 MP4，帧/音频/blackdetect 22 项断言 | DONE |
| R1.7 | 71 条 P1 分类、导出 renderPath 实测、审核索引路径修正 | DONE |

新增/修改源码：`workbench/src/{edit-state-hash,idempotency,journal}.mjs`（新增），`workbench/src/{state-store,executor,command-schema,workspace}.mjs`、`workbench/bin/coframe-edit.mjs`（修改），`workbench/tests/*`（8 新增 + 2 修改），`scripts/r00_2_r1/{render_change_verification,export_render_path_probe}.mjs`（新增）。

**未修改 FreeCut 上游源码**；未执行任何 Git 写操作。

验收文档：

- `docs/coframe-v2/acceptance/R00.2-R1-acceptance.md`
- `docs/coframe-v2/acceptance/R00.2-R1-idempotency-design.md`
- `docs/coframe-v2/acceptance/R00.2-R1-edit-state-hash-design.md`
- `docs/coframe-v2/acceptance/R00.2-R1-commit-recovery-architecture.md`
- `docs/coframe-v2/acceptance/R00.2-R1-p1-classification.md`
- `docs/coframe-v2/acceptance/R00.2-R1-status.json`

15 项门禁中：`PASS` 9 项、`PASS_WITH_BOUNDARY` 2 项、`PASS_WITH_SCOPE` 1 项、`NOT_EVALUATED_THIS_ROUND` 1 项、`PENDING_MANUAL` 1 项、`IN_PROGRESS_NOT_PASS` 1 项。
