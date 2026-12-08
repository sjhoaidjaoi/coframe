# 同幕 CoFrame Phase 04 CoAlign 工程验收报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_7_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_04_STATUS=OWNER_REVIEW_REQUIRED
PHASE_05_AUTHORIZATION=NOT_GRANTED
```

## 1. 入场修复

- 新增 0008 补偿迁移，按特征版本授权快照与对象用途修复历史对象引用；无法可信恢复的引用被隔离为 `INVALIDATED`。
- 运行级读取只要求 `ORIGINAL_READ`，模块读取再验证模块授权。真实测试证明 ASR 撤回不阻断视觉对齐，视觉撤回会使对齐运行失效。
- 缓存命中前验证帧索引、指纹、关键帧 PNG、ORB 和嵌入；损坏对象逻辑失效，重算可将坏文件隔离后替换正确内容路径。
- 保留 FeatureBundle v1，新增 v2：质量风险、不确定性区间、无关键帧镜头、模块依赖与授权、精确时间身份、资源上限和禁止静默截断。

## 2. CoAlign 实现

自主实现位于 `algorithms/src/coalign/`：

- CoAudio 严格门禁驱动的局部偏移证据。
- CoSense HSV/pHash/ORB/几何辅助证据。
- 语义仅支持 `EVENT_ONLY`。
- 音频单模态最多 `OFFSET_ONLY`；音频与视觉一致才提升 `EXACT_SYNC`。
- Huber/IRLS 平移、每分量 gauge、环路残差、错误边拒绝和删边后重构图。
- 仿射漂移的 span、cluster、点数和设计矩阵秩/条件数门禁。
- 状态区分 `EXACT_SYNC`、`OFFSET_ONLY`、漂移不足、事件级、歧义、无匹配和特征不可用。

## 3. 受控和实际结果

冻结协议见 [评测协议](../algorithms/phase-04/evaluation-protocol.md)。

受控图实验：

- 正/负偏移：误差 0。
- 三素材一致环路：误差 0，单分量。
- 30 秒错误边：正确拒绝 1 条，正常节点误差 0。
- 不连通：正确生成 2 个分量。
- 普通 OLS：被错误边污染，偏移误差约 9 秒。
- 短时间跨度仿射：正确返回 `DRIFT_TIME_SPAN_OR_CLUSTER_SUPPORT_INSUFFICIENT`。

真实 Worker/MySQL 实验使用同一公开来源的 10 秒片段与其从 2 秒起点的 8 秒变体，
加一个无关素材。A/B 实际接受 `2,000,000 us` 偏移，误差 0；C 没有被强制加入
同一精确时间分量。API 返回 v2 FeatureBundle 和实际对齐结果。

证据：
[controlled-results.json](evidence/phase-04/controlled-results.json) ·
[worker-summary.json](evidence/phase-04/worker-summary.json) ·
[诊断 SVG](evidence/phase-04/coalign-diagnostic.svg)。

## 4. 系统接入

- `CROSS_DEVICE_ALIGNMENT` TaskInput、TaskStage、TaskService 和 Worker。
- `alignment_runs`、`alignment_inputs`、`alignment_input_dependencies` MySQL 表。
- 对齐结果绑定参与素材、AnalysisRun、实际消费的模块版本和授权。
- ASR、语义等未消费模块不进入对齐依赖；撤回实际使用模块时级联撤回对齐运行。
- 本地 API：POST `/api/v1/alignment/tasks`，GET `/api/v1/alignment/runs/{id}`。

## 5. 测试与限制

- CoAlign 纯算法/边界测试通过。
- Ruff、mypy strict（198 个源码文件）通过。
- 全仓非 MySQL：594 通过、1 历史跳过、0 失败；38 个 MySQL 用测试分离。
- Phase 04 真实 MySQL/Worker/API JUnit：1 通过。
- 当前统一缺陷登记表 83 项，P0 为 0。

仍未验证：

- 真实独立多设备自然录像的 precision/recall 和 200 ms median。
- 长时间自然设备漂移。
- 正式人工真值、盲测和用户实验。
- 物理低端设备、Linux、断电和长期 soak。
- Phase 05 EventGraph 未启动。

## 6. 结论

CoAlign 本机工程与受控算法研究达到负责人审查条件，但不能把受控 0 误差称为真实
多设备准确率。状态保持 `OWNER_REVIEW_REQUIRED`，Phase 05 未获授权。

