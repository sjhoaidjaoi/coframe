# CoFrame 2.0 原型优先开发路线（MVP-01 → V0.1）

- 文档性质：**策略调整记录 + 现状核实 + 旧路线映射 + 下一任务建议**。
- 依据：负责人 2026-12-11 书面指令（开发策略调整为“可用产品原型优先”）。
- 效力：**不构成任何阶段授权，不改变任何正式阶段状态**。阶段状态仍以
  `docs/agent/CURRENT_STATE.md`、`docs/agent/ROADMAP.md` 与 `docs/coframe-v2/acceptance/*.json` 为准；
  下一阶段仍需负责人书面授权。
- 生成时间：2026-12-11 18:55（Asia/Shanghai）
- 生成时事实基线：根仓库 `main` @ `4cf0e0a1b1bf7b3d42daa8a84926c27caa96fac4`（ahead 1，工作树大量未提交）；
  FreeCut 固定基线 `5ceeeb388eef5423640b7db157706274bf1b8165`（工作树未提交）。

---

## 1. 现状核实结论（对应任务 1–4）

### 1.1 R00.2 `PASS_WITH_SCOPE` 授权是否写入状态文件

**结论：已正确写入机器可读状态文件与三份动态交接文档；但入口文档未同步，存在 5 处冲突，新 Agent 会被误导。**

| 位置 | 记录 | 判定 |
| --- | --- | --- |
| `docs/coframe-v2/acceptance/R00.2-status.json` | `stage_status=PASS_WITH_SCOPE`、`owner_manual_acceptance=PASS_WITH_SCOPE`、`scope_signoff.authorization_ref=m01105`、`stage_pass=false` | ✅ 正确，含“非阶段全量通过”边界 |
| `docs/agent/CURRENT_STATE.md` / `HANDOFF.md` / `TASKS.md` 顶部 | 同一组状态 + 收口签署 + 延期 P-1..P-6 | ✅ 正确 |
| `docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md` | 收口范围、延期、风险清单 | ✅ 正确 |
| `AGENTS.md` §2 状态块（2026-12-09） | `R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS`、`R00_2_5_AUTHORIZATION=NOT_GRANTED` | ❌ 过期 |
| `docs/agent/ROADMAP.md` §0（同文件） | `R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS`、`R00_2_R1_OWNER_ACCEPTANCE=PENDING`、`R00_2_5_AUTHORIZATION=NOT_GRANTED` | ❌ 与同文件 000 段自相矛盾 |
| `docs/agent/TEST_ACCEPTANCE.md` §5 | `R00.2=IN_PROGRESS_NOT_PASS`、`R00.2.5=NOT_GRANTED` | ❌ 过期 |
| `docs/agent/CURRENT_STATE.md` §8 | “`R00.2.5` 及之后…均未授权” | ❌ 与同文件顶部 `R00_2_5_AUTHORIZATION=APPROVED（仅 T01）` 冲突 |
| `R00.2-status.json` `authorization.authorized_scope` | 数组含 `R00.2.5-T01`，而同一文件 `boundary` 声明不含 R00.2.5 | ⚠️ 措辞歧义，需说明“范围容器 vs 已授权子项” |

**处理建议**：先做一次**纯文档同步**（不改任何语义、不改阶段结论），把上述 5 处改为与 `R00.2-status.json` 一致；
`AGENTS.md` 属跨 Agent 强制入口，修正前需负责人确认口径（本次未改）。

### 1.2 R00.2.5-T01（`addText` / `addTransition`）实际完成情况

**结论：工程实现真实完成、证据链完整；负责人人工验收已于 2026-12-12 完成（`PASS_WITH_NOTES`，4 份视频，非高清成片验收）。**
（历史：2026-12-11 判断曾为 `PENDING_OWNER_ACCEPTANCE`，已被负责人书面结论取代，原文保留作为记录。）

三层核对结果：

1. **代码层**：`command-schema.mjs` 的 `OPERATION_TYPES` 为 8 项（新增 `addText`、`addTransition`）；
   `op-plans.mjs` 有对应 planner（`planAddText`、`planAddTransition`）；`EditCommand/v1` 外壳、修订号、幂等、事务日志未改。
