# CoFrame 统一数据契约 V1.1

## 1. 设计目标

统一契约用于 Android 预览、FastAPI、Worker、四项算法、MySQL JSON 快照和评测。契约必须跨语言表达、可版本化、可验证，不能依赖 Python ORM 对象。

本文是 Phase 00 逻辑契约，不代表已创建 Pydantic/Kotlin 类。Phase 01 将这些定义实现为生成或双向测试的 schema。

## 2. 通用信封

```json
{
  "schema_version": "coframe.contracts/v1",
  "id": "019b2d4c-7e10-7ab3-9cf1-6b3d2ba0ef01",
  "project_id": "019b2d4c-7e10-7ab3-9cf1-6b3d2ba0ef02",
  "created_at": "2026-11-30T08:00:00.000000Z"
}
```

通用规则：

- API 时间使用 RFC 3339 UTC；MySQL 使用 `DATETIME(6)` UTC。
- ID 为 UUIDv7；服务端生成，客户端只可为幂等请求提交临时 `client_operation_id`。
- 所有引用必须在该消费者可见的项目范围内存在。
- 未知枚举值默认拒绝；可选扩展放入有 schema 的 `extensions`，不能修改既有字段含义。
- 破坏性变更升级主版本；新增可选字段只升级次版本，并在兼容窗口内双读。
- 每个契约的 JSON Schema/Pydantic/Kotlin 类型必须有 round-trip 和拒绝未知字段测试。

## 3. 时间、区间与置信度

### 3.1 时间类型

| 名称 | 表达 | 含义 |
| --- | --- | --- |
| `created_at` | RFC 3339 UTC | 业务/数据库时间 |
| `capture_time_raw_us` | `int64` nullable | 原始设备/文件声明的拍摄时间，微秒 |
| `capture_timestamp_source` | enum | `DEVICE_ORIGINAL/FILE_METADATA/QUICKTIME/USER/UNKNOWN` |
| `timezone_offset_min` | `int16` nullable | 原始时区偏移，不等于完整时区名 |
| `pts_ticks` + `time_base_num/den` | 整数 | 媒体流内部精确时间，`t=ticks*num/den` 秒 |
| `corrected_ref_us` | `int64` nullable | 相对参考设备/时间的修正时间 |
| `timeline_us` | `int64` | canonical 时间线输出时间 |

canonical 时间线区间统一为左闭右开 `[start_us,end_us)`。源媒体区间同样左闭右开，并保留 PTS 时间基。转换到微秒只允许一次集中舍入，记录转换器版本；禁止在不同服务各自 round。

### 3.2 置信度

```json
{
  "score_raw": 0.8732,
  "calibration": {
    "method": "logistic",
    "version": "coalign-cal-v1",
    "confidence": 0.71
  },
  "user_confirmation": "UNREVIEWED"
}
```

- `score_raw` 是算法原始分，不能称为概率。
- `confidence` 只有在校准集合和校准器版本存在时才能出现。
- `user_confirmation`：`UNREVIEWED/ACCEPTED/REJECTED/CORRECTED`。
- 状态和置信度均需可空，不能用 0 或 1 伪造“未知”。

## 4. 核心契约

### 4.1 `MediaAsset`

| 字段 | 类型 | 必填 | 约束/含义 |
| --- | --- | --- | --- |
| `id/project_id` | UUID | 是 | 项目内 Asset |
| `kind` | enum | 是 | `PHOTO/VIDEO/AUDIO` |
| `owner_user_id` | UUID | 是 | 上传所有者 |
| `source_device_id` | UUID | 否 | 设备可为未知 |
| `original_object` | `StorageObjectRef` | 是 | 原始媒体引用 |
| `sha256` | hex string | 是 | 64 字符 |
| `original_filename` | string | 否 | 只作为显示与元数据 |
| `status` | enum | 是 | `UPLOADING/VALIDATING/READY/QUARANTINED/AUTH_REVOKED/DELETING/DELETED` |
| `capture_time` | `CaptureTime` | 是 | 未知时声明 unknown |
| `authorization_version` | int64 | 是 | 当前权限快照 |
| `duplicate_of` | UUID | 否 | 完全重复关系 |

