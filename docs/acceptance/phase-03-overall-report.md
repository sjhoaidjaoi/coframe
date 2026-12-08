# Phase 03 多模态素材分析总体工程验收报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_7_STATUS=OWNER_REVIEW_REQUIRED
PHASE_04_AUTHORIZATION=NOT_GRANTED
```

## 1. 冻结范围

Phase 03.0 至 Phase 03.7 已形成本机工程闭环，冻结内容覆盖：

- CoShot。
- CoKey。
- CoQuality。
- CoAudio。
- CoSense Visual、Semantic 和独立授权 ASR。
- MySQL 特征版本、Worker、缓存、对象和 API。
- 可信 FeatureBundle 和 Phase 04 输入边界。

基础算法版本：

| 模块 | 冻结版本 |
| --- | --- |
| CoShot | `coframe.coshot/v0.2.3` |
| CoKey | `coframe.cokey/v0.1.1` |
| CoQuality | `coframe.coquality/v0.1.1` |
| CoAudio | `coframe.coaudio/v0.1.1` |
| CoSense | `coframe.cosense/v0.1` |

源码树、配置、模型、schema、缓存和时间契约摘要见
[Phase 03.7 特征冻结](phase-03-7-feature-freeze.json)。

## 2. 数据与运行环境

- 主数据库：MySQL 8.0.46。
- 数据库迁移：`0007_phase037`。
- 时间契约：`coframe.time/source-pts-half-open/v1`。
- 缓存身份：`coframe.analysis-cache-key/v1`。
- 运行结果：`coframe.analysis-run/v1`。
- 详情：`coframe.analysis-run-detail/v2`。
- 下游特征包：`coframe.feature-bundle/v1`。
- Windows FFmpeg/FFprobe：`.tools/ffmpeg/9.1`，锁定文件摘要
  `acec48cda1d059be174585492b1e019d22e7a76c51bb0db951091c0db88e1331`。
- 本地视觉模型：MobileNetV2 opset 12，Apache-2.0。
- 本地语音模型：Whisper tiny q5_1，运行源码 v1.9.5，MIT。

模型权重摘要和许可证引用见 [Phase 03 特征冻结](phase-03-7-feature-freeze.json)
及 [Phase 03.5 模型审查](phase-03-5-model-review.md)。

## 3. 实际工程证据

- 5 个真实公开来源衍生素材完成正式 Worker/MySQL/API 闭环。
- 实际生成 480 帧索引、7 个镜头区间、41 个质量窗口、11 个关键帧、
  167 个真实音频指纹和 3 个 ASR 片段。
- 相同画面跨两个素材共享物理对象，授权引用和撤回保持隔离。
- API 可从持久化状态重新读取 FeatureBundle、指纹和转写。
- 损坏对象、撤回、取消、并发、回滚和模型临时失败均未产生假结果。

## 4. 测试总账

最终收集 626 项：

- 通过 625。
- 历史受限跳过 1。
- 失败 0。
- MySQL 专项 37/37 通过。

测试身份、数量、SHA-256 和原始 JUnit 见
[Phase 03.7 验证](phase-03-7-verification.json)。

## 5. 缺陷与科研限制

统一缺陷登记表现有 78 项：P0 为 0，P1 为 33，P2 为 39，P3 为 6。
Phase 03.7 新关闭 8 项 P1/P2 工程缺陷，但以下限制未关闭：

- 真实多人跨设备、同事件与相似非事件准确率。
- ASR 中文/混合语言泛化、CER 和独立时间戳真值。
- 物理低端设备、长时并发、Linux、断电和长期运行。
- Android 分析/质量界面和 Phase 08 完整项目权限。
- OpenCV 受影响编码器路径、依赖漏洞和发行许可。

工程闭环不改变人工 Ground Truth、正式盲测或安全审计的原始状态。

## 6. Phase 04 输入

Phase 04 可直接消费的特征和能力已冻结；精确时间证据只来自可信帧/PCM 和
镜头结构，局部视觉匹配使用 CoKey/ORB，场景语义只作为线索。

建议启动条件已满足工程证据要求，但必须等待负责人明确书面授权。当前：

```text
PHASE_04_AUTHORIZATION=NOT_GRANTED
```

