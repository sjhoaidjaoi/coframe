# CoFrame 已知问题与技术债务

更新日期：2026-12-13（MVP-02.1-R2 缓存身份与重复分析修复；真实模型阶段阻塞）

## 000R2. 2026-12-13 MVP-02.1-R2 缺陷变化

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `MVP021R2-CACHE-IDENTITY-01` | P0 | 缓存命中只比较 `sourceHash`/`schemaVersion`，未绑定当前 `projectId/assetId`；manifest 也未校验身份与预期 analysis 路径，可能读取其他项目素材 | **FIXED**：document/manifest 身份校验 + 预期路径校验 + 可信身份关键帧解析；A10–A15 覆盖 |
| `MVP021R2-DUP-EVIDENCE-01` | P0 | 模型证据 ID 固定为 `ev-model-<shotId>`，第二次语义分析产生重复 ID，契约验证失败 | **FIXED**：证据 ID 按本次 `requestId` 派生；合并前剔除旧 `model_observation`；B10–B14 覆盖 |
| `MVP021R2-A07-COUNTER-01` | P1 | A07 的 `fetchCount` 未在真实 Mock Fetch 入口累加，永远为 0，不能作为安全证据 | **FIXED**：真实入口计数 + 发送图片来源/哈希校验 |
| `MVP021R2-DOC-BROKEN-LINKS-01` | P3 | `check_docs.ps1` 仍有 3 条 Phase 03 历史 ZIP 断链；基线 `66e29e4` 为 18 条，当前无新增 | OPEN（历史文档债，不修改历史验收结论，不伪造 PASS） |

以上不关闭任何 R00.2.5 历史风险；`LOCAL_TRUSTED_OPERATOR_ONLY`、`DATASET_BLOCKED`、KEYLOSS/CRASH/TOCTOU 等原状态不变。

## 000R1. 2026-12-13 MVP-02.1-R1 缺陷变化与未关闭边界

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `MVP021R1-CACHE-CONTRACT-01` | P0 | 缓存命中曾只校验 `sourceHash`/`schemaVersion`，被篡改的 `analysis.json` 可绕过完整契约 | **FIXED**：命中后重新 `validateUnderstanding()`；A01/A05/A06 覆盖 |
| `MVP021R1-KEYFRAME-PATH-01` | P0 | 关键帧路径曾直接 `path.resolve()`，Provider 用 `readFileSync()` 直接读取，没有真实路径包含/链接/大小/SHA-256 复核 | **FIXED**：`resolveKeyframeFile()` 词法+realpath 包含、链接/Junction/普通文件/大小检查；Provider 读取前再次 realpath/lstat，打开后 fstat + 实际 SHA-256 + 字节上限；A02–A06 覆盖 |
| `MVP021R1-CONSENT-SCOPE-01` | P0 | 允许部分 dataTypes 授权，但 Provider 固定发送 keyframes+prompt，授权范围与实际请求可不一致 | **FIXED**：必须同时授权 `keyframes` + `prompt`；授权规范化传入 Provider 二次校验；B01–B09 覆盖 |
| `MVP021R1-SEMANTIC-PARTIAL-01` | P0 | 模型只返回 shotId+confidence 也可能被标记 complete；缺字段/非法枚举被静默补齐 | **FIXED**：完整版本化字段强制，显式 unknown/null 允许；缺失/非法/未返回镜头不得 complete；C01–C09 覆盖 |
| `MVP021R1-UNSENT-SHOT-01` | P0 | Prompt 列出全部镜头，模型可对未发送图片的镜头返回语义结果 | **FIXED**：全时长确定性关键帧覆盖，Prompt 只含实际发送镜头；只接受实际发送过视觉证据的 shotId；D01–D05 覆盖 |
| `MVP021R1-AUDIT-STATE-01` | P0 | `attempted=true` 在真正发送前设置，可能把读取失败/授权失败记录成已外发 | **FIXED**：六态外发状态；只有响应到达才 `RESPONSE_RECEIVED`；E01–E05 覆盖 |
| `MVP021R1-PARENT-RACE-01` | P3 | 关键帧 realpath/lstat 校验与最终 `open` 之间仍有同账户父目录/最终组件交换窗口；当前未使用 `O_NOFOLLOW`，只靠打开后 fstat + 哈希 + 大小复核 | OPEN（接受，同账户本地信任边界；需独立账户/OS 隔离才能关闭） |
| `MVP021R1-SINGLE-FRAME-01` | P2 | 单张静态关键帧不能可靠证明动作连续性/摄像机运动；相关字段只能显式 unknown 或低置信度 | OPEN（按设计边界记录，见单帧语义说明；不擅自开发时序模型） |
| `MVP021R1-CONSENT-PERSIST-01` | P1 | 仍无项目级签名 consent 文件，外发授权是逐次 CLI 参数 + 环境门禁；无法证明长期授权 | OPEN（沿用 `MVP021-CONSENT-01` 边界） |
| `MVP021R1-A03-SANDBOX-01` | P3 | A03 真实符号链接用例在 DSH 受限沙箱下因禁止创建链接而 skip；正式全量在授权环境真实创建并通过 | CLOSED（环境约束，非产品缺陷；正式日志 0 skip） |

