# CoFrame 总体系统架构 V1.1

## 1. 架构状态

| 项 | 决定 |
| --- | --- |
| 形态 | 模块化单体后端 + 独立 Worker + Android 原生客户端 + 独立算法库 |
| 服务端主数据库 | MySQL 8.x，Phase 01 使用 8.4 LTS 候选 |
| 媒体文件 | 开发期本地文件系统，通过存储端口隔离；后续可换 S3 兼容对象存储 |
| 通信 | Android 使用 HTTPS/JSON API 和受限媒体下载；异步任务以持久化状态查询/轮询，后续可评估 SSE |
| 身份 | Phase 08 实现短时 Access Token + 可撤销 Refresh Session |
| 部署 | 单机 Compose 起步：反向代理、API、Worker、MySQL、本地媒体卷；不以微服务为前提 |

本文件中的组件是设计，不代表 Phase 00 已创建代码。

## 2. 设计原则

1. **契约优先**：API、算法、时间线和 Android 共享稳定字段、状态与版本。
2. **模块化单体**：业务事务在同一进程完成，媒体计算移到 Worker；模块间禁止隐藏循环依赖。
3. **持久化任务**：任务状态、租约和结果索引在 MySQL，内存队列只是可选调度缓存。
4. **算法纯化**：算法包不读取数据库、HTTP、具体模型服务或用户路径。
5. **非破坏式数据**：原素材不变，分析/事件图/时间线版本不可变，当前状态是可追溯投影。
6. **证据优先**：精确同步、事件关联、叙事选择和编辑影响均可解释。
7. **安全默认**：项目成员、素材授权、外部模型和文件访问逐层验证。
8. **按需扩展**：Redis、消息队列、图数据库、独立搜索服务仅在可测瓶颈触发。

## 3. 系统上下文

```mermaid
flowchart LR
    MemberA[成员 A] -->|创建/邀请/创作/编辑| Android[Android 原生客户端]
    MemberB[成员 B] -->|采集/导入/授权| Android
    Android -->|HTTPS API| API[FastAPI 业务服务]
    Android -->|上传/下载| API
    API -->|读写事务| DB[(MySQL 8.x)]
    API -->|创建/查询任务| DB
    Worker[独立媒体/算法 Worker] -->|领取任务/提交结果| DB
    Worker -->|FFmpeg/FFprobe| Media[(本地文件存储)]
    API -->|流式读取| Media
    Worker -->|可替换适配器| LocalModel[本地模型]
    Worker -. 明确授权 .-> RemoteModel[外部模型/API]
    Admin[项目负责人/运维] -->|部署/备份/监控| Ops[运行与评测支撑]
    Ops --> API
    Ops --> Worker
    Ops --> DB
```

边界说明：

- 原始媒体不经过 MySQL BLOB。
- API 不在请求线程执行长任务；它只创建可持久化任务并返回任务 ID。
- Worker 与 API 共享契约、服务进程和数据库，但以不同进程运行。
- 外部模型为虚线且必须经过授权、适配器和数据最小化策略。

## 4. 系统组件图

```mermaid
flowchart TB
    subgraph Edge[接入边界]
        Proxy[反向代理/TLS]
    end
    subgraph App[FastAPI 模块化单体]
        Auth[Authentication/Users]
        Projects[Projects/Membership]
        Assets[Assets/Uploads/Permissions]
        MediaJobs[MediaJobs]
        Analysis[Analysis/Algorithms orchestration]
        Events[Events]
        Creation[CreationIntent/Timelines]
        Editing[Editing]
        Rendering[Rendering]
        Audit[Audit/Evaluation]
        Repos[Repositories/Unit of Work]
    end
    subgraph Compute[独立计算进程]
        Worker[Job Dispatcher]
        FF[FFmpeg/FFprobe Runner]
        Algos[CoAlign/EventGraph/StoryOpt/DeltaEdit]
        Adapters[Visual/Speech/Semantic/Intent adapters]
    end
    Android[Android App] --> Proxy --> App
    Assets --> StorePort[StoragePort] --> FS[(File/S3-compatible)]
    Repos --> MySQL[(MySQL)]
    Worker --> Repos
    Worker --> FF
    Worker --> Algos
    Worker --> Adapters
    FF --> FS
    Auth --> Projects
    Projects --> Assets
    Assets --> MediaJobs
    MediaJobs --> Analysis
    Analysis --> Events
    Creation --> Events
    Editing --> Creation
    Rendering --> Editing
    Audit --> Repos
```