2. **产物层**：`.tools/r00.2.5-t01/renders/` 下 4 份 MP4 的字节数与 SHA256 与验收文档逐字一致
   （baseline 4,968,953 / `83143c…`；text-only 5,015,372 / `ad3328…`；transition-only 5,003,520 / `fdc9ae…`；
   combined 5,020,711 / `684e69…`），说明文档引用的证据不是伪造或事后替换的。
3. **测试层**：记录为契约 8/8、计划单测 10/10、真实 Chrome 集成 1/1、workbench 全量 236/236（exit 0），
   日志 `.tools/r00.2.5-t01/full-test.log`。

**本次独立复核的限制（必须如实记录）**：在 DSH Windows 沙箱下执行
`node --test …` 会被 `spawn EPERM` 阻断（Node test runner 子进程管道被沙箱禁止），
因此**未能独立复跑**；这不构成 `FAIL`，但下一轮应在非沙箱环境复跑一次并留日志。
本次仅完成“文件存在性 + 源码静态核对 + 产物哈希核对 + 日志核对”。

**发现的文档事实错误（P1 文档缺陷，建议下一轮修正）**：

- `t01-edit-command-contract.md` §1 称“上游没有 `removeTransition`（`edit-op-support.ts` 的 `EditOperationName` 不含它）”，
  §3.3 与 §10 沿用该结论；`KNOWN_ISSUES.md` 的 `T01-TRANSITION-UNDO-01` 也写“上游无 `removeTransition`”。
- 实际固定基线：`.tools/freecut-upstream/src/headless/edit-op-support.ts:18-37` 的 `EditOperationName` **包含** `removeTransition`；
  `edit-ops.ts:199-205` 有 `applyRemoveTransition` 且注册在 `OP_HANDLERS`（:461）。
- 因此真实原因是**命令层没有实现 `removeTransition` planner**，不是上游缺能力。
  `removeTrack` 则确实不存在（`OP_HANDLERS` 无该项），`T01-OBSOLETE-OVERLAY-01` 结论成立。
- 影响：`T01-TRANSITION-UNDO-01` 的处置与工作量被高估；它可以在一个小任务内关闭，不必等上游。

**其余 T01 边界（文档已登记，结论不变）**：文本/音频不参与画面过渡；过渡跨切点居中且受两侧 handle 限制；
同一对片段仅允许一个过渡；键盘撤销不持久化；`removeTrack` 缺失导致空 overlay 轨残留。

### 1.3 已有能力盘点（可复用资产）

| 层 | 已具备 | 证据/位置 | 可复用性 |
| --- | --- | --- | --- |
| 工作台（FreeCut） | 多素材导入、多轨时间线、预览、手动剪辑、撤销重做、保存恢复、浏览器内 MP4 导出（1920×1080 / 30fps / H.264+AAC）、场景/字幕等分析服务 | R00.1、R00.1-R1 记录；`.tools/freecut-upstream` | ★★★ 直接作为 V0.1 编辑器外壳 |
| AI 编辑命令层（workbench） | `EditCommand/v1`、`EditResult/v1`、revision 侧车、幂等、append-only oplog、预写事务日志、reconcile/recover、state hash v2、`CoFrameTimeline/v1` 投影、8 种操作 | `workbench/src/*.mjs`、`docs/coframe-v2/edit-command-protocol.md` | ★★★ AI 写入时间线的唯一合法通道 |
| 旧后端（Python） | FastAPI 模块化单体：media、task、analysis、alignment、eventgraph、storyopt、storyrender、autoedit；MySQL + Alembic（head `0011_phase070`） | `backend/src/coframe_backend/*` | ★★ 媒体/任务/分析基座，按需接入 |
| 算法包 | `coshot`（镜头）、`cosense`（语音/视觉特征）、`coalign`（对齐）、`eventgraph`（事件图）、`storyopt`（候选/评估/音乐/渲染计划）、`coaudio`、`coquality`、`cokey`；`deltaedit` 仅 README | `algorithms/src/*` | ★★★ MVP-03/04 的决策内核候选 |
| 契约包 | alignment、analysis、auto_edit、derivative、edit、eventgraph、media、story_render、storyopt、task、time | `contracts/src/coframe_contracts/*` | ★★ 跨端契约 |
| Android | Kotlin/Compose/CameraX/Media3 壳与基础页面 | `android/` | ★ V1.0 移动端 |
| 评测/数据 | `evaluation/`、`datasets/`、`tests/` | 根目录 | ★★ 质量对照与回归 |

