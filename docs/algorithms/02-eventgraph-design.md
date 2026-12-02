# EventGraph 多视角语义事件图算法设计 V1.1

> 状态：Phase 00 设计，`NOT_IMPLEMENTED`。名称是研发代号，不代表已验证的学术创新。

## 1. 研究背景

CoAlign 给出素材对的精确时间映射或事件级关系后，系统仍需把大量镜头组织成“发生了什么”“哪些镜头从不同角度覆盖同一事件”“哪些片段重复”“事件先后关系是否可靠”。传统视觉聚类常把相似风景或人物误认为同一事件，而相似关系本身不具无限传递性。

EventGraph 将镜头、素材、设备、成员、场景、授权主体和事件组织为带证据的有向/无向异构图，并输出可版本化、可人工修正的多视角事件结构。

## 2. 问题定义

给定：

- 镜头集合 `S`；
- CoAlign 的对齐/事件关系；
- 每个镜头的视觉、音频、语音、质量、场景等特征；
- 授权和人工约束；

求事件集合 `C={c_1,...,c_k}`、镜头到事件的归属、事件间时序关系，以及带证据的图 `G=(V,E)`。目标不是把所有相似镜头合并，而是在时间相容、语义支持和约束不冲突时形成事件。

## 3. 输入条件

- `Shot` 源区间、Asset/设备/成员来源；
- `FeatureBundle` 和版本；
- `AlignmentMatch` 三态及 `TimeTransform`；
- 音频/语音/视觉候选相似度；
- 镜头质量与关键帧；
- 用户硬性修正（同一/不同事件、顺序）、授权状态；
- 现有图版本（增量更新时）。

## 4. 输出定义

- `EventGraphVersion`：不可变版本号、输入哈希、算法版本；
- `events`：事件 ID、时间范围与时间状态；
- `event_nodes`：Event/Shot/Asset/Device/Contributor/Scene/Subject；
- `event_edges`：`SAME_EVENT/BEFORE/AFTER/OVERLAP/SIMULTANEOUS/DIFFERENT_EVENT/ALTERNATIVE_VIEW/DUPLICATE/PART_OF/BELONGS_TO/CAPTURED_BY/DERIVED_FROM`；
- `relation_assessments`：对已比较素材对记录 `SAME_EVENT/DIFFERENT_EVENT/UNKNOWN`，其中 `UNKNOWN` 不产生确定正/负边；
- 每个节点/边的原始分、校准置信、证据、来源、用户确认；
- `UNKNOWN`/不确定顺序，不强行补边。

## 5. 适用范围及假设

适用：

- 同一活动内多设备、不同视角的镜头；
- 有部分精确同步，也有只有事件级证据的素材；
- 少量同地点不同事件/相似背景；
- 事件数、镜头数初期适合 CPU 内存图处理。

假设：

- Shot 已真实提取并映射到源 PTS；
- 语义特征只能代表相似/相关，不自动代表同一事件；
- 授权已过滤不可用素材；
- 用户修改是强证据但可能与现有证据冲突，需要记录而非静默覆盖。

## 6. 相关论文与成熟方法

| 方法 | 来源/关联 | 可用 | 局限 |
| --- | --- | --- | --- |
| 查询相关片段/摘要 | Sharghi et al., CVPR 2017，DOI `10.1109/cvpr.2017.229` | 候选相关度、固定预算 | 单视频/摘要不等事件图 |
| 交互式意图摘要 | Wu et al., CVPR 2022，DOI `10.1109/cvpr52688.2022.01025` | 用户反馈 | 多设备证据图需扩展 |
| 子模摘要 | Gygli et al., CVPR 2015，DOI `10.1109/cvpr.2015.7298928` | 覆盖/去冗余 | 不解决约束聚类 |
| 多机位同步/关联 | Bryan et al., ICASSP 2012，DOI `10.1109/icassp.2012.6288396` | 同步后视角候选 | 非事件语义 |
| 约束聚类/相关聚类 | 经典机器学习/图方法 | 正/负约束 | 多模态、时间与证据组合需自定 |

