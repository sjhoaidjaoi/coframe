# CoFrame Phase 03.4 -> Phase 03.5 门禁

## 2026-12-07 条件核验

负责人已书面审查公共 R4 并条件授权。CoAudio `v0.1.1` 入场修复和定向复验通过。
变速对照的歧义、冲突 PCM 的降级及未验收范围保留在[入场修复记录](phase-03-5-coaudio-entry-repair.md)。

```text
PHASE_03_4_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_5_AUTHORIZATION=APPROVED
```

## 2026-12-06 历史审查状态

日期：2026-12-06

```text
PHASE_03_3_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_4_AUTHORIZATION=APPROVED
PHASE_03_4_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_5_AUTHORIZATION=NOT_GRANTED
```

## 已完成的工程条件

- CoAudio `v0.1` 源码、配置和运行身份一致；
- 17 个既有授权来源完成音轨普查；
- 11 条可解码音轨、6 个无音轨和 1 个数字静音均显式区分；
- 10 个有效来源完成自然指纹分析，共 241,455 峰和 19,740 指纹；
- 每个指纹样本索引回接精确 PCM 运行段，密度不超过 60/s；
- 17 个受控文件、15 个比较对全部通过；
- +3.25 s 和 -5 s 已知偏移误差分别为 2 ms 和 8 ms；
- 无关声未虚假匹配；周期声和同背景音乐不同片段返回歧义；
- 取消后 FFmpeg 子进程释放，测试覆盖无轨、静音、短音频、VFR/PTS 缺口、损坏输入和授权拒绝；
- Phase 03.3 R4 与 Phase 03.2 R3 归档未改变。

## 必须保留的限制

- 未找到可信同事件多设备原始公开录音，自然多设备准确率未验证；
- 受控变体不得表述为自然多设备泛化；
- 相同背景音乐不构成同事件结论；
- 逐音轨/音乐署名、公开再分发权仍未全部核实；
- 物理低端 CPU/内存、长时并发与最低配置未验证；
- Worker、MySQL、撤回传播和 Android 音频页面未实现；
- ASR、说话人身份、全局时钟、事件图和智能剪辑不属于本阶段结果；
- FFmpeg 完整静态依赖与发行许可审计仍为 `OPEN/BLOCKED`。

## Phase 03.5 启动条件

- 负责人审查 CoAudio 算法、真实/受控证据、失败案例、基线和已知限制；
- 确认自然多设备准确率与事件关系未被声明；
- 单独书面授权 Phase 03.5；
- 不把局部指纹偏移解释为全局同步或同一事件。

负责人批准前不得启动视觉/语义特征与本地 ASR。
