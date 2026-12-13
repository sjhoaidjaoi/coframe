# CoFrame 研发路线与门禁

更新日期：2026-12-13（MVP-02.1 单视频理解闭环工程追加；路线顺序与本文件旧 phase 映射表均未改变）

## 000MVP. 2026-12-13 MVP-02.1 单视频理解闭环（最新门禁）

- 负责人任务书直接授权 MVP-02.1；A/B/C/E/F 工程完成，G 工程回归 345/345；D 真实模型 `BLOCKED_PENDING_OWNER_MODEL_DECISION`。
- 新增 `workbench/src/understanding/`、`coframe-understanding` CLI/只读服务、5 个测试文件与 `CoFrameClipUnderstanding/v1`；未改 FreeCut 上游、时间线、EditCommand、batchEdit、数据库。
- 默认 `EXTERNAL_MODEL_ENABLED=false`；无批准的供应商/模型/Key/授权素材，`REAL_MODEL_TEST=NOT_RUN`，不得伪造。
- `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；MVP-02.2+、R01、Phase 08、`main` 合并均 `NOT_GRANTED`；R00.2.5 历史状态不变。

## 000R2.1R1. 2026-12-13 R00.2.5-T02-R2.1-R1 父目录链接与 dangling Owner Key 链接修复

- `buildRecoveryPlan()` 显式校验 `coframe/` 自身与关键路径祖先链：链接/Junction/非目录/realpath 不一致 fail-closed；coframe 缺失且祖先安全时仍可恢复。
- Owner Key 最终组件始终 `lstat`：dangling symlink 与非普通文件一律拒绝；不再以 `existsSync()` 判定链接。
- 新增 A13–A18、C08–C15 共 14 项测试，全量 **312/312 PASS**（0 skip，exit 0）；分支 `fix/r00.2.5-t02-r2.1-r1-path-guard`。
- 只修安全缺陷，不改路线、不开始 R00.2.6、不合并 main、不升级阶段状态；R00.2.5 仍 `IN_PROGRESS_NOT_PASS`。

## 000R2.1. 2026-12-13 R00.2.5-T02-R2.1 定向安全修复（历史快照，已被 R1 段取代）

- 恢复计划 `coframe.recovery-plan/v2` 覆盖全部影响恢复的输入；签发后输入变化使旧授权失效。
- `started` 审计失败即停止恢复（nonce 作废）；`succeeded` 失败返回 `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`。
- Owner Key 与 workspace 使用 realpath，拒绝最终文件链接与父目录 Junction；Windows 小写比较。
- 新增 27 项测试，全量 **298/298 PASS**；分支 `fix/r00.2.5-t02-r2.1-plan-binding-audit`，工程提交 `ad0ff32`。
- 只修安全缺陷，不改路线、不开始 R00.2.6、不合并 main、不升级阶段状态；R00.2.5 仍 `IN_PROGRESS_NOT_PASS`。

## 000R2. 2026-12-12 R00.2.5-T02-R2 与负责人人工验收归档

- 负责人 2026-12-12 亲自观看 T01 4 份、T02-R1 5 份视频并实际操作真实工作台（打开/播放/拖动播放头/检查时间线/
  检查字幕转场/手动编辑/保存/刷新重开/检查编辑状态/导出 MP4），结论 **`PASS_WITH_NOTES`**；
  已写入 `R00.2.5-T01-acceptance.md`、`R00.2.5-T02-acceptance.md`、`R00.2.5-T02-status.json`（revision R2）。
  **不升级为 PASS**，R00.2.5 阶段仍 `IN_PROGRESS_NOT_PASS`。
- T02-R2：删除固定恢复确认字符串，AI CLI `recover`/`migrate` 在规划前 fail-closed；owner HMAC-SHA256 一次性恢复授权
  （绑定 plan 摘要/workspace/projectId/action/nonce/TTL + 追加审计）；`coframe-recover.mjs` 严格只读；
  Windows ACL 实测记为 `LOCAL_TRUSTED_OPERATOR_ONLY`。全量 **271/271 PASS**。
- 分支 `fix/r00.2.5-t02-r2-recovery-auth`（基线 `8786e2f`）；未合并 `main`，未强推。提交/推送 SHA 见状态 JSON `git`。
- 素材库仍 `DATASET_BLOCKED`；720p 仅被负责人接受用于本地功能验收。MVP-02 / R01 / Phase 08 / R00.2.5 其余子任务
  均 `NOT_GRANTED`，下一步为负责人与 ChatGPT 独立复核。
- 以下 2026-12-11 各节为历史记录，保持原样（不覆盖、不改写）。

## 000. 2026-12-11 R00.2 范围收口与 R00.2.5-T01 启动

- 依据负责人书面授权（任务书 m01105）：R00.2.1–R00.2.4 与 R00.2-R1 以 **PASS_WITH_SCOPE** 收口；缺少完整记录的人工验收项列为负责人批准延期，不伪造 PASS。
- 收口签署：`docs/coframe-v2/acceptance/R00.2-owner-scope-signoff.md`。
- **PASS_WITH_SCOPE ≠ 阶段全量通过**：仅覆盖已授权范围，不含 R00.2.5；R00.2.5 整体、R01、Phase 08 仍未授权。
- R00.2.5-T01（addText + addTransition）已授权并完成工程验证（`DONE`），负责人验收 `PENDING_OWNER_ACCEPTANCE`；R00.2.5 阶段状态 `IN_PROGRESS_NOT_PASS`，其余子任务仍未授权。
- 本文件旧 phase 映射表**不作修改**，旧映射关系仍标注为 `R00_OLD_PHASE08_ROUTE_MAPPING=UNVERIFIED`。
- 风险 D-1..D-6、RISK-18-R1/19/20-R1/21-R1/23-R1 保持 OPEN。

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

## 0. 2026-12-11 门禁现状（未改变）

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_2_AUTHORIZATION=APPROVED
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_R1_OWNER_ACCEPTANCE=PENDING_OWNER_ACCEPTANCE
R00_2_5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
R00_OLD_PHASE08_ROUTE_MAPPING=UNVERIFIED
```

