# CoFrame 测试与验收记录

更新时间：2026-12-09

状态只使用：`PASS`、`FAIL`、`NOT_RUN`、`BLOCKED`、`PENDING_MANUAL`、`DEFERRED`。

## 1. 本次 Agent 治理任务

本次 `META-AGENT-01` 未修改业务代码，也不是产品阶段验收。将执行：

- Markdown 必选文件与相对链接检查；
- JSON 解析；
- Git 状态/HEAD 事实核对；
- 敏感信息模式扫描；
- 全新 Agent 恢复模拟。

结果记录到 `docs/agent/VALIDATION.md`。测试环境：Windows、PowerShell、当前 dirty worktree。

## 2. R00.2 授权范围本次真实测试（2026-12-09 22:10–23:00）

本次实际执行，命令、退出码与日志路径均可复核：

| 检查 | 命令 | 结果 | 状态 | 证据 |
| --- | --- | --- | --- | --- |
| workbench 全量 | `cd workbench && npm test` | 30/30（29 单元 + 1 集成），EXIT=0 | PASS | `.tools/r00.2/logs/workbench-tests.log` |
| 时间与帧率 | `node --test tests/time.test.mjs` | 10/10 | PASS | 同上（TAP 分组） |
| 时间线投影 | `node --test tests/timeline-v1.test.mjs` | 6/6 | PASS | 同上 |
| 命令契约 | `node --test tests/command-schema.test.mjs` | 8/8 | PASS | 同上 |
| 状态侧车 | `node --test tests/state-store.test.mjs` | 5/5 | PASS | 同上 |
| 六操作集成 | `node --test tests/integration-six-ops.test.mjs` | 1/1（16 段，85 断言），rev 0→10 | PASS | `.tools/r00.2/evidence/integration-summary.json`、`workspace/projects/r002-itest/coframe/oplog.jsonl` |
| 演示命令序列 | `node scripts/r00_2/run_demo_commands.mjs` | 9 条命令，rev 9，7 片段 | PASS | `.tools/r00.2/evidence/demo-command-summary.json` |
| 命令产物成片 | `scripts/r00_2/validate_exports.ps1` | 10/10 检查 | PASS | `.tools/r00.2/evidence/export-validation.json` |
| 命令+手剪成片 | 同上 | 10/10 检查 | PASS | `.tools/r00.2/evidence/export-validation-ui-continued.json` |
| 真实 UI 观察 | `node scripts/r00_2/ui_observation.mjs` | 7→10→7→10→10 条目，persisted，0 控制台错误 | PASS | `.tools/r00.2/evidence/ui-observation.json` |
| FreeCut 定向回归 | `npx vitest run <6 文件>` | 80/80，EXIT=0 | PASS | `.tools/r00.2/logs/freecut-targeted-tests.log` |
| 模型合规隔离 | 隔离探针 | 605 文件 / 0 受限权重 / 0 外部请求 | PASS | `.tools/r00.2/logs/model-isolation.log` |
| FreeCut 全量 5,107 | `npm run test:run` | — | NOT_RUN | 负责人明确要求不重跑 |

详细报告：`docs/coframe-v2/acceptance/R00.2-test-results.md`。

## 3. R00.1-R1 真实测试（历史记录，本次未重跑）

以下为仓库已有真实记录：