输入由上传完成创建；输出供特征、算法和时间线引用。错误：`ASSET_NOT_READY`、`AUTH_REVOKED`、`HASH_MISMATCH`、`PROJECT_MISMATCH`。

```json
{
  "id": "019b...a01",
  "project_id": "019b...p01",
  "kind": "VIDEO",
  "status": "READY",
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "capture_time": {
    "raw_us": 1796028000000000,
    "source": "QUICKTIME",
    "timezone_offset_min": 480,
    "trust": "UNVERIFIED"
  },
  "authorization_version": 3
}
```

### 4.2 `MediaMetadata`

字段：`asset_id`、`format_names[]`、`duration_us?`、`video{codec,width,height,avg_fps{num,den},rotation_deg,time_base{num,den},pts_start?,pts_end?,pixel_format?,color_space?,color_transfer?}?`、`audio{codec,sample_rate,channels,time_base?}?`、`probe_version`、`probe_status`、`warnings[]`。

`video=null` 表示无视频；音频缺失必须有明确 `absence_reason`。可变帧率用平均帧率仅供展示，真实编辑依据 PTS。错误：`PROBE_FAILED`、`UNSUPPORTED_CONTAINER`、`NO_EDITABLE_STREAM`。

```json
{
  "asset_id": "019b...a01",
  "duration_us": 42300123,
  "video": {
    "codec": "hevc",
    "width": 1920,
    "height": 1080,
    "avg_fps": {"num": 30000, "den": 1001},
    "rotation_deg": 90,
    "time_base": {"num": 1, "den": 90000}
  },
  "audio": null,
  "probe_status": "PARTIAL",
  "probe_version": "ffprobe-8-candidate",
  "warnings": ["NO_AUDIO_STREAM"]
}
```

### 4.3 `Shot`

字段：`id/project_id/asset_id`、`ordinal`、`source_range{start_ticks,end_ticks,time_base}`、`detector{name,version}`、`confidence?`、`status(ACTIVE/SUPERSEDED/INVALID)`。

必须满足 `end > start`、`start >= 0`、`den > 0`；同一 ACTIVE 检测器版本的 ordinal 唯一。Shot 是分析片段，不是最终剪辑镜头。

```json
{
  "id": "019b...s01",
  "project_id": "019b...p01",
  "asset_id": "019b...a01",
  "ordinal": 4,
  "source_range": {"start_ticks": 1350000, "end_ticks": 1800000, "time_base": {"num": 1, "den": 90000}},
  "detector": {"name": "pyscenedetect-content", "version": "candidate-v1"},
  "status": "ACTIVE"
}
```

### 4.4 `FeatureBundle`

字段：`shot_id`、`features[]`；每个 feature 包含 `type`、`extractor{name,version}`、`model_id?`、`vector_object_id?`、`scalars`、`score`（原始分）、`producer_config_hash`、`created_at`。

未知特征类型可保留但不参与未经实现的计算。FeatureBundle 不携带数据库 ORM 或本地绝对路径；对象引用必须可被编排层解析。

```json
{
  "shot_id": "019b...s01",
  "features": [
    {"type": "QUALITY", "extractor": {"name": "quality-baseline", "version": "1.0"}, "scalars": {"sharpness": 0.62, "exposure": 0.81}, "score": 0.74}
  ]
}
```

### 4.5 `AlignmentEvidence`

字段：`id`、`match_id`、`kind(AUDIO_HASH/METADATA/VISUAL/SEMANTIC/SPEECH/USER)`、`score_raw`、`calibration?`、`support_count`、`offset_hypothesis_us?`、`supporting_object_id?`、`algorithm_version`、`details`。