以上不关闭任何 R00.2.5 历史风险；`LOCAL_TRUSTED_OPERATOR_ONLY`、`DATASET_BLOCKED`、KEYLOSS/CRASH/TOCTOU 等原状态不变。

## 000MVP. 2026-12-13 MVP-02.1 新边界与未关闭项

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `MVP021-REAL-MODEL-01` | P0 | 没有负责人批准的模型供应商、模型 ID、端点、专用 Key 与授权素材；D 阶段不能发真实请求，`REAL_MODEL_TEST=NOT_RUN` | **BLOCKED**（等待负责人） |
| `MVP021-CONSENT-01` | P1 | 外发授权是逐次 CLI 确认（`--external --consent-purpose` + 环境门禁），没有持久化签名 `consent.json`；无法证明“项目级长期授权” | OPEN（已记录为本轮边界） |
| `MVP021-SEMANTIC-LOCAL-01` | P1 | 默认本地分析只给镜头/关键帧/质量/音频，`semanticStatus=not_run`、`confidence=0`；不把 ImageNet top-5 或 MobileNet 嵌入当语义理解 | OPEN（依赖 D） |
| `MVP021-ASR-01` | P2 | 本地 Whisper/whisper.cpp 未版本化接入；`audioSummary.asrStatus=not_run`，不伪造转写 | OPEN |
| `MVP021-TIMELINE-LINK-01` | P2 | 工作台只展示素材时间/镜头区间，未与 FreeCut 时间线联动定位；本轮禁止自动改时间线 | OPEN（按范围延期） |
| `MVP021-SANDBOX-TEST-01` | P3 | 完整套件含真实 Chrome，DSH 文件沙箱下会 EPERM；必须在受控非沙箱环境执行，不能据此判定产品失败 | OPEN（环境约束已记录） |
| `MVP021-VFR-LONG-01` | P2 | 4K/VFR/超长视频未压测；仅验证 320x180/竖屏/无音轨/异帧率/损坏/空文件等合成样本 | OPEN |

以上不是 R00.2.5 历史风险的关闭或降级；`LOCAL_TRUSTED_OPERATOR_ONLY`、`DATASET_BLOCKED`、KEYLOSS/CRASH/TOCTOU 等原状态不变。

## 000R2.1R1. 2026-12-13 R00.2.5-T02-R2.1-R1 缺陷变化

| ID | 问题 | 状态 | 处理 / 后续 |
| --- | --- | --- | --- |
| T02-R2.1R1-COFRAME-PARENT-01 | `buildRecoveryPlan()` 未验证 `projects/<id>/coframe/` 自身：coframe 为 Junction/目录符号链接时，所有子文件被记录为 missing，而恢复写入仍可能跟随父目录写出项目外部 | **FIXED**（2026-12-13） | `assertPlanDirectoryPath()` 显式校验 coframe 自身与祖先链：符号链接/Junction/非目录/realpath 不一致 → `RECOVERY_PLAN_UNSAFE`；`readPlanFile()`/`listPlanDirectory()` 同样先校验祖先；coframe 缺失且祖先安全时保留 missing 语义；A13–A18（含真实 executor 零外部写入）覆盖 |
| T02-R2.1R1-KEY-DANGLING-01 | `writeOwnerKey()` 用 `existsSync()` 判断最终文件是否为链接；dangling symlink 使 existsSync=false，随后 `writeFileSync()` 可跟随链接写入仓库内部 | **FIXED**（2026-12-13） | 最终组件始终 `lstat`：链接（含 dangling）、非普通文件一律拒绝；`loadOwnerKey()` 同规则；mkdir 前后各检查一次，缺失时 `wx` 独占创建；C08/C09 覆盖，拒绝后仓库内不产生 key 文件 |
| T02-R2.1R1-ANCESTOR-TOCTOU-02 | 祖先链检查与真正 open/write 之间仍存在同一账户竞争窗口；锁内重算计划之后的非合作写入也不在本补丁范围 | **OPEN（接受）** | 属 `LOCAL_TRUSTED_OPERATOR_ONLY` 边界；执行恢复前必须关闭工作台项目编辑并确认无非合作写入者；需独立账户/OS 隔离才能关闭 |

