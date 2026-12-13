# CoFrame 项目当前状态（单一事实入口）

- 最近更新：2026-12-13（Asia/Shanghai），MVP-02.1-R2 缓存身份绑定与重复语义分析修复完成；真实模型阶段仍等待负责人决策
- 维护规则：本文件只记录**已经核实的事实**。计划中的功能不得写成本文“已完成”。
- 详细阶段证据仍在 `docs/coframe-v2/acceptance/` 与 `docs/acceptance/`；本文件是当前状态摘要，冲突时以阶段状态 JSON、正式验收报告和真实代码为准（见 `AGENTS.md` §11）。

## 1. 基本事实

| 项 | 值 |
| --- | --- |
| 产品名 | 同幕 CoFrame |
| 对外产品版本 | 尚无正式发布版本（V0.1 未发布） |
| 工程版本标识 | `workbench@0.2.0`（R00.2 命令控制层）；后端/算法沿用 Phase 03–07.1 基线 |
| 当前研发阶段 | MVP-02.1-R2 缓存身份与重复分析修复完成（全量 393/393）；真实模型阶段 D `BLOCKED_PENDING_OWNER_MODEL_DECISION`，没有真实外发；G 人工验收 `PENDING_MANUAL`；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`。R00.2.5 阶段为负责人确认的 `PASS_WITH_SCOPE`，素材库仍 `DATASET_BLOCKED` |
| 当前分支 / 基线 | `fix/mvp-02.1-provider-safety-r1`；R1 起点 `66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`，R2 起点 `3ac6b9e102a41b4044c0a178d46e950097eee6f7`，R2 提交见 `docs/coframe-v2/evidence/MVP-02.1-R2/POST-COMMIT.md`；未 rebase/reset；R00.2.5 历史分支与审核记录保留未改写 |
| 远程仓库 | `https://github.com/sjhoaidjaoi/coframe.git` |
| FreeCut 固定上游 | `.tools/freecut-upstream`，commit `5ceeeb388eef5423640b7db157706274bf1b8165`（本地工作树有未提交修改，未被本次任务改动） |

## 2. 阶段状态（权威来源，不得自行升级）

