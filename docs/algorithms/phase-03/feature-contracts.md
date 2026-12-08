# Phase 03 统一时间与特征契约草案

候选版本为 `coframe.analysis/v1`。公共契约遵循 [Phase 02 时间模型](../../development/media-time-model.md)和现有 [共享数据契约](../../06-data-contracts.md)。业务 Python 契约、数据库表与 API 的实现分别由后续阶段负责。

## 四层时间与像素坐标

| 层 | 定义与边界 |
| --- | --- |
| 源视频 | 原始显示 PTS 整数 $p$ 和正有理数 `time_base={num,den}` 保存，`start_pts` 是流级提示。零点是可用的首个显示帧 $p_0$。原始 `pts`、FFprobe `best_effort_timestamp`、PTS 来源及解码顺序分别保留。DTS 用于解释 B 帧和解码，负 DTS 不代表负显示时间 |
| 代理 | 各自的 PTS、时基、首显示帧与摘要验证。通过验证的同序相对映射可引用 Phase 02 `RelativeDisplayMapping` 及来源哈希。预览重试坐标回原件时重新核实映射，未通过时解码原件或拒绝。渲染及源刻度仍以原件为准 |
| 原声音频 | 保留流起始 PTS、首个解码样本 PTS、采样率、声道以及 AAC priming/edit list provenance。每个连续重采样运行段独立锚定 `pcm_start_pts`、`pcm_time_base` 和首采样索引，区分时间缺口与真实静音 |
| CoAlign 将来的全局时间 | 原阶段结构无有效 `global_time`，跨素材时差由 Phase 04 的时间变换契约产生。推理输出可以使用局部 PTS 和 `mapping_state`，禁止给未经计算的全局时间填 0 |

设 $U(p,n,d)$ 为 `ticks_to_us`，即 $p n 10^6/d$ 四舍五入，半值远离 0，界于 int64。Phase 03 兼容当前 Phase 02 代码的先转换两个端点再相减，`normalized_time_us = U(p) - U(p0)`。另一种直接对差值舍入有时相差 1 µs。保留原始有理数，兼容输出使用前式，禁止对帧差迭代累加浮点。相同显示微秒允许并列，以原始 PTS 升序和显示序作为身份消歧。缺 PTS 时可以按审查过的 best-effort 排序，但字段来源是 `BEST_EFFORT`，重构无法验证时标 `UNKNOWN` 或拒绝受影响跨度，DTS 或帧号不能直接替代显示 PTS。VFR 严禁 `frame_index / avg_fps`。随机 seek 后从解码起点顺播，必须以真实返回 PTS 选目标画面。

帧身份定义为 `(asset_id, stream_index, source_pts, display_ordinal, time_map_version)`。帧间覆盖为 `[pts_i,pts_next)`，在视频有效覆盖内选 `t≤target` 的最后一帧。尾部优先采用已验证的末帧 duration 得到右开端，以可信视频流有效结束约束，来源/优先顺序记为 `LAST_FRAME_DURATION` 或 `VALIDATED_STREAM_END`。两者超出配置容差时报告冲突，只发布可信局部区间。尾长未知时不由容器音频时长或名义帧率外推。镜头、质量窗口、异常区间、转写的时间区间均左闭右开，结束非帧 PTS 时用 `end_boundary_provenance` 表示来源。

音频段首样本的绝对媒体域时间设为 $a_0=pcm_start_pts\cdot pcm_time_base$，采样索引 $k\ge k_0$ 在该段，局部精确时间为 $a_0+(k-k_0)/r - p_0\cdot tb_v$。转换 int64 微秒只在边界取整，负前导样本合法并可按选段策略保留或裁掉。映射存原始采样率、输出采样率、段范围、重采样/下混版本、延迟/priming 处理以及 `CONTIGUOUS`、`GAP`、`UNKNOWN`。若重采样输出校验显示不连续，则开新段，不跨段做窗与指纹配对，不向原件音频填或删数据。下游仍须自行解释多设备时钟、录制延迟、传播延迟。