## 000R2.1. 2026-12-13 R00.2.5-T02-R2.1 缺陷变化

| ID | 问题 | 状态 | 处理 / 后续 |
| --- | --- | --- | --- |
| T02-R2.1-PLAN-01 | R2 计划未覆盖 `legacy-migration-pending.json`、`legacy-migration-report.json`、`legacy-backups/`，签发后改动这些输入旧授权仍可能有效 | **FIXED**（2026-12-13） | `coframe.recovery-plan/v2` 覆盖全部恢复输入（存在性/类型/大小/SHA-256、journal 与备份集合），锁内重算，变化即拒绝；A01–A12 覆盖 |
| T02-R2.1-AUDIT-01 | `#appendRecoveryAuditSafely()` 吞掉异常，started 失败仍可能执行恢复；succeeded 失败可被当普通成功 | **FIXED**（2026-12-13） | started 严格持久化，失败抛 `RECOVERY_AUDIT_FAILED` 且不调用 reconcile/loadEditState；succeeded 失败返回 `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`；B01–B09（8 个测试，B01/B03 合并）覆盖 |
| T02-R2.1-KEYPATH-01 | `path.resolve()` 不解析父目录链接，Junction 可把 Owner Key 实际落点放进仓库而词法检查通过 | **FIXED**（2026-12-13） | repoRoot/目标均 realpath，检查最终文件与最近存在祖先，拒绝链接/非普通文件，Windows 小写比较；C01–C07（7 个测试）覆盖 |
| T02-R2.1-WS-01 | `normalizeWorkspace()` 名为 realpath 实为 `path.resolve()`，同一 workspace 可用路径别名绕过绑定 | **FIXED**（2026-12-13） | 统一 realpath + Windows 小写，plan/grant/verify/audit 共用 |
| T02-R2-ACL-01 | 同账户进程仍可读取 owner key | **OPEN（接受）** | 仍为 `LOCAL_TRUSTED_OPERATOR_ONLY`；R2.1 只修路径绕过，不宣称 OS 级隔离 |
| T02-R2-KEYLOSS-01 | owner key 丢失后无法再签发恢复授权 | **OPEN（接受）** | 恢复备份是负责人操作责任；未关闭 |
| T02-R2-CRASH-DURING-RECOVER-01 | 恢复中崩溃需重新签发授权（nonce 已消费） | **OPEN（接受）** | R2.1 的 started 失败也会消费 nonce；有意为之，不允许无审计恢复 |
| T02-R2.1-TOCTOU-01 | Owner Key 检查与 open/write 之间仍有同账户竞争窗口 | **OPEN（接受）** | 属于 `LOCAL_TRUSTED_OPERATOR_ONLY` 边界；需独立账户/OS 隔离才能关闭 |

## 000R2H. 2026-12-12 R00.2.5-T02-R2 缺陷变化（历史快照）

