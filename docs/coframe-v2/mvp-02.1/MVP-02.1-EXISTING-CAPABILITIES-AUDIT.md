# MVP-02.1 现有算法与工程能力盘点

日期：2026-12-13
基线：`a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`
分支：`feature/mvp-02.1-multimodal-understanding`
范围：单视频本地分析、结构化语义、持久化与工作台展示所需能力。

> 本报告只记录源码、契约与真实测试确认的能力。文档声称但源码不存在的功能，一律记为缺口。

## 1. 结论

Phase 03 留下了两类可复用资产：

1. `.tools/phase-03-5-cosense` 的 CoSense 实验链路：MobileNetV2 图像嵌入、ImageNet 标签、whisper.cpp 中文 ASR、镜头/特征 JSONL。它是离线实验产物，未接入 CoFrame 工作台，也未形成版本化语义契约。
2. 现有 FreeCut 工作台与 `workbench` 的工程底座：项目存储、文件锁、恢复、时间线与命令协议均可复用，但 Phase 03 的视觉/ASR 代码不在 `workbench` 的正式运行路径中。

MVP-02.1 因此没有重写 Phase 03 已有能力，而是新增了 `workbench/src/understanding/`：

- 复用 FFmpeg/FFprobe 工具解析与安全进程调用方式；
- 复用项目目录、原子写、哈希与文件锁约定；
- 新增镜头边界、关键帧、质量、音频统计、契约、Provider、持久化、只读服务；
- 不修改 FreeCut 上游、`CoFrameTimeline/v1`、`EditCommand/v1` 或 `edit-state.json`。

真实语义模型没有接入。仓库内没有负责人批准的供应商/模型配置，唯一相关的 `LFM2.5-VL-450M-ONNX` 仍是 `POLICY_REVIEW_REQUIRED`；因此 MVP-02.1-D 停在门禁处，未伪造模型结果。

## 2. 逐项盘点

### 2.1 镜头边界检测

- 源码：`workbench/src/understanding/ffmpeg.mjs:246`（`detectShotCuts`）、`workbench/src/understanding/ffmpeg.mjs:255`（`select=gt(scene\,0.32),showinfo`）。
- 实现：对完整视频运行 FFmpeg 场景分数滤镜，解析 `showinfo` 的 `pts_time`，把切点转成毫秒；无切点时返回覆盖全片的单镜头；末尾不足 1 帧的区间并入前一镜头。
- 输入：本地 MP4 路径、时长、可取消 `AbortSignal`。
- 输出：`[{ shotId: "shot-0001", startMs, endMs }]`。
- 算法：FFmpeg 场景变化分数，阈值固定 `0.32`；不是自研模型。
- 测试：`understanding-local.test.mjs` 的真实多切点 MP4 用例验证“多镜头、连续、边界不越界”；真实 3 秒单镜头冒烟验证单镜头路径。
- 工作台：已展示镜头数与每段起止时间。
- 可直接复用：是。
- 缺陷：阈值硬编码；对闪光、快速摇镜、渐变转场可能误切/漏切；没有切点置信度；没有单独的“转场类型”识别。

### 2.2 关键帧提取

- 源码：`workbench/src/understanding/ffmpeg.mjs:294`（`extractKeyframe`）、`workbench/src/understanding/media-analyzer.mjs:280`（每镜头中点取帧）。
- 实现：取镜头时间中点，FFmpeg 输出单张 JPEG，限制宽度 640，保留原始宽高比；输出文件必须位于分析目录内。
- 输入：源视频、镜头中点毫秒、输出路径。
- 输出：JPEG 文件、字节数、SHA-256、相对路径。
- 算法：中点采样，不是内容显著性选帧。
- 测试：真实 MP4 验证每镜头有关键帧、文件存在且哈希稳定；路径逃逸在契约测试中被拒绝。
- 工作台：已展示关键帧缩略图。
- 可直接复用：是。
- 缺陷：中点帧可能落在模糊/遮挡/转场帧；没有多候选选帧与清晰度择优；没有关键帧时间戳独立字段（当前由镜头中点隐含）。