```text
R00_1                          = PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE  = COMPLETED_BY_OWNER
R00_2                           = PASS_WITH_SCOPE（仅 R00.2.1–R00.2.4 与 R00.2-R1）
R00_2_STAGE_STATUS              = IN_PROGRESS_NOT_PASS（阶段全量未 PASS）
R00_2_R1                        = PASS_WITH_SCOPE（工程 225/225 + 负责人范围验收）
R00_2_5_AUTHORIZATION           = APPROVED（T01: addText + addTransition；T02: batchEdit + LockSet 最小机制 + HEBTU-Campus-V1 素材库）
R00_2_5_T01_ENGINEERING         = DONE
R00_2_5_T01_OWNER_ACCEPTANCE    = PASS_WITH_NOTES（负责人 2026-12-12 观看 4 份视频；画质保留说明）
R00_2_5_T02_ENGINEERING         = DONE（R1 工程 + R2 恢复权限安全修复 + R2.1 + R2.1-R1）
R00_2_5_T02_OWNER_ACCEPTANCE    = PASS_WITH_NOTES（负责人 2026-12-12 观看 5 份视频 + 实际操作工作台）
R00_2_5_T02_R1_TRUSTED_HUMAN_AUTHORITY = DONE（principal.mjs + owner-grant HMAC + 8 项定向测试）
R00_2_5_T02_R1_REAL_PROCESS_CRASH      = DONE（真实子进程退出码 137 + fresh-process recover，1 项测试）
R00_2_5_T02_R2_RECOVERY_AUTH    = DONE（owner HMAC 恢复授权；AI recover/migrate fail-closed；R2 历史结论）
R00_2_5_T02_R2_1_PLAN_BINDING   = DONE（coframe.recovery-plan/v2 覆盖全部恢复输入，签发后任意关键输入变化即失效）
R00_2_5_T02_R2_1_AUDIT          = DONE（started/succeeded 审计失败关闭；审计不完整显式返回）
R00_2_5_T02_R2_1_OWNER_KEY_PATH = DONE（realpath + 最近存在祖先 + 符号链接/Junction 拒绝）
R00_2_5_T02_R2_1_COFRAME_DIR    = DONE（coframe 自身 + 关键路径祖先链真实目录检查；缺失时保留合法恢复）
R00_2_5_T02_R2_1_OWNER_KEY_LINK = DONE（最终组件始终 lstat；dangling symlink 与非普通文件拒绝）
R00_2_5_T02_R2_WINDOWS_ACL      = ASSESSED（LOCAL_TRUSTED_OPERATOR_ONLY，不宣称 OS 级隔离）
R00_2_5_T02_DATASET             = DATASET_BLOCKED（5 份真实原件共 389.26 s，0 份达 1080p，0 段正式入库；720p 仅本地功能验收）
R00_2_5_T02_ACCEPTANCE_RENDERS  = PASS_WITH_NOTES（五份 720p 功能验收成片；非高清演示件）
R00_2_5_T02_TESTS               = PASS（R2.1-R1：312/312，0 skip，exit 0，138031.561 ms；R2.1 298/298、R2 271/271 保留为历史）
R2_1_R1_INDEPENDENT_REVIEW      = PASS_WITH_SCOPE（负责人 2026-12-13 确认）
R00_2_5_STAGE_STATUS            = PASS_WITH_SCOPE（仅已确认 T01/T02/R2/R2.1/R2.1-R1 范围）
R00_2_5_REMAINING_SUBTASKS      = NOT_GRANTED
MVP_02                          = AUTHORIZED（仅 MVP-02.1 获授权；02.2+ NOT_GRANTED）
MVP_02_1                        = IN_PROGRESS_NOT_PASS（A/B/C/E/F/R1 DONE；D BLOCKED；G 工程 PASS / 人工 PENDING）
MVP_02_1_A_CAPABILITY_AUDIT     = DONE
MVP_02_1_B_CONTRACT_PROVIDER    = DONE
MVP_02_1_C_LOCAL_ANALYSIS       = DONE
MVP_02_1_D_REAL_MODEL           = BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_1_E_PERSISTENCE          = DONE
MVP_02_1_F_WORKSPACE_UI         = DONE
MVP_02_1_G_REGRESSION           = ENGINEERING_PASS（393/393）/ MANUAL_PENDING
MVP_02_1_R1_PROVIDER_SAFETY     = DONE（缓存/关键帧路径、外发授权、严格语义契约、视觉证据镜头、外发状态审计）
MVP_02_1_R2_IDENTITY_AND_REANALYSIS = DONE（缓存身份绑定、重复语义分析、A07 真实 Fetch 计数）
REAL_MODEL_TEST                 = NOT_RUN / BLOCKED
MVP_02_2_AND_LATER              = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
R01 / PHASE_08 / PHASE_09-14    = NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING   = UNVERIFIED
PHASE_03 总体                    = OWNER_REVIEW_REQUIRED（子阶段间存在历史口径冲突，见 §9）
PHASE_04 / 05 / 06              = PASS_WITH_APPROVED_SCOPE（各自状态文件）
PHASE_07 / 07.1                 = OWNER_REVIEW_REQUIRED
```

机器可读来源：`docs/coframe-v2/acceptance/R00.2-status.json`、`R00.2-R1-status.json`、`R00.2-R1-acceptance-closure-status.json`、`R00.2.5-T01-status.json`、`R00.2.5-T02-status.json`。

## 3. 最近完成的任务

