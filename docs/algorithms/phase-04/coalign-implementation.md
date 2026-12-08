# CoAlign v0.1 自主算法设计与实现

## 时间模型

固定速率为：

`T_ref = tau_i + b_i`

规范边 `i<j` 的观测为 `D_ij = tau_i - tau_j`。全局目标：

`min_b sum w_ij rho((b_j-b_i)-D_ij)`，每个连通分量固定 `b_ref=0`。

`rho` 使用 Huber，IRLS 中 `|r|<=delta` 保留原权重，否则乘
`delta/|r|`。残差超过门限或造成环路冲突的边进入 `REJECTED`；删边后重新
计算连通分量、参考节点并重求解。

仿射候选：

`T_ref = a_i tau_i + b_i`

参考固定 `a_ref=1,b_ref=0`。仅当每个素材达到最少匹配点、时间跨度、时间簇数，
设计矩阵满秩、条件数合格且速率处于 `0.95..1.05` 物理守卫时才接受仿射；否则
回退平移并记录 `DRIFT_*` 原因。

## 本地证据

- 音频：必须通过 CoAudio `MATCHED` 门禁；将匹配锚点转换为规范 `EvidencePoint`，带权重、覆盖、时间和候选原因。
- 视觉：CoSense 双向描述子和几何门控；至少多个时间点、一定时间跨度和多个时间簇，多个独立几何证据必须落在偏移容差内。
- 融合：音频单独最多得到 `OFFSET_ONLY`；音频与视觉偏移一致提升为 `EXACT_SYNC`；语义最高为 `EVENT_ONLY`。
- 非有限值、欠定矩阵、不连通图和未通过门禁的候选不会被声明为成功。

## 状态

- `EXACT_SYNC`：多模态可靠物理时间证据通过全局门禁。
- `OFFSET_ONLY`：存在可靠偏移但缺少升级为精确同步的模态一致性。
- `DRIFT_INSUFFICIENT` / `DRIFT_*`：时间证据存在但漂移不可识别。
- `EVENT_ONLY`：只有事件/语义级线索。
- `AMBIGUOUS`、`NO_MATCH`、`FEATURE_UNAVAILABLE`、`UNKNOWN`：分别保留歧义、无匹配、缺失和未知原因。

## 复杂度

候选对最多按配置限制；图边稀疏。平移 IRLS 每轮为稀疏加权最小二乘；仿射只在
有界组件内构造小矩阵。指纹比较、证据点、候选对和图边均设上限，并支持 Worker
取消检查。

