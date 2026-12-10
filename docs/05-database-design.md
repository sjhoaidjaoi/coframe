# MySQL 数据库设计 V1.1

## 1. 设计状态

- Phase 00 仅完成逻辑设计，不创建数据库、业务表或 Alembic 迁移。
- 正式服务端唯一主数据库为 MySQL 8.x。Phase 01 已在真实 MySQL 8.0.46 上验证；MySQL 8.4 LTS 仍是升级/部署候选。
- Android 的 Room/SQLite 只保存本地缓存与离线草稿，不能替代服务端数据库。
- 媒体大文件保存在存储对象中；MySQL 保存 `storage_objects.object_key`、哈希、大小和生命周期。

## 2. 全局约定

| 项 | 规则 |
| --- | --- |
| 字符集 | `utf8mb4`，排序规则候选 `utf8mb4_0900_ai_ci`；哈希/令牌列使用 `ascii_bin` |
| ID | UUIDv7 的 128 位值，MySQL `BINARY(16)`；API 使用规范 UUID 字符串。Python 3.12 候选由 `uuid6==2025.0.1` 的 `uuid7()` 生成，Phase 01 验证后锁定；不依赖 Python 3.14 才提供的标准库接口 |
| 所有者时间 | 所有业务时间使用 UTC `DATETIME(6)`；禁止存本地时区字符串 |
| 时间线时间 | `BIGINT` 微秒，区间左闭右开；源媒体同时保留 `BIGINT ticks` 与 `time_base_num/den` |
| 乐观锁 | 可变聚合保存 `row_version BIGINT UNSIGNED NOT NULL DEFAULT 0` |
| 主外键 | `id BINARY(16)` 主键；引用使用外键与项目复合约束 |
| 删除 | 原始媒体、事件图和时间线版本不做物理覆盖；用户删除走状态与保留政策 |
| JSON | 只用于版本快照、可变参数和证据扩展；核心可查询关系必须规范化 |
| 金额/比例 | 金额不适用；比例使用定点或整数分子/分母，概率另保存校准方法 |
| 状态 | `VARCHAR` + `CHECK`，应用枚举和数据库约束双重校验 |

除特别说明外，领域表包含 `created_at DATETIME(6) NOT NULL`、`updated_at DATETIME(6) NOT NULL`。项目资源表还包含不可变 `project_id BINARY(16) NOT NULL`，即使可通过父表推导，也用于索引和项目隔离约束。

## Phase 02.3 剪辑与渲染实体

Alembic `0004_phase023` 新增：

- `edit_plans`：scope、`plan_id + plan_version` 唯一、schema、规范化计划 SHA-256、文档摘要、总时长、输出 Profile 和完整计划 JSON。
- `render_runs`：计划引用、状态、成功缓存键、输出摘要/大小/对象 Key、色彩假设、验证结果、逐片段映射摘要和实际耗时。
- `render_clip_mappings`：渲染、顺序、稳定 clip ID、原件/哈希、请求和实际源边界、计划输出位置、实际帧区间、音频模式与完整映射 JSON。

计划是不可变版本。失败渲染使用独立执行记录并释放成功缓存键，允许同一计划重试而不覆盖历史。媒体字节仍只保存在 `exports/` 文件对象中。迁移不修改既有媒体、派生、用户或 Worker 数据；降级在存在 Phase 02.3 历史时拒绝。

## 3. 物理表与逻辑实体决策

候选实体大多保留为物理表，但进行以下合并/增加：

- 增加 `storage_objects`，统一管理原始、代理、缩略图、特征和成片对象。
- `media_metadata` 与 `assets` 分表：Asset 是权限/身份，Metadata 是可替换/可重分析的观测。
- `timeline_versions.document_json` 保存 canonical 不可变快照；`timeline_tracks/clips` 是当前版本的可查询投影。
- `event_nodes` 与 `event_edges` 保存快照节点/边，`event_graph_versions` 总控版本。
- 不引入图数据库；MySQL 保存图结构，算法层构建内存图。若未来图规模证明 MySQL 查询不足，再评估专用存储。
- 评测数据可有独立 `evaluation` schema/实例和存储配置，但正式业务主库仍为 MySQL。

## 4. ER 图

