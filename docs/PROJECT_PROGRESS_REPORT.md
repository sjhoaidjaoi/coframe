# CoFrame 最新研发进度交接报告

> 生成时间：2026-12-11 19:30（Asia/Shanghai）
> 生成者：本次工程整理任务（只读核查 + 安全清理 + 文档体系同步 + 提交推送）
> 用途：可直接交给 ChatGPT 或下一位 Agent 用于制定下一阶段研发计划与验收规范。

---

## 0R2. 2026-12-13 19:55 MVP-02.1-R2 缓存身份绑定与重复语义分析修复（本节最新）

负责人 2026-12-13 任务书授权对 MVP-02.1 独立复核确认的两个问题进行最小修复；未重做 MVP-02.1，未进入 MVP-02.2，
未调用真实模型，未外发真实视频/音频/关键帧，未合并 `main`。

```text
CURRENT_BRANCH              = fix/mvp-02.1-provider-safety-r1
R2_START_COMMIT             = 3ac6b9e102a41b4044c0a178d46e950097eee6f7
MVP_02_1_R2_IDENTITY        = DONE
MVP_02_1_STATUS             = IN_PROGRESS_NOT_PASS
MVP_02_1_D_REAL_MODEL       = BLOCKED_PENDING_OWNER_MODEL_DECISION
REAL_MODEL_TEST             = NOT_RUN / BLOCKED
TESTS                       = 393/393 PASS（0 fail / 0 skip，exit 0，194064.3078 ms）
```

| 修复 | 结果 | 主要证据 |
| --- | --- | --- |
| A 缓存身份绑定 | 缓存命中校验 `document.projectId/assetId/sourceHash`；manifest 身份与预期 `<sourceHash>/analysis.json` 路径校验；关键帧边界由可信请求身份决定；不一致 `STORE_IDENTITY_MISMATCH` | `understanding-provider-safety.test.mjs` A10–A15 |
| B 重复语义分析 | 模型证据 ID 按本次 `requestId` 派生；合并前剔除旧 `model_observation`；未返回镜头清除旧语义并 `not_run`；本地证据保留 | `understanding-service.test.mjs` B10–B14 |
| C A07 证据 | `fetchCount` 在真实 Mock Fetch 入口累加；恶意缓存拒绝时 Fetch=0；安全重分析仅发送当前合法素材 | A07 |

- 新增 11 项测试，原 382 项全部保留；正式 `cd workbench && npm test` → **393/393 PASS**；
  Node v24.22.2 / npm 11.19.1 / Windows NT 10.0.26300.0；日志
  `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`。
- 首轮全量 391/393，两条失败仅为旧测试断言固定 `ev-model-shot-0001`；修正断言后 393/393，未关闭重复证据检测。
- 基线 `66e29e4` 临时工作树 `check_docs.ps1` 为 18 条断链，当前 3 条，当前无新增；3 条均为 Phase 03 历史 ZIP 引用。
- 下一步：负责人与 ChatGPT 独立审核 R2；审核前不得合并 `main`、不得进入 MVP-02.2；D 真实模型仍需负责人书面决策。

## 0R1. 2026-12-13 16:48 MVP-02.1-R1 Provider 安全、缓存路径与语义契约修复（本节最新）

负责人 2026-12-13 任务书授权对 MVP-02.1 独立复核发现的问题做定向修复；未重做 MVP-02.1，未进入 MVP-02.2，
未调用真实模型，未外发真实视频/音频/关键帧，未修改 FreeCut 上游、时间线/EditCommand/batchEdit/数据库/Android。

```text
CURRENT_BRANCH              = fix/mvp-02.1-provider-safety-r1
BASE_COMMIT                 = 66e29e4dd56964b26b09c3a81b1b91ce4c0e386c
MVP_02_1_R1_PROVIDER_SAFETY = DONE
MVP_02_1_STATUS             = IN_PROGRESS_NOT_PASS
MVP_02_1_D_REAL_MODEL       = BLOCKED_PENDING_OWNER_MODEL_DECISION
REAL_MODEL_TEST             = NOT_RUN / BLOCKED
EXTERNAL_MODEL_ENABLED      = FALSE（默认）
TESTS                       = 382/382 PASS（0 fail / 0 skip，exit 0，192778.0194 ms）
```

| 修复 | 结果 | 主要证据 |
| --- | --- | --- |
| A 缓存/关键帧路径 | 缓存命中复验契约；`resolveKeyframeFile()` 词法+realpath 包含、链接/Junction/普通文件/大小检查；Provider 读取前再次 realpath/lstat，打开后 fstat/实际 SHA-256/字节上限复核 | `understanding-store-server.test.mjs` A01–A09 |
| B 外发授权 | 单视频视觉请求必须同时授权 `keyframes` + `prompt`；授权规范化并传入 Provider 二次校验；请求字段与授权字段一致 | `understanding-provider.test.mjs` B01–B09 |
| C 语义契约 | 每个镜头显式 `shotId/description/scene/objects/actions/camera/creative/confidence`；显式 null/unknown 允许，缺字段/非法枚举/静默补齐拒绝 | `understanding-contract.test.mjs` C01–C09 |
| D 视觉证据镜头 | 首/中/尾确定性覆盖；Prompt 只含实际发送镜头；只接受实际发送过视觉证据的 shotId；其余 `not_run` + partial | `understanding-local.test.mjs` D01–D05 |
| E 外发状态 | 六态审计；读取/授权失败不记已外发；超时 `OUTCOME_UNKNOWN`；成功响应才 `RESPONSE_RECEIVED` | `understanding-provider.test.mjs` E01–E05 |

- 新增 37 项测试，原 345 项全部保留；正式 `cd workbench && npm test` → **382/382 PASS，0 fail，0 skip，exit 0，192778.0194 ms**；
  Node v24.22.2 / npm 11.19.1 / Windows NT 10.0.26300.0；日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- 算法复用审计修订、单帧语义边界说明、外发审计、修复前后报告、负责人签收、SHA256SUMS 与独立审核 ZIP 见
  `docs/coframe-v2/acceptance/MVP-02.1-R1-*` 与 `docs/coframe-v2/mvp-02.1/`。
- 下一步：负责人与 ChatGPT 独立审核 R1；审核前不得合并 `main`、不得进入 MVP-02.2；D 真实模型仍需负责人书面决策。

## 0MVP. 2026-12-13 15:10 MVP-02.1 单视频理解闭环（本节最新；真实模型 D 阶段阻塞）

负责人 2026-12-13 任务书直接授权 MVP-02.1，`MVP_02_2_AND_LATER=NOT_GRANTED`、`MAIN_MERGE=NOT_GRANTED`。
本轮只做单视频理解闭环；工程 A/B/C/E/F 完成，D 因无批准模型/Key/授权素材而停止，G 人工验收未开始。

```text
CURRENT_BRANCH              = feature/mvp-02.1-multimodal-understanding
BASE_COMMIT                 = a8e216af4b72fd8d282f6927dbd05cf3bc600cfa
MVP_02_1_STATUS             = IN_PROGRESS_NOT_PASS
MVP_02_1_D_REAL_MODEL       = BLOCKED_PENDING_OWNER_MODEL_DECISION
REAL_MODEL_TEST             = NOT_RUN / BLOCKED
EXTERNAL_MODEL_ENABLED      = FALSE（默认）
TESTS                       = 345/345 PASS（0 fail / 0 skip，exit 0，315273.5309 ms）
```

### 0MVP.1 阶段执行记录（每阶段：内容 / 文件 / 测试 / 问题 / 风险 / 下一步）

