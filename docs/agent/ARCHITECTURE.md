# CoFrame 真实系统架构

更新日期：2026-12-12（补充 R00.2 命令层与恢复权限事实；历史章节未改写）

本文件区分“仓库中已存在的实现”和“规划中的融合目标”。仅有设计文件和目录名不代表功能已验证。

## 0. R00.2 新增控制层（2026-12-09）

在 FreeCut 工作台之上新增一层 CoFrame 自研控制层（`workbench/`），不改变 FreeCut 内部架构：

```text
开发者 CLI / 脚本
  → EditCommand/v1 校验（command-schema.mjs）
  → 工程与媒体访问检查（workspace.mjs）
  → revision 检查（state-store.mjs + timeline-v1.mjs 哈希）
  → 语义命令 → 上游 wire op 规划（op-plans.mjs）
  → FreeCut 真实动作层（freecut-bridge.mjs → window.freecut.editProject）
  → 后置状态校验（executor.mjs）
  → 原子提交：project.json + edit-state.json + oplog.jsonl
```

硬边界：

- FreeCut 是唯一权威可写编辑状态；`CoFrameTimeline/v1` 只读（ADR-014）。
- 不存在第二套可写时间线，不存在第二套撤销栈。
- 不修改 FreeCut 的 `project.json` 格式；revision 与日志为侧车。

R00.2-R1 定向修复后，提交链增加严格 JSONL ledger、同机项目锁、v2 预写 journal、before/after project 指纹、torn-tail quarantine、纯只读 state 和 PENDING owner 写入门禁。锁只覆盖 CoFrame 命令进程；浏览器编辑器仍不取锁，AI 与人工采用顺序交接。

## 1. 实际技术栈

| 层 | 实际版本/状态 |
| --- | --- |
| Python | 项目 `.venv` = CPython 3.12.16 |
| 后端 | FastAPI 0.165.0、Pydantic 2.14.4、SQLAlchemy 2.1.9、Alembic 1.20.1、Uvicorn 0.55.0 |
| 数据库 | MySQL 8.0.46；最近记录 Alembic `0011_phase070 (head)` |
| Android | Kotlin/Compose、AGP 9.5.3、Gradle Wrapper 9.6.0、JDK 17、compileSdk 37.1、Media3 1.11.1 |
| 媒体 | 项目级 FFmpeg/FFprobe 9.1 Gyan.dev Essentials，GPLv3，仅批准开发/测试 |
| FreeCut 工作台 | React 19.2.5、TypeScript 7.0.2、Vite Plus、Zustand、Mediabunny、WebCodecs；固定上游 commit |
| Node/npm | 实测 Node v24.22.2、npm 11.19.1 |

## 2. 仓库目录

```text
android/                  Kotlin/Compose/CameraX/Media3 客户端
backend/                  FastAPI、领域模块、Worker、Alembic
contracts/                跨层 Pydantic/JSON 契约
algorithms/               CoAlign/EventGraph/StoryOpt/DeltaEdit 与特征算法
evaluation/               数据集、评测和实验工具
docs/                     产品、架构、契约、ADR、验收和当前 Agent 文档
scripts/                  安装、测试、验收和打包脚本
infra/                    工具链锁和基础设施
media_data*/              本地媒体边界，Git 忽略
.tools/                   隔离工具、FreeCut、实验、媒体和审核材料，Git 忽略
```

## 3. 旧 CoFrame 后端

### 3.1 领域模块

- `alignment`：CoAlign 任务、仓储和 API。
- `analysis`：镜头、关键帧、质量、音频、语义和转写特征。
- `eventgraph`：事件图任务、证据、仓储和 API。
- `storyopt`：意图解析、候选选择、时间线验证和 API。
- `storyrender`：可执行 StoryRenderPlan 和最终渲染。
- `autoedit`：自动编辑编排和本机 UI/API。
- `media`：导入、派生、渲染、任务和只读内容 API。
- `db`：SQLAlchemy 模型。
- `worker`：独立任务 Worker。

### 3.2 API 路由组

当前 `backend/src/coframe_backend/main.py` 挂载：

- `/health`、`/ready`
- `/api/v1/system`
- `/api/v1/media`
- `/api/v1/renders`
- `/api/v1/media-tasks`
- `/api/v1/analysis`
- `/api/v1/auto-edit`
- `/api/v1/alignment`
- `/api/v1/eventgraph`
- `/api/v1/storyopt`
- `/api/v1/story-render`

这些路由实际存在；具体行为、参数和阶段限制以源码、OpenAPI 和对应验收报告为准。

## 4. 数据库

实际迁移从 `0001_phase01_foundation.py` 到 `0011_phase070_story_render.py`。

主要实体组：

- 用户/心跳/媒体 scope；
- storage objects、media assets、metadata、derivatives、import runs；
- media tasks/events/dependencies；
- analysis runs、feature versions/artifacts、shots、keyframes、quality、audio、semantic、transcript；
- alignment runs/inputs/dependencies；
- event graph runs/events/nodes/edges/evidence/assessments；
- storyopt runs/dependencies/timeline clips；
- story render/auto edit runs；
- edit plans、render runs、clip mappings；
- analysis grants 和 artifact references。

数据库是唯一正式服务端主数据库。`docs/05-database-design.md` 同时包含部分未来设计，不能把未迁移表视为已实现。

## 5. 算法包

