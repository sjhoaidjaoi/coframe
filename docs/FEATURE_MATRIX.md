# CoFrame 功能矩阵

更新日期：2026-12-11（R00.2.5-T02 增补 batchEdit / 锁定 / 标准素材库；原表事实未改动）
状态取值：`NOT_STARTED` / `IN_PROGRESS` / `IMPLEMENTED` / `TESTED` / `OWNER_REVIEW_REQUIRED` / `PASS` / `PASS_WITH_SCOPE` / `BLOCKED` / `DEFERRED` / `UNKNOWN`。
优先级：`P0` V0.1 原型必需 / `P1` 原型发布后优先 / `P2` 自主创新与产品扩展 / `P3` 长期优化。

> 规则：本表只记录已核实事实。“已实现”不等于“已验收”；`TESTED` 只代表自动化测试通过。

## A. 剪辑工作台与基础编辑（V0.1 P0）

| 功能 | 优先级 | 状态 | 实现路径 | 测试 | 验收 | 问题与后续 |
| --- | --- | --- | --- | --- | --- | --- |
| FreeCut 剪辑工作台 | P0 | PASS_WITH_SCOPE | `.tools/freecut-upstream/src/` | 真实 Chrome UI 自动化 | 分阶段验收 | 与后端项目模型未融合 |
| 视频素材导入 | P0 | PASS_WITH_SCOPE | FreeCut 媒体库 + `backend/.../media/` | UI 自动化覆盖 | 分阶段 | 后端导入桥未实现 |
| 时间线与多轨道 | P0 | PASS_WITH_SCOPE | FreeCut timeline + `workbench/src/timeline-v1.mjs` | 单测 + UI | 分阶段 | `CoFrameTimeline/v1` 仅只读投影 |
| 播放与预览 | P0 | PASS_WITH_SCOPE | FreeCut preview | UI 自动化覆盖 | 分阶段 | 预览/导出全效果一致性未全量覆盖 |
| 手动剪辑（分割/修剪/移动/删除/音量） | P0 | TESTED | `workbench/src/op-plans.mjs` | 249 项 | 工程完成 | 见 §D 命令层缺口 |
| 原子批量编辑（`batchEdit`） | P0 | TESTED | `command-schema.mjs` + `executor.mjs` + `op-plans.mjs` | `tests/batch-edit.test.mjs` 6 项；全量 249 | T02 待负责人验收 | 上限 200 条；失败整批回滚；`@opId.clipIds.N` 跨操作引用 |
| 片段/区间锁定（`lockItems`/`unlockItems`） | P0 | TESTED | `workbench/src/lock-set.mjs` | `tests/lock-protection.test.mjs` 7 项 | T02 待负责人验收 | 无锁定 UI（留 MVP-05）；浏览器人工编辑不持锁 |
| 撤销与重做 | P0 | PASS_WITH_SCOPE | FreeCut undo stack（唯一） | UI 自动化覆盖 | 分阶段 | 命令层**不**并入 UI 撤销栈（设计决定） |
| 项目保存与重新打开 | P0 | PASS_WITH_SCOPE | FreeCut `project.json` + 侧车 `edit-state.json` | 刷新恢复 UI 验证 | 分阶段 | 无云端项目 |
| 字幕与文本 | P0 | IMPLEMENTED | `addText` planner（overlay 轨） | 单测 + 真实成片 | T01 待负责人验收 | 仅单条文本创建，无样式/多段编辑 |
| 转场 | P0 | IMPLEMENTED | `addTransition` planner（crossfade） | 单测 + 真实成片（PSNR 19.14dB@42） | T01 待负责人验收 | 仅 crossfade；无 removeTransition planner |
| 音频处理 | P0 | IMPLEMENTED | FreeCut 音频 + `setVolume` | 单测 + UI 音量验证 | 分阶段 | 无混音/降噪/淡入淡出命令 |
| 视频渲染与导出（MP4） | P0 | PASS_WITH_SCOPE | FreeCut WebCodecs 导出 + FFmpeg 渲染 | 4 份真实 1920×1080/30fps 成片 + ffprobe | 分阶段 | 长视频/低配设备未验证 |

