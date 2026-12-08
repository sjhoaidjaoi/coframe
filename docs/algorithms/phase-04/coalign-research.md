# CoAlign Phase 04 技术调研

2026-12-07

## 真实来源

- Wang, A. *An Industrial-Strength Audio Search Algorithm*. ISMIR 2003. 频谱星座指纹、谱峰配对和偏移投票。项目只复用其公开方法原理，CoAudio 编码和门禁为自主实现。
- Bryan, N. J. et al. *Audio Synchronization Across Multiple Recordings*. ICASSP 2012. DOI `10.1109/ICASSP.2012.6288396`。多录音共同信号与偏移证据。
- Huber, P. J. *Robust Estimation of a Location Parameter*. Annals of Mathematical Statistics, 1964. 稳健损失和 IRLS 的统计基础。
- Fischler, M. A., Bolles, R. C. *Random Sample Consensus*. Communications of the ACM, 1981. 外点拒绝和可解释内点门控。

上述来源用于问题定义和方法对照；没有复现论文实验，不能据此宣称论文级指标。

## 与本项目相关的现有能力

- CoAudio v0.1.1 提供可信 PCM 运行段、谱峰、哈希、独立锚点、偏移候选、覆盖和歧义门禁。
- CoSense v0.1 提供 HSV、pHash、ORB、双向局部匹配和几何一致性。
- FeatureBundle v2 提供精确帧、PTS/相对时间、质量风险、关键帧、描述子、嵌入和授权依赖。

场景语义、ASR 和相同背景音乐只作为事件或辅助线索，不直接提供精确时间偏移。

## 方法局限

- 音频指纹可能被重复音乐、公共广播、压缩和混响误导。
- 静态建筑或相同景点可产生稳定视觉匹配，但不能证明同一时刻。
- 单锚点不可识别全局平移和漂移。
- 两两偏移不保证环路一致。
- 没有真实多设备 Ground Truth 时不能报告真实设备 200 ms 准确率。

## 设计结论

CoAlign 采用分层证据：CoAudio 的严格匹配结果作为候选物理锚点；视觉双向几何对应作为多时间点辅助和局部视觉锚点；语义只支持事件状态。只有多模态一致或足够多时间点视觉锚点才进入精确认证。全局阶段在可靠边上进行 Huber/IRLS、连通分量、环路和漂移可识别门控，拒绝边保留原因。