旋转/SAR/Display Matrix 归一到显示画面，再缩放；遮罩排除 padding 和变换后无覆盖像素。记录源到显示矩阵、源/显示宽高、旋转/裁剪顺序、规范化坐标 `[0,1]` 和有效遮罩对象。未知、复杂或不受支持的矩阵可弃权。关键点保留显示坐标及映射版本，跨设备不共享像素系。

## 类型、可用性与校验规则

所有公开记录由 schema envelope 指定 `schema_version`、逻辑类型、`id`、`scope`、`asset_id`、`run_id`、`feature_version_id`、`state`、`reason_code` 和 `provenance`。除特征版本或明确的可选字段外，字段必填。ID 为 UUID，外部展示为字符串。范围标识为稳定 ID、外部导出可另行匿名化。JSON 中凡可能超出 JavaScript 安全整数的 tick、采样索引、微秒及 64 位哈希，以规范十进制字符串编码，数据库按 int64 或二进制落盘。已知正有理数用两个正 int32。摘要为 64 位小写 hex 文本（256 bits）。不允许 NaN、Inf、向量长度不合版本或不带起源的有效时间。无特征的记录按状态只带所需诊断，身份与授权上下文仍必填。

| 状态 | 语义 |
| --- | --- |
| `AVAILABLE` | 规定证据完整且可用。无切点可产生一个真实连续镜头，空结果与该判断的覆盖度一起记录 |
| `PARTIAL` | 一部分可信测量已发布。分量、覆盖与失败原因明确 |
| `UNKNOWN` | 输入存在但证据不充分或冲突，例如低纹理运动、尾时长矛盾。值可为空 |
| `UNAVAILABLE` | 输入、授权或模型缺失，例如 `NO_AUDIO`、`MODEL_NOT_INSTALLED`、`CONSENT_REQUIRED` |
| `UNSUPPORTED` | 能识别但契约策略不支持，例如 HDR 像素、复杂显示变换、运行时能力 |
| `FAILED` | 实际执行错误，保存可重试标记和错误码。无完整结果的尝试不发布对象 |

生命周期 `QUEUED/RUNNING/SUCCEEDED/PARTIAL/FAILED/CANCELLED` 与特征可用性分开。原始测量保留单位和方法。综合分、技术质量分与未校准可靠性可在 ([0,1])；余弦分可在 ([-1,1])。字段 `confidence` 仅用于已校准概率，须同时提供目标事件、独立校准数据摘要、校准方法/版本及有效域；否则用 `score`、`quality_score`、`reliability_score` 或可用性。无音轨无指纹。模型缺失无向量。授权失败对外只透露相应 scope 中允许的状态。

### 类型字段、来源与异常

表中 `?` 为条件可空。时序对象统一带源流、起止或帧身份及映射 provenance。所有外部查询复核当前授权、当前 scope 和有效期。派生访问需要源用途和目标模态许可，ASR、主体标签、地理位置各自独立授权。