| 阶段 | 开发内容 | 主要文件 | 测试结果 | 已知问题 / 风险 | 下一步 |
| --- | --- | --- | --- | --- | --- |
| A 盘点 | 逐项核对镜头/关键帧/质量/无效片段/音频/ASR/视觉语义/持久化/Worker/API/工作台；确认 Phase 03 算法存在但不能直接处理任意本地路径；未重复实现 | `docs/coframe-v2/mvp-02.1/MVP-02.1-EXISTING-CAPABILITIES-AUDIT.md` | 源码/测试/CLI 实测；E2E `test_mvp02_real_pipeline_acceptance.py` 2 passed | 无 Worker 产品编排；cosense 仅嵌入/ImageNet top-5，不是语义理解；工作台无 Phase 03 接入 | 复用 coshot 思路，单视频适配 |
| B 契约/Provider | 版本化 `CoFrameClipUnderstanding/v1`；可替换 OpenAI-compatible Provider；配置/超时/取消/重试/请求 ID/结构校验/错误分类/统计；默认外发关闭 | `workbench/src/understanding/{contracts,errors,provider,service}.mjs`、`bin/coframe-understanding.mjs` | `understanding-contract.test.mjs`、`understanding-provider.test.mjs`、`understanding-service.test.mjs` 全通过 | 没有项目级签名 consent；真实模型未接；缓存/脱敏未产品化 | 负责人模型决策后接一个真实模型 |
| C 本地分析 | FFprobe 元数据/SHA-256；FFmpeg 镜头切分、关键帧、质量/音频特征；支持无音轨、竖屏、异帧率、损坏/空文件、取消与进度；不修改原视频 | `understanding/{ffmpeg,media-analyzer}.mjs`、`understanding-local.test.mjs` | 真实合成 MP4 1 镜头/关键帧/质量；33 项套件通过；本地 smoke 日志 | 4K/VFR/超长未压测；ASR 未接入；Windows 需显式 ffmpeg 路径 | 授权素材上做真实模型前回归 |
| D 真实模型 | 仅搭建 Provider 与门禁；没有调用真实模型 | `provider.mjs`、`service.mjs`、`cli.mjs` | 未授权外发真实返回 `EXTERNAL_MODEL_DISABLED`（exit 1，本地结果保留） | **无批准供应商/模型 ID/端点/Key/素材**；LFM2.5-VL ONNX 仍 `POLICY_REVIEW_REQUIRED`；`REAL_MODEL_TEST=NOT_RUN` | 等待负责人 8 项决策，禁止伪造 |
| E 持久化 | 独立目录 `projects/<id>/coframe/understanding/<assetId>/<hash>/`；`latest.json`；源哈希变化失效；重分析；失败保留 | `understanding/{store,service}.mjs`、`understanding-store-server.test.mjs` | 保存/重开/哈希失效/路径遍历/编辑态不变/失败恢复全通过 | 未迁移数据库；未做多视频 bundle；无自动清理策略 | 真实模型结果按同契约落盘 |
| F 工作台 | FreeCut 右侧最小只读面板：媒体、镜头、关键帧、场景/动作/对象占位、质量/音频、置信度、证据、状态；保留原布局/时间线/手动剪辑，无重复 Logo | `understanding/server.mjs`、CLI `serve`、真实 Chrome 测试 | 真实 Chrome 截图 `.tools/mvp-02.1/understanding-ui-with-freecut.png`；服务端 200/CSP/GET-only | 只读展示；未与时间线定位联动；语义未运行时显示 unknown/0%，不冒充 AI | 负责人看 UI 后决定验收 |
| G 回归 | 全量回归 + 文档/证据 | 5 个定向测试、全量 345 项 | **345/345 PASS，0 skip，exit 0，315273.5309 ms** | 真实 Chrome 需非沙箱；人工验收未做；阶段不得提前 PASS | 完成 D 后人工验收 |

### 0MVP.2 关键实现事实

- 新增 `workbench/src/understanding/` 9 个模块、`workbench/bin/coframe-understanding.mjs`、5 个 `workbench/tests/understanding-*.test.mjs`；复用 `durable-fs`/`workspace`。
- 新增依赖仅 `ffprobe-static@3.1.0`、`ffmpeg-static@5.3.0`（exact pin）；未改 FreeCut 上游、`CoFrameTimeline/v1`、`EditCommand/v1`、`batchEdit`、`edit-state.json`、数据库、Android。
- 契约输出示例：`schemaVersion=CoFrameClipUnderstanding/v1`、`assetId=source`、`sourceHash`、media 3000 ms/320x180/24 fps/audio true、1 个 shot、关键帧/质量证据、`semanticStatus=not_run`、`confidence=0`、`externalTransfer.enabled=false`。
- 真实外发拒绝：`EXTERNAL_MODEL_DISABLED`，不删本地结果；Provider 只接受 OpenAI-compatible `/chat/completions`，密钥仅从 `COFRAME_EXTERNAL_MODEL_API_KEY` 读取。
- 工作台启动：`node workbench/bin/coframe-understanding.mjs serve --workspace <ws> --project <id> --freecut-url http://127.0.0.1:5173/`；只读 API，拒绝 POST/PUT。

### 0MVP.3 负责人必须决策的 8 项（D 阶段门禁）

1. 供应商与合规地区；2. 模型 ID/版本与端点；3. 专用环境变量名/Key 保管；4. 授权测试视频与项目；5. 允许外发字段（建议仅关键帧+文本 prompt，不上传完整 MP4/音频）；6. 数据留存/训练使用/跨境；7. 费用与限流；8. 真实模型验收标准与人工验收人。

未获得以上书面决策前：`REAL_MODEL_TEST=NOT_RUN`，D 保持 `BLOCKED`，不得把本地结果描述为“真实 AI 理解”，不得进入 MVP-02.2，不得合并 `main`。

## 0R2.1R1. 2026-12-13 11:55 增补：R00.2.5-T02-R2.1-R1 父目录链接与 dangling Owner Key 链接修复（历史快照）

R1 只修独立复核发现的两个新问题：`buildRecoveryPlan()` 不验证 `coframe/` 自身真实目录属性；`writeOwnerKey()` 用
`existsSync()` 判断最终文件链接，dangling symlink 可被跟随写入仓库。

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 父目录安全 | `assertPlanAncestorChain()`/`assertPlanDirectoryPath()`：coframe 自身与 root→父目录逐级校验；符号链接/Junction/非目录/realpath 不一致 → `RECOVERY_PLAN_UNSAFE`；coframe 缺失且祖先安全时仍可恢复 | `workbench/src/recovery-authorization.mjs`；A13–A18 |
| Owner Key 最终组件 | 最终组件始终 `lstat`：dangling symlink、非普通文件一律拒绝；`loadOwnerKey()`/`writeOwnerKey()` 同规则；mkdir 前后复检，缺失时 `wx` 独占创建 | `workbench/src/principal.mjs`；C08–C15 |
| 测试 | **312/312 PASS，0 skip，exit 0**；正式 `cd workbench && npm test` 138031.561 ms；新增 14 项（A13–A18、C08–C15），原 298 项全保留 | `docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/full-suite-npm-test-20261213-115016.log` |
| Git | 分支 `fix/r00.2.5-t02-r2.1-r1-path-guard`；基线 `66b9213`（R2.1 最终 HEAD）；未合并 main、未强推、未改写 R2.1 历史 | `R00.2.5-T02-status.json -> git`；审核包 `GIT-STATE.md` |
| 审核包 | `.tools/CoFrame-T02-R2.1-R1-review-package.zip` | 包内 `PACKAGE-INDEX.md` |
| 状态 | `R2_1_INDEPENDENT_REVIEW=BLOCKED_PENDING_R1_FIX`；R00.2.5 仍 `IN_PROGRESS_NOT_PASS`；MVP-02 `NOT_GRANTED`；MAIN_MERGE `NOT_GRANTED` | `docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-R1-report.md` |

## 0R2.1H. 2026-12-13 10:45 R00.2.5-T02-R2.1 安全修复结果（历史快照）

