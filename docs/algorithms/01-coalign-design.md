# CoAlign 跨设备时空语义对齐算法设计 V1.1

> 状态：Phase 00 设计，`NOT_IMPLEMENTED`。本文伪代码、参数和指标均为研发计划，不是运行结果。

## 1. 研究背景

多人拍摄的素材通常没有共同时钟。文件时间可能来自不同设备时钟，媒体 PTS 只描述各自流内部时间，设备时区/元数据也可能错误。单纯使用视觉相似会把“同地点”误判为“同一时刻”；单纯音频指纹在无声音、重复音乐和噪声场景中会失败。

CoAlign 的目标是同时回答两个不同问题：

1. 两段素材是否存在足够证据恢复共同时间坐标（`EXACT_SYNC`）？
2. 若不能恢复精确时间，是否至少有共同事件证据（`EVENT_ONLY`）？
3. 若两类证据都不足或冲突，是否应拒绝输出（`UNKNOWN`）？

## 2. 问题定义

给定素材集合 `A={a_1,...,a_n}`、每段素材的媒体 PTS、设备/文件时间、音频和可选视觉/语音特征，估计：

- 素材对状态 `s_ij ∈ {EXACT_SYNC, EVENT_ONLY, UNKNOWN}`；
- 对 `EXACT_SYNC` 对，时间映射 `T_ref = f_i(τ_i)`；
- 对 `EVENT_ONLY`，同一事件关系和证据，但无精确偏移；
- 每个素材对的证据、不确定性、拒绝原因；
- 按可靠精确边形成的连通分量，不跨分量虚构同步。

其中 `τ_i` 是源媒体内部时间，`T_ref` 是选定参考设备/活动时间。

## 3. 输入条件

每个 Asset/Shot 输入至少包含：

- `asset_id`、`project_id`、`source_device_id?`；
- 源媒体时长与 PTS 时间基 `{num,den}`；
- `capture_time_raw_us?`、`capture_timestamp_source`、`timezone_offset_min?`；
- 音频是否可用、采样率/声道/标准化策略；
- 可替换音频指纹/视觉/语音特征及提取器版本；
- 特征参数哈希、授权状态和媒体授权版本。

缺失音频、缺失元数据、错误时间戳都是正常输入状态，不是用默认 0 替代的错误。

## 4. 输出定义

```json
{
  "pair": ["asset-a", "asset-b"],
  "status": "EXACT_SYNC",
  "offset_observation_us": -420120,
  "uncertainty_us": 35,
  "confidence": 0.93,
  "evidence": [
    {"type": "AUDIO_HASH", "inliers": 37, "score_raw": 0.91},
    {"type": "SPEECH", "score_raw": 0.72}
  ],
  "reasons": []
}
```

输出还包括每分量 `TimeTransform`、内点/残差、算法参数和可视化锚点。`EVENT_ONLY` 不填精确 `offset_observation_us`；`UNKNOWN` 必须保留拒绝原因。

## 5. 适用范围与假设

适用：

- 不同手机拍摄、可能在时间上重叠或同一活动内相邻的素材；
- 有或没有共同声音；
- 可提供可校准的音频/视觉/语音证据；
- 设备数量初期为 2—10，时长为主的活动中短素材。

假设：

- 媒体 PTS 在其自身时间基下可用；损坏 PTS 先修复或拒绝；
- 音频采样时钟在短片段内近似稳定；
- 音频指纹匹配只给出信号时间对应，不等同于声源物理发生时刻；声源传播延迟和录制管线延迟必须被估计、限制或计入不确定性；
- 视觉语义相似可能只是场景相似，不能单独证明时间重合；
- 文件元数据是不可信但有弱先验价值；
- 用户或参考设备可提供少量人工锚点。

## 6. 相关研究与成熟方法

| 方法 | 代表来源 | 可复用 | 局限 |
| --- | --- | --- | --- |
| 频谱星座指纹 | Wang, ISMIR 2003，<https://ismir.net/conferences/ismir2003/> | STFT、谱峰、哈希对、偏移投票 | 重复音乐、翻录、噪声 |
| 多机位 landmark 互相关 | Bryan et al., ICASSP 2012，DOI `10.1109/icassp.2012.6288396` | 候选锚点与多机位同步图 | 共同信号不足/离群点 |
| 鲁棒最小二乘/Huber | 稳健统计基础方法 | 全局偏移与离群抑制 | 需要可辨识图与合理尺度 |
| 互相关/DTW | 信号处理基线 | 单对音频/视觉验证 | 长时间复杂运动不直接适用 |
| 图连通分量 | 图论基础 | 不连通时限定求解范围 | 不能替代证据质量判断 |

