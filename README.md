# 同幕 CoFrame V1.1

**Turn shared experiences into shared stories.**

同幕 CoFrame 是面向多人共同经历的跨设备影像理解、事件重建、个性化叙事与非破坏式协同创作系统。它把不同成员用手机拍摄的碎片化照片和视频，组织为具有时间、事件、视角和来源关系的统一结构，再将用户创作意图转化为可编辑、可验证并由 FFmpeg 渲染为 MP4 的影片时间线。

> **当前 Agent 入口：** 新会话或交接必须先读取 [AGENTS.md](AGENTS.md)、
> [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)、[docs/AGENT_HANDOVER.md](docs/AGENT_HANDOVER.md)
> 和 [docs/agent/CURRENT_STATE.md](docs/agent/CURRENT_STATE.md)。README 下方阶段摘要属于产品历史。
>
> 截至 2026-12-11：R00.1 = `PASS_WITH_APPROVED_SCOPE`；R00.2 = `PASS_WITH_SCOPE`
> （仅 R00.2.1–R00.2.4 与 R00.2-R1，R00.2 阶段状态仍 `IN_PROGRESS_NOT_PASS`）；
> R00.2.5-T01（`addText` + `addTransition`）= 工程 `DONE`、`PENDING_OWNER_ACCEPTANCE`；
> R00.2.5 其余子任务、R01、Phase 08 = `NOT_GRANTED`。

## 项目定位

CoFrame 重点服务朋友结伴旅行、大学校园活动、短途出游和朋友聚会。核心理念是“让共同经历成为共同创作”。

系统不以生成不存在的生活为目标，也不以替换专业剪辑软件为目标。它解决的是共同经历素材分散、设备时间不一致、重复片段多、事件关系不清和个性化叙事困难等问题。大语言模型只负责可替换的意图解析与语义辅助；镜头选择、顺序规划、约束求解、局部重规划和结果验证由仓库内的自主算法完成。

## 主要功能规划

- 用户、项目、成员、邀请、权限、草稿与版本。
- 多人拍摄、相册导入、分片上传、断点续传、授权与撤回。
- FFmpeg/FFprobe 元数据、缩略图、代理视频、镜头、关键帧、质量与音频特征。
- 跨设备音视频及语义证据对齐，并强制区分 `EXACT_SYNC`、`EVENT_ONLY` 与 `UNKNOWN`。
- 多视角语义事件图、重复镜头归并、事件关系与增量更新。
- 自然语言创作意图到硬性约束、柔性偏好和待澄清问题。
- 事件图驱动的镜头选择、叙事排序、时长控制与可解释验证。
- 多轨非破坏式编辑、锁定、撤销、版本记录和最小影响范围重规划。
- H.264/AAC MP4 渲染、横竖屏输出、进度、取消、恢复和完整性校验。
- Android 原生客户端、多人协作、评测工具、部署与开源工程规范。

## 四项核心算法

| 代号 | 暂定目标 | 正式设计 |
| --- | --- | --- |
| CoAlign | 跨设备时间锚点、精确偏移/漂移、事件级关联和拒绝机制 | [设计](docs/algorithms/01-coalign-design.md) |
| EventGraph | 以时间、视角、主体、来源和证据约束构建事件图；v0.1 已工程闭环 | [设计与 Phase 05](docs/algorithms/phase-05/algorithm-design.md) |
| StoryOpt | 将结构化意图与事件图转化为满足硬约束的镜头选择和时间线 | [设计](docs/algorithms/03-storyopt-design.md) |
| DeltaEdit | 非破坏式局部修改、锁定验证和最小影响范围重规划 | [设计](docs/algorithms/04-deltaedit-design.md) |

这些名称是研发代号。CoAlign、EventGraph、StoryOpt 已达到分阶段工程验收或负责人
审查条件；DeltaEdit 仍为后续设计。各阶段均保留自然数据、用户研究和正式成片
渲染等明确限制，不能据此宣称完整产品已实现。

## 技术架构