```json
{"id":"019b...e01","match_id":"019b...m01","kind":"AUDIO_HASH","score_raw":0.91,"support_count":37,"offset_hypothesis_us":-420123,"algorithm_version":"coalign-audio-baseline-v1"}
```

### 4.6 `AlignmentMatch`

字段：`id/run_id/project_id`、`asset_a_id/asset_b_id`、`status(EXACT_SYNC/EVENT_ONLY/UNKNOWN)`、`offset_observation_us?`、`uncertainty_us?`、`score_raw`、`calibration?`、`evidence[]`、`reasons[]`。

规则：

- `EXACT_SYNC` 必须有物理时间锚点证据、足够内点和校准；不得只含语义相似。
- `EVENT_ONLY` 不得填伪造精确 offset。
- `UNKNOWN` 保留拒绝原因。
- `asset_a_id` 与 `asset_b_id` 顺序由规范化规则固定。

```json
{"id":"019b...m01","status":"EVENT_ONLY","score_raw":0.78,"offset_observation_us":null,"uncertainty_us":null,"reasons":["NO_SHARED_TIMING_ANCHOR"]}
```

### 4.7 `TimeTransform`

字段：`id/run_id/project_id`、`asset_id`、`component_id`、`model_type(TRANSLATION/AFFINE/USER_FIXED)`、`source_time_base`、`gauge_reference_asset_id`、`a{num,den}`、`b_us`、`valid_source_range?`、`uncertainty_us?`、`status`。

映射：`corrected_ref_us = a * (pts_ticks * time_base_num * 1_000_000 / time_base_den) + b_us`。实际实现先以约分有理数计算，最后统一舍入。

```json
{"id":"019b...t01","asset_id":"019b...a01","model_type":"AFFINE","a":{"num":1000002,"den":1000000},"b_us":420000,"valid_source_range":{"start_ticks":0,"end_ticks":5400000}}
```

### 4.8 `Event`

字段：`id/project_id/graph_version_id`、`title`、`summary?`、`granularity(MACRO/MESO/MICRO)`、`core_range?{start_ref_us,end_ref_us,status}`、`context_range?{start_ref_us,end_ref_us,status}`、`importance_raw?`、`confidence?`、`user_confirmation`、`evidence_refs[]`。

时间未知不填 0；`status` 为 `EXACT/APPROXIMATE/UNKNOWN`。同一事件可以包含多个不重叠阶段，核心区间与上下文区间不能混用。

```json
{"id":"019b...ev01","title":"登顶前的合影","time_range":{"start_ref_us":1796028060000000,"end_ref_us":1796028110000000,"status":"EXACT"},"confidence":0.84,"user_confirmation":"UNREVIEWED"}
```

### 4.9 `EventNode`

字段：`id/graph_version_id`、`node_type`、`target_id?`、`event_id?`、`label?`、`confidence?`、`attributes`。`EVENT` 节点关联 Event；其他节点引用 Shot/Asset/Device/Contributor/Scene/Subject。

```json
{"id":"019b...n01","graph_version_id":"019b...g01","node_type":"SHOT","target_id":"019b...s01","confidence":1.0}
```

### 4.10 `EventEdge`

字段：`id/graph_version_id/source_node_id/target_node_id`、`relation_type`、`score_raw`、`confidence?`、`evidence_refs[]`、`user_confirmation`。

关系白名单为 `SAME_EVENT/BEFORE/AFTER/OVERLAP/SIMULTANEOUS/DIFFERENT_EVENT/ALTERNATIVE_VIEW/DUPLICATE/PART_OF/BELONGS_TO/CAPTURED_BY/DERIVED_FROM`。`OVERLAP` 是时间关系，不推出 `SAME_EVENT`；`SAME_EVENT` 可连接不重叠阶段；`UNKNOWN` 不作为确定边。输出端必须做 DAG/时间/硬约束验证；不确定顺序不补边。

