# Phase 05 数据来源与许可边界

## 已使用数据

- `commons-tirana-traffic-lights.webm` 的 10 秒重新编码件；
- 同源视频从 2 秒起点的 8 秒变体；
- `commons-hoian-market.webm` 的 10 秒无关片段。

来源、作者和许可沿用 Phase 04
[`source-and-license.json`](../../acceptance/evidence/phase-04/source-and-license.json)。
本轮只用于本地工程闭环和格式/算法行为验证。

## 数据性质

- 上述 A/B 不是独立手机拍摄，而是同源裁剪/重新编码衍生件。
- 两部公开源视频不是同一自然事件。
- 受控实验中的视觉/音频/场景/活动向量是工程夹具，不是自然媒体特征。
- 不包含真实人物 ASR 正文、未授权主体标签或位置数据。

## 再分发

公共审查 ZIP 不包含原始视频、关键帧 PNG、base64 可视化媒体、私人转写、密钥或
本机身份信息。ZIP 只包含源码、版本化 JSON 结果、测试和文档。本地生成的可视化
HTML 位于 `.tools/phase-05-eventgraph/`，不进入公共包。

## 尚需核查

- 若增加公开多机位研究数据，需核查媒体、音轨、语音、人物和模型用途。
- 最终公开演示或许可再分发边界纳入 Phase 14。
