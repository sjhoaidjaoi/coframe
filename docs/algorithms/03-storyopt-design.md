# StoryOpt 创作约束驱动的自主叙事优化设计 V1.1

> 状态：Phase 00 设计，`NOT_IMPLEMENTED`。模型、伪代码和指标尚未实现或实验验证。

## 1. 研究背景

同一组共同经历素材可以产生不同影片：90 秒轻松校园回顾、朋友互动主线、登顶过程、保留现场原声或竖屏分享。大语言模型可理解自然语言，但直接让它决定所有镜头会遗漏硬约束、难以复现，并破坏局部编辑。

StoryOpt 将结构化创作意图与 EventGraph 结合，自主完成候选生成、镜头选择、顺序、裁剪、时长、转场和时间线验证。

## 2. 问题定义

给定已授权镜头候选 `I`、每个候选的源区间、时长、质量、语义相关和事件/视角关系、事件图 `G`，以及创作意图 `(hard, soft)`，求 canonical 时间线 `T`。

`T` 包括：

- 选择 `x_i∈{0,1}`；
- 先后 `p_ij∈{0,1}` 与直接相邻 `a_ij∈{0,1}`；
- 裁剪时长 `d_i`；
- 转场重叠 `τ_ij`；
- 轨道、音量、字幕、画幅和锁定属性。

目标是先满足全部可验证硬约束，再在可行域内优化相关度、质量、事件覆盖、多视角互补、重复、节奏和目标时长。

## 3. 输入条件

- EventGraph 版本、事件重要性和关键片段；
- Shot 的可裁剪区间、源 PTS/time base、质量分量；
- 每项素材授权版本和项目成员范围；
- `CreationIntent` 硬约束、柔性偏好、待澄清问题；
- 必须保留、禁用、锁定素材/事件/时间位置；
- 目标时长、容差、画幅、原声和字幕要求；
- 求解时间、候选规模和内存预算。

算法不得信任调用方未验证的授权；编排层必须提供冻结的授权快照。

## 4. 输出定义

- 不可变 `EditTimeline`；
- 每个入选候选的原因及未入选候选原因；
- 目标函数各分量、归一化值、权重和算法版本；
- 实际时长、事件覆盖、重复和视角互补；
- 求解状态：`OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN/INVALID/DEGRADED`，并记录模型/目标范围与是否证明最优；
- 若不可行，相关冲突约束和候选；
- 独立验证结果 `VALID/INVALID`。

`INVALID` 或 `INFEASIBLE` 结果不能进入预览和渲染。

## 5. 适用范围及假设

初期适用于 30 秒至 5 分钟的目标影片，以及中等规模候选。事件顺序只有在证据充分时作为硬/软约束；没有证据的顺序必须保留不确定性。

语义相关分不是叙事质量概率；用户对“好看”的偏好必须通过用户研究验证，不能由单一模型分数代表。

## 6. 相关论文与成熟方法

| 方法 | 代表工作 | 可复用 | 局限 |
| --- | --- | --- | --- |
| 查询驱动摘要 | Sharghi et al., CVPR 2017, DOI `10.1109/cvpr.2017.229` | 查询相关度、预算选择 | 单视频，不含多视角事件图与锁定 |
| 交互式意图摘要 | Wu et al., CVPR 2022, DOI `10.1109/cvpr52688.2022.01025` | 用户控制 | 需结合硬约束与跨设备来源 |
| 子模摘要 | Gygli et al., CVPR 2015, DOI `10.1109/cvpr.2015.7298928` | 覆盖、去冗余 | 叙事顺序和硬约束不足 |
| 流式子模 | Mirzasoleiman et al., AAAI 2018, DOI `10.1609/aaai.v32i1.11529` | 大候选压缩 | 需扩展为事件驱动 |
| CP-SAT 约束规划 | OR-Tools | 顺序、时长、选择、不可行 | NP-hard、规模敏感 |

来源由 Crossref 核实。组合方式是否创新仍待基线和论文对比。

## 7. 基线算法

1. 固定时间顺序随机选择。
2. 质量排序取满目标时长。
3. 相关度/质量贪心覆盖率。
4. 大语言模型直接生成镜头选择与顺序。
5. 纯约束优化但不使用事件图/多视角分量。
6. StoryOpt：事件图驱动、多目标、硬约束和验证器。