## B. AI 编辑与执行机制（V0.1 P0）

| 功能 | 优先级 | 状态 | 实现路径 | 测试 | 验收 | 问题 |
| --- | --- | --- | --- | --- | --- | --- |
| AI 编辑工具层 | P0 | TESTED | `workbench/src/op-plans.mjs`（8 planner）+ `batchEdit` | 249 项 | 工程完成 | 缺 `removeTransition` 等 planner；批量已补齐 |
| AI 命令执行机制 | P0 | TESTED | `executor.mjs` + journal/幂等/锁 | 故障注入 | R00.2-R1 范围验收 | 锁不覆盖浏览器编辑器 |
| AI 模型真实接入 | P0 | NOT_STARTED | — | NOT_RUN | — | 无 provider 抽象、无外发授权开关 |
| 多模态素材理解 | P0 | IMPLEMENTED（后端） | `backend/.../analysis/` + `algorithms/cosense` | 阶段测试 | 分阶段 | 未接入工作台流程 |
| 镜头边界识别 | P1 | IMPLEMENTED | `algorithms/src/coshot` | 阶段测试 | 分阶段 | 自然素材泛化未全量验证 |
| 镜头质量评价 | P1 | IMPLEMENTED | `algorithms/src/coquality` | 阶段测试 | 分阶段 | 同上 |
| AI 自动成片 | P0 | IMPLEMENTED（后端口径） | `storyopt` + `storyrender` + `autoedit` | 阶段测试 | 分阶段 | 未产出可编辑工作台时间线 |
| AI 局部精修 | P0 | NOT_STARTED | DeltaEdit 仅设计 | NOT_RUN | — | 无产品化实现 |
| 自主剪辑决策算法 | P2 | IMPLEMENTED | `algorithms/src/storyopt`（v0.3.2） | 阶段测试 | 分阶段 | 启发式近似，不证明最优 |

## C. 拓展能力（原型之后）

| 功能 | 优先级 | 状态 | 说明 |
| --- | --- | --- | --- |
| 参考作品理解 | P2 | NOT_STARTED | 无实现 |
| 多人协同 | P2 | NOT_STARTED | Phase 08 未授权 |
| 跨设备时空对齐 | P2 | IMPLEMENTED（算法） | `coalign` 已实现；产品化未做 |
| Android 移动端 | P1 | IMPLEMENTED（骨架） | 构建/lint 历史通过；未接入统一时间线 |
| 数据安全与异常恢复 | P0 | TESTED | journal/quarantine/幂等/锁；生产级对象存储未做 |
| 批量编辑 | P0 | TESTED | 原子批量已实现（T02），249 项测试通过；无前端批量选中 UI |
| 工作台 ↔ 后端 HTTP API | P0 | NOT_STARTED | 当前无产品级桥 |
| 9:16 竖屏导出预设 | P0 | NOT_STARTED | FreeCut 侧未验证，V0.1 必测 |

## D. 命令层能力缺口（与上游能力对照）

| 上游能力 | 命令层 planner | 结论 |
| --- | --- | --- |
| `removeTransition`（`edit-ops.ts:201-203,461`） | 无 | 可补，成本低；**不是**上游缺失 |
| `setTransform` / `addEffect` | 无 | 可补 |
| `removeTrack` | 无（上游也无） | 需上游配合，P3 |
| 批量原子执行 | 已实现（T02 `batchEdit`） | 原子提交、失败整批回滚、上限 200 条 |
| 片段/区间锁定 | 已实现（T02 `lock-set.mjs`） | 仅命令层；无锁定 UI |

## E. 统计口径（供 V0.1 完成度使用）