1. **R00.2-R1 定向修复与收口**（2026-12-10）：严格 JSONL ledger、项目锁、v2 预写 journal、torn-tail quarantine、只读 state、PENDING owner 写入门禁；工程测试 225/225。
2. **R00.2 负责人范围签署**（2026-12-11）：`R00.2-owner-scope-signoff.md` 明确阶段范围与延期项 P-1..P-6。
3. **R00.2.5-T01 addText + addTransition**（2026-12-11 18:49）：命令层、planner、真实 FreeCut 执行与真实 ffprobe 证据全部完成；4 份真实 MP4 成片；测试 18/18、集成 1/1、全量 236/236。
4. **MVP 原型优先路线图**（2026-12-11）：`docs/coframe-v2/mvp-prototype-roadmap.md` 与 T02 提示词。
5. **本次工程整理与文档同步**（2026-12-11，本任务）：缓存清理、`.gitignore` 复核、跨 Agent 文档补齐。
6. **V0.1-PRE-01 产品化立项与文档冻结**（2026-12-11）：产品需求、AI 剪辑引擎方案、评测方案、算法复用表、开源采用与致谢、README 重写、T01 人工验收指南、路线图改为 MVP-00..06。全部为文档与仓库介绍更新，**未修改业务源码**。
7. **R00.2.5-T02 batchEdit + LockSet + 高清校园素材库**（2026-12-11）：原子批量编辑（≤200 条、禁嵌套、幂等、失败整批回滚）、人工锁定最小机制（item/range、冲突整批拒绝、持久化、当时声称 AI 不可伪造覆盖）、素材库 HEBTU-Campus-V1 骨架与画质检测工具；全量测试 249/249。素材库 `DATASET_BLOCKED`（0 段入库，5 条候选全部未授权未下载），E-01..E-05 高清成片 `BLOCKED`。（R1 复核发现当时仍可伪造 human/force，已由第 8 条修复。）
8. **R00.2.5-T02-R1 可信权限、真实恢复与验收渲染**（2026-12-11）：HMAC-SHA256 可信负责人授权（`workbench/src/principal.mjs`：ai|owner 双通道、owner-grant 绑定 command digest + nonce + 120 s TTL、owner key 0600 且位于仓库外、审计 `owner-authorizations.jsonl`）、`sourcePassThrough` 阻断伪造权限字段、8 项可信授权测试、1 项真实子进程崩溃恢复测试（exit 137 + fresh-process recover + 幂等重放 + LockSet 重启存活）；批次回滚补字节/业务态证据，真实工作台开工程/手动删段/UI 导出闭环，五份 720p 本地验收成片；全量测试 259/259。素材库收到 5 份真实原件共 389.26 s，均低于 1080p 且 3 份带第三方抖音水印，仍 `DATASET_BLOCKED`。
9. **R00.2.5-T02-R2 恢复权限安全修复 + 负责人验收归档**（2026-12-12）：负责人亲自观看 T01 4 份、T02-R1 5 份视频并完成真实工作台 10 步操作，结论均 `PASS_WITH_NOTES`（2026-12-12）；删除固定恢复字符串 `RESTORE-VERIFIED-HISTORY`，AI CLI `recover`/`migrate` 在规划与加锁前 fail-closed，恢复写操作只经 owner 控制台 HMAC-SHA256 一次性授权，恢复审计追加 `coframe/recovery-audit.jsonl`；`recovery-authorization.test.mjs` 11 项 + batch-edit 授权 1 项；全量测试 271/271。Windows ACL 实测存在 `Everyone FullControl` 与 `CodexSandboxUsers` ACE，记为 `LOCAL_TRUSTED_OPERATOR_ONLY`。
10. **R00.2.5-T02-R2.1 恢复授权完整性、审计失败关闭与 Owner Key 路径安全**（2026-12-13，历史）：恢复计划升级为 `coframe.recovery-plan/v2`，覆盖 `legacy-migration-pending.json`、`legacy-migration-report.json`、`legacy-backups/`、journal 集合与关键输入的存在性/类型/大小/SHA-256；签发前与锁内各算一次，变化即拒绝。`started` 审计失败时 nonce 作废且不执行恢复；`succeeded` 失败返回 `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`。Owner Key 与 workspace 改为 realpath + 最近存在祖先 + 链接拒绝。新增 27 项测试，全量 298/298。
11. **R00.2.5-T02-R2.1-R1 父目录链接与 dangling Owner Key 链接修复**（2026-12-13）：`buildRecoveryPlan()` 显式校验 `coframe/` 自身与关键路径祖先链，Junction/符号链接/非目录/realpath 不一致一律 `RECOVERY_PLAN_UNSAFE`，coframe 缺失且祖先安全时仍可恢复；`writeOwnerKey()`/`loadOwnerKey()` 最终组件始终 `lstat`，dangling symlink 与非普通文件拒绝，mkdir 前后复检并以 `wx` 独占创建。新增 A13–A18、C08–C15 共 14 项测试，全量 312/312（0 skip，exit 0）。
12. **MVP-02.1 单视频理解闭环**（2026-12-13）：新增 `workbench/src/understanding/` 与 `coframe-understanding` CLI/本地服务；`CoFrameClipUnderstanding/v1` 持久化，FFprobe/FFmpeg 本地分析，可替换 OpenAI-compatible Provider，默认外发关闭，FreeCut 右侧最小只读面板；全量 345/345 PASS。真实模型 D `BLOCKED`，未伪造调用。
13. **MVP-02.1-R1 Provider 安全、缓存路径与语义契约修复**（2026-12-13）：缓存命中重新执行契约校验；关键帧统一词法 + realpath 包含、链接/Junction/普通文件/大小/SHA-256 检查，Provider 读取前复核；外发授权必须同时覆盖 keyframes + prompt，授权范围传入 Provider 并再次校验；语义结果要求完整版本化字段，显式 unknown 允许、缺字段/非法枚举拒绝；关键帧按全时长覆盖确定性选择，只接受实际发送过视觉证据的 shotId；外发审计区分 NOT_STARTED/PREPARED/REQUEST_DISPATCHED/RESPONSE_RECEIVED/FAILED_BEFORE_DISPATCH/OUTCOME_UNKNOWN。新增 A–E 共 37 项定向测试，全量 382/382 PASS（0 skip，exit 0）。
14. **MVP-02.1-R2 缓存身份绑定与重复语义分析修复**（2026-12-13）：缓存 `projectId/assetId/sourceHash` 与当前请求、manifest、预期 analysis 路径绑定；关键帧安全边界改由可信请求身份决定，身份不一致返回 `STORE_IDENTITY_MISMATCH`；模型证据 ID 改为按本次请求 ID 派生，重复分析不再产生重复 ID；A07 改为真实 Mock Fetch 计数。新增 A10–A15、B10–B14 共 11 项测试，全量 393/393 PASS（0 skip，exit 0）。