所有基线使用同一候选、授权、意图和计算预算。

## 8. 已有方法局限

- 摘要模型通常不处理项目成员、素材授权、多轨和锁定。
- 子模覆盖不天然保证事件因果、顺序和目标时长。
- 质量最高的镜头按时间排列不等于有叙事。
- LLM 直接输出容易虚构素材 ID、忽略硬时长或不可验证。
- 大候选 CP-SAT 可能超时；必须设计可解释压缩和降级，但不能静默放宽硬约束。

## 9. 数学模型

### 9.1 变量与符号

- `x_i∈{0,1}`：镜头 `i` 是否被选择；
- `p_ij∈{0,1}`：镜头 `i` 是否在 `j` 之前（非相邻也成立）；
- `a_ij∈{0,1}`：镜头 `j` 是否紧邻 `i` 之后，相邻才有转场；
- `r_i/q_i`：意图相关原始分/质量分；
- `imp_e`：事件重要性；
- `y_e∈{0,1}`：事件 `e` 被覆盖；
- `v_ij/dup_ij`：同事件不同视角互补收益/重复惩罚；
- `pref`：偏好时长，`[L,U]`：硬时长范围；
- `τ_ij`：仅当 `a_ij=1` 时的合法转场重叠；
- `d_i`：镜头裁剪时长。

`p_ij` 与 `a_ij` 不可混用。`p_ij=1,a_ij=0` 表示 i 先于 j 但不直接相邻，不得产生转场；`a_ij=1` 必须蕴含 `p_ij=1`。

### 9.2 实际输出时长

主视频时间线按实际相邻转场计算：

\[
T_{\mathrm{out}}=\sum_i d_i x_i-\sum_{i,j}\tau_{ij}a_{ij}.
\]

`T_out` 是最终成片主视频时长，不是“所有先后对扣减转场”。逻辑时间线记录选择、顺序和相邻关系；最终合成时间线允许相邻片段在转场区间重叠，非相邻片段不得直接使用转场重叠。

若存在独立音频/字幕轨，最终容器时长：

\[
T_{\mathrm{final}}=\max(T_{\mathrm{video}},T_{\mathrm{audio}},T_{\mathrm{subtitle}}),
\]

除非用户给出更严格的共同时长约束。首版 StoryOpt 以一条主视频叙事路径确定边界，原声音频与对应视频转场同步；独立音频/字幕超出主视频时必须由后续合成/验证器处理，不能悄悄截断。

### 9.3 线性化目标及与原始目标的差异

原候选目标含平均相关度、平均质量、成对乘积和绝对值，不能直接整体提交给 CP-SAT。实现采用以下可解释模型：

**镜头数控制。**

\[
K_{\min}\le\sum_i x_i\le K_{\max}.
\]

在受时长约束下，用

\[
R_{\rm lin}=\sum_i r_i x_i-\rho\sum_i x_i,\quad
Q_{\rm lin}=\sum_i q_i x_i-\nu\sum_i x_i
\]

近似平均相关/质量，避免分式；`ρ,ν` 是镜头数正则。它与“原始平均”不严格等价，必须保存为 surrogate 目标。

**事件覆盖与互补。**

\[
C_{\rm lin}=\sum_e imp_e y_e,\quad
V_{\rm lin}=\sum_{i<j}v_{ij}z_{ij},\quad
D_{\rm lin}=\sum_{i<j}dup_{ij}z_{ij}.
\]

其中 `z_ij=x_i x_j` 线性化：

\[
z_{ij}\le x_i,\ z_{ij}\le x_j,\ z_{ij}\ge x_i+x_j-1.
\]

**时长偏差绝对值。**

\[
T_{\rm out}-pref=e^+-e^-,\quad e^+,e^-\ge0,\quad
|T_{\rm out}-pref|=e^++e^-.
\]

**总目标。**

\[
\max \alpha R_{\rm lin}+\beta Q_{\rm lin}+\gamma C_{\rm lin}
+\eta V_{\rm lin}-\lambda D_{\rm lin}-\mu P-\theta(e^++e^-).
\]

这是线性/整数可表达目标，不是原非线性目标的数学等价。报告必须说明差异，并通过基线/消融验证代理质量。

**整数化与时间离散化。**