**结论**：V0.1 不需要新编辑器、不需要新时间线契约、不需要重写媒体层；缺的是
“**AI 决策 → 批量命令 → 助手交互**”这三段。

### 1.4 缺失能力（按 V0.1 闭环排序）

1. **批量事务** `batchEdit`（一次提交整份剪辑方案；失败全量回滚）——当前只能一条命令一个事务。
2. **AI 模型接入层**（本地/云、密钥管理、隐私授权、超时与重试、结构化输出约束）。
3. **剪辑助手交互**（读取时间线与素材、自然语言指令、方案预览与确认、应用与撤销）。
4. **素材理解落地**（镜头切分/关键帧/字幕/质量打分 → 结构化 material index；算法有，接入无）。
5. **自动成片决策**（选片、排序、节奏、转场、字幕、音乐 → `EditBatch`；`storyopt`/`autoedit` 尚未接命令层）。
6. **补充编辑工具**：`setTransform`、`addEffect`、`removeTransition`、`removeTrack`（上游均有除 `removeTrack` 外的能力）。
7. **质量预检与返修**、**侧车与 project.json 分叉处置（P-6）**、**导出 worker 主线程回退（性能）**。
8. **工程化缺口**：对外 HTTP API、项目/素材授权、Web 与 Python 渲染一致性（R01 范围）。

### 1.5 未关闭风险（不能因转原型而消失）

| 类别 | 内容 | 来源 |
| --- | --- | --- |
| 缺陷台账 | 162 条：P0=0 / P1=86 / P2=65 / P3=11；OPEN=21 | `docs/acceptance/phase-03-1-2-4-deferred-issues.json` |
| 可靠性 | D-1..D-6、RISK-18（junction 越界写入）、RISK-19/20/21/23、RISK-24（无用副本文件） | `R00.2-R1-final-risk-register.md` |
| 产品 | Phase 07.1 视觉质量未通过“短片段拼贴”判断；缺少剪映对照的真实实验 | `TEST_ACCEPTANCE.md` §4 |
| 授权/路线 | 双路线映射 `UNVERIFIED`；Phase 03 总体状态历史冲突 | `ROADMAP.md` §3 |
| 合规 | FFmpeg GPLv3 分发、H.264/AAC 专利、MusicGen CC BY-NC、CLAP/LFM 等模型许可 | `KNOWN_ISSUES.md` §5 |
| 数据一致性 | 浏览器保存不写侧车，13 片段工程与侧车 7 片段分叉（P-6） | `R00.2-owner-scope-signoff.md` |
| 并发 | 浏览器编辑器不遵守项目锁，AI 与人工并发只能“检测并拒绝” | `CURRENT_STATE.md` §8 |
| 证据 | T01 的测试、验收文档与状态 JSON **均未提交**（工作树中）；无授权不得 commit | `git status` |

---

## 2. 旧路线 → 新 MVP 路线映射（对应任务 5）

原则：**已完成且可用的不重做；未完成的按“是否直接提高产品可用性”重新排序；旧阶段编号保留为证据来源，不再作为执行顺序。**

