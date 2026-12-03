# Phase 03 技术调研与候选选型

以下链接为 2026-12-03 查询的原始论文、数据发布方、项目文档或发行元数据。官方在线文档未给独立出版年时注明版本或持续更新。能力结论来自参考资料，CPU 实跑范围见 [本轮报告](../../acceptance/phase-03-0-report.md)。

## 六类算法对照

| 领域 | 成熟方法与基线 | 手机场景局限及候选选型 |
| --- | --- | --- |
| 镜头边界 | 相邻像素差、HSV 颜色差、HSV/Y 直方图距离、边缘/结构差，固定阈值。PySceneDetect ContentDetector 用加权 HSV 像素变化，可加边缘；AdaptiveDetector 对同类得分用邻帧滚动平均形成自适应比值；ThresholdDetector 用亮度过阈值处理淡入淡出。中位数及 MAD 提供稳健局部尺度。全局稳健仿射与稀疏光流可先解释运动。TransNet V2 使用学习式时序网络，可比较硬切/渐变 | 快摇、闪光和过渡中运动会造成高差，低光和无纹理时光流易失败，同色异镜造成直方图漏检。持续镜头需要明确无切点结果，VFR 按 PTS 定义窗口和最短段。建议先固定分量 + 自适应参考，再验证真实 PTS 局部 MAD、运动残差与闪光/渐变门控。学习式保留为离线参考，先审权重和数据 |
| 代表性关键帧 | 固定间隔、镜头中点、聚类并取最接近中心原帧、质量排序、覆盖/多样性优化。经典 facility-location 类覆盖函数可用边际增益贪心 | 中点便宜但漏掉长镜变化；聚类不一定保留清晰度或源时序，质量排序容易重复。候选用时长和内容预算、可用质量、代表性和冗余显式联合；以同预算结果解释；不主张改进经典算法本身 |
| 质量及无效区间 | Laplacian 方差与梯度能量、分位亮度及暗亮像素比、光流/轨迹与补偿、blackdetect、freezedetect、低纹理或遮挡候选及时间滞回 | 夜景与黑场、静止与冻结、主动移动与抖动、艺术模糊与失焦有可观测重叠。候选保留组成指标和不可判，限制自动化为建议无效区间。结合场景和连续边界条件做对照 |
| 音频 | FFmpeg PCM、重采样、STFT、谱能量及过零，星座时频极大值、锚/目标配对编码；静音、谱噪声、低信息量检测 | 多手机的 AGC、降噪、混响、混音、不一致编码延迟及周期机械噪声让相同事件出现共同或伪重复峰。采用白化、配额与周期拒绝，时间指纹全程绑定局部 PTS 和 PCM 样本。局部指纹的配对是公开方法，候选只针对手机媒资做组合适配 |
| 传统视觉 | 颜色直方图与感知哈希粗排；ORB 的方向、尺度和二进制描述子；稀疏光流与空间关系；鲁棒几何校验；向量归一和余弦检索 | 相似布景、文字和人群重复会造成假相似。跨设备曝光与大视差下 pHash/ORB 可能不足。候选以低成本双层检索、相同模型版本空间与上限控制保存证据，避免把特征匹配解释为同事件或全局时间 |
| 语义与 ASR | CLIP 对比式图文编码、MobileCLIP-S0 轻量候选、Chinese-CLIP 中文参考，采用 ONNX 或受控本地运行时；Whisper tiny 多语言本地转写候选 | 轻量模型需要同时通过复现、中文检索/转写质量、权重许可、推理资源门槛。传统视觉和局部音频应独立可用。主体限对象/场景、匿名聚类与授权标签。模型没有加载或无语音时用状态表达 |

## 模型来源、许可和 CPU 适配

文件大小为发布方页面的文件规格，运行内存必须在 03.5 记录本机冷载入、单 batch 峰值和并发。候选筛选预算可设为模型分支额外峰值工作集 ≤1 GiB，模型对象 ≤512 MiB，超限只允许作为经批准的离线比对。权重和训练数据许可独立审查。