R2.1 只修复独立审核发现的三个安全问题：恢复计划未覆盖全部恢复输入、恢复审计失败被吞掉、Owner Key 路径可被父目录链接绕过。

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 计划绑定 | `coframe.recovery-plan/v2`：project/edit-state/oplog/idempotency、journal 目录与每个文件、legacy pending/report、legacy-backups 目录与每个文件；存在性/类型/大小/SHA-256；确定性排序；签发前与锁内各算一次 | `workbench/src/recovery-authorization.mjs`；A01–A12 |
| 审计失败关闭 | started 失败抛 `RECOVERY_AUDIT_FAILED`，nonce 已消费且不执行 reconcile/loadEditState；succeeded 失败返回 `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`，控制台 exit 3 | `workbench/src/executor.mjs`；B01–B09 |
| 路径安全 | Owner Key 与 workspace 均 realpath；拒绝最终文件链接、父目录 Junction、非普通文件；Windows 小写比较 | `workbench/src/principal.mjs`；C01–C07 |
| 测试 | **298/298 PASS，0 skip，exit 0**；正式 `cd workbench && npm test` 137572.5447 ms；新增 27 项，原 271 项全保留 | `docs/coframe-v2/evidence/R00.2.5-T02-R2.1/logs/` |
| Git | 分支 `fix/r00.2.5-t02-r2.1-plan-binding-audit`；基线 `b76574d`（远程实测一致）；工程提交 `ad0ff32`；未合并 main、未强推 | `R00.2.5-T02-status.json -> git`；审核包 `GIT-STATE.md` |
| 审核包 | `.tools/CoFrame-T02-R2.1-review-package.zip` | 包内 `PACKAGE-INDEX.md` |
| 状态 | `R2_1_ENGINEERING_STATUS=PASS_WITH_SCOPE`；R00.2.5 仍 `IN_PROGRESS_NOT_PASS`；MVP-02 `NOT_GRANTED`；MAIN_MERGE `NOT_GRANTED` | `docs/coframe-v2/acceptance/R00.2.5-T02-R2.1-report.md` |

## 0R2H. 2026-12-12 18:45 R00.2.5-T02-R2 结果（历史快照）

R2 完成恢复权限安全修复并把负责人 2026-12-12 的人工验收正式归档；工程 `DONE`，全部 271/271 测试 PASS（exit 0），
R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`，未进入 MVP-02，未合并 `main`。

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 负责人 T01 人工验收（4 份视频） | **`PASS_WITH_NOTES`**（原素材画质受限，不升级 PASS） | `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md` §11 |
| 负责人 T02-R1 人工验收（5 份视频 + 真实工作台 10 步操作） | **`PASS_WITH_NOTES`** | `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` §11 |
| 恢复漏洞 | 固定字符串 `RESTORE-VERIFIED-HISTORY` 删除；AI CLI `recover`/`migrate` 规划前 fail-closed；`migrate` 明确拒绝 | `workbench/bin/coframe-edit.mjs`；`workbench/tests/recovery-authorization.test.mjs` |
| Owner 授权 | HMAC-SHA256 一次性授权，绑定 workspace/projectId/action/plan 摘要/nonce/TTL；恢复前重算 plan 摘要；审计追加 | `workbench/src/recovery-authorization.mjs`；`bin/coframe-owner-console.mjs recover` |
| 恢复诊断 | `bin/coframe-recover.mjs` 严格只读，不再输出可复制授权字符串 | 同文件 |
| Windows ACL | 实测：同账户进程仍可读 owner key；仓库/桌面含 `Everyone:FullControl` 继承；记为 `LOCAL_TRUSTED_OPERATOR_ONLY`，不宣称 OS 级隔离 | `docs/coframe-v2/security/windows-owner-key-acl.md` |
| 测试 | **271/271 PASS，0 skip，exit 0**；两次独立全量（57921.3843 ms / 61965.905 ms）；真实子进程崩溃恢复保留 exit 137 | `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`、`...-184210.log` |
| 文档 | `AGENTS.md`、`docs/PROJECT_STATUS.md`、`AGENT_HANDOVER`、`agent/{CURRENT_STATE,HANDOFF,TASKS,TEST_ACCEPTANCE,KNOWN_ISSUES}`、`FEATURE_MATRIX`、`ROADMAP`、`NEXT_TASK`、`ARCHITECTURE`、`README`、`CHANGELOG`、缺陷登记 JSON 已同步 | 见审核包 `FILE-INVENTORY.md` |
| 素材 | `HEBTU-Campus-V1` **`DATASET_BLOCKED`**（5 份原件 389.26 s，0 份 1080p，3 份抖音水印，0/8 入库） | `docs/acceptance/HEBTU-Campus-V1.md` |
| Git | 分支 `fix/r00.2.5-t02-r2-recovery-auth`（基线 `8786e2f`）；提交/推送 SHA 见状态 JSON `git` 与审核包 `GIT-STATE.md` | — |
| 审核包 | `.tools/CoFrame-T02-R2-review-package.zip`（含 SHA-256、FILE-INVENTORY、GIT-STATE、MISSING-FILES） | 包内 `PACKAGE-INDEX.md` |
| 下一阶段 | 负责人 + ChatGPT 独立复核 R2；MVP-02 需另行书面授权（当前 `NOT_GRANTED`） | `docs/NEXT_TASK.md` |

历史增补（2026-12-11 T02-R1 及更早）保持原样，不改写。

## 0. 2026-12-11 22:15 增补：R00.2.5-T02-R1 结果（历史）

R1 覆盖七项负责人评审问题，工程 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`；未宣布阶段 PASS，
未进入 MVP-02。全量测试 **259/259 PASS，0 skip，exit 0，56190.942 ms**
（`node --test --test-reporter=tap workbench/tests/*.test.mjs`，日志
`.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`）。

| 评审问题 | R1 处理 | 证据（路径） | 剩余限制 |
| --- | --- | --- | --- |
| T01 状态冲突（曾声称 PASS_WITH_NOTES） | 核查仓库无负责人书面确认，T01 保持 `PENDING_OWNER_ACCEPTANCE`，不据此升级 | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json` authorization.gate_note；`R00.2.5-T01-acceptance.md` | 仍需负责人独立书面签署 |
| 人类身份可伪造（`source.kind=human` / force / lockedBy） | `principal.mjs` ai\|owner 双通道；owner-grant = HMAC-SHA256(command digest + nonce + 120 s TTL)，owner key 0600 且在仓库外；`executor.mjs:248` 逐命令 `authorizeCommand`；`sourcePassThrough` 只复制已知字段；审计 `owner-authorizations.jsonl` | `workbench/src/principal.mjs`、`workbench/bin/coframe-owner-console.mjs`、`workbench/tests/trusted-authority.test.mjs`（8 项） | 未来 HTTP API 必须由服务端会话绑定角色，不得信任请求体 |
| 批次回滚只有口头结论 | 失败后断言 `project.json` 字节一致、`edit-state.json` 业务态一致、LockSet 为空、revision 不变、无新增 applied 命令、无部分时间线编辑 | `workbench/tests/batch-edit.test.mjs`；`.tools/r00.2.5-t02-r1/evidence/` | journal 保留失败记录（审计用途，不删除） |
| FaultInjection 不等于真实进程崩溃 | 真实子进程 `process.exit(3)`，崩溃点 `COFRAME_CRASH_POINT=journal:append:temp-write`；fresh-process recover、幂等重放、LockSet 重启存活、重启后锁保护仍生效 | `workbench/tests/real-process-crash.test.mjs`（1 项）；`.tools/r00.2.5-t02-r1/evidence/` | 未覆盖断电/文件系统级损坏 |
| bridge/executor 重建不等于真实重启 | 恢复在全新独立进程执行并读回已提交状态，不依赖内存对象重建 | `workbench/tests/real-process-crash.test.mjs`、`bin/coframe-recover.mjs` | 真实设备重启/多机并发未验证 |
| 工作台开工程/手动编辑/导出闭环 | 真实 UI 打开 `heb04`，键盘删除 2 个片段（12→10，含关联音频），刷新后持久化，导出 620 帧与缩短时间线一致 | `.tools/r00.2.5-t02-r1/evidence/projects.json`（`heb04-batch-edit`）；`media_data/acceptance/HEBTU-Campus-V1/renders/` | 导出 worker 本机回退主线程（`renderWorkerFallbackObserved`）；浏览器人工编辑不持项目锁 |
| 素材库为空 | 收到 5 份负责人提供原件（389.26 s：四份 1280×720、一份 960×544；3 份带抖音水印），0 份达 1080p、0/8 段入库，仍 `DATASET_BLOCKED`；五份 720p 本地验收成片 `PENDING_MANUAL` | `docs/acceptance/HEBTU-Campus-V1.md`、`media_data/acceptance/HEBTU-Campus-V1/{quality-report.json,renders/}` | 负责人需接受 720p 功能测试例外，或补 ≥8 段干净 1080p 素材；1080p 前不得做质量结论 |

R1 前序运行如实记录：258/259（`integration-six-ops` 曾从 AI 执行器声称 human，改为 `kind=ai` 后修复）、
218 pass/41 skip（哈希 fixture 缺失，重新生成）、再次 258/259（lock-race 争用脚本以空串拼接导致 `//`
注释吞掉后半段，改为换行拼接 + readiness barrier 后修复）。lock-race 风险记录仍 OPEN。

