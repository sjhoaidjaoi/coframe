# MVP-02.1-R1 修复前后问题报告

日期：2026-12-13（Asia/Shanghai）
分支：`fix/mvp-02.1-provider-safety-r1`
基线 HEAD：`66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`
直接父提交：`728a9eebaa8353677268e88e33a27088ab179250`
任务书声明父提交：`a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`（实际为 HEAD~2；未 rebase/reset）
范围：只修复独立复核发现的 A–G；不重做 MVP-02.1，不进入 MVP-02.2，不合并 `main`。

> 结论：A–F 工程修复完成，G 状态同步完成；H 仍由负责人与独立审核人确认。
> `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，`REAL_MODEL_TEST=NOT_RUN`。

## 1. 修复前问题（复核确认）

| 编号 | 问题 | 风险 |
| --- | --- | --- |
| A | 缓存命中只比较 `sourceHash`/`schemaVersion`，未重新执行 `validateUnderstanding()`；`keyframesForProvider()` 直接 `path.resolve()`；Provider 用 `fs.readFileSync()` 读关键帧 | 篡改缓存可把 `../outside.jpg` 或外部文件带进外发请求；文档 `bytes` 可被伪造 |
| B | `assertExternalConsent()` 允许只授权部分 `dataTypes`，但 Provider 固定发送 keyframes + prompt | 授权范围小于实际外发字段，审计失真 |
| C | 模型只返回 `shotId + confidence` 也可能被接受并标记 `complete` | 缺字段被静默补齐，非法枚举被转 `unknown`，未分析镜头伪装成已分析 |
| D | Provider 只选前 `maxKeyframes` 张图，但 Prompt 列出全部镜头 | 模型可对没有发送图片的镜头生成语义；结果可能误标 `complete` |
| E | `attempted=true` 在请求真正发送前设置，部分失败也写 `occurredAt` | 未外发被记成已外发；超时/取消可能被误写成供应商成功接收 |
| F | 能力审计只覆盖 CoSense 实验与 workbench，未逐项核对 `algorithms/src/*` 与 Phase 03.6 Worker/API | 容易被误读为自主算法不存在；复用成本与双路径决策缺失 |
| G | 入口文档仍写 `R00_2_5_STAGE_STATUS=IN_PROGRESS_NOT_PASS`、`R2_1_R1_INDEPENDENT_REVIEW=BLOCKED_PENDING_R1_FIX` | 与负责人 2026-12-13 书面结论冲突 |

## 2. 修复后行为

### A. 缓存文档与关键帧路径安全

涉及：`workbench/src/understanding/store.mjs`、`media-analyzer.mjs`、`service.mjs`、`provider.mjs`。

- `loadLatestUnderstanding()` 读取 `analysis.json` 后立即执行 `validateUnderstanding()`；`relativePath`、`bytes`、`sha256` 任一被篡改都会 fail-closed。
- 新增 `resolveKeyframeFile()`（`store.mjs:197`）：词法路径包含 + `realpath` 真实包含 + 最终普通文件检查；拒绝符号链接、Junction/reparse point、目录、设备文件和越界路径。
- 新增 `readVerifiedKeyframe()`（`store.mjs:214`）：`lstat` 普通文件、实际大小 ≤ `maxImageBytes`、实际大小等于文档、读取后字节数复核、实际 SHA-256 等于文档；不只信文档字段。
- `resolveVerifiedKeyframe()`（`store.mjs:255`）在构建 Provider 帧描述时完成首次校验；Provider 的 `imageData()` 在发送前再次检查字节数/哈希/JPEG 魔数。
- `keyframesForProvider()`（`service.mjs:26`）统一走 `resolveVerifiedKeyframe()`，不再自行 `path.resolve()` + `readFileSync()`。
- `media-analyzer.mjs:233` 在本地结果落盘前也调用 `assertSafeKeyframeRelative()`，避免生成越界路径。

### B. 外发授权与实际请求一致

涉及：`provider.mjs`、`service.mjs`、`cli.mjs`。

- `REQUIRED_DATA_TYPES = ['keyframes','prompt']`；单视频视觉请求必须同时授权两者，否则 `EXTERNAL_CONSENT_REQUIRED`，不发送。
- `assertExternalConsent()` 返回规范化对象（`authorized/purpose/dataTypes/confirmedBy/confirmedAt`），`service` 把该对象传给 Provider，Provider 再次校验。
- Provider 在构造请求后比较 `actualDataTypes` 与授权 `dataTypes`；不完全一致即拒绝（`actual request fields do not match consent`）。
- 审计 `outbound.dataTypes` 记录真实字段；`dataTypes` 不再由调用方任意缩小。
- 默认 `COFRAME_EXTERNAL_MODEL_ENABLED=false` 仍有效；Key 只从环境读取，错误信息经 `redact()`。

### C. 模型语义响应严格验证

涉及：`contracts.mjs`、`provider.mjs`。

- `validateProviderOutput()` 要求每个 segment 显式包含：
  `shotId`、`description`、`scene`、`objects`、`actions`、`camera`、`creative`、`confidence`。
- `description` 可为 `null`；`scene.setting`/`camera.*` 必须显式枚举，`unknown` 是合法值；`objects`/`actions` 必须是数组；`creative` 必须含完整字段；`confidence` 必须是 `[0,1]`。
- 缺字段、非法枚举、重复 `shotId`、越界 offset、编造 `shotId` 一律拒绝；不做静默补齐，不把非法枚举转 `unknown`。
- `mergeSemanticResult()` 只合并模型实际返回的镜头；未返回镜头保持 `semanticSource='not_run'`，有缺失时 `semanticStatus='partial'`，全部返回才 `complete`。
- 全部字段显式 `unknown`/`null`/空数组时，按“明确的不确定”记录，`cameraMovement` 为空，不伪造确定语义。

### D. 只接受有视觉证据的镜头

涉及：`provider.mjs`、`contracts.mjs`、`service.mjs`。

- `selectKeyframes()` 先按 `timeMs`/`shotId` 稳定排序，再取首、尾与等距中间位置，保证全片时间覆盖且可重复。
- `buildPrompt(local, sentShotIds)` 只列实际发送的镜头。
- Provider 把 `sentShotIds` 作为 `allowedShotIds` 传给验证器；验证器拒绝没有发送图片的 `shotId`。
- 未发送镜头保持 `not_run`；部分发送/部分返回时 `partial`；`maxKeyframes` 严格生效。
- 单帧时序边界见 `MVP-02.1-SINGLE-FRAME-SEMANTIC-LIMITS.md`：不开发完整视频时序模型。

### E. 外发审计状态准确

涉及：`service.mjs`、`provider.mjs`、`contracts.mjs`。

状态机：

```text
NOT_STARTED -> PREPARED -> REQUEST_DISPATCHED -> RESPONSE_RECEIVED
                     \-> FAILED_BEFORE_DISPATCH
                                      \-> OUTCOME_UNKNOWN
```

- `PREPARED` 在配置/授权通过后设置；关键帧读取失败保持 `FAILED_BEFORE_DISPATCH` 或 `NOT_STARTED`，`occurredAt=null`。
- `onDispatch` 只在 `fetchImpl()` 真正被调用后触发；同步失败不算已发送。
- 只有响应成功解析并验证后才 `RESPONSE_RECEIVED`；派发后超时/取消/网络错误为 `OUTCOME_UNKNOWN`，不声称供应商已接收。
- 失败文档仍保存本地结果与失败语义，不删除历史审计；`saveUnderstanding()` 重新验证后落盘。

### F. Phase 03 算法复用审计

- `MVP-02.1-EXISTING-CAPABILITIES-AUDIT.md` 新增第 7 节，逐项确认 CoShot/CoKey/CoQuality/CoAudio/CoSense 源码、契约、测试、真实数据证据、Phase 03.6 Worker/API 集成与 Phase 03.5 ASR。
- 明确“算法存在”“生产后端已集成”“当前 Node 工作台不能直接调用”是三个不同事实；不把自主算法描述为不存在。
- 结论：R1 不迁移 Phase 03.6 后端，保留 workbench FFmpeg 轻量路径与 Python 生产路径双轨；MVP-03 再评估版本化 JSON 适配层。

### G. 阶段状态与负责人授权同步

- `AGENTS.md`、`docs/PROJECT_STATUS.md`、`docs/agent/CURRENT_STATE.md`、`docs/agent/HANDOFF.md`、
  `docs/AGENT_HANDOVER.md`、`docs/PROJECT_PROGRESS_REPORT.md`、`docs/FEATURE_MATRIX.md`、
  `docs/NEXT_TASK.md`、`docs/agent/TASKS.md`、`docs/agent/KNOWN_ISSUES.md`、
  `docs/agent/TEST_ACCEPTANCE.md`、`CHANGELOG.md` 与状态 JSON 已同步。
- 正式签收：`docs/coframe-v2/acceptance/MVP-02.1-R1-owner-signoff.md`。
- 状态：`R00_2_5_STAGE_STATUS=PASS_WITH_SCOPE`、`R2_1_R1_INDEPENDENT_REVIEW=PASS_WITH_SCOPE`、
  `MVP_02=AUTHORIZED`、`MVP_02_1=IN_PROGRESS_NOT_PASS`、
  `MVP_02_1_D_REAL_MODEL=BLOCKED_PENDING_OWNER_MODEL_DECISION`、`REAL_MODEL_TEST=NOT_RUN`、
  `MVP_02_2_AND_LATER=NOT_GRANTED`、`MAIN_MERGE=NOT_GRANTED`。
- 历史报告原始结论、历史 OPEN 风险与 `HEBTU-Campus-V1=DATASET_BLOCKED` 保留，未关闭。

## 3. A–H 定向结果

| 组 | 用例 | 结果 | 说明 |
| --- | --- | --- | --- |
| A01 | 缓存 `relativePath=../outside.jpg` | PASS | 缓存重验拒绝 |
| A02 | 关键帧路径指向工作区外 | PASS | 词法/真实路径双检 |
| A03 | 目录内符号链接指向外部 JPEG | PASS | 权威全量运行创建真实符号链接并通过；受限沙箱下不可创建，正式结果以全量日志为准 |
| A04 | Junction/reparse point 指向外部目录 | PASS | Windows 真实 Junction 反例 |
| A05 | 实际文件超限、文档 bytes 被改小 | PASS | 以实际 `stat.size` 拒绝 |
| A06 | 实际 SHA-256 与文档不一致 | PASS | 读取后重算拒绝 |
| A07 | 恶意缓存导致 Mock Provider 收到外部 JPEG | PASS | 外部文件未读取/未发送，Fetch 0 次 |
| A08 | 正常缓存仍命中 | PASS | 不误伤合法缓存 |
| A09 | 正常关键帧仍可读 | PASS | 不误伤合法帧 |
| B01 | 只授权 prompt | PASS | `EXTERNAL_CONSENT_REQUIRED`，Fetch 0 |
| B02 | 只授权 keyframes | PASS | 同上 |
| B03 | 完整授权构造 Mock 请求 | PASS | 只发 keyframes + prompt |
| B04 | 配置允许范围不足 | PASS | 拒绝 |
| B05 | 未授权 Fetch 次数 | PASS | 0 |
| B06 | 授权字段与实际请求不一致 | PASS | 拒绝 |
| B07 | API Key 不出现在日志/错误 | PASS | 错误脱敏 |
| B08 | 取消后不重试 | PASS | 取消不重试 |
| B09 | 默认外发关闭 | PASS | `EXTERNAL_MODEL_DISABLED` |
| C01 | 只有 shotId + confidence | PASS | 缺 scene 拒绝 |
| C02 | 缺 scene | PASS | 拒绝 |
| C03 | 缺 camera | PASS | 拒绝 |
| C04 | 缺 objects/actions | PASS | 拒绝 |
| C05 | 非法枚举 | PASS | 拒绝，不转 unknown |
| C06 | 显式 unknown | PASS | 接受 |
| C07 | 部分镜头返回 | PASS | `partial`，未返回镜头 `not_run` |
| C08 | 全部镜头完整结构 | PASS | `complete` |
| C09 | 全部字段显式 unknown | PASS | 不确定记录，不伪造语义 |
| D01 | 未发送 shotId 返回 | PASS | 拒绝 |
| D02 | 部分关键帧 | PASS | 剩余镜头 `not_run`，`partial` |
| D03 | 全片时间覆盖 | PASS | 首/尾选中 |
| D04 | 选择可重复 | PASS | 稳定排序 |
| D05 | maxKeyframes 限制 | PASS | 1/4 上限验证 |
| E01 | 关键帧读取失败 | PASS | `FAILED_BEFORE_DISPATCH`，`occurredAt=null` |
| E02 | 授权失败 | PASS | `NOT_STARTED`，Fetch 0 |
| E03 | 派发后超时 | PASS | `OUTCOME_UNKNOWN` |
| E04 | 成功响应 | PASS | `RESPONSE_RECEIVED` |
| E05 | 取消 | PASS | 不伪造成功 |
| F | 算法复用审计修订 | DONE | 第 7 节，源码/测试/证据/成本/双路径 |
| G | 状态与签收同步 | DONE | 12 个入口文档 + 2 个状态/签收文件 |
| H | 独立审核 | PENDING | 等待负责人与 ChatGPT；本任务不自行宣布阶段 PASS |

## 4. 回归与证据

- 原 345 项全部保留；新增 37 项，共 **382/382 PASS，0 fail，0 cancelled，0 skip，0 not-run，exit 0**。
- 全量命令：`cd workbench && npm test`；日志：
  `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- 环境：Node `v24.22.2`、npm `11.19.1`、Windows NT `10.0.26300.0`；
  开始 `2026-12-13T17:07:05.955+08:00`，结束 `2026-12-13T17:10:20.353+08:00`，duration `192778.0194 ms`。
- 所有 Provider 用例只使用 Mock Fetch/本地测试服务；未设置真实 API Key，未调用真实模型，未外发视频/音频/用户关键帧。
- 第一次 `npm test` 在 DSH 受限沙箱内因 Node 命名管道被拒而未进入测试；权威全量运行使用 danger-full-access，
  因此 A03 能创建真实符号链接；未跳过、未弱化、未用 mock 文件系统替代。
- `git diff --check`：**PASS（exit 0）**，日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/git-diff-check.log`。
- `pwsh -NoProfile -File scripts/check_docs.ps1`：**FAIL（exit 1）**，只剩 3 条历史 `BROKEN_LINK`：
  `docs/algorithms/phase-03/coshot-baseline-failures.md`（2 次）与 `coshot-data-experiment.md`
  指向根目录 `phase-03-1-1-5-r1-acceptance.zip`；归档实际位于 `.tools/phase-03-1-2-0-acceptance/...`。
  这些文件在 HEAD 中即未改动（`git diff --name-only -- docs/algorithms` 为空），属于历史链接债；
  本轮不修改历史报告原文，R1 新增文档本身无失败项。日志
  `docs/coframe-v2/evidence/MVP-02.1-R1/logs/check-docs.log`。

## 5. 保留限制（不得在验收中省略）

1. `MVP-02.1-D` 仍 `BLOCKED_PENDING_OWNER_MODEL_DECISION`；真实模型未接入。
2. 单帧无法证明动作连续性、摄像机运动、离屏事件；当前契约允许显式 `unknown`，但**没有**时序证据强制门禁，
   属于已知限制而非已解决能力。
3. 缓存/关键帧的父目录并发替换仍存在理论 TOCTOU 窗口（P3）；本轮以 `realpath` + 读取时复核缩小，不宣称消除。
4. 外发授权仍是逐次 CLI consent，未做持久化签名 consent 文件。
5. `HEBTU-Campus-V1` 仍 `DATASET_BLOCKED`；历史 OPEN 风险未关闭。
6. 阶段 PASS 只能由负责人书面确认；本报告不构成阶段 PASS。