## 5. Android 架构

```mermaid
flowchart TB
    UI[Compose Screen/Component] --> VM[ViewModel + StateFlow]
    VM --> UseCase[Domain Use Cases]
    UseCase --> Repo[Repository Interfaces]
    Repo --> Remote[Retrofit/OkHttp API]
    Repo --> Cache[Room Local Cache/Draft]
    Repo --> Uploader[WorkManager Uploader]
    Repo --> RenderSync[Download/Export Coordinator]
    Camera[CameraX Capture] --> MediaStore[Photo Picker / ContentResolver]
    MediaStore --> Repo
    Player[Media3 Player/Transformer] --> UI
    Player --> TimelineContract[Canonical Timeline Contract]
    Uploader --> Remote
    RenderSync --> Remote
```

### 分层职责

| 层 | 职责 | 禁止 |
| --- | --- | --- |
| UI | Compose 状态渲染、输入、导航、无障碍 | 直接联网、打开数据库、执行 FFmpeg 等价重任务 |
| Presentation | ViewModel、状态归一、一次事件 | 持有 Activity Context 的长生命周期引用 |
| Domain | 用例、权限前置判断、时间线/上传规则 | 依赖 Retrofit DTO 或 Room Entity |
| Data | API/Room/文件仓库、缓存和同步 | 把本地草稿视为服务端正式状态 |
| Platform | CameraX、Media3、Photo Picker、WorkManager | 绕过统一权限与契约 |

Android 本地草稿仅用于离线体验。服务端以版本号和幂等 operation ID 合并，无法合并的并发修改返回冲突。

## 6. 后端模块依赖

```mermaid
flowchart LR
    API[API Schemas]
    Auth[Authentication/Users]
    Project[Projects/Membership]
    Asset[Assets/Uploads/Permissions]
    Job[MediaJobs]
    Analyze[Analysis]
    Event[Events]
    Creation[CreationIntent]
    Timeline[Timelines/Editing]
    Render[Rendering]
    Audit[Audit/Evaluation]
    Shared[Shared Contracts/Time/IDs/Storage Ports]

    API --> Auth
    API --> Project
    API --> Asset
    API --> Creation
    API --> Timeline
    API --> Render
    Project --> Auth
    Asset --> Project
    Job --> Asset
    Analyze --> Asset
    Analyze --> Job
    Event --> Analyze
    Creation --> Event
    Timeline --> Creation
    Render --> Timeline
    Audit --> Project
    Audit --> Job
    Auth --> Shared
    Project --> Shared
    Asset --> Shared
    Job --> Shared
    Analyze --> Shared
    Event --> Shared
    Creation --> Shared
    Timeline --> Shared
    Render --> Shared
```

依赖方向只能从左/上层指向稳定共享契约与右侧被依赖模块。算法编排服务可读取已获取的算法输入快照，但不把 ORM 对象传入算法包。跨模块“读”通过查询端口；“写”由一个拥有事务的应用服务协调。

## 7. 媒体处理流程

```mermaid
flowchart LR
    Upload[分片上传] --> Verify[长度/哈希/魔数校验]
    Verify --> Original[原始对象暂存并提交]
    Original --> Probe[FFprobe 探测]
    Probe --> Meta[元数据与文件种类]
    Meta --> Thumb[缩略图]
    Meta --> Proxy[代理视频候选]
    Proxy --> Shots[镜头边界]
    Shots --> Keys[关键帧]
    Shots --> Features[质量/音频/视觉/转写特征]
    Features --> Cache[版本化特征缓存]
    Cache --> Align[CoAlign]
    Align --> Event[EventGraph]
    Event --> Story[StoryOpt]
    Story --> Timeline[可编辑时间线]
    Timeline --> Render[FFmpeg 渲染暂存]
    Render --> Check[FFprobe 输出校验/哈希]
    Check --> Export[成片提交与下载]
```