## 4. 当前正在开发的任务

MVP-02.1-R2 工程修复已完成并回归 393/393；D 真实模型阶段停止，等待负责人选择供应商、模型 ID、端点、专用 Key、授权素材与允许外发字段。未进行任何真实外发，`REAL_MODEL_TEST=NOT_RUN/BLOCKED`。G 人工验收未开始。R00.2.5 阶段为负责人确认的 `PASS_WITH_SCOPE`，素材库 `DATASET_BLOCKED` 与历史 OPEN 风险保持原样；不得合并 `main`，不得进入 MVP-02.2。

## 5. 当前已授权任务

- **R00.2.5-T01**（`addText` + `addTransition`）与 **R00.2.5-T02-R2.1/R1**（`batchEdit` + `LockSet` 最小机制 + HEBTU-Campus-V1 素材库 + 恢复计划全量绑定/审计失败关闭/路径安全/父目录与 dangling 链接修复）工程与测试均完成；负责人人工验收结论已正式归档（`PASS_WITH_NOTES`，2026-12-12），2026-12-13 负责人确认 R00.2.5 阶段与 R2.1-R1 独立复核均为 `PASS_WITH_SCOPE`（仅限已确认范围）。
- **MVP-02.1**（2026-12-13 负责人任务书直接授权，含 R1 安全修复与 R2 定向修复）：只做单视频本地理解、Provider 抽象、结构化契约、持久化、工作台最小展示与测试；明确禁止 MVP-02.2+、自动成片、自然语言批量剪辑、多人协同、Android、main 合并。
- 允许的维护性工作：文档维护、缺陷登记、已获授权的仓库整理与 GitHub 同步、标准素材库入库（正式 1080p 素材仍需负责人提供）。
- **MVP-00（V0.1-PRE-01）已授权范围**：只写文档、README、仓库介绍与 T01 验收材料；不触碰业务源码、不加依赖、不改验收结论。
- 不允许：MVP-02.2+、R01、Phase 08+，除非负责人另行书面授权；不允许合并 `main`、强推或把本轮工程结果升级为阶段 PASS。