### 2.3 视频质量评价

- 源码：`workbench/src/understanding/media-analyzer.mjs:97`（`computeFrameQuality`）。
- 实现：在镜头中点解码 RGB 帧，计算亮度、对比度、Laplacian 方差锐度、色度、过曝/欠曝比例、时长，输出 0–100 分与问题标签。
- 输入：RGB24 原始帧、宽高、镜头时长。
- 输出：`{ score, brightness, contrast, sharpness, colorfulness, clippedHighlights, clippedShadows, flags }`。
- 算法：可解释的像素统计，不依赖 GPU。
- 测试：真实 MP4 断言质量对象存在、分数范围与字段类型；`too_dark`、`blurry` 等标签有真实分支，但尚无逐标签的合成帧单元测试。
- 工作台：已展示质量分、亮度、对比度、锐度与标签。
- 可直接复用：是。
- 缺陷：只取一帧，不能代表整段；阈值是经验值；没有冻结帧、黑场、重复帧、失焦区间检测。

### 2.4 无效片段检测

- 源码：`workbench/src/understanding/media-analyzer.mjs:136-152`（质量标签与扣分）。
- 实现：目前只覆盖 `too_dark`、`too_bright`、`low_contrast`、`blurry`、`short_shot`、`overexposed`、`underexposed`。
- 输入/输出：同 2.3。
- 算法：单帧阈值规则。
- 测试：质量标签分支存在；没有黑场/冻结/重复片段专项测试。
- 工作台：以质量标签展示，未提供“一键剔除”动作。
- 可直接复用：部分复用。
- 缺陷：没有黑场检测、冻结帧检测、重复镜头检测、抖动检测；不能把“疑似废片”升级为确定结论。

### 2.5 音频特征提取

- 源码：`workbench/src/understanding/ffmpeg.mjs:353`（`analyzeAudio`）、`:382`（`silencedetect=noise=-35dB:d=0.5,volumedetect`）。
- 实现：解析音频流、采样率、声道、平均/峰值 dBFS、静音区间与静音占比；无音轨返回 `hasAudio=false`。
- 输入：源视频。
- 输出：`audioSummary`（编码、采样率、声道、平均/峰值音量、静音区间、静音占比、ASR 状态）。
- 算法：FFmpeg 音频滤镜统计。
- 测试：有声 MP4 与无音轨 MP4 均有真实用例。
- 工作台：已展示音轨与响度/静音摘要。
- 可直接复用：是。
- 缺陷：没有语音/音乐/环境声分类；没有节拍、情绪、响度标准化（LUFS）。

### 2.6 ASR

- 源码/资产：`.tools/phase-03-5-cosense/asr-final/`、`asr-r1/`、`asr-r2/`（真实中文测试转写与指标）；`.tools/phase-03-5-cosense/models/whisper-v195-win-x64/`、`ggml-tiny-q5_1.bin`、`whisper.cpp-1.9.5/`。
- 实现：Phase 03 的 whisper.cpp 离线实验链路有真实中文 WAV 转写结果与指标，但没有接入 `workbench` 的正式分析服务。
- 输入/输出：WAV/音频 → 文本与时间戳（实验格式），未映射到 `CoFrameClipUnderstanding/v1`。
- 算法：whisper.cpp tiny q5_1。
- 测试：Phase 03 实验有转写与指标文件；MVP-02.1 没有新增 ASR 自动化测试。
- 工作台：未接入；当前 `audioSummary.asr.status` 固定为 `not_run`。
- 可直接复用：需要适配，不能直接当正式能力。
- 缺陷：模型小、中文准确率有限；没有词级时间戳契约；没有与镜头对齐；没有隐私外发路径（本地执行）。

### 2.7 视觉语义分析