论文信息已由 Crossref 核实；尚未复现论文实验。CoAlign 的自主候选是“多模态校准证据 + 状态分离 + 全局拒绝”，其创新幅度尚未证明。

## 7. 基线算法

1. **文件时间排序**：按 `capture_time_raw_us` 排序，不做映射。
2. **元数据时间差匹配**：设备/文件时间差作为 offset。
3. **单模态音频指纹**：一对素材的音频偏移直方图峰值。
4. **单模态视觉关联**：帧/片段相似度 + 视觉时序匹配。
5. **两两匹配不做全局优化**：使用每对最佳偏移。
6. **CoFrame 候选融合**：多模态证据、稳健约束图与三态拒绝。

## 8. 已有方法局限与 CoAlign 改进假设

- 现有音频匹配通常输出相似度或最佳偏移，不区分“同事件”与“精确同步”。
- 视觉嵌入擅长语义相似，不足以保证同一时刻；不能把 cosine 相似度当 offset。
- 两两最佳匹配可能循环不一致，错误边会传播到全体。
- 同一背景音乐可制造很多候选偏移，需要峰值锐度、持续支持与非音乐证据。
- 设备时钟可能漂移；只有足够时间跨度才能估计仿射模型。

CoAlign 拟研究：

1. 物理时间锚点与语义关联的显式状态机；
2. 证据校准后的加权约束图；
3. 不连通分量分段求解；
4. 循环冲突与内点残差触发的局部拒绝；
5. 人工修正作为高优先级但可审计的边。

## 9. 数学模型

### 9.1 时间坐标

源素材 `i` 的时间 `τ_i` 以秒或微秒表达，来自 PTS/时间基换算。设平移映射：

\[
T_{\mathrm{ref}} = \tau_i + b_i
\]

选参考素材 `r` 作为 gauge，令 `b_r=0`。对于素材 `i,j` 的一个物理同时锚点 `m`，若源时间分别为 `τ_{i,m},τ_{j,m}`：

\[
\tau_{i,m}+b_i=\tau_{j,m}+b_j
\Rightarrow
(b_j-b_i)-(\tau_{i,m}-\tau_{j,m})=0.
\]

令观测差：

\[
\Delta_{ij,m}=\tau_{i,m}-\tau_{j,m}.
\]

则同一锚点满足 `b_j-b_i=Δ_{ij,m}`。这是固定的符号方向；实现中必须对同一对强制 `i<j`，避免正负翻转。

### 9.2 鲁棒全局平移与 gauge

每个可靠素材对给一个规范方向的观测 `D_ij` 与权重 `w_ij>0`：

\[
\min_b \sum_{e=(i,j)} w_{ij}\rho\left((b_j-b_i)-D_{ij}\right)
\quad\text{s.t.}\quad b_r=0,\ r\in V_C,
\]

其中 `C` 是一个可靠精确边连通分量，`r` 是该分量的唯一参考素材。

不能使用 `λΣ_i b_i` 作为参考约束：目标只依赖 `b_j-b_i`，对任意常数 `c` 有 `b→b+c` 的不变性；加入线性项会人为选择使 `Σb` 变小的平移，却仍没有定义真实参考，且 `λ` 与边权尺度耦合。正确做法是每个分量显式固定一个参考点。

参考选择：

1. 优先选择用户确认且物理传播/管线延迟已校准的素材；
2. 否则在分量内选择可靠锚点支持最多、证据跨度最大、元数据冲突最少的素材；
3. 参考选择写入 `TimeTransform` 和审计记录；
4. 参考只定义一个分量的局部坐标，不跨分量建立绝对时间。

`ρ` 候选 Huber：

\[
\rho_H(r)=
\begin{cases}
r^2,& |r|\le\delta\\
2\delta|r|-\delta^2,& |r|>\delta
\end{cases}
\]

用 IRLS 迭代求解。令基础证据权重为 `w_e`，当前残差：

\[
r_e^{(t)}=(b_j^{(t)}-b_i^{(t)})-D_{ij}.
\]

有效权重：

\[
\tilde w_e^{(t)}=
\begin{cases}
w_e,& |r_e^{(t)}|\le\delta\\
w_e\,\delta/|r_e^{(t)}|,& |r_e^{(t)}|>\delta.
\end{cases}
\]