## 6. 已完成的功能（已实现且有真实证据）

| 功能 | 实现路径 | 证据级别 |
| --- | --- | --- |
| FreeCut 剪辑工作台（多轨时间线、预览、关键帧、效果、转场、音频、MP4 导出） | `.tools/freecut-upstream/src/` | 真实 Chrome UI 自动化覆盖导入/拖入/播放/scrub/分割/修剪/Undo/Redo/音量/保存/刷新恢复/导出 |
| `EditCommand/v1` 命令层（8 种单操作 + batchEdit + lockItems/unlockItems） | `workbench/src/command-schema.mjs`、`op-plans.mjs`、`executor.mjs`、`lock-set.mjs` | 自动化 271 项通过（2026-12-12 R2，见 §8） |
| 操作：`addClip` `splitClip` `trimClip` `moveClip` `removeClip` `setVolume` `addText` `addTransition` | `workbench/src/op-plans.mjs`（8 个 planner） | R00.2.4 六项 + T01 两项，均有真实执行证据 |
| 原子批量 `batchEdit`（≤200 条、幂等、整批回滚、提交前 revision+hash 复核） | `workbench/src/executor.mjs`、`command-schema.mjs`、`state-store.mjs` | 6 个专用测试（含 12 条混合命令、崩溃恢复、并发冲突）；R1 增加回滚后 `project.json` 字节一致与 `edit-state.json` 业务态一致断言 |
| 人工锁定最小机制 `LockSet`（item/range、冲突整批拒绝、持久化、AI 通道不可覆盖（R1 起）） | `workbench/src/lock-set.mjs`、`command-schema.mjs` | 7 个专用测试；锁定/解锁与 force 覆盖需已验证 owner-grant；锁定 UI 未实现 |
| 可信人类权限边界（HMAC 签名 owner-grant） | `workbench/src/principal.mjs`、`workbench/bin/coframe-owner-console.mjs`、`command-schema.mjs`、`executor.mjs` | 8 项定向测试；ai\|owner 双通道（默认 ai）；owner-grant 绑定 command digest + nonce + 120 s TTL；owner key 0600 且位于仓库外；`executor.mjs:248` 逐命令 `authorizeCommand`；AI 入口无 key，不能签发授权 |
| 真实进程崩溃恢复 | `workbench/tests/real-process-crash.test.mjs`、`workbench/src/journal.mjs`、`bin/coframe-recover.mjs` | 1 项真实子进程测试：exit 137、fresh-process recover（R2 起经 owner 控制台签发一次性授权）、幂等重放、LockSet 重启存活、重启后锁保护仍生效；AI recover 拒绝有独立断言 |
| 恢复写操作授权（owner HMAC） | `workbench/src/recovery-authorization.mjs`、`executor.mjs`、`bin/coframe-owner-console.mjs` | 11 项恢复授权测试：AI recover/migrate 拒绝且不写文件、错 key/过期/改计划/错 workspace/错 projectId/重放 nonce 全拒、正确授权恢复并追加审计；诊断 CLI 只读 |
| 五份 720p 本地验收成片 | `media_data/acceptance/HEBTU-Campus-V1/renders/` | 真实工作台 UI 导出，ffprobe 1280x720 h264/yuvj420p/30fps+aac；负责人 2026-12-12 已观看，`PASS_WITH_NOTES`，仅本地功能验收 |
| 标准素材库画质检测 | `tools/media-quality-check.mjs` | 5 份真实原件实测（389.26 s），0 份达 1920×1080，0 段入库；真实素材库 `DATASET_BLOCKED` |
| 原子提交与崩溃恢复（journal、quarantine、幂等、项目锁） | `workbench/src/state-store.mjs`、`journal.mjs`、`idempotency.mjs`、`durable-fs.mjs` | 故障注入测试通过 |
| 时间基与 `CoFrameTimeline/v1` 只读投影 | `workbench/src/time.mjs`、`timeline-v1.mjs` | 单测通过 |
| 旧 CoFrame 后端（媒体、分析、对齐、事件图、StoryOpt、渲染） | `backend/src/coframe_backend/` | 各阶段状态 JSON 记录 PASS_WITH_APPROVED_SCOPE |
| 算法包 coshot/cokey/coquality/coaudio/cosense/coalign/eventgraph/storyopt | `algorithms/src/` | 分阶段验收，限制见各状态 JSON |
| Android Kotlin/Compose 客户端骨架 | `android/app/` | Debug 构建/lint/JVM 单测历史通过；未接入统一时间线 |

