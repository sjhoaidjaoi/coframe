# 媒体处理引擎设计 V1.1

## 1. 目标与边界

服务端媒体引擎必须把真实手机文件安全、可恢复地转换为可分析代理、可编辑时间线和可播放 MP4。Phase 00 只设计流程；Phase 02 才实现和验证真实素材处理。

当前 Phase 02.1 已实现授权 manifest 导入、安全本地存储、FFprobe 探测、全流解码验证、MySQL 元数据和只读 API/CLI。真实素材导入因逐文件拍摄者授权尚未明确而阻断；合成素材端到端导入与后续边界测试已通过。详见 [Phase 02.1 验收报告](acceptance/phase-02-1-report.md)。

非目标：

- 不承诺所有容器/编码天然兼容。
- 不使用文件扩展名判定真实格式。
- 不把原始文件重新编码覆盖。
- 不在用户请求中拼接任意 FFmpeg 滤镜、协议或路径。
- 不把 Android 即时近似预览冒充服务端最终渲染。

## 2. 支持的输入合同

### 首版目标支持

| 类别 | 目标 | 说明 |
| --- | --- | --- |
| 容器 | MP4、MOV | 手机常见；通过魔数与 FFprobe 核实 |
| 视频 | H.264/AVC、HEVC | HEVC 能否解码取决于部署构建与许可，必须探测 |
| 音频 | AAC、MP3（容器内） | 可重新编码为 AAC 输出 |
| 照片 | JPEG、HEIC/HEIF（Android 导入候选） | HEIC 需验证解码器；照片不是视频时间线主输入 |
| 帧率 | CFR 与 VFR | 编辑以 PTS 为准，不假设固定帧 |
| 音频布局 | 单声道/立体声/常见多声道 | 输出前统一采样率和声道 |
| 无音轨 | 支持 | 显式缺音频，不填静音伪证据 |

### 首版遇到但可降级

- 90/180/270 旋转元数据：按显示方向探测并规范化；交互裁剪保存源时间不影响旋转。
- HDR/广色域：可探测并标记；代理/输出若不能保持 HDR，必须准确 tone-map/转换为 SDR 并提示。具体 FFmpeg 滤镜和许可在 Phase 02 验证。
- 可变帧率：用 PTS 定位源区间；输出建议固定帧率以便一致预览。
- 损坏/不完整文件：隔离并返回错误，不登记 READY。
- AV1、VP9、MKV、WebM：Phase 02 可识别但不承诺首版完整支持；不能盲目按 H.264 处理。

“目标支持”需在 Phase 02 用设备真样验证后才能转成已支持声明。

## 3. 处理阶段

1. **上传完成校验**：长度、分片哈希、完整 SHA-256、魔数。
2. **只读暂存**：原始对象以内容哈希和随机 ID 保存。
3. **FFprobe 探测**：解析 JSON；限制输出大小与超时。
4. **可编辑性判断**：视频/音频流、时间基、PTS、旋转、色彩、异常。
5. **缩略图**：选择代表性帧，安全处理旋转。
6. **代理视频**：供分析/预览的低分辨率 H.264/AAC 或按需无音频。
7. **镜头/关键帧/特征**：后续 Phase 03，基于代理和原始 PTS 映射。
8. **时间线计划**：纯数据输入输出 + 授权/约束验证。
9. **渲染**：中间片段、音频/字幕/转场和最终拼接。
10. **完整性校验**：FFprobe、哈希、可解码抽样、时长偏差。

## 4. 安全文件探测

- 先检查大小、配额、分片完整性和头部魔数；再调用 FFprobe。
- 使用 `-v error -print_format json -show_format -show_streams` 的显式参数。
- 不调用 shell；在 Windows/Linux 都使用参数数组启动子进程。
- 设置 CPU 时间、墙钟、最大输出字节、最大并发和临时目录配额。
- FFmpeg 输入使用 `file` 协议白名单，禁用网络协议；用户不可指定 URL。
- 文件名不是路径的一部分；原始名称只进入数据库显示字段。
- 探测失败将 Asset 置为 `QUARANTINED/FAILED`，不删除用户上传会话记录。

## 5. 原始、代理与派生对象

### Key 设计

```text
projects/{project_uuid}/assets/{asset_uuid}/original/{blob_uuid}
projects/{project_uuid}/assets/{asset_uuid}/proxy/{producer_hash}
projects/{project_uuid}/assets/{asset_uuid}/thumb/{producer_hash}
projects/{project_uuid}/features/{feature_uuid}
projects/{project_uuid}/exports/{render_uuid}/{file_uuid}.mp4
```