`r_e=0` 时直接使用 `w_e`，不进行除零。每轮用加权图 Laplacian/稀疏加权最小二乘更新 `b`，并重新施加 `b_r=0`；直到参数变化和残差变化低于容差或达到迭代上限。可另测 Tukey 等鲁棒损失，但必须保存损失函数、尺度和收敛条件。

音频指纹投票方向必须统一：

- 若指纹返回 `o_{\rm fp}=t_j-t_i`，则规范观测为 `D_ij=t_i-t_j=-o_{\rm fp}`；
- 持久化和全局求解只接受规范方向 `i→j`；
- 反向边统一取负并交换端点；
- 若锚点包含不可忽略的传播/管线延迟 `ε_m`，残差应是 `(b_j-b_i)-D_ij-ε_m` 或把 `ε_m` 纳入区间不确定性；
- `D_ij` 不得直接解释为“设备时钟慢了多久”，它只是共同物理事件到各自媒体时间坐标的观测差。

### 9.2.1 错误边剔除与重新构图

完成一次分量求解后，对每条精确边检查：

- 标准化残差 `|r_e|` 是否超过与时间基、匹配不确定性、传播延迟相应的阈值；
- 支持该偏移的独立音频/视觉锚点数、覆盖时间跨度和峰锐度；
- 分量内有向循环闭合误差；
- 边是否仅由元数据或语义相似支持。

错误边不能直接从数据中抹去。将其置为 `SUSPENDED/REJECTED`，保存拒绝原因和证据，并从下轮精确约束图移除。删除后必须：

1. 在剩余精确边上重新计算连通分量；
2. 对被拆分/受影响的分量重新选择局部参考；
3. 重新求解平移/仿射参数；
4. 重新计算残差、循环和 `EXACT_SYNC` 门禁；
5. 重复直到没有边被移除或达到明确迭代上限。

删除一条边后图可能分裂，不能继续沿用旧分量的统一参考或旧精确状态。分裂后的新分量独立求解，跨分量关系保留为 `UNKNOWN`/`EVENT_ONLY`。

### 9.3 仿射时钟与可辨识性

若素材时间映射为：

\[
T_{\mathrm{ref}} = a_i\tau_i+b_i
\]

参考 `a_r=1,b_r=0`。一对同时锚点残差：

\[
r_{i,j,m}=a_i\tau_{i,m}+b_i-(a_j\tau_{j,m}+b_j).
\]

参数只有在：

- 分量内有足够独立锚点；
- 锚点覆盖足够长的时间跨度；
- 锚点不集中在同一个短窗口；
- 图的 anchor 不产生平移/尺度混淆；
- gauge 后的有效设计矩阵满列秩；
- 设计矩阵条件数低于经验阈值；
- 各非参考素材有足够的不同时间锚点，而非只集中在一个瞬间

时才可辨识。默认先估平移；只有长视频/足够证据才允许仿射。设锚点跨度 `S_i`、最小跨度 `S_min`、最少独立簇 `K_min`，只有 `S_i≥S_min` 且簇数充分时才尝试漂移。

具体门控可按以下顺序：

1. 构造 gauge 后的锚点方程矩阵 `A_eff`；
2. 若 `rank(A_eff)<(2c-2)`（`c` 为分量素材数）则不估计仿射，退回平移；
3. 即使满秩，若归一化条件数 `κ(A_eff)` 过大、锚点跨度短或有效锚点只来自一个簇，也退回平移；
4. 平移仍无法通过证据/残差/参考门禁时返回 `UNKNOWN`，不输出精确同步。

阈值 `S_min/K_min/κ_max` 均由真实校准数据确定，不在 Phase 00 硬编码为已验证值。

### 9.4 音频指纹与偏移投票

对波形标准化后计算 STFT：

\[
S_i(f,t)=|\mathrm{STFT}(x_i)(f,t)|.
\]

提取局部谱峰，组成 anchor/target 频谱对哈希：

\[
h=(f_1,f_2,\Delta f,\Delta t).
\]

匹配到另一素材 hash 后，候选偏移：

\[
o=t_{\text{target}}-t_{\text{anchor}}.
\]

将匹配按 `o` 聚合为直方图：

\[
V(o)=\sum_m \exp\left(-\frac{(o-o_m)^2}{2\sigma^2}\right)\cdot \phi_m
\]

`φ_m` 可反映谱峰质量。峰值高度、锐度、内点数和覆盖率构成证据。重复播放音乐可能产生非常尖锐但语义错误的峰，因此必须与视频/语音/时间先验交叉检查。