## 7. 尚未完成的功能（V0.1 必需）

1. 真实 AI 模型调用（Provider 接口已实现，但 D 阶段无批准模型/Key，`REAL_MODEL_TEST=NOT_RUN`）。
2. 多模态语义理解（本地镜头/关键帧/质量/音频与最小工作台展示已实现；语义结论依赖 D）。
3. AI 自动成片决策链路（StoryOpt 输出 → 可编辑时间线 → 工作台）。
4. AI 局部精修闭环（DeltaEdit 仅包边界与设计，未产品化）。
5. 参考作品理解、多人协同、跨设备时空对齐的产品化接入。
6. 工作台 ↔ 后端的统一项目模型与 HTTP API。
7. 面向用户的产品化导入/保存/导出体验与质量预检。
8. **自主 AI 剪辑引擎**（候选选择 → 叙事规划 → `TimelinePlan` → `EditCommandBatch/v1`）：仅完成方案设计，代码未实现。
9. **片段锁定语义的 UI 部分**（锁定按钮、锁定高亮、自然语言解锁、与工作台写入互斥）：命令层与持久化已完成（T02），界面留到 MVP-05。
10. **合法高清校园素材库**：HEBTU-Campus-V1 已收到 5 份负责人提供的真实原件（共 389.26 s），但全部低于 1920×1080（四份 1280×720、一份 960×544），其中 3 份带第三方抖音水印；按标准 0/8 段入库，仍 `DATASET_BLOCKED`。负责人 2026-12-12 已接受 720p 仅用于当前本地功能验收，正式库仍需 ≥8 段干净 1080p 素材。
11. **V0.1 评测基线**：测试集与盲评流程已定义，五份 720p 成片可作为评测链路的参考交付物，但尚未执行盲评；质量结论前必须升级到 1080p 素材。
12. **9:16 导出预设**：FreeCut 侧能力未验证，V0.1 必测。

## 7.1 V0.1 新增文档（本任务产出，2026-12-11）

`docs/V0.1_PRODUCT_SPEC.md`、`docs/V0.1_AI_EDITING_ENGINE.md`、`docs/V0.1_EVALUATION_PLAN.md`、
`docs/V0.1_ALGORITHM_REUSE.md`、`docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`、
`docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`，以及重写的 `README.md`、`docs/ROADMAP.md`。

## 8. 自动化测试结果（2026-12-13 本次实测）

