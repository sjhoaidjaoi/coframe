# MySQL、特征存储与异步分析草案

基线为 MySQL 8.x `0005_phase024`。新表名和 API 为设计候选，本阶段无 DDL、路由或 Worker 变更。沿用 [ADR-008](../../adr/008-local-media-scope-and-import-consistency.md)、[ADR-011](../../adr/011-phase-024-mysql-task-queue.md) 和 [现有数据库设计](../../05-database-design.md)。正式 Project 授权迁移归 Phase 08。Phase 03 使用已有 scope 和源 manifest 进行局部隔离。

## 候选表

以下规模为 10 分钟单素材、最多 2 分析版本的容量估算方法。实际行数按真实窗口数和类型分布测量。通用标识用 UUIDv7 `BINARY(16)`，SHA-256 为 `BINARY(32)`，时间列为 UTC `DATETIME(6)`，媒体时刻为有符号 `BIGINT`。全部新表具备创建时间、创建 schema/row version 与 scope 所属规则；派生业务表通过所属 run 继承 scope。FK 显式拒绝跨 run、跨源或跨 scope 链接，能用复合键表达的约束下沉 MySQL，其余在事务中核验。已发布记录不可变，撤回/到期标记独立管理。

| 表与关键字段 | 主键、外键、唯一约束和查询索引 | 规模、读法、幂等及主要风险 |
| --- | --- | --- |
| `analysis_runs`，`scope_id,asset_id,recipe_hash,source_hash,task_id,status,attempt` | PK id；FK scope/asset/task；唯一 `(scope_id,asset_id,recipe_hash)`；索引 `(scope_id,asset_id,created_at,id)` | 每 recipe 一行，预算 2 行/素材。按素材查最近/历史运行。并发提交锁唯一键。新增 FK 可能锁父表元数据。撤回先封锁 run 的读取及发布 |
| `analysis_feature_versions`，`version_digest,schema_ver,producer,tool_hash,model_hash nullable,settings JSON` | PK id；FK scope；唯一 `(scope_id,version_digest)`；索引 `(scope_id,producer,created_at,id)` | 每 scope 每算法构建一个版本，多素材可引用；查更新历史时必须分页。参数 JSON 限大小，索引只存摘要。所有引用释放后审阅清理 |
| `analysis_feature_dependency`，`child_feature_id,parent_feature_id,parent_version_id,edge_kind` | PK `(child_feature_id,parent_feature_id,edge_kind)`；FK 各指向注册特征与版本；反向索引 `(parent_feature_id,child_feature_id)` | 每特征通常 0–5 边。按依赖反查。环检测与跨域验证由应用事务完成，批量写注意锁顺序。撤回沿反向依赖使派生失去可读性 |
| `analysis_features`，`run_id,version_id,artifact_id nullable,branch enum,logical_key,availability,ref_time_us` | PK id；FK run/version/artifact；唯一 `(run_id,branch,logical_key)`；索引 `(run_id,branch,ref_time_us,id)` 与 `(version_id,run_id)` | 作为类型表注册头与依赖/权限访问锚点。逻辑键为 immutable 来源/区间/profile 的摘要。按模态和时间查询；避免热点更新，发布后仅范围撤回 |
| `analysis_shots`，`feature_id,run_id,ordinal,start_us,end_us,source_stream,first_pts,tb_num,tb_den,boundary_json` | PK/FK feature；复合 FK run；唯一 `(run_id,ordinal)`；索引 `(run_id,start_us,id)` 中 id 指 feature ID | 压测估算 30–200 镜头/版本。按起点分页后做结束过滤。重叠及单调性由提交前校验。迁移时关注联合索引成本，删除先清理关联帧 |
| `analysis_keyframes`，`feature_id,shot_id,rank,source_pts,time_us,display_ordinal,preview_id nullable` | PK/FK feature；FK shot、preview artifact；唯一 `(shot_id,rank)` 与 `(shot_id,source_pts,display_ordinal)`；索引 `(shot_id,time_us,feature_id)` | 1–5/镜头；查询镜头帧及授权预览。版本替换另建 run/分支产物。释放预览引用前检查父源有效性 |
| `analysis_quality_windows`，`feature_id,run_id,start_us,end_us,components JSON,quality_score nullable` | PK/FK feature；FK run；唯一 `(run_id,start_us,end_us)`；索引 `(run_id,start_us,feature_id)` | 0.5 s hop 时约 1,200/版本，正向时间扫描与聚合。JSON 只存紧凑标量，避免全量传输及长事务。随 run 授权删除 |
| `analysis_invalid_intervals`，`feature_id,run_id,reason,start_us,end_us,disposition` | PK/FK feature；FK run；唯一 `(run_id,reason,start_us,end_us)`；索引 `(run_id,start_us,feature_id)`、`(run_id,reason,start_us)` | 估计 0–100/版本；按时间/原因查，解释窗经 dependency 边关联，过滤确认状态。无需回写视频或时间线 |
| `analysis_audio_index`，`feature_id,run_id,stream_index,block_no,time_from_us,time_to_us,landmark_count,object_offset` | PK/FK feature；FK run；唯一 `(run_id,stream_index,block_no)`；索引 `(run_id,time_from_us,feature_id)` | 10 s/块约 60/轨，单素材查时段后读取白名单对象分块。逐条峰值/指纹数组保存在对象中。索引版本升级只重建受影响块 |
| `analysis_visual_index`，`feature_id,run_id,keyframe_id,kind,dim,model_version_id,object_offset` | PK/FK feature；FK run/keyframe/version；唯一 `(keyframe_id,kind,model_version_id)`；索引 `(run_id,kind,model_version_id,feature_id)` | 每帧 1–4 个描述子索引。文本/语义与传统描述子用版本分区，小集合用同一版本分块检索。强制尺寸校验防对象膨胀 |
| `analysis_artifacts`，`scope_id,content_hash,format,size_bytes,object_key,status,expires_at` | PK id；FK scope；唯一 `(scope_id,content_hash,format)` 和 `(scope_id,object_key)`；索引 `(scope_id,status,expires_at,id)` | 分块对象数量初步 20–300/素材/版本。按索引读取/回收。事务内检查引用与保留期限。跨作用域禁止去重，缩减授权/派生失效后按引用和类别 GC |
| `analysis_restricted_refs`，`feature_id,asset_id,purpose,consent_revision,artifact_id` | PK/FK feature；FK asset/artifact；唯一 `(asset_id,purpose,feature_id)`；索引 `(asset_id,purpose,consent_revision)` | 转写/位置/主体的受控引用。常为 0 或少量。与普通查询分开。撤回应先从可见发布索引隔离，再审计清理。测试授权竞态 |