### 9.5 多模态证据融合

对每对素材，原始证据 `z_k∈[0,1]`：

- 音频峰/内点/锐度；
- 视觉瞬态/区域证据；
- 语音词序列/时间；
- 元数据先验。

候选校准：

\[
p_{ij}=\sigma\left(\beta_0+\sum_k\beta_k z_{k,ij}\right)
\]

但只有开发集标注足够时才能称为校准概率。否则保留 `score_raw`，并使用保守规则/阈值。权重不根据测试集随意调参。

## 10. 数据结构

```python
# 设计级伪类型，不是实现
@dataclass
class AnchorEvidence:
    kind: Literal["AUDIO_HASH", "VISUAL", "SPEECH", "METADATA", "USER"]
    source_i_ticks: int
    source_j_ticks: int
    time_base_i: Rational
    time_base_j: Rational
    score_raw: float
    support_count: int
    producer_version: str


@dataclass
class PairObservation:
    asset_i: AssetId
    asset_j: AssetId
    delta_us: int | None
    uncertainty_us: int | None
    evidence: list[AnchorEvidence]
    status: SyncStatus


@dataclass
class ConstraintGraph:
    vertices: dict[AssetId, ComponentId]
    exact_edges: list[PairObservation]
    event_edges: list[PairObservation]
```

内部使用稀疏邻接表，`n` 个素材最多保存候选/可靠边，不构建稠密 `n×n` 完整矩阵。哈希索引键为指纹 hash，值包含素材/时间/质量。

## 11. 拟研究的自主改进

1. **三态状态机**：先验证精确时间锚点，再验证事件证据，最后拒绝。
2. **证据校准与可解释拒绝**：置信不是“最高视觉相似度”直接改名为概率。
3. **全局一致性检查**：两两峰候选必须在同一分量中无循环冲突。
4. **不连通分量求解**：允许局部可靠结果，不强迫所有设备进入同一时间轴。
5. **漂移门控**：只有锚点跨度足够时估计仿射，否则平移模型。
6. **人工锚点接口**：用户选中同一声/动作，作为有来源的高权重边，但不静默删除算法证据。

以上是研究假设，未证明相对现有鲁棒同步方案有创新优势。

## 12. 算法伪代码

```text
COALIGN(assets, features, config):
  normalize time bases; reject invalid PTS; create candidate pairs
  graph_exact = empty
  event_matches = []
  for each candidate pair (i,j):
      audio = match_audio_fingerprints(i,j,config.audio)
      visual = match_visual_temporal_evidence(i,j,config.visual)
      speech = match_speech_sequence(i,j,config.speech)
      metadata = weak_metadata_prior(i,j)
      evidence = validate_and_score(audio, visual, speech, metadata)
      if has_physical_anchor(evidence) and quality_gate(evidence,config.exact):
          delta, uncertainty = estimate_pair_translation(evidence)
          graph_exact.add_edge(i,j,delta,uncertainty,evidence)
      else if has_event_evidence(evidence,config.event):
          event_matches.append(EventOnly(i,j,evidence,reason="NO_EXACT_ANCHOR"))
      else:
          event_matches.append(Unknown(i,j,evidence,reason="INSUFFICIENT_OR_CONFLICT"))

  repeat:
      old_edge_set = graph_exact.edges
      for each connected component C of graph_exact:
          r = select_reference_asset(C)
          b = robust_translation_solve(C, gauge=r)
          if affine_identifiable(C):
              transform = robust_affine_solve(C, gauge=r)
          else:
              transform = translation_transform(b)
          residual, cycles = validate_component(C, transform)
          for each bad edge e:
              graph_exact.reject(e, reason=reason_code(e))
      if graph_exact.edges == old_edge_set:
          break

  for each NEW connected component C of graph_exact:
      r = select_reference_asset(C)
      solve translation/affine again
      revalidate residual/cycle/coverage
      if exact_gate passes:
          emit exact transforms in local reference C
      else:
          downgrade C edges to EVENT_ONLY or UNKNOWN

  emit evidence, status, rejection reasons, transforms
```

关键实现要求：

- 先固定素材对排序 `(i,j)`。
- `D_ij=τ_i-τ_j`；若底层返回 `o_fp=τ_j-τ_i`，转换 `D_ij=-o_fp`。
- 每分量只设 `b_r=0`，不得用线性惩罚替代 gauge。
- `estimate_pair_translation` 返回集合内中位偏移与离散度，不把单个峰值当唯一事实。
- 全局求解后重新检查每条边；不可因模型拟合出一个数就保留坏边。删边后重新求分量、参考、参数和门禁。
- downgrade 必须有明确原因码，前端不能显示假的毫秒偏移。

