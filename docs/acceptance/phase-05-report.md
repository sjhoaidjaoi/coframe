# 同幕 CoFrame Phase 05 EventGraph 工程报告

2026-12-07，Asia/Shanghai

```text
PHASE_04_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_05_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_06_AUTHORIZATION=APPROVED
```

## 1. 实际实现

纯算法包 `algorithms/src/eventgraph/` 实现：

- 镜头内事件候选和长镜头拆分；
- CoAlign 分量内时间相容；
- 图像、音频、语音、场景、活动、授权主体、质量和来源证据；
- 严格独立内容支持门禁；
- must-link/cannot-link 冲突检测；
- 直接证据密度凝聚聚类和对称桥接歧义；
- 完全重复、同源裁剪/转码和视觉近重复；
- 事件时间、顺序 DAG、多视角、重复和事件重要性；
- 未知 assessment 保留；
- 局部增量版本。

基线包括文件时间、纯视觉、纯语义、固定权重和无约束单链。

## 2. Worker、MySQL、API

- `EVENT_GRAPH` TaskInput 和 Stage；
- Alembic `0009_phase050`；
- `event_graph_runs`、inputs/dependencies、events、nodes、edges、
  assessments、edge evidence；
- EventGraph Worker 在发布事务重读 FeatureBundle 和 CoAlign 依赖；
- 事件图整体绑定实际消费特征版本与授权；
- 本机 API：提交、运行详情、events、graph、assets、实际 HTML 诊断；
- 授权撤回会级联将 AlignmentRun、EventGraphRun 标为 `WITHDRAWN`。

## 3. 实际闭环结果

真实隔离 MySQL/Worker/API 测试使用三部公开工程衍生素材：

- 10 秒公开视频重新编码件；
- 同源 2 秒起点 8 秒变体；
- 无关公开 10 秒片段。

最近一次通过的运行：

- EventGraph events：6；
- normalized nodes：12；
- edges：6；
- candidate assessments：15；
- `UNKNOWN` assessments：13；
- API detail/events/graph/assets/visualization：全部 200；
- 视觉授权撤回后 EventGraph 和 CoAlignment API：全部 404。

这组数据中 A/B 只获得音频 `OFFSET_ONLY`，视觉未形成共同内容门禁，因此系统
没有把同源工程衍生件冒充为独立多视角确认；C 保持独立。该结果验证了拒绝和
未知保留路径，不构成同事件自然准确率。

## 4. 受控实验

[冻结结果 JSON](evidence/phase-05/controlled-results.json) 覆盖：

- 同事件不同视角；
- 同源重复；
- 同地点不同时间；
- 同 BGM 不同活动；
- 局部时间重叠；
- 多镜头事件；
- 长镜头三个事件；
- 无音轨、无关键帧、部分语义；
- 无关素材、跨时间分量；
- 显式冲突和 A-B/B-C 对称桥接。

这些夹具的 pair F1 可达到 1.0，但明确标记为
`CONTROLLED_ENGINEERING_FIXTURES_NOT_NATURAL_MULTIDEVICE`。

## 5. 可视化

测试生成自包含 HTML，包含实际事件、时间状态、重要性、关系、assessment、
重复组和经授权对象校验的关键帧。HTML 位于本机
`.tools/phase-05-eventgraph/<run>/eventgraph.html`，因包含衍生画面不进入公共
ZIP。最近运行中只有一个可用受控关键帧被嵌入；其余没有可信预览时不伪造图片。

## 6. 测试

- EventGraph 纯算法：16 项通过。
- EventGraph 契约：2 项通过。
- CoAlign v0.1.1 定向反例：23 项通过。
- 真实 MySQL/Worker/API：1 项通过。
- 全仓非 MySQL：629 通过、1 历史跳过、0 失败。
- 39 项 MySQL 按模块从干净 schema 运行：39 通过、0 失败。
- Ruff 与 mypy strict（210 个源码文件）通过。
- Alembic 当前为 `0009_phase050 (head)`，`alembic check` 无 schema drift。

同进程全 MySQL 运行存在历史模块 schema 生命周期耦合，已登记为
`TEST-MYSQL-MODULE-ISOLATION-01`；模块隔离 JUnit 全部通过，不能表述为
“单个 pytest 进程的历史 MySQL 全套通过”。

## 7. 限制

- 无独立人工事件 Ground Truth。
- 无自然独立手机多机位事件数据。
- 当前真实工程样例只证明闭环、拒绝、授权和持久化，不证明语义准确率。
- 自然泛化、用户修正质量、低端设备和长期资源在后续阶段。
- Phase 06 未获授权。

## 8. 结论

EventGraph v0.1 已通过负责人范围性验收。负责人提出的七类入场问题由
[入场修复 R1](phase-05-entry-repair-r1.md)修复，补丁版本为
`coframe.eventgraph/v0.1.1`；原 v0.1 归档与实验保留。

修复后状态为 `PASS_WITH_APPROVED_SCOPE`，Phase 06 授权为 `APPROVED`。
自然独立手机多机位和人工事件真值缺口仍保留，不因修复自动关闭。

集中公共审查包位于 `.tools/phase-05-eventgraph/Phase-05-EventGraph-review.zip`，
校验值以同目录 `.zip.sha256` 和
[`phase-05-archive-release.json`](phase-05-archive-release.json) 为准。公共包
不包含原始媒体、渲染关键帧、私人转写、环境密钥或本机用户路径。