这些来源为方法基础，不证明 CoFrame 事件图优于现有通用方案。

## 7. 基线算法

1. 文件时间窗口聚类：按原始时间差固定窗口合并。
2. 单模态视觉相似度聚类：余弦阈值/层次聚类。
3. 无约束多模态平均相似度聚类。
4. 仅 CoAlign `EXACT_SYNC` 的时间重叠聚类。
5. CoFrame：带时间相容、负约束、多视角证据和增量版本的事件图。

## 8. 已有方法局限

- 相似度关系不传递：A≈B、B≈C 不能推出 A≈C。
- 固定时间窗口无法处理设备偏差和事件边界差异。
- 只有语义相似会把同地点不同活动合并。
- 只用精确同步会丢失无音频的同事件素材。
- 事件顺序来自相似度而非时间，容易生成虚假故事线。

## 9. 数学模型

### 9.1 异构图

\[
G=(V,E),\quad V=V_{\text{event}}\cup V_{\text{shot}}\cup V_{\text{asset}}\cup V_{\text{device}}\cup V_{\text{contributor}}\cup V_{\text{scene}}\cup V_{\text{subject}}
\]

边 `e=(u,v,r)` 包含关系类型、原始分 `s_e`、校准置信 `p_e`、证据集合 `Q_e` 和来源版本。`BELONGS_TO` 表示 shot→event，`SAME_EVENT` 表示跨视角事件归属关系。

### 9.2 镜头对多模态证据

对镜头 `u,v`：

\[
s_{uv}=\sum_k w_k f_k(u,v)
\]

`f_k` 包括视觉语义、音频/语音、场景/主体标签、时间相容和重复证据。每个 `f_k` 归一化到 `[0,1]`；`w_k` 来自开发集校准/用户偏好，保存版本。

若开发集足够，可学习：

\[
y_{uv}=\sigma(b+\sum_k\beta_k f_k)
\]

`y` 必须经过校准；否则只称原始分。

### 9.3 事件、持续时间与粒度

事件不是“时间重叠的一堆镜头”。定义事件 `e`：

\[
e=(id,label,granularity,I^{core},I^{context},S_e,T_e),
\]

其中：

- `granularity∈{MACRO,MESO,MICRO}`，例如“登山活动”/“登顶合影”/“合影中的挥手”；
- `I_core` 是事件核心持续时间，允许有上下界；
- `I_context` 是可用于判断阶段和边界的上下文窗口；
- `S_e` 是支持镜头及其阶段；
- `T_e` 是事件时间状态：`EXACT/APPROXIMATE/UNKNOWN`。

一个事件可由多个不重叠的镜头阶段组成。例如三个视频分别记录出发、途中和登顶，都属于同一次登山事件。镜头不重叠只能说明阶段不同，不构成 `DIFFERENT_EVENT`。

同一素材/镜头对必须指定比较粒度。跨粒度关系使用 `PART_OF`，不能把“半小时登山事件”和“两秒挥手事件”直接按原子同事件合并。

关系定义：

| 关系 | 含义 |
| --- | --- |
| `SAME_EVENT` | 同一粒度下属于同一事件，可覆盖不同阶段/不重叠时段 |
| `OVERLAP` | 可靠修正后拍摄区间有时间交集，只是时间关系 |
| `SIMULTANEOUS` | 有共同物理瞬间的显式锚点/校准证据 |
| `BEFORE/AFTER` | 有时间或事件阶段证据支持的先后 |
| `ALTERNATIVE_VIEW` | 同事件且视角/来源互补或重复的可解释关联 |
| `DIFFERENT_EVENT` | 有显式负证据/可靠上下文证明为不同事件 |
| `UNKNOWN` | 不足、冲突或未比较；不得转化为正/负关系 |

### 9.4 时间相容与正负证据

在精确映射下，把镜头区间映射为参考时间：

\[
\tilde I_u=[\tilde s_u,\tilde e_u).
\]