| ID | 问题 | 状态 | 处理 / 后续 |
| --- | --- | --- | --- |
| T02-R2-RECOVER-FIXED-01 | 固定确认字符串 `RESTORE-VERIFIED-HISTORY` 曾被当作人工授权凭据；AI CLI 可调用 `recover`（`migrate` 被映射为 `recover`） | **FIXED**（2026-12-12） | 删除该字符串；AI CLI `recover`/`migrate` 在规划/加锁前 fail-closed；`migrate` 明确拒绝；恢复只经 owner 控制台 HMAC 一次性授权（plan 摘要 + workspace/projectId/action/nonce/TTL），审计追加 |
| T02-R2-ACL-01 | 同账户进程（含 Codex）在 OS 层面仍可读取 owner key；用户目录 `Everyone` 显式 FullControl，桌面继承 FullControl，仓库有 `CodexSandboxUsers:Modify` | **OPEN（接受）** | 记录为 `LOCAL_TRUSTED_OPERATOR_ONLY`；`.coframe` 目录尚未创建，未验证受保护 DACL；生产级隔离需独立账户/服务或 DPAPI+生物识别，列入 MVP-02 前置评估 |
| T02-R2-KEYLOSS-01 | owner key 丢失后无法再签发恢复授权；`recovery-nonces.jsonl` 中未消费的旧 nonce 也因签名密钥缺失而不可用 | **OPEN（接受）** | 文档写明恢复备份责任；丢失时由负责人重建 key 并人工核对 journal |
| T02-R2-CRASH-DURING-RECOVER-01 | 恢复过程中再次崩溃时需重新签发授权（nonce 已消费） | **OPEN（接受）** | 恢复审计会记录失败；重跑 recover 重新签发即可，不影响幂等编辑重放 |

历史条目（2026-12-11 及更早）保持原样，不删除、不改写。

## 000. 2026-12-11 22:20 R00.2.5-T02-R1 边界与已解决缺陷

以下条目更新或取代 20:55 段同 ID 记录；`T02-NO-WRITE-MUTEX-01`、`T02-LOCK-UI-01`、
`T02-RANGE-LOCK-DRIFT-01`、`T02-MOVECLIP-OVERLAP-01` 仍 OPEN，内容不变，不在本表重复。

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `T02-AUTH-MATERIAL-DROP-01` | P1 | R1 接入信任边界时的真实缺陷：锁命令在命令规范化/计划转换中丢失授权材料，真实 owner 锁定被误判为无授权而失败（`LOCK_REQUIRES_HUMAN` / `OWNER_GRANT_REQUIRED`）。修复为显式保留 `ownerGrant` 并统一由 `authorizeCommand` 判定，`trusted-authority.test.mjs` 8 项回归覆盖。按已解决缺陷记录，不计为成果 | CLOSED（2026-12-11，有回归测试） |
| `T02-DATASET-BLOCKED-01` | P1 | HEBTU-Campus-V1 收到 5 份负责人真实原件，合计 389.26 s；全部低于 1920×1080（4 份 1280×720、1 份 960×544），3 份带第三方抖音水印；8 份要求中 0 份达标入库。5 份 720p 成片只能作本地功能验收。解阻需负责人书面决定：接受 720p 例外，或补 ≥8 段干净 1080p 校园素材 | BLOCKED（待负责人决定） |
| `T02-LOCKRACE-FLAKY-01` | P3 | `lock-race.test.mjs` 的 “two reclaimers cannot both move the same stale lock” 在 22:11 全量运行中失败：竞争者脚本用 `''` 拼接行，新增 `//` 注释吞掉后续程序导致双方均 ACQUIRED；已改为换行拼接 + 就绪屏障，未削弱断言。属时序敏感测试，间歇风险保留 | OPEN |
| `T02-OWNER-KEY-TRUST-01` | P2 | 信任假设：本机持有 0600 私钥的 owner 控制台即操作者，AI 入口永远拿不到密钥；当前无远程调用面。未来 HTTP API 必须在服务端绑定角色并重新评估密钥托管，不得信任请求体中的身份 | OPEN（已接受的架构假设） |

- 真实进程崩溃恢复已用真实子进程验证（`--fault-at after-journal --fault-mode exit`，exit 137 → 新进程 recover）：
  无半批、幂等重放一次、LockSet 可读、重启后锁定仍生效；不构成“崩溃问题已全部解决”的结论。
- 批回滚证据以字节级 `project.json` 相等 + 业务状态相等为准；失败审计 journal 允许保留，禁止删除合法 journal 伪造零残留。
- 仍开放：命令层无 `removeTransition`/`removeTrack`；`moveClip` 不校验重叠；浏览器人工编辑不持项目锁（互斥为 MVP-05 硬前置）；
  无锁定 UI；worker 导出路径未验证；720p 画布限制。

