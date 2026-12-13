# MVP-02.1 现有算法与工程能力盘点

日期：2026-12-13
基线：`a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`
分支：`feature/mvp-02.1-multimodal-understanding`
范围：单视频本地分析、结构化语义、持久化与工作台展示所需能力。

> 本报告只记录源码、契约与真实测试确认的能力。文档声称但源码不存在的功能，一律记为缺口。

> **2026-12-13 R1 修订。** 初版把审计范围收窄到“单视频工作台所需能力”，只详细检查了
> `.tools/phase-03-5-cosense` 实验与 `workbench`，没有逐项展开 `algorithms/src/*` 自主算法和
> Phase 03.6 Worker/API。这个写法容易被误读为“Phase 03 自主算法不存在”。事实上
> CoShot/CoKey/CoQuality/CoAudio/CoSense 均有正式源码、契约、真实测试和 Phase 03.6
> Worker/MySQL/API 集成；它们只是**不在当前 Node 工作台的直接调用路径上**。本次修订补充
> 第 7 节，保留初版结论中仍然成立的部分，并显式区分“算法存在”“已被生产后端集成”
> “可被当前工作台直接调用”三个不同事实。

## 1. 结论

Phase 03 留下了三类可复用资产：

1. `algorithms/src/` 的自主算法包：CoShot（含 v0.2.3 融合解释）、CoKey、CoQuality、CoAudio、CoSense。它们有版本化契约、冻结配置、真实测试与 Phase 03 分阶段证据，**不是实验占位代码**。
2. `backend/src/coframe_backend/analysis/` 的 Phase 03.6 生产编排：统一分析任务、Worker、MySQL 8.x 特征版本、派生对象、缓存、原子发布、授权撤回和本地 API。状态为 `OWNER_REVIEW_REQUIRED`，Phase 03.7 未授权。
3. `.tools/phase-03-5-cosense` 的离线实验链路与 `workbench` 工程底座：MobileNetV2/whisper.cpp 实验产物、项目存储、文件锁、恢复、时间线与命令协议可复用；但 Phase 03 的 Python 算法不在 `workbench` 的正式运行路径中。

MVP-02.1 因此没有重写 Phase 03 已有能力，而是新增了 `workbench/src/understanding/` 作为**单视频、本地优先的原型路径**：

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
- 原 R00.2.5 的 312 项测试全部保留；MVP-02.1 新增 33 项理解测试，完整套件 345 项。
- R1 再新增 37 项安全/契约测试，完整套件 382 项（0 fail、0 skip、exit 0）。

## 6. 证据

- 测试：`workbench/tests/understanding-*.test.mjs`，70 项（33 项 MVP-02.1 + 37 项 R1）；
  R1 定向 70/70 PASS，完整套件 382/382 PASS。
- 冒烟：`.tools/mvp-02.1/local-smoke/`（真实 FFmpeg 生成 MP4 的本地分析）。
- 视觉：`.tools/mvp-02.1/understanding-ui-with-freecut.png`。
- 完整套件日志：`.tools/mvp-02.1/logs/full-suite-final.log`（MVP-02.1，345/345）；
  `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`（R1，382/382）。
- 模型政策：`docs/coframe-v2/third-party-compliance.md`（LFM `POLICY_REVIEW_REQUIRED`）。

## 7. R1 补充：Phase 03 自主算法与 Phase 03.6 后端复用审计

### 7.1 结论先行

| 问题 | 事实 |
| --- | --- |
| 已有算法是否真实存在 | 是。`algorithms/src/{coshot,coshot_explain,coshot_explain_v023,cokey,coquality,coaudio,cosense}` 均有正式 Python 源码与 Pydantic 契约，不是空壳 |
| 是否有真实测试 | 是。仓库根 `tests/` 有 19 个 `test_coshot*/cokey/coquality/coaudio/cosense` 测试文件；Phase 03.6 另有 `backend/tests/test_analysis_contracts.py`、`test_phase036_mysql.py`，全仓非 MySQL 587 通过、1 跳过 |
| 是否有真实数据证据 | 是。`.tools/phase-03-{1-2-4,2-cokey,3-coquality,4-coaudio,5-cosense,6-integration}` 均存在（772/1005/760/527/2368/444 个文件）；含冻结配置、JUnit、结果 JSON、真实公开/受控素材与 30 分钟 54,000 帧性能记录 |
| 是否能被当前 workbench 直接调用 | **否**。workbench 是 Node ESM；算法是 Python 包，依赖 numpy/OpenCV/pydantic/契约包，且入口要求 `FrameSample`/PCM 块/授权快照。没有现成 CLI/JSON 协议供 Node 调用 |
| 是否需要 Python 适配器 | 单视频原型**需要**一个薄适配器（子进程 + 版本化 JSON），但本轮不开发；Phase 03.6 生产路径不需要额外适配器，它已经是 Python 内部调用 |
| 是否需要 Worker/API | 单视频、本地原型**不需要**；多素材、并发、缓存、撤回、跨项目检索需要，后者已由 Phase 03.6 实现，但依赖 MySQL/FastAPI/Worker，不能当作 workbench 内置能力 |
| 复用成本 | CoShot 中；CoKey/CoQuality/CoAudio 中高（需要精确帧/PCM 解码与时间基）；CoSense 高（模型权重、ASR、隐私）；整套 Phase 03.6 后端最高（MySQL、迁移、TaskService、对象存储、授权） |
| FFmpeg 简化实现定位 | 当前 workbench 的 FFmpeg 场景切分/中点关键帧/单帧质量/音频统计是**可用的单机原型路径**，不是自主算法的替代品，也不宣称等价精度 |
| 后续是否保留双路径 | **保留**。R1 不迁移后端；MVP-03 再评估“轻量本地路径 + Python/Worker 生产路径”的统一适配层 |