```json
{"id":"019b...ed01","source_node_id":"019b...n01","target_node_id":"019b...ev01","relation_type":"BELONGS_TO","score_raw":0.93,"user_confirmation":"ACCEPTED"}
```

### 4.11 `EventGraph`

字段：`id/project_id/version_no`、`alignment_run_id`、`nodes[]`、`edges[]`、`events[]`、`relation_assessments[]`、`algorithm_version`、`input_manifest_hash`、`created_at`、`warnings[]`。

图快照必须无悬空引用；节点/边最大数量、ID 唯一和图连通性由验证器检查。`relation_assessments[]` 记录已比较素材对的 `SAME_EVENT/DIFFERENT_EVENT/UNKNOWN`；未比较对可缺席，缺席按 `UNKNOWN` 处理，不得当作负关系。增量更新创建新版本。

```json
{"id":"019b...g01","version_no":2,"nodes":[{"id":"019b...n01","node_type":"SHOT","target_id":"019b...s01"}],"edges":[],"algorithm_version":"eventgraph-v1"}
```

### 4.12 `CreationIntent`

字段：`id/project_id/created_by`、`raw_text`、`schema_version`、`parse_status`、`theme?`、`target_duration?{min_us,max_us,preferred_us}`、`storyline?`、`focus_subjects[]`、`focus_events[]`、`style?`、`aspect_ratio?`、`keep_audio?`、`subtitles?`、`constraints[]`、`questions[]`、`parser{adapter,version}`。

`raw_text` 权限受限；日志不能打印全文。未解决冲突时 `parse_status=CONFLICT` 或 `NEEDS_CLARIFICATION`。

```json
{"id":"019b...i01","parse_status":"READY","raw_text":"剪成90秒，保留登顶和合照，节奏轻快","target_duration":{"min_us":85000000,"max_us":95000000,"preferred_us":90000000},"parser":{"adapter":"rule-intent","version":"1.0"}}
```

### 4.13 `CreationConstraint`

字段：`id/intent_id`、`code`、`hard`、`kind`、`target_type`、`target_id?`、`operator`、`value`、`priority`、`source_span?`。

`hard=true` 必须可验证；无法自动验证的语句不能擅自升级为硬约束。冲突返回涉及约束 ID。

```json
{"id":"019b...c01","code":"MUST_KEEP_EVENT","hard":true,"kind":"INCLUDE","target_type":"EVENT","target_id":"019b...ev01","operator":"EXISTS","value":true,"priority":100}
```

### 4.14 `EditTimeline`

候选字段包括 `id/project_id/timeline_id/version_no`、`parent_version_id?`、`schema_version`、`duration_us`、`tracks[]`、`transitions[]`、`locks[]`、`creation_intent_id?`、`event_graph_version_id?`、`planning_ref?`、`validation{status,violations[]}` 和 `document_hash`。验证状态候选为 `DRAFT/VALID/INVALID`，只有完成验证的版本可进入执行。该 canonical 契约用于后续阶段，已实现的 [Phase 02 `EditPlan/v1`](development/edit-plan-contract.md) 保持独立。

输出区间为左闭右开，满足 `0 ≤ start_us < end_us ≤ duration_us`。主视频逻辑顺序形成单一路径。对连续主路径，只有相邻转场才按实际重叠扣减时长。轨间叠层或混音由各自的轨道规则处理，其重叠不进入主路径扣减。输出边界在编译时按目标帧/采样网格统一量化，不能逐片段独立取整后累加误差。

`planning_ref` 可指向经验证的版本化 StoryOpt 决策，记录意图、事件图及特征版本引用、选中源区间、顺序、相邻关系、节奏与效果建议，并区分硬约束和可降级偏好。应用层验证计划，再产出可编辑时间线。人工编辑产生新版本并保留适用的来源引用。

```json
{"id":"019b...tv02","timeline_id":"019b...tl01","version_no":2,"duration_us":90000000,"tracks":[],"transitions":[],"locks":[],"validation":{"status":"DRAFT","violations":[]}}
```