```mermaid
erDiagram
    USERS ||--o{ USER_PROFILES : has
    USERS ||--o{ DEVICES : owns
    USERS ||--o{ PROJECTS : creates
    PROJECTS ||--o{ PROJECT_MEMBERS : includes
    USERS ||--o{ PROJECT_MEMBERS : joins
    PROJECTS ||--o{ PROJECT_INVITATIONS : invites
    PROJECTS ||--o{ ASSETS : contains
    USERS ||--o{ ASSETS : uploads
    STORAGE_OBJECTS ||--o{ ASSETS : original
    ASSETS ||--o{ ASSET_PERMISSIONS : grants
    ASSETS ||--o{ ASSET_DERIVATIVES : derives
    ASSETS ||--o{ UPLOAD_SESSIONS : uploads
    UPLOAD_SESSIONS ||--o{ UPLOAD_PARTS : has
    ASSETS ||--|| MEDIA_METADATA : describes
    PROJECTS ||--o{ MEDIA_JOBS : queues
    ASSETS ||--o{ SHOTS : splits
    SHOTS ||--o{ KEYFRAMES : samples
    SHOTS ||--o{ SHOT_FEATURES : features
    ASSETS ||--o{ TRANSCRIPTS : transcribes
    PROJECTS ||--o{ ALIGNMENT_RUNS : aligns
    ALIGNMENT_RUNS ||--o{ ALIGNMENT_MATCHES : produces
    ALIGNMENT_MATCHES ||--o{ ALIGNMENT_EVIDENCE : supports
    ALIGNMENT_RUNS ||--o{ TIME_TRANSFORMS : estimates
    PROJECTS ||--o{ EVENT_GRAPH_VERSIONS : versions
    EVENT_GRAPH_VERSIONS ||--o{ EVENTS : contains
    EVENT_GRAPH_VERSIONS ||--o{ EVENT_NODES : contains
    EVENT_GRAPH_VERSIONS ||--o{ EVENT_EDGES : contains
    EVENT_GRAPH_VERSIONS ||--o{ EVENT_RELATION_ASSESSMENTS : assesses
    EVENT_EDGES ||--o{ EVENT_EVIDENCE : supports
    PROJECTS ||--o{ CREATION_INTENTS : declares
    CREATION_INTENTS ||--o{ CREATION_CONSTRAINTS : contains
    PROJECTS ||--o{ TIMELINES : owns
    TIMELINES ||--o{ TIMELINE_VERSIONS : snapshots
    TIMELINES ||--o{ TIMELINE_TRACKS : has
    TIMELINE_TRACKS ||--o{ TIMELINE_CLIPS : has
    TIMELINES ||--o{ EDIT_OPERATIONS : logs
    TIMELINE_VERSIONS ||--o{ RENDER_JOBS : renders
    RENDER_JOBS ||--o{ EXPORT_FILES : produces
```

## 5. 用户及协同领域

### `users`

| 字段 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | `BINARY(16)` | PK |
| `email_normalized` | `VARCHAR(320)` | UNIQUE，服务端规范化；不用于日志 |
| `password_hash` | `VARCHAR(255)` | NOT NULL，慢哈希参数由版本前缀保存 |
| `status` | `VARCHAR(24)` | `ACTIVE/PENDING/LOCKED/DELETING/DELETED` |
| `last_login_at` | `DATETIME(6)` | NULL |
| `row_version` | `BIGINT UNSIGNED` | 乐观锁 |

索引：`UNIQUE(email_normalized)`、`INDEX(status, created_at)`。删除采用软删除和延迟清除；法律/审计要求单独评估。

### `user_profiles`

`user_id BINARY(16) PK/FK`、`display_name VARCHAR(100)`、`bio VARCHAR(500) NULL`、`avatar_object_id BINARY(16) NULL`、`locale VARCHAR(16)`、`created_at`、`updated_at`。个人资料可见范围由 API 限制，不得把联系人式隐私默认公开。

### `devices`

`id`、`user_id`、`display_name`、`platform VARCHAR(32)`、`app_version VARCHAR(32)`、`last_seen_at`、`status(SESSIONABLE/REVOKED)`、`created_at`。索引 `(user_id,last_seen_at)`。设备标识不依赖不可信硬件指纹。

### `projects`

| 字段 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | `BINARY(16)` | PK |
| `owner_user_id` | `BINARY(16)` | FK users，NOT NULL |
| `title` | `VARCHAR(160)` | NOT NULL |
| `description` | `TEXT` | NULL |
| `activity_start_ref_us` | `BIGINT` | 可选近似事件参考，不是精确设备时间 |
| `display_timezone` | `VARCHAR(64)` | IANA 名称；仅显示用 |
| `cover_object_id` | `BINARY(16)` | NULL |
| `status` | `VARCHAR(24)` | `ACTIVE/ARCHIVED/DELETING/DELETED` |
| `retention_policy` | `VARCHAR(32)` | 项目保留策略 |
| `row_version` | `BIGINT UNSIGNED` | 并发修改 |

索引：`(owner_user_id,status,updated_at)`、`(status,updated_at)`。

### `project_members`

PK `(project_id,user_id)`；`role VARCHAR(20)` 为 `OWNER/EDITOR/CONTRIBUTOR/VIEWER`；`status VARCHAR(20)` 为 `INVITED/ACTIVE/SUSPENDED/REMOVED`；`rights_version BIGINT`、`joined_at`、`removed_at`、`created_at`、`updated_at`。项目必须至少一个 ACTIVE OWNER，由应用服务事务验证。

### `project_invitations`

`id`、`project_id`、`inviter_user_id`、`token_hash BINARY(32)`、`role`、`scope_json JSON`、`status(ACTIVE/ACCEPTED/EXPIRED/REVOKED)`、`expires_at`、`accepted_by`、`accepted_at`。唯一 `token_hash`，索引 `(project_id,status,expires_at)`。明文邀请令牌只返回一次。

## 6. 素材、上传与权限领域

### `storage_objects`