- 源码/资产：`.tools/phase-03-5-cosense/models/mobilenetv2-12.onnx`、`imagenet_classes.txt`；`engineering-final/features/*.jsonl`、`semantic/*.jsonl`。
- 实现：CoSense 用 MobileNetV2 产生 1000 维图像嵌入与 ImageNet Top-5 标签，用于跨设备视觉匹配；它不是生成式视频理解，不能输出人物关系、事件、镜头语言或创作价值。
- 输入/输出：关键帧 → 嵌入向量/标签；实验 JSONL。
- 算法：MobileNetV2 + ImageNet 分类头。
- 测试：Phase 03 实验有输出；MVP-02.1 没有把它接入正式契约。
- 工作台：未接入。
- 可直接复用：可作为本地视觉特征，不足以单独满足 MVP-02.1 的 A–E 语义要求。
- 缺陷：类别只有 1000 类、无中文叙事、无时间事件、无人物身份、无置信度校准；模型许可证为 Apache-2.0（MobileNetV2），但权重来源与固定哈希仍需登记。

### 2.8 特征持久化

- 源码：`workbench/src/understanding/store.mjs:23`（`understandingRoots`）、`:46`（`saveUnderstanding`）、`:68`（`loadLatestUnderstanding`）、`:104`（`verifyUnderstandingFreshness`）、`:126`（`writeJob`）。
- 实现：按 `projects/<projectId>/coframe/understanding/<assetId>/<sourceHash>/` 保存不可变文档（`analysis.json`）与关键帧；`latest.json` 存指针；`job.json` 保存作业状态；源哈希变化时旧结果失效。
- 输入/输出：`CoFrameClipUnderstanding/v1` 文档、关键帧 JPEG、作业状态。
- 测试：保存/重载、`edit-state.json` 不变、损坏清单 fail-closed、路径遍历拒绝，共 4 项。
- 工作台：服务端读取 `latest.json` 并展示。
- 可直接复用：是。
- 缺陷：没有数据库索引、跨项目查询、清理策略；大项目会累积历史分析目录。

### 2.9 Worker 调度

- 源码：`workbench/src/understanding/service.mjs:76`（`analyzeSingleClip`）、`workbench/src/understanding/media-analyzer.mjs:204`（`analyzeClip`）。
- 实现：单进程内串行执行；每个素材一个 `job.json`，通过 `AbortSignal` 取消；进度写 job 文件；CLI 阻塞等待。
- 输入/输出：工作区、项目、素材、取消信号 → 文档 + job。
- 测试：取消、失败恢复、进度/状态；没有多任务并发队列测试。
- 工作台：展示状态。
- 可直接复用：单机原型可用。
- 缺陷：没有独立 Worker 进程/队列/重试调度；多素材并发会争抢 CPU；进程崩溃后没有自动接管。

### 2.10 视频素材 API

- 源码：`workbench/src/understanding/server.mjs:146`（`createUnderstandingServer`）；`workbench/src/understanding/cli.mjs:274`（`main`）。
- 实现：本地只读 HTTP API：`/api/config`、项目/素材列表、分析详情、关键帧；拒绝非 GET；绑定 `127.0.0.1`；CLI 提供 `analyze/show/list/provider-status/serve`。
- 输入/输出：HTTP 查询 → JSON/JPEG；CLI 参数 → JSON/文本。
- 测试：`understanding-store-server.test.mjs` 验证只读、关键帧、路径遍历与 405。
- 工作台：通过该 API 加载项目和素材。
- 可直接复用：是。
- 缺陷：没有鉴权（仅 loopback 假设）、没有分页、没有 Range 请求、没有项目写入 API。

### 2.11 工作台素材展示