```text
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（无书面确认）
R00_2_5_T02_ENGINEERING        = DONE（R1）
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED
R00_2_5_T02_ACCEPTANCE_RENDERS = PENDING_MANUAL（五份 720p）
R00_2_5_T02_TESTS              = PASS（259/259）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

---

## 0. 2026-12-11 20:55 增补：R00.2.5-T02 真实结果（R1 前历史记录）

本节为 R1 前的 T02 记录；R1 事实以上方 22:15 节为准（下方 0.2/0.3 中“批量未实现 / 锁定未实现 / T02 未授权”
属 T02 开工前表述，已被取代）。分支 `feat/r00.2.5-t02`，基线
`4a3f2924f23bb4f94dc35422cc9735ef6f03960d`，成果全在**未提交工作树**。

### 0.1 工程结果

| 项 | 结果 | 证据 |
| --- | --- | --- |
| `batchEdit` 原子批量 | `DONE`：上限 200 条、一次 preflight、全部成功才提交、失败整批回滚 | `workbench/src/{command-schema,executor,op-plans}.mjs` |
| 幂等与并发 | 幂等重放、`DUPLICATE_COMMAND`、提交前 revision/hash 复核 → `CONCURRENT_MODIFICATION` | `docs/coframe-v2/edit-command-protocol.md` 批量章节 |
| LockSet 最小机制 | `DONE`：`lockItems`/`unlockItems`，item/range，`LOCKED_RANGE_CONFLICT`，持久化 `edit-state.json` | `workbench/src/lock-set.mjs` |
| 测试 | **249 tests / 249 pass / 0 fail / 0 skipped**，exit 0，67278ms；较 T01 的 236 **+13** | `.tools/r00.2.5-t02/full-test.log` |
| T02 负责人验收 | `PENDING_OWNER_ACCEPTANCE` | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json` |

新增测试文件：`workbench/tests/batch-edit.test.mjs`（6 项，含 12 条混合命令批次、失败回滚、幂等重放、
并发/revision 冲突、真实子进程崩溃恢复）、`workbench/tests/lock-protection.test.mjs`（7 项）。
曾有一次单进程并行出现 lock-race flaky 失败；单文件 5/5 通过，已如实记录，未删除或放宽用例。

### 0.2 标准素材库 HEBTU-Campus-V1（`DATASET_BLOCKED`）

- 已入库 **0 段 / 0 秒**；登记 **5 条候选**（vjshi 商业库 3 条 + YouTube 2 条），全部 `UNKNOWN` 授权、
  未购买、未下载，仅作候选登记。
- 本机本次无外网（HTTP 代理 `127.0.0.1:7688` 拒绝连接），未伪造任何下载或授权。
- 验收要求：≥8 段、总时长 ≥90 秒、每段 ≥5 秒、≥1920×1080、≥24fps，授权明确并人工复核。
- 登记/检测：`media_data/acceptance/HEBTU-Campus-V1/`、`tools/media-quality-check.mjs`、
  权威记录 `docs/acceptance/HEBTU-Campus-V1.md`。
- E-01..E-05 五份高清验收成片 `BLOCKED`（未生成），**不允许**用旧低清素材冒充。

### 0.3 未做与门禁

- 未进入 MVP-02 / R01 / Phase 08；未宣布任何阶段 PASS；未实现锁定 UI；未重写 FreeCut；未新增第三方依赖。
- 已知限制：`moveClip` 不校验片段重叠（既有缺口）；浏览器人工编辑不持有项目锁（MVP-05 硬前置）；
  `removeTransition` / `removeTrack` 上游不支持。