| 字段 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | `BINARY(16)` | PK |
| `project_id` | `BINARY(16)` | 项目对象必填；全局头像可为 NULL |
| `provider` | `VARCHAR(24)` | `LOCAL/S3` |
| `bucket_or_root` | `VARCHAR(120)` | 逻辑根，不向客户端暴露 |
| `object_key` | `VARCHAR(500)` | UNIQUE(provider,bucket,key)，服务端生成 |
| `size_bytes` | `BIGINT UNSIGNED` | NOT NULL |
| `sha256` | `BINARY(32)` | NOT NULL |
| `content_type` | `VARCHAR(120)` | 探测/复核值 |
| `kind` | `VARCHAR(32)` | `ORIGINAL/PROXY/THUMBNAIL/FEATURE/TRANSCRIPT/EXPORT` |
| `state` | `VARCHAR(20)` | `STAGED/COMMITTED/TAINTED/DELETING/DELETED` |
| `created_at`、`committed_at`、`deleted_at` | `DATETIME(6)` | 生命周期 |

索引：`(project_id,kind,state)`、`(sha256)`、`UNIQUE(provider,bucket_or_root,object_key)`。路径不得含原始文件名、用户输入或 `..`。

### `assets`

核心字段：`id`、`project_id`、`owner_user_id`、`source_device_id`、`original_object_id`、`kind(PHOTO/VIDEO/AUDIO)`、`status(UPLOADING/VALIDATING/READY/QUARANTINED/AUTH_REVOKED/DELETING/DELETED)`、`sha256 BINARY(32)`、`original_filename VARCHAR(255)`、`declared_mime VARCHAR(120)`、`detected_format VARCHAR(64)`、`duplicate_of_asset_id`、`capture_time_raw_us BIGINT NULL`、`capture_timestamp_source VARCHAR(32)`、`capture_timezone_offset_min SMALLINT NULL`、`authorization_version BIGINT`、`created_at`、`updated_at`、`deleted_at`、`row_version`。

索引：`(project_id,sha256)`、`(project_id,owner_user_id,status)`、`(project_id,status,created_at)`。同项目 SHA-256 重复不阻止元数据登记，但默认复用原始对象并明确 duplicate 关系。

### `asset_permissions`

`id`、`project_id`、`asset_id`、`member_user_id BINARY(16) NULL`（NULL 表示项目范围）、`scope VARCHAR(32)`、`status VARCHAR(20)`、`version_no BIGINT`、`granted_by`、`granted_at`、`revoked_by`、`revoked_at`、`policy_note`。唯一 `(asset_id,member_user_id,version_no)`；`(asset_id,status)` 索引。授权是追加版本，不以 UPDATE 擦除旧证据。

### `upload_sessions` / `upload_parts`

会话：`id`、`project_id`、`owner_user_id`、`asset_id`、`expected_size_bytes`、`declared_sha256`、`part_size_bytes`、`status(UPLOADING/COMPLETING/COMPLETED/FAILED/EXPIRED/CANCELLED)`、`expires_at`、`completed_at`、`idempotency_key VARCHAR(80)`、时间戳。唯一 `(project_id,idempotency_key)`。

分片：PK `(session_id,part_no)`；`size_bytes`、`sha256`、`storage_key`、`state`、`received_at`。组装后重新计算完整哈希。

### `asset_derivatives`

`id`、`project_id`、`asset_id`、`kind`、`storage_object_id`、`producer_name`、`producer_version`、`parameters_hash BINARY(32)`、`status(READY/TAINTED/REVOKED/FAILED)`、`source_authorization_version`、时间戳。唯一 `(asset_id,kind,producer_version,parameters_hash)`；授权撤回后下游查询必须排除不可用派生。

### `media_metadata`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `asset_id` | `BINARY(16)` | PK/FK，一对一 |
| `duration_us` | `BIGINT` | NULL 表示探测失败/未知 |
| `format_names` | `JSON` | 容器格式 |
| `video_codec` | `VARCHAR(64)` | NULL 表示无视频 |
| `width/height` | `INT` | 探测值 |
| `rotation_deg` | `SMALLINT` | 0/90/180/270 候选 |
| `avg_frame_rate_num/den` | `INT` | 有理数，不使用浮点字符串 |
| `pixel_format/color_space/color_transfer` | `VARCHAR(64)` | HDR/SDR 判断输入 |
| `audio_codec` | `VARCHAR(64)` | NULL 表示无音轨 |
| `audio_sample_rate` | `INT` | Hz |
| `audio_channels` | `SMALLINT` | 声道数 |
| `time_base_num/den` | `INT` | 主要视频流时间基 |
| `probe_json_object_id` | `BINARY(16)` | 原始 FFprobe 摘要的存储引用 |
| `probe_version` | `VARCHAR(32)` | FFprobe 版本 |

## 7. 媒体任务与特征领域

Phase 02.4 的物理队列见 [ADR-011](adr/011-phase-024-mysql-task-queue.md)。`media_tasks` 绑定本地 media scope，保存版本化输入、幂等键、优先级、状态、时间、尝试代数、租约和结果 ID。`media_task_events` 以任务 ID 和递增事件号为主键，记录尝试、阶段、进度及错误。`media_task_dependencies` 保存不可变的同域前置边。迁移 `0005_phase024` 只新增实体。后续系统设计中的 `media_jobs` 是项目级模型方案。

### `media_jobs`

