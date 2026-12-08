# EventGraph v0.1 自主算法设计

## 1. 输入输出

输入为版本化 `EventShot`：

- 稳定 shot/asset/viewpoint 身份；
- 源区间与可选的 CoAlign 映射区间；
- `EXACT_SYNC/OFFSET_ONLY/EVENT_ONLY/UNKNOWN` 对齐状态；
- 质量、风险、关键帧、视觉嵌入、场景/活动/授权主体；
- 音频指纹 token、语音 token 和质量采样；
- 用户硬约束。

输出为不可变 `EventGraphResult`：候选、事件、Shot/Event 节点、关系、支持与
拒绝理由、重复组、重要性、未知 assessment、约束冲突和指标。

## 2. 事件候选

长镜头按轻量变化分数拆分：

\[
c_t=0.45\Delta_{visual}+0.20\Delta_{audio}
 +0.25\Delta_{semantic}+0.10motion
\]

当 \(c_t\geq\tau_c\)、相邻段满足最短时长，并保留至少一个非空尾段时建立边界。
一个镜头可产生多个候选，一个事件也可包含多个镜头。无关键帧、无音轨和时间
未对齐均保留并记录原因。

## 3. 多模态证据

对候选对 \(u,v\)，可缺失证据集合为：

\[
Q_{uv}=\{T,V,A,S,Scene,Activity,Subject\}
\]

每个证据给出原始分和权重。总分只在可用证据上归一化：

\[
s_{uv}=\frac{\sum_{k\in Q}w_kq_k}{\sum_{k\in Q}w_k}
\]

质量风险降低视觉证据权重。该分数命名为 `score_raw`，不是校准概率。

为避免同一图像派生的视觉和场景标签被重复计数，严格同事件门禁至少需要两类
独立内容组：

- 图像/场景；
- 音频/语音；
- 活动/授权主体。

CoAlign 时间重叠只证明时间相容，不证明同一事件。单视觉或单场景相似最高只能
输出 `POSSIBLY_SAME_EVENT`。`OFFSET_ONLY` 不升级为精确共同瞬间；跨 CoAlign
分量不比较绝对局部时间。

## 4. 时间约束

仅同一 `alignment_component_id` 内，映射区间可产生：

- 重叠：时间相容证据；
- 上下文内阶段间隔：弱时间相容；
- 超长间隔：该对不能因内容分数自动合并，但不直接写成
  `DIFFERENT_EVENT`。

事件时间状态：

- 所有成员同分量且均为 `EXACT_SYNC`：`EXACT`；
- 有映射但非全部精确：`APPROXIMATE`；
- 缺少映射或跨分量：`UNKNOWN`。

## 5. 约束聚类

用户 SAME/DIFFERENT 是硬约束。先做 must-link 并检测 must/cannot 冲突。
软合并采用簇级直接证据密度，而非单链：

\[
\rho(C_i,C_j)=
\frac{\#(SAME\text{ links between }C_i,C_j)}
{|C_i||C_j|}
\]

合并要求：

\[
\rho\geq\tau_d,\quad
\min s_{uv}\geq\tau_l,\quad
\text{no DIFFERENT link},\quad
\text{phase span within context}
\]

若候选 B 与 A、C 均有近似等强 SAME 证据，而 A/C 明确冲突，则 A-B 和 B-C
都被视为歧义桥，不按哈希或输入顺序任意选边。

## 6. 重复与多视角

重复类型包括：

- `EXACT_FILE`：源身份与区间一致；
- `SAME_SOURCE_OVERLAP`：同源重叠或裁剪；
- `TRANSCODE_OR_CROP`：同源视觉近重复；
- `VISUAL_NEAR_DUPLICATE`：不同源但 pHash/视觉门禁一致。

重复归并只生成组，不删除任何原始素材。独立视角计数按 asset/viewpoint 计算；
重复组不增加多视角覆盖。

## 7. 事件图关系

节点包括 EVENT 和 SHOT；关系包括：

- `PART_OF`；
- `ALTERNATIVE_VIEW`；
- `NEAR_DUPLICATE`；
- `BEFORE/AFTER/OVERLAP/SIMULTANEOUS`；
- 用户 `CONFLICTS` 和可解释的 `POSSIBLY_RELATED`。

事件顺序只在两个事件都有 `EXACT` 时间时推断。关系图建立后做环检测；不能被
时间解释的环不会被静默保留成 DAG。

## 8. 重要性与创作价值

事件分别保存：

- 信息量；
- 多视角覆盖；
- 时间覆盖；
- 技术质量；
- 原声/语音价值；
- 新颖性；
- 证据可靠性；
- 加权创作分。

技术质量与创作价值不合并为删除条件。暗光、运动、无音轨或语义不足的事件仍
保留并给出原因。

## 9. 增量更新

从变更镜头出发：

1. 纳入其原事件成员和用户约束关联镜头；
2. 加入直接同事件/可能同事件/不同事件候选邻域；
3. 只重建受影响候选连通区域；
4. 复制未受影响事件、节点、边、assessment 和重复组；
5. 重新验证事件时间关系与 DAG；
6. 产生新不可变版本，并记录 `recomputed_shot_ids/copied_shot_ids`。

事件 ID 由排序后的候选集合确定；证据不变时稳定。该局部性不保证所有输入下都
优于全量重建，实际耗时必须按数据测量。

## 10. 复杂度与失败条件

设候选数 \(N\)、比较对 \(P\)：

- pair budget 为 \(O(1)\) 配置上限；
- 证据打分 \(O(P\cdot d)\)；
- 凝聚簇检查最坏 \(O(N^3)\)，当前由最大候选数限制；
- 边/关系验证约 \(O(E\log E)\)。

预算耗尽返回 `PAIR_BUDGET_EXCEEDED`；用户硬约束冲突返回
`CONSTRAINT_CONFLICT`；不连通或时间未知保留 `UNKNOWN/PARTIAL`，不伪造时间顺序。
