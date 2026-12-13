# MVP-02.1 多模态模型供应商与兼容性评估

状态：DECISION_REQUIRED
日期：2026-12-13

## 1. 结论先行

CoFrame 仓库内没有负责人已批准的多模态模型供应商、模型名称、端点或专用凭据。现有唯一相关资产是 `.tools/freecut-upstream/model-policy/LFM2.5-VL-450M-ONNX.md`，其结论为：

```text
policyDecision = POLICY_REVIEW_REQUIRED
```

因此本轮：

- 没有选择供应商；
- 没有配置真实 API Key；
- 没有发起任何外部模型请求；
- 没有把本地关键帧或视频发送到第三方；
- 只完成可替换 Provider、测试替身、配置与本地闭环。

MVP-02.1-D 停在门禁处，等待负责人书面决定以下三项：供应商、模型 ID/端点、授权测试素材与外发范围。

## 2. 候选方案（不是选型结论）

### A. 本地开放权重视觉语言模型

代表：Qwen2.5-VL-3B-Instruct，经 llama.cpp / ONNX / vLLM 本地服务暴露 OpenAI-compatible 接口。

- 优点：不向第三方外发；可离线复现；符合“低 GPU 依赖”方向；可固定权重哈希。
- 缺点：CPU 推理慢；3B 级模型对复杂人物关系、镜头语言与创作价值判断有限；需要模型许可证、权重来源和中文质量实测。
- 工程适配：Provider 已支持 loopback HTTP + `image_url` data URL；只需本地启动兼容服务。
- 结论：**如果负责人优先隐私与可复现，优先验证本地开放权重方案**；但必须先完成许可证与真实素材质量评估。

### B. 国内托管视觉模型

代表：阿里云百炼 Qwen-VL 系列（以实际开通模型为准）。

- 优点：中文场景理解较强；OpenAI-compatible/官方 SDK 可用；无需本地 GPU。
- 缺点：需要实名账号、专用 Key、数据外发授权与供应商条款确认；跨境/留存策略需核对；按量计费。
- 工程适配：现有 OpenAI-compatible 适配器可覆盖；需确认端点、模型 ID、图像大小限制与返回 JSON 模式。
- 结论：**若负责人接受外发且要求中文质量，作为优先托管候选**。

### C. 国际托管视觉模型

代表：OpenAI GPT-4.1 mini / GPT-4o 系列、Google Gemini Flash 系列（以负责人批准时的可用型号为准）。

- 优点：通用视觉理解与指令跟随成熟；结构化输出支持较好。
- 缺点：数据出境、供应商条款、内容审核与费用；需要专用 Key 与明确外发授权。
- 工程适配：现有适配器可直接适配 OpenAI-compatible 端点；Gemini 原生协议需要另一个适配器（本轮不实现多供应商）。
- 结论：**只有在负责人明确接受数据出境与条款后才考虑**。

### D. 已存在的 LFM2.5-VL-450M-ONNX

- 现状：仅政策评估文档，没有 CoFrame 批准的模型配置；`POLICY_REVIEW_REQUIRED`。
- 优点：体量小、可本地/边缘运行。
- 风险：许可证与再分发条款未批准；450M 级模型能否满足 A–E 语义要求未知。
- 结论：**不得直接接入**；必须先由负责人完成政策审查与真实素材质量验证。

## 3. 统一评估维度

| 维度 | 本地开放权重 | 国内托管 | 国际托管 |
| --- | --- | --- | --- |
| 隐私/外发 | 不外发 | 外发，需授权 | 外发/出境，需授权 |
| 中文语义 | 需实测 | 通常较强 | 需实测 |
| 低 GPU | CPU 可跑但慢 | 无本地 GPU | 无本地 GPU |
| 可复现 | 权重可固定 | 服务版本可能漂移 | 服务版本可能漂移 |
| 成本 | 一次性硬件/电费 | 按量 | 按量 + 出境合规 |
| 许可证风险 | 需逐一核对 | 服务条款 | 服务条款 |
| 工程适配 | loopback OpenAI-compatible | OpenAI-compatible | OpenAI-compatible / 原生 |

## 4. 建议的负责人决策项

请负责人书面确认：

1. **路线**：本地开放权重 / 国内托管 / 国际托管。
2. **供应商与模型 ID**：例如具体 Qwen-VL 版本或 GPT/Gemini 版本；不要只写“某模型”。
3. **端点与协议**：OpenAI-compatible base URL，或需要新增的协议适配器。
4. **凭据**：由负责人在本机设置 `COFRAME_MODEL_API_KEY`；不得写入仓库。
5. **授权素材**：明确允许用于外发测试的视频/关键帧路径与使用范围；默认仅合成 MP4 不外发。
6. **外发数据范围**：是否仅关键帧 + 文本提示；是否允许音频/转写；最大关键帧数。
7. **保留/删除策略**：供应商是否留存、是否用于训练、保留时长。
8. **预算/限额**：单次请求与每日调用上限。
9. **验收标准**：哪些语义字段必须达到何种人工一致率。

## 5. 在决策前已经完成的安全默认

- `EXTERNAL_MODEL_ENABLED=false`；
- 无 Key 时 `provider-status` 显示 disabled / `hasApiKey=false`；
- 未授权运行返回 `CONSENT_REQUIRED`，不构造 Provider；
- 只允许 loopback 或 HTTPS；
- 只发送关键帧与提示，不发送完整 MP4；
- 请求审计与取消已实现；
- 真实外发测试结果：**NOT_RUN / BLOCKED**，不得写成 PASS。

## 6. 参考文献（仓库内）

- `docs/coframe-v2/third-party-compliance.md`：第三方模型政策与 `LFM2.5-VL-450M-ONNX` 审查结论。
- `.tools/freecut-upstream/model-policy/LFM2.5-VL-450M-ONNX.md`：现有政策评估。
- `docs/coframe-v2/mvp-02.1/MVP-02.1-TECHNICAL-DESIGN.md`：Provider 与数据契约。
