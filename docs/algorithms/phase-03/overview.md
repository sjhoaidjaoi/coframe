# Phase 03 多模态素材特征分析总体设计

2026-12-03，负责人正式验收 Phase 03.0 为 `PASS`。Phase 02 正式归档为 `165377f0057326a1d9c5b004b6cbb41657303d98`。负责人随后仅授权并完成 Phase 03.1.0 数据准备、许可、标注规范和评测冻结，数据目标状态为 `PARTIAL`；正式检测算法与 Phase 03.1.1 未启动。此目录仍描述总体设计，03.1.0 实际交付见 [候选验收报告](../../acceptance/phase-03-1-0-report.md)。

> **2026-12-06 当前状态：** Phase 03.2 已完成入场定向修复，CoKey `v0.1.1` 保留原 R3 并修复有效预算与输入身份。Phase 03.3 CoQuality `v0.1` 已完成清晰度、曝光、运动、冻结、遮挡、时序风险和新版关键帧接入，当前 `OWNER_REVIEW_REQUIRED`；Phase 03.4 未授权。见 [CoQuality 设计](coquality-algorithm-design.md)、[Phase 03.3 报告](../../acceptance/phase-03-3-report.md)与 [Phase 03.4 门禁](../../acceptance/phase-03-4-next-stage-gate.md)。

## 产品链路与边界

输入为当前获准的真实手机素材。系统先确定选中流、原件显示时间轴、代理映射可用性和音频局部时基，再生成镜头、代表帧、质量原因、音频特征、视觉特征及可选的本地语义和转写。MySQL 持久化运行记录、索引和对象引用，文件系统保存不可变大对象。面向朋友旅行、校园活动和聚会，CPU 双线程、有界解码、可跳过不可用模态。分析结果是人可审查的证据，可进入待选片段和后续核心算法。

```mermaid
flowchart LR
    A[授权素材和真实流] --> T[统一源时间轴]
    T --> S[镜头边界]
    S --> K[代表帧]
    T --> Q[质量窗口与异常区间]
    Q --> K
    T --> U[原音 PCM 与局部音频特征]
    K --> V[传统视觉特征和可选语义适配器]
    U --> F[版本化特征与授权索引]
    V --> F
    Q --> F
    K --> F
    S --> F
    F --> C[后续算法纯数据输入和回环查询]
```

逻辑依赖中质量在代表帧最终选择之前。研发顺序中 03.2 使用标为 `PROVISIONAL` 的轻量质量接口，03.3 接入正式质量分量并生成新的 Keyframe 版本。视觉语义依赖最终关键帧，音频与视觉质量分支可独立重算。授权门禁贯穿读取、发布、查询和缓存复用。

## 仓库实现与复用决策