| 旧资产 | 新位置 | 处理方式 |
| --- | --- | --- |
| Phase 00（需求冻结）、Phase 01（工程基础/MySQL）、Phase 02（媒体引擎） | 基础层（已完成） | 复用，不重做 |
| Phase 03（素材特征分析，含冲突） | **MVP-03 素材理解** | 复用契约与算法；冲突状态由负责人统一说明，不自行升级 |
| Phase 04 CoAlign / Phase 05 EventGraph | **MVP-03/04**（跨设备对齐、事件组织） | 复用算法包；先做单机可用路径，再启用跨设备 |
| Phase 06 StoryOpt | **MVP-04 自动成片** | 复用候选/评估/渲染计划；输出改为 `EditBatch` |
| Phase 07 / 07.1（成片与视觉质量） | **V0.2 质量对照** | 作为“与剪映对照”的评测基线，不再作为门禁前置 |
| Phase 08（权限/协作） | **V1.0** | 继续 `NOT_GRANTED` |
| Phase 09 Android / 10 DeltaEdit / 11 渲染分享 / 12 性能 / 13 实验 / 14 开源 | **V1.0** | 未授权，保持 |
| R00.1 + R00.1-R1（FreeCut 底座） | **V0.1 编辑器外壳** | 已完成，直接复用 |
| R00.2.1–R00.2.4（契约、命令层、六工具） | **MVP-01（已完成部分）** | 不重做 |
| R00.2.5-T01（addText/addTransition） | **MVP-01（已完成部分）** | 待人工验收，不重做 |
| R00.2.5 其余疑似范围 | **MVP-01（batchEdit、setTransform、addEffect、removeTransition）+ MVP-02（素材分析接入、质量预检）** | 拆小批，逐批授权 |
| R01（统一项目、授权、渲染一致性） | **MVP-02/05 的按需最小化工程化** | 不整体启动，只为闭环服务 |
| 新 MVP-01..V1.0 | 本文档 §3 | 新执行顺序 |

**不做的事**：不把 R00 与旧 Phase 合并编号；不宣布旧阶段重新 PASS；不因新路线删除历史证据或关闭风险。

---

## 3. 新 MVP 路线图与优先级

### 3.1 阶段定义（每个阶段都必须“可演示、可验收、可回退”）

| 阶段 | 目标（一句话） | 范围 | 出口标准（工程） | 出口标准（人工） | 依赖 |
| --- | --- | --- | --- | --- | --- |
| **MVP-01 工具层收尾** | AI 能安全地一次写入整份剪辑方案 | `batchEdit` 原子批量 + 全量回滚；`setTransform`；`addEffect`；`removeTransition`；`removeTrack` 评估；错误码与契约文档 | 真实 Chrome 集成：≥12 条命令批量应用、失败零写盘零残留、幂等重放、全量回归通过 | 负责人看 2 份批量成片 | R00.2.5-T01（已完成） |
| **MVP-02 模型接入 + 助手** | 用户说一句话，AI 给出可确认的剪辑方案并应用 | 模型网关（本地优先，云可选且需授权）；隐私开关；助手面板（读时间线/素材 → 提示词 → `EditBatch` → 确认应用）；会话与撤销 | 真实提示词端到端改片；外发数据可审计；无密钥不工作而非假成功 | 负责人用真实素材走一遍 | MVP-01 |
| **MVP-03 素材理解** | 让 AI 看懂真实素材 | 镜头切分、关键帧、质量分、语音/字幕、结构化 material index；优先复用 FreeCut 已有分析与 CoFrame 算法 | 多素材真实视频生成索引；耗时任务走 Worker；失败可重试 | 主观检查 3 组素材 | MVP-02（可并行） |
| **MVP-04 自动成片** | 一键生成可编辑初剪 | 选片/排序/节奏/转场/字幕/音乐 → `EditBatch`；时长与节奏约束；多方案 | 真实多素材一键成片，时间线可继续手剪，导出 MP4 | 与剪映同素材对照 | MVP-03 |
| **MVP-05 精修闭环** | 局部修改与手动精修共存 | “换掉这段/加速/加字幕/改转场”等局部指令；对话上下文；手剪后 AI 继续；保存/导出/恢复 | 完整闭环回归；异常中断可恢复 | 负责人完整走查 | MVP-04 |
| **V0.1 原型发布** | 可用、可演示、可交付 | 安装/启动说明、示例素材、限制说明、已知问题 | 全量测试通过、真机/真实浏览器验收脚本 | 负责人签署 V0.1 | MVP-05 |
| **V0.2 质量优化** | 成片质量接近专业剪辑 | 节奏/转场/字幕/音乐质量；剪映对照实验；性能 | 对照实验可复现 | 负责人评审 | V0.1 |
| **V0.3 自主算法** | 差异化核心 | 自主选片/叙事/节奏算法深化 | 指标与消融 | 评审 | V0.2 |
| **V1.0 完整产品** | 竞赛/开源 | 权限协作、Android、生产渲染、许可合规 | 全部门禁 | 负责人 | V0.3 |