### 4.15 `TimelineTrack`

候选字段包括 `id`、`type(VIDEO/AUDIO/SUBTITLE/TEXT/METADATA)`、`role`、`ordinal`、`name`、`enabled` 和 `clips[]`。同版本 ordinal 唯一，轨道的逻辑 ID 跨版本稳定。视频角色区分主画面和叠层，画面绘制顺序由轨道顺序决定。音轨角色区分原声、配乐等用途，启用的音轨按输出时间重叠混音，支持静音与增益。字幕使用时间化 cue，独立文字使用画面叠层区间。元数据轨仅提供证据与编辑标记。

```json
{"id":"019b...tr01","type":"VIDEO","role":"PRIMARY","ordinal":0,"name":"主画面","enabled":true,"clips":[]}
```

### 4.16 `TimelineClip`

媒体片段候选字段包括 `id/stable_clip_id`、`asset_id`、所选流、`shot_id?`、`event_id?`、`source_range`、`output_range`、`fill_mode?`、`effects[]`、`source_authorization_version` 和 `lock_refs[]`。源区间绑定原件、所选流、PTS 时基及映射版本。字幕 cue 与文字片段用各自的文本、输出区间和版本化样式引用表达，允许关联源转写证据。配乐等独立音频使用授权素材引用和自身源区间。

同一逻辑镜头修改后尽量保持 `stable_clip_id`。判断非目标内容是否保持时，要比较源范围、输出位置、可见或可听内容、样式、效果及相关边。

```json
{"id":"019b...c02","stable_clip_id":"019b...sc02","asset_id":"019b...a01","stream_index":0,"source_range":{"start_ticks":900000,"end_ticks":1350000,"time_base":{"num":1,"den":90000},"time_map_version":"phase02-relative/v1"},"output_range":{"start_us":12000000,"end_us":17000000},"effects":[],"fill_mode":"FIT","source_authorization_version":3}
```

#### 候选转场、效果与样式

| 对象 | 候选字段和验证 |
| --- | --- |
| 相邻转场 | `id`、左右 `stable_clip_id`、输出重叠区间、`duration_us`、`kind`、`definition_version` 和类型化 `params`。一条相邻边为权威来源，旧草案中的 `transition_in/out` 可作为读取投影。硬切重叠为 0。非零转场重叠须等于两片段实际交集，且两侧各有足够的授权源帧和可用时长 |
| 滤镜、调色和基础画面效果 | 用 `kind/definition_version/params` 表达，附着于片段或轨道并保留显式求值顺序。参数通过白名单、范围和色彩配置校验。服务端自行生成执行参数，客户端及模型输入不接受任意滤镜表达式 |
| 音频处理 | 拟用显式 `gain_millibels`、静音状态和片段内淡入/淡出时长。淡入、淡出之和须落在可听区间内，混音 profile 规定通道布局、增益叠加与削波处理。旧草案的线性 `volume_millis` 若需兼容，应显式转换单位，禁止直接复制到毫贝字段 |
| 字幕和文字样式 | 使用独立输出区间、文本、语言、版本化样式及字体资源引用。字幕 cue 与画面文字分别表达，源转写仅作为证据。执行前验证字体可用性、授权及渲染 profile 所支持的排布和样式 |

效果字段为 Phase 06/10 的规划与编辑候选，具体支持范围及执行顺序在 Phase 11 按已评审的导出能力冻结。

### 4.17 `TimelineLock`

字段：`id`、`scope_type(CLIP/TRACK/EVENT/TIMELINE)`、`scope_id`、`properties[]`、`created_by`、`created_at`。

`properties` 允许 `ASSET_SOURCE/SOURCE_RANGE/CONTENT/ORDER/OUTPUT_POSITION/SUBTITLE/AUDIO/TRANSITION`。文字、效果和样式的变化纳入可见内容比较。用户锁定优先级低于素材授权，具体比较规则由 Phase 10 验证。