Key 只由服务端生成。`project_uuid`、`asset_uuid` 使用 UUID 规范格式；不允许 `..`、反斜杠、控制字符或用户原名。

### 内容哈希

- 完整文件按流计算 SHA-256，不全部读入内存。
- 原始和输出对象提交前必须哈希。
- 派生对象保存 `producer_version` 与 `parameters_hash`，形成可重算缓存键。

## 6. 代理规格候选

| 项 | 候选 |
| --- | --- |
| 容器/视频 | MP4、H.264、yuv420p |
| 分辨率 | 最长边 720/960 像素，保持显示方向比例 |
| 帧率 | 原始时间映射到固定 30 fps 候选，VFR 修复后播放 |
| 音频 | AAC 48 kHz，单/双声道 |
| 用途 | 特征/分析/轻量预览；不直接作为最终画质 |
| 解码 | CPU 基准，硬件加速只在明确兼容矩阵下启用 |

代理必须能映射回原始 Asset 的 PTS。若重新采样/变速，映射关系写入派生元数据，不能默认 1 秒对 1 秒。

## 7. 横竖屏、裁剪与填充

canonical 时间线不把像素旋转藏在每个 clip 中；渲染器按媒体显示矩阵、用户画幅和 `fill_mode` 生成统一坐标：

- `FIT`：完整画面，必要时黑/模糊背景填充。
- `CROP`：填满输出并居中裁剪。
- `PAD`：按明确背景色和位置加边。
- 旋转先归一化到显示方向，再执行裁剪。
- 多段分辨率/比例不同允许，渲染阶段统一缩放和像素格式。

Android Media3 近似预览需使用同样的计算规则；Phase 11 对若干真实样例做像素/视口对比。

## 8. 音频与字幕

- 目标输出 AAC、48 kHz、立体声候选；无音轨时生成静音轨道或明确无音轨。
- 原声、背景声和多轨混合的增益以毫贝/整数毫单位表达，避免平台浮点漂移。
- 只有时间线上显式相邻的主视频片段可以共享合法转场重叠；非相邻片段不得直接转场或重叠。转场使用相邻两侧画面，可能改变锁定镜头的可见边缘。
- 基础转场若包含视频/音频交叉淡化，输出时长按实际相邻重叠扣减；规划器、canonical 时间线和 ffprobe 校验使用同一算法。
- 字幕用独立轨道保存开始/结束微秒、文本、样式 ID；渲染为 H.264 兼容的烧录字幕或可选的封装字幕，首版选择需 Phase 02/11 验证。
- 文本渲染需处理中文字体许可，禁止把系统字体二进制提交到仓库前未经审查。

## 9. 渲染策略

### 两阶段候选

1. **逐 clip 中间文件**：统一编码/音频/画幅；便于缓存、取消和分段重试。
2. **拼接/转场/字幕/最终音频**：使用 FFmpeg filter graph 或 concat demuxer；首版对 VFR/音轨差异大的素材优先转码统一参数。

不允许把一个未经校验的用户 filter 字符串直接放入命令。所有滤镜由白名单构造器生成。

### 输出 profile

```json
{
  "container": "mp4",
  "video_codec": "h264",
  "pixel_format": "yuv420p",
  "audio_codec": "aac",
  "profiles": [
    {"name": "1080p", "width": 1920, "height": 1080},
    {"name": "720p", "width": 1280, "height": 720},
    {"name": "480p", "width": 854, "height": 480}
  ]
}
```

竖屏交换宽高；实际值按画幅和偶数像素规则计算。H.264 编码器名称、码率、preset 和 thread 由构建探测结果选定，Phase 00 不写死未验证参数。

## 10. 进度、取消与恢复

- FFmpeg 的 `-progress pipe:1` 输出用于粗粒度进度；总时长来自 canonical 时间线而不是猜测。
- 数据库中进度更新限频，避免每个帧写 MySQL。
- 取消设置作业状态 `CANCEL_REQUESTED`，Worker 每 N 秒检查 token/状态，向 FFmpeg 子进程发送终止，并在检查点清理暂存。
- 重启后：
  - 已提交片段缓存可复用；
  - 未提交暂存标记 orphan；
  - 任务由租约过期回收；
  - 已完成输出在专用校验前不标记成功。

## 11. 输出完整性检查

必须检查：

1. 文件存在且非零；
2. 容器可识别；
3. 至少一条视频流；
4. 若有音频需求，存在可解码音频流；
5. 实际时长与 canonical 时间线差异在定义容差内；
6. 随机/关键点 seek 可解码候选；
7. `ffprobe` 摘要与 SHA-256 写入 `export_files`；
8. 不符合任一硬条件时状态 `INVALID`，保留诊断但不提供下载。