### 3.2 功能优先级清单

**P0（阻断 V0.1 闭环，必须做）**

1. `batchEdit` 原子批量 + 失败回滚（AI 方案的最小提交单位）。
2. 模型接入与隐私边界决策（本地/云、允许外发的内容）。
3. 助手最小交互：读状态 → 生成方案 → 用户确认 → 应用。
4. 素材理解最小可用：镜头切分 + 关键帧 + 时长/质量分。
5. 自动成片最小闭环：选片 → 排序 → 转场/字幕 → 导出。

**P1（V0.1 前应做，可延后一个批次）**

6. `setTransform` / `addEffect`（构图与观感）。
7. 局部修改指令与会话上下文。
8. 质量预检（黑帧、静音、超长、缺失媒体）与自动返修建议。
9. 失败恢复与错误可读性（AI 面向用户的错误解释）。
10. 导出稳定性（含 worker fallback 显式化）。

**P2（V0.1 后）**

11. `removeTransition` / `removeTrack` 撤销完整性。
12. 侧车与 project.json 分叉处置（P-6）。
13. 多方案对比与风格预设。
14. 性能与长素材。

**P3（V1.0）**

15. 权限/协作、Android、生产渲染、许可合规、开源材料。

---

## 4. 下一项任务建议（对应任务 7）

### 4.1 推荐：`R00.2.5-T02 — batchEdit 原子批量命令与全量回滚`

**为什么是它（而不是先做模型接入）**

- 原型闭环的瓶颈不是“模型会不会写命令”，而是“**能不能把一份方案当成一次事务提交**”。
  当前 8 种操作都要求 `expectedRevision` 单条推进：AI 生成 20 条命令就要 20 次读改写，
  中段任一条失败会留下**半成品时间线**，且 revision/幂等/回滚语义在命令之间不成立。
- 它是 R00.2.5 疑似范围内的既有协议扩展，不引入新架构、不改 `EditCommand/v1` 语义，
  风险与工作量都可控（命令层单点改造 + 真实集成测试）。
- 完成后，MVP-02 的助手可以直接输出 `EditBatch/v1`，MVP-04 的自动成片也复用同一提交路径。
- 顺带可关闭 `T01-TRANSITION-UNDO-01` 的**事实错误**（文档修正），并评估 `removeTrack`。

**为什么不是先做模型接入**：模型选型（本地/云）、隐私授权、成本与网络策略都需要负责人决策；
在这些决策未定时开工，容易返工。T02 不依赖任何模型决策。

### 4.2 Codex 开发提示词（可直接粘贴）