```text
R00_2_5_T01_ENGINEERING        = DONE
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED（0 段 / 0 秒）
R00_2_5_T02_ACCEPTANCE_RENDERS = BLOCKED
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

### 0.4 下一步

1. 负责人签署 T01（旧素材画质差不等于功能错误）。
2. 负责人决定素材获取路线（购买 / 官方许可 / 自拍），解阻素材库与 E-01..E-05。
3. 负责人验收 T02；在此之前 MVP-02 未获授权。

---

## 0. 2026-12-11 19:50 增补：V0.1-PRE-01 产品化立项

本节为**增量增补**，下方 1–14 节原文保留（历史事实不覆盖）。

### 0.1 本次产出（全部为文档，无业务代码改动）

| 交付物 | 路径 | 作用 |
| --- | --- | --- |
| V0.1 产品需求 | `docs/V0.1_PRODUCT_SPEC.md` | 冻结用户群、场景、F-01..F-16、锁定语义、AC-01..AC-10 |
| AI 剪辑引擎方案 | `docs/V0.1_AI_EDITING_ENGINE.md` | L0–L9 分层 + 混合架构 + 10 契约 + 实施顺序 |
| 评测方案 | `docs/V0.1_EVALUATION_PLAN.md` | 12 套素材、D1–D11、盲评、修改成功率 |
| 算法复用表 | `docs/V0.1_ALGORITHM_REUSE.md` | 13 模块复用判断，禁止重复造轮子 |
| 开源采用 | `docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md` | 四分类、许可证、致谢 |
| README | `README.md` | 13 节产品级说明 + 真实状态声明 |
| 路线图 | `docs/ROADMAP.md` | MVP-00..06 → V0.1 → V0.2 → V1.0 |
| T01 人工验收指南 | `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md` | 4 份 MP4 路径/哈希/判定表 |
| Codex 提示词 | `docs/NEXT_TASK.md` §14 | T02 授权后可直接使用 |

### 0.2 业务能力结论（必须按此表述）

- **AI 自动剪辑闭环不存在**：L6 命令层（8 操作，TESTED）与 L3 storyopt（算法）有真实实现；
  L0/L1/L2/L4/L5/L7/L8/L9 为设计或未接入。
- **锁定语义不存在**：规格已冻结（`LockSet` + `LOCKED_RANGE_CONFLICT`），代码未实现。
- **真实模型接入不存在**：无 provider 抽象、无外发授权开关。
- 当前可真实演示的只有：工作台手动剪辑/保存/预览/导出、命令层 8 操作、T01 的字幕与转场成片。

### 0.3 门禁状态（未变）

```text
R00_2_5_T01_OWNER_ACCEPTANCE = PENDING_OWNER_ACCEPTANCE   ← 唯一门禁
R00_2_5_REMAINING_SUBTASKS   = NOT_GRANTED
R01 / PHASE_08               = NOT_GRANTED
MVP_00_DOCS                  = DONE
```

4 份 MP4 已复核存在且哈希与 `R00.2.5-T01-evidence-index.json` 一致；
新增 5 张预览图（`docs/coframe-v2/acceptance/evidence-t01-preview/`），**不能替代观看视频**。

### 0.4 开源与合规

- FFmpeg 本机构建实测含 `--enable-gpl --enable-version3`（GPLv3+），独立进程调用，分发义务仍 OPEN。
- FreeCut MIT、commit `5ceeeb3`，隔离在 `.tools/`，未复制源码入库、未修改。
- mediabunny 1.54.0 MPL-2.0；PySceneDetect 0.7.3 BSD-3 仅作评测基线。
- 本次**未新增依赖**；GPL 项目（OpenShot）仅 Reference Only。
- CoFrame 自身许可证仍 pending，需负责人决定。

### 0.5 下一步（按优先级）

1. 负责人观看 4 份 MP4 → 填写 T01 结论（当前唯一门禁）。
2. PASS 后书面授权 T02（`batchEdit` + 锁定校验）。
3. 授权前可做：V0.1 测试集选材清单（不导入、不外发）。
4. 决策 R00.x ↔ 旧 Phase 映射；决策 CoFrame 许可证与 FFmpeg 分发口径。

---

## 1. 项目基本信息

- **项目名称**：同幕 CoFrame
- **项目定位**：以 AI 为主要生产力的专业可视化视频剪辑与创作平台，面向朋友旅行、校园活动、朋友聚会等多人真实拍摄场景，基于 FreeCut 开源剪辑工作台做实质性二次开发。
- **当前开发策略**：**可用产品原型优先 → 真实用户体验 → 功能扩展 → 功能优化 → 自主核心算法深化 → 完整竞赛产品**（2026-12-11 起正式生效）。
- **当前版本**：无对外发布版本；工程内 `workbench` 包版本 `0.2.0`，产品线仍处于内部阶段。
- **当前研发阶段**：R00.2 已按批准范围收口（`PASS_WITH_SCOPE`，仅 R00.2.1–R00.2.4 与 R00.2-R1）；**R00.2.5-T01 工程完成、等待负责人人工验收**；R00.2 阶段整体仍 `IN_PROGRESS_NOT_PASS`。
- **项目路径**：`C:\Users\wangiii\Desktop\coframe`
- **GitHub 仓库地址**：`https://github.com/sjhoaidjaoi/coframe.git`
- **当前分支**：`main`（跟踪 `origin/main`）
- **最新代码 Commit SHA**：`39eb26e`（`feat(workbench): land R00.2-R1 durability and R00.2.5-T01 edit-command work`）；本报告的提交为其后的文档提交
- **FreeCut 固定上游**：`.tools/freecut-upstream`，commit `5ceeeb388eef5423640b7db157706274bf1b8165`（本地工作树有未提交修改，本次未触碰）

---

## 2. 当前研发状态总结

**一句话**：剪辑底座和"AI 能安全改时间线"的命令层已经真实可用，但**产品级的 AI 能力（真实模型接入、素材理解→自动成片→局部精修→写回时间线）尚未打通**，因此距离"可用产品原型 V0.1"仍缺最关键的一段。

具体到什么程度：

1. **底座成熟**：FreeCut 剪辑工作台（多轨时间线、预览、播放/拖动、分割/修剪/移动/删除、撤销重做、音量、保存与刷新恢复、MP4 导出）已在真实浏览器中通过自动化与负责人范围验收。
2. **自研命令层真实可用**：`workbench/` 实现了 `EditCommand/v1` 结构化命令 → 校验 → 规划 → 驱动 FreeCut 真实编辑动作 → 原子提交（`project.json` + `edit-state.json` + `oplog.jsonl`），并带修订号、幂等、项目锁、预写事务日志、torn-tail 隔离与 `recover` 子命令。已支持 8 种操作：`addClip`/`moveClip`/`splitClip`/`trimClip`/`removeClip`/`setVolume`/`addText`/`addTransition`。
3. **算法侧有存量**：后端存在素材理解、镜头切分、质量评价、成片编排等模块（Phase 02–06 成果），但**与工作台/命令层没有端到端串联**。
4. **AI 模型层不存在**：没有产品级模型接入层（无 provider 抽象、无 prompt 版本、无外发授权控制、无成本/超时治理）。所有"AI 自动剪辑"目前只能以离线算法脚本 + 结构化命令的方式表达。
5. **最大缺口**：`用户描述需求 → AI 生成剪辑方案 → 批量写入时间线 → 预览 → 局部精修` 这条**闭环的产品形态尚未存在**；命令层也只支持逐条命令，缺少原子批量与回滚。

---

## 3. 已完成的功能

| 功能 | 实现方式 | 代码路径 | 测试状态 | 验收状态 |
| --- | --- | --- | --- | --- |
| FreeCut 剪辑工作台 | 直接复用固定上游（React + Vite + mediabunny + ffmpeg 侧车） | `.tools/freecut-upstream/src/` | 真实 Chrome UI 自动化覆盖导入/播放/scrub/分割/修剪/Undo/Redo/音量/保存/刷新/导出 | `PASS_WITH_SCOPE`（负责人范围验收） |
| 视频素材导入 | 上游媒体引擎 | `.tools/freecut-upstream/src/` | 同上 | `PASS_WITH_SCOPE` |
| 时间线与多轨道 | 上游 timeline store | 同上 | 同上 | `PASS_WITH_SCOPE` |
| 播放与预览 | 上游预览器 | 同上 | 同上 | `PASS_WITH_SCOPE` |
| 手动剪辑（分割/修剪/移动/删除/音量） | 上游动作层，被命令层复用 | 上游 `src/` + `workbench/src/op-plans.mjs` | 单测 + 集成（R00.2.4 六种工具真实执行） | `TESTED`（人工验收待 T01 一并确认） |
| 撤销与重做 | 上游 UI `Ctrl+Z`；命令层自身不做 UI 撤销栈 | 上游 | UI 自动化覆盖 | `PASS_WITH_SCOPE` |
| 项目保存与重新打开 | 上游 `project.json` + 侧车 | 上游 + `workbench/src/state-store.mjs` | 集成 | `PASS_WITH_SCOPE` |
| 视频渲染与导出（MP4） | 上游导出链路（ffmpeg 侧车，主线程回退有记录） | 上游 + `scripts/r00_2_r1/render_change_verification.mjs` | ffprobe 4/4（1920×1080/30fps/170 帧/h264+aac）、PSNR 帧级对比 | `PASS_WITH_SCOPE` |
| `EditCommand/v1` 命令层（8 种操作） | 严格 zod 式手写校验 → planner → 上游 action → 原子提交 | `workbench/src/command-schema.mjs`、`op-plans.mjs`、`executor.mjs`、`freecut-bridge.mjs` | 单测 + 集成（历史记录 236/236；本机复现 BLOCKED，见 §9） | 工程 `DONE`，人工验收 `PENDING` |
| 原子提交与崩溃恢复 | JSONL ledger + 预写 journal + quarantine + 幂等重放 + 项目锁 + `recover` | `workbench/src/state-store.mjs`、`journal.mjs`、`idempotency.mjs`、`durable-fs.mjs`、`bin/coframe-recover.mjs` | 故障注入/真相修复类用例（部分受沙箱限制） | `TESTED` |
| 字幕与文本 | `addText` planner（overlay 轨 + 文本项） | `workbench/src/op-plans.mjs` | 单测 10/10 + 真实成片帧对比 | `IMPLEMENTED`，`PENDING_OWNER_ACCEPTANCE` |
| 转场 | `addTransition` planner（crossfade，两侧 handle 限制，跨切点居中） | `workbench/src/op-plans.mjs` | 同上（帧 42 PSNR 19.14 dB） | `IMPLEMENTED`，`PENDING_OWNER_ACCEPTANCE` |
| 音频处理 | 上游音量/轨道能力 + `setVolume` 命令 | 上游 + 命令层 | 集成 | `IMPLEMENTED` |
| 数据安全与异常恢复 | 项目锁、只读 state、PENDING owner 写入门禁、损坏 ledger 拒绝启动 | `workbench/src/` | 单测（corrupt-ledger-init 6/6、history-consistency 7/7 等） | `TESTED` |
| 多模态素材理解（算法） | 后端算法包（Phase 03–06 成果），离线可跑 | `backend/`、`algorithms/` | 历史阶段测试 | `IMPLEMENTED`（后端口径，未接入产品链路） |
| 镜头边界识别 / 质量评价 | 同上 | `algorithms/` | 历史阶段测试 | `IMPLEMENTED` |
| AI 自动成片（算法） | StoryOpt 等编排算法输出方案 | `algorithms/` | 历史阶段测试 | `IMPLEMENTED`（算法口径，未接工作台） |
| 跨设备时空对齐（算法） | 时间对齐算法包 | `algorithms/` | 历史阶段测试 | `IMPLEMENTED`（算法口径） |
| Android 移动端 | Kotlin/Compose/CameraX/Media3 原生骨架 | `android/` | 未见近期构建验证 | `IMPLEMENTED`（骨架，非 V0.1 必需） |

