# Phase 03.5 本地模型选型和许可

| 方案 | 来源、许可和发布决策 |
| --- | --- |
| MobileNetV2 opset 12 FP32 | ONNX Model Zoo 官方 ONNX，13,964,571 字节，Apache-2.0。使用 Apache-2.0 OpenCV 5.1.0 CPU DNN。权重摘要与发布方指针一致。两线程，批次 1–4，中文采用项目内常见类名释义，其余保留 PyTorch Hub 英文类名。正式再分发保留各资源许可、署名及适用 NOTICE。 [模型](https://huggingface.co/onnxmodelzoo/mobilenetv2-12) · [权重摘要](https://huggingface.co/onnxmodelzoo/mobilenetv2-12/blob/main/mobilenetv2-12.onnx) · [类别表](https://github.com/pytorch/hub/blob/master/imagenet_classes.txt) |
| MobileNetV2 INT8 | 同系列适合后续低资源评估。当前桌面 FP32 已达到本轮工程可用范围。量化精度与运行耗时变化在本机仍未测。 [发布方比较](https://huggingface.co/onnxmodelzoo/mobilenetv2-12) |
| Whisper tiny multilingual q5_1 | ggml 量化权重 32.2 MB，发布方标注 MIT，权重摘要与发布方指针一致。上游代码和原模型权重为 MIT。Whisper 可识别中文和英语，独立中英混合准确率仍缺真实参考。Windows AMD64 CPU 双线程，本地从 v1.9.5 源码构建，源码 ZIP 与本机可执行文件分别固定摘要。 [Whisper 模型卡](https://github.com/openai/whisper/blob/main/model-card.md) · [权重和摘要](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-tiny-q5_1.bin) · [运行时源](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.9.5) |
| Vosk small-cn 与 sherpa-onnx | Vosk small-cn 0.22 为 Apache-2.0，42 MB，中文是明确目标。Paraformer 中文/英文 INT8 导出约 81.8 MB，转换件授权需要另核。实际工程选用有明确 MIT 发布权重和片段时间戳支持的 Whisper。 [Vosk 模型](https://alphacephei.com/vosk/models) · [Paraformer](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-paraformer/paraformer-models.html) |

固定输入见 [冻结配置](../../evaluation/configs/cosense/frozen.json)。两个模型
均采用本机推理，运行时只接受摘要一致的权重。视觉模型读取 ONNX 图，语音
模型使用经过审查构建选项的原生运行时。未执行模型仓库的远程自定义代码。
原始视觉和语音输入不离开本机。

初次本地 Whisper v1.9.1 工程运行后发现模型加载器 CVE-2026-110810，
交付改用 v1.9.5 标签源码，核实源文件有相应类型范围校验并重跑受影响用例。
本机可执行文件为静态库链接，只导入 Windows 系统库 ADVAPI32、KERNEL32
和 msvcrt。发布包不附二进制或模型权重。OpenCV 所用版本适用
CVE-2026-137083 公告中的灰度 MJPEG 编码器风险。CoSense 入口只使用已绑定
BGR8、直方图、ORB、几何与 ONNX 推理，调用链未启用该编码器。统一缺陷表
保留依赖更新与发行复核。 [Whisper 公告](https://github.com/advisories/GHSA-v488-xqq5-cf9f) · [OpenCV 公告](https://github.com/advisories/GHSA-qc46-3cj7-2qc9)

语音工程输入来自 AISHELL-1 发布者镜像中固定版本的两个训练分片。许可
为 Apache-2.0，参考为发布者人工转写。只抽取每个分片排序后的前三个
有界真实样本，内部本地转写授权与音频特征授权分开记录。公共审查件仅有
错误计数、摘要和片段时点。原始音频、说话人身份、文本及本机完整路径只留在
受控本机目录。 [OpenSLR SLR33](https://openslr.org/33/) · [数据发布镜像](https://huggingface.co/datasets/AISHELL/AISHELL-1/tree/8515aae/data_aishell)

独立双视角照片来自 Middlebury 2014 官方 Adirondack、Piano 标定对，
原发布允许使用和发表并要求引用。做静态共享空间核验，无音轨。
引用 Daniel Scharstein 等，《High-Resolution Stereo Datasets with
Subpixel-Accurate Ground Truth》，GCPR 2014。 [许可和引用](https://vision.middlebury.edu/stereo/data/) · [原数据](https://vision.middlebury.edu/stereo/data/scenes2014/)