本轮只做 R00.2-R1 证据一致性补正（225/225 PASS、新增 3 项测试、ZIP 外部核验），
**没有**改变任何阶段顺序、映射或授权；R00.2.5 / R01 / Phase 08 均未启动。

## 1. 路线来源

- 旧产品路线：`docs/11-development-roadmap.md` 的 Phase 00–14。
- 当前转型路线：`docs/coframe-v2/roadmap.md` 的 R00.1/R00.2/R01。

两条路线均保留。当前没有负责人批准的正式映射，R00（已到 R00.2.4）是否替代、插入或前置旧 Phase 08 仍为 `UNVERIFIED`。Agent 不得自行合并阶段编号。

## 2. 旧 Phase 00–14 顺序

| 阶段 | 目标 | 当前状态/门禁 |
| --- | --- | --- |
| 00 | 需求冻结与工程设计 | 负责人正式 `PASS` |
| 01 | 工程基础与 MySQL | 负责人正式 `PASS` |
| 02 | 媒体基础处理引擎 | Phase 02 整体正式 `PASS` |
| 03 | 素材特征分析 | 03.0 `PASS`；03.1–03.7 分组件有范围性结论；总体状态存在历史冲突，见下 |
| 04 | CoAlign | 后续状态文件记录 `PASS_WITH_APPROVED_SCOPE` |
| 05 | EventGraph | 后续状态文件记录 `PASS_WITH_APPROVED_SCOPE` |
| 06 | StoryOpt | 后续状态文件记录 `PASS_WITH_APPROVED_SCOPE` |
| 07 | 核心闭环原型 | `OWNER_REVIEW_REQUIRED`，视觉验收未通过 |
| 07.1 | 高质量智能剪辑专项 | `OWNER_REVIEW_REQUIRED`，等待负责人新版观看 |
| 08 | 用户与多人协同 | `PHASE_08_AUTHORIZATION=NOT_GRANTED` |
| 09 | Android 产品化 | 未获授权 |
| 10 | DeltaEdit | 未获授权 |
| 11 | 成片渲染与分享 | 未获授权 |
| 12 | 性能与可靠性 | 未获授权 |
| 13 | 算法实验与用户验证 | 未获授权 |
| 14 | 开源发布与竞赛打磨 | 未获授权 |

## 3. Phase 03 状态冲突

`docs/acceptance/phase-03-overall-status.json`（2026-12-07）记录：

```text
PHASE_03_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_7_STATUS=OWNER_REVIEW_REQUIRED
```

后续 Phase 03.2–04 的日期状态文件又记录 Phase 03 或子阶段 `PASS_WITH_APPROVED_SCOPE`。在负责人未给出统一覆盖说明前：

- 不得把 Phase 03 总体自行改成正式 PASS；
- 必须按具体子阶段状态和遗留缺陷处理；
- 冲突记录在 `CURRENT_STATE.md` 和 `VALIDATION.md`。

## 4. 当前 R00 路线状态

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER
R00_2_AUTHORIZATION=APPROVED
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_1=DONE
R00_2_2=DONE
R00_2_3=DONE
R00_2_4=DONE（工程范围，待人工验收）
R00_2_R1_REPAIR_STATUS=PENDING_OWNER_ACCEPTANCE
R00_2_5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

R00.1（已收口）：

- FreeCut 固定、部署、构建和真实导出；
- 渲染 profile、locale、模型隔离和浏览器 loader 修复；
- 完整 unit、Node、Chrome、lint、构建和边界检查；
- 真实 Chrome 工作台自动化和四份 MP4 验证；
- 负责人审核材料与 ZIP；
- 负责人完成人工操作与成片观看，最终复核 11 项 0 阻断。
- 7 项延期保留，不视为关闭。

R00.2 授权范围（阶段未 PASS）：

- R00.2.1 融合审计：FreeCut 唯一底座，不引入第二套编辑器；
- R00.2.2 `CoFrameTimeline/v1` 只读投影 + ADR-014；
- R00.2.3 `EditCommand/v1` + revision 侧车 + verify-before-commit；
- R00.2.4 六种真实工具 + 真实 MP4 导出 + 真实 UI 续剪验证。
- R00.2-R1 定向修复 R1-FIX-01…12 已完成工程与证据，等待负责人独立验收。
- 待负责人按 `docs/coframe-v2/acceptance/R00.2-manual-checklist.md` 确认。

## 5. R00.2.5 / R01 疑似范围

R00.2.5 讨论文本/转场/变换/批量事务、质量预检、侧车 reconcile 与导出 fallback 显式化。R01 才讨论 FreeCut 与旧 CoFrame 的最低可运行融合。

两者均未授权。详见 `docs/coframe-v2/roadmap.md`。

## 6. 阶段依赖

- 不允许跳过阶段或拿 DONE 任务自动推断阶段 PASS。
- 旧路线 Phase 08 的启动仍受 `docs/acceptance/phase-08-next-stage-gate.md` 约束。
- R00.1 人工门禁已完成；当前人工门禁见 `docs/coframe-v2/acceptance/R00.2-manual-checklist.md`。
- 任何路线合并、编号调整或阶段替代都需要负责人书面决定和新 ADR。