> 说明：`PASS_WITH_SCOPE` 表示"在负责人批准范围内通过"，**不等于阶段全量 PASS**；`TESTED` 表示自动化测试通过但未完成人工验收。

---

## 4. 正在开发的功能

严格说：**当前没有正在进行中的开发任务**。最近的开发单元 R00.2.5-T01 已完成工程实现，停在验收节点：

- **R00.2.5-T01：`addText` + `addTransition`**
  - 已完成：命令 schema、两个 planner、真实 FreeCut headless 执行、真实 ffprobe 与 PSNR 帧级验证、4 份真实 MP4 成片、契约文档、验收清单、证据索引。
  - 剩余工作：**负责人逐份观看 4 份 MP4 并填写验收记录**（`docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`）。
  - 当前阻断：无技术阻断，属"等待人工验收"。
  - 已知边界：命令层无 `removeTransition` planner（上游已有 `applyRemoveTransition`，2026-12-11 已更正文档）、无 `removeTrack`、文本不参与画面过渡、撤销后可能残留空 overlay 轨、关键字撤销不持久化。

---

## 5. 尚未开发的功能

### 5.1 V0.1 原型必需（P0）且未开发

| 功能 | 现状 | 影响 |
| --- | --- | --- |
| **AI 模型真实接入层** | `NOT_STARTED`。无 provider 抽象、无配置、无 prompt 版本管理、无外发授权与成本控制 | 没有它，"AI 理解素材并生成方案"只能靠离线脚本，无法成为产品 |
| **AI 局部精修** | `NOT_STARTED`。"改这里再短 2 秒"这类自然语言局部修改未实现 | 核心体验缺失 |
| **批量编辑（原子批量 + 全量回滚）** | `NOT_STARTED`。命令层只能逐条 apply | AI 生成整份方案时无法保证"要么全成、要么零残留" |
| **工作台 ↔ 后端 HTTP API** | `NOT_STARTED`。后端 11 组路由存在，但与命令层/工作台无契约串联 | 无法形成 B/S 产品形态 |

### 5.2 原型之后（P1–P3）

- 参考作品理解、多人协同、完整 Android 端、跨设备时空对齐产品化（算法已有，工程未接）。
- 质量预检、`setTransform`、`addEffect`、`removeTransition`/`removeTrack` 命令层补齐（P1，成本低）。
- 导出性能（音视频回退主线程，`R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01`，P2）。

---

## 6. 最新项目架构与技术栈

**技术栈（真实）**

| 层 | 技术 | 状态 |
| --- | --- | --- |
| 剪辑工作台 | FreeCut（React + Vite + TypeScript + mediabunny + ffmpeg 侧车） | 已集成，固定上游 `5ceeeb38` |
| 命令控制层 | Node.js ESM（`workbench/`，无框架） | 已实现，8 种操作 |
| 后端 | Python 3.12 + FastAPI + SQLAlchemy + Alembic + Pydantic（模块化单体） | 存量，未与命令层串联 |
| 数据库 | MySQL 8.x（迁移 `0001`→`0011_phase070`） | 存量 |
| 算法包 | Python（可独立运行，不读 MySQL/FastAPI/用户路径） | 存量 |
| 移动端 | Kotlin + Compose + CameraX + Media3 | 骨架 |
| 渲染 | FFmpeg/FFprobe 参数数组调用（禁止字符串拼接） | 已用 |

**关键数据流（已实现）**

```text
EditCommand/v1 JSON
  → command-schema.mjs 校验
  → op-plans.mjs 规划（生成上游 edit op 序列 + verify + inverse）
  → freecut-bridge 驱动 FreeCut headless 动作层
  → executor 原子提交 project.json + edit-state.json + oplog.jsonl
  → 上游导出 → 真实 MP4
```

**重要技术决策**

1. **唯一权威编辑状态**：FreeCut `project.json` 是唯一真相；`CoFrameTimeline/v1` 只是投影（ADR-014）。
2. **AI 只能走结构化命令**：AI 输出必须经版本化、可验证、可撤销的 `EditCommand/v1`，不得直接操作 UI store。
3. **不做无必要重构**：保留上游工作台，自研能力以"命令层 + 算法侧"外挂方式叠加。
4. **原型优先**：允许把工程优化、协同、移动端延期，但不得降低数据安全与真实运行要求。

**当前架构与未来规划的区别**：`docs/ARCHITECTURE.md` §9 明确列出"计划中但尚未实现"的部分（AI 模型层、任务编排、HTTP API、协同）。不要把计划架构当成已实现架构。

---

## 7. 本次工程清理结果

- **删除文件数量**：310 个（`.mypy_cache/` 18、`.ruff_cache/` 291、`.tools/__pycache__/` 1）
- **释放磁盘空间**：33.83 MB（清理前 138,183 文件 / 49,839.76 MB → 清理后 137,876 文件 / 49,805.94 MB）
- **清理文件类型**：静态检查与字节码缓存（全部可任意重建，且均未被 Git 跟踪）
- **保留的关键文件**：
  - 全部源码（`workbench/`、`backend/`、`algorithms/`、`android/`、`scripts/`）
  - FreeCut 上游与第三方许可、固定版本 `5ceeeb38`
  - `docs/coframe-v2/acceptance/` 全部验收证据与状态 JSON
  - `.tools/`（真实执行工作区、渲染产物、上游依赖 1.1 GB + dist 188 MB）
  - 根目录 8 个历史审阅 ZIP（约 20 MB，ARCHIVE：保留本地、不入库）
  - `.env`/`.env.test`（本地，未入库）、媒体素材目录、数据库
- **新增 Git 忽略规则**：`/*.zip`、`node_modules/`、`.pnpm-store/`、`*.tsbuildinfo`、`.eslintcache`
- **待负责人确认的文件**：① `.tools/freecut-upstream/node_modules`（1.1 GB）与 `dist`（188 MB）是否回收；② 根目录 8 个审阅 ZIP 是否移到仓库外归档；③ `docs.zip`（2026-11-30 文档快照）是否归档后删除。
- **清理后项目运行状态**：`node --version` = `v24.22.2`；`node workbench/bin/coframe-edit.mjs --help` exit 0；`tests/time.test.mjs` 10/10 PASS。**清理未引入任何回归**（未改源码/配置/锁文件/迁移/测试/证据）。

