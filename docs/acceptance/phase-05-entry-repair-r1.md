# Phase 05 EventGraph 入场修复 R1

2026-12-07，Asia/Shanghai

```text
EVENTGRAPH_ALGORITHM_VERSION=coframe.eventgraph/v0.1.1
EVENTGRAPH_RESULT_SCHEMA=coframe.eventgraph-result/v2
PHASE_05_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_06_AUTHORIZATION=APPROVED
```

本补丁保留 `coframe.eventgraph/v0.1`、原公共归档和原实验，不覆盖历史版本。

## 1. 重复识别与同源关系

修复实际复现：

- 同一 `source_sha256` 的 0–5 秒与 20–25 秒相似画面不再因文件身份被列为同源重复。
- 同源时间重叠、显式衍生证据、跨源视觉近重复分别记录。
- 重复组使用完全链接增长，A~B、B~C 但 A!~C 时不能通过单链形成 A/B/C。
- `independent_view_count` 按不同源文件身份统计；同源转码、裁剪或重编码只计一个视角。
- 重复组只影响选择与解释，不删除任何原始素材。
- EventGraph 重复边对跨源近重复保留 `ALTERNATIVE_VIEW`，避免把相似画面直接宣称为同一来源复制。

新增反例覆盖：同源不同时间、局部重叠、显式转码、跨源相似但独立视角、单链歧义。

## 2. 增量更新

原局部复制策略无法为约束增删、镜头内容版本、对齐版本和配置变化提供等价证明。
公开入口现采用可解释的安全回退：

- `incremental_update` 对完整输入执行全量重建；
- 不复制旧事件、节点、边、assessment 或重复组；
- `recomputed_shot_ids` 覆盖全部输入镜头；
- `copied_shot_ids` 为空；
- 结果记录 `execution_strategy=FULL_REBUILD_SAFE_FALLBACK`；
- 警告记录 `INCREMENTAL_REUSE_DISABLED_PENDING_EQUIVALENCE_PROOF`。

定向反例证明约束变化和镜头移除后的 graph 主体与直接 build 一致。

## 3. CoAlign 有效源时间

- `_map_interval` 只接受 `EXACT_SYNC`。
- 映射区间必须完整位于 `valid_source_start_us..valid_source_end_us`。
- 部分跨出、完全跨出、`OFFSET_ONLY` 和 `UNKNOWN` 均不外推为精确参考时间。
- v2 候选保留参考分量、参考区间、支持区间、不确定性和
  `SUPPORTED / PARTIAL_SUPPORT_NOT_EXTRAPOLATED / OUTSIDE_SUPPORT /
  OFFSET_ONLY / UNKNOWN` 映射状态。
- 负参考时间按有符号 canonical 微秒保留。

## 4. 局部多模态证据

Worker 侧新增 `EventEvidenceWindow`：

- 音频指纹按 `anchor_time_us` 落入采样或局部窗口后关联；
- ASR 按字幕片段真实时间交集关联；
- 场景、关键帧、质量与风险按实际窗口关联；
- 长镜头拆分后的片段不继承无关窗口；
- 静态 `edge_mean` 不再被命名为运动；
- 缺少窗口、音频、关键帧或语义时保留 `UNKNOWN`。

## 5. StoryOpt 候选契约 v2

`EventGraphResult/v1` 保持可读；新结果返回 `EventGraphResult/v2` 和
`EventCandidateV2`，包含：

- `candidate_id`、`event_id`、asset/source/shot/viewpoint 身份；
- 精确源区间与可验证帧索引；
- 参考时间分量、映射状态、支持范围、不确定性；
- 局部关键帧、质量风险、音频/语义/内容证据；
- 重复组、重复类型和真实独立视角证据；
- 上游特征身份与授权身份；
- local evidence refs；
- 与同事件/重复候选的可反解关联。

## 6. 评测器

- `PAIR_BUDGET_EXCEEDED` 和 `CONSTRAINT_CONFLICT` 结果标记为
  `ALGORITHM_FAILURE`，不得得到满分。
- 未预测的真实候选计入 `unassigned_truth_candidates` 和覆盖失败。
- pair precision 在零预测时为 `undefined`，不再是 1。
- pair recall/F1 对未预测正例为 0。
- ARI 允许现实中的负值。
- NMI 同时处理单簇、双零熵和单侧退化。
- 顺序准确率不再丢弃缺失预测。
- 重复和顺序标签保留独立对照。

14 组原受控实验已重新运行，结果写入
`docs/acceptance/evidence/phase-05/controlled-results.json`。

## 7. 发布依赖重验

发布事务在租约 fence 后重新锁定并验证：

- EventGraph input digest、图结果摘要、算法和配置；
- CoAlign 当前状态、输入摘要和序列化结果摘要；
- 每个实际消费 FeatureBundle 的当前完整摘要；
- 特征版本发布状态和当前授权；
- prior EventGraph 的当前可读性与授权；
- Worker 取消、租约和发布 fence。

任一变化在 commit 前阻止发布。

## 8. 实际检查

- EventGraph/评测/StoryOpt 定向测试：37 passed。
- 全仓非 MySQL 最终重跑：654 passed、1 skipped、0 failed。
- MySQL EventGraph v0.1.1 与 StoryOpt 联合回归：2 passed。
- MySQL `0010_phase060` 迁移与 schema drift check：通过。
- 真实 MySQL/Worker/API StoryOpt 链路：1 passed。
- 真实 720p H.264/AAC 预览：`FULLY_VALIDATED`。

## 9. 限制

- 安全回退牺牲增量性能，换取当前可证明的正确性。
- 自然独立手机多机位事件真值仍未提供。
- 本报告不代表 EventGraph 自然语义准确率已完成。