```text
你是 CoFrame 项目的实现 Agent。工作目录：C:\Users\wangiii\Desktop\coframe。
本轮任务编号：R00.2.5-T02。任务名：batchEdit 原子批量命令与全量回滚。
授权状态：仅本任务；不得进入 R00.2.5 其他子任务、R01、Phase 08；不得 commit / push / reset / clean / stash。

【开工前必读（按顺序，不得跳读）】
1. AGENTS.md
2. docs/agent/CURRENT_STATE.md
3. docs/agent/HANDOFF.md
4. docs/agent/TASKS.md
5. docs/agent/DEVELOPMENT_RULES.md
6. docs/coframe-v2/edit-command-protocol.md
7. docs/coframe-v2/t01-edit-command-contract.md
8. workbench/README.md
9. 实际源码：workbench/src/command-schema.mjs、executor.mjs、op-plans.mjs、state-store.mjs、
   journal.mjs、freecut-bridge.mjs、workspace.mjs、bin/coframe-edit.mjs
10. 测试：workbench/tests/command-schema.test.mjs、add-text-transition.test.mjs、integration-t01.test.mjs
11. 上游只读参考：.tools/freecut-upstream/src/headless/edit-op-support.ts、edit-ops.ts、edit.ts
开工前先执行 git status --short --branch 与 git rev-parse HEAD，并在回复中报告当前事实。

【目标】
在不改变 EditCommand/v1 语义的前提下，新增批量提交契约 coframe.edit-batch/v1：
AI 一次提交 1..50 条有序子操作，整批作为一笔事务执行；
任一条失败 → 磁盘零写入、编辑器状态回到批前、revision 不变、返回失败子操作下标；
全部成功 → revision 只 +1、oplog 只记一条批量记录、逆操作是各子操作逆操作的逆序拼接。

【硬性设计要求】
A. 契约（新增 docs/coframe-v2/batch-edit-contract.md，并更新 edit-command-protocol.md 增加一节）
   - schemaVersion 固定 "coframe.edit-batch/v1"；字段：batchId、projectId、expectedRevision、
     idempotencyKey、source、issuedAt?、reason?、operations[]。
   - operations[i] = { commandId, operationType, params, reason? }；operationType 只能是现有 8 种；
     禁止嵌套 batchEdit；operations 数量 1..50；commandId 在批内唯一且全局格式同 EditCommand。
   - 整批共享一个 idempotencyKey；同键同内容 → idempotent_replay；同键异内容 → DUPLICATE_COMMAND。
   - 新增错误码：BATCH_INVALID、BATCH_TOO_LARGE、BATCH_ROLLBACK_FAILED、BATCH_OP_FAILED（携带 failingIndex）。
     不得复用语义不符的旧错误码，也不得把失败降级为成功。
B. 执行（executor.mjs，必要时新增 workbench/src/batch.mjs）
   - 顺序：校验整批 → 锁 → 读工程 → 读侧车/revision → 幂等检查 → 逐条 plan+apply+verify
     （后一条能看到前一条的结果）→ 整批提交（project.json → edit-state → oplog）。
   - 批前记录权威 edit-state hash 与 project.json 字节摘要。
   - 任一条失败：不写任何文件；通过 bridge 从权威文件重载编辑器状态，重算 hash 必须等于批前；
     不等 → 返回 BATCH_ROLLBACK_FAILED，并标记 recoveryUnverified（沿用现有故障注入机制），
     不得假装已回滚。结果必须带 failingIndex、原始 code 与 message。
   - 修正文档事实错误：上游固定基线实际存在 removeTransition（edit-op-support.ts:18-37、edit-ops.ts:199-205），
     T01 契约与 KNOWN_ISSUES 中“上游无 removeTransition”的表述改为“命令层未实现”，
     并把 T01-TRANSITION-UNDO-01 的说明改为可在命令层补齐；不要在本任务实现 removeTransition。
C. 明确不做
   - 不改 EditCommand/v1 的字段、revision、幂等、错误码语义；不改 CoFrameTimeline/v1。
   - 不改 .tools/freecut-upstream 源码；不改 backend / android / contracts / 数据库。
   - 不做 setTransform、addEffect、removeTransition、removeTrack、质量预检、HTTP API。
   - 不承诺批量=一次 UI 撤销：批量是命令/事务原子，编辑器撤销栈仍按上游逐条记录，必须在契约里写明。

【测试与证据（缺一不可）】
1) 单元/契约：空批、>50、未知 operationType、嵌套 batch、批内 commandId 重复、
   参数非法、idempotencyKey 复用冲突、inverse 逆序正确。
2) 真实 Chrome + 真实上游集成（node:test，沿用 integration-t01 的启动方式）：
   - 成功：≥12 条混合操作（addClip/moveClip/trimClip/splitClip/setVolume/addText/addTransition）
     一次提交；revision 只 +1；DOM 与 project.json 一致；重新打开仍一致；导出 MP4 可解码。
   - 失败：位于中间下标的非法操作（如 TRIM_CLAMPED 或 ITEM_NOT_FOUND）→ status=rejected、
     failingIndex 正确、project.json 字节摘要与批前相同、编辑器 hash 回到批前、revision 不变。
   - 幂等重放：同 batch 再提交 → idempotent_replay，不计 revision。
   - 并发：两条 batch 用同一 expectedRevision → 一条成功、一条 REVISION_CONFLICT。
   - 故障注入：在提交阶段中断进程 → 既有 journal + recover 子命令恢复后状态一致（若现有故障注入框架可覆盖）。
3) 回归：workbench 全量测试必须通过（当前基线 236 项）；不得删除、跳过或放宽任何现有断言。
4) 证据：命令、时间、环境、退出码、数量、失败原因写入 .tools/r00.2.5-t02/ 下的日志与 JSON；
   4 份以上真实 MP4 放入 .tools/r00.2.5-t02/renders/（成功批、失败批前后、重新打开后）；
   project.json 与侧车哈希前后对照写入 JSON。

【交付物】
- 代码：workbench/src/ 相关模块 + 新模式文件（如需）；bin/coframe-edit.mjs 支持批量入口。
- 测试：新增 workbench/tests/batch-*.test.mjs 与真实集成测试。
- 文档：batch-edit-contract.md、edit-command-protocol.md 增补、README 用法；
  docs/coframe-v2/acceptance/R00.2.5-T02-status.json（状态只允许 DONE / IN_PROGRESS / BLOCKED，
  人工验收固定 PENDING_OWNER_ACCEPTANCE）、验收记录、evidence-index.json。
- 动态文档：CURRENT_STATE.md、TASKS.md、HANDOFF.md 增加 T02 段（不改变 R00.2.5 阶段结论）。
- 缺陷：在唯一 JSON 登记新增边界（如有），并在 KNOWN_ISSUES.md 追加导航。

【停止条件】
- 若发现需要改 EditCommand/v1 语义、改上游源码、或需要新的负责人决策，立即停止并在回复中说明，
  不要自行扩大范围。
- 若测试环境无法启动真实 Chrome，记录 BLOCKED 与原因，不得用 mock 冒充集成通过。

【回复格式】
先给“已读文档 + git 事实 + 现状核对”，再给实现计划（文件清单 + 设计取舍），
然后实现、测试、写证据；最后给：修改文件清单、测试结果表（命令/退出码/数量）、
未完成项与风险、下一任务建议。全程中文。
```