```json
{"id":"019b...lk01","scope_type":"CLIP","scope_id":"019b...c02","properties":["ASSET_SOURCE","SOURCE_RANGE","OUTPUT_POSITION"]}
```

### 4.18 `EditOperation`

字段：`id/project_id/timeline_id/base_version_id`、`operation_type`、`raw_request?`、`structured_request`、`target_clip_ids[]`、`requested_locks[] changes[]`、`idempotency_key`、`status`、`result_version_id?`、`impact{level,model_scope,affected[],unchanged[],propagated[],inserted[],deleted[],replaced[]}`、`conflicts[]`。

`impact.level` 区分候选闭包、实际 diff、启发式范围和模型范围内最优。只有优化证明时才使用 `MODEL_OPTIMAL`。依赖检查考虑相邻转场、可见叠层、字幕及实际混音区间。撤销和恢复生成新头版本，记录操作与被恢复版本，以当前头版本作并发检查，并重新验证当前授权。错误码包括 `VERSION_CONFLICT`、`LOCK_VIOLATION`、`AUTH_REVOKED`、`CONSTRAINT_INFEASIBLE`、`EDIT_INTENT_NOT_SATISFIED` 和 `TARGET_NOT_FOUND`。

```json
{"id":"019b...op01","base_version_id":"019b...tv01","operation_type":"REPLACE","raw_request":"换成朋友拍摄的正面镜头","status":"APPLIED","result_version_id":"019b...tv02","impact":{"affected":["019b...c02"],"unchanged":["019b...c03"]}}
```

### 4.19 `RenderJob`

字段：`id/project_id/timeline_version_id`、`status`、`profile{width,height,fps,aspect_ratio}`、`encoding{video,audio}`、`manifest_hash`、`progress_basis_points?`、`error?`、`export_file?`、`created_at`。

状态：`QUEUED/LEASED/RUNNING/RETRY_WAIT/SUCCEEDED/FAILED/CANCEL_REQUESTED/CANCELLED`。进度未知为 null。

Phase 11 的导出清单拟固定时间线版本和文档哈希、所用素材与资源摘要、效果定义/参数版本、字体与样式、预览/执行能力版本、输出 profile 及渲染器与工具链版本。相关依赖和非默认参数参与缓存身份。当前授权须在读取、执行、发布与缓存复用时重新验证。复现检查覆盖输入身份、轨道和时间语义以及输出验证，逐字节一致性需在相同运行条件下单独证明。

```json
{"id":"019b...r01","timeline_version_id":"019b...tv02","status":"RUNNING","profile":{"width":1080,"height":1920,"fps":{"num":30,"den":1},"aspect_ratio":"9:16"},"encoding":{"video":"h264","audio":"aac"},"progress_basis_points":4200}
```

### 4.20 Phase 07 自动剪辑与执行契约

已实现的 Phase 07 契约独立于未来完整 `RenderJob` 产品契约：

- `AUTO_EDIT`：最多 10 个素材 ID、创作提示词和可选音乐 ID；
- `coframe.auto-edit-status/v1`：父运行、阶段、进度、分析/对齐/事件图/
  StoryOpt/Render task 与 run 身份、错误、阶段耗时；
- `STORY_RENDER`：已发布 StoryOpt run 身份；
- `coframe.story-render-plan/v1`：从验证后 `StoryTimeline/v1` 构建的
  执行计划；
- `coframe.story-render-status/v1`：计划、输出摘要、完整验证和耗时。

`StoryRenderClip` 绑定 asset/source SHA-256、视频/音频流、源区间、输出微秒、
输出帧号、原声音量、固定滤镜预设、淡入淡出和授权引用。无变速时源时长必须
等于输出时长。`StoryRenderTransition` 只允许 `HARD_CUT/DISSOLVE/FADE`，
硬切重叠为零，非零转场必须有正帧重叠和固定 FFmpeg 过滤器名称。