- 所有原始分归一化后乘固定比例 `S_score`，四舍五入为整数；记录舍入误差上界；
- 时间使用可配置 `q_us`（候选 1000µs）离散，裁剪长度/转场重叠必须按保守方向取整；
- 求解器内部整数必须检查上界，保证所有系数×变量及约束和远低于 64 位安全范围；
- 求解后把离散解映射回 canonical 微秒时间线，再由独立验证器按真实参数复核；
- 浮点权重先整数化并重归一化，禁止不同平台用浮点排序作为最终 tie-break。

### 9.4 硬约束、顺序与相邻路径

禁用素材：`x_i=0`；必须保留：`x_i=1`；锁定镜头必须固定来源、源区间、内容和允许的输出属性。

事件覆盖：

\[
y_e\le\sum_{i\in I_e}x_i,\quad y_e\ge x_i\quad\forall i\in I_e.
\]

必须事件：`y_e=1`。目标时长：

\[
L\le\sum_i d_ix_i-\sum_{i,j}\tau_{ij}a_{ij}\le U.
\]

**先后关系。** 对任意两个选中镜头：

\[
p_{ij}+p_{ji}=x_i x_j=z_{ij}.
\]

并用传递性约束防止循环：

\[
p_{ij}+p_{jk}-p_{ik}\le1.
\]

`p_ij` 只表示先后，不产生转场。

**直接相邻关系。**

\[
a_{ij}\le x_i,\quad a_{ij}\le x_j,\quad a_{ij}\le p_{ij}.
\]

为形成恰好一条主视频路径，引入零时长虚拟起点 `s` 和终点 `e`，在节点 `{s,e}∪{i:x_i=1}` 上使用 `Circuit`/单路径流模型：

- 选择镜头数 `N=Σx_i`；
- `N=0` 返回空结果或明确不可行，不输出非法时间线；
- `N=1`：`a_si=a_ie=1`，无镜头转场；
- `N≥2`：起点恰有一个后继，终点恰有一个前驱；每个选中镜头恰有一个合法前驱和后继；
- 所有选中镜头在同一条路径内，不能出现独立子环或孤立选中镜头；
- `a_ij=1` 时 `p_ij=1`，且 i、j 在路径上无中间节点。

CP-SAT 可使用 `AddCircuit`（含虚拟 `e→s` 返回弧）或等价单路径流约束。具体表达在 Phase 06 小规模穷举/OR-Tools smoke test 中验证；当前不宣称已实现。

为避免 `p_ij` 与路径顺序脱节，再引入选中镜头的位置 `r_i∈[0,H]`：

- 选中镜头的 `r_i` 两两不同；未选中可为 0；
- `a_ij=1 ⇒ r_j=r_i+1`；
- `if p_ij=1 then r_i+1≤r_j`；`if p_ij=0 and z_ij=1 then r_j+1≤r_i`；
- 用 `H+1` 级别的 big-M 或 CP-SAT `OnlyEnforceIf` 写条件；
- 事件先后硬约束通过相应 `p_ij=1` 或位置不等式表达。

Circuit 保证路径结构，rank 变量使先后变量与真实序一致；二者均需小规模穷举验证。

**相邻转场和重叠。**

- `τ_ij` 只对 `a_ij=1` 生效：`0≤τ_ij≤τ_max a_ij`；
- 合法交叉淡化允许相邻视频在转场区间内重叠；
- `τ_ij≤min(d_i,d_j)`；
- 中间镜头还需满足 `τ_prev,i+τ_i,next≤d_i`，避免没有稳定画面；
- 相邻片段 `start_j=end_i-τ_ij`；
- 非相邻选中片段按先后关系禁止时间重叠：若 `p_ij=1,a_ij=0`，则 `start_j≥end_i`；
- 不使用“所有主视频片段绝对 `NoOverlap`”去错误禁止合法转场重叠；
- 非相邻镜头不得获得直接转场。

视频逻辑顺序、视频实际合成区间和音频/字幕轨是三个相关但不同的视图。canonical 时间线保存逻辑相邻、转场和最终输出位置，渲染器再按合法重叠合成。

事件顺序只有在时间/阶段证据足够时进入硬约束；无证据顺序保持柔和/未知。

### 9.5 两阶段求解