- Android：Kotlin、Jetpack Compose、CameraX、Media3、Photo Picker、Retrofit/OkHttp、Room、Coroutines、WorkManager。
- 业务服务：Python 3.12、FastAPI、SQLAlchemy、Alembic、Pydantic，采用模块化单体。
- 后台处理：独立 Worker；任务状态、租约和结果索引持久化到 MySQL。
- 算法：`coalign`、`eventgraph`、`storyopt`、`deltaedit` 四个可脱离 Web 与数据库测试的 Python 包。
- 数据：MySQL 8.x 为唯一正式主数据库；Phase 01 先验证现有 MySQL 8.x 服务，MySQL 8.4 LTS 为升级/部署候选。媒体文件通过存储适配器保存到本地文件系统，未来可替换为 S3 兼容存储。
- 媒体：FFmpeg/FFprobe 执行探测、代理、裁剪、合成和真实 MP4 导出。

详细边界见[系统架构](docs/04-system-architecture.md)、[数据库设计](docs/05-database-design.md)和[技术选型](docs/08-technology-selection.md)。

## 研发路线

Phase 00 完成需求、赛事、研究、架构、算法、评测与风险基线；之后依次推进工程基础、媒体引擎、特征分析、CoAlign、EventGraph、StoryOpt、闭环原型、多人协同、Android 产品化、DeltaEdit、渲染分享、可靠性、实验验证和开源竞赛打磨。任何阶段未经负责人验收，不得进入下一阶段。

完整说明见[研发路线](docs/11-development-roadmap.md)。

## 当前阶段

2026-12-08，负责人实际观看 Phase 07 后认为成片仍像短片段拼贴，视觉质量未通过。
Phase 07.1 已完成 StoryOpt `coframe.storyopt/v0.3.2` 与 Render `v2.1`：
故事节拍、内容价值、风格节奏、真实叠化、动态推拉、标题、项目自有音乐、
统一响度和成片质量检查已进入真实闭环，并生成四部新版 MP4。
当前为 `PHASE_07_1_STATUS=OWNER_REVIEW_REQUIRED`，
`PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW`，Phase 08 未获授权。
[Phase 07.1 报告](docs/acceptance/phase-07-1-report.md) ·
[状态](docs/acceptance/phase-07-1-status.json) ·
[下一阶段门禁](docs/acceptance/phase-08-next-stage-gate.md)

2026-12-03，Phase 02.4 与 Phase 02 整体正式 `PASS`。负责人通过六部成片播放检查并批准原生设备格式覆盖范围调整。[Phase 02 整体验收](docs/acceptance/phase-02-final-report.md) · [负责人正式签收](docs/acceptance/phase-02-4-owner-signoff.md)

2026-12-03，负责人正式验收 Phase 03.0 为 `PASS` 并批准独立本地归档。负责人随后单独授权 Phase 03.1，当前只执行 03.1.0 数据集、许可、标注和评测准备，数据规模状态为 `PARTIAL`，等待负责人审查。正式镜头检测算法和 Phase 03.1.1 未启动。[Phase 03 总体设计](docs/algorithms/phase-03/overview.md) · [Phase 03.0 正式验收](docs/acceptance/phase-03-0-report.md) · [Phase 03.1.0 报告](docs/acceptance/phase-03-1-0-report.md)

截至本阶段：

