# CoFrame 跨 Agent 交接文档

更新日期：2026-12-13（MVP-02.1-R2 缓存身份与重复分析修复完成；等待独立审核；真实模型 D 阶段等待负责人决策）
读者：从未接触本项目的新 Agent / 新会话 / ChatGPT。
读完后你应当能：说明项目背景、启动项目、找到关键代码、判断真实进度、遵守规范、知道下一步做什么。

> **本次（MVP-02.1-R2）改动**：在 `fix/mvp-02.1-provider-safety-r1` 追加缓存身份绑定与重复语义分析修复；
> 缓存 `projectId/assetId/sourceHash` 与 manifest/预期 analysis 路径绑定，关键帧边界由可信请求身份决定；
> 模型证据 ID 改为按请求派生，重复分析不再产生重复 ID；A07 改为真实 Mock Fetch 计数；新增 11 项测试，原 382 项保留，全量 **393/393 PASS**。
> `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，`REAL_MODEL_TEST=NOT_RUN`，`MAIN_MERGE=NOT_GRANTED`。

> **MVP-02.1-R1 历史（保留）**：在 `fix/mvp-02.1-provider-safety-r1`（基线 `66e29e4`）修复 Provider 安全、缓存路径与语义契约；
> 缓存命中复验、关键帧词法/realpath/链接/大小/SHA-256 安全读取、外发授权双字段绑定、完整语义字段严格验证、
> 全时长关键帧覆盖与视觉证据 shotId 限制、外发审计六态；新增 37 项测试，原 345 项保留，全量 **382/382 PASS**。

> **MVP-02.1 历史（保留）**：新增 `workbench/src/understanding/`、`coframe-understanding` CLI/只读服务与 5 个测试文件；
> `CoFrameClipUnderstanding/v1` 独立持久化，FFprobe/FFmpeg 本地分析，可替换 OpenAI-compatible Provider，默认外发关闭，
> FreeCut 右侧最小只读面板。全量 **345/345 PASS**（0 skip，exit 0）。分支 `feature/mvp-02.1-multimodal-understanding`，
> 基线 `a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`。**D 阶段 `BLOCKED_PENDING_OWNER_MODEL_DECISION`，`REAL_MODEL_TEST=NOT_RUN`**。

> **R00.2.5-T02-R2.1-R1 历史（保留）**：`buildRecoveryPlan()` 显式检查 `coframe/` 自身与关键路径祖先链，
> Junction/符号链接/非目录/realpath 不一致 fail-closed，coframe 缺失但祖先安全时仍可恢复；Owner Key 最终组件始终
> `lstat`，dangling symlink 与非普通文件一律拒绝，不再用 `existsSync()` 判定链接。新增 14 项测试，
> 正式全量 **312/312 PASS**（0 skip，exit 0）。分支 `fix/r00.2.5-t02-r2.1-r1-path-guard`，
> 基线 `66b9213a76e7350fa54e1725cb196af0854f9945`。阶段仍 `IN_PROGRESS_NOT_PASS`，等待独立复核。

> **R2 历史（保留）**：负责人 2026-12-12 亲自观看 T01 4 份、T02-R1 5 份视频并实际操作真实工作台，
> 结论 `PASS_WITH_NOTES`，已正式归档（不升级为 PASS）；删除固定恢复字符串 `RESTORE-VERIFIED-HISTORY`，
> AI CLI `recover`/`migrate` 在规划与加锁前 fail-closed，恢复写操作只经 owner 控制台 HMAC-SHA256 一次性授权
> （绑定 plan 摘要/workspace/projectId/action/nonce/有效期），追加式恢复审计；Windows ACL 实测记为
> `LOCAL_TRUSTED_OPERATOR_ONLY`；全量 271/271 PASS。
> 成果在 `fix/r00.2.5-t02-r2-recovery-auth`（基线 `8786e2f`），真实提交/推送 SHA 见
> `docs/coframe-v2/acceptance/R00.2.5-T02-status.json -> git`。未进入 MVP-02，未合并 `main`，未宣布任何阶段 PASS。
> 权威文件：`docs/coframe-v2/acceptance/R00.2.5-T02-status.json`、`R00.2.5-T02-acceptance.md`、`R00.2.5-T01-acceptance.md`、
> `docs/coframe-v2/security/windows-owner-key-acl.md`、`docs/acceptance/HEBTU-Campus-V1.md`。

## 1. 项目一句话

同幕 CoFrame：以 AI 为主要生产力的专业可视化视频剪辑平台，基于 FreeCut 开源工作台二次开发，当前目标是尽快形成**真实可用**的 V0.1 产品原型。

## 2. 最新开发策略（2026-12-11 起）

**可用产品原型优先 → 真实用户体验 → 功能扩展 → 功能优化 → 自主核心算法深化 → 完整竞赛产品。**

复用优先、不做无必要重构、不重复开发已有功能、优先打通“素材理解 → 自动剪辑 → 可编辑时间线 → 局部精修 → 导出”闭环。

## 3. 当前开发阶段（必须记住的三句话）

1. R00.2 已按批准范围收口（`PASS_WITH_SCOPE`），但**阶段全量结论仍是 `IN_PROGRESS_NOT_PASS`**。
2. R00.2.5：T01（`addText` + `addTransition`）与 T02-R2/R2.1/R2.1-R1（`batchEdit` + LockSet + 可信人类权限 + 真实崩溃恢复 +
   恢复权限修复 + 素材库）工程均 `DONE`；负责人 2026-12-12 人工验收结论为 `PASS_WITH_NOTES`，2026-12-13 负责人确认
   `R00_2_5_STAGE_STATUS=PASS_WITH_SCOPE` 与 `R2_1_R1_INDEPENDENT_REVIEW=PASS_WITH_SCOPE`（仅限已确认范围）。
3. T02 素材库 `DATASET_BLOCKED`（5 份真实原件 389.26 s，均低于 1080p、3 份带抖音水印，0/8 段入库）；
   5 份 720p 功能验收成片负责人已观看（`PASS_WITH_NOTES`，非高清演示件）。
4. MVP-02.1 已由负责人 2026-12-13 任务书直接授权：A/B/C/E/F 与 R1 安全修复完成，D 因无批准模型/Key/素材而 `BLOCKED`，
   G 人工验收 `PENDING`，`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`。MVP-02.2+、R01、Phase 08、
   R00.2.5 其余子任务均 `NOT_GRANTED`，`main` 合并未授权。**不得**自行开始下一阶段。

## 4. 当前分支与基线

- 分支：`fix/mvp-02.1-provider-safety-r1`，HEAD `66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`，直接父提交 `728a9eebaa8353677268e88e33a27088ab179250`；任务书所称父提交 `a8e216af4b72fd8d282f6927dbd05cf3bc600cfa` 实际为 HEAD~2（未 rebase/reset）。
- 当前 HEAD：本地提交/推送 SHA 见最终交接；本文件不写死易过期的 SHA。R00.2.5 历史分支全部保留。
- MVP-02.1 改动：`workbench/src/understanding/*`、`workbench/bin/coframe-understanding.mjs`、
  `workbench/tests/understanding-*.test.mjs`、`workbench/package.json`、`docs/coframe-v2/mvp-02.1/*`、状态文档。
  `docs/coframe-v2/{acceptance/*,security/*,edit-command-protocol.md}`、`AGENTS.md`、`docs/*`；`.tools/` 证据与审核包被 Git 忽略
- 远程：`https://github.com/sjhoaidjaoi/coframe.git`
- FreeCut 上游：`.tools/freecut-upstream`（commit `5ceeeb38…`，**有未提交修改，禁止 reset/clean**）

## 5. 已完成工作（摘要）

| 领域 | 成果 | 证据 |
| --- | --- | --- |
| 工作台 | FreeCut 多轨时间线/预览/手动编辑/导出真实可用 | Chrome UI 自动化 |
| Provider 安全 R1/R2 | 缓存复验、关键帧安全读取、外发双字段授权、严格语义契约、视觉证据 shotId、六态外发审计；R2 缓存身份绑定、重复分析证据 ID、A07 真实 Fetch 计数 | `workbench/tests/understanding-*.test.mjs`，48 项；全量 393/393 |
| 命令层 | `EditCommand/v1` 8 个 planner + `batchEdit` 原子批量 | `workbench/tests/`，271/271 |
| 事务 | journal/quarantine/幂等/项目锁/只读 state | R00.2-R1 故障注入测试 |
| 权限 | 可信人类权限边界：ai\|owner 双通道、owner-grant HMAC + 120 s TTL、owner key 0600 在仓库外 | `workbench/tests/trusted-authority.test.mjs`（8 项） |
| 恢复授权 | owner-HMAC 一次性授权（plan 摘要 + workspace/projectId 绑定 + nonce + TTL）；AI recover/migrate fail-closed | `workbench/tests/recovery-authorization.test.mjs`（11 项） |
| 恢复 | 真实子进程崩溃恢复：exit 137 → fresh-process recover（R2 起经 owner 控制台）→ 幂等重放 → LockSet 重启存活 | `workbench/tests/real-process-crash.test.mjs`（1 项） |
| 时间基 | 有理数帧率、微秒精度、只读投影 | `workbench/tests/time.test.mjs` |
| 后端 | FastAPI + MySQL + Worker + 11 组路由 | 各 Phase 状态 JSON |
| 算法 | coshot/cokey/coquality/coaudio/cosense/coalign/eventgraph/storyopt | `algorithms/src/`，阶段验收 |
| Android | Kotlin/Compose 骨架 | 历史构建/lint 通过 |
| T01 | addText/addTransition 真实执行 + 4 份真实 MP4 | `.tools/r00.2.5-t01/` |
| T02 | batchEdit 原子批量 + 幂等 + LockSet 最小机制 + 可信权限 + 恢复权限修复 + 真实恢复 | `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`（271/271） |
| 渲染 | 5 份 720p 功能验收成片（真实工作台 UI 导出，负责人 2026-12-12 已观看） | `media_data/acceptance/HEBTU-Campus-V1/renders/`，`PASS_WITH_NOTES` |
| 素材库 | HEBTU-Campus-V1 收到 5 份真实原件（389.26 s），0 段达 1080p | `docs/acceptance/HEBTU-Campus-V1.md`，`DATASET_BLOCKED` |

## 6. 未完成工作（V0.1 缺口）

1. `batchEdit` 原子批量已实现（T02）；前端批量选中与撤销接入未做。
2. AI 模型真实接入层（MVP-02.1-D，已授权但 `BLOCKED_PENDING_OWNER_MODEL_DECISION`）；剪辑助手属 MVP-02.2+（**未授权**）。
3. 素材理解语义结果接入工作台（本地只读面板已完成；真实语义依赖 D）。
4. StoryOpt 输出 → 可编辑工作台时间线（**AI 剪辑引擎整体未实现**，见 `docs/V0.1_AI_EDITING_ENGINE.md`）。
5. DeltaEdit 局部精修产品化 + 锁定 UI（命令层 LockSet 已有，界面与自然语言解锁未实现）。
6. 工作台 ↔ 后端统一项目模型与 HTTP API。
7. 参考作品理解、多人协同、Android 端到端。
8. 9:16 导出预设未验证；V0.1 评测集与盲评未建立。
9. 标准素材库 HEBTU-Campus-V1 已收到 5 份负责人提供原件（389.26 s），但全部低于 1080p、3 份带抖音水印，
   0/8 段正式入库（`DATASET_BLOCKED`）；五份 720p 验收成片仅本地功能验收（`PENDING_MANUAL`）。
10. 1080p 素材升级与产品级画质预览尚未完成；导出 worker 在本机回退主线程。

## 7. 关键技术决策（不要推翻）

- ADR-014：FreeCut 是唯一权威可写编辑状态，`CoFrameTimeline/v1` 只读；不存在第二套时间线/撤销栈。
- 时间基：有符号 64 位微秒，区间左闭右开；帧率用有理数。
- AI 输出必须落为版本化、可验证、可撤销的结构化命令，不能直接改 store/DOM。
- 模块化单体 + MySQL 8.x + 独立 Worker，不拆微服务。
- FFmpeg/FFprobe 参数数组调用，禁止字符串拼接。
- 批量编辑不得并入 FreeCut UI 撤销栈（批量 ≠ 一次 UI 撤销）。

## 8. 重要文件路径

| 用途 | 路径 |
| --- | --- |
| Agent 强制入口 | `AGENTS.md` |
| 当前状态 | `docs/agent/CURRENT_STATE.md`、`docs/PROJECT_STATUS.md` |
| 功能矩阵 | `docs/FEATURE_MATRIX.md` |
| 路线 | `docs/ROADMAP.md`（当前 MVP-00..06）、`docs/coframe-v2/mvp-prototype-roadmap.md`（历史编号） |
| 产品规格 | `docs/V0.1_PRODUCT_SPEC.md` |
| AI 引擎方案 | `docs/V0.1_AI_EDITING_ENGINE.md` |
| 评测方案 | `docs/V0.1_EVALUATION_PLAN.md` |
| 算法复用 | `docs/V0.1_ALGORITHM_REUSE.md` |
| 开源合规 | `docs/OPEN_SOURCE_ADOPTION.md`、`THIRD_PARTY_NOTICES.md` |
| T01 人工验收 | `docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md` |
| T02 状态与验收 | `docs/coframe-v2/acceptance/R00.2.5-T02-status.json`、`R00.2.5-T02-acceptance.md` |
| 标准素材库 | `docs/acceptance/HEBTU-Campus-V1.md`、`media_data/acceptance/HEBTU-Campus-V1/` |
| 批量/锁定协议 | `docs/coframe-v2/edit-command-protocol.md`、`workbench/src/lock-set.mjs` |
| 下一任务建议 | `docs/NEXT_TASK.md` |
| 架构 | `docs/ARCHITECTURE.md`、`docs/agent/ARCHITECTURE.md` |
| 规范 | `docs/DEVELOPMENT_GUIDELINES.md`、`docs/agent/DEVELOPMENT_RULES.md` |
| 缺陷 | `docs/agent/KNOWN_ISSUES.md`、`docs/acceptance/phase-03-1-2-4-deferred-issues.json` |
| 验收 | `docs/coframe-v2/acceptance/` |
| 命令层 | `workbench/src/` |
| 后端 | `backend/src/coframe_backend/` |
| 算法 | `algorithms/src/` |
| 环境 | `docs/agent/ENVIRONMENT.md` |

## 9. 运行与测试命令

```powershell
# 工作台单测（沙箱内必须加 --test-isolation=none，否则 node:test 子进程 spawn 会 EPERM）
cd workbench
node --test --test-isolation=none --test-concurrency=1 "tests/*.test.mjs"

# 单文件
node --test --test-isolation=none tests/command-schema.test.mjs

# 后端（需 .venv + MySQL，未在本次任务验证）
python -m uvicorn coframe_backend.main:app --reload
```

环境变量模板：`.env.example`。实际 `.env` 不入库、不得外传。

## 10. 已知问题与风险（Top）

1. 负责人 T01/T02-R1 人工验收已完成并归档（`PASS_WITH_NOTES`，2026-12-12）；R2/R2.1/R2.1-R1 与 R00.2.5 阶段已由负责人
   2026-12-13 确认 `PASS_WITH_SCOPE`（仅限已确认范围）；素材库 `DATASET_BLOCKED`，720p 成片仅本地功能验收。
2. `removeTransition` 曾被误记为“上游缺失”；上游**已有**处理器，缺的是命令层 planner（已更正）。
3. R00.2 延期项 P-1..P-6、风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 仍 OPEN。
4. Phase 03 历史口径冲突（总体 OWNER_REVIEW_REQUIRED vs 子阶段 PASS_WITH_APPROVED_SCOPE）未解决，禁止自行升级。
5. 旧 Phase 路线与 R00.x 路线映射 `UNVERIFIED`。
6. 沙箱内无法运行真实子进程测试，涉及 spawn 的用例记 BLOCKED 而非 FAIL（271/271 在具备子进程权限的环境取得）。
7. T02-R2 已知限制：`LOCAL_TRUSTED_OPERATOR_ONLY`（同账户进程可读 owner key，无 OS 级隔离）；owner key 丢失即无法再签发恢复授权；
   nonce 在恢复前消费，恢复崩溃需重新签发；`migrate` 未实现（明确拒绝）。
8. T02-R1 既有限制：`moveClip` 不校验片段重叠（未改）；浏览器人工编辑不持有项目锁
   （AI 与人工写入互斥为 MVP-05 硬前置）；lock-race 风险记录仍 OPEN（争用脚本注释吞行已修复，需重复运行确认稳定）；
   导出 worker 回退主线程（`renderWorkerFallbackObserved`）。

## 11. 当前授权范围

- 已授权且已执行：R00.2.1–R00.2.4、R00.2-R1、R00.2.5-T01 与 T02（含 R1 + R2 + R2.1 + R2.1-R1：`batchEdit` + LockSet + 可信人类权限 +
  真实崩溃恢复 + 恢复权限修复 + 素材入库 + 验收渲染 + 负责人验收归档），以及 MVP-02.1（含 R1 安全修复与 R2 定向修复）。
- 允许：独立复核准备、文档维护、缺陷登记、素材授权路线调研（不导入/不处理/不外发）。
- 不允许：MVP-02.2+、R00.2.5 其余子任务、R01、Phase 08+、FreeCut 上游修改、数据库迁移、合并 `main`、强推。

## 12. 下一步

1. 负责人与 ChatGPT 独立审核 MVP-02.1-R2 diff、11 项新增定向测试、393/393 日志与 R2 审核包；审核前不得合并 `main`。
2. 审核通过后，负责人再决定 MVP-02.1-D 的模型/供应商/Key/素材/外发字段；`REAL_MODEL_TEST` 保持 `NOT_RUN`。
3. 素材库：负责人补充 ≥8 段干净 1080p 校园素材后，再重做高清验收渲染；720p 不作为高清依据。
4. MVP-02.2+ 仍需另行**书面授权**（自动成片、自然语言批量剪辑、多人协同等）；同时决策旧 Phase 路线与 R00.x 路线的正式映射。

## 13. 接手后必须执行的检查（按顺序）

1. `pwd`，确认在 `C:\Users\wangiii\Desktop\coframe`。
2. 读 `AGENTS.md` → `docs/PROJECT_STATUS.md` → 本文件 → `docs/agent/CURRENT_STATE.md` → `docs/NEXT_TASK.md`。
3. `git status --short --branch`、`git log -3`、`git rev-parse HEAD`。
4. 检查 `.tools/freecut-upstream` 的 `git status`（独立仓库）。
5. 打开与任务相关的真实源码与测试，不看文件名猜结论。
6. 核对文档、代码、Git、测试证据是否一致；有冲突先记录再问负责人。
7. 确认本次任务已有负责人授权与明确文件范围，再开始修改。