Phase 02/11 用真实样例确定时长和帧精度容差，不能现在宣称达到某精度。

## 12. Media3 与服务端一致性

| 层 | Android Media3 | 服务端 FFmpeg |
| --- | --- | --- |
| 输入 | canonical timeline + 授权媒体 | 同一 timeline version |
| 时间 | 微秒/源 PTS 映射 | 相同映射 |
| 画幅 | 统一 fill/rotate 规则 | 同一白名单滤镜 |
| 音频 | 播放器混音近似 | 最终准确混音 |
| 转场 | 现实时渲染能力近似 | 最终逐帧渲染 |
| 输出 | 预览，不承诺字节一致 | 校验后的 MP4 |

产品文案必须把即时预览标成近似，服务端 render preview 或导出才代表最终结果。

## 13. 并发和资源限制

- 每 Worker 可配置最大 FFmpeg 并发，默认不根据 CPU 核心数盲目放大。
- 大文件处理流式进行；转码作业设临时空间预检。
- 低优先级上传/代理任务不与用户主动导出竞争无上限资源。
- Worker 设置单任务墙钟、内存/CPU 配额、子进程组清理和最大重试。
- 多个 Worker 共享同一本地卷时，不允许同时写同一最终对象 Key；所有写入唯一暂存 ID。
- 使用对象存储后可重新评估分片与生命周期策略。

## 14. FFmpeg 许可与构建

FFmpeg 官方说明其基础许可为 LGPL 2.1+，启用 `--enable-gpl` 等组件后为 GPL。首版候选构建应由项目自行记录：

- 完整 `./configure` 参数；
- 启用/禁用编码器；
- 动态/静态链接方式；
- 对应源代码和许可证文本；
- H.264/AAC 相关专利/分发义务；
- 在 Android/桌面/服务器上的分发组合。

Windows 开发环境当前使用 Gyan.dev FFmpeg 9.1 GPLv3 静态构建，只允许内部研发、测试和算法验证。未完成 source offer、对应源码、许可声明和编解码器专利审查前，不能将 FFmpeg 二进制或安装包用于公开 Release。详见 [ADR-006](adr/006-media-toolchain.md)。

## 15. 验证矩阵

| 样本 | 必须验证 |
| --- | --- |
| MP4 + H.264 + AAC | 探测、裁剪、拼接、音频、导出 |
| MOV + HEVC | 解码能力/许可、旋转、代理、导出 |
| VFR | 源 PTS 区间映射、总时长 |
| 无音轨 | 不生成虚假音频证据、输出行为 |
| 旋转 90° | 显示方向、画幅、Android/服务端一致 |
| HDR | SDR tone-map 或明确不支持 |
| 损坏上传 | 哈希/探测隔离，不进入 READY |
| 大文件 | 流式内存、取消、临时空间 |
| 多分辨率/比例 | FIT/CROP/PAD、转场、拼接 |

Phase 02 通过真实样例测试前，所有格式支持状态均为候选。

## 16. Phase 02.1 已实现边界

已实现：

- manifest 授权门禁与排除记录；
- 项目级 scope、内容寻址物理对象、逻辑素材和导入运行记录；
- 流式复制、SHA-256、临时文件、原子硬链接、大小/配额/最低磁盘检查；
- 锁定 FFprobe/FFmpeg 的数组式进程调用、超时、输出上限和进程树清理；
- MP4/MOV 品牌识别、视频/音频流解析、Rotation、CFR/VFR、HDR 状态；
- 视频及所有现有音轨完整解码；
- 幂等导入、并发锁、数据库事务失败和只读一致性检查；
- Windows PowerShell 5.1 CLI 包装和本机只读 API。

尚未实现：

- 缩略图、代理、裁剪、拼接和导出；
- HTTP 上传；
- Worker 媒体任务租约；
- 正式用户/项目权限；
- HDR 转换；
- 自动孤儿回收。

上述内容是 Phase 02.1 归档时的边界；不得被解释为当时已完成，也不得据此跳过阶段验收。Phase 02.2 的缩略图和代理已另行实现，其他未实现项继续保留。

## Phase 02.2

本机同步派生服务复用 Phase 02.1 的 `MediaToolRunner`、`MediaProbe`、`MediaValidation` 和 `MediaStorage`，没有复制 FFmpeg 进程启动或安全参数逻辑。

```text
授权原件
  -> 校验 scope/READY/摘要/截止时间/当前 manifest
  -> 计算处理指纹并检查 MySQL 派生记录
  -> GENERATING：temp 暂存、FFmpeg、JPEG/H.264 输出
  -> VALIDATED：FFprobe、全流解码、方向/尺寸/帧时间/音频检查
  -> PUBLISHED：硬链接到 thumbnails/proxies，写派生元数据
  -> CACHE_HIT：相同请求复用并重新校验永久文件
```