| 类型 | 字段与单位 | 来源、合法性与失败 |
| --- | --- | --- |
| AnalysisRun | `id/scope/asset_id` UUID，`source_sha256` hex，`recipe_digest` hex，`task_id?` UUID，`requested_modalities` 非空枚举列表，`lifecycle` 枚举，`requested_at/completed_at?` UTC，`branch_results` 状态映射 | 任务重试沿代次写入，完成后不可变；合法版本和权限校验后才创建；取消与永久失败各自区分，无发布指针时 result 留空 |
| ShotSegment | `range` 微秒，`start_frame` 帧身份，`end_frame?` 或结束依据，`boundary_kind` 枚举，`transition?` 区间，`score?` 无量纲，`coverage_permille` 0..1000 | 来源为解码或验证代理，范围在有效覆盖内、顺序及同轨不重叠；缺证据时未知，连续无切点可记录起始类型 `SOURCE_START` |
| Keyframe | `shot_id` UUID，`frame` 对象，`rank/budget` 正整数且 rank≤budget，`selection_gain?` 数值，`quality_ref?` UUID，`preview_artifact_id?` UUID | 帧落在镜头时间区间，链接对应版本，轻量质量以 `PROVISIONAL` 记录；无可用帧时不生成假帧 |
| QualityWindow | `range` μs，`components` 含单位、测法、`raw?`、`normalized?`、`state`，`quality_score?` 0..1，`coverage_permille` | 可用值才据明确版本融合，黑场暗区比例等 0..1；局部未知可保留单分量，其余按覆盖规则弃权 |
| InvalidInterval | `range` μs，`reason` 枚举，`supporting_window_ids` UUID 集，`severity?` 0..1，`disposition` `SUSPECTED/CONFIRMED` | 支撑窗口与同一源精确相交，不穿越中断；确认不代表自动删除。多个原因可重叠，统计时长取区间并集 |
| AudioFeature | `range` μs，`audio_stream_index` 非负 int，`clock_runs` 局部映射数组，`rate_hz` 正整数，`window_samples/hop_samples` 正整数，`valid_ranges` 数组，`fingerprint_artifact_id?` UUID | 原音授权；缺轨和静音分别记录；指纹仅覆盖有效段，不跨缺口。时频峰值和原始哈希对象限授权消费。默认 API 返回索引 |
| VisualFeature | `keyframe_id` UUID，`frame` 帧身份，`coordinate_transform_id` UUID，`descriptor_kind` 枚举，`descriptor_artifact_id?` UUID，`count` 非负 int | 传统分支独立于语义模型；pHash 长度、ORB dtype/长度和位移遮罩校验。空关键点可能仍有直方图，整体 `PARTIAL` |
| SemanticFeature | `variant` `IMAGE_EMBEDDING/SCENE_LABELS/ASR_TRANSCRIPT/USER_SUBJECT_LABEL`，`frame?`，`range?`，`model_or_labeling_version` 字符串，`dimension?` 正 int，`artifact_id?` UUID，`language?` BCP 47 | 帧型要求帧，转写型要求区间及独立授权。可用嵌入要求同模型/维度/归一规则，模型缺失返回空对象引用。主体标识为授权标签，地区位置不放语义缓存 |
| FeatureArtifact | `object_ref` 不透明 ID，`sha256` hex，`bytes` 非负 int64，`format/dtype/shape` 受控枚举或数组，`encrypted_at_rest` bool，`scope` UUID | 发布前查模型格式、大小、索引和摘要，读时重验授权；对象引用可外出索引，底层路径私有。失败保留 attempt 清理记录 |
| FeatureVersion | `id` UUID，`schema/algorithm/version` 字符串，`params_sha256/toolchain_sha256` hex，`weight_sha256?` hex，`upstream_version_ids` UUID 数组，`created_at` UTC，`native_time_map_version` 字符串 | 权重版要求模型适配器、权重/许可证与预处理身份；传统版可无权重。不可变，破坏性变更新增契约版本与兼容适配 |

Phase 03.3 工程契约补充：

- `coframe.quality-window/v1` 将窗口 `state` 与分量 `state` 分开；`UNKNOWN` 窗口的综合分为 `null`，不能携带虚假正常分数；
- `components` 中的清晰度、曝光、运动稳定性、冻结证据、遮挡安全与视觉信息分别保存 `raw`、`normalized`、方法、可靠性、可用性和诊断码；
- `coframe.invalid-interval/v1` 只允许 `disposition=SUSPECTED`，必须有同来源、同镜头、同一风险指标大于 0 的支撑窗口；
- `coframe.quality-uncertainty/v1` 表示综合质量不足或视觉证据歧义，不得归入正常质量；
- Keyframe `coframe.cokey-keyframe/v1` 在 `coframe.cokey/v0.1.1` 中增加可选 `formal_quality` 引用，包含质量窗口 ID、算法/配置摘要、状态、综合分、风险与精确窗口；
- 旧 `coframe.cokey/v0.1` 及 Phase 03.2 R3 关键帧不变；新质量关键帧是另一次不可变运行。

Phase 03.4 工程契约补充：