- Monorepo、Git、Python 3.12.16 独立环境、`uv.lock`、FastAPI 基础 API、SQLAlchemy 连接层、Alembic 首个迁移、独立 Worker 和四个算法包边界已建立。
- Android Kotlin/Compose 工程已真实构建 Debug APK，并通过 lint 与 JVM 单元测试。
- `/health`、`/ready`、`/api/v1/system/info` 和 Swagger 已真实启动验证；数据库不可用时 `/ready` 返回 503。
- 真实 MySQL 8.0.46、`coframe_dev`/`coframe_test` 隔离、Alembic `0005_phase024`、Python/MySQL 回归测试、`/ready` 200 和 Worker 心跳均已验证。
- 项目级 FFmpeg/FFprobe 9.1 已固定来源、哈希、构建配置和许可证边界；合成媒体 smoke test 全部通过。
- 真实素材包含 H.264/HEVC、MP4、横竖屏、旋转、严格 CFR/VFR、SDR、音频、3 台确认设备和 61.463 秒长视频；全部唯一视频及现有音轨完整解码通过。
- 开发与测试媒体目录已分离并 Git 忽略。
- 本地同步缩略图、时间点提帧与 CPU 代理视频已通过 7 个真实素材、35 个派生对象、真实 MySQL 和负责人本机播放验收，状态为 `PASS`；见 [Phase 02.2 验收报告](docs/acceptance/phase-02-2-report.md)。
- Phase 02.3 已实现版本化剪辑计划、精确解码裁剪、横竖屏 FIT、音轨标准化、多素材顺序拼接、H.264/AAC MP4、MySQL 来源追踪、CLI 和回环 Range API，负责人正式验收为 `PASS`。见 [Phase 02.3 验收报告](docs/acceptance/phase-02-3-report.md)。
- Phase 02.4 增加可选的 MySQL 持久化媒体任务和独立 Worker。回环 API 和 CLI 共用任务服务，已补验横竖 1080p 实际输出、长片、MOV 容器、HDR 识别及安全拒绝和无音轨混剪。[任务运行手册](docs/development/media-task-guide.md) · [公开测试素材报告](docs/acceptance/phase-02-4-public-test-media.md)
- Phase 03.1.0 已建立逐文件许可政策、合法公开与授权真实素材清单、25 段可控合成视频、人工标注模板/辅助页、来源组防泄漏划分和冻结评测配置。真实人工边界标注、100 个真实硬切等数量目标仍为 `PARTIAL`，不得宣称镜头检测算法完成。
- Phase 03.3 已实现 CoQuality 技术画质与疑似无效区间，并在 17 个授权来源、38,059 帧上生成 2,936 个窗口及 536 个新版本质量关键帧。自然人工准确率、低端设备和 Worker 持久化仍未完成。
- Phase 06 已实现 StoryOpt 意图、事件驱动候选选择、重复/多视角约束、目标时长失败解释、音乐/字幕/滤镜/转场计划、结构化时间线验证及硬切源音频预览适配。完整效果渲染、Android 产品页和真实用户研究仍属后续阶段。[Phase 06 报告](docs/acceptance/phase-06-report.md)
- Phase 07 已实现 `AUTO_EDIT`/`STORY_RENDER` Worker 编排、MySQL
  `0011_phase070`、`StoryRenderPlan/v1`、横竖 720p、硬切/叠化/淡黑、
  基础滤镜、授权音乐混音/ducking、ASR 字幕、完整 MP4 验证及本机 API/UI。
  旅游、校园、同素材双意图和效果控制均实际渲染；自然多手机、真实用户研究、
  Android Media3 和生产级渲染仍未完成。[Phase 07 报告](docs/acceptance/phase-07-report.md)
- Phase 07.1 将旧旅游 24 个短片段改为 10 个中位 3.2 秒的故事镜头，新增
  9 个真实叠化、暖/冷调色、片头/章节/结尾、数字推拉、117/72 BPM 项目自有音乐、
  最终响度归一和质量报告；轻快/舒缓同素材版分别为 8/6 镜头。负责人视觉复验
  仍为 `PENDING_REVIEW`。[Phase 07.1 报告](docs/acceptance/phase-07-1-report.md)

自检状态见 [Phase 02.1 验收报告](docs/acceptance/phase-02-1-report.md)。