| 候选 | 权重来源和大小 | 许可及产品判断 | CPU、联网及中文 |
| --- | --- | --- | --- |
| OpenAI CLIP ViT-B/32 | OpenAI loader 给出 `.pt` URL 和内置校验摘要。独立 Transformers 发布形式约 605 MB，不能将该大小和原 `.pt` 当作同一格式或同一 SHA | 仓库源码 MIT。模型卡与官方权重可下载，拟采用的权重形式及再分发条款仍需核对，训练数据权利独立。基线研究摄入，暂不打包 | 官方代码可 CPU 推理，下载与本地推理分开。向 ORT 导出需核对预处理与算子，中文图文效果未实测，主要作为英文原型参考 |
| Apple MobileCLIP-S0 | Apple 官方 S0 checkpoint 列为 216 MB；冻结 release/revision 并校验发布物 | 代码 MIT，权重 Apple ML Research Model License，数据另有 CC BY-NC-ND。权重条款的研究范围排除产品开发/商业产品用途。研究内再分发也需协议与署名，衍生须明确标注。此处只作经许可的研究参考 | 小模型适合进行 CPU 对比，但其公开延时涉及发布方设备。离线需先取得权重；CPU/ONNX 峰值和中文能力均为 NOT_RUN |
| Chinese-CLIP ViT-B/16 | OFA-Sys 官方模型目录 `pytorch_model.bin` 约 753 MB，ViT-B/16 方案列 188M 总参数；需按 revision 和具体二进制摘要区分 | 官方代码仓库标为 MIT，权重模型卡和目录未给出可明确独立适用的再分发条款。保持权重许可待决及对照候选。训练数据逐项审查 | 针对中文图文，量化前超当前体积预算。可评估 CPU/ONNX 量化，但需要英文/中文小集复验，当前不下载执行 |
| Whisper tiny 多语言 | OpenAI 官方提供 39M 参数 tiny。whisper.cpp 文档给出 GGML tiny 75 MiB、约 273 MB 内存，属于参考规格；转换版与原版分别锁定摘要 | OpenAI 项目明确代码和模型权重为 MIT。whisper.cpp 作为独立本地实现按其许可证审查，分发仍需保留适用通知并审核转换物来源 | 支持 CPU 和多语言，中文 CER、口音、多人噪声、时间误差和过度输出需本机盲测；获权重后可离线。可预审 tiny 或合规量化版本，模型尚未安装 |

优先实现传统特征适配器和 `UNAVAILABLE` 分支，再选明确许可、低体积的实测权重。固定模型来源、不可变 revision、格式、weight SHA-256、预处理、tokenizer/标签版、运行时和 execution provider，拒绝自动拉取和未审任意第三方代码。资产与日志不出本机，缓存命中需当前授权。适配器声明版本、许可、超时、内存上限、错误、缓存与隐私能力，并支持离线注入模型。

| 运行依赖 | 兼容性证据及选择 | 本轮安装或实测 |
| --- | --- | --- |
| NumPy、SciPy | NumPy 与 SciPy 均发布 CPython 3.12 Windows x64 wheel，BSD-3-Clause 及具体 wheel 第三方通知需复核。NUMPY FFT 先行，SciPy 用在确有 STFT 或稳健信号 API 需求时；审查 ABI、BLAS 线程和 NumPy 版本区间 | 未安装。实验使用 Python 标准库和锁定 FFmpeg，无 ndarray 或 SciPy 实跑 |
| OpenCV headless | 发行方有 Windows x64 abi3 wheel，Apache 2.0 代码与 wheel 内第三方许可分别核对。选择经过审查的兼容发行，不与其他 cv2 wheel 同时安装，解码仍走锁定 FFmpeg | 未安装，ORB/光流未实跑 |
| ONNX Runtime CPU | 官方有 CPU 包，PyPI 示例 1.23.2 含 cp312 win_amd64。安装说明明确 Windows C++ 运行库条件；MIT 及运行包第三方许可需复核，实测算子与 Windows 环境 | 未安装。提供者、算子、量化、CPU 内存均未实测 |

## 已获取的来源