| 字段 | 类型 | 约束/说明 |
| --- | --- | --- |
| `id` | `BINARY(16)` | PK |
| `project_id` | `BINARY(16)` | NOT NULL |
| `job_type` | `VARCHAR(32)` | `PROBE/PROXY/THUMBNAIL/SHOTS/FEATURES/ALIGN/EVENT/STORY/EDIT/RENDER` |
| `status` | `VARCHAR(24)` | `QUEUED/LEASED/RUNNING/RETRY_WAIT/SUCCEEDED/FAILED/CANCEL_REQUESTED/CANCELLED` |
| `priority` | `SMALLINT` | 越大越优先 |
| `idempotency_key` | `VARCHAR(128)` | UNIQUE(project_id,idempotency_key) |
| `input_hash` | `BINARY(32)` | 输入冻结快照哈希 |
| `payload_json` | `JSON` | 应用层 schema 校验，不含 secrets |
| `attempt_count` | `INT` | 默认 0 |
| `max_attempts` | `INT` | 默认值按任务类型 |
| `next_attempt_at` | `DATETIME(6)` | 重试调度 |
| `worker_id` | `VARCHAR(120)` | NULL |
| `lease_token` | `BINARY(16)` | NULL，领取时随机生成 |
| `lease_expires_at` | `DATETIME(6)` | NULL |
| `heartbeat_at` | `DATETIME(6)` | NULL |
| `progress_basis_points` | `SMALLINT` | 0—10000；未知可为 NULL |
| `result_object_id` | `BINARY(16)` | NULL |
| `error_code/error_summary` | `VARCHAR(80)/VARCHAR(1000)` | 脱敏 |
| 时间戳 | `DATETIME(6)` | created/started/finished |

领取索引：`(status,priority DESC,next_attempt_at,created_at,id)`；`(project_id,status,created_at)`；`(lease_expires_at)`。

### `shots`

`id`、`project_id`、`asset_id`、`ordinal INT`、`start_ticks BIGINT`、`end_ticks BIGINT`、`time_base_num/den INT`、`detector_name/version VARCHAR(64)`、`confidence_raw DECIMAL(8,6) NULL`、`status(ACTIVE/SUPERSEDED/INVALID)`、时间戳。唯一 `(asset_id,ordinal,detector_version)`；约束 `end_ticks > start_ticks`；索引 `(project_id,asset_id,ordinal)`。

### `keyframes`

`id`、`project_id`、`shot_id`、`timestamp_ticks`、`time_base_num/den`、`storage_object_id`、`quality_score_raw`、`created_at`。索引 `(shot_id,timestamp_ticks)`。

### `shot_features`

`id`、`project_id`、`shot_id`、`feature_type`、`extractor_name`、`extractor_version`、`model_id`、`vector_object_id`、`scalar_json JSON`、`feature_hash BINARY(32)`、`created_at`。唯一 `(shot_id,feature_type,extractor_version,feature_hash)`。未经校准的 `score_raw` 不得写入 `confidence`。

### `transcripts`

`id`、`project_id`、`asset_id`、`shot_id NULL`、`language VARCHAR(16)`、`text_content MEDIUMTEXT`、`segments_object_id`、`model_name/version`、`status`、`created_at`。内容访问必须经过透明度和授权策略；日志不记录全文。

## 8. 对齐领域

### `alignment_runs`

`id`、`project_id`、`status(PENDING/RUNNING/SUCCEEDED/PARTIAL/FAILED/CANCELLED)`、`algorithm_version`、`parameters_json`、`input_manifest_hash BINARY(32)`、`created_by`、起止时间、`summary_json`。索引 `(project_id,created_at)`。

### `alignment_matches`

`id`、`run_id`、`project_id`、`asset_a_id`、`asset_b_id`、`status(EXACT_SYNC/EVENT_ONLY/UNKNOWN)`、`score_raw`、`confidence_calibrated NULL`、`calibration_id NULL`、`offset_observation_us BIGINT NULL`、`uncertainty_us NULL`、`evidence_count`、`rejection_reason_code NULL`、时间戳。唯一有序对 `(run_id,asset_a_id,asset_b_id)`，查询时应保证 `asset_a_id < asset_b_id` 的 canonical binary order 或显式有序规则。`offset_observation_us` 的方向固定为 `D_ab=τ_a-τ_b`；底层指纹若返回 `τ_b-τ_a` 必须先取负。

### `alignment_evidence`

`id`、`run_id`、`match_id`、`evidence_type(AUDIO_HASH/METADATA/VISUAL/SPEECH/USER)`、`score_raw`、`weight`、`support_count`、`raw_object_id`、`parameters_hash`、`created_at`。索引 `(match_id,evidence_type)`。

### `time_transforms`

`id`、`run_id`、`project_id`、`asset_id`、`component_id BINARY(16)`（连通分量）、`model_type(TRANSLATION/AFFINE/USER_FIXED)`、`gauge_reference_asset_id`、`a_num BIGINT`、`a_den BIGINT`、`b_us BIGINT`、`valid_start_ticks`、`valid_end_ticks`、`time_base_num/den`、`uncertainty_us`、`status(ESTIMATED/USER_CONFIRMED)`、算法版本。约束 `a_den>0`、有效区间左闭右开。目标映射为 `T_ref_us = a*t + b_us`。

## 9. 事件图领域

### Phase 05 实际迁移 `0009_phase050`

实际实现新增 `event_graph_runs`、`event_graph_inputs`、
`event_graph_input_dependencies`、`event_graph_events`、`event_graph_nodes`、
`event_graph_edges`、`event_graph_assessments` 和
`event_graph_edge_evidence`。运行表保存不可变 canonical JSON、输入摘要、
配置摘要和授权快照；规范化表提供事件、节点、关系、assessment 与证据查询。