### 4.3 若负责人希望“更快看到 AI 效果”的替代顺序

可以先做 **MVP-02 的最小助手（本地模型）**，把 `batchEdit` 作为它的第一个子任务一起交付；
但必须先由负责人决定：模型形态（本地推理 / 云 API）、允许外发的数据范围、密钥存放方式。
在该决策前，`batchEdit` 仍是唯一无争议的前置。

---

## 5. 立即可做的无授权风险动作（建议，未执行）

1. **文档同步**（纯语义修正，不改阶段结论）：`AGENTS.md` 顶部状态块、`ROADMAP.md` §0、
   `TEST_ACCEPTANCE.md` §5、`CURRENT_STATE.md` §8 第 271 行、`R00.2-status.json` 的 `authorized_scope` 措辞。
2. **T01 事实修正**：`t01-edit-command-contract.md` §1/§3.3/§10 与 `KNOWN_ISSUES.md` 的 `removeTransition` 表述。
3. **测试复跑**：在非 DSH 沙箱环境重跑 `node --test`，确认 236/236 与 18/18，并留新日志。
4. **证据归档**：把工作树中未提交的 T01 证据目录整理成可交付包（不 commit，仅整理清单）。

以上 1–2 项不改变任何业务语义；3–4 项只补证据。若负责人同意，可作为一个“文档与证据同步”小批次执行。

---

## 6. 需要负责人决定的事项

1. 是否授权 `R00.2.5-T02（batchEdit）`，以及是否接受“批量 ≠ 一次 UI 撤销”的边界。
2. 模型接入形态与隐私边界（本地优先？允许外发哪些数据？是否允许云 API？）。
3. 是否现在修正 §5 列出的入口文档冲突（尤其 `AGENTS.md`）。
4. R00.2.5 剩余子任务的授权粒度：按 T02/T03… 逐项授权，还是一次性授权到 V0.1 所需的命令层范围。
5. T01 人工验收是单独完成，还是并入 V0.1 验收一起做。