当 `\tilde e_u \le \tilde s_v` 时，只能支持 `BEFORE`，不能推出不同事件。区间重叠只能支持 `OVERLAP`，不能推出 `SAME_EVENT` 或 `SIMULTANEOUS`：

\[
\mathrm{compat}_{uv}\in\{\text{compatible},\text{incompatible},\text{uncertain}\}.
\]

事件相容性来自：

- 语义/主体/场景/语音内容；
- 事件粒度与阶段上下文；
- 精确时间窗和已知事件流程；
- 位置/活动边界（经授权且非精确位置泄露）；
- 现有用户约束和同事件传播证据。

即使两个镜头拍摄区间相距远，只要处于同一事件持续/上下文范围并有阶段证据，仍可为 `SAME_EVENT`。同地点不同日期、同时间不同地点、相似背景不同主体等需要至少一类可靠负证据才能成为 `DIFFERENT_EVENT`；证据不足保持 `UNKNOWN`。

`uncertain` 不能变成 must-link 或 must-not-link。候选边未生成仅表示“未评估/不相似候选”，不能被解释为 known negative。

### 9.5 硬约束聚类与等价关系

设 `e_uv∈{0,1}` 表示同一原子事件。模型必须满足聚类等价关系：

\[
e_{uu}=1,\quad e_{uv}=e_{vu},
\]

\[
e_{uv}+e_{vw}-e_{uw}\le1\quad\forall u,v,w.
\]

如采用簇分配 `z_{uc}∈{0,1}`，则 `Σ_c z_uc=1`，`e_uv=Σ_c z_uc z_vc` 的线性化必须与等价关系一致。硬约束：

- 用户明确 `SAME_EVENT`：`e_uv=1`；
- 用户明确 `DIFFERENT_EVENT`：`e_uv=0`；
- 只有经规则证明必然不相容的证据才进入显式 cannot-link；
- `UNKNOWN` 和未比较对不产生 `e_uv` 必须取 0/1 的约束；
- `UNKNOWN` 不产生硬边；
- 授权撤回的镜头从可展示图移除/标记。

must-link/cannot-link 存在直接冲突或经传递性导出的 `1=0` 时，整个相关分量返回 `CONSTRAINT_CONFLICT`，不能通过降低权重“忽略”一条用户约束。

软目标只用于未受硬约束的对：

\[
\min_{e}\sum_{(u,v)\notin\mathcal H} c_{uv}(e_{uv}),
\]

其中 `c_uv(1)=1-p_uv`、`c_uv(0)=p_uv`，`p_uv` 是校准/原始同事件证据。`DIFFERENT_EVENT` 的显式负证据可作为 cannot-link；有限 `λ` 惩罚不能宣称硬约束。

### 9.6 传递性保护与桥接

对候选簇 `C`：

\[
\mathrm{valid}(C)=\land_{(u,v)\in C}\left[\mathrm{compat}(u,v)\ne false\right]\land\mathrm{evidence\_density}(C,C)\ge\tau
\]

不能用单个桥接边把两个矛盾子簇合并。需要簇级最小覆盖、冲突率和桥接边的证据强度检查。A与B相似、B与C相似，但A与C存在显式不同事件证据时，硬 cannot-link 必须在聚类中成立，候选桥接边被拆分并记录冲突。

### 9.7 事件顺序

精确时间给出候选方向图。对事件 `c_k`、`c_l`，若所有边界证据支持 `end_k≤start_l`，可生成 `BEFORE`；存在重叠或标签冲突则保留 `OVERLAP/UNKNOWN`。没有可靠时间/事件阶段证据时保持 `UNKNOWN`。方向边必须无环。若出现环：

- 检查时间变换错误；
- 降低弱边状态；
- 不任意删除证据来制造 DAG。

### 9.8 重复/关键片段

完全重复可用媒体 SHA-256；近重复用视觉 perceptual hash/镜头嵌入 + 音频指纹 + 时间一致性。`DUPLICATE` 不等于删除原镜头。