所有输入依赖绑定实际消费的 `analysis_feature_versions` 和
`analysis_grants`。授权撤回在同事务内将受影响的 AlignmentRun 和
EventGraphRun 标为 `WITHDRAWN`，读取仓库再次验证当前授权、特征发布状态和
对齐依赖。未比较关系不创建 assessment；已比较但不能决定的关系显式保存为
`UNKNOWN`。

### `event_graph_versions`

`id`、`project_id`、`version_no BIGINT`、`alignment_run_id`、`status(BUILDING/PUBLISHED/SUPERSEDED/FAILED)`、`algorithm_version`、`parameters_json`、`input_hash`、`created_by`、`published_at`。唯一 `(project_id,version_no)`，索引 `(project_id,status,published_at)`。

### `events`

`id`、`project_id`、`graph_version_id`、`title VARCHAR(200)`、`summary TEXT NULL`、`granularity(MACRO/MESO/MICRO)`、`core_start_ref_us/core_end_ref_us BIGINT NULL`、`context_start_ref_us/context_end_ref_us BIGINT NULL`、`time_status(EXACT/APPROXIMATE/UNKNOWN)`、`importance_raw`、`user_confirmed BOOLEAN`、`created_at`。索引 `(graph_version_id,core_start_ref_us)`；核心与上下文区间均左闭右开；`time_status=EXACT` 必须有可用 exact 证据。多个不重叠镜头可以属于同一事件。

### `event_nodes`

`id`、`project_id`、`graph_version_id`、`node_type(EVENT/SHOT/ASSET/DEVICE/CONTRIBUTOR/SCENE/SUBJECT)`、`target_id BINARY(16) NULL`、`event_id BINARY(16) NULL`、`label VARCHAR(200) NULL`、`confidence_calibrated NULL`、`attributes_json`、`created_at`。唯一 `(graph_version_id,node_type,target_id,event_id)` 需根据空值语义使用函数/应用约束；禁止重复节点。

### `event_edges`

`id`、`project_id`、`graph_version_id`、`source_node_id`、`target_node_id`、`relation_type`、`score_raw`、`confidence_calibrated NULL`、`user_confirmed BOOLEAN`、`created_at`。`relation_type` 限于 `SAME_EVENT/BEFORE/AFTER/OVERLAP/SIMULTANEOUS/DIFFERENT_EVENT/ALTERNATIVE_VIEW/DUPLICATE/PART_OF/BELONGS_TO/CAPTURED_BY/DERIVED_FROM`。索引 `(graph_version_id,source_node_id,relation_type)`、`(graph_version_id,target_node_id,relation_type)`；应用层禁止自环，除明确的允许类型外禁止反向矛盾边。

`OVERLAP` 与 `SIMULTANEOUS` 是时间关系，不蕴含 `SAME_EVENT`；`SAME_EVENT` 可以连接两个完全不重叠的事件阶段。`DIFFERENT_EVENT` 必须有显式负证据或硬约束。`UNKNOWN` 不写为确定边。

### `event_evidence`

`id`、`project_id`、`graph_version_id`、`edge_id`、`evidence_type`、`score_raw`、`weight`、`source_ref`、`object_id NULL`、`algorithm_version`、`created_at`。索引 `(edge_id,evidence_type)`。

### `event_relation_assessments`

`id`、`project_id`、`graph_version_id`、`source_target_type/source_target_id`、`target_target_type/target_target_id`、`granularity`、`status(SAME_EVENT/DIFFERENT_EVENT/UNKNOWN)`、`score_raw`、`confidence_calibrated NULL`、`reason_codes_json`、`evidence_refs_json`、`user_confirmation`、`created_at`。唯一 `(graph_version_id,source_target_type,source_target_id,target_target_type,target_target_id,granularity)`；索引 `(graph_version_id,status)`。

未比较素材对没有 assessment 行，状态按 `UNKNOWN` 处理；已比较但不足以确定时显式写 `UNKNOWN`。候选边缺失不得查询为 `DIFFERENT_EVENT`。must-link/cannot-link 冲突在提交前检查并由应用返回 `CONSTRAINT_CONFLICT`。

## 10. 创作、时间线与编辑领域

### `creation_intents`

`id`、`project_id`、`created_by`、`raw_text TEXT`、`schema_version VARCHAR(16)`、`parse_status(PENDING/READY/NEEDS_CLARIFICATION/CONFLICT/FAILED)`、`parser_adapter/version`、`input_hash`、`created_at`、`updated_at`、`row_version`。

### `creation_constraints`

`id`、`project_id`、`intent_id`、`constraint_code`、`hard BOOLEAN`、`kind VARCHAR(24)`、`target_type`、`target_id BINARY(16) NULL`、`operator VARCHAR(24)`、`value_json JSON`、`priority INT`、`source_span`、`created_at`。索引 `(intent_id,hard,priority)`。硬约束的 schema 与验证器版本要记录。

### `timelines`

`id`、`project_id`、`title`、`current_version_id BINARY(16) NULL`、`status(DRAFT/READY/RENDERING/ARCHIVED/DELETED)`、`created_by`、`created_at`、`updated_at`、`row_version`。索引 `(project_id,status,updated_at)`。

### `timeline_versions`