**阶段 A：候选压缩。** 每个事件保留 top-k 相关/质量候选，并强制保留独特事件视角、必须镜头和低资源关键候选。可用约束贪心或事件级子模近似产生初始选择。

**阶段 B：CP-SAT/调度。** 对压缩候选构建 `x/p/a`、时间区间、时长、合法相邻转场和总时长。主视频路径用 Circuit/单路径约束；相邻转场允许且只允许合法重叠，非相邻片段不得重叠。

若候选规模小且预算足够，尝试联合精确求解；规模大时先贪心选择再对固定选择调度。任何候选压缩、启发式或代理目标结果必须保存 `model_scope` 和 `objective_scope`，并经过独立约束验证。

### 9.6 求解状态与不可行

先检查授权、禁用/必须交集、时长下界、锁定与事件顺序循环。求解不可行时：

1. 不放宽硬约束；
2. 返回已知冲突集合；
3. 可逐项假设测试以缩小冲突；
4. 让用户明确选择调整；
5. 无有效验证不提交时间线。

| 状态 | 定义 |
| --- | --- |
| `OPTIMAL` | 已证明求解器所加载的指定模型最优 |
| `FEASIBLE` | 找到通过验证的可行解，但未证明最优 |
| `INFEASIBLE` | 求解器已证明所记录模型范围不可行；若为压缩模型，不得写成原始问题不可行 |
| `UNKNOWN` | 超时/中止且没有可行解也没有不可行证明 |
| `INVALID` | 求解器给出候选，但独立验证器发现硬约束、授权、引用或时间线错误 |
| `DEGRADED` | 使用候选压缩、近似目标或启发式得到的有效结果；不等于原始问题最优 |

结果同时保存 `solver_status`、`model_scope=FULL/REDUCED`、`objective_scope=EXACT/SURROGATE`、`optimality_proven` 和验证摘要。超时但仍得到有效可行解时可以保留，必须标记为非最优。超时无可行解只能是 `UNKNOWN`，不能返回 `INFEASIBLE`。候选压缩后不可行，只证明压缩模型不可行；应尝试扩大候选，不能直接证明完整问题无解。

### 9.7 手工艺数学验证案例

| 案例 | 手工推导/预期 |
| --- | --- |
| 三镜头 5s、8s、7s；A→B 1s，B→C 0.5s；A与C不相邻 | `T=5+8+7-1-0.5=18.5s`；不得扣 A-C 转场 |
| 单镜头 6s | 无 `a_ij` 转场，`T=6s` |
| 同镜头 must-keep 且 forbidden | `x_i=1` 与 `x_i=0` 冲突，返回硬约束不可行 |
| 两个必选事件最短合法总时长 70s，上限 60s | 总时长约束不可行，是否报告 `INFEASIBLE` 取决于模型范围 |
| 完整候选有解、压缩候选无解 | 记录 `REDUCED` 不可行但不得证明 `FULL` 不可行，应扩大候选/返回需重试 |
| 超时且没有可行解 | 返回 `UNKNOWN`，不得返回已证明 `INFEASIBLE` |

这些是设计阶段手算案例，尚未实现为或执行成算法单元测试。

## 10. 数据结构

```python
@dataclass(frozen=True)
class Candidate:
    shot_id: UUID
    asset_id: UUID
    event_id: UUID | None
    source_range: RationalRange
    min_duration_us: int
    max_duration_us: int
    relevance: float
    quality: float
    view_key: str | None
    duplicate_group: str | None
    authorization_version: int


@dataclass(frozen=True)
class PlanningSnapshot:
    candidates: tuple[Candidate, ...]
    events: tuple[EventConstraint, ...]
    intent: CreationIntent
    graph_version: UUID
    budget_ms: int
```

内部将归一化分数转为固定缩放整数，以便 CP-SAT 和目标复现。

## 11. 拟研究的自主改进

1. 事件覆盖、多视角互补、重复、节奏和目标时长联合建模。
2. 硬约束与柔性偏好分层，LLM 只负责意图解析与辅助解释。
3. 事件级候选压缩，在 CPU 上平衡效果和可解性。
4. 可解释软降级，始终保留硬约束。
5. 结构化时间线验证和不可行冲突报告。
6. 输出稳定 ID/依赖关系，支持 DeltaEdit 局部重规划。