关键片段评分候选：

\[
\kappa_i=\alpha Q_i+\beta E_i+\gamma V_i+\delta K_i-\eta R_i
\]

`Q` 质量、`E` 事件代表性、`V` 视角补充、`K` 用户关键性、`R` 重复惩罚。权重必须通过用户/实验验证。

## 10. 数据结构

```python
@dataclass(frozen=True)
class Node:
    id: UUID
    kind: NodeKind
    target_id: UUID | None
    evidence_version: str


@dataclass(frozen=True)
class Edge:
    source: UUID
    target: UUID
    relation: Relation
    score_raw: float
    confidence: float | None
    evidence_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class EventGraphSnapshot:
    version_id: UUID
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    input_manifest_hash: str
```

算法内存使用：

- `nodes` 索引 ID→节点；
- `adj` 稀疏邻接；
- `component/community` 映射；
- 候选索引用向量近似检索，实际边只保留 top-k/阈值候选；
- 历史版本不复制全部大特征，只引用版本化对象。

## 11. 拟研究的自主改进

1. 对事件聚类同时使用时间相容与语义证据，不只固定窗口。
2. 为事件/边保存“证据、来源、状态、用户修正”的可解释结构。
3. 对桥接边和簇级一致性进行验证，抵抗相似度传递误差。
4. 对不确定顺序返回不确定关系。
5. 增量更新只重建受影响连通分量/邻近事件，生成新版本。
6. 将素材来源、设备、成员和授权状态作为一等图元，支持产品权限与解释。

## 12. 完整算法伪代码

```text
BUILD_EVENT_GRAPH(shots, features, alignments, prior_graph, constraints):
  candidates = candidate_neighbors(shots, features, alignments)
  graph = initialize_nodes(shots, assets, devices, contributors, scenes, subjects)

  for each compared pair (u,v) in candidates:
      evidence = fuse_visual_audio_speech_scene(u,v,features)
      time_relation = assess_time_relation(u,v,alignments)
      score, confidence = score_same_event(evidence,event_context)
      negative_evidence = assess_explicit_different_event(u,v,evidence)

      if user_says_same(u,v):
          add_hard_same(u,v)
      else if user_says_different(u,v):
          add_hard_different(u,v)
      else if negative_evidence.is_reliable:
          add_hard_different(u,v,reason=negative_evidence.code)
      else if score >= config.edge_threshold:
          add_soft_same_candidate(u,v,score,evidence)
      else:
          add_relation_assessment(u,v,SAME_EVENT,UNKNOWN)

      record OVERLAP/SIMULTANEOUS/BEFORE/AFTER as temporal evidence only;
      never derive SAME_EVENT from overlap or DIFFERENT_EVENT from non-overlap

  if hard_same_different_constraints_conflict():
      return CONSTRAINT_CONFLICT
  clusters = constrained_clustering_with_exact_equivalence(graph, hard_constraints)
  clusters = validate_clusters(clusters, event_granularity, context, evidence_density)
  clusters = merge_only_if_cluster_gate(clusters)
  events = materialize_events(clusters, quality, key_shot_score)
  order_graph = infer_time_relations(events, alignments)
  prune_or_mark_conflicting_order_edges(order_graph, never_force_false_order=True)
  deduplicate_shots(events, hashes, audio, visual, time)
  graph.add_edges(BELONGS_TO, SAME_EVENT, BEFORE, AFTER, OVERLAP,
                  SIMULTANEOUS, DIFFERENT_EVENT, ALTERNATIVE_VIEW,
                  DUPLICATE, PART_OF,
                  with evidence/confidence/version)
  return validate_and_version(graph)
```

增量版本：

```text
UPDATE_EVENT_GRAPH(prior, changed_shots):
  dirty = affected_components(changed_shots) ∪ neighbors(changed_shots)
  rebuild only dirty candidate edges/clusters
  copy unaffected event IDs only if evidence and boundaries unchanged
  produce new graph version; record copied/recomputed nodes
```