- 源码：`workbench/src/understanding/web/understanding.html`、`understanding.js`、`understanding.css`。
- 实现：左侧 iframe 嵌入 FreeCut（默认 `http://127.0.0.1:5173/`），右侧只读分析面板；展示素材信息、摘要、镜头、关键帧、场景/动作/对象/镜头语言、置信度与证据；不写时间线。
- 输入/输出：`/api/*` → DOM。
- 测试：服务端测试覆盖 UI HTML/JS/CSS 与关键帧端点；真实 Chrome 截图完成视觉验收。
- 工作台：已接入为并排面板。
- 可直接复用：展示层可复用。
- 缺陷：没有把分析结果自动定位到 FreeCut 时间线；左侧 iframe 只加载 FreeCut 首页，未自动打开当前项目；没有时间线联动 API。该缺口必须由负责人决定是否允许修改 FreeCut 注入点。

## 3. 复用与不重复开发

| 能力 | 处置 | 原因 |
| --- | --- | --- |
| FFmpeg/FFprobe 调用 | 复用并加固 | 现有 `runTool` 已按参数数组调用、限制协议、可取消 |
| 项目目录/原子写 | 复用 | 与 `edit-state`、恢复、锁保持同一存储根 |
| 镜头/关键帧/质量/音频 | 新实现于 `workbench/src/understanding/` | Phase 03 没有可复用的正式生产实现；CoSense 只有实验脚本/产物 |
| MobileNetV2 特征 | 保留，不接入本轮契约 | 不能提供叙事语义；避免把分类标签伪装成视频理解 |
| whisper.cpp ASR | 保留为后续适配 | 实验链路未版本化；本轮不做伪接入 |
| FreeCut 时间线/命令 | 不修改 | 上游冻结；`CoFrameTimeline/v1`、`EditCommand/v1`、`batchEdit` 语义不得变 |
| 工作台外壳 | 复用 | 以 iframe + 只读侧栏做最小改造 |

## 4. 当前缺口（必须在验收中如实呈现）

1. **真实多模态模型未接入**：没有负责人批准的模型供应商、模型 ID、端点和外发授权；D 阶段停止。
2. **语义字段为空**：本地结果中 `description` 为 `null`，`scene.setting` / `camera.*` 为 `unknown`，`creative.*` 为 `null`；这是诚实缺省，不是模型输出。
3. **ASR 未接入**：`audioSummary.asr.status = not_run`。
4. **时间线联动未实现**：只展示源素材时间与镜头区间，没有自动定位 FreeCut 时间线，也没有修改时间线。
5. **缺少长视频/4K/极端帧率专项测试**：已覆盖常见 MP4、无音轨、竖屏、不同帧率、损坏/空文件；未覆盖 4K、VFR、超长视频。
6. **没有真实授权素材测试**：本轮只使用合成/本地生成 MP4；未发送任何用户视频或关键帧到第三方。
7. **外发授权是逐次 CLI 确认**：`--external --consent-purpose` 加环境门禁，没有持久化签名 consent 文件；这是本轮边界。

## 5. 工程基线核对

- 工作树在开发前为干净状态，HEAD 与任务书基线一致。
- `git ls-remote --heads origin` 因本机凭据不可用返回 `SEC_E_NO_CREDENTIALS`；本地 `refs/remotes/origin/*` 与 HEAD 一致，未据此声称远程核验通过。
- `.tools/freecut-upstream` 是独立工作树且有大量既有未提交修改；本轮未修改、未提交、未清理。
- 原 R00.2.5 的 312 项测试全部保留；本轮新增 33 项理解测试，完整套件 345 项。

## 6. 证据

- 测试：`workbench/tests/understanding-*.test.mjs`，33/33 PASS。
- 冒烟：`.tools/mvp-02.1/local-smoke/`（真实 FFmpeg 生成 MP4 的本地分析）。
- 视觉：`.tools/mvp-02.1/understanding-ui-with-freecut.png`。
- 完整套件日志：`.tools/mvp-02.1/logs/full-suite-final.log`（待最终重跑生成）。
- 模型政策：`docs/coframe-v2/third-party-compliance.md`（LFM `POLICY_REVIEW_REQUIRED`）。