- P0 条目总数：按本表 A+B+C 中标记 P0 的行统计。
- “已完成”口径：状态 ∈ {`PASS`, `PASS_WITH_SCOPE`, `TESTED`} 且不属于待负责人验收项。
- 该统计只反映**功能条目覆盖**，不代表代码行数或工作量完成度。

## F. V0.1 AI 剪辑引擎能力（2026-12-11 新增）

对应 [V0.1 AI 剪辑引擎](V0.1_AI_EDITING_ENGINE.md) 的 L0–L9 分层。
状态严格区分“算法已存在”与“已接入产品闭环”。

| 层 | 能力 | 优先级 | 状态 | 已有实现 | 缺口 | 所属里程碑 |
| --- | --- | --- | --- | --- | --- | --- |
| L0 | 素材分析产物统一落库 | P0 | NOT_STARTED | `algorithms/*` 可单独运行 | 无 `AnalysisBundle/v1`、无 Worker 编排、无工作台展示 | MVP-03 |
| L1 | 创作意图解析 | P0 | NOT_STARTED | 无 | 无模型网关、无外发授权开关 | MVP-02 |
| L2 | 候选镜头打分 | P0 | NOT_STARTED | 质量/音频/镜头特征可算 | 无统一特征装配与排序服务 | MVP-04 |
| L3 | 叙事规划 | P0 | IMPLEMENTED（算法）/ 未接入 | `storyopt v0.3.2` | 无 `StoryPlan/v1`、无模板与 LLM 软先验 | MVP-04 |
| L4 | 节奏/音乐/字幕排布 | P0 | NOT_STARTED | 音频特征可用 | 无节拍吸附、无字幕排布规则 | MVP-04 |
| L5 | 时间线编译 | P0 | NOT_STARTED | `storyrender` 可出渲染计划 | 无 `EditCommandBatch/v1` 编译链 | MVP-04 |
| L6 | 命令层执行 | P0 | TESTED | `executor.mjs` 8 操作 + `batchEdit` + LockSet | 锁定 UI 与前端批量交互未做 | MVP-01 |
| L7 | 自动质量复核 | P0 | NOT_STARTED | 渲染/ffprobe 可用 | 无 QC 检查器 | MVP-06 |
| L8 | 局部重规划 | P0 | NOT_STARTED | `deltaedit` 仅算法包 | 无产品化 | MVP-05 |
| L9 | 人工审核与锁定 | P0 | NOT_STARTED | 无 | 无审核视图、无 `LockSet` | MVP-05 |
| — | 评测集与盲评流程 | P0 | NOT_STARTED | 评测工具包 `evaluation/` | 测试集未采集、无基线 | MVP-04/06 |

> 结论（截至 2026-12-11）：**端到端 AI 剪辑闭环不存在**。L3 与 L6 有真实实现，
> 其余层为设计或未接入。不得对外表述为“AI 自动剪辑已完成”。

## G. 标准素材库（2026-12-11 新增）

| 素材库 | 优先级 | 状态 | 路径 | 测试/检测 | 验收 |
| --- | --- | --- | --- | --- | --- |
| HEBTU-Campus-V1（河北师大高清校园） | P0 | `DATASET_BLOCKED` | `media_data/acceptance/HEBTU-Campus-V1/`；记录 `docs/acceptance/HEBTU-Campus-V1.md` | `tools/media-quality-check.mjs`（ffprobe + 全片解码 + 黑帧/冻结/模糊 + SHA-256） | `DATASET_BLOCKED`：已入库 0 段 / 0 秒，已登记 5 条候选（授权 `UNKNOWN`、未购买、未下载） |

- 解阻条件：≥8 段、总时长 ≥90 秒、每段 ≥5 秒、≥1920×1080、≥24fps，且全部授权明确并人工复核。
- E-01..E-05 五份高清验收成片 `BLOCKED`；**不得**用历史低清素材冒充高清，检测工具永不自动入库。
- 历史低清素材只保留作回归对照，不作为校园验收素材。