## 13. 时间复杂度

设：

- 素材数 `n`；
- 候选对 `P≤n(n-1)/2`；
- 音频哈希/峰匹配总量 `H`；
- 每个匹配/投票条目数 `M`；
- 精确边数 `E`；
- IRLS 迭代 `I`；
- 候选视觉帧/对 `V`。

草稿：

- 候选元数据筛选：`O(P)`；
- 音频哈希构建/匹配：`O(H)` 平均字典查找，最坏受重复峰碰撞影响；
- 偏移投票：`O(M)`；
- 视觉时间匹配依赖方法，基线可视为 `O(V log V)` 或 `O(V^2)`，需按实现说明；
- 连通分量：`O(n+E)`；
- 平移 IRLS：`O(I E)`（稀疏）；
- 仿射稀疏加权最小二乘：取决于求解器，候选 `O(I(d n+E))` 或分解成本；
- 存储：指纹索引/边/证据 `O(H+E+M)`，不得整段原始视频常驻内存。

## 14. 空间复杂度

主要内存为音频指纹/峰和候选证据。如果单段音频较长，可分段流式提取并淘汰过期 key；不能用 `O(video_pixels)` 存储整部视频。事件/图结果按边稀疏保存。

## 15. 参数及阈值设计

| 参数 | 初值候选 | 调整规则 |
| --- | --- | --- |
| STFT 帧长/跳步 | 依音频采样率选 1024/256 等候选 | Phase 04 小样本验证 |
| 谱峰邻域/数量 | 由峰值质量决定 | 记录敏感性 |
| 偏移峰锐度 | 开发集探索 | 测试集冻结 |
| 最小内点数 | 3 个独立支持候选 | 无音轨/短视频单独门控 |
| 最小内点比 | 初始 0.3 探索 | 与错误接受权衡 |
| 精确残差中位/P95 | 先以 100—200ms 区间探索 | 仅对合成/校准后的真值 |
| 仿射最小跨度 | 例如 30 分钟候选 | 长活动验证 |
| 精确状态校准阈值 | 开发集/交叉验证 | 不可用测试集调 |

表中数字是探索起点，不是已验收阈值。

## 16. 边界条件

- 单帧/极短音频无法产生稳定指纹，返回 `UNKNOWN`。
- 无音轨且视觉无瞬态，通常不能 `EXACT_SYNC`。
- 时间基非法或 PTS 倒序，先标记媒体异常。
- 素材对时间差异超出合理窗口时仍可由可靠短锚点恢复；不能用文件时间硬筛掉全部。
- 只有一个锚点可提供候选，但通常不足以全局精确同步。
- 设备时钟漂移只在长时间跨度可估；短视频默认平移。
- 两个不连通分量之间没有边，不输出相对 offset。
- 用户手动锚点与算法循环冲突时必须报告，不擅自覆盖。

## 17. 失败案例

必须纳入测试：

- 无共同声音/静音；
- 音频缺失；
- 强环境噪声；
- 同一背景音乐、重复播放、翻录；
- 多角度视觉差异大；
- 同地点不同事件；
- 相似风景但时间不同；
- 设备时钟错误/时区缺失/元数据被篡改；
- 长时间时钟漂移；
- PTS 或 VFR 异常；
- 不连通图；
- 一个错误锚点造成全局误差；
- 两对素材有多个合理但冲突的偏移峰。

## 18. 拒绝与降级机制

| 条件 | 输出 |
| --- | --- |
| 有物理锚点、内点/残差/一致性通过 | `EXACT_SYNC` |
| 有同事件证据但无可靠锚点 | `EVENT_ONLY` |
| 音频唯一证据但有多个同强度峰 | `EVENT_ONLY`/`UNKNOWN`，不猜 offset |
| 分量循环不可解释 | 相关边降级/拒绝 |
| 分量不连通 | 各分量分别求解，跨分量 UNKNOWN |
| 仅语义视觉相似 | `EVENT_ONLY` 至少不高于该状态 |
| 授权撤销 | 不输出可用媒体/分析结果，任务失败 |

## 19. 对照实验方案

使用同一冻结数据、授权范围、候选对和时间预算，比较：

1. 文件时间排序；
2. 元数据时间差；
3. 单音频指纹；
4. 单视觉关联；
5. 两两无全局优化；
6. CoFrame 多模态融合 + 鲁棒图。

