# 同幕 CoFrame Phase 03.6 架构与实现

2026-12-07，Asia/Shanghai

## 目标边界

Phase 03.6 把 CoShot、CoKey、CoQuality、CoAudio、CoSense 接入现有
TaskService/Worker、MySQL 8.x 和本地派生对象存储。正式任务使用
`MULTIMODAL_ANALYSIS`，不接收客户端提供的路径或授权引用。Phase 03.7、
CoAlign、EventGraph、StoryOpt、DeltaEdit、Android 最终 UI 和完整多人协作
权限不在本阶段实现。

## 执行流程

```text
已授权媒体资产
  → 精确源帧索引
  → CoShot v0.2.3 镜头/转场分区
  → CoQuality v0.1.1 独立覆盖完整帧范围
  → CoKey v0.1.1 + 同版本正式质量窗口
  → CoAudio v0.1.1 精确 PCM 时钟段
  → CoSense 正式质量关键帧
  → 可选本机语义嵌入/标签
  → 独立授权时本机 Whisper
  → 结果验证
  → Worker 租约/授权栅栏
  → 文件对象提交 + MySQL 原子发布
```

请求模型见 `contracts/src/coframe_contracts/task.py`。Phase 03.6 统一任务
要求核心模块集合，ASR 只在 `asr_requested=true` 且请求包含
`COSENSE_ASR` 时执行。`visual_model_requested=false` 时语义模块记录明确
`USER_DISABLED`，不把空向量冒充结果。

## MySQL

迁移 `0006_phase036` 新增：

- `analysis_grants`：服务端拥有、按资产和用途版本化的授权。
- `analysis_runs`：分析运行、来源身份、请求、部分原因和授权快照。
- `analysis_feature_versions`：逐模块不可变版本和规范化缓存身份。
- `analysis_run_modules`、`analysis_feature_dependencies`：运行映射和依赖传播。
- `analysis_artifacts`、`analysis_feature_artifacts`：大对象索引与模块关联。
- `analysis_shots`、`analysis_keyframes`、`analysis_quality_windows`。
- `analysis_audio_runs`：PCM 时钟段、音频质量及指纹对象引用。
- `analysis_visual_features`：关键帧传统视觉证据和 ORB 对象引用。
- `analysis_semantic_features`、`analysis_transcript_segments`：嵌入、标签和
  逐段时间化转写。

普通 JSON 字段只保存有界元数据。指纹、ORB、嵌入和关键帧图片通过
`analysis_artifacts` 引用本地对象；MySQL 不存原始媒体或大体积特征。

## 派生对象

`backend/src/coframe_backend/analysis/objects.py` 使用
`analysis/<scope-hash>/<sha256>.<format>`：

- 内容寻址、同 scope 去重、跨 scope 物理隔离。
- 临时写入、fsync、SHA-256/大小复核后原子替换。
- 显示文件名和不透明内部对象键分离。
- Windows 长路径使用受控 extended-length 路径处理。
- 发布日志记录多个候选对象；数据库失败或 Worker 中断时仅删除未被数据库
  引用的对象，不误删其他运行仍在使用的文件。

## 缓存与增量失效

`AnalysisCacheIdentity` 把以下因素规范化后 SHA-256：

- scope、资产、源 SHA-256、源流、可信帧索引和时间契约版本；
- 模块、算法、schema、实际配置、上游依赖摘要；
- 模型权重、预处理、运行时和标签映射身份；
- 授权用途及授权版本。

CoShot、CoQuality、CoAudio 可独立命中。CoKey 配置变化时保留上游命中，只
重算 CoKey 及依赖它的视觉/语义模块。ASR 授权版本进入缓存身份，撤回后
不能复用旧文本。

## 一致性与授权

发布事务先验证完整结果、当前相机身份、租约和 TaskService 发布栅栏，再提交
对象并插入运行。文件系统事务不冒充 MySQL 事务；失败由发布日志补偿。

授权关闭后：

- 新任务在服务端授权快照阶段被拒绝。
- 已运行任务在检查点和发布前重新验证授权。
- 对应特征版本和派生对象逻辑失效，依赖传播沿已存依赖边执行。
- 普通结果查询按模块快照验证当前授权。
- 物理删除仅按保留策略执行，API 明确区分逻辑失效与实际删除。

## CoSense 入场修复

Whisper 适配器优先解析 `-oj` 结构化 JSON，逐条区分有效、空白和非法时间
记录。部分窗口失败、空结构输出、非法重叠和缺失文件不再被静默当成完整
成功。模型进程使用有界输出、超时、内存阈值、最小环境变量、私有临时目录、
Windows Job Object 和推理后权重/运行时再校验。

## 查询 API

`/api/v1/analysis` 提供任务提交、版本详情、镜头、关键帧、质量、音频、
视觉语义、获准转写和授权撤回。响应只含 UUID、摘要和对象 ID，不暴露服务器
绝对路径、完整音频指纹或嵌入大数组。