详见 `docs/maintenance/CLEANUP_REPORT.md`。

---

## 8. 本次文档更新结果

| 文档 | 类型 | 主要内容 |
| --- | --- | --- |
| `AGENTS.md` | 更新 | 状态块更新至 2026-12-11；新增 §2.1 原型优先策略、§2.2 文档映射、§9.1 多 Agent 长期协作要求（开发前必读 8 项、完成后必做 10 项）；接手协议 16 步 |
| `README.md` | 更新 | 修正过期阶段摘要（原写"R00.2/R01/Phase 08 均未授权"）；指向新文档入口 |
| `CHANGELOG.md` | 新增 | 未发布变更（本次）、2026-12-10 R00.2-R1、2026-12-09 命令层、2026-12-06 及以前阶段归档 |
| `docs/PROJECT_OVERVIEW.md` | 新增 | 背景、定位、目标用户、核心场景、最终目标、竞赛方向、功能边界、创新方向、底座与许可证、原型优先策略 |
| `docs/PROJECT_STATUS.md` | 新增 | 当前真实状态单一入口：阶段、授权、功能、测试（含 BLOCKED 说明）、人工验收、风险、运行命令、Git 基线 |
| `docs/FEATURE_MATRIX.md` | 新增 | 27 行功能矩阵（P0–P3 × 状态 × 路径 × 测试 × 验收 × 问题）+ 命令层缺口对照 |
| `docs/ROADMAP.md` | 新增 | MVP-01…MVP-05 / V0.1 / V0.2 / V0.3 / V1.0，映射既有 R00/Phase 阶段，不重复安排已完成工作 |
| `docs/NEXT_TASK.md` | 新增 | 下一任务建议 R00.2.5-T02 原子批量 `batchEdit`（**建议，非授权**） |
| `docs/AGENT_HANDOVER.md` | 新增 | 13 节跨 Agent 交接：一句话状态、策略、分支基线、已完成/未完成、关键决策、路径表、命令、风险、授权、下一步、接手检查 |
| `docs/DEVELOPMENT_GUIDELINES.md` | 新增 | 原型优先原则、代码/模块/接口/安全/AI 调用/错误处理/测试/Git/文档/多 Agent/阶段授权规范 |
| `docs/ARCHITECTURE.md` | 新增 | 当前真实架构摘要（含"AI 模型层尚不存在"）、两条已实现数据流、计划架构边界、依赖方向 |
| `docs/PROJECT_PROGRESS_REPORT.md` | 新增 | 本报告 |
| `docs/maintenance/CLEANUP_REPORT.md` | 新增 | 清理分类、实际删除、保留与忽略、忽略规则、清理前后统计、待确认项、影响评估 |
| `docs/maintenance/ENGINEERING_SYNC_20261211.md` | 新增 | 环境、运行性验证、自动化测试真实结果与 BLOCKED 原因、`removeTransition` 事实更正、复现命令 |
| `docs/agent/CURRENT_STATE.md` | 更新 | 新增 19:20 工程整理段；更正旧状态块中过期授权值；更正 `removeTransition` 边界表述 |
| `docs/agent/KNOWN_ISSUES.md` | 更新 | `T01-TRANSITION-UNDO-01`、T01 状态与 `removeTransition` 表述更正 |
| `docs/agent/TEST_ACCEPTANCE.md` | 更新 | 阶段状态表中 R00.2.5 由 `NOT_GRANTED` 更正为当前事实 |
| `docs/agent/TASKS.md`、`docs/agent/HANDOFF.md` | 更新 | 已知边界表述更正（上游已有 `removeTransition`，缺的是命令层 planner） |
| `docs/coframe-v2/t01-edit-command-contract.md` | 更新 | §1/§3.3 两处事实更正（附证据行号） |
| `docs/10-risk-register.md` | 更新 | `RISK-039` 证据列更正（风险保持 OPEN） |
| `.gitignore` | 更新 | 新增 5 条规则（见 §7） |

未创建重复文档；历史阶段报告、验收证据、审阅 ZIP、`PROJECT-HANDOFF.md` 均保持原样，仅作证据。

---

## 9. 测试与验收结果

- **实际执行的测试命令**
  - `node --version` → `v24.22.2`
  - `node workbench/bin/coframe-edit.mjs --help` → exit 0
  - `node --test --test-isolation=none tests/time.test.mjs`（工作目录 `workbench`）→ 10/10 PASS
  - 逐文件运行：`acceptance-closure` 15/15、`add-text-transition` 10/10、`command-schema` 8/8、`corrupt-ledger-init` 6/6、`history-consistency` 7/7、`idempotency` 12/12（断言全通过，退出码未取证）
  - 全量：`node --test --test-isolation=none "tests/**/*.test.mjs"` → **BLOCKED**（挂在 `journal.test.mjs` 子进程用例）
- **自动化测试通过数量**：本次可确证 PASS = 10 项（`time.test.mjs`）；另有 58 项断言通过但退出码未取证，**不计为 PASS**。
- **自动化测试失败数量**：`concurrency` 0/5、`fault-injection` 0/10、`edit-state-hash` 20/21。**原因已定位为环境与共享状态，不是本轮清理引入**：
  1. 沙箱禁止 Node `child_process` 管道 → `spawn EPERM`；
  2. `acceptance-closure` 等用例重置 `.tools/r00.2/workspace/projects/r002-itest/project.json`，导致 `edit-state-hash` 读到空 fixture（`AssertionError: fixture must contain a video item`，`workbench/tests/edit-state-hash.test.mjs:34`）。
- **未执行测试（NOT_RUN）**：后端 `pytest`（需 MySQL 8 + 依赖环境）、前端构建、类型检查、真实 Chrome 集成 `integration-t01.test.mjs`、FreeCut 全量 5,107 项（负责人已明确不重跑）、Android Gradle 构建。
- **构建结果**：未执行构建（上游 `dist` 已存在，本次未重建）；清理未影响既有构建产物。
- **项目启动结果**：命令层 CLI 可启动（exit 0）；未启动 Web 工作台与后端服务（需浏览器/数据库环境）。
- **核心功能验证结果**：未做 UI 级人工验证（本次任务不重放历史集成）。
- **人工验收状态**：R00.2.5-T01 = `PENDING_OWNER_ACCEPTANCE`；其余 = `OWNER_REVIEW_REQUIRED`。
- **与清理前对比**：清理只删除缓存，未改变跟踪文件（1,020 项不变），**未引入回归**；`236/236` 历史记录与本次 BLOCKED **不冲突**——前者产生于具备完整子进程权限的环境。

---

## 10. 已知问题与风险

### P0（核心阻断或数据安全）

| 编号 | 问题 | 是否影响 V0.1 |
| --- | --- | --- |
| P0-1 | **无产品级 AI 模型接入层**：无 provider 抽象、prompt 版本、外发授权、成本/超时治理 | **是**，AI 自动剪辑无法产品化 |
| P0-2 | **闭环未打通**：工作台/命令层与后端算法、HTTP API 之间无串联 | **是**，无法交付"描述需求→成片" |
| P0-3 | **缺原子批量命令**：AI 生成整份方案时无法"全成或零残留" | **是** |
| P0-4 | 浏览器编辑器不遵守项目锁：AI 与人工并发是"检测并拒绝"，不能宣称支持同时修改同一工程 | 是（需在 UI 明示） |
| P0-5 | 私人素材外发合规：当前无授权开关即不得向外部模型发送视频/音频/关键帧/转写/位置 | 是（设计约束，不是缺陷） |

### P1（主要功能问题）