| 包 | 当前事实 |
| --- | --- |
| `coalign` | 已实现并以分阶段范围通过工程审查；自然多设备真值仍有限制 |
| `eventgraph` | `coframe.eventgraph/v0.1.1` 已工程闭环并进入阶段范围审查/验收链 |
| `storyopt` | Phase 07.1 状态记录为 `coframe.storyopt/v0.3.2`，属于启发式近似，不证明全局最优 |
| `deltaedit` | 包和长期契约边界存在；产品级局部编辑和完整验证未在本轮确认，按后续阶段处理 |
| `coshot/cokey/coquality/coaudio/cosense` | 已有分阶段实现与验收证据，需按各状态 JSON 查看限制 |

算法包必须保持纯数据输入输出，不读取 MySQL、FastAPI 配置或用户路径。

## 6. Android

- `android/app` 为 Kotlin/Compose 应用。
- Gradle Wrapper 9.6.0；项目级 JDK 17 和 Android SDK 位于 `.tools/`。
- 历史证据表明 Debug 构建、lint 和 JVM 单测通过。
- 当前 Android 是否已连接 FreeCut 统一时间线和完整产品工作台：`NOT_IMPLEMENTED`。
- 真机 Media3 成片播放、多人权限和完整产品流程仍为后续阶段。

## 7. FreeCut 转型工作台

位置：`.tools/freecut-upstream`

当前实际能力：

- 浏览器多轨时间线、媒体库、预览、关键帧、效果、转场、音频和 MP4 导出；
- 19 类结构化编辑操作契约；
- 真实 Chrome UI 自动化已覆盖导入、拖入时间线、播放、scrub、分割、修剪、Undo/Redo、音量、保存、刷新恢复和导出；
- CoFrame 模式已隔离受限模型。

当前限制：

- 与旧 CoFrame Project/MySQL 的权威项目模型尚未融合；
- 统一 canonical timeline 和 EditCommand 仍是 R00.2/R01 待授权设计；
- 浏览器 File System Access handle 与 Python Worker 的授权桥未实现；
- FreeCut 不是已验收的最终正式编辑器。

## 8. 数据流

### 8.1 旧 CoFrame 已实现链路

```text
授权媒体导入
→ MySQL/存储对象
→ Worker 媒体任务
→ 特征/对齐/事件图
→ StoryOpt 结构化时间线
→ StoryRenderPlan
→ FFmpeg 渲染
→ MP4 与质量验证
```

### 8.2 计划中的统一产品链路

```text
Android / Web / Desktop
→ CoFrame Product API + Project Authorization
→ FreeCut Workbench Adapter / Edit Command Service
→ canonical timeline
→ 浏览器预览 + Python Worker 分析/渲染
```

第二条链路尚未实现，不得写成当前架构。

## 9. 外部依赖与许可边界

- FFmpeg 9.1 GPLv3：仅开发/测试，公开分发未批准。
- MySQL Community 许可和商业分发方式需单独审查。
- FreeCut 代码为 MIT，但品牌、模板、模型和媒体需分别审查。
- MusicGen-Small 为 CC BY-NC 4.0，CoFrame 模式已禁用。
- CLAP、LFM、Supertonic、MOSS 等许可证或政策状态见 `docs/coframe-v2/third-party-compliance.md`。
- 审核和发布不得包含未授权模型权重、媒体或字体。

## 10. 当前架构限制

- 两套编号和两套时间线演进路径尚未正式统一。
- `StoryTimeline/v3` 与未来 `CoFrameTimeline/v1` 尚无批准迁移方案。
- 服务端权限和项目成员体系尚未在 Phase 08 正式实现。
- 原始媒体、代理、特征和成片仍需生产级清理、撤回和对象存储方案。
- 预览与最终渲染的完整效果一致性尚未覆盖全部功能。
- 生产级长视频、低配设备、Linux 和 Docker 验证未完成。

## 11. 关键源码路径

- `backend/src/coframe_backend/main.py`
- `backend/src/coframe_backend/media/`
- `backend/src/coframe_backend/analysis/`
- `backend/src/coframe_backend/alignment/`
- `backend/src/coframe_backend/eventgraph/`
- `backend/src/coframe_backend/storyopt/`
- `backend/src/coframe_backend/storyrender/`
- `backend/src/coframe_backend/worker/`
- `backend/src/coframe_backend/db/`
- `contracts/src/coframe_contracts/`
- `algorithms/src/`
- `android/app/`
- `.tools/freecut-upstream/src/`
- `.tools/freecut-upstream/headless/`

## 12. R00.2 命令层与恢复权限（2026-12-12 补充）

- 命令层：`workbench/src/{command-schema,op-plans,executor}.mjs`（8 单操作 + `batchEdit`），
  事务与状态：`{journal,idempotency,state-store,durable-fs,lock-set}.mjs`；
  权限：`principal.mjs`（ai|owner 双通道 + owner-grant）、`recovery-authorization.mjs`（恢复一次性授权）。
- 入口：`workbench/bin/coframe-edit.mjs`（AI CLI，普通编辑 + batchEdit；`recover`/`migrate` fail-closed）、
  `workbench/bin/coframe-owner-console.mjs`（owner 管理：apply/init-key/recover）、
  `workbench/bin/coframe-recover.mjs`（只读恢复诊断）。
- 权威契约见 `docs/coframe-v2/edit-command-protocol.md`（含 §9.2/§9.3 权限与恢复授权）与
  `docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md`。
- 安全边界：owner key 在仓库外，`LOCAL_TRUSTED_OPERATOR_ONLY`；同账户进程无 OS 级隔离，
  实测见 `docs/coframe-v2/security/windows-owner-key-acl.md`。