## 13. 时间复杂度

设镜头数 `S`、候选边 `P`、特征维度 `d`、每次 ANN 查询成本 `q`、簇合并成本 `c`：

- 候选检索：`O(S q)`；
- 边打分：`O(P d)`（若向量维度为 d）；
- 约束聚类：依赖方法，层次/图基线可近似 `O(P log S)`，相关聚类/优化可能更慢；
- 顺序边验证：`O(E log E)` 或按区间排序 `O(E log E)`；
- 增量更新：与受影响分量/邻域相关，不保证对所有输入都低于全量重建。

实现报告必须用真实 S/P/配置测时，不把大 O 当作性能结论。

## 14. 空间复杂度

内存为 `O(S + P + E)` 加向量缓存。大规模时不把所有 shot 全分辨率帧常驻；从对象存储读取 embedding/keyframe。候选索引可分批构建，历史版本仅引用。

## 15. 参数及阈值设计

| 参数 | 候选初值 | 说明 |
| --- | --- | --- |
| 每镜头候选邻居 k | 10—50 探索 | 越小快但召回低 |
| 语义边阈值 | 开发集确定 | 不能单靠视觉 |
| 时间重叠容差 | 由 PTS/帧率/对齐不确定性定 | 事件边界允许核心区间 |
| may-link 最小支持 | ≥2 类证据或强任务证据 | 防止单模态误差 |
| must-link/cannot-link | 布尔硬约束 | 不可用有限权重替代；冲突直接报告 |
| 簇最小密度 | 开发集 | 桥接错误防护 |
| 重复 F1 阈值 | 实验确定 | 不得宣称固定效果 |
| 事件核心/上下文时间窗 | 按事件粒度与活动定义 | 不重叠不等于不同事件 |

## 16. 边界条件

- 单镜头事件仍可存在，不应强行拼接相似素材。
- 同一事件可包含多个不重叠阶段；事件核心区间和上下文区间分别保存。
- 时间不重叠只形成先后/阶段关系；时间重叠只形成时间重叠，不自动形成同事件/共同瞬间。
- 未比较/候选缺失保持 `UNKNOWN`，不等于 `DIFFERENT_EVENT`。
- 两个不同层级事件可存在 `PART_OF`，不能错误合并原子事件。
- 所有素材 UNKNOWN 对齐时仍可按事件级证据生成 event-only 图，但事件时间不得精确。
- 相似关系 A-B、B-C 存在但 A/C 时间不相容，必须拆开。
- 无共享视角的重叠可能产生复合事件，不可强行合并。
- 用户 must-link/cannot-link 直接或传递冲突时，不能通过加权忽略，必须报告 `CONSTRAINT_CONFLICT`。
- 授权撤回后节点/边 tombstone，不能向无权限用户提供隐藏内容。
- 递归/循环边、悬空引用必须拒绝提交。

## 17. 失败案例

- 同一校园同一舞台的不同活动；
- 同一次登山活动的三个不重叠视频；
- 同一地点不同日期的活动；
- 同一时刻不同地点发生的不同事件；
- 相似背景但不同主体活动；
- A与B相似、B与C相似、A与C明确不兼容；
- 人工 same/different 约束冲突；
- 新增素材导致局部事件图调整；
- 同一首歌/同一背景音乐；
- 相似人群和服装；
- 镜头非常短、关键帧无信息；
- 多视角但时间只有事件级证据；
- 事件边界因重叠拍摄不一致；
- 跨设备时间变换错误；
- 增量更新导致旧事件 ID 迁移；
- 重复视频/近重复片段混合音频；
- 低质量但叙事关键镜头被质量分数压低；
- 用户修正冲突未被解释。

### 17.1 必做设计级反例