### 7.2 逐包事实

#### CoShot

- 源码：`algorithms/src/coshot/detector.py`（`coframe.coshot/v0.1`）、`coshot_explain/`（v0.2.2）、
  `coshot_explain_v023/`（v0.2.3）；冻结配置 `evaluation/configs/coshot/phase03124-final.json`。
- 能力：候选提出、双侧状态验证、闪光/遮挡/运动/渐变解释、镜头区间构造；不是简单阈值。
- 测试/证据：`tests/test_coshot_*.py`；`.tools/phase-03-1-2-4/` 有真实 30 分钟、54,000 帧性能与取消/失败原子性证据；
  阶段报告 `docs/acceptance/phase-03-1-2-4-report.md`、设备复核报告同目录。
- 生产集成：Phase 03.6 `backend/src/coframe_backend/analysis/pipeline.py` 调用
  `coshot_explain_v023.fusion.EvidenceFusion` 与 `build_shot_intervals`。
- workbench 直接调用：否；当前用 FFmpeg `select=gt(scene,0.32)` 做轻量切分。

#### CoKey

- 源码：`algorithms/src/cokey/{selector,features,contracts}.py`；契约 `coframe.cokey/v0.1.1`；
  冻结配置 `evaluation/configs/cokey/frozen-v0.1.1.json`、`frozen-v0.1.1-quality-link.json`。
- 能力：预算约束的代表帧选择、内容覆盖/质量/时间/多样性、显式 `PARTIAL` 与未覆盖原因。
- 测试/证据：`tests/test_cokey.py`、`test_cokey_integration.py`；`.tools/phase-03-2-cokey/` 有真实运行、可视复核与 JUnit；
  报告 `docs/acceptance/phase-03-2-report.md`。
- 生产集成：Phase 03.6 Worker；缓存局部失效中 CoKey 仍会重算（已如实登记）。
- workbench 直接调用：否；当前每个镜头中点取一张 JPEG。

#### CoQuality

- 源码：`algorithms/src/coquality/{core,features,contracts,cokey_adapter}.py`；契约
  `coframe.coquality/v0.1.1`；冻结配置 `evaluation/configs/coquality/frozen-v0.1.1.json`。
- 能力：清晰度、曝光、运动、冻结、遮挡、时序风险、质量窗口与不确定区间；不是单帧阈值。
- 测试/证据：`tests/test_coquality.py`、`test_coquality_integration.py`；`.tools/phase-03-3-coquality/` 有自然素材与
  entry-repair 证据；报告 `docs/acceptance/phase-03-3-report.md`、`phase-03-3-entry-repair-report.md`。
- 生产集成：Phase 03.6 Worker/MySQL/API 的质量窗口。
- workbench 直接调用：否；当前是单帧亮度/对比度/锐度/色度统计。

#### CoAudio

- 源码：`algorithms/src/coaudio/{core,features,fingerprint,matching,baselines,contracts}.py`；契约
  `coframe.coaudio/v0.1.1`；冻结配置 `evaluation/configs/coaudio/frozen-v011.json`。
- 能力：精确 PCM 时钟段、响度/频带/静音、指纹与匹配、边界与不可靠时间降级。
- 测试/证据：`tests/test_coaudio.py`；`.tools/phase-03-4-coaudio/` 有 R4 与 entry-repair 运行/验证；
  报告 `docs/acceptance/phase-03-4-report.md`、`phase-03-5-coaudio-entry-repair.md`。
- 生产集成：Phase 03.6 Worker/MySQL/API 的音频特征与指纹。
- workbench 直接调用：否；当前用 FFmpeg `silencedetect`/`volumedetect` 做摘要。

#### CoSense

- 源码：`algorithms/src/cosense/{visual,speech,contracts}.py`，版本 `coframe.cosense/v0.1`；
  视觉 `VisualConfig`（ORB/颜色/几何一致性），语音 `SpeechGrant` 与窗口映射。
- 模型适配：`evaluation/src/coframe_evaluation/cosense/models.py` 的 `LocalVision`（MobileNetV2）与
  `LocalWhisper`（whisper.cpp）适配器；模型权重/标签摘要参与缓存身份。
