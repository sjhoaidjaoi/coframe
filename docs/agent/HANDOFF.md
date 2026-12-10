# CoFrame 当前跨 Agent 交接

交接时间：2026-12-10 10:20（Asia/Shanghai）

## 1. 当前阶段与任务

```text
R00.1_STATUS                 = PASS_WITH_APPROVED_SCOPE
R00.1_OWNER_MANUAL_ACCEPTANCE= COMPLETED_BY_OWNER
R00.2_AUTHORIZATION          = APPROVED
R00.2_STAGE_STATUS           = IN_PROGRESS_NOT_PASS
R00.2.1 / R00.2.2 / R00.2.3 / R00.2.4 = DONE
R00.2-R1                     = DONE（工程范围，等待负责人人工验收）
R00.2.5_AUTHORIZATION        = NOT_GRANTED
R01_AUTHORIZATION            = NOT_GRANTED
PHASE_08_AUTHORIZATION       = NOT_GRANTED
```

- 当前任务：R00.2 授权范围 + R00.2-R1 定向修复的工程交付（已完成，等待人工验收）。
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