失败发生在任意节点时，已提交上游产物保留为可追踪结果；当前任务失败不删除原素材。派生物以参数/版本键实现缓存和幂等。

## 8. 四项算法协作

```mermaid
flowchart LR
    Features[Shot/Feature Bundle] --> CoAlign
    CoAlign -->|EXACT_SYNC time transforms| EventGraph
    CoAlign -->|EVENT_ONLY evidence| EventGraph
    CoAlign -->|UNKNOWN explicit| EventGraph
    EventGraph -->|Versioned event graph| StoryOpt
    Intent[Structured CreationIntent] --> StoryOpt
    StoryOpt -->|Validated timeline vN| DeltaEdit
    Edit[Natural-language edit] --> DeltaEdit
    DeltaEdit -->|Timeline vN+1 + impact report| Validator[Constraint Validator]
    Validator -->|valid| Preview[Preview/Render]
    Validator -->|conflict| Report[Conflict report to user]
```

算法不直接访问数据库。编排层传入：

- 带版本和 ID 的纯数据契约；
- 素材授权/可编辑范围的快照；
- 模型/配置版本；
- 确定性种子和截止时间。

编排层验证输出 schema、引用完整性、授权和硬约束后再持久化。

## 9. 素材上传时序

```mermaid
sequenceDiagram
    participant A as Android
    participant API as FastAPI
    participant DB as MySQL
    participant FS as Storage Port
    participant W as Worker
    A->>API: POST /upload-sessions (project, file hash, size, media type)
    API->>DB: 授权检查并创建 UPLOADING session
    API-->>A: session id, part size, missing parts
    loop 分片可重试
        A->>API: PUT part number + bytes + checksum
        API->>FS: 写暂存分片
        API->>DB: 提交 part metadata
        API-->>A: next/missing parts
    end
    A->>API: POST complete(hash)
    API->>FS: 顺序/流式拼接并计算完整 SHA-256
    API->>DB: 事务提交 Asset + STORAGE_OBJECT + media job
    API-->>A: asset id, job id
    W->>DB: 租约领取 probe job
    W->>FS: 流式读取原始文件
    W->>W: FFprobe + thumbnail/proxy
    W->>DB: 原子提交元数据和派生对象引用
```

如果完整哈希不匹配，会话返回可重试错误，不创建可用 Asset。原文件名只作为元数据，不用于文件路径。

## 10. 创作意图到成片时序

```mermaid
sequenceDiagram
    participant U as User
    participant A as Android
    participant API as FastAPI
    participant W as Worker/Algorithms
    participant DB as MySQL
    U->>A: 输入主题、时长、重点事件、禁用素材等
    A->>API: 提交创作意图
    API->>DB: 保存原始请求与 schema version
    API->>W: 创建 intent parse job
    W-->>API: constraints + preferences + questions/conflicts
    API-->>A: 澄清或可执行方案
    U->>A: 确认约束
    A->>API: apply constraints / generate
    API->>W: StoryOpt job(graph version, intent version)
    W-->>API: timeline proposal + explanations + validation
    API->>DB: 保存不可变 timeline version
    API-->>A: preview manifest and warnings
    U->>A: 局部修改
    A->>API: edit operation + locks
    API->>W: DeltaEdit job
    W-->>API: new version + diff + impact + conflicts
    U->>A: 发起导出
    A->>API: render request(timeline version)
    API->>W: render job
    W->>W: FFmpeg + ffprobe validation
    W->>DB: export file committed
    A->>API: download/share
```

## 11. 非破坏式编辑时序

