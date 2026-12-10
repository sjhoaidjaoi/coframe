# CoFrame 任务清单

更新日期：2026-12-10

任务状态只允许：`TODO`、`IN_PROGRESS`、`IMPLEMENTED`、`IN_REVIEW`、`BLOCKED`、`PENDING_ACCEPTANCE`、`DONE`、`DEFERRED`。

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

## 8. 后续任务登记规则

- 新任务必须分配稳定 ID 和所属路线/阶段。
- 不得仅写“继续完善”“优化系统”等模糊描述。
- 未验证实现只能标记 `IMPLEMENTED` 或 `IN_REVIEW`。
- 等待人工、授权或外部环境的任务使用 `PENDING_ACCEPTANCE` / `BLOCKED`。
- 阶段 PASS 单独记录在 `TEST_ACCEPTANCE.md` 和正式状态 JSON；DONE 任务数量不能推断阶段 PASS。

