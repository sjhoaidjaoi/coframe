# CoFrame 任务清单

更新日期：2026-12-13（MVP-02.1-R2 缓存身份与重复分析修复完成；等待独立审核；真实模型阶段等待负责人决策）

## 000R2. 2026-12-13 MVP-02.1-R2 缓存身份绑定与重复语义分析修复

| 项 | 值 |
| --- | --- |
| 所属阶段 | MVP-02.1-R2（负责人 2026-12-13 任务书授权；只做定向修复，不重做 MVP-02.1） |
| 分支 / 起点 | `fix/mvp-02.1-provider-safety-r1` / `3ac6b9e102a41b4044c0a178d46e950097eee6f7` |
| 允许范围 | `workbench/src/understanding/{store,media-analyzer,service,provider,errors}.mjs`、`workbench/tests/understanding-*.test.mjs`、`docs/coframe-v2/{mvp-02.1,acceptance,evidence}/*`、状态文档、`CHANGELOG.md` |
| A 缓存身份 | `DONE`：document/manifest `projectId/assetId/sourceHash` 与当前请求绑定；预期 `analysis.json` 路径校验；关键帧由可信请求身份解析；A10–A15 |
| B 重复分析 | `DONE`：模型证据 ID 按本次 requestId 派生；旧 `model_observation` 剔除；未返回镜头清除旧语义并 `not_run`；本地证据保留；B10–B14 |
| C A07 证据 | `DONE`：Fetch 计数在真实 Mock Fetch 入口累加；恶意缓存拒绝时 Fetch=0；安全重分析只发送当前合法素材 |
| D 回归/文档 | `DONE`：全量 **393/393 PASS**（0 skip，exit 0，194064.3078 ms）；基线文档检查 18 条 vs 当前 3 条，无新增；状态入口同步 |
| 未做 | 未调用真实模型、未外发真实素材、未改 FreeCut 上游/时间线/EditCommand/batchEdit/数据库/Android、未合并 main、未进入 MVP-02.2 |
| 证据 | `docs/coframe-v2/evidence/MVP-02.1-R2/`、`docs/coframe-v2/acceptance/MVP-02.1-R2-status.json`、R2 审核 ZIP |
| 下一步 | 负责人 + ChatGPT 独立审核；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，不宣布阶段 PASS |

## 000R1. 2026-12-13 MVP-02.1-R1 Provider 安全、缓存路径与语义契约修复

