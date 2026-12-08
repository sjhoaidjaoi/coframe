# Phase 05 EventGraph 技术调研

2026-12-07，Asia/Shanghai

## 1. 调研边界

本阶段复用 Phase 03 已发布特征、Phase 04 修复后 CoAlign、MySQL 8.x、
TaskService 和 Worker。调研目标是确定多视角事件候选、证据关联、约束聚类、
重复识别和事件图关系的可实现基线，不主张算法原创性或自然数据 SOTA。

已核查的项目内方法来源：

- Sharghi et al., *Query-Focused Video Summarization: Dataset, Evaluation, and a
  Memory Model*, CVPR 2017, DOI `10.1109/CVPR.2017.229`：查询相关片段与摘要预算。
- Wu et al., *Interactive Video Summarization with Human Intentions*, CVPR 2022,
  DOI `10.1109/CVPR52688.2022.01025`：交互意图和用户修正。
- Gygli et al., *Video Summarization by Learning Submodular Mixtures of
  Objectives*, CVPR 2015, DOI `10.1109/CVPR.2015.7298928`：覆盖与去冗余。
- Bryan et al., *Audio Synchronization Across Multiple Recordings*, ICASSP 2012,
  DOI `10.1109/ICASSP.2012.6288396`：多录音匹配与偏移证据。
- Huber, *Robust Estimation of a Location Parameter*, 1964：稳健残差处理。
- Fischler and Bolles, *Random Sample Consensus*, 1981：局部几何外点拒绝。

上述文献用于问题定义和方法对照；本轮没有复现论文实验，也没有取得与论文直接
可比的指标。

## 2. 现有工程能力

- CoShot：真实镜头区间和精确源时间。
- CoKey/CoQuality：关键帧、质量窗口、技术风险和不确定性。
- CoAudio：可信 PCM 范围、指纹和局部锚点。
- CoSense：HSV、pHash、ORB、双向几何局部匹配、视觉嵌入和场景标签。
- CoAlign v0.1.1：精确/近似/事件/未知状态、逐素材证据路径和可拒绝图。
- FeatureBundle v2：实际消费模块、授权、来源、时间和完整性绑定。

## 3. 方法结论

EventGraph 采用以下自主组合，而不是调用现成聚类库或让 LLM 直接生成 JSON：

1. 由镜头、关键帧变化、音频/语义变化和质量窗口提取事件候选。
2. 在同一 CoAlign 时间分量内计算时间相容，跨分量禁止绝对局部时间比较。
3. 将图像、音频、语音、场景、活动、授权主体和质量不确定性作为可缺失证据。
4. 单视觉或单场景相似最高只形成“可能同事件”，不能直接成为 must-link。
5. 使用带直接证据密度、簇级冲突和桥接歧义检查的约束凝聚聚类。
6. 完全文件、同源裁剪/转码、视觉近重复与多视角互补分别建模。
7. `UNKNOWN` 保留为已比较但无法决定的 assessment，不写成负边。

## 4. 许可和数据

复用 Phase 02—04 已登记的公开工程素材与受控衍生件。裁剪、偏移和重新编码只
验证系统行为，不算独立多设备拍摄，也不产生自然多视角准确率。若后续使用新的
公开多机位数据，必须单独核查媒体、音轨、语音和再分发许可。

## 5. 未解决问题

- 缺少独立人工事件边界与同事件关系真值。
- 缺少自然独立手机多机位、事件级语音和多视角主体数据。
- 场景标签不等于活动，ASR 标签也不证明物理同时。
- 事件粒度、标注者一致性和自然泛化纳入 Phase 13。