| 领域 | 已有实现与证据 | Phase 03 候选接法 |
| --- | --- | --- |
| 授权、范围、源对象 | [manifest.py](../../../backend/src/coframe_backend/media/manifest.py) 逐项审核， [access.py](../../../backend/src/coframe_backend/media/access.py) `MediaSourceResolver.resolve` 核实 scope、当前 manifest、到期、存储记录与原件摘要 | 服务层沿用；Worker 在读取和发布处验证，算法仅接收内存窗口与稳定引用 |
| 真实流、时间轴与渲染语义 | [probe.py](../../../backend/src/coframe_backend/media/probe.py) 提取 FFprobe 与 cadence，[time.py](../../../contracts/src/coframe_contracts/time.py) 整数舍入，[derivative_engine.py](../../../backend/src/coframe_backend/media/derivative_engine.py) 和 [timeline.py](../../../backend/src/coframe_backend/media/timeline.py) 相对 PTS 与帧选择 | 共用时间转换，保持源时间和代理独立首帧。特征遍历使用原帧身份和受验证的代理映射 |
| 存储与派生 | [storage.py](../../../backend/src/coframe_backend/media/storage.py) 暂存与内容验证，[derivatives.py](../../../backend/src/coframe_backend/media/derivatives.py) 代理授权及校验，[derivative.py](../../../contracts/src/coframe_contracts/derivative.py) 发布现有时间误差摘要 | 大对象适配已定义的本地存储端口。现有代理只作有证据的快速通道 |
| 任务与恢复 | [task_queue.py](../../../backend/src/coframe_backend/media/task_queue.py) 幂等、依赖、租约及状态，[task_service.py](../../../backend/src/coframe_backend/media/task_service.py) 调度与执行控制，[task_artifacts.py](../../../backend/src/coframe_backend/media/task_artifacts.py) 发布回收，[worker/main.py](../../../backend/src/coframe_backend/worker/main.py) 信号与轮询 | 03.6 讨论共用队列内核和兼容的新增契约，保留现有媒体任务语义 |
| FFmpeg 子进程 | [runner.py](../../../backend/src/coframe_backend/media/runner.py) 参数数组、输出限额和终止，[windows_job.py](../../../backend/src/coframe_backend/media/windows_job.py) Windows 子进程树 | 后续新增受控流式解码入口，禁止将完整长视频或音频读入内存 |
| 数据库及公共契约 | [models.py](../../../backend/src/coframe_backend/db/models.py)、[0002](../../../backend/migrations/versions/0002_phase021_media_import.py)、[0003](../../../backend/migrations/versions/0003_phase022_derivatives.py)、[0004](../../../backend/migrations/versions/0004_phase023_edit_render.py)、[0005](../../../backend/migrations/versions/0005_phase024_media_task_queue.py)；[media.py](../../../contracts/src/coframe_contracts/media.py)、[edit.py](../../../contracts/src/coframe_contracts/edit.py)、[task.py](../../../contracts/src/coframe_contracts/task.py) | 当前物理表包含素材、派生、渲染和媒体任务。数据库设计文档中的 `shots`、`shot_features`、`transcripts` 为设计项，特征表及 API 在本阶段只拟稿 |
| 客户端、算法包 | [Android 工程](../../../android/app/build.gradle.kts) 使用 Kotlin/Compose；[算法包说明](../../../algorithms/README.md) 指明四项算法包边界 | Android 通过版本化 API 获取分页元数据与授权预览。纯算法包只收契约对象，保留独立测试 |

显式 SDR 可进入已定义的像素转换。缺失色彩标记保留 `UNKNOWN`，可在策略允许时计算带来源标记的相对亮度特征。HDR 的 Phase 02 安全拒绝继续有效，03.0 像素证明限于 SDR 样本。原音分析走原件，代理 AAC 用于预览。按已通过的 Phase 02 媒体契约保留左闭右开区间。

## 对后续算法的输入

| 消费者 | 数据 | 保留的证据边界 |
| --- | --- | --- |
| CoAlign | 带音频运行段、样本索引和本地时间的峰值及配对指纹，音频有效区间和稀有度，局部描述子及空间坐标，语义向量，源 PTS 与可用性 | 后续判断物理锚点、传播与录制延迟。共享音轨或画面相似提供候选证据 |
| EventGraph | 镜头区间、代表帧、视觉/语义向量、音频能量/谱形/事件线索、来源关系及各时间轴 | 后续判断关系类型。稀疏候选的缺失保持证据不足 |
| StoryOpt | 画面候选及源时长、清晰/曝光/抖动原因、无效区间、覆盖和冗余描述子、授权状态 | 质量各分量与创作偏好分别使用，由后续优化决定选片和顺序 |
| DeltaEdit | 稳定素材与特征 ID、不可变运行版本、精确区间、依赖边与影响范围候选 | 以版本与授权复核作为工具输入，最小变动范围由后续算法求解 |

主体信息限场景/物体标签、自愿标签或项目内短期抽象聚类。身份识别不作为运行条件。可替换本地 ASR 为 Phase 03 的 Should 项，时间戳、中文质量、缺失和撤回纳入 03.5/03.7。经另行明确授权的地理信息在 03.6 设计受控读取并在 03.7 验收，默认缺省和本地限制见 [逐阶段计划](implementation-roadmap.md)。

特征可作为 StoryOpt 的输入证据。后续应用服务按 [源证据交接契约](feature-contracts.md#提供给叙事及局部编辑的源证据)组装候选，并复核源区间与授权。预览、剪辑和特效编译由后续阶段负责。补充设计沿用 03.0 的原验收范围。 [AI 创作与编辑扩展边界](../../04-system-architecture.md#ai-创作与手动编辑的扩展边界)

## 设计导航

- [文献与候选](literature-review.md) · [数学模型与伪代码](algorithm-design.md)
- [时间与特征契约](feature-contracts.md) · [MySQL、Worker、API 与缓存](storage-and-task-design.md)
- [数据和标注](dataset-and-annotation.md) · [评测计划](evaluation-plan.md)
- [Phase 03.1–03.7 门禁](implementation-roadmap.md)
