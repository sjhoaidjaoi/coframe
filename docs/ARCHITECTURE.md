# CoFrame 架构（当前真实实现）

更新日期：2026-12-12（R00.2.5-T02-R2：恢复写操作 owner-HMAC 授权与 Windows ACL 安全假设）
本文只描述**仓库中已存在并已核实**的结构。完整细节版见 [docs/agent/ARCHITECTURE.md](agent/ARCHITECTURE.md)；“计划中的架构”在本文件 §9 单列，不得当作现状。

## 1. 技术栈（实测）

| 层 | 实际 |
| --- | --- |
| Python | 项目 `.venv` = CPython 3.12.16 |
| 后端 | FastAPI 0.165.0、Pydantic 2.14.4、SQLAlchemy 2.1.9、Alembic 1.20.1、Uvicorn 0.55.0 |
| 数据库 | MySQL 8.0.46；Alembic head `0011_phase070` |
| 工作台命令层 | Node ≥22（实测 v24.22.2）、纯 ESM `.mjs`、`node:test` |
| FreeCut 工作台 | React 19.2.5、TypeScript 7.0.2、Vite Plus、Zustand、Mediabunny、WebCodecs |
| Android | Kotlin/Compose、AGP 9.5.3、Gradle 9.6.0、JDK 17、compileSdk 37.1、Media3 1.11.1 |
| 媒体 | 项目级 FFmpeg/FFprobe 9.1（GPLv3，仅开发/测试） |

## 2. 目录结构

```text
android/        Kotlin/Compose/CameraX/Media3 客户端
backend/        FastAPI、领域模块、Worker、Alembic
contracts/      跨层 Pydantic/JSON 契约
algorithms/     CoAlign/EventGraph/StoryOpt/DeltaEdit 与特征算法
workbench/      CoFrame 自研 EditCommand 控制层（R00.2）
evaluation/     数据集、评测与实验工具
docs/           产品、架构、契约、ADR、验收、Agent 文档
scripts/        安装、测试、验收、打包脚本
infra/          工具链锁与基础设施
media_data*/    本地媒体边界（Git 忽略）
.tools/         FreeCut 上游、工具、实验、证据（Git 忽略）
```

## 3. 前后端关系

当前是**三段并存**，尚未融合为一条产品链路：

1. 旧 CoFrame 后端：`backend/src/coframe_backend/`（MySQL + Worker + 算法 + 渲染），有 11 组 API 路由。
2. FreeCut 浏览器工作台：`.tools/freecut-upstream`，自带项目文件（File System Access）与 WebCodecs 导出。
3. CoFrame 命令控制层：`workbench/`，以 Node CLI 驱动 FreeCut 的 headless/浏览器执行层。

浏览器工作台与 Python 后端**尚无统一项目模型**，也**没有**生产级 HTTP 桥。

## 4. FreeCut 底座与自主模块的关系

```text
调用方（CLI / 脚本 / 未来的 AI 助手）
  → EditCommand/v1 校验            workbench/src/command-schema.mjs
  → 工程与媒体访问检查              workbench/src/workspace.mjs
  → revision / 状态哈希校验         state-store.mjs + timeline-v1.mjs + edit-state-hash.mjs
  → 语义命令 → 上游 wire op 规划     op-plans.mjs（8 个 planner）
  → FreeCut 真实动作层              freecut-bridge.mjs → window.freecut.editProject
  → 后置状态校验                    executor.mjs
  → 原子提交 project.json + edit-state.json + oplog.jsonl（journal.mjs / durable-fs.mjs / idempotency.mjs）
```

硬边界（ADR-014）：

- FreeCut 是唯一权威可写编辑状态；`CoFrameTimeline/v1` 只读。
- 不存在第二套可写时间线，不存在第二套撤销栈。
- 不修改 FreeCut `project.json` 格式；revision 与日志为侧车。

R00.2-R1 后提交链具备：严格 JSONL ledger、同机项目锁、v2 预写 journal、before/after 指纹、torn-tail quarantine、只读 state、PENDING owner 写入门禁。锁只覆盖 CoFrame 命令进程，浏览器编辑器不取锁，AI 与人工顺序交接。

### 4.1 权限与恢复授权（T02-R1/R2）

```text
AI CLI（coframe-edit.mjs）           owner 管理入口（coframe-owner-console.mjs）
  普通 8 命令 / batchEdit               普通命令（持有 owner key 时）
  recover / migrate → RECOVERY_OWNER_INTERACTION_REQUIRED（规划前拒绝）   recover → 签发 owner-HMAC 授权并调用 executor.recover
                                                        ↓
                                  executor.recover(projectId) ← caller=owner-console 且授权校验通过
                                                        ↓
                  recovery-authorization.mjs：HMAC-SHA256(keyId 派生) + 重算 plan 摘要 + workspace/projectId/action 绑定
                                              + nonce 单次消费（recovery-grants.json）+ TTL
                                                        ↓
                  journal.mjs 追加审计（成功/失败均写，含授权摘要与恢复前后状态）
```