音频索引初期为本地段与块，不在 MySQL 为每个音频哈希建立全局倒排。MySQL 元数据与事务仍是唯一正式事实源。先以隔离 `coframe_test` 在与开发库一致的版本验证数据规模、约束、索引计划、锁时长和撤回，迁移只做加法。发布前备份并试恢复，锁等待超时时回退业务开关和独立兼容二进制，开发库不得演练破坏性降级。版本化数据保留后续算法可回溯。表结构变化由后续授权和 ADR 审阅。

## 大对象与发布

首选固定 dtype、字节序和维度的 NPY 分块，读取严格 `allow_pickle=False`，拒绝 object dtype、超额 shape/header 和稀疏恶意长度，按内容摘要验证后读取。NPZ 只允许已知成员、大小与压缩比受限的内部生成包；拒绝路径型成员、重复名称和解压膨胀。JSON 适合派生索引与小型诊断，深度/大小受限并禁止非有限值。大型向量、ORT 模型和原文本禁止藏在 JSON 列。序列化兼容性、编码端及最小解析器单独测试。特征对象容器明确 owner、scope、schema、保留期和不可变内容地址。

存储层将每个 attempt 的文件写到私有暂存，以固定顺序做格式、边界、SHA-256、磁盘额度与授权校验。发布先登记可审计 journal，再原子落盘，以事务将当前租约代次、原件状态及授权快照同时验证并建立索引引用。数据库提交成功后结束 journal。提交失败或进程被杀，由恢复者根据对象是否已被可见记录引用决定保留或回收。禁止因不确定提交清理仍有引用的同内容对象。失效数据仅对清理服务可见，缓存命中也要查当前用途、有效期、来源与对象完整性。数据库回滚及文件回收依赖代次 fencing、幂等重放及作用域锁。

## Worker、任务契约及重算

建议复用现有 MySQL 队列后端，优先在 03.6 用共享内核和版本化工厂适配新增类型，例如 `ANALYSIS_PREPARE`、`ANALYSIS_SHOTS`、`ANALYSIS_QUALITY`、`ANALYSIS_KEYFRAMES`、`ANALYSIS_AUDIO`、`ANALYSIS_VISUAL`、`ANALYSIS_ASR`、`ANALYSIS_PUBLISH`。避免将当前任务的 discriminated union 静默改为无法被旧 Worker 读取的变体。先验证按 Worker 能力白名单领取、读旧任务和重复请求，再启用新入口。若无法安全隔离旧 Worker，采用独立分析队列逻辑表与共享执行端口，仍在同一 MySQL，需写 ADR。