## 快速启动

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_android.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test_ffmpeg_smoke.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/import_media.ps1 list
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
```

MySQL 初始化脚本会隐藏读取管理密码，并在被忽略的 `.env`/`.env.test` 中保存专用账号随机密码。不要在聊天或命令参数中公开密码。

## 文档导航

- [跨 Agent 强制接手入口](AGENTS.md)
- [当前 Agent 状态](docs/agent/CURRENT_STATE.md)
- [当前跨 Agent 交接](docs/agent/HANDOFF.md)
- [跨平台项目交接说明](PROJECT-HANDOFF.md)
- [项目章程](docs/00-project-charter.md)
- [赛事研究](docs/01-competition-research.md)
- [官方资料索引](docs/references/official/README.md)
- [竞品与开源研究](docs/02-competitor-research.md)
- [产品需求](docs/03-requirements.md)
- [需求追踪矩阵](docs/14-requirements-traceability.md)
- [数据契约](docs/06-data-contracts.md)
- [媒体流程](docs/07-media-pipeline.md)
- [隐私与许可](docs/09-privacy-and-licensing.md)
- [风险登记](docs/10-risk-register.md)
- [测试策略](docs/12-testing-strategy.md)
- [数据与评测](docs/13-dataset-and-benchmark.md)
- [本地环境](docs/development/local-setup.md)
- [MySQL 配置](docs/development/mysql-setup.md)
- [后端指南](docs/development/backend-guide.md)
- [Android 配置](docs/development/android-setup.md)
- [测试指南](docs/development/testing-guide.md)
- [依赖锁](docs/development/dependency-lock.md)
- [FFmpeg 安装与验证](docs/development/ffmpeg-setup.md)
- [真实媒体测试素材](docs/development/media-test-materials.md)
- [媒体审计工具](scripts/media_audit/README.md)
- [媒体导入手册](docs/development/media-import-guide.md)
- [媒体探测规则](docs/development/media-probe-guide.md)
- [媒体时间模型](docs/development/media-time-model.md)
- [缩略图生成指南](docs/development/media-thumbnail-guide.md)
- [代理视频指南](docs/development/media-proxy-guide.md)
- [派生媒体色彩策略](docs/development/media-colour-policy.md)
- [Phase 02 前置调查](docs/development/phase-02-readiness.md)
- [真实素材验收报告](docs/acceptance/phase-02-0-real-media-report.md)
- [Phase 02.0 最终收尾报告](docs/acceptance/phase-02-0-final-review.md)
- [Phase 02.2 验收报告](docs/acceptance/phase-02-2-report.md)
- [Phase 02.3 验收报告](docs/acceptance/phase-02-3-report.md)
- [ADR-006 媒体工具链](docs/adr/006-media-toolchain.md)
- [ADR-007 阶段门禁拆分](docs/adr/007-phase-02-acceptance-gates.md)
- [ADR-008 本地媒体域与一致性](docs/adr/008-local-media-scope-and-import-consistency.md)
- [ADR-009 派生媒体时间与色彩](docs/adr/009-derivative-time-and-colour.md)
- [ADR-010 单次 filtergraph 渲染](docs/adr/010-phase-023-single-pass-render.md)
- [ADR-011 MySQL 媒体任务队列](docs/adr/011-phase-024-mysql-task-queue.md)
- [ADR-012 Phase 07 自动剪辑与可执行渲染](docs/adr/012-phase-07-auto-edit-and-executable-render.md)
- [ADR-013 Phase 07.1 故事级剪辑与质量门](docs/adr/013-phase-07-1-story-and-quality.md)
- [Phase 02.4 验收报告](docs/acceptance/phase-02-4-report.md)
- [Phase 02 整体候选验收报告](docs/acceptance/phase-02-final-report.md)
- [Phase 02.4 公开测试素材报告](docs/acceptance/phase-02-4-public-test-media.md)
- [Phase 02.4 最终负责人播放复核](docs/acceptance/phase-02-4-final-owner-review.md)
- [Phase 03.1.0 候选验收报告](docs/acceptance/phase-03-1-0-report.md)
- [Phase 03.1.0 许可报告](docs/acceptance/phase-03-1-0-license-report.md)
- [Phase 03.1.0 许可政策](docs/acceptance/phase-03-1-0-license-policy.md)
- [镜头数据集规格](docs/algorithms/phase-03/shot-dataset-specification.md)
- [镜头人工标注规范](docs/algorithms/phase-03/shot-annotation-guidelines.md)
- [镜头评测协议](docs/algorithms/phase-03/shot-evaluation-protocol.md)
- [剪辑计划契约](docs/development/edit-plan-contract.md)
- [精确裁剪、拼接与音画同步](docs/development/exact-render.md)
- [本机渲染指南](docs/development/render-guide.md)
- [研究文献](docs/references/bibliography.md)
- [长期 Codex 指令](AGENTS.md)

## 尚未实现

本项目当前仍不是完整商业产品。媒体导入、特征、CoAlign、EventGraph、StoryOpt、
任务、基础效果和端到端自动 MP4 原型已在分阶段范围通过或待负责人审查；
高级效果、多轨编辑、多人协作、Android 完整创作流程、生产级渲染和正式用户
实验仍属后续阶段。
`PLANNED` 表示已规划，`NOT_IMPLEMENTED` 表示当前不存在。最终许可证和公开仓库
策略仍由负责人决定。
