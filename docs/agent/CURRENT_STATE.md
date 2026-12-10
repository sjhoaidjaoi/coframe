# CoFrame 当前开发状态

最后更新：2026-12-10 10:20（Asia/Shanghai）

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
R00.2.5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

`R00.2.4=DONE` 只表示"六种工具已实现并通过真实测试"，**不表示 R00.2 阶段 PASS**。阶段结论需负责人按 `docs/coframe-v2/acceptance/R00.2-manual-checklist.md` 人工确认。

## 2. Git 状态

| 项 | 实测 |
| --- | --- |
| 根仓库分支 | `main` |
| 根仓库 HEAD | `3666415631fa69bd3626950915fa22d86ab11859` |
| 根工作树 | DIRTY：Phase 03–07.1 未提交修改 + 本批 `workbench/`、`scripts/r00_2/`、`docs/` 新增 |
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
workbench 全量          119/119 PASS（12 文件），EXIT=0
FreeCut 定向回归        80/80 PASS（6 文件），EXIT=0
模型合规隔离            PASS（605 文件 / 0 受限权重 / 0 外部请求），EXIT=0
真实成片变化验证        PASS（22 项断言；三份真实 MP4）
导出 renderPath 实测    main-thread / WORKER_REQUIRES_MAIN_THREAD:audio-context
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
- `R00.2.5` 及之后、R01、Phase 08 均未授权；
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
3. **复核 R00.2-R1 验收文档与 15 项门禁**（`docs/coframe-v2/acceptance/R00.2-R1-acceptance.md`、`R00.2-R1-status.json`）；
4. 明确是否授权 R00.2.5（`addText`/`addTransition`/`setTransform`/批量事务/质量预检/素材分析接入）；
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