准备节点解析授权、时间和分支预算。镜头与质量节点后接最终关键帧，再接视觉，音频独立，ASR 要求实际原音连续段以及用途授权。发布节点引用真实成功分支，明确可选分支 `UNAVAILABLE`；必需分支失败时通过状态和原因退出，避免下游假成功。任务输入仅稳定 ID、版本与规范参数。事件标记 `PREPARE/DECODE/EXTRACT/VALIDATE/PUBLISH`，有可信分母按源时段/帧块估算进度，模型启动或未知分母只记阶段。每个帧块、音频块及模型批次检查取消、续租与磁盘；发布前再次检验。尝试超时分媒体解码、模型推理与总预算。I/O 短暂失败使用有界重试；损坏、权限和不受支持配置永久结束；发布冲突可恢复后重用相同哈希。先审查已有 Windows Job Object 挂接风险。本设计沿用 Phase 02 进程清理及非阻塞约束。

版本身份取规范 UTF-8 JSON 编码和 SHA-256，包含 scope、源 SHA-256、选中流、时间映射版本、标准化参数、算法/契约实现版、FFmpeg/依赖版本、权重摘要、模型 adapter 和有序上游版本 ID。把缺失字段和显式 null 规范为同一既定规则，显式排序无序集合。授权修订单独绑定读、写资格，不让内容哈希跨域共享。

| 变化 | 重算关系 |
| --- | --- |
| 源哈希、选中流或源时间映射变化 | 重算受影响模态和所有引用它的索引。若只改视频时基而音频内容保持，原 PCM 频谱对象可复用，但音频相对于视频的锚点和区间索引要重建 |
| 03.1 镜头算法更新 | 新镜头及依赖的窗/关键帧/视觉分支重算；源级音频谱、指纹仍可复用 |
| 质量模型版本变化 | 质量、无效区间、有质量依赖的关键帧重算；相同源帧仍可复用不依赖质量的视觉描述子 |
| PCM、STFT、指纹算法变化 | 各自按依赖重算，视觉与镜头保持可用；独立 ASR 若仅依赖相同 PCM 则可复用 |
| 语义权重更新 | 重算对应语义向量及检索分区；传统视觉、原音、镜头不随之清空 |
| 授权撤回或到期 | 立即阻断对应读、处理、缓存、分发；按依赖失效，治理策略下清理不可用对象。已有跨设备本地副本不作远程删除承诺 |

## 回环 API 与 Android 候选

统一分页使用 `start_us,id` 游标或稳定 ordinal。所有接口用版本化 envelope，错误码区分授权拒绝、不可用分支、版本冲突、对象不合法和暂时错误。禁止暴露文件路径、原始位置、音频指纹或原始转写给普通索引读取。会写状态的端点验证当前授权与幂等键。

| 方法与候选路由 | 语义 |
| --- | --- |
| `POST /api/v1/media/{asset_id}/analyses` | 提交模态和 profile，返回 202 与运行/任务 ID，重复请求返回既有结果 |
| `GET /api/v1/analyses/{run_id}` | 查询阶段、进度、分支与版本，进度未知时可空 |
| `GET /api/v1/analyses/{run_id}/shots`、`/keyframes` | 只读分页，授权预览经逻辑对象入口，带原件局部时间 |
| `GET /api/v1/analyses/{run_id}/quality`、`/invalid-intervals` | 时间过滤、覆盖及解释字段 |
| `GET /api/v1/analyses/{run_id}/audio-index`、`/visual-index` | 查询元数据索引和可用性，明确模型版本 |
| `GET /api/v1/analyses/{run_id}/versions` | 返回可见特征版本及上游版本 |
| `POST /api/v1/analyses/{run_id}/reanalysis` | 新参数/版本形成新 recipe，已存在一致结果复用 |
| `POST /api/v1/analyses/{run_id}/cancel` | 幂等请求取消，保留终态及失败日志 |
| 受限本机 CLI `analysis_cli check`，可选回环内管 `GET /api/v1/analysis-integrity` | 作用域内数据库、摘要、授权、依赖、暂存和 lease 一致性，公网产品接口不暴露诊断细节 |

将来 Android Compose 以 run ID 轮询进度，分页列镜头和关键帧，使用授权内容入口加载代理/图片。点击镜头求源相对 PTS，只有代理映射经验证才以代理 seek。撤回后废弃客户端缓存引用并刷新可见性。保持 Compose、网络及播放器分层。