## 000. 2026-12-11 20:55 R00.2.5-T02 新增边界（历史，R1 段已更新同 ID 条目）

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `T02-NO-WRITE-MUTEX-01` | P1 | 浏览器工作台人工编辑不持有项目锁；AI 批次只靠"提交前 revision + 权威 hash 复核"缩小竞态窗口，无法消除。AI 与人工同时写入必须互斥或等价机制，是 MVP-05 的**硬前置要求**，当前不得宣称已解决并发 | OPEN |
| `T02-LOCK-UI-01` | P2 | 锁定只有命令层与持久化（`lockItems`/`unlockItems`、`edit-state.json.locks`），无锁定按钮、锁定高亮、自然语言解锁；按任务书留到 MVP-05 | OPEN |
| `T02-RANGE-LOCK-DRIFT-01` | P2 | 时间范围锁绑定的是 `trackId + startFrame..endFrame` 坐标，不是片段身份；人工在编辑器里拖走片段后锁定区域与内容会脱钩 | OPEN |
| `T02-MOVECLIP-OVERLAP-01` | P2 | `moveClip` 不校验片段重叠（既有执行器与上游行为，T02 未改变；`addClip` 有校验）。批量里连续 move 可能产生重叠时间线 | OPEN |
| `T02-DATASET-BLOCKED-01` | P1 | HEBTU-Campus-V1 已入库 0 段：5 条候选均 `UNKNOWN` 授权、未购买、未下载，本机无外网；E-01..E-05 高清验收成片 `BLOCKED`。解阻需负责人采购/申请官方素材/实拍 | BLOCKED |
| `T02-LOCKRACE-FLAKY-01` | P3 | 单进程并行运行全量测试时 `workbench/tests/lock-race.test.mjs` 的 "two reclaimers cannot both move the same stale lock" 曾失败 1 次；单文件 5/5 与随后全量 249/249 通过。属时序敏感测试，未改动断言 | OPEN |

其余 T02 记录（写入验收文档）：批次上限 200、禁止嵌套、禁止夹带锁命令；`batchId` 与 `commandId` 的三种复用语义；锁定不会因批次失败/重启丢失。

## 000. 2026-12-11 18:51 R00.2.5-T01 新增边界（已登记，非本轮修复）

权威登记 `docs/acceptance/phase-03-1-2-4-deferred-issues.json` 由 160 条增至 **162 条**
（`P0=0 / P1=86 / P2=65 / P3=11`；`OPEN` 21）。新增：

| ID | 级别 | 内容 | 状态 |
| --- | --- | --- | --- |
| `T01-TRANSITION-UNDO-01` | P2 | **命令层无 `removeTransition` planner**（上游 `edit-ops.ts:199-205,461` 已有 `applyRemoveTransition`；`op-plans.mjs` 的 `PLANNERS` 未注册），故 `removeTransition` 返回 `UNSUPPORTED_OPERATION`，过渡撤销只能 UI `Ctrl+Z`。2026-12-11 已更正“上游无此能力”的错误表述 | OPEN |
| `T01-OBSOLETE-OVERLAY-01` | P3 | 上游无 `removeTrack`，撤销 `addText` 后空 overlay 轨残留 | OPEN |