`StoryRenderAudioTrack` 区分 `ORIGINAL/MUSIC`。音乐必须有真实 asset/source
SHA-256、流、源范围、输出范围、授权引用、音量、fade 和可选 ducking。
`StoryRenderSubtitle` 只接受真实授权 ASR 文本、输出时间/帧、待确认状态和固定
`CLEAN_LOWER_CENTER` 样式。

`StoryRenderPlan.plan_id` 是排除自身后规范化 JSON 的 SHA-256。计划保存
`timeline_sha256`、媒体 scope、输出 Profile、总帧/时长、量化误差、支持与不支持
效果。执行器只接受 `unsupported_effects=[]` 的计划；SQUARE 与未实现效果不得
静默降级。

`AUTO_EDIT` 子任务状态复用 `media_tasks`。父运行在 Child 未完成时进入
`RETRY_WAIT/AUTO_EDIT_WAITING`，不消耗重试预算。取消和最终读取都重新验证
当前素材、音乐、ASR、StoryOpt 和 RenderPlan 依赖。

### 4.20 `ExperimentRun`

字段：`id/name`、`algorithm{name,version}`、`dataset_version`、`configuration_hash`、`code_revision`、`environment`、`random_seed`、`split`、`status`、`metrics[]{name,value,sample_count,aggregation}`、`artifacts[]`。

只能由真实执行流水线写入。`target`/计划指标不是 `metrics`；模拟数据必须带 `data_kind=SIMULATED`。

```json
{"id":"019b...x01","name":"coalign-audio-baseline-e1","algorithm":{"name":"coalign","version":"audio-baseline-v1"},"dataset_version":"pilot-v1","random_seed":20261130,"status":"COMPLETED","metrics":[{"name":"offset_mae_ms","value":183.2,"sample_count":12,"aggregation":"mean"}]}
```

### 4.21 `MediaProbeResult`（Phase 02.1 已实现）

Schema：`coframe.media-probe/v1`。

文件级字段：SHA-256、大小、MP4/MOV、品牌、duration/start time 微秒、流数量、探测时间和版本。

视频流字段：stream index、attached picture、codec/profile、编码/显示尺寸、SAR/DAR、rotation/Display Matrix、pixel format/bit depth、平均/名义帧率、time_base、起始 PTS/时间、duration、帧数、首末 packet 原始 PTS/DTS tick 及其微秒值、色彩/HDR 和 cadence 摘要。

音频流字段：stream index、codec、采样率、声道、channel layout、time_base、起始 PTS/时间和时长。

规则：

- 缺失值使用 `null` 或明确 `UNKNOWN`；
- MP4/MOV 由品牌而不是扩展名决定；
- 普通视频选择第一个非 attached-pic 流；
- 无音轨合法；
- cadence 使用实际 frame PTS；
- HDR 由 transfer/primaries 及色彩信息判断；
- 超过 frame sample 上限时 cadence 为 `UNKNOWN`。

### 4.22 `MediaAssetSummary` / `MediaAssetDetail`（Phase 02.1 已实现）

Schema：`coframe.media-api/v1`。

列表只返回素材 ID、VIDEO、来源类别、READY/QUARANTINED、验证状态、SHA-256、大小、容器和创建时间。详情额外返回完整的 `MediaProbeResult` 与 `MediaValidationResult`。不返回存储 Key、服务器绝对路径、私人原始标签或下载地址。

### 4.23 媒体时间转换（Phase 02.1 已实现）

- 原始 tick 与 time_base 均为整数；
- 转换到微秒时使用 half-away-from-zero 一次舍入；
- 非法分母、非有限值、int64 溢出明确失败；
- 负 DTS 合法保留；
- 不使用 `frame_index / fps` 作为 VFR 时间来源。

## 5. Schema 兼容与验证