| 命令 | 结果 |
| --- | --- |
| `node --test workbench/tests/*.test.mjs`（R2 全量） | **PASS：271/271，0 fail / 0 skip，exit 0**（两次独立全量：57921.3843 ms / 61965.905 ms）；日志 `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`、`...-184210.log`；Node v24.22.2 / win32 x64 |
| R2 前序运行（如实记录） | 18:20 266/271：3 个 CLI 拒绝用例仅因 DSH 沙箱禁止子进程 spawn/管道 stdio 报 `EPERM`；另 2 个断言修正为“拒绝也要写审计”“计划摘要校验先于 nonce”，未弱化断言；18:27 沙箱外同代码 271/271 |
| **MVP-02.1 全量（2026-12-13）** | **PASS：345/345，0 fail / 0 skip，exit 0，315273.5309 ms**；`node --test --test-isolation=none --test-reporter=tap workbench/tests/*.test.mjs`；日志 `.tools/mvp-02.1/logs/full-suite-final.log`；新增 33 项含真实 Chrome UI 与真实 FFmpeg |
| **MVP-02.1-R1 全量（2026-12-13）** | **PASS：382/382，0 fail / 0 skip，exit 0，192778.0194 ms**；`cd workbench && npm test`；日志 `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`；新增 37 项（A01–A09、B01–B09、C01–C09、D01–D05、E01–E05）；Node v24.22.2 / Windows NT 10.0.26300.0 |
| **MVP-02.1-R2 全量（2026-12-13）** | **PASS：393/393，0 fail / 0 skip，exit 0，194064.3078 ms**；`cd workbench && npm test`；日志 `docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log`；新增 11 项（A10–A15、B10–B14）；Node v24.22.2 / Windows NT 10.0.26300.0 |
| `scripts/check_phase00_docs.ps1` | PASS：294 个 md、3 个必备章节、27/27 必备文档、2/2 changelog 入口 |
| `scripts/check_docs.ps1`（R2 实测） | **FAIL：3 条历史 `BROKEN_LINK`**，均为 `docs/algorithms/phase-03/` 指向 `phase-03-1-1-5-r1-acceptance.zip`；基线 `66e29e4` 临时工作树为 18 条，当前无新增。不伪造 PASS，不修改历史结论 |
| R1 全量（历史，未改动） | 259/259 PASS，0 skip，exit 0，56190.942 ms；日志 `.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log` |
| 历史记录：R00.2.5-T02 全量 | 249/249 PASS（`.tools/r00.2.5-t02/full-test.log`） |
| 以下为 2026-12-11 早先记录（保留原文，非 R1 结果） | |
| `node --test --test-isolation=none tests/time.test.mjs`（workbench） | 10/10 PASS |
| `node --test --test-isolation=none --test-reporter=spec "tests/*.test.mjs"`（workbench 全量） | **BLOCKED**：本机在 `journal.test.mjs` 子进程用例处挂起；`concurrency`(0/5)、`fault-injection`(0/10) 因沙箱禁止 Node 子进程管道（`spawn EPERM`）失败；`edit-state-hash`(20/21) 因共享 fixture 被前序测试清空失败。详见 `docs/maintenance/ENGINEERING_SYNC_20261211.md` §3 |
| 历史记录：R00.2.5-T01 全量 | 236/236 PASS（负责人验收前记录，未改动） |
| 历史记录：R00.2-R1 全量 | 225/225 PASS |

未执行项：后端 pytest（本次未运行，环境/MySQL 依赖）、Android Gradle 构建（未运行）、真实人工验收（`OWNER_REVIEW_REQUIRED`）。凡未执行一律记 `NOT_RUN`，不得写成 PASS。

## 9. 人工验收结果

- R00.1：负责人已完成人工验收（`COMPLETED_BY_OWNER`）。
- R00.2 / R00.2-R1：负责人按批准范围验收（`PASS_WITH_SCOPE`），延期项 P-1..P-6、风险 D-1..D-6 与 RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN。
- R00.2.5-T01：**`PASS_WITH_NOTES`（负责人 2026-12-12）**。负责人亲自观看 4 份视频，确认播放/字幕/字幕位置与时序/转场/组合效果/组合后连续性通过；保留说明：原始素材画质不理想，不构成高清成片或专业剪辑质量验收。记录 `R00.2.5-T01-acceptance.md` §11。
- R00.2.5-T02-R1：**`PASS_WITH_NOTES`（负责人 2026-12-12）**。负责人亲自观看 5 份视频并实际操作真实工作台（打开 heb04-batch-edit、播放、拖动播放头、检查时间线/字幕/转场、手动编辑、保存、刷新重开、检查状态、导出 MP4）；720p/水印素材仅作本地功能验收，`DATASET_BLOCKED` 不变。记录 `R00.2.5-T02-acceptance.md` §5。
- R00.2.5-T02-R2 / R2.1 / R2.1-R1：工程 `DONE`；负责人 2026-12-13 确认 R00.2.5 阶段与 R2.1-R1 独立复核均为 `PASS_WITH_SCOPE`（仅限已确认 T01/T02/R2/R2.1/R2.1-R1 范围，不授权其余子任务）。`PASS_WITH_NOTES` 仍不等于无条件 `PASS`；素材库保持 `DATASET_BLOCKED`。
- Phase 03 存在历史口径冲突：阶段总体 `OWNER_REVIEW_REQUIRED`，子阶段有 `PASS_WITH_APPROVED_SCOPE`。本次任务不修改、不升级任何历史结论。