其余 T01 已知边界（不单独立项，写入验收记录 §4）：关键字撤销不持久化（承接 R00.2-R1 addendum）；文本/音频不参与画面过渡；过渡跨切点居中、受两侧 handle 限制；同一对片段仅允许一个过渡。以上均**不影响** T01 已声明范围的工程结论，但负责人验收时需知悉。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；缺少完整记录的人工验收项列为负责人批准延期（P-1..P-6），不伪造 PASS。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：仅覆盖已授权范围，不含 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- R00.2.5-T01（addText + addTransition）已授权，工程状态 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`（2026-12-11 18:50 更新；本行早先写作 `IN_PROGRESS`，属当时快照）；R00.2.5 阶段状态 `IN_PROGRESS_NOT_PASS`，其余子任务 `NOT_GRANTED`。
- **本文件风险台账不因收口关闭**：D-1..D-6、RISK-18-R1、RISK-19、RISK-20-R1、RISK-21-R1、RISK-23-R1 均保持 OPEN，处置与证据引用见 `docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md` 第 5 节。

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

## 0. 本轮追加（2026-12-10，R00.2-R1 第二轮）

权威登记现为 **160 条**：`P0=0 / P1=86 / P2=64 / P3=10`。
本轮新增 6 条 P1（`R00.2-R1-SR-A01`、`-A02`、`-A03`、`-B01`、`-C01`、`-C02`），状态 `CLOSED`，
每条含生产代码路径、回归测试路径与本次运行日志。登记脚本
`scripts/r00_2_r1/register_second_review_repairs.mjs`（幂等追加）。

复核结果（`reaudit_p1_registry.mjs`）：`registryConsistent=true`、
`closedWithoutEvidenceCount=0`、`closedWithUnresolvedDeclaredPathsCount=0`；
P1 总数 86 = 原始 71 + 定向修复 15（上一轮 `R1-FIX-*` 9 + 本轮 `R00.2-R1-SR-*` 6）；
原始 71 条状态未变：`CLOSED 64 / DEFERRED_NOT_CLOSED 5 / OPEN 1 / OPEN_PLANNED 1`。

本轮**新发现、未修复、需负责人决定**的风险（详见
[R00.2-R1-final-risk-register.md](../coframe-v2/acceptance/R00.2-R1-final-risk-register.md)）：

| ID | 简述 | 状态 |
| --- | --- | --- |
| RISK-18 | 路径包含判定依赖 `isSymbolicLink()`；Windows junction 在文件系统虚拟化环境下不被识别，可越界写入（正常 Windows 语义下会被 `SYMLINK_REJECTED` 正确拒绝）。建议下一轮改用 `fs.realpathSync` 包含性比较 | PENDING_MANUAL（下一轮第一优先加固项） |
| RISK-19 | A01 的 `recoveryUnverified` 门禁单向粘性，无自动/人工解除接口 | DEFERRED |
| RISK-20 | A01 历史交叉校验窗口为 200 条（`APPLIED_HISTORY_LIMIT`），ledger 无哈希链锚点 | DEFERRED |
| RISK-21 | oplog torn tail 被归类为 `damaged`，比文档宣称更严格；`JSONL_TORN_TAIL_UNVERIFIABLE` 分支对 oplog 成为死代码 | DEFERRED |
| RISK-22 | journal step 顺序未约束，`[ledger, sidecar, project]` 顺序会先写再冲突（需已能写 journal 目录） | DEFERRED |
| RISK-23 | 仅篡改 journal 哈希字段时抛 `JOURNAL_SCHEMA_INVALID`，不产生 conflict 记录（工程仍被阻断） | DEFERRED |
| RISK-24 | `workbench/src/state-store-r0024.mjs` 是修复前逻辑副本，全仓库无引用；若被 import 会重新引入 A02/A03 | PENDING_MANUAL（是否删除由负责人决定） |

本轮已处理并关闭：
- 测试文件并行执行竞争真实 fixture（`integration-six-ops` 改写 `.tools/r00.2/workspace`，
  `edit-state-hash` 读取同一文件）→ `package.json` 增加 `--test-concurrency=1`。
  未修改任何测试文件、未降低断言。

## 1. 唯一机器登记

正式缺陷登记：

[`docs/acceptance/phase-03-1-2-4-deferred-issues.json`](../acceptance/phase-03-1-2-4-deferred-issues.json)

当前汇总（以 JSON 的 `issues` 数组为唯一事实，本表由脚本重算）：

```text
issues=160
P0=0
P1=86
P2=64
P3=10
CLOSED=105
OPEN=19
COVERED_BY_OTHER_EVIDENCE=1
NOT_RUN=6
DEFERRED_NOT_CLOSED=25
OPEN_PLANNED=3
RESOLVED_SCOPE_DETAIL=1
```

2026-12-10 先追加 `R1-FIX-01` 至 `R1-FIX-12`（9 条 P1、3 条 P2），随后追加
`R00.2-R1-SR-*` 6 条 P1（第二次独立审核六项缺陷）。原 71 条 P1 仍可单独审计：
64 CLOSED + 7 非 CLOSED。任何文档提缺陷数量时以 JSON 数组为准。

本文件只提供导航和当前重点，不能替代 JSON 中的复现、证据、负责人授权和状态。

## 2. R00.1-R1 非阻断 OPEN

### R001-FREECUT-VIDEOSAMPLE-GC-WARN-01

- 严重程度：P2
- 现象：真实 Chrome UI 流程记录 2 条 MediaBunny `VideoSample` GC 警告。
- 当前影响：本次导入、编辑和导出成功；长时资源是否泄漏未证明。
- 下一步：长时播放/scrub/导出资源计数和样本生命周期定位。
- 当前状态：OPEN，不阻断本轮工程自动化，但必须保留。

### R001-FREECUT-FONT-FALLBACK-01

- 严重程度：P2
- 现象：一次校园导出报告 `FONTS_NOT_APPLIED`，随后相同导出未复现。
- 当前影响：存在字体就绪时序或回退风险。
- 下一步：固定字体 readiness、连续重复导出并记录首次帧之前的状态。
- 当前状态：OPEN。

### R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01

- 严重程度：P2
- 现象：导出时 `[ExportRenderWorker] Export worker failed ... WORKER_REQUIRES_MAIN_THREAD:audio-context`，随后导出由主线程完成。R00.1-R1 报告曾把它误分类为第二条 VideoSample GC 警告，本次已更正。
- 当前影响：成片完整可解码，非正确性缺陷；但含音频的工程无法真正走 worker 导出，主线程承担渲染成本。
- 下一步：显式化 fallback 原因码并写入导出元数据（最低要求），或在 worker 内实现不依赖 `AudioContext` 的混音（后续性能工作）。
- 当前状态：OPEN，计划阶段 R00.2。

## 3. 人工验收问题

### R00.2 授权范围人工验收

- 状态：PENDING_ACCEPTANCE
- 内容：命令工程在真实编辑器的可见性、继续手剪、撤销重做、保存刷新、两份成片主观质量、与剪映对照。
- 清单：`docs/coframe-v2/acceptance/R00.2-manual-checklist.md`
- 禁止：Agent 代填结论。

### R001-MANUAL-UI-CLOSURE-01

- 状态：NOT_RUN
- 内容：负责人原生工作区、鼠标手感、长时流畅度、主观视听、同步和播放器兼容性。
- 阻塞：必须有真实人工操作，不能用自动化替代。

### Phase 07.1 视觉质量

- 状态：PENDING_REVIEW
- 内容：负责人曾判断 Phase 07 像短片段拼贴；Phase 07.1 已生成新版，等待实际观看。
- 禁止：Agent 自行确认视觉通过。

## 4. 架构与治理冲突

- R00.2 授权范围与旧 Phase 08 的映射：`UNVERIFIED`（R00.1 已收口，映射问题未解决）。
- Phase 03 总体状态文件存在 OWNER_REVIEW_REQUIRED 与后续 PASS_WITH_APPROVED_SCOPE 的日期冲突，待负责人统一说明。

## 4.1 本轮已修复但等待负责人整体验收

- `R1-FIX-01`…`R1-FIX-09`：迁移、revision、journal、append、torn-tail、锁、schema、replay/scale。
- `R1-FIX-10`…`R1-FIX-12`：P1 复核、许可证/SBOM/隔离证据、完整复现包。
- 统一状态：`PENDING_OWNER_ACCEPTANCE`；不是阶段 PASS。

## 5. 长期高风险债务

- Project/成员正式权限和撤回体系尚未在 Phase 08 实现。
- FFmpeg GPLv3 正式分发、H.264/AAC 专利和 source offer 未批准。
- MusicGen CC BY-NC、CLAP/LFM/Supertonic/MOSS 许可证仍需正式发布决策；当前 CoFrame 模式已隔离。
- FreeCut 与旧 CoFrame 的权限桥和渲染一致性未实现（canonical timeline 与 EditCommand 已在 R00.2 建立，但旧 CoFrame 算法包尚未接入）。
- 自然独立多手机同事件数据、人工 Ground Truth 和真实用户研究不足。
- Android Media3 真机成片播放、多人协作和生产级渲染未完成。

## 6. 处理规则

- 侧车（`edit-state.json`/`oplog.jsonl`）与 `project.json` 双写窗口未实现 reconcile，进程中断可能造成两者不一致。
- 不得因问题暂时不影响当前任务而删除。
- 不得自行降低严重程度。
- 修复后必须有真实回归证据才能 CLOSED。
- 同一问题只更新唯一 JSON，不在本文件建立平行状态。
