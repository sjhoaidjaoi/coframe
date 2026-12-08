# Phase 05 启动门禁

```text
PHASE_04_STATUS=OWNER_REVIEW_REQUIRED
PHASE_05_AUTHORIZATION=NOT_GRANTED
```

以下 Phase 04 条件已达到工程审查范围：

- CoAlign 自主源码、配置和数学模型。
- 音频/视觉/语义分层证据。
- 平移与门控仿射。
- 连通分量、环路、错误边和歧义拒绝。
- 可信 FeatureBundle v1/v2。
- Worker、MySQL、API、授权撤回和解释可视化。
- 受控样例、基线和消融。

不能据此声明自然多设备 200 ms 指标完成。Phase 05 授权前需由负责人决定：

1. EventGraph 子阶段和范围。
2. 是否接受当前自然多设备数据缺口。
3. 允许消费的 CoAlign 状态：建议只消费 `EXACT_SYNC` 时间映射，`EVENT_ONLY` 与 `UNKNOWN` 保持非精确关系。
4. 独立人工事件真值、设备和发布范围。

未获明确书面授权前不得启动 Phase 05。