- `coframe.audio-feature/v1` 保存版本、算法/配置摘要、asset/source/audio-stream、视频时间原点、首个真实解码样本、PCM clock runs、有效区间、质量、指纹对象、资源与状态；
- `coframe.audio-fingerprint/v1` 保存真实峰值、带运行段/样本索引/局部时间的确定性哈希、密度和周期重复诊断；大对象只作为授权特征对象，不进入普通媒体元数据路由；
- `coframe.audio-match/v1` 只发布局部偏移候选、投票、覆盖和歧义；`MATCHED` 不表示同一事件或全局同步；
- `NO_AUDIO`、`SILENCE`、低信息、不可信时间映射、解码失败和取消分别有状态/原因；
- 缺口前后的 PCM 不共享 STFT 或指纹配对，不用零填充冒充真实静音。

授权位置另为受限附属记录，字段 `asset_id/location_consent_snapshot_id/precision_class/observed_at?/source_metadata_ref`。确有同意才保存最小精度，精确坐标留在限制对象中。普通 feature、缓存键、日志、语义模型提示和导出 JSON 均无坐标。

### 提供给叙事及局部编辑的源证据

Phase 03.5 实际工程使用 `coframe.visual-feature/v1`、
`coframe.semantic-feature/v1` 与 `coframe.cosense-shot-evidence/v1`。
CoAudio v0.1.1 使用 v2 证据，标注双方源锚点、PCM 运行段可信度、配对采样
位置和实际支持范围。ASR 相对时间用 PCM 有理数和源视频有理数原点做一次
精确相减，最后使用共享半远离零规则舍入，保留分段粒度及独立授权引用。
 [CoSense 算法与契约](cosense-algorithm-design.md) · [CoAudio 入场时间修复](../../acceptance/phase-03-5-coaudio-entry-repair.md)

后续应用服务可从当前授权的 `AnalysisRun` 和独立特征记录组装纯数据候选。最小引用由 `scope/asset_id/source_sha256`、所选源流、`run_id/feature_version_id/feature_id` 和有用的源区间组成。区间带原始 PTS、时基、帧身份或右开端点依据，以及规范化微秒与映射来源。授权以消费时的最新状态为准，来源哈希可由运行记录解析。质量、无效区间、代表帧、语义和音频线索按需关联，记录覆盖、可用性和分数种类。可用分量可以单独消费，缺失模态保留原因。

对精确剪辑，候选区间必须位于经验证的源覆盖内，切点能按源 PTS 或已验证的右开结束依据解析。时间未知的证据仍可作为语义线索。若后续执行层无法解析精确边界，则需要在允许时回源验证，或报告该区间不可用于精确裁剪。分析重新生成时发布新版本，已选片段保留对旧特征证据及原件区间的引用。时间线片段与镜头证据有各自的 ID，同一镜头可被多次使用或按不同区间裁剪。