Phase 02.4 的 `coframe.media-task/v1` 按任务类型验证输入。导入仅接收本机授权 manifest 条目及预期 SHA-256，派生和成片使用已有媒体契约，验证接收持久化对象 ID。任务与事件的进度可为空，失败或取消结果为空，成功结果由原有媒体接口查阅。见 [任务运行手册](development/media-task-guide.md)。

| 变化 | 版本策略 | 要求 |
| --- | --- | --- |
| 新增可选字段 | 次版本 | 旧消费者忽略或保存，新消费者有默认 |
| 新增枚举值 | 次版本 | 消费者必须支持 `UNKNOWN` 或用严格策略报错 |
| 删除/重命名字段 | 主版本 | 新端点/新文件或双写迁移 |
| 改变单位或区间语义 | 主版本 | 禁止偷偷改变，必须有迁移脚本 |
| 回收复用 ID | 禁止 | 复用会导致历史/权限关联错误 |

Phase 01 必须为契约定义 Pydantic 和 Kotlin 对应类型，并实现共享 fixture：

1. 合法 round-trip；
2. 缺必填字段拒绝；
3. 未知枚举拒绝；
4. 跨项目引用拒绝；
5. 左闭右开边界；
6. UUIDv7/RFC 3339 解析；
7. 超大对象与深层 JSON 限制；
8. 敏感字段日志脱敏。

## Phase 02.2

`DerivativeProfile` 使用 `coframe.derivative-profile/v1`，字段包括 `kind`、长边上限、质量、线程、可选相对微秒时刻和最大像素数。代理不得携带单帧时刻；JPEG 质量限制为 1—31。Profile 是缓存身份的一部分。

`DerivativeRecord` 使用 `coframe.derivative/v1`，包含派生 ID、原始素材 ID、类型、摘要、大小、Profile 和完整验证结果。契约强制 `kind`、Profile 类型和结果类型一致；缩略图指定请求时刻时，Profile 时刻必须等于 Result 请求时刻。

`ThumbnailResult` 保存相对请求/实际时刻、有符号误差、选中 PTS、首帧 PTS、原始有理数时间基、输出宽高、色彩状态、文件完整性及耗时。

`ProxyResult` 保存输出编码、像素格式、标准化后的零旋转、实际音轨、解码耗时，以及 `relative-display/v1` 映射：

- 两端首显示 PTS 和有理数时间基；
- 输入/输出时长、时长差和帧数；
- 首帧、中间帧、末帧相对时间误差与最大误差；
- 有音轨时的相对起止偏差；
- `VFR_PASSTHROUGH` 输出时间策略。

完整定义见 `contracts/src/coframe_contracts/derivative.py`，决策和容差见 [ADR-009](adr/009-derivative-time-and-colour.md)，操作指南见[缩略图](development/media-thumbnail-guide.md)和[代理视频](development/media-proxy-guide.md)。

## Phase 02.3

剪辑计划使用 `coframe.edit-plan/v1`，由 `EditPlan`、`ClipSpecification`、`SourceTimeRange` 和 `OutputProfile` 组成。计划级字段包含安全域、不可变 `plan_id/plan_version`、有序片段、输出、音频策略、整数微秒总时长和当前源授权引用。片段引用逻辑素材 ID 与精确流号，不包含服务器路径、扩展名或任意 FFmpeg 参数。

验证结果使用 `coframe.edit-plan-validation/v1`，同时返回错误码、可读原因、警告、计划哈希、源/片段数量、计划时长和容量估算。渲染结果为 `coframe.render/v1`，包含输出 Profile、成功缓存键、H.264/AAC 文件摘要、完整验证、实际耗时和逐片段 `ClipRenderMapping`。映射记录请求/实际源边界、PTS、时基、全局输出帧区间、音频方式、画面变换和限制。

完整定义见 `contracts/src/coframe_contracts/edit.py`，示例见[剪辑计划契约](development/edit-plan-contract.md)，渲染策略见 [ADR-010](adr/010-phase-023-single-pass-render.md)。