## 10. 未解决的问题与延期风险

详细登记：`docs/acceptance/phase-03-1-2-4-deferred-issues.json`（唯一机器登记，162 条，P0=0 / P1=86 / P2=65 / P3=11，OPEN=21）。摘要见 `docs/agent/KNOWN_ISSUES.md`。

V0.1 前必须处理的高优先项：

1. ~~R00.2.5-T01 负责人验收未完成~~ → 2026-12-12 已完成（`PASS_WITH_NOTES`）。
2. `removeTransition` 能力误判：上游实际存在该处理器，真实缺口在命令层 planner（本次已更正文档，见 `docs/maintenance/ENGINEERING_SYNC_20261211.md`）。
3. R00.2 延期项 P-1..P-6 与 D-1..D-6 仍 OPEN。
4. 两套路线（Phase 00–14 与 R00.x）映射未获负责人书面确认。
5. V0.1 产品化层面：AI 剪辑引擎未实现、锁定语义 UI 未实现、真实模型接入未实现、评测基线未建立；这些是 MVP-02..06 的工作内容。
6. R00.2.5-T02-R2 的 Windows 权限边界为 `LOCAL_TRUSTED_OPERATOR_ONLY`：同账户进程可读 owner key，尚无 OS 级隔离。
7. MVP-02.1-R2 仍为 `IN_PROGRESS_NOT_PASS`：D 真实模型未运行，G 人工验收未开始；A03 在受限沙箱下因禁止创建符号链接而 skip，本轮正式全量在授权环境真实执行并通过，未用 mock 替代。
8. `check_docs.ps1` 仍有 3 条 Phase 03 历史 ZIP 断链；R2 在基线 `66e29e4` 临时工作树对比确认无新增，记为历史文档债，不伪造 PASS。

## 11. 当前项目运行方式

```powershell
# 工作台命令层（Node，无需安装依赖）
cd workbench
node --test --test-isolation=none --test-concurrency=1 "tests/*.test.mjs"

# 后端（需 .venv + MySQL 8.x，未在本次任务验证）
python -m uvicorn coframe_backend.main:app --reload
```

环境变量模板：仓库根 `.env.example`（实际 `.env` 不入库）。详细环境见 `docs/agent/ENVIRONMENT.md`。

## 12. 下一步建议

**当前门禁是 MVP-02.1-R2 的负责人与 ChatGPT 独立审核**；通过后再处理 D 的负责人模型决策与素材外发授权，最后才是 G 人工验收。

1. 负责人与 ChatGPT 独立审核 `fix/mvp-02.1-provider-safety-r1` 的 R2 diff、A10–A15/B10–B14 共 11 项定向测试、393/393 全量日志与 R2 审核包；审核前不得合并 `main`。
2. 负责人按 `docs/coframe-v2/mvp-02.1/MVP-02.1-MODEL-PROVIDER-ASSESSMENT.md` 明确供应商、模型 ID、端点、专用 Key、授权素材、允许外发字段、留存/费用/验收标准。
3. 授权后只接入一个真实模型，复跑 Provider/语义/持久化/数据安全测试；真实证据只能来自实际调用，`REAL_MODEL_TEST` 不得提前写 PASS。
4. 完成 D 后再做 G 人工验收：工作台展示、原时间线/手动剪辑/保存/导出回归；阶段 PASS 只能由负责人书面确认。
5. `main` 合并、MVP-02.2+、R01、Phase 08+ 均未授权；历史 R00.2.5 风险与 `DATASET_BLOCKED` 不因本轮关闭。
6. 可并行的非代码事项：正式 1080p 素材补充、V0.1 测试集选材、盲评流程、OS 级 owner key 隔离方案。

以上均为建议，不构成授权。