| 项 | 值 |
| --- | --- |
| 所属阶段 | MVP-02.1-R1（负责人 2026-12-13 任务书授权；只做定向修复，不重做 MVP-02.1） |
| 分支 / 基线 | `fix/mvp-02.1-provider-safety-r1` / `66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`（直接父 `728a9ee...`；任务书 `a8e216af4...` 实际为 HEAD~2） |
| 允许范围 | `workbench/src/understanding/*`、`workbench/tests/understanding-*.test.mjs`、`workbench/bin/coframe-understanding.mjs`、`docs/coframe-v2/{mvp-02.1,acceptance,evidence}/*`、状态文档、`CHANGELOG.md`、`.tools/` 审核包 |
| A 缓存/关键帧 | `DONE`：缓存命中复验契约；关键帧词法+realpath 包含、链接/Junction/普通文件/大小/SHA-256；Provider 读取前再次 realpath/lstat，打开后 fstat/实际字节复核；A01–A09 |
| B 外发授权 | `DONE`：必须同时授权 `keyframes` + `prompt`；授权规范化传入 Provider 二次校验；请求字段与授权字段一致；B01–B09 |
| C 语义契约 | `DONE`：完整版本化字段；显式 null/unknown 允许；缺字段/非法枚举/静默补齐拒绝；C01–C09 |
| D 视觉证据镜头 | `DONE`：全时长确定性关键帧覆盖；Prompt 只含实际发送镜头；只接受实际发送过视觉证据的 shotId；其余 `not_run` + partial；D01–D05 |
| E 外发状态 | `DONE`：六态审计；读取/授权失败不记已外发；超时 `OUTCOME_UNKNOWN`；成功响应才 `RESPONSE_RECEIVED`；E01–E05 |
| F 算法审计 | `DONE`：修订 Phase 03 能力盘点，明确源码存在、测试/数据/适配器/Worker/API/复用成本与 FFmpeg 简化定位 |
| G 回归/状态 | `DONE`：全量 **382/382 PASS**（0 skip，exit 0，192778.0194 ms）；状态入口与负责人签收同步 |
| 未做 | 未调用真实模型、未外发真实视频/音频/关键帧、未改 FreeCut 上游/时间线/EditCommand/batchEdit/数据库/Android、未合并 main、未进入 MVP-02.2 |
| 证据 | `docs/coframe-v2/evidence/MVP-02.1-R1/`、`docs/coframe-v2/acceptance/MVP-02.1-R1-*`、`.tools/CoFrame-MVP-02.1-R1-review-package.zip` |
| 下一步 | 负责人 + ChatGPT 独立审核；`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，不宣布阶段 PASS |

## 000MVP. 2026-12-13 MVP-02.1 真实多模态接入与单视频理解闭环

| 项 | 值 |
| --- | --- |
| 所属阶段 | MVP-02.1（负责人 2026-12-13 任务书直接授权；MVP-02.2+ 未授权） |
| 分支 / 基线 | `feature/mvp-02.1-multimodal-understanding` / `a8e216af4b72fd8d282f6927dbd05cf3bc600cfa` |
| 允许范围 | `workbench/src/understanding/*`、`workbench/bin/coframe-understanding.mjs`、`workbench/tests/understanding-*.test.mjs`、`workbench/package.json`、`docs/coframe-v2/mvp-02.1/*`、状态文档、`.tools/mvp-02.1/` |
| 阶段 A | `DONE`：逐项核对 coshot/cokey/coquality/coaudio/ASR/cosense、Worker、API、工作台接入；产出 `MVP-02.1-EXISTING-CAPABILITIES-AUDIT.md` |
| 阶段 B | `DONE`：版本化契约 `CoFrameClipUnderstanding/v1`、可替换 Provider、配置/超时/取消/重试/请求 ID/校验/统计/错误分类；`MVP-02.1-TECHNICAL-DESIGN.md` |
| 阶段 C | `DONE`：FFprobe 元数据、SHA-256、镜头切分、关键帧、质量指标、音频特征、无音轨/竖屏/异帧率/损坏文件/取消；合成 MP4 实测 |
| 阶段 D | `BLOCKED_PENDING_OWNER_MODEL_DECISION`：无已批准供应商/模型/端点/Key；未进行真实外发，未伪造结果 |
| 阶段 E | `DONE`：独立目录持久化、`latest.json`、源哈希失效、重分析、失败保留；未改 `edit-state.json` / 时间线 / 命令契约 |
| 阶段 F | `DONE`：FreeCut 右侧最小只读理解面板、关键帧/镜头/证据/音频/状态；未改布局、未自动改时间线、无重复 Logo |
| 阶段 G | 工程 `PASS`（全量 345/345，0 skip，exit 0，315273.5309 ms）；人工验收 `PENDING_MANUAL` |
| 未做 | 未接真实模型、未发任何用户素材、未做自动成片/自然语言批量剪辑/多人协同/Android、未合并 main、未强推 |
| 证据 | `docs/coframe-v2/mvp-02.1/`、`.tools/mvp-02.1/logs/full-suite-final.log`、`.tools/mvp-02.1/understanding-ui-with-freecut.png`、待生成审核 ZIP |
| 下一步 | 负责人选择模型供应商/模型 ID/端点/Key 与授权素材；完成 D 后进入 G 人工验收。阶段不宣布 PASS |

## 000R2.1R1. 2026-12-13 R00.2.5-T02-R2.1-R1（父目录链接与 dangling Owner Key 链接修复）

| 项 | 值 |
| --- | --- |
| 所属阶段 | R00.2.5-T02-R2.1-R1（负责人 2026-12-13 任务书授权，只做两个安全问题的最小修复） |
| 分支 | `fix/r00.2.5-t02-r2.1-r1-path-guard` |
| 基线 | `66b9213a76e7350fa54e1725cb196af0854f9945`（R2.1 最终 HEAD，不修改原 R2.1 历史） |
| 允许范围 | `workbench/src/{recovery-authorization,principal}.mjs`、`workbench/tests/{recovery-plan-binding,owner-key-path-safety}.test.mjs`、`docs/coframe-v2/{acceptance,evidence}/`、`docs/`、`CHANGELOG.md`、`.tools/` 审核包 |
| 结果 | coframe 自身 + 关键路径祖先链检查（链接/Junction/非目录/realpath 不一致 fail-closed）；Owner Key 最终组件始终 lstat，dangling 链接拒绝；新增 14 项测试，全量 **312/312 PASS**（0 skip，exit 0，138031.561 ms） |
| 未做 | 未开始 MVP-02、未合并 main、未强推、未修改 FreeCut 上游、未改变 EditCommand/Timeline/batchEdit 契约、未关闭历史风险、未创建真实 Owner Key |
| 证据 | `R00.2.5-T02-R2.1-R1-report.md`、`R00.2.5-T02-status.json`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1-R1/logs/`、`.tools/CoFrame-T02-R2.1-R1-review-package.zip` |
| 下一步 | 负责人 + ChatGPT 独立复核；`R2_1_INDEPENDENT_REVIEW=BLOCKED_PENDING_R1_FIX`，阶段不宣布 PASS |

## 000R2.1. 2026-12-13 R00.2.5-T02-R2.1（历史快照，已被 R1 段取代）

| 项 | 值 |
| --- | --- |
| 所属阶段 | R00.2.5-T02-R2.1（负责人 2026-12-13 任务书授权） |
| 分支 | `fix/r00.2.5-t02-r2.1-plan-binding-audit` |
| 基线 / 工程提交 | `b76574d532e312dbc746ba5b055d00b2f408032e` / `ad0ff32dac80c98eca887aa1d5a7586ea01c6530` |
| 允许范围 | `workbench/src/{recovery-authorization,executor,principal,command-schema}.mjs`、`workbench/bin/coframe-owner-console.mjs`、`workbench/tests/`、`docs/coframe-v2/{acceptance,security,evidence}/`、`docs/`、`AGENTS.md`、`CHANGELOG.md`、`.tools/` 审核包 |
| 结果 | 计划 `coframe.recovery-plan/v2` 全量绑定；started/succeeded 审计失败关闭；Owner Key/workspace realpath + 链接拒绝；新增 27 项测试，全量 **298/298 PASS**（0 skip，exit 0，137572.5447 ms） |
| 未做 | 未开始 MVP-02、未合并 main、未强推、未修改 FreeCut 上游、未改变 EditCommand/Timeline 契约、未关闭历史风险 |
| 证据 | `R00.2.5-T02-R2.1-report.md`、`R00.2.5-T02-status.json`、`docs/coframe-v2/evidence/R00.2.5-T02-R2.1/logs/`、`.tools/CoFrame-T02-R2.1-review-package.zip` |
| 下一步 | 负责人 + ChatGPT 独立复核；阶段不宣布 PASS |

## 000H. 2026-12-12 18:35 R00.2.5-T02-R2（历史快照，已被 R2.1 段取代）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.5-T02-R2（负责人 2026-12-12 任务书授权） |
| 状态 | `DONE_WAITING_INDEPENDENT_REVIEW`（工程与测试 `DONE`；负责人验收见下行；R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`） |
| 允许范围 | `workbench/src/{recovery-authorization,executor,principal,journal,command-schema}.mjs`、`workbench/bin/{coframe-edit,coframe-owner-console,coframe-recover}.mjs`、`workbench/tests/`、`docs/coframe-v2/{acceptance,security,edit-command-protocol.md}`、`docs/`、`AGENTS.md`、`CHANGELOG.md`、`.tools/` 证据与审核包 |
| 禁止范围 | `main` 合并、强推、改写历史、MVP-02/R01/Phase 08、删除历史测试或弱化断言、把 owner key/媒体/数据库放入仓库或审核包、把 `PASS_WITH_NOTES` 升级为 `PASS` |
| 负责人人工验收 | T01 `PASS_WITH_NOTES`（4 份视频）；T02-R1 `PASS_WITH_NOTES`（5 份视频 + 真实工作台 10 步操作）；日期 2026-12-12 |
| 结果 | 删除固定字符串恢复凭据；AI CLI `recover`/`migrate` fail-closed；owner 控制台 HMAC-SHA256 授权（plan 摘要 + 单次 nonce + TTL）；追加式恢复审计；只读诊断；Windows ACL 实测记为 `LOCAL_TRUSTED_OPERATOR_ONLY`；全量 **271/271 PASS**（0 skip，exit 0，57921.3843 ms） |
| 未完成 | 独立复核（负责人 + ChatGPT）；OS 级 key 隔离未实现；素材库仍 `DATASET_BLOCKED` |
| 证据 | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json`（revision R2）、`.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`、`.tools/r00.2.5-t02-r2/windows-acl.txt`、`.tools/CoFrame-T02-R2-review-package.zip` |
| 下一步 | 负责人与 ChatGPT 独立复核；复核通过后才讨论 R00.2.5 收口。MVP-02 仍需另行书面授权 |

```text
R00_2_5_T02_REVISION            = R00.2.5-T02-R2
R00_2_5_T02_ENGINEERING         = DONE
R00_2_5_T01_OWNER_ACCEPTANCE    = PASS_WITH_NOTES（2026-12-12）
R00_2_5_T02_R1_OWNER_ACCEPTANCE = PASS_WITH_NOTES（2026-12-12）
R00_2_5_T02_RECOVERY_AUTH       = DONE
R00_2_5_T02_DATASET             = DATASET_BLOCKED
R00_2_5_T02_ACCEPTANCE_RENDERS  = PASS_WITH_NOTES（720p 仅本地功能验收）
R00_2_5_T02_TESTS               = PASS（271/271）
R00_2_5_STAGE_STATUS            = IN_PROGRESS_NOT_PASS
R00_2_5_REMAINING_SUBTASKS      = NOT_GRANTED
MVP_02_AUTHORIZATION            = NOT_GRANTED
MAIN_MERGE                      = NOT_GRANTED
```

- 已解决缺陷：`coframe-edit.mjs` 曾以固定字符串 `RESTORE-VERIFIED-HISTORY` + 可伪造字段充当恢复授权，且 `migrate`
  被映射到 `recover`；现 AI 入口在规划/加锁前拒绝，恢复只走 owner 控制台一次性 HMAC 授权。
- 重跑史如实保留：18:20 266/271（3 个 CLI 用例仅因 DSH 沙箱禁止 spawn/管道 stdio 报 EPERM；2 个断言修正为
  “拒绝也写审计”“计划摘要先于 nonce 校验”，未弱化断言），18:27 沙箱外同代码 271/271。
- 未改历史 R1 日志、未删风险记录、未把 owner key 或媒体纳入版本库。

## 000. 2026-12-11 22:20 R00.2.5-T02-R1（历史快照，已被 R2 段取代）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.5-T02-R1（负责人 2026-12-11 修订任务书授权） |
| 状态 | `PENDING_ACCEPTANCE`（工程 `DONE`；负责人验收 `PENDING_OWNER_ACCEPTANCE`；素材库 `DATASET_BLOCKED`；成片 `PENDING_MANUAL`） |
| 允许范围 | `workbench/src/{principal,command-schema,executor,idempotency}.mjs`、`workbench/bin/{coframe-owner-console,coframe-edit,coframe-recover}.mjs`、`workbench/tests/`、`scripts/r00_2/`、`media_data/acceptance/HEBTU-Campus-V1/`、`docs/`、`AGENTS.md` |
| 禁止范围 | FreeCut 上游重写、数据库/栈替换、测试断言降级、历史验收结论、未授权媒体入库、购买素材、伪造负责人确认 |
| 结果 | 可信 `ai`/`owner` 通道与 owner 签名授权（HMAC-SHA256、nonce、120 s TTL、0600 仓库外密钥、审计 jsonl）；`authorizeCommand` 在指纹/加锁前失败关闭；真实子进程崩溃（exit 137）后新进程恢复且幂等、锁定仍生效；批回滚字节级证据；5 份 720p MP4 经真实导出 UI 产出（含 heb04 真实键盘删除 12→10 并持久化）；全量 **259/259 PASS**（+10，0 skip，exit 0，56190.942 ms） |
| 未完成 | 素材库 0/8 达标（5 份原件均 <1080p、3 份带第三方水印）→ `DATASET_BLOCKED`，需负责人决定接受 720p 例外或补 1080p；锁定 UI、浏览器人工编辑与 AI 的写入互斥（MVP-05 硬前置）；worker 导出路径未验证 |
| 证据 | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json`、`.tools/r00.2.5-t02-r1/evidence/logs/t02-r1-full-test.log`、`media_data/acceptance/HEBTU-Campus-V1/renders/`、`workbench/tests/{trusted-authority,real-process-crash}.test.mjs` |
| 下一步 | 负责人观看 5 份成片 + 决定素材例外 + 审阅 R1 证据；T01/T02 人工验收仍 `PENDING`；之后才可讨论 MVP-02 授权 |

```text
R00_2_5_T02_REVISION           = R00.2.5-T02-R1
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED
R00_2_5_T02_ACCEPTANCE_RENDERS = PENDING_MANUAL
R00_2_5_T02_TESTS              = PASS（259/259）
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_REMAINING_SUBTASKS     = NOT_GRANTED
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

- 已解决缺陷（按缺陷记录）：信任边界接入初期，锁命令在命令规范化/计划转换中丢失授权材料，真实 owner 锁定被误判为
  无授权而失败（`LOCK_REQUIRES_HUMAN` / `OWNER_GRANT_REQUIRED`）；修复为显式保留 `ownerGrant` 并由 `authorizeCommand`
  统一判定，8 项 `trusted-authority` 回归覆盖伪造 human/principal、真实 owner 加解锁、覆盖审计与整批拒绝。
- 重跑史如实保留：22:00 258/259（测试错称 `source.kind=human`）、22:09 218/259（fixture 缺失）、22:11 258/259
  （lock-race 脚本 `''` 拼接吞注释，换行 + 就绪屏障修复）；lock-race 间歇风险未关闭。

## 000. 2026-12-11 20:55 R00.2.5-T02（batchEdit + LockSet 最小机制 + HEBTU-Campus-V1，历史）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.5-T02（负责人 2026-12-11 任务书授权） |
| 状态 | `PENDING_ACCEPTANCE`（工程 DONE；负责人验收 `PENDING_OWNER_ACCEPTANCE`；素材库 `DATASET_BLOCKED`） |
| 允许范围 | `workbench/src/{command-schema,executor,op-plans,state-store,lock-set}.mjs`、`workbench/tests/`、`tools/media-quality-check.mjs`、`media_data/acceptance/HEBTU-Campus-V1/`、`docs/`、`.gitignore`、`AGENTS.md`、`README.md`、`CHANGELOG.md` |
| 禁止范围 | FreeCut 上游重写、数据库/栈替换、测试断言降级、历史验收结论、未授权媒体入库、购买素材 |
| 结果 | `batchEdit`（≤200 条、禁嵌套、禁夹带锁命令、`@opId.clipIds.N` 引用、单事务、失败整批回滚、提交前 revision+hash 复核）；`lockItems`/`unlockItems`（item/range、`LOCKED_RANGE_CONFLICT`、持久化、AI 不可建锁/覆盖）；素材库骨架 + 画质检测工具；新增 13 个测试，全量 249/249 PASS |
| 未完成 | 素材库 0 段（5 条候选均 UNKNOWN 授权、未下载，本机无外网）；E-01..E-05 高清成片 BLOCKED；锁定 UI（留至 MVP-05）；浏览器人工编辑与 AI 的写入互斥（MVP-05 硬前置） |
| 证据 | `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md`、`R00.2.5-T02-status.json`、`docs/acceptance/HEBTU-Campus-V1.md`、`.tools/r00.2.5-t02/full-test.log` |
| 下一步 | 负责人签署 T01 + 验收 T02 + 决定素材获取路线（购买 C1–C3 / 官方授权 / 自拍）；之后才可讨论 MVP-02 授权 |

```text
R00_2_5_T02_ENGINEERING        = DONE
R00_2_5_T02_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R00_2_5_T02_DATASET            = DATASET_BLOCKED
R00_2_5_T02_ACCEPTANCE_RENDERS = BLOCKED
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_REMAINING_SUBTASKS     = NOT_GRANTED
MVP_02_AUTHORIZATION           = NOT_GRANTED
```

## 000. 2026-12-11 19:50 V0.1-PRE-01（产品化立项与文档冻结，历史）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | MVP-00（产品需求、开源治理、当前验收准备） |
| 状态 | `DONE`（文档交付完成，等待负责人确认文档口径） |
| 允许范围 | `docs/V0.1_*.md`、`docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md`、`README.md`、`docs/ROADMAP.md`、`docs/PROJECT_STATUS.md`、`docs/FEATURE_MATRIX.md`、`docs/NEXT_TASK.md`、`docs/AGENT_HANDOVER.md`、`docs/agent/*`、`CHANGELOG.md`、`docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md`、`.gitignore`（如需） |
| 禁止范围 | 任何业务源码、FreeCut 上游、测试断言、数据库、既有验收结论、新依赖 |
| 结果 | 产出 6 份新文档 + 重写 README/ROADMAP + 更新 6 份状态文档 + T01 人工验收指南；4 份 MP4 哈希与证据索引一致；5 张预览图生成；`gh` 未登录 → About 只能输出待办 |
| 未完成 | GitHub About/Topics 更新（无认证）；业务能力（属 MVP-01..06，未授权） |
| 证据 | 本次 Git 提交；`docs/V0.1_PRODUCT_SPEC.md` 等；`.tools/r00.2.5-t01/renders/` |
| 下一步 | 负责人观看 4 份 MP4 → 给出 T01 结论 → 书面授权 T02 |

```text
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE（未改变）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS（未改变）
R00_2_5_REMAINING_SUBTASKS     = NOT_GRANTED
R01_AUTHORIZATION              = NOT_GRANTED
PHASE_08_AUTHORIZATION         = NOT_GRANTED
MVP_00_DOCS                    = DONE
```

## 000. 2026-12-11 18:50 R00.2.5-T01（addText + addTransition）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.5-T01（仅此子任务获授权） |
| 状态 | `PENDING_ACCEPTANCE`（工程 DONE；负责人验收 `PENDING_OWNER_ACCEPTANCE`） |
| 允许范围 | `workbench/src/command-schema.mjs`、`workbench/src/op-plans.mjs`、`workbench/tests/`、`docs/coframe-v2/`、`.tools/r00.2.5-t01/` |
| 禁止范围 | 生产 CoFrame 源码、测试断言降级、FreeCut 上游、现有验收工程、历史证据、Git 写操作 |
| 结果 | 真实执行 addText（rev 9→10，自动 overlay 轨）与 addTransition（rev 10→11，crossfade@45，startFrame 40）；继续拖动 rev 12；4 份 MP4 全部 1920×1080/30fps/170 帧；ffprobe 4/4、PSNR 帧级差异成立；单元+契约 18/18、集成 1/1、全量 236/236 |
| 已知边界 | 命令层无 `removeTransition`/`removeTrack` planner（上游 `removeTransition` 能力存在）；过渡撤销只能 UI Ctrl+Z；撤销后空 overlay 轨残留；关键字撤销不持久化 |
| 证据 | `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`、`R00.2.5-T01-evidence-index.json`、`.tools/r00.2.5-t01/` |
| 下一步 | 负责人查看 4 份 MP4 并按验收记录逐项判定；未确认前不得进入 R00.2.5 其余子任务、R01 或 Phase 08 |

```text
R00_2_STAGE_STATUS             = PASS_WITH_SCOPE（仅已授权范围）
R00_2_5_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00_2_5_T01_ENGINEERING_STATUS = DONE
R00_2_5_T01_OWNER_ACCEPTANCE   = PENDING_OWNER_ACCEPTANCE
R01_AUTHORIZATION              = NOT_GRANTED
PHASE_08_AUTHORIZATION         = NOT_GRANTED
```

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；有证据支持项认可，缺少完整记录的人工验收项列为负责人批准延期。
- 收口签署：`docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md`（延期项 P-1..P-6）。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：不覆盖 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- 已授权任务：**R00.2.5-T01（addText + addTransition）**，工程状态 `DONE`、负责人验收 `PENDING_OWNER_ACCEPTANCE`（见顶部最新段）；R00.2.5 阶段状态 `IN_PROGRESS_NOT_PASS`。风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN。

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

任务状态只允许：`TODO`、`IN_PROGRESS`、`IMPLEMENTED`、`IN_REVIEW`、`BLOCKED`、`PENDING_ACCEPTANCE`、`DONE`、`DEFERRED`。

## 000. R00.2-R1-OWNER-ACCEPTANCE-TURN3（2026-12-11）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2-R1（现有定向验收，不是新阶段） |
| 任务名称 | 负责人 7 片段工程验收记录只读核对 |
| 状态 | `PENDING_ACCEPTANCE`（工程产物已核对；过程计数与观察待负责人补充） |
| 允许范围 | 只读检查、真实编辑器只读加载核对、记录与动态文档更新 |
| 禁止范围 | 生产源码、测试断言、FreeCut 上游、工程文件、历史证据、Git 写操作 |
| 结果 | 13 片段（5/5/3）、分割点 30/100、联动拖动至 170、A2 −6 dB、重开 12/12 PASS；空档 100–170 归因手动拖动 |
| 未完成 | 撤销序列 13→13→10→7、重做序列 7→10→13→13 的计数；播放/45 帧连续性/−6 dB 听感/A1 跟随书面观察 |
| 证据 | `.tools/r00.2/owner-acceptance/07-acceptance/R00.2-R1-OWNER-ACCEPTANCE-RECORD-20261211-turn3.md`、`06-review/evidence-turn3/saved-state-check.json` |
| 下一步 | 负责人补齐记录并书面给出结论；不得进入 R00.2.5 |

## 00. R00.2-R1-EVIDENCE-ADDENDUM（2026-12-11）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2-R1（现有定向修复，不是新阶段） |
| 任务名称 | 证据一致性与测试补证（不改变风险状态、不宣布 PASS） |
| 状态 | `DONE`（工程范围）；风险仍为 `PENDING_OWNER_ACCEPTANCE` |
| 允许范围 | 文档一致性修正、补充测试、外部 ZIP 核验、动态文档更新 |
| 禁止范围 | 生产逻辑修改以让测试通过、Git 写操作、FreeCut 上游、历史证据删除、阶段门禁变更 |
| 结果 | 225/225 PASS；新增 3 项测试；ZIP 外部核验通过；未关闭任何风险 |
| 证据 | `docs/coframe-v2/acceptance/R00.2-R1-owner-acceptance-evidence-addendum.md` / `.json` |
| 下一步 | 负责人独立验收（`PENDING_OWNER_ACCEPTANCE`） |

## 0. R00.2-R1-SECOND-REPAIR（本轮，2026-12-10）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2-R1（**不是新阶段**，是现有定向修复任务的第二轮） |
| 任务名称 | 第二次独立技术审核六项缺陷修复与审核包交付 |
| 任务描述 | 复现并修复 A01/A02/A03/B01/C01/C02，新增回归测试，运行完整回归，生成验收文档与最终审核包 |
| 优先级 | P1 |
| 前置依赖 | 负责人本次书面任务；R00.2 授权已批准；不需要 R00.2.5 授权 |
| 允许修改范围 | `workbench/src/{state-store,journal,durable-fs,command-schema}.mjs`、`workbench/package.json`、`workbench/tests/`（仅新增）、`scripts/r00_2_r1/`、`docs/coframe-v2/acceptance/`（仅新增）、`docs/acceptance/phase-03-1-2-4-deferred-issues.json`、`docs/agent/` |
| 禁止修改范围 | FreeCut 上游；六种编辑工具语义；时间线 schema；原始 v1 sidecar / ledger / oplog / journal；历史报告与日志；旧备份；真实原始 MP4；`.env` 与凭证；`docs/11-development-roadmap.md` 阶段顺序 |
| 验收标准 | 六项缺陷在旧代码上可复现、修复后回归通过；既有 172 项测试全部保留并通过；新增 38 项回归通过；>64 MiB 账本真实追加通过；审核包在全新目录解压并哈希校验通过 |
| 当前状态 | `PENDING_ACCEPTANCE` |
| 实际完成结果 | 六项复现 27 项失败 → 修复后 38/38 PASS；`npm test` 210/210；集成 2/2；FreeCut 80/80；故障注入 10/10；24 进程锁竞争 5/5；媒体 22/22；安全扫描 0 finding；P1 登记 160 条一致；审核包已生成并在全新目录 240/240 哈希一致、`npm test` 193 pass / 17 显式跳过 / 0 fail |
| 相关代码路径 | `workbench/src/{state-store,journal,durable-fs,command-schema}.mjs`、`workbench/tests/{history-consistency,legacy-revision-conflict,corrupt-ledger-init,journal-afterhash,lock-exclusive-create,ledger-large-append}.test.mjs` |
| 相关测试证据 | `docs/coframe-v2/acceptance/R00.2-R1-final-test-matrix.md`、`docs/coframe-v2/acceptance/repair-artifacts/second-review-reproduction.md`、`.tools/r00.2-r1/repair-runs/second-review-repair/` |
| 是否需要人工确认 | **是**。负责人须独立复核；并决定 RISK-18（junction 路径包含，下一轮第一优先加固项）、RISK-24（死文件是否删除）、RISK-19（A01 门禁解除流程） |

### 0.1 本轮未执行（`NOT_RUN`）

| 项 | 原因 |
| --- | --- |
| 模型合规隔离 | 需 `http://127.0.0.1:4174/` 运行中预览服务 |
| 依赖漏洞 advisory 扫描 | 本地仅有 Maven OSV 数据；无 npm/PyPI；未授权联网 |
| FreeCut 全量 5,107 项 | 负责人未授权，以 80 项定向回归替代 |
| 真实断电 / 内核崩溃 | 仅进程终止与 fsync 路径 |

### 0.2 下一轮候选任务（**需负责人单独授权，本轮不得执行**）

| 候选 ID | 内容 | 依据 |
| --- | --- | --- |
| NEXT-R1-HARDEN-01 | 路径包含判定改用 `fs.realpathSync` 比较 / 拒绝 reparse point | RISK-18，第一优先 |
| NEXT-R1-HARDEN-02 | journal 校验要求 project step 必须在首位 | RISK-22 |
| NEXT-R1-HARDEN-03 | journal 哈希字段篡改也生成 conflict 记录 | RISK-23 |
| NEXT-R1-HARDEN-04 | A01 门禁的人工解除流程 | RISK-19 |
| NEXT-R1-PERF-01 | `auditV2History` 复用 executor 已解析的 ledger/oplog，避免重复全量解析 | RISK-04 |
| NEXT-R1-CLEAN-01 | 删除死文件 `workbench/src/state-store-r0024.mjs` | RISK-24 |

## 1. META-AGENT-01

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | 跨 Agent 基础设施 |
| 任务名称 | 建立持续开发与上下文交接机制 |
| 任务描述 | 让不了解聊天历史的新 Agent 能从仓库恢复项目上下文、当前状态、授权、Git 风险、测试和缺陷，并按统一协议交接 |
| 优先级 | P1 |
| 前置依赖 | 负责人本次书面任务；无需新业务阶段授权 |
| 允许修改范围 | `AGENTS.md`、`docs/agent/`、文档检查脚本、旧交接入口提示 |
| 禁止修改范围 | 业务源码、数据库、API、时间线、正式需求、阶段状态和历史验收结论 |
| 验收标准 | 必选文档完整；相对链接有效；JSON 和敏感模式检查通过；新 Agent 恢复模拟通过；Git 事实一致 |
| 当前状态 | DONE |
| 实际完成结果 | 建立 12 份主文档、历史归档、入口提示和检查脚本；两级文档检查 PASS |
| 相关代码路径 | `AGENTS.md`、`docs/agent/`、`scripts/agent/check_handoff_docs.ps1` |
| 相关测试证据 | `docs/agent/VALIDATION.md` |
| 是否需要人工确认 | 规则内容符合负责人本次指令；无需额外交接机制业务验收 |

## 2. OWNER-R00.1-R1-REVIEW

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.1-R1 |
| 任务名称 | 负责人人工工作台与成片验收 |
| 任务描述 | 使用真实浏览器操作工作台、观看四份成片、检查主观画质/音频/同步和播放器兼容性 |
| 优先级 | P1 |
| 前置依赖 | R00.1-R1 自动门禁已通过；负责人审核材料已生成 |
| 允许修改范围 | 仅填写人工验收记录、发现并提交缺陷，不自动改业务代码 |
| 验收标准 | `R00.1-R1-manual-checklist.md` 每项有真实 PASS/FAIL/NOT_RUN、现象、证据和负责人结论 |
| 当前状态 | DONE |
| 实际完成结果 | 负责人已完成真实操作与成片观看，结论记录于 `R00.1-final-review-and-acceptance.md`；`R00.1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER`；Codex 未独立验证该主观结论 |
| 相关代码路径 | `.tools/freecut-upstream/` 工作台、`.tools/r00.1-r1/` 成片与证据 |
| 相关测试证据 | `docs/coframe-v2/acceptance/R00.1-R1-test-results.md`、`R00.1-final-review-and-acceptance.md` |
| 是否需要人工确认 | 已确认；保留 7 项延期不视为关闭 |

## 3. R00.2-AUTH

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2 门禁 |
| 任务名称 | R00.2 启动授权决定 |
| 任务描述 | 在 R00.1 正式结论后，由负责人决定是否授权底座稳定化范围 |
| 优先级 | P1 |
| 前置依赖 | R00.1 阶段正式 PASS 或负责人书面范围性结论 |
| 允许修改范围 | 获得授权前无业务修改范围 |
| 验收标准 | 负责人书面授权、范围、交付物和门禁写入正式状态 |
| 当前状态 | DONE |
| 实际完成结果 | 负责人书面条件授权：`R00.2_AUTHORIZATION=APPROVED`，范围限于 R00.2.1–R00.2.4；R00.2.5 / R01 / Phase 08 未授权 |
| 相关代码路径 | 无（授权记录） |
| 相关测试证据 | `docs/coframe-v2/acceptance/R00.2-status.json`、`docs/acceptance/phase-03-1-2-4-deferred-issues.json` 的 `owner_authorization_record` |
| 是否需要人工确认 | 已确认 |

## 4. PHASE-08-AUTH

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | Phase 07.1 → Phase 08 门禁 |
| 任务名称 | Phase 08 启动授权决定 |
| 任务描述 | 负责人完成 Phase 07.1 视觉验收后，决定是否授权用户、项目、成员和权限体系 |
| 优先级 | P1 |
| 前置依赖 | `PHASE_07_1_STATUS` 获负责人 PASS/批准范围 |
| 允许修改范围 | 获得授权前无业务修改范围 |
| 验收标准 | `phase-08-next-stage-gate.md` 和状态文件正式更新 |
| 当前状态 | BLOCKED |
| 实际完成结果 | `PHASE_08_AUTHORIZATION=NOT_GRANTED` |
| 相关代码路径 | 无，因未授权 |
| 相关测试证据 | Phase 08 门禁和 Phase 07.1 状态 |
| 是否需要人工确认 | 是 |

## 5. R00.1-R1 已完成任务

### R00.1-R1-T01：render profile

| 字段 | 内容 |
| --- | --- |
| 描述 | 解决 lifecycle 的 `RENDER_PROFILE_MISMATCH` |
| 优先级/依赖 | P1；前置 R00.1 固定 FreeCut 基线 |
| 允许范围 | FreeCut headless profile、probe、测试和证据 |
| 验收标准 | 官方 Chrome lifecycle 通过，且有限/full 4:2:0 可验证、任意格式仍拒绝 |
| 状态/结果 | DONE；`shorts-h264-high-v2`，完整 Chrome PASS |
| 代码/证据 | `headless/lib/*`、`R00.1-R1-render-analysis.md`、色彩/导出 JSON |
| 人工确认 | 无（技术契约）；主观成片仍需负责人 |

### R00.1-R1-T02：中文 locale

| 字段 | 内容 |
| --- | --- |
| 描述 | 消除项目备份名称测试对宿主英文 locale 的依赖 |
| 优先级/依赖 | P2；前置 R00.1 单元测试失败复现 |
| 允许范围 | 项目名称相关测试 |
| 验收标准 | 中文、英文、混合、Unicode、emoji 和保存重开通过 |
| 状态/结果 | DONE；全量 5,107/5,107 |
| 代码/证据 | `src/features/projects/*`、`workspace-fs/projects.test.ts`、测试结果 |
| 人工确认 | 否 |

### R00.1-R1-T03：lint 审计

| 字段 | 内容 |
| --- | --- |
| 描述 | 统计并分类 443 条 warning，确认是否有新增高风险问题 |
| 优先级/依赖 | P2；前置最终源码 |
| 允许范围 | lint 审计与证据，不批量重构上游 |
| 验收标准 | 0 error、新增 warning key 0、高风险分类和延期理由记录 |
| 状态/结果 | DONE；443 warnings，新增 key 0 |
| 代码/证据 | `r001-r1-lint-audit.json`、lint 日志 |
| 人工确认 | 否 |

### R00.1-R1-T04：模型隔离

| 字段 | 内容 |
| --- | --- |
| 描述 | 禁止受限模型进入 CoFrame 正式模式 |
| 优先级/依赖 | P1；前置许可证审计 |
| 允许范围 | 模型策略、服务入口、缓存和测试 |
| 验收标准 | 0 forbidden weights、0 external startup requests、入口回归通过 |
| 状态/结果 | DONE；605 文件/0 forbidden/8 tests |
| 代码/证据 | `src/config/model-policy.ts`、`r001-r1-model-isolation.json` |
| 人工确认 | 商业发布许可证仍需负责人决策 |

### R00.1-R1-T05：真实成片

| 字段 | 内容 |
| --- | --- |
| 描述 | 生成并验证三份 R1 成片和一份 UI 导出 |
| 优先级/依赖 | P1；前置渲染修复 |
| 允许范围 | 测试工程、导出和媒体验证 |
| 验收标准 | H.264/AAC、尺寸/帧率正确、完整解码、音频非静音、音画时长差有界 |
| 状态/结果 | DONE；3/3 和 UI 成片均 PASS |
| 代码/证据 | `.tools/r00.1-r1/artifacts/`、`.tools/r00.1-r1/ui-e2e/`、导出 JSON |
| 人工确认 | 主观视频质量仍 PENDING |

### R00.1-R1-T06：真实浏览器工作台

| 字段 | 内容 |
| --- | --- |
| 描述 | 自动化真实 Chrome 的导入、拖放、播放、scrub、编辑、保存恢复和导出 |
| 优先级/依赖 | P1；前置工作台服务 |
| 允许范围 | Playwright 测试和证据，不模拟业务响应 |
| 验收标准 | 无意外页面/控制台错误，关键状态和导出可验证 |
| 状态/结果 | DONE；17 阶段/12 状态，导出 2,510,131 bytes |
| 代码/证据 | `scripts/r00_1/ui_workbench_e2e.mjs`、`r001-r1-ui-workbench-e2e.json` |
| 人工确认 | 原生手感和主观体验 PENDING |

### R00.1-R1-T07：验收材料

| 字段 | 内容 |
| --- | --- |
| 描述 | 整理 R00.1-R1 报告、测试、合规、人工清单和审核 ZIP |
| 优先级/依赖 | P1；前置 T01–T06 |
| 允许范围 | `docs/coframe-v2/`、`.tools/r00.1-r1/owner-review-package/` |
| 验收标准 | 真实文件、索引、ZIP 边界和哈希有效 |
| 状态/结果 | DONE；review/videos ZIP 已生成并审计 |
| 代码/证据 | `R00.1-R1-*`、`owner-review-package/REVIEW-INDEX.md` |
| 人工确认 | 负责人阅读与操作 PENDING |

## 6. R00.2 授权范围任务

### R00.2-T01：源码级融合审计

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.1 |
| 任务名称 | FreeCut / MakeMyClip / OpenCut Classic 源码级功能融合审计 |
| 任务描述 | 逐个源码事实确认时间线结构、动作接口、Undo/Redo、op log、revision、批量与原子、保存恢复、linked video/audio、渲染导出；给出具体融合矩阵 |
| 优先级 | P1 |
| 前置依赖 | `R00.2_AUTHORIZATION=APPROVED` |
| 允许修改范围 | `docs/coframe-v2/r002.1-fusion-matrix.md` |
| 禁止修改范围 | 上游源码、时间线契约、阶段门禁 |
| 验收标准 | 每个结论可指认到文件/函数；固定 commit 与许可证记录；明确不引入第二套编辑器 |
| 当前状态 | DONE |
| 实际完成结果 | 审计三仓库真实源码；识别 trim 有符号语义、重叠推挤、linked 自动扩展、导出 audio-context 限制、linked 对错位风险 |
| 相关代码路径 | `.tools/freecut-upstream/src/...`、`.tools/makemyclip-editor-upstream/src/timeline/`、`.tools/opencut-classic-upstream/apps/web/src/` |
| 相关测试证据 | `docs/coframe-v2/r002.1-fusion-matrix.md` |
| 是否需要人工确认 | 结论影响架构，已在 ADR-014 固化，需负责人知悉 |

### R00.2-T02：统一时间线契约

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.2 |
| 任务名称 | CoFrameTimeline/v1 与唯一权威编辑状态 |
| 任务描述 | 确立 FreeCut 为唯一可写状态，CoFrameTimeline/v1 为只读投影；统一时间单位与帧率换算；验证 29.97/23.976 精度 |
| 优先级 | P1 |
| 前置依赖 | R00.2-T01 |
| 允许修改范围 | `workbench/src/time.mjs`、`workbench/src/timeline-v1.mjs`、`workbench/tests/`、`docs/adr/014-*.md` |
| 禁止修改范围 | FreeCut project.json 格式、上游时间线 schema |
| 验收标准 | 非整数帧率一小时零漂移；投影字段与哈希稳定；哈希忽略 UI 状态 |
| 当前状态 | DONE |
| 实际完成结果 | 微秒 + 有理数帧率；10 项时间测试 + 6 项投影测试 PASS；ADR-014 采纳 |
| 相关代码路径 | `workbench/src/time.mjs`、`workbench/src/timeline-v1.mjs` |
| 相关测试证据 | `workbench/tests/time.test.mjs`、`workbench/tests/timeline-v1.test.mjs`、`.tools/r00.2/logs/workbench-tests.log` |
| 是否需要人工确认 | 否（技术契约） |

### R00.2-T03：结构化命令控制层

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.3 |
| 任务名称 | EditCommand/v1 与真实执行链 |
| 任务描述 | 版本化命令协议、revision 侧车、幂等索引、op log、verify-before-commit |
| 优先级 | P1 |
| 前置依赖 | R00.2-T02 |
| 允许修改范围 | `workbench/src/{command-schema,state-store,executor,workspace,freecut-bridge}.mjs`、`docs/coframe-v2/edit-command-protocol.md` |
| 禁止修改范围 | 绕过 FreeCut 动作层、新增第二套撤销栈 |
| 验收标准 | 陈旧命令被拒绝；拒绝路径不改文档；幂等可重放；日志 append-only |
| 当前状态 | DONE |
| 实际完成结果 | 8 项契约测试 + 5 项状态测试 PASS；端到端实测 rev 0→10、1 次 external change |
| 相关代码路径 | 同上 |
| 相关测试证据 | `workbench/tests/command-schema.test.mjs`、`state-store.test.mjs`、`integration-six-ops.test.mjs` |
| 是否需要人工确认 | 否（技术契约） |

### R00.2-T04：第一批六种真实剪辑工具

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2.4 |
| 任务名称 | addClip / moveClip / splitClip / trimClip / removeClip / setVolume |
| 任务描述 | 六种操作真实作用于 FreeCut 时间线；开发者入口；命令后继续手剪并保存重开；真实 MP4 导出 |
| 优先级 | P1 |
| 前置依赖 | R00.2-T03 |
| 允许修改范围 | `workbench/src/op-plans.mjs`、`workbench/bin/`、`workbench/README.md`、`scripts/r00_2/` |
| 禁止修改范围 | 使用 Mock 或独立 JSON 模拟编辑；改动上游动作语义 |
| 验收标准 | 六种操作真实生效；linked 一致；非法参数/越界/冲突/重复被拒；至少一份真实 MP4 |
| 当前状态 | DONE |
| 实际完成结果 | 30/30 测试 PASS；UI 观察 7→10→7→10→10 条目且 persisted；两份 MP4 各 10 项检查 PASS |
| 相关代码路径 | `workbench/src/op-plans.mjs`、`workbench/bin/coframe-edit.mjs` |
| 相关测试证据 | `docs/coframe-v2/acceptance/R00.2-test-results.md`、`.tools/r00.2/evidence/` |
| 是否需要人工确认 | **是**（`R00.2-manual-checklist.md`，主观质量与剪映对照） |

### R00.2-T05：负责人人工验收

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2 验收 |
| 任务名称 | R00.2 授权范围人工验收 |
| 任务描述 | 在真实编辑器打开命令工程、继续手剪、撤销重做、保存刷新、完整播放两份成片并与剪映对照 |
| 优先级 | P1 |
| 前置依赖 | R00.2-T04 |
| 允许修改范围 | 仅填写验收记录与提交缺陷 |
| 禁止修改范围 | 由 Agent 代填结论 |
| 验收标准 | 每项有真实 PASS/FAIL/NOT_RUN 与现象；负责人签署结论 |
| 当前状态 | PENDING_ACCEPTANCE |
| 实际完成结果 | 清单已就绪，未执行 |
| 相关代码路径 | `.tools/r00.2/workspace/`、`.tools/r00.2/artifacts/` |
| 相关测试证据 | `docs/coframe-v2/acceptance/R00.2-manual-checklist.md` |
| 是否需要人工确认 | 是 |

## 7. R00.2-R1（2026-12-10 定向修复）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2 授权范围内的可靠性定向修复（不改变 R00.2 阶段状态） |
| 任务名称 | 自主剪辑控制层可靠性定向修复 R1.1–R1.7 |
| 任务描述 | 修复幂等内容识别、编辑状态指纹覆盖、损坏侧车静默初始化；建立可靠提交与恢复；真实故障注入；真实成片变化验证；非阻断缺陷整理 |
| 优先级 | P1 |
| 前置依赖 | 负责人 R00.2-R1 书面授权；R00.2.1–R00.2.4 工程交付 |
| 允许修改范围 | `workbench/`、`scripts/r00_2_r1/`、`docs/coframe-v2/acceptance/R00.2-R1-*`、`docs/agent/`、`.tools/r00.2-r1/`、`.tools/r00.2/owner-review-package/REVIEW-INDEX.md` |
| 禁止修改范围 | FreeCut 上游语义、正式需求、阶段顺序与结论、数据库/API/契约、历史阶段报告、其他 Agent 未提交修改；不得 commit/push/reset/clean/stash |
| 验收标准 | 幂等/指纹/损坏侧车/提交恢复/故障注入/真实导出均有真实测试与证据；15 项门禁如实输出；不得用 Mock 标记生产路径 PASS |
| 当前状态 | PENDING_ACCEPTANCE |
| 实际完成结果 | R1.1–R1.7 工程完成：workbench 119/119、FreeCut 定向回归 80/80、模型隔离 PASS、成片变化验证 22 项断言 PASS、导出 renderPath 实测 `main-thread` |
| 相关代码路径 | `workbench/src/{edit-state-hash,idempotency,journal,state-store,executor,command-schema,workspace}.mjs`、`workbench/bin/coframe-edit.mjs`、`workbench/tests/`、`scripts/r00_2_r1/` |
| 相关测试证据 | `.tools/r00.2-r1/{logs,evidence,artifacts,ui}`、`docs/coframe-v2/acceptance/R00.2-R1-acceptance.md`、`R00.2-R1-status.json` |
| 是否需要人工确认 | 是（工程完成，等待负责人验收；Agent 不得自封 PASS） |

## 8. R00.2-R1 定向审核修复（2026-12-10）

| 字段 | 内容 |
| --- | --- |
| 所属阶段 | R00.2-R1 directed repair |
| 任务名称 | R1-FIX-01 至 R1-FIX-12 |
| 任务描述 | 修复 legacy 迁移、revision 恢复、人工 journal 冲突、partial append、torn tail、锁、journal/sidecar schema、replay、P1/许可证/安全证据和复现包 |
| 优先级 | P1 |
| 前置依赖 | 负责人提供的 R00.2-R1 定向修复任务书 |
| 允许修改范围 | `workbench/`、`scripts/r00_2_r1/`、`docs/coframe-v2/acceptance/R00.2-R1-*`、`docs/agent/`、唯一缺陷登记、`.tools/r00.2-r1/repair-evidence/` |
| 禁止修改范围 | FreeCut 上游、历史日志/MP4/证据、正式需求和阶段顺序 |
| 验收标准 | 原 119 项不回退；新增全部定向测试、真实 FreeCut 集成、80 项定向、22 项媒体、许可证/SBOM、P1 与复现包证据；等待负责人结论 |
| 当前状态 | PENDING_ACCEPTANCE |
| 实际完成结果 | `npm test` 172/172、integration 2/2、FreeCut 80/80、故障注入 10/10、媒体 22/22、模型隔离 PASS、静态安全 PASS_WITH_BOUNDARY、P1 PASS_WITH_BOUNDARY、最终解压包 172/172 且 0 skipped |
| 相关代码路径 | `workbench/src/{durable-fs,journal,state-store,idempotency,executor,workspace}.mjs`、`workbench/tests/`、`scripts/r00_2_r1/` |
| 相关测试证据 | `.tools/r00.2-r1/repair-evidence/`、`R00.2-R1-repair-test-matrix.md` |
| 是否需要人工确认 | 是；整体 `PENDING_OWNER_ACCEPTANCE` |

## 9. 后续任务登记规则

- 新任务必须分配稳定 ID 和所属路线/阶段。
- 不得仅写“继续完善”“优化系统”等模糊描述。
- 未验证实现只能标记 `IMPLEMENTED` 或 `IN_REVIEW`。
- 等待人工、授权或外部环境的任务使用 `PENDING_ACCEPTANCE` / `BLOCKED`。
- 阶段 PASS 单独记录在 `TEST_ACCEPTANCE.md` 和正式状态 JSON；DONE 任务数量不能推断阶段 PASS。