```mermaid
sequenceDiagram
    participant U as User
    participant A as Android
    participant API as API/Editing
    participant DB as MySQL
    participant D as DeltaEdit
    U->>A: “登山换成朋友正面镜头，其他保持”
    A->>API: edit request + base_version + locks
    API->>DB: 读取版本与授权快照
    API->>D: intent scope + dependency graph
    D->>D: 计算影响集/候选/局部优化/差异
    D-->>API: proposed version + impact report
    API->>API: 验证锁定、授权、事件顺序、时长和引用
    alt 无冲突
        API->>DB: 追加 timeline version + operation audit
        API-->>A: 新版本、差异、影响范围
    else 冲突
        API-->>A: 冲突约束与可行动作，不提交版本
    end
    U->>A: undo
    A->>API: point current_version to prior version
```

## 12. 媒体任务状态机

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> LEASED: worker claims with lease token
    LEASED --> RUNNING: heartbeat begins
    LEASED --> QUEUED: lease expires without heartbeat
    RUNNING --> SUCCEEDED: validated result committed
    RUNNING --> RETRY_WAIT: retryable failure
    RETRY_WAIT --> QUEUED: next_attempt_at reached
    RUNNING --> FAILED: non-retryable or max attempts
    RUNNING --> CANCEL_REQUESTED: user/system cancel
    LEASED --> CANCEL_REQUESTED: cancel before start
    CANCEL_REQUESTED --> CANCELLED: worker checkpoint confirms cleanup
    CANCEL_REQUESTED --> CANCELLED: reconciler confirms no active lease
    SUCCEEDED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

租约使用随机 token；Worker 心跳必须匹配 token。任务提交使用 `(job_id, attempt, idempotency_key)` 唯一约束，重复回调不能二次提交派生物。

任务执行状态与算法求解状态不可混为一体：

| 层 | 状态 | 含义 |
| --- | --- | --- |
| Worker `media_jobs.status` | `QUEUED/LEASED/RUNNING/RETRY_WAIT/SUCCEEDED/FAILED/CANCEL_REQUESTED/CANCELLED` | 作业是否被运行/提交 |
| 算法结果 | `OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN/INVALID/DEGRADED` | 模型解、证明、超时或验证结论 |

算法正常证明不可行可以产生 schema-valid 领域结果，Worker 可 `SUCCEEDED`；`INVALID` 表示算法输出被独立验证器拒绝，Worker 不得提交时间线。`UNKNOWN` 表示超时且无可行解/不可行证明，不得伪装为 `INFEASIBLE`。任何求解超时/候选压缩范围都要持久化 `model_scope`。

## 13. 部署架构

```mermaid
flowchart TB
    Internet[Internet/Private LAN] --> ReverseProxy[TLS Reverse Proxy]
    ReverseProxy --> API1[FastAPI instance]
    ReverseProxy --> API2[Optional API replica]
    API1 --> DB[(MySQL 8.x Primary)]
    API2 --> DB
    API1 --> MediaVolume[(Local Media Volume)]
    API2 --> MediaVolume
    W1[Worker A] --> DB
    W2[Worker B optional] --> DB
    W1 --> MediaVolume
    W2 --> MediaVolume
    DB --> Backup[(Encrypted Backup)]
    MediaVolume --> Backup
    Metrics[Logs/Metrics] --- API1
    Metrics --- W1
```

首版不引入 Redis。MySQL 的 `FOR UPDATE SKIP LOCKED` 和租约可支持受限规模 Worker。触发独立消息队列的条件必须由任务领取延迟、数据库争用和吞吐测试决定。

## 14. 任务领取与原子提交设计

### 领取

在短事务内：

1. 选择 `status=QUEUED` 或 `RETRY_WAIT AND next_attempt_at<=now` 的记录；
2. 使用 `FOR UPDATE SKIP LOCKED` 和索引顺序；
3. 写入 `lease_token`、`lease_expires_at`、`worker_id`、`attempt_count+1`；
4. 状态改为 `LEASED`；
5. 提交事务后执行。

### 幂等

- 业务提交点使用唯一 `idempotency_key`。
- 输入哈希、配置版本和上游版本组成派生缓存键。
- 媒体写入 `STAGED` 对象并计算哈希，校验通过后才在事务中提交 `COMMITTED` 引用。
- 崩溃留下的 `STAGED/ORPHAN` 由清理器按保留期处理，不能删除已提交对象。