| 反例 | 预期 |
| --- | --- |
| 登山出发、途中、登顶三段不重叠 | 可由阶段/上下文/语义支持 `SAME_EVENT`，时间关系为 `BEFORE` |
| 同一地点不同日期 | 不能仅因场景相似合并；有日期/可靠时间/事件证据时 `DIFFERENT_EVENT`，否则 `UNKNOWN` |
| 同一时刻不同地点 | 时间重叠不等于同事件；地点/语义证据决定不同或未知 |
| 相似背景不同主体 | 须比较主体活动证据，不足则 `UNKNOWN` |
| A~B、B~C、A-C 明确不兼容 | 硬 cannot-link 生效，桥接候选被拆开 |
| 人工 must-link 与 cannot-link 冲突 | 返回约束冲突，不输出确定图 |
| 新增素材只影响局部 | 产生新图版本，未受影响事件/证据保持可追溯 |

这些反例是 Phase 00 的人工数学审查设计，不是已运行测试。

## 18. 拒绝及降级机制

| 条件 | 输出 |
| --- | --- |
| 无足够时间证据 | 事件时间状态 UNKNOWN/APPROXIMATE |
| 语义有支持但时间冲突 | 不合并；保留 `UNKNOWN` |
| 只有单弱边 | 不作为 must-link |
| 簇桥接冲突 | 分裂为候选簇并报告 |
| 顺序矛盾 | 标记 `UNKNOWN/OVERLAP`，不造 DAG |
| 模型/特征不可用 | 使用可用模态降级，记录缺失 |
| 依赖授权失效 | 删除/taint 下游节点，任务停止 |

## 19. 对照实验方案

同一真实活动、同一镜头真值、同一授权，比较文件时间聚类、单视觉、无约束多模态、仅精确时间、CoFrame 约束事件图。报告：

- 事件关联 P/R/F1；
- ARI/NMI；
- 时间顺序准确率；
- 重复检测 F1；
- 错误合并/拆分率；
- 增量耗时；
- 修正前后影响范围；
- 失败样例。

## 20. 消融实验

- 去时间相容/去精确时间边；
- 去负约束/去桥接验证；
- 去音频/语音/视觉各模态；
- 去重复检测；
- 去增量更新；
- 固定窗口 vs 事件约束；
- 用户修正 off/on。

## 21. 参数敏感性分析

扫描邻居数、边阈值、簇密度、时间容差、模态权重、桥接 λ。报告 P/R、错误合并/拆分、耗时随参数变化；检测某活动阈值是否过拟合。

## 22. 可解释性

图查看器可显示：

- 节点对应的镜头/素材/来源；
- 边的证据类型和原始分/置信；
- 哪些约束阻止合并；
- 时间关系来自 exact/event-only；
- 关键片段评分分解；
- 用户修正与自动结果冲突。

算法日志不打印原始私密转写全文，只显示可授权摘要/引用 ID。

## 23. CPU 环境可行性

优先使用轻量视觉嵌入/传统特征、ANN 候选、稀疏图、分批候选。NetworkX 可用于基线和中小图；对大规模正式路径可自研稀疏结构。当前没有实际模型/性能测量，因此 CPU 可行性只是待验证假设。

## 24. 实际实现与测试计划

Phase 05：

- 纯 Python `eventgraph` 包；
- 小规模合成图测试传递性、负约束、时间不相容；
- 真实标注活动；
- 版本化图导出；
- 增量更新稳定性；
- 错误边注入和失败分析；
- API/Worker 集成在算法测试后。

## 25. 与正式产品集成

Worker 从授权快照生成 `EventGraphVersion`，API 发布后 Android 可浏览。事件图节点/边写入 MySQL；不引入图数据库。时间线引用事件 ID 和 graph version，DeltaEdit 使用依赖边计算影响范围。授权撤回触发图版本重建与 tombstone。

## 26. 尚未解决的问题

- 事件边界定义和标注者一致性；
- 跨视角主体/场景标签的可替换模型；
- 多模态分数校准与用户修正融合；
- 事件图增量算法的效果/性能；
- 事件 ID 在增量更新中的稳定性策略；
- 视觉相似度传递错误的可证明阈值；
- 与现有事件聚类/图方法的创新差异；
- 真实大活动的图规模与内存。