- `T01-TRANSITION-UNDO-01`：命令层无 `removeTransition` planner（上游已有处理器）→ 过渡撤销只能 UI `Ctrl+Z`，`OPEN`。
- 无 `removeTrack`：撤销 `addText` 后残留空 overlay 轨。
- 命令层缺 `setTransform`、`addEffect`。
- 双路线映射（R00.1 ↔ Phase 08）仍为 `UNVERIFIED`（DEC-AGENT-003）。
- Phase 07.1 视觉验收未完成。

### P2（体验/性能）

- 导出音视频回退主线程（`R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01`），性能修复延期。
- 关键字撤销不持久化；文本/音频不参与画面过渡；同一切点仅允许一个过渡。
- 测试套件存在**顺序/状态依赖**（共享 `.tools` fixture），在干净机器上不必然通过 → 需按文件隔离或复原 fixture。

### P3（长期）

- 协同编辑、跨设备时空对齐产品化、Android 完整端、遗留 v1 侧车历史记录处置（`legacy-record-unverifiable`）。

> 风险台账 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1、RISK-039 **均保持 OPEN**，本次未关闭任何风险。

---

## 11. V0.1 原型完成度

**统计口径**：以 `docs/FEATURE_MATRIX.md` 中标记为 P0 的功能项为分母（共 **20 项**），按其当前状态归类；PASS_WITH_SCOPE 计入"已通过范围验收"，TESTED 计入"自动化通过但待人工验收"，IMPLEMENTED 只计入"已实现未验证"，NOT_STARTED 计入"未完成"。此口径衡量的是**功能项覆盖**，不代表工作量或成片质量。

- **已完成的原型必需功能（PASS_WITH_SCOPE，7 项）**：剪辑工作台、素材导入、时间线多轨、播放预览、撤销重做、项目保存重开、MP4 导出。
- **自动化通过但待人工验收（TESTED，4 项）**：手动剪辑、AI 编辑工具层、AI 命令执行机制、数据安全与异常恢复。
- **已实现未验证（IMPLEMENTED，5 项）**：字幕、转场、音频处理、多模态素材理解（后端）、AI 自动成片（后端口径）。
- **未完成（NOT_STARTED，4 项）**：AI 模型真实接入、AI 局部精修、批量编辑、工作台 ↔ 后端 HTTP API。
- **功能项覆盖率**：已通过范围验收 7/20 = **35%**；加上自动化通过 11/20 = **55%**；再加上"有实现但未验证" 16/20 = **80%**——但**最后 4 项恰好是闭环的关键环节**，所以体感完成度远低于 80%。

- **当前最关键的功能缺口**：AI 模型接入层 + 批量原子写入 + 后端 API 串联。
- **当前最大的开发阻断**：不是技术不可行，而是**授权与阶段门禁**——R00.2.5 只授权了 T01；T02（批量）及之后需负责人书面授权。
- **首版发布还需要完成的任务**：① 授权并实现 `batchEdit` 原子批量与回滚；② 建立 AI 模型接入层（含外发授权开关与成本控制）；③ AI 方案生成服务（算法 → `EditCommand/v1` 批量）；④ 工作台侧 HTTP API 串联；⑤ 局部精修（自然语言 → 局部命令）；⑥ 端到端验收（真实素材 → 成片）。

---

## 12. 下一阶段开发建议

- **推荐任务**：**R00.2.5-T02 —— 原子批量命令 `batchEdit`（全量回滚 + 幂等）**
- **推荐原因**：
  1. AI 生成的剪辑方案天然是"整份方案"，逐条 apply 无法保证一致性；
  2. 它是模型接入层与自动成片的**前置依赖**，越早补齐后面越省事；
  3. 上游动作层与现有 journal/幂等已具备，成本低、风险可控；
  4. 与 V0.1 闭环直接相关，不像 P1/P2 那样可延后。
- **前置条件**：负责人完成 R00.2.5-T01 的 4 份 MP4 验收；书面授权 T02；确认 T02 不扩大 `EditCommand/v1` 语义。
- **预计修改模块**：`workbench/src/command-schema.mjs`、`op-plans.mjs`、`executor.mjs`、`journal.mjs`、`workbench/tests/`、`docs/coframe-v2/`（契约与验收）。
- **预期交付物**：`batchEdit` 命令契约、原子批量执行 + 全量回滚、真实集成证据（≥12 条命令批量、失败零写盘零残留、幂等重放）、验收清单。
- **建议验收标准（PASS/FAIL）**：批量应用成功且时间线投影一致 → PASS；中途任一命令失败时磁盘零残留、可幂等重放 → PASS；出现部分写入或残留 → FAIL。
- **授权要求**：**需要负责人书面授权**（当前 `R00_2_5_REMAINING_SUBTASKS=NOT_GRANTED`）。

建议排期顺序（不按日期）：T02 批量 → 模型接入层（MVP-02）→ 后端↔工作台 API → 自动成片串联（MVP-04）→ 局部精修（MVP-05）→ V0.1。

---

## 13. GitHub 同步结果

- **提交记录（本次整理）**：
  - `80197e5` `chore: clean repository and synchronize development handover docs`
  - `39eb26e` `feat(workbench): land R00.2-R1 durability and R00.2.5-T01 edit-command work`
  - 另有本次报告与状态补记的文档提交（`git log -1` 可查）
- **最新代码 Commit SHA**：`39eb26e`
- **推送目标**：`origin` = `https://github.com/sjhoaidjaoi/coframe.git`，分支 `main`
- **推送状态**：**成功**。`git push` 输出 `3666415..39eb26e  main -> main`（首次在受限沙箱下失败于 `SEC_E_NO_CREDENTIALS`，以完整访问权限重试后成功；未使用强推，未改写历史）
- **远程分支核验结果**：本地 `origin/main` 已更新至 `39eb26e`，`git status -sb` 显示 `## main...origin/main`（无 ahead/behind）
- **当前工作区状态**：干净（`git status --porcelain` 无输出）

---

## 14. 需要 ChatGPT 或负责人决策的事项

1. **R00.2.5-T01 人工验收结论**：观看 4 份 MP4 后给出 `PASS` / `PASS_WITH_SCOPE` / `FAIL`；特别是过渡逆操作只能 UI `Ctrl+Z` 这一边界是否接受。
2. **是否授权 T02（batchEdit）**，以及是否同时授权 `setTransform`/`addEffect`/`removeTransition` planner（成本低、可一并做）。
3. **AI 模型接入方案的取向**：本地模型优先还是云端 API 优先？外发授权开关的默认值？成本上限与超时策略？——这决定 `docs/ARCHITECTURE.md` §5 的落地形态。
4. **后端与命令层的接口形态**：命令层内嵌到后端 Worker，还是独立服务 + HTTP？涉及项目锁与并发语义。
5. **算法侧复用边界**：现有后端算法（镜头切分/质量评价/成片编排）是直接产品化，还是先以"离线批量生成 `EditCommand`"方式桥接？后者更快、风险更低。
6. **测试环境整改**：是否投入一次"测试隔离整改"（消除共享 `.tools` fixture 的状态依赖、提供不依赖子进程的路径）？否则全量 PASS 在 CI 上不可复现。
7. **历史归档处置**：根目录 8 个审阅 ZIP 与 `docs.zip` 是否移到仓库外长期归档；`.tools/freecut-upstream/node_modules`(1.1 GB) 与 `dist`(188 MB) 是否回收。
8. **双路线映射**（R00.1 ↔ Phase 08，`UNVERIFIED`）是否正式裁定。
9. **Phase 07.1 视觉验收**是否继续推进，或按原型优先策略明确延期。

---

*本报告由真实代码、Git 提交、真实执行结果与负责人授权记录整理；未执行项一律标注 `NOT_RUN` / `BLOCKED`，未将计划功能写成已完成。*