| 检查 | 命令 | 结果 | 状态 | 证据 |
| --- | --- | --- | --- | --- |
| FreeCut unit | `npm run test:run` | 700 files / 5,107 passed | PASS | `.tools/r00.1-r1/logs/final-freecut-unit-final-alone.log` |
| Headless Node | `npm run headless:test:node` / coverage | 114/114 passed | PASS | `.tools/r00.1-r1/logs/final-freecut-headless-node.log` |
| Chrome 总命令 | `npm run headless:test:chrome` | render/layout、19/19 edits、lifecycle、media export | PASS | `.tools/r00.1-r1/logs/final-freecut-headless-chrome-final-retry.log` |
| lint | `npm run lint` | 443 warnings / 0 errors / 0 new keys | PASS | `docs/coframe-v2/evidence/r001-r1-lint-audit.json` |
| CoFrame build | `npm run build:coframe` | built in 10.60s | PASS | `final-freecut-build-coframe-final.log` |
| Architecture | 8 项边界检查 | 全部 exit 0 | PASS | `final-freecut-boundaries.exit.json` |
| UI E2E | `node scripts/r00_1/ui_workbench_e2e.mjs` | 17 阶段，导出 2,510,131 bytes | PASS | `r001-r1-ui-workbench-e2e.json` |
| R1 export | `validate_exports.ps1` | 3/3 | PASS | `r001-r1-export-validation.json` |
| Legacy pytest | 定向 5 文件 | 59 passed | PASS | `final-legacy-pytest.log` |
| Ruff | 全目标目录 | All checks passed | PASS | `final-legacy-ruff.log` |
| Alembic | `alembic current` | `0011_phase070 (head)` | PASS | `final-legacy-alembic-current.log` |

注意：这些 PASS 是自动门禁。R00.1 已由负责人在完成人工操作后给出 `PASS_WITH_APPROVED_SCOPE`，但 7 项延期事项仍未关闭。

## 4. 人工验收

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| R00.1-R1 原生工作区选择 | PASS（负责人自述） | 负责人已完成；Codex 未独立验证 |
| 鼠标手感/播放流畅度 | PASS（负责人自述） | 负责人报告"基本流畅" |
| R00.1-R1 四份成片主观检查 | PASS（负责人自述） | 无黑屏/明显音画不同步/严重音质问题；已导入剪映识别 |
| 常见播放器/NLE | PASS（负责人自述，仅剪映） | 未覆盖其他播放器 |
| R00.2 命令工程可见性与续剪 | PENDING_MANUAL | `R00.2-manual-checklist.md` |
| R00.2 两份成片主观质量 | PENDING_MANUAL | 含与剪映对照 |
| Phase 07.1 负责人视觉审查 | PENDING_MANUAL | `PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW` |

详细步骤：`docs/coframe-v2/acceptance/R00.1-R1-manual-checklist.md`、`docs/coframe-v2/acceptance/R00.2-manual-checklist.md`

## 5. 阶段正式状态

- R00.1：`PASS_WITH_APPROVED_SCOPE`（负责人条件授权；`OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER`）
- R00.2：`IN_PROGRESS_NOT_PASS`（R00.2.1–R00.2.4 工程完成，阶段结论待人工）
- R00.2.5：`NOT_GRANTED`
- Phase 07：`OWNER_REVIEW_REQUIRED`
- Phase 07.1：`OWNER_REVIEW_REQUIRED`
- Phase 08：`NOT_GRANTED`
- R01：`NOT_GRANTED`

不得因为任务 DONE 或自动测试 PASS 自动升级阶段。

## 6. 被批准延期

延期入口和负责人范围：

- Phase 02 原生设备格式覆盖：`docs/acceptance/phase-02-4-owner-signoff.md`
- Phase 03 人工真值/设备范围：对应状态 JSON 与统一缺陷登记
- Phase 07/07.1 自然多设备和视觉质量：Phase 08 门禁
- R00.1 保留的 7 项延期：VideoSample GC 警告、未复现 FONTS_NOT_APPLIED、上游 lint warnings、长视频/大规模素材性能、更广设备与播放器兼容、正式商业化许可证审计、专业成片质量对照实验
- R00.2 新增延期 7 项：见 `docs/coframe-v2/acceptance/R00.2-status.json` 的 `deferred_not_closed`

延期不是 CLOSED；后续 Agent 必须继续携带。

## 7. 测试记录规则

- 每个真实执行必须记录命令、环境、时间、退出码、数量、失败和日志。
- 只记录成功测试不合法。
- 环境阻断写 `BLOCKED`，不可写 PASS。
- 重跑必须保留首次失败和重跑原因。