### 原子边界

文件系统和数据库无法共享一个事务，因此采用“先写不可见暂存对象，后提交数据库引用，再由清理器回收未提交对象”的补偿协议。数据库提交成功后若清理失败，只产生可回收孤立文件，不产生缺失引用。

## 15. 授权撤回传播

授权撤回不是单个布尔值：

1. 写入新的资产授权版本并立即阻止 API 下载/预览。
2. 将相关缩略图、代理、特征、转写缓存标记 `TAINTED/REVOKED`。

## Phase 02.2 派生媒体边界

Phase 02.2 在既有模块化单体内增加同步派生应用服务，复用 `MediaToolRunner`、`MediaProbe`、`MediaValidation` 和 `MediaStorage`。缩略图/代理通过素材 ID 和 scope 进入服务，不接收 HTTP 任意路径或命令；输出经暂存、验证、摘要与原子发布后写 MySQL。HTTP 只读查询不能生成媒体，生产默认关闭。

当前同步执行是 Phase 02.4 独立 Worker 的边界前置，不把长任务放入 FastAPI `BackgroundTasks`。时间映射与色彩决策见 [ADR-009](adr/009-derivative-time-and-colour.md)。

## Phase 02.3 剪辑与基础渲染边界

Phase 02.3 在现有模块化单体中增加四层职责：`EditPlan` 契约、独立计划验证器、统一时间线规划器、单次 filtergraph 渲染与验证服务。`RenderService` 只接收已持久化授权素材 ID，不读取客户端路径或 FFmpeg 参数；CLI 和回环 API 共用该服务。

计划先对全部源帧 PTS、素材、流、授权、存储和资源检查，再在全局 CFR 帧网格上生成逐片段映射。FFmpeg 一次完成源区间解码、旋转/SAR/FIT、音频重采样/补静音和顺序拼接，输出经完整解码与采样数检查后原子发布到 `exports/`。MySQL 保存不可变计划、渲染执行和逐片段来源追踪。决策见 [ADR-010](adr/010-phase-023-single-pass-render.md)。

该边界不包含完整异步 Worker、多轨/字幕/复杂转场、Android 编辑器或 StoryOpt/DeltaEdit。
3. 取消尚未开始的渲染；运行中渲染在安全检查点停止。
4. 事件图边和草稿引用保留最小 tombstone 以满足审计，但不得展示内容。
5. 服务端成片按授权范围和保留政策删除/隔离；已下载到其他设备的副本无法远程保证删除。
6. 审计日志只记录身份、时间、范围和动作，不复制媒体内容。

## AI 创作与手动编辑的扩展边界

Phase 03.0 的调研和只读可行性范围沿用原验收条件。完整创作链在后续阶段将意图、事件证据和版本化特征交给 StoryOpt，由应用层验证结构化方案并产生 canonical 时间线。用户和 DeltaEdit 基于同一时间线提交编辑操作。Media3 预览和 FFmpeg 导出分别声明可执行的能力。

### 现有基础与设计缺口

| 能力 | 已有基础 | 需要补齐的边界 |
| --- | --- | --- |
| 选择、叙事和节奏 | Phase 03 草案有源镜头、质量、音频与语义特征。StoryOpt 已设计镜头选择、先后及直接相邻 | 从已发布特征到 StoryOpt 候选需要版本化证据引用与源区间解析。Phase 06 产出结构化意图约束、镜头选择、节奏和效果建议 |
| 多轨及文字 | canonical 草案已定义视频、音频、字幕和元数据轨 | Phase 06 定义逻辑轨道角色、叠层/混音语义及文字与字幕区别。Phase 10 提供手动轨道管理，Phase 11 实现合成 |
| 转场与基础效果 | Phase 02 渲染支持顺序硬切。StoryOpt 已约束相邻转场 | 明确转场由一条相邻边管理，效果参数需类型、版本和边界校验。Phase 06 规划，Phase 10 编辑，Phase 11 实际执行 |
| 音量、淡入淡出与音乐 | Phase 02 支持片段原声增益及缺失音轨补静音 | 独立音乐/原声来源、授权、重叠混音、增益与淡入淡出分别建模。Phase 10 管理轨道和参数，Phase 11 实际混音 |
| 非破坏式修改 | 已设计不可变版本、稳定 ID、锁和局部重规划 | 撤销及恢复可能生成内容相同的新版本，内容哈希用于索引。修改时校验转场边缘、叠层、混音及字幕的可见变化 |
| 可复现预览和导出 | Phase 02 `coframe.edit-plan/v1` 和输出规格已通过验收，ADR 已划分预览与权威导出 | Phase 07 检查计划能否无语义损失地投影到旧渲染器。Phase 11 固定素材、效果、字体、输出 profile 和工具链版本 |