- 测试/证据：`tests/test_cosense.py`；`.tools/phase-03-5-cosense/` 有 2368 个文件（ASR 三轮、模型冻结、结构化输出）；
  报告 `docs/acceptance/phase-03-5-report.md`、`phase-03-5-model-review.md`。
- 生产集成：Phase 03.6 Worker；ASR `PARTIAL`、1 个真实转写段；无音轨返回 `UNAVAILABLE/NO_AUDIO`。
- workbench 直接调用：否；当前语义为 `not_run`，没有把 MobileNetV2 标签伪装成叙事理解。

### 7.3 Phase 03.6 Worker 与 API

- 代码：`backend/src/coframe_backend/analysis/`（`pipeline.py`、`service.py`、`repository.py`、`api.py`、
  `grants.py`、`cache.py`、`decoder.py`、`objects.py`、`access.py`）。
- 能力：统一任务提交、Worker 认领/租约/心跳、MySQL 8.x 版本索引、派生对象、模块级缓存、原子发布、
  基础授权撤回、本地只读 API（详情/镜头/关键帧/质量/音频/语义/转写/特征包/指纹）。
- 证据：`docs/acceptance/phase-03-6-status.json`（`OWNER_REVIEW_REQUIRED`，MySQL 8.0.46，迁移 `0006_phase036`，
  4 个发布运行/4 个成功任务；API 全 200；缓存局部失效；撤回计数）；`phase-03-6-report.md`；
  `.tools/phase-03-6-integration/` 444 个文件。
- 测试：全仓非 MySQL 587 通过/1 跳过/0 失败，Phase 03.6 真实闭环 1 通过，合计 624 项 623 通过/1 跳过。
- 阶段状态：`PHASE_03_6_STATUS=OWNER_REVIEW_REQUIRED`，`PHASE_03_7_AUTHORIZATION=NOT_GRANTED`。
  **不得**把工程闭环写成阶段 PASS，也不得把 Phase 03.6 后端整体迁入当前工作台。
- workbench 直接调用：否；它需要 MySQL、Alembic 迁移、FastAPI 应用、TaskService、授权快照与对象存储，
  当前 R1 没有启动这些依赖，也没有把其 API 当作 workbench 内置 API。

### 7.4 Phase 03.5 ASR

- 运行链路：`evaluation/src/coframe_evaluation/cosense/models.py` 的 `LocalWhisper` 调用
  whisper.cpp v1.9.5 + `ggml-tiny-q5_1.bin`；结构化 JSON、窗口失败、部分成功、进程资源限制、
  环境清理、模型摘要复验。
- 证据：`.tools/phase-03-5-cosense/{asr-final,asr-r1,asr-r2}` 有真实中文转写与指标；
  Phase 03.6 真实闭环为 `PARTIAL`、1 个转写段；`docs/acceptance/phase-03-5-report.md`。
- 限制：模型小、中文泛化 CER 与独立时间戳真值未验证；不是产品级转写；当前 workbench
  `audioSummary.asr.status` 固定 `not_run`。
- 结论：ASR **存在且真实运行过**，但只能经 Python 适配器/Phase 03.6 Worker 使用；本轮不接入。

### 7.5 复用成本与架构决策

| 路径 | 复用方式 | 成本 | 本轮决策 |
| --- | --- | --- | --- |
| 直接 Node 调用算法 | 不可行（Python 包/帧与 PCM 输入/契约依赖） | — | 不采用 |
| 薄 Python 子进程适配器 | 单视频 `FrameSample`/PCM → 版本化 JSON | 中；需协议、错误映射、依赖固定、取消/超时 | 不在 R1 开发；MVP-03 评估 |
| 复用 Phase 03.6 API | HTTP 客户端调用现有任务/结果 API | 高；需 MySQL/FastAPI/Worker/授权/迁移 | 不迁移；保持后端独立 |
| 保留 workbench FFmpeg 轻量路径 | 场景切分/中点帧/单帧质量/音频摘要 | 低；已可用 | **保留**，作为原型与离线兜底 |
| 双路径并存 | 轻量路径快速可用，生产路径按需切换 | 中；需统一 `AnalysisBundle` 适配与证据标识 | **采用**；MVP-03 再统一，不在 R1 硬接 |

**架构决定（本轮）：**

1. 不把 Phase 03.6 后端整体迁入 `workbench`，不新增 MySQL/FastAPI/Worker 依赖。
2. 不把 CoShot/CoKey/CoQuality/CoAudio/CoSense 说成“不存在”；它们是独立自主算法资产，
   当前只是没有接入 Node 工作台。
3. 当前 FFmpeg 简化实现明确标注为“原型路径”，不得宣称与自主算法等价。
4. 保留双路径：workbench 轻量路径继续可用；Phase 03.6 生产路径保持独立、可审计、可撤回。
5. 后续若接入，优先做**版本化 JSON 适配层**，不改算法包内部、不读 MySQL/FastAPI 配置、
   不把用户文件路径传入算法包；真实模型外发仍需负责人逐次授权。