- AI CLI 不能通过请求 JSON、`actor/operator/human/force` 字段或固定字符串获得恢复写权限；`migrate` 未实现，明确拒绝。
- owner key 位于仓库外用户目录（`%USERPROFILE%\.coframe\owner-key.json`，0600 + Windows ACL 加固）；**不**进 Git、日志、命令行或审核 ZIP。
- 安全假设：`LOCAL_TRUSTED_OPERATOR_ONLY` —— 同一 Windows 用户账户下的其他进程（含 Codex）在 OS 层面仍可读取该文件，
  本原型不宣称 OS 级隔离，实测见 `docs/coframe-v2/security/windows-owner-key-acl.md`。

## 5. AI 模型层（当前事实）

- **不存在**产品级模型接入层：没有 provider 抽象、没有 prompt 版本管理、没有私有素材外发开关。
- 仓库中已有的是算法与实验侧能力（`algorithms/`、`evaluation/`）以及被 CoFrame 模式隔离的受限模型配置（MusicGen-Small 已禁用）。
- CoFrame 模式已隔离 FreeCut 自带的受限模型入口。
- 结论：AI 模型接入属于 MVP-02，当前为 `NOT_STARTED`（产品形态）。

## 6. AI 编辑工具层（当前事实）

- `workbench/src/op-plans.mjs` 实现 9 个 planner：`addClip`、`splitClip`、`trimClip`、`moveClip`、`removeClip`、`setVolume`、`addText`、`addTransition`、`batchEdit`（原子批量，上限 200 条）。
- 每个 planner 输出上游 wire op，并由 `executor.mjs` 做后置校验；失败不写盘。
- 尚无 `setTransform`、`addEffect`、`removeTransition`、`removeTrack` 的命令层 planner（上游 `removeTransition` 处理器**已存在**，缺的是命令层规划）。
- AI 输出目前**尚未**接入该层；该层是未来“AI → 命令”的落点。

## 7. 数据存储

- 正式服务端主库：MySQL 8.x，迁移 `0001_phase01_foundation.py` → `0011_phase070_story_render.py`。
- 主要实体组：用户/心跳/媒体 scope；storage objects / media assets / metadata / derivatives；media tasks/events；analysis runs / feature versions / shots / keyframes / quality / audio / semantic / transcript；alignment；event graph；storyopt timeline clips；story render / auto edit；edit plans / render runs / clip mappings。
- 工作台侧：`project.json`（FreeCut 权威）、`edit-state.json`（revision/哈希侧车）、`oplog.jsonl`（ledger）。
- 媒体：原始/代理/缩略图/特征/转写/成片独立存储；`media_data*/` 为本地边界，Git 忽略。

## 8. 视频分析与渲染流程

已实现（旧 CoFrame 链路）：

```text
授权导入 → MySQL/存储对象 → Worker 媒体任务 → 特征/对齐/事件图
→ StoryOpt 结构化时间线 → StoryRenderPlan → FFmpeg 渲染 → MP4 + 质量验证
```

已实现（工作台链路）：

```text
素材导入 → FreeCut 时间线 → EditCommand → 真实执行 → project.json
→ WebCodecs/浏览器导出 MP4（R00.2.5-T01 已验证 1920×1080/30fps 真实成片）
```

## 9. 计划中但**未实现**的架构

```text
Android / Web / Desktop → CoFrame Product API + 项目授权
→ Workbench Adapter / Edit Command Service → canonical timeline
→ 浏览器预览 + Python Worker 分析/渲染
```

该链路、`StoryTimeline/v3 → CoFrameTimeline/v1` 迁移方案、对象存储生产化、Phase 08 权限体系均**未实现**。任何文档不得把它们写成现状。

## 10. 模块依赖与关键源码

- `backend/src/coframe_backend/main.py`（路由挂载）
- `backend/src/coframe_backend/{media,analysis,alignment,eventgraph,storyopt,storyrender,autoedit,worker,db}/`
- `contracts/src/coframe_contracts/`
- `algorithms/src/`
- `workbench/src/{command-schema,op-plans,executor,state-store,journal,idempotency,durable-fs,time,timeline-v1,edit-state-hash,freecut-bridge,workspace,principal,recovery-authorization,lock-set}.mjs`
- `workbench/bin/{coframe-edit,coframe-owner-console,coframe-recover}.mjs`（AI CLI / owner 管理入口 / 只读诊断）
- `android/app/`
- `.tools/freecut-upstream/{src,headless}/`

依赖方向：`workbench → FreeCut`（单向）；`backend → algorithms + contracts`；`android → contracts`。禁止反向依赖。