这些是待验证的研究假设，不是已证实的学术创新。

## 12. 完整算法伪代码

```text
STORYOPT(candidates, graph, intent, budget):
  validate_references_authorization_schema(candidates, intent)
  hard = parse_verifiable_hard_constraints(intent)
  soft = parse_preferences(intent)
  candidates = remove_unauthorized(candidates)
  candidates = mark_must_forbidden_locked(candidates, hard)

  if precheck_infeasible(candidates, graph, hard):
      return INFEASIBLE(model_scope=FULL, explain_conflicts(...))

  compressed = event_level_topk(candidates, graph,
      preserve=must_keep + scarce_event_views,
      k=config.max_candidates_per_event)

  if size(compressed) <= config.exact_limit:
      result = solve_cp_sat_joint(compressed, hard, soft, budget)
      result.model_scope = FULL if compressed == candidates else REDUCED
      result.objective_scope = SURROGATE
      if result.model_scope == REDUCED and result.valid:
          result.status = DEGRADED
  else:
      selected = constrained_greedy_select(compressed, hard, soft)
      result = solve_cp_sat_schedule(selected, hard, soft, budget)
      result.model_scope = REDUCED
      result.objective_scope = SURROGATE
      if result.valid:
          result.status = DEGRADED

  if result.status == INFEASIBLE and result.model_scope == REDUCED:
      if enough_budget_to_expand_candidates:
          result = solve_cp_sat_joint(candidates, hard, soft, remaining_budget)
          result.model_scope = FULL
      else:
          result.status = UNKNOWN
          result.reasons += REDUCED_MODEL_INFEASIBLE_FULL_UNKNOWN

  if result.status == UNKNOWN and result.valid_incumbent:
      result.status = FEASIBLE
      result.optimality_proven = false

  if result.status == UNKNOWN:
      if can_soft_degrade_preserving_hard:
          result = retry_with_soft_degradation()
      else:
          return conflict_report(result)

  timeline = materialize_canonical_timeline(result)
  validation = validate_timeline(timeline, hard, graph, authorization)
  if not validation.valid:
      return INVALID(validation.violations)
  return StoryResult(timeline, objective_breakdown, reasons,
                     status=result.status,
                     model_scope=result.model_scope,
                     objective_scope=result.objective_scope,
                     optimality_proven=result.optimality_proven)
```

候选生成必须把裁剪候选映射回源 PTS；`p_ij` 与 `a_ij` 分开，只有 `a_ij` 产生转场扣减；验证器和求解器不能共用同一个未检查的中间结果作为“证明”。

## 13. 时间复杂度

- 候选过滤：`O(|I|)` 加事件图查询。
- 成对互补/重复：最坏 `O(|I|^2)`，通过事件内 top-k 和邻接稀疏化降低。
- 贪心：朴素 `O(k|I|)`，可用 lazy greedy/边际缓存。
- CP-SAT：NP-hard，最坏指数级；实际与候选数、顺序对、约束和时限有关。
- 分层/近似不保证全局最优，必须输出实际状态。

## 14. 空间复杂度

候选 `O(|I|)`，事件/邻接 `O(P)`；CP-SAT 变量在联合选择+成对顺序时为最坏 `O(|I|^2)`。必须设置候选上限和内存预算，记录峰值。

## 15. 参数及阈值设计

| 参数 | 初值候选 | 依据/状态 |
| --- | --- | --- |
| 每事件 top-k | 5—20 | Phase 06 benchmark |
| 时长容差 | 用户明示 | 默认不得暗中放宽 |
| 目标权重 α..θ | 默认 profile | 开发集/用户实验 |
| 精确求解候选阈值 | 待测 | 不先宣称 |
| 求解时限 | 交互级/批处理级 | UI 与服务分开 |
| 最大转场时长 | profile | 与时长/音频一致 |
| 重复惩罚阈值 | 待标定 | 防止重复堆叠 |
| 时间量子 `q_us` | 1000µs 候选 | 求解后映射微秒并独立验证 |
| 分数定点比例 | 候选中明确整数比例 | 记录舍入误差上界 |
| 镜头数上下限 | 由时长/节奏候选 | 代替分式目标过度分割 |

## 16. 边界条件