输出同事件 P/R/F1、三态混淆矩阵、时间误差 median/P95、覆盖率、错误接受、拒绝、耗时、内存和设备数扩展。精确误差只在有真实参考标签时报告。

### 19.1 必做设计级测试样例

| 样例 | 构造/预期 |
| --- | --- |
| 正时间差 | 素材 j 的真桥接观测 `D_ij=+2.0s`，求解得 `b_j-b_i=+2.0s`；反向输入必须得到负值 |
| 负时间差 | `D_ij=-1.5s`，不得因直方图方向造成符号翻转 |
| 三素材循环一致 | `D_12+D_23+D_31≈0`，循环残差在容差内 |
| 错误约束边 | 注入偏离 30s 的离群边，应被拒绝且不污染正常边 |
| 删边后分裂 | 去掉桥边后形成两个分量，分别重设局部参考并停止跨分量输出 offset |
| 不连通图 | 两分量均有内部可靠边，只输出分量内变换 |
| 重复背景音乐 | 多个伪偏移峰不得仅凭音频获得高置信 `EXACT_SYNC` |
| 无音频素材 | 无视觉瞬态时保持 `UNKNOWN`/最多 `EVENT_ONLY` |
| 仿射欠定 | 所有锚点集中在一个短瞬间，秩/条件数/跨度门禁应退回平移 |
| 长视频漂移 | 足够分散锚点且跨度满足时估计仿射，并用另一段锚点验证 |

以上是设计审查案例，不是已执行单元测试。

## 20. 消融实验

- 去音频指纹；
- 去视觉/语音辅助；
- 去全局求解、只留两两；
- 去循环冲突检查；
- 去校准/拒绝；
- 平移 vs 门控仿射；
- 固定文件时间先验 vs 无先验；
- 人工锚点有无。

每项报告效果、错误类型、耗时/内存变化，不只报一个总分。

## 21. 参数敏感性

对以下做一维/小网格扫描：谱峰阈值、窗口、偏移峰锐度、内点比、残差阈值、状态阈值、仿射最小跨度。用开发/验证集选参，冻结后测试；报告不同活动的方差，识别对某个活动/设备过拟合的阈值。

## 22. 可解释性

每个状态解释：

- 识别了哪些锚点/时间区间；
- 每类证据贡献多少；
- 内点数、总候选数、偏移直方图锐度；
- 全局残差与循环冲突；
- 为什么降级/拒绝。

前端可绘制两段源时间轴与锚点连线。用户修正后，算法版本、锚点来源、影响边和重新求解结果可查。

## 23. CPU 环境可行性

候选路线以 NumPy/SciPy 和流式音频处理为主，不要求 GPU。主要成本是音频 STFT/哈希和视觉候选；Phase 04 应优先：

- 音频降采样到分析采样率；
- 只处理重叠候选时间窗口；
- 缓存指纹和视觉特征；
- 限制候选对与哈希桶；
- 大图/长音频分批。

当前环境尚无可信 FFmpeg，未做任何性能实测，不能承诺处理时间。

## 24. 实际实现与测试计划

Phase 04：

1. 纯 Python `coalign` 包，无 FastAPI/MySQL 依赖。
2. 合成信号单元测试已知平移/漂移。
3. 真实校准的多机活动数据，人工锚点标签。
4. 基线/消融脚本输出 artifact manifest。
5. 故障注入：无音轨、重复音乐、错误峰值、不连通、VFR。
6. API/Worker 集成只在算法通过纯包测试后进行。

## 25. 与正式产品集成

- Worker 读取已授权 Asset/feature 快照，生成 `AlignmentRun`、`AlignmentMatch`、`TimeTransform`、`AlignmentEvidence`。
- 结果提交前检查项目、授权、schema、引用。
- EventGraph 只消费完整快照；不得自行读取 MySQL。
- Android 展示三态、证据、锚点和人工修正入口；事件级不显示伪造毫秒偏移。
- 授权撤回使相关 run 结果不可用/失效并阻止后续使用。

## 26. 尚未解决的问题

- 手机音频压缩/降噪对指纹峰的影响；
- 同一背景音乐与公共广播的错误接受率；
- 多设备、长时漂移的最优模型选择；
- 视觉物理锚点的可靠检测方法；
- 语音文本对齐对同步门控的贡献；
- 标签采样误差与 200ms 目标的关系；
- 算法组合相对已有鲁棒同步方案的创新幅度；
- CPU 实时/批量性能。