### 模块之间的数据流

1. **Phase 03 提供源素材证据。** 特征经版本引用交给后续应用服务。应用服务读取镜头、素材局部 PTS、质量、词段及其他可用模态，组装 StoryOpt 所需纯数据。特征模块只描述源素材及分析质量，效果选择、项目输出位置和编辑历史归后续模块。
2. **Phase 06 生成并校验结构化方案。** 意图解析器提供硬约束、柔性偏好和需要澄清的问题。StoryOpt 决定选择、顺序、直接相邻、节奏及有限类型的效果建议。应用层核验并物化为 canonical 时间线，记录理由和受权证据引用。
3. **Phase 07 采用严格的旧渲染投影。** 当方案的已启用语义可由 Phase 02 完整表达时，按现有验证器生成 `coframe.edit-plan/v1`，沿用已验收的硬切、原声和 MP4 路径。能力缺口以诊断返回。原型如需生成硬切可执行候选，应将可用能力作为重新规划输入，重新验证时长、硬约束和锁后发布新候选。原方案与原版入口继续可追溯。
4. **Phase 10 与 11 分担编辑和执行。** 编辑操作只提交新的时间线版本。预览和导出各自编译经验证的时间线，使用同一源裁剪、位置及轨道规则，显式报告不支持的效果与近似预览。导出仍由独立 Worker 执行，Phase 11 据实际效果组合重新审查 [ADR-010](adr/010-phase-023-single-pass-render.md) 的渲染方案。效果定义和可执行参数走白名单，编译细节保留在对应实现中。

时间线与效果候选契约集中在 [共享数据契约](06-data-contracts.md#414-edittimeline)。各阶段验收责任见 [研发路线](11-development-roadmap.md)和 [需求追踪](14-requirements-traceability.md#ai-创作与手动编辑的扩展追踪)。

## 16. 可靠性边界

- API 与 Worker 可水平追加实例，但多个实例共享 MySQL 与媒体卷；媒体卷必须一致可见。
- 本地文件系统部署只支持单机/共享卷。多节点部署前必须迁移到对象存储或共享文件系统。
- MySQL 备份与媒体备份必须有时点/版本关联；恢复演练同时验证元数据和文件哈希。
- 不使用 WebSocket 承担必要状态；任务 UI 可轮询，后续 SSE 只做通知，真实状态始终来自数据库。

## 17. 待验证架构事项

| 事项 | 当前候选 | Phase 01/02 验证 |
| --- | --- | --- |
| Python 3.12 工具链 | 独立 venv + lockfile | 所有数值/媒体依赖导入与测试 |
| AGP 9.5.3 + Gradle 9.6 + JDK 17 | 官方兼容表候选 | 空工程构建与 Compose/CameraX/Media3 smoke test |
| Media3 Transformer 与服务端 FFmpeg | 即时近似预览 + 服务端准确渲染 | 同时间线的裁剪/音频/画幅对比 |
| MySQL 任务队列 | 租约 + `SKIP LOCKED` | 崩溃恢复、并发领取、吞吐和争用 |
| 本地存储 | 文件系统适配器 + 暂存/提交 | 崩溃一致性、清理、对象 Key 防遍历 |
| 模型候选 | sherpa-onnx/TransNetV2/轻量视觉 | 许可证、CPU 内存、时延和效果 |