镜头记录的 `transition` 表示素材中观测到的原始过渡。成片的转场、滤镜、叙事顺序、输出轨道和编辑操作都由后续模块决定。消费方依赖已识别的特征类型与版本，可选未知类型可保留或跳过，需要该类型时应报告能力缺口。新增模态先定义可版本化的负载、来源和授权边界，既有特征和时间线无需随每次分析扩展一起升级。 [模块边界与兼容规则](../../04-system-architecture.md#ai-创作与手动编辑的扩展边界)

### JSON 示例

以下是合成 UUID 和时间。服务层将共用字段与对应 `data` 合并，示例采用可追溯的合成局部时间，统一范围格式为 `[start_us,end_us)`。

```json
{
  "shared": {"schema_version":"coframe.analysis/v1","scope":"00000000-0000-4000-8000-000000000001","asset_id":"00000000-0000-4000-8000-000000000002","run_id":"00000000-0000-4000-8000-000000000003","feature_version_id":"00000000-0000-4000-8000-000000000004","state":"AVAILABLE","reason_code":null,"provenance":{"mapping_state":"AVAILABLE","time_map_version":"phase02-relative/v1","authorization":"CURRENT_LOCAL_SCOPE"}},
  "frame": {"asset_id":"00000000-0000-4000-8000-000000000002","stream_index":0,"source_pts":"18000","source_time_base":{"num":1,"den":90000},"normalized_time_us":"200000","display_ordinal":"6","timestamp_provenance":"SOURCE_PTS","time_map_version":"phase02-relative/v1"},
  "examples": {
    "AnalysisRun":{"id":"00000000-0000-4000-8000-000000000003","source_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","recipe_digest":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","task_id":null,"requested_modalities":["SHOT"],"lifecycle":"SUCCEEDED","requested_at":"2026-12-03T01:00:00Z","completed_at":"2026-12-03T01:00:01Z","branch_results":{"SHOT":"AVAILABLE"}},
    "ShotSegment":{"id":"00000000-0000-4000-8000-000000000005","range":["200000","600000"],"start_frame":{"stream_index":0,"source_pts":"18000","display_ordinal":"6"},"end_frame":null,"end_boundary_provenance":"VALIDATED_STREAM_END","boundary_kind":"HARD_CUT","transition":null,"score":0.76,"coverage_permille":1000},
    "Keyframe":{"id":"00000000-0000-4000-8000-000000000006","shot_id":"00000000-0000-4000-8000-000000000005","frame":{"stream_index":0,"source_pts":"18000","display_ordinal":"6"},"rank":1,"budget":1,"quality_ref":null,"preview_artifact_id":null,"selection_gain":0.81},
    "QualityWindow":{"id":"00000000-0000-4000-8000-000000000007","range":["200000","600000"],"components":{"dark_fraction":{"unit":"ratio","method":"luma-u8/v1","raw":0.83,"normalized":0.17,"state":"AVAILABLE"}},"quality_score":null,"coverage_permille":1000},
    "InvalidInterval":{"id":"00000000-0000-4000-8000-000000000008","range":["200000","600000"],"reason":"DARK_OCCLUSION","supporting_window_ids":["00000000-0000-4000-8000-000000000007"],"severity":0.63,"disposition":"SUSPECTED"},
    "AudioFeature":{"id":"00000000-0000-4000-8000-000000000009","range":["200000","400000"],"audio_stream_index":1,"clock_runs":[{"pcm_start_pts":"3200","pcm_time_base":{"num":1,"den":16000},"first_sample":"0","end_sample":"3200","state":"CONTIGUOUS"}],"rate_hz":16000,"window_samples":1024,"hop_samples":256,"valid_ranges":[["200000","400000"]],"fingerprint_artifact_id":null},
    "VisualFeature":{"id":"00000000-0000-4000-8000-000000000010","keyframe_id":"00000000-0000-4000-8000-000000000006","frame":{"stream_index":0,"source_pts":"18000","display_ordinal":"6"},"coordinate_transform_id":"00000000-0000-4000-8000-000000000011","descriptor_kind":"ORB","descriptor_artifact_id":"00000000-0000-4000-8000-000000000012","count":8},
    "SemanticFeature":{"id":"00000000-0000-4000-8000-000000000013","state":"UNAVAILABLE","reason_code":"MODEL_NOT_INSTALLED","variant":"IMAGE_EMBEDDING","frame":{"stream_index":0,"source_pts":"18000","display_ordinal":"6"},"range":null,"model_or_labeling_version":"visual-candidate/v1","dimension":null,"artifact_id":null,"language":null},
    "FeatureArtifact":{"id":"00000000-0000-4000-8000-000000000012","object_ref":"00000000-0000-4000-8000-000000000014","sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","bytes":"384","format":"NPY","dtype":"uint8","shape":[8,32],"encrypted_at_rest":false},
    "FeatureVersion":{"id":"00000000-0000-4000-8000-000000000004","schema":"coframe.analysis/v1","algorithm":"shot-candidate","version":"0.1.0","params_sha256":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","toolchain_sha256":"eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee","weight_sha256":null,"upstream_version_ids":[],"created_at":"2026-12-03T01:00:00Z","native_time_map_version":"phase02-relative/v1"}
  }
}
```
