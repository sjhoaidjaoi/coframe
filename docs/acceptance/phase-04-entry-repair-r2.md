# Phase 04 CoAlign 入场修复 R2

2026-12-07，Asia/Shanghai

## 1. 修复范围

本轮只处理负责人审查指出的必要正确性问题，保留 Phase 04 v0.1 历史配置、
实验和公共归档。生产源码发布为 `coframe.coalign/v0.1.1`。

### 仿射映射

- 修复中心化参数反变换：
  `bias = normalized_bias * scale - rate_delta * center`。
- 对实际映射而非仅 rate/bias 计算残差。
- 仿射拟合加入 Huber IRLS、设计矩阵秩/条件数、残差和参数不确定度。
- `TimeTransform.map_us` 统一使用确定性半远离零整数舍入。
- 平移与仿射选择要求漂移速率超过不确定度且相对平移有明确残差改善。
- 有效时间范围来自真实证据区间，不把参数外推到整个素材时长。

### 错误边与等级

- 环路基础集先检测，再按证据点独立数、权重、模态、状态和不确定性排序。
- 只有低可信边具有足够分离度时才拒绝；等权冲突将整个冲突分量标为
  `SUSPENDED` 并保留 `CYCLE_CONFLICT_NOT_IDENTIFIABLE`。
- 输入边顺序、错误边位置、参考节点选择不再改变共识结果。
- 每个素材的对齐等级由其到参考素材的实际 EXACT 路径决定。经一条
  `OFFSET_ONLY` 边连接的素材保持 `OFFSET_ONLY`。
- 最终残差来自最终接受模型；接受边与最终连通分量在发布前重新验证。

### 本地证据

- 修复排序 offset 与原 points 错位过滤。
- 内点按自身时间差判断，视觉证据按双向时间单调、唯一左右时间点和权重门禁。
- 比较预算耗尽、低权重、重复点、静态背景非单调和质量风险不再形成伪精确证据。
- `EXACT_SYNC` 同时要求最低独立点数和至少两类独立模态。

### 发布边界

- CPU 计算后在同一发布事务重新读取全部 FeatureBundle，并比较消费时摘要。
- 同时重验 CoAlign 配置、CoAudio 配置、CoSense 配置、算法版本、来源、
  授权、特征发布状态、租约和取消状态。
- `dependency_identity` 写入结果并在 `input_digest` 中绑定。

## 2. 定向证据

已实际执行：

```text
.venv\Scripts\python.exe -m pytest tests/test_coalign.py tests/test_coalign_matching.py -q
23 passed
```

覆盖：

- 30、300、900 秒跨度和正负漂移；
- 非零及负时间原点；
- 多素材逐点映射误差；
- 错误边 AB/AC/BC 置换、输入顺序置换、参考节点和权重差异；
- 等权不可识别冲突、桥边、不连通分量；
- EXACT 等级传播、单弱锚点降级；
- 视觉 offset/points 错位、质量风险和证据门禁。

真实 MySQL/Worker/API 回归继续使用 Phase 04 集成测试；本轮 EventGraph
集成还额外验证视觉撤回会同时撤下 CoAlign 和 EventGraph。

## 3. 尚未关闭

- 自然独立多设备 200 ms 准确率；
- 长时自然设备漂移；
- 正式人工真值和盲测；
- 37 项历史 MySQL 用例的本轮完整重跑结果以最终 JUnit 为准。

因此本报告允许将本轮重大正确性问题关闭，但不把自然泛化缺口冒充已完成。