- 无候选、无事件或允许时长不足最短必须片段：不可行。
- 零镜头返回空结果/许可的不可行，不构造子环。
- 单镜头不使用任何转场，输出时长等于该镜头。
- 多镜头必须形成一条覆盖全部选中镜头的主路径；不能有孤立节点或独立子环。
- 同一素材同时被必须保留和禁用：冲突。
- 事件顺序循环：报告冲突，不任意删边。
- 锁定内容与用户修改冲突：不解锁。
- 转场重叠影响总时长：求解和验证同时计入。
- 相邻重叠转场不能违反 `τ_ij≤min(d_i,d_j)`；中间片段需预留稳定内容。
- 非相邻片段不得以转场为由重叠。
- 事件顺序无证据：不造硬顺序。
- 授权在求解后变化：提交前重新验证并失效。

## 17. 失败案例

- 目标 30 秒但必须事件总时长 50 秒；
- 必须保留和禁止同一素材；
- 关键事件只有未授权镜头；
- 大模型生成不存在的素材/事件 ID；
- 高质量镜头集中于一个角度，导致视角重复；
- 候选规模过大导致超时；
- 顺序与精确时间冲突；
- 锁定片段与字幕/音频冲突；
- Android 预览与 FFmpeg 对转场解释不同；
- 用户意图模糊但系统擅自补全。

## 18. 拒绝及降级机制

| 情况 | 行为 |
| --- | --- |
| 硬约束不可行 | 拒绝方案并返回冲突 |
| 求解超时 | 保持硬约束，调整软权重/候选或返回 DEGRADED |
| 模型不可用 | 规则/已有结构化约束降级，报告限制 |
| 授权失效 | 停止并作废方案 |
| 验证失败 | 不提供预览/导出 |
| 候选覆盖不足 | 明示缺失事件，不声称完整 |

## 19. 对照实验方案

比较随机/时间顺序、质量排序、贪心、LLM 直接方案、纯约束优化、StoryOpt。冻结相同候选、意图和预算，报告硬约束满足、不可行识别、关键事件覆盖、重复比例、时长误差、质量、用户采纳、叙事评价、求解耗时、意图差异和失败案例。

LLM 基线与 StoryOpt 使用同样的后置验证，既不能给模型放宽，也不能故意给它错误格式。

## 20. 消融实验

- 去 EventGraph；
- 去事件覆盖；
- 去多视角互补；
- 去重复惩罚；
- 去时长/顺序硬约束；
- 去分层压缩；
- 去验证器；
- 规则意图 vs 模型意图；
- 不同权重 profile。

## 21. 参数敏感性

扫描时长容差、top-k、目标权重、重复阈值、求解时限、候选规模。报告效果、硬约束、耗时、内存、超时和不同活动方差；测试集不参与调参。

## 22. 可解释性

每个入选镜头展示相关度、质量、事件、视角、互补/重复关系和目标贡献；每个未入选镜头展示未选原因。用户可查看事件覆盖和不可行冲突。LLM 解释只能引用已保存的算法贡献，不得编造理由。

## 23. CPU 环境可行性

CPU 候选为 CP-SAT、贪心、动态规划和预先缓存的特征/向量。本机未安装 OR-Tools，尚无求解耗时或内存证据；必须用真实候选规模评估。

## 24. 实际实现与测试计划

Phase 06 实现 `storyopt` 纯包，先测小规模可行/不可行、时长和顺序，再接入真实活动候选和多个意图。必须完成基线、消融、参数敏感性、验证器和失败案例，之后才进入闭环原型。

## 25. 与正式产品集成

FastAPI 保存意图与 graph version；Worker 调用 StoryOpt；结果提交 `timeline_version`；独立验证器检查后 Android 才能预览；RenderJob 只消费已验证版本。DeltaEdit 以稳定 clip ID 和依赖图作为局部修改基础。

## 26. 尚未解决的问题

- 叙事质量/用户偏好如何可靠评价；
- 质量、覆盖、互补、重复和节奏的权重；
- CP-SAT 在真实候选规模上的可用性；
- 近似/超时降级的质量与用户体验；
- 多轨音频/字幕与视频选择的联合优化；
- 用户硬约束的可验证语言覆盖；
- 与现有查询摘要、子模和约束剪辑研究的创新差异；
- 真实用户采纳和时间节省。