`id`、`project_id`、`timeline_id`、`version_no BIGINT`、`parent_version_id`、`creation_intent_id`、`graph_version_id`、`document_json JSON`、`schema_version`、`document_hash BINARY(32)`、`validation_summary_json`、`created_by`、`created_reason`、`created_at`。唯一键为 `(timeline_id,version_no)`。撤销或恢复可创建与旧版本内容相同的新版本，`(timeline_id,document_hash)` 用作非唯一查找索引。版本内容不可更新。

转场、效果、音频处理和字幕样式优先保存在版本化 canonical 快照及其资源引用中。轨道与片段投影按已有查询需要逐步补充。本节是后续阶段草案。 [时间线数据契约](06-data-contracts.md#414-edittimeline)

### `timeline_tracks`

`id`、`project_id`、`timeline_id`、`timeline_version_id`、`track_type(VIDEO/AUDIO/SUBTITLE/TEXT/METADATA)`、`ordinal INT`、`name`、`enabled BOOLEAN`、`created_at`。唯一 `(timeline_version_id,ordinal)`。为当前版本投影；历史版本以 `document_json` 为权威。

### `timeline_clips`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `BINARY(16)` | PK |
| `project_id/timeline_id/timeline_version_id` | `BINARY(16)` | 项目隔离与版本 |
| `track_id` | `BINARY(16)` | 轨道 |
| `stable_clip_id` | `BINARY(16)` | 跨版本稳定逻辑 ID |
| `asset_id/shot_id/event_id` | `BINARY(16)` | 可选关联 |
| `source_start_ticks/end_ticks` | `BIGINT` | 左闭右开 |
| `time_base_num/den` | `INT` | 源时间基 |
| `output_start_us/end_us` | `BIGINT` | canonical 时间线微秒 |
| `gain_millibels` | `INT` | 可选音频增益，0 为单位增益，范围以策略为准 |
| `fill_mode` | `VARCHAR(20)` | `FIT/CROP/PAD` |
| `transition_in_json` / `transition_out_json` | `JSON` | 可选读取投影，权威数据为 canonical 相邻边 |
| `source_authorization_version` | `BIGINT` | 防止授权变化后继续使用 |
| `lock_flags` | `BIGINT` | 位掩码或由 `timeline_locks` 权威 |
| `created_at` | `DATETIME(6)` | |

约束 `source_start_ticks < source_end_ticks`、`output_start_us < output_end_us`；同一 video 轨输出区间不得非法重叠。索引 `(timeline_version_id,track_id,output_start_us)`、`(asset_id)`。

### `timeline_locks`

`id`、`project_id`、`timeline_id`、`timeline_version_id`、`scope_type(CLIP/TRACK/EVENT/TIMELINE)`、`scope_id`、`properties_json` 或规范化 flags、`created_by`、`created_at`、`released_at`。锁定粒度包括来源、源区间、内容、顺序、输出位置、字幕、音频、转场。

### `edit_operations`

`id`、`project_id`、`timeline_id`、`base_version_id`、`result_version_id NULL`、`operation_type`、`raw_request`、`structured_request_json`、`status(PENDING/APPLIED/CONFLICT/UNKNOWN/FAILED/CANCELLED)`、`impact_level(CANDIDATE_SCOPE/ACTUAL_DIFF/HEURISTIC/MODEL_OPTIMAL)`、`model_scope`、`impact_json`、`conflict_json`、`idempotency_key`、`created_by`、`created_at`、`finished_at`。唯一 `(project_id,idempotency_key)`。

## 11. 渲染、导出与工程领域

### `render_jobs`

`id`、`project_id`、`timeline_id`、`timeline_version_id`、`media_job_id`、`status`、`output_profile`、`width/height`、`fps_num/den`、`video_codec`、`audio_codec`、`manifest_hash`、`progress_basis_points`、`error_code`、`created_by`、时间戳。索引 `(project_id,status,created_at)`、`(timeline_version_id)`。

### `export_files`

`id`、`project_id`、`render_job_id`、`storage_object_id`、`sha256 BINARY(32)`、`duration_us`、`ffprobe_summary_json`、`validation_status(PENDING/VALID/INVALID)`、`source_disclosure_json`、`created_at`、`deleted_at`。唯一 `storage_object_id`；索引 `(project_id,created_at)`。

### `experiment_runs` / `experiment_metrics`

运行：`id`、`name`、`dataset_version`、`algorithm_name/version`、`configuration_hash`、`code_revision`、`environment_json`、`random_seed`、`status`、`started_at/finished_at`。指标：`id`、`experiment_run_id`、`split`、`metric_name`、`metric_value DECIMAL`、`sample_count`、`aggregation`、`evidence_object_id`。指标是真实执行输入，不存“目标值”冒充结果。

### `audit_logs`

`id BIGINT UNSIGNED AUTO_INCREMENT`（高写入顺序审计 ID，可按需要补 UUID）、`project_id`、`actor_user_id`、`action`、`target_type`、`target_id`、`outcome`、`metadata_json`、`request_id`、`created_at`。索引 `(project_id,created_at)`、`(actor_user_id,created_at)`、`(target_type,target_id,created_at)`。禁止记录私人内容、Token 和完整 IP 永久保留。

## 12. 关键状态与并发

| 场景 | 机制 |
| --- | --- |
| 项目/时间线编辑 | `UPDATE ... WHERE id=? AND row_version=?`，更新失败返回 409 |
| Worker 领取 | 短事务 + `FOR UPDATE SKIP LOCKED` + 租约 token |
| 重复提交 | 项目级 `idempotency_key` 唯一约束 |
| 授权撤回 | 新授权版本 + 事务内标记 asset/派生 + 阻止新任务 |
| 时间线版本 | 插入新行，父/结果版本 ID 双链接；不原地覆盖 |
| 事件图更新 | 新 graph version；仅复用未受影响节点/结果，不复写历史 |
| 删除 | 先状态 `DELETING`，异步清理对象，最后 `DELETED`；备份按保留期 |

隔离级别：业务读默认 MySQL `REPEATABLE READ`；任务领取和关键短事务可根据测试使用 `READ COMMITTED`。任何应用代码必须明确提交/回滚边界。

## 13. 授权撤回与删除传播

| 对象 | 撤回后动作 | 保留要求 |
| --- | --- | --- |
| 原始素材 | 立即禁止新读取；移入受限隔离，后续删除 | 最小审计 tombstone；按授权/法律策略 |
| 缩略图/代理 | 标记 revoked/tainted，禁止 URL 访问并排队删除 | 不保留可恢复内容超出必要期 |
| 特征/转写缓存 | 标记 tainted、使缓存键失效并删除内容 | 仅保留哈希/版本审计 |
| 事件图 | 节点/边 tombstone；重新构建不含内容的新版本 | 旧版本完整图不得继续向无权限者展示 |
| 草稿时间线 | 关联 clip 标记不可渲染，提示替换/删除 | 版本历史仅授权人员可审计 |
| 待导出任务 | 取消或阻止开始 | 保留取消原因 |
| 服务端成片 | 按共享范围和保留政策删除/隔离 | 安全/法律保留单独处理 |
| 其他用户本地副本 | 服务端无法远程保证删除 | 产品明确通知，不虚假承诺 |

删除流程必须有清理重试和孤立对象扫描；数据库状态先于对象删除，避免出现仍可被引用却已失效的对象。

## 14. 备份与恢复

- MySQL 使用 InnoDB；执行物理/逻辑备份前验证一致性方法。
- 媒体卷/对象存储备份必须与数据库备份版本或时间窗口关联。
- 恢复演练验证：用户/项目/授权、Asset→StorageObject、事件图版本、时间线版本和 ExportFile 哈希。
- 备份加密、访问控制、异地保存和恢复责任人写入部署文档。
- 不以备份作为绕过用户删除或授权撤回的手段；保留期到期后备份轮转。

## 15. Alembic 规范

1. Phase 01 才创建 `alembic init` 和首个基线迁移。
2. 迁移文件名包含日期/序号和简短目的。
3. 每个迁移提交前后均能在空 MySQL 8.x 和上一版本数据库上演练。
4. 大表改列、加非空索引先评估锁与回填，使用 expand/migrate/contract。
5. 不自动删除审计/授权历史；删除必须人工审查。
6. 迁移失败停止发布，修复脚本新增迁移，不修改已发布迁移历史。

## 16. Phase 02.1 实际媒体模型

Phase 02.1 迁移 `0002_phase021` 在不修改 `users`、`worker_heartbeats` 和 `0001_phase01` 的前提下新增：

### `media_scopes`

受限本地媒体域。`id BINARY(16) PK`、`code VARCHAR(64) UNIQUE`、`environment(development/test)`、UTC 时间戳。它不是用户/项目模型；Phase 08 必须通过新迁移进入正式项目权限。

### `storage_objects`

物理对象：scope、LOCAL provider、服务端生成 object key、content type、大小、SHA-256、ORIGINAL kind、COMMITTED 状态和时间。唯一索引：

- `(scope_id, object_key)`；
- `(scope_id, sha256, kind)`。

### `media_assets`

逻辑素材：scope、storage object、VIDEO kind、来源类别 `AUTHORIZED_REAL/SYNTHETIC/DERIVED`、READY/QUARANTINED、完整性状态、SHA-256、大小、容器、脱敏显示名、授权引用、保留策略、元数据版本、错误码、乐观锁版本和时间。唯一 `(scope_id, sha256, kind)` 使同一内容重复导入返回既有素材。

### `media_metadata`

一对一探测摘要：容器时长、流数量、所选视频索引、编码尺寸、显示尺寸、旋转、平均/名义帧率有理数、time_base、PTS、像素/色彩/HDR、cadence、主音频属性、完整 `metadata_json`、`validation_json` 和探测版本。帧级时间戳只保留分析摘要，不逐帧写 MySQL。

### `media_import_runs`

每次授权判断或导入尝试的状态、来源类别、安全显示名、可选大小/SHA-256、授权引用、保留策略、错误码/摘要、耗时 JSON 和时间。状态：

```text
STARTED/STAGED/PROBED/VALIDATED/COMMITTED/DUPLICATE/FAILED/EXCLUDED
```

### 一致性与并发

- 同一 scope 使用 MySQL `GET_LOCK` 串行化容量判断和重复导入；
- 源文件先进入 `temp/` 并流式计算 SHA-256；
- 完整写入、fsync、FFprobe、全量解码后才提交内容寻址文件；
- 文件通过硬链接原子创建，已存在时先校验；
- MySQL 事务写入 object、asset、metadata；
- 文件系统提交后 MySQL 失败时保留可检测 orphan，不在本轮自动删除；
- 只读一致性工具检查缺失对象、无效哈希和孤立文件。

## Phase 02.2

派生媒体迁移为 `0003_phase022`，接在 `0002_phase021` 后，复用既有 `media_scopes`、`storage_objects` 和 `media_assets`，不建立第二套媒体域。

`media_derivatives` 最小字段如下：

| 字段 | 设计 |
| --- | --- |
| `id` | UUIDv7 `BINARY(16)` 主键 |
| `asset_id` | 原始素材 FK，`ON DELETE RESTRICT` |
| `cache_hash` | Profile、原件摘要、引擎版本和工具版本的处理指纹 `BINARY(32)` |
| `sha256` / `size_bytes` | 已发布输出摘要和大小 |
| `kind` | `thumbnail` 或 `proxy` |
| `object_key` | 服务端生成的受限存储 Key |
| `profile` / `result` | 版本化参数快照与完整验证结果 JSON |
| `created_at` / `updated_at` | UTC `DATETIME(6)` |
| `row_version` | 可变元数据乐观锁版本 |

唯一索引 `(asset_id, cache_hash)` 保证相同处理请求只对应一个永久派生记录。派生安全域从 `asset_id` 继承；所有查询先通过当前 scope 和原件授权，不允许仅凭派生 ID 读取。`media_assets.derivative_expires_at` 是可选 UTC 授权截止时间，不替代撤回状态。

状态机为 `REQUESTED → GENERATING → VALIDATED → PUBLISHED`，失败进入 `REJECTED`/`FAILED_COMPENSATED`。数据库只登记已发布且完整验证的对象；失败临时文件清理，提交不确定造成的孤立文件由一致性检查报告。迁移前备份元数据、核对原件计数与授权截止时间；升级后在开发库和测试库执行 `alembic check`。存在派生数据或截止时间时 downgrade 主动拒绝，必须从受控备份恢复。

## Phase 06 StoryOpt 持久化

迁移 `0010_phase060` 新增：

### `storyopt_runs`

不可变叙事结果版本：scope、可选 task、EventGraph run、schema/算法版本、
config SHA-256、input digest、运行状态、完整 `StoryOptResult` JSON、授权快照和
UTC 时间。状态为：

```text
FEASIBLE/INFEASIBLE/UNKNOWN/INVALID/FAILED/WITHDRAWN
```

`INFEASIBLE/UNKNOWN/INVALID` 也保留诊断记录，但不会提供可预览时间线。

### `storyopt_dependencies`

记录每个结果的 EventGraph 依赖 ID、输入摘要、算法版本和冻结依赖 JSON。
读取时重新验证 EventGraph、CoAlign、FeatureBundle、特征版本和授权。

### `storyopt_timeline_clips`

将时间线片段投影到可查询表：clip ID、ordinal、candidate/event、asset、
source SHA-256、源区间、输出区间和完整 clip JSON。约束源区间和输出区间非空；
原始媒体仍只存于独立媒体存储。

授权撤回会将包含该资产依赖的 StoryOpt run、EventGraph run 和 Alignment run
同步标记为 `WITHDRAWN`。迁移为纯新增表；回滚前必须导出 StoryOpt JSON 和
时间线片段。

## Phase 07 自动剪辑与 Story Render 持久化

迁移 `0011_phase070` 纯新增两张表，不重写历史行。

### `story_render_runs`

记录从已验证 StoryOpt 结果派生的不可变可执行计划与发布对象：

- scope、可选 STORY_RENDER task、StoryOpt run；
- plan ID、plan SHA-256 和完整 `StoryRenderPlan/v1` JSON；
- RUNNING/SUCCEEDED/FAILED/WITHDRAWN 状态；
- 输出 Profile、授权快照、对象相对 Key、SHA-256、字节数和完整验证 JSON；
- FFmpeg/量化/总阶段耗时、错误码和 UTC 时间。

MP4 只存在媒体存储的 `exports/`，数据库不保存 BLOB。读取成片时重新验证
StoryOpt、EventGraph、CoAlign、FeatureBundle、ASR、音乐清单、当前素材授权、
对象 Key、摘要和字节数。

### `auto_edit_runs`

记录端到端自动成片父运行：

- 原始素材 ID 列表、提示词、音乐请求和输入摘要；
- ANALYSIS/ALIGNMENT/EVENT_GRAPH/STORY_OPT/RENDER/COMPLETE/FAILED 阶段；
- 父 task、各分析子 task/run、对齐、事件图、StoryOpt、Render task/run；
- RUNNING/SUCCEEDED/INFEASIBLE/FAILED/CANCELLED/WITHDRAWN；
- 进度、错误、各阶段 wall-clock 耗时和总量；
- UTC 创建、更新和完成时间。

分析、对齐、事件图、StoryOpt 与 Render task 仍由既有 `media_tasks` 管理。
`auto_edit_runs` 只保存依赖身份和阶段，不复制任务队列。子任务完成时父任务
继续推进；未完成时释放租约，不占满 Worker。

迁移会短暂获取新建空表的元数据锁。升级前备份，升级后执行 `alembic check`；
回滚前必须停止 Worker、导出两张表 JSON 并保留成片对象，因为表删除会使发布
记录与文件失去数据库引用。发布前音乐撤回、素材撤回或计划摘要变化会阻止
新成片访问。Phase 08 必须把当前本地 scope 关系迁移为正式 Project/成员权限。