主要错误码：`SOURCE_NOT_READY`、`SOURCE_INTEGRITY_FAILED`、`AUTHORIZATION_EXPIRED`、`DERIVATIVE_AUTHORIZATION_REQUIRED`、`UNSUPPORTED_DISPLAY_TRANSFORM`、`DISPLAY_ASPECT_UNREPRESENTABLE`、`THUMBNAIL_TIME_OUTSIDE_VIDEO`、`FRAME_TIMELINE_LIMIT`、`FRAME_PTS_AMBIGUOUS`、`HDR_DERIVATIVE_UNSUPPORTED`、`WIDE_GAMUT_PREVIEW_UNSUPPORTED`、`AUDIO_LAYOUT_UNSUPPORTED`、`DERIVATIVE_TIMEOUT`、`PROXY_FRAME_COUNT_MISMATCH`、`PROXY_PTS_DRIFT`、`PROXY_AUDIO_DRIFT`、`DERIVATIVE_INTEGRITY_FAILED`。

缩略图和代理的精确规则、权限及 Range 查询见[缩略图指南](development/media-thumbnail-guide.md)、[代理指南](development/media-proxy-guide.md)和 [ADR-009](adr/009-derivative-time-and-colour.md)。裁剪、拼接、导出、异步 Worker 和语义关键帧仍不在本阶段。

## Phase 02.3

正式剪辑流程：

```text
EditPlan JSON
  -> schema/路径/资源大小校验
  -> 同 scope 原件、授权、文件哈希、流与真实显示 PTS 检查
  -> 全局 CFR 帧网格与逐片段映射
  -> 暂存 filtergraph：解码选帧、旋转/SAR/FIT、音轨标准化/补静音、顺序拼接
  -> H.264/AAC MP4
  -> FFprobe + 视频/音频完整解码 + 帧数/画布/采样数/时长检查
  -> 原子发布 exports/
  -> MySQL 计划、渲染记录与片段映射
```

正式成片始终读取原件，不使用 Proxy 360。阶段实现单主视频轨道、基础原声、硬切换和 FIT；同步 CLI 与只读本机 API 共用服务。精确时间策略、音视频边界和性能限制见[精确渲染文档](development/exact-render.md)和[渲染指南](development/render-guide.md)。

## Phase 07 自动成片

```text
MediaAsset + CreationIntent + Music IDs
  -> AUTO_EDIT 父任务
  -> 多模态分析子任务
  -> CoAlign
  -> EventGraph/v2
  -> StoryOpt/v0.2
  -> StoryTimeline/v1
  -> StoryRenderPlan/v1
  -> STORY_RENDER 子任务
  -> 暂存 FFmpeg filtergraph
  -> FFprobe + 视频/音频完整解码 + 帧数/采样数
  -> 原子发布 exports/
  -> 本机 API/UI Range 播放与下载
```

父任务只持久化阶段和子任务身份，子任务未完成时释放 Worker 租约。创作要求变化
重新执行 StoryOpt；上游结果在当前授权、来源摘要、特征和配置一致时可复用。

执行计划把每个片段裁剪到实际输出帧网格，统一旋转/SAR/FIT/CFR 后执行硬切、
`xfade` 叠化或 `fadeblack`。音轨独立裁剪为 AAC 48 kHz stereo；无源音轨时
补静音，有音乐时应用音量、淡入淡出、sidechain ducking 和 limiter。字幕从
授权 ASR 源区间映射为输出时间，ASS 文本转义并使用已审查字体。

发布和读取重新验证来源、分析授权、ASR、音乐清单、StoryOpt、RenderPlan 和
输出 SHA-256。音乐撤回后成片 API 拒绝新读取。Phase 07 仅提供横竖 720p 和
批准的基础效果；Android Media3、生产级渲染、复杂效果和正式分享仍属后续阶段。

## Phase 07.1 成片质量增强

Phase 07.1 在相同媒体管线上增加：

- 风格最小时长和目标镜头长度；
- 内容价值、信息密度、连续性、低价值与突兀切换信号；
- 故事节拍和轻快/舒缓节奏曲线；
- 真实叠化、淡黑、增强调色、数字推拉和片头/章节/收尾文字；
- 项目自有音乐、BPM/节拍/能量分析和统一响度；
- 黑场、冻结、极短镜头、响度和完整解码质量报告。

渲染仍使用锁定 FFmpeg、固定参数数组、临时文件、完整音视频验证和原子发布。
质量报告只用于工程检查，最终观看结论必须由负责人真实填写。