| ID | 标题、作者或发布者、年份 | 用途 |
| --- | --- | --- |
| R1 | PySceneDetect 项目，持续更新，[Python API](https://www.scenedetect.com/api/)、[Detectors v0.7.3](https://www.scenedetect.com/docs/latest/api/detectors.html) | HSV 加权差、AdaptiveDetector、HistogramDetector、渐变基线 |
| R2 | Tomáš Souček、Jakub Lokoč，2020，[TransNet V2: An effective deep network architecture for fast shot transition detection](https://arxiv.org/abs/2008.04838)、[作者仓库](https://github.com/soCzech/TransNetV2) | 学习式对照。代码仓库标 MIT，选定模型与其数据权利单独检查 |
| R3 | NIST Dataplot，持续更新，[Median Absolute Deviation](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/mad.htm) | 稳健尺度的公式依据 |
| R4 | Nemhauser、Wolsey、Fisher，1978，[An analysis of approximations for maximizing submodular set functions—I](https://doi.org/10.1007/BF01588971) | 最大覆盖目标及贪心参照 |
| R5 | FFmpeg Project，持续更新，[ffprobe Documentation](https://www.ffmpeg.org/ffprobe.html)、[Filters Documentation](https://ffmpeg.org/ffmpeg-filters.html) | PTS、帧、音频元数据、blackdetect、freezedetect、ashowinfo |
| R6 | OpenCV 项目 4.x，持续更新，[ORB](https://docs.opencv.org/4.x/db/d95/classcv_1_1ORB.html)、[Optical Flow](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html)、[Feature Matching + Homography](https://docs.opencv.org/4.x/d1/de0/tutorial_py_feature_homography.html) | 局部特征、稀疏运动、稳健几何 |
| R7 | Said Pertuz、Domènec Puig、Miguel A. Garcia，2013，[Analysis of focus measure operators for shape-from-focus](https://researchportal.tuni.fi/fi/publications/analysis-of-focus-measure-operators-for-shape-from-focus/) | 梯度和 Laplacian 类对照，非审美依据 |
| R8 | Avery Wang，2003，[An Industrial Strength Audio Search Algorithm](https://zenodo.org/records/1416340) | 星座、峰值配对和局部相对时间 |
| R9 | OpenAI，2021 发布，[CLIP 仓库](https://github.com/openai/CLIP)、[模型卡](https://github.com/openai/CLIP/blob/main/model-card.md)、[权重校验实现](https://raw.githubusercontent.com/openai/CLIP/main/clip/clip.py)、[Transformers 文件列表](https://huggingface.co/openai/clip-vit-base-patch32/tree/main) | 模型边界、权重来源与对照体积 |
| R10 | Apple，2024，[MobileCLIP 官方实现](https://github.com/apple-aiml-research/ml-mobileclip)、[S0 文件](https://huggingface.co/apple/MobileCLIP-S0/tree/main)、[S0 权重条款](https://huggingface.co/apple/MobileCLIP-S0/blob/main/LICENSE) | CPU 候选及独立的代码、数据、权重许可 |
| R11 | An Yang 等，2022，[Chinese CLIP: Contrastive Vision-Language Pretraining in Chinese](https://arxiv.org/abs/2211.01335)、[官方仓库](https://github.com/OFA-Sys/Chinese-CLIP)、[模型文件](https://huggingface.co/OFA-Sys/chinese-clip-vit-base-patch16/tree/main) | 中文对照与发行物大小 |
| R12 | OpenAI，2022 发布，[Whisper](https://github.com/openai/whisper)；Georgi Gerganov 等，持续更新，[whisper.cpp](https://github.com/ggml-org/whisper.cpp) | 多语言 ASR、单机 CPU、模型体积和内存参考 |
| R13 | Microsoft/ONNX Runtime、NumPy Developers、SciPy Developers、OpenCV Python Wheels 发布方，持续更新，[ORT CPU 安装](https://onnxruntime.ai/docs/install/)、[ORT 1.23.2 发行元数据](https://pypi.org/project/onnxruntime/1.23.2/)、[NumPy](https://pypi.org/project/numpy/)、[SciPy](https://pypi.org/project/scipy/)、[OpenCV headless](https://pypi.org/project/opencv-python-headless/) | 候选包和操作系统 ABI |
| R14 | NumPy Developers，持续更新，[numpy.load](https://numpy.org/doc/stable/reference/generated/numpy.load.html) | 文件格式与禁止不可信 pickle |

未获取或未确认的内容包括 Chinese-CLIP 指定权重的独立再分发条款、当前 OpenAI 原始 `.pt` 精确体积、全部模型在本机的 CPU/RSS 数据。Microsoft GitHub LICENSE 页面本次打开失败，ORT 的发行声明与安装页已取得，正式锁定前仍核对源码许可文件与 wheel 第三方清单。
