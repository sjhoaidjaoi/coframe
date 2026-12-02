# DeltaEdit 非破坏式最小影响范围重规划设计 V1.1

> 状态：Phase 00 设计，`NOT_IMPLEMENTED`。本文未实现编辑引擎，也没有真实保持率结果。

## 1. 研究背景

AI 生成的影片通常包含用户已经认可的部分。若“把登山部分换成朋友的正面镜头，其他不变”触发全片重生成，会造成镜头、节奏、字幕、音频和用户锁定内容随机变化。非破坏式编辑需要可靠识别目标范围、依赖关系、连锁时长变化和用户锁定属性，并生成可撤销的新版本。

DeltaEdit 研究“最小必要影响范围”的编辑：只在必要时修改目标及其依赖，其他内容保持不变，若无法满足则报告冲突。

## 2. 问题定义

给定：

- 已有 canonical 时间线版本 `T`；
- 用户编辑意图 `I_edit`；
- 细粒度锁定 `L`；
- EventGraph、素材授权和候选集合；
- 基准版本与幂等操作 ID；

求新时间线 `T'`、受影响/传播/未变化集合和冲突报告，使：

1. 满足明确可验证的编辑意图，并在可行域内优化柔性偏好；
2. 所有锁定属性和授权/硬约束成立；
3. 非目标变化代价最小；
4. 旧版本仍可恢复；
5. 无法满足时不擅自扩大范围/解除锁定。

## 3. 输入条件

- canonical `EditTimeline` 与 schema/version；
- 稳定的 `timeline_id/timeline_version_id/stable_clip_id`；
- 每个 clip 的来源素材、源 PTS 区间、事件、轨道、输出微秒、音频/字幕/转场；
- 依赖图：相邻、转场、同事件、同轨道、音画/字幕引用、输出位置约束；
- 用户锁定属性和用户确认版本；
- Delta 请求的结构化目标和操作；
- 授权快照及候选镜头。

## 4. 输出定义

- 新不可变 `timeline_version`；
- `EditOperation` 记录、结果版本 ID；
- 多字段 `diff`：来源、源区间、内容、顺序、输出位置、音频、字幕、转场；
- 影响集合 `candidate_scope/actual_changes/affected/propagated/unchanged/inserted/deleted/replaced`，并标注 `HEURISTIC` 或 `MODEL_OPTIMAL` 等级；
- 锁定验证、硬约束验证；
- 冲突：目标不存在、授权撤回、锁定冲突、时长/顺序不可行；
- `status=APPLIED/CONFLICT/UNKNOWN/FAILED`；`FAILED` 仅用于内部/验证异常，求解超时无解为 `UNKNOWN`。

不能仅用“clip ID 相同”宣称未变化。

## 5. 适用范围及假设

适用于多轨、短中视频、事件图和稳定候选；初期支持镜头替换、裁剪、删除、插入、顺序和音字幕改动。自然语言先转换为结构化操作，DeltaEdit 本身不负责理解含糊口语。

假设锁定和授权由服务端验证；用户无法通过客户端提交伪造 lock flags 绕过。

## 6. 相关研究与成熟方法

| 方法 | 关联 | 可复用 | 局限 |
| --- | --- | --- | --- |
| 不可变版本/结构共享 | 软件配置/文档版本 | 版本链、撤销 | 不解决媒体语义与时长传播 |
| 约束规划 | StoryOpt/CP-SAT | 局部选择/调度 | 局部目标与依赖建模需自定 |
| 查询驱动摘要/交互摘要 | CVPR 2017/2022 | 目标检索与候选 | 非非破坏式局部编辑 |
| 时间线互操作 | OpenTimelineIO | 可审查时间线交换 | 不提供最小影响算法 |

CoFrame 的候选改进是依赖关系闭包与稳定 ID/多字段锁定结合，尚未证明相对现有非线性编辑/版本系统的学术创新。

## 7. 基线算法

1. 全量重新生成影片。
2. 简单同位置镜头替换，忽略时长/音频/字幕/转场。
3. 固定时间窗口局部重规划。
4. 只比较 clip ID 的局部修改。
5. CoFrame：依赖图闭包 + 细粒度锁定 + 局部求解 + 多字段验证。

## 8. 已有方法局限

- 镜头替换后的时长变化会影响后续输出位置、字幕和音频。
- 转场重叠、音频跨越片段和字幕边界不一定与 clip 一一对应。
- “其他不变”涉及来源、裁剪、内容、顺序和输出位置多个属性。
- 固定窗口可能过大或漏掉依赖。
- 全量重生成虽然简单，却破坏用户确认和可解释性。

## 9. 数学模型

### 9.1 稳定时间线元素

时间线包含视频、音频、字幕轨道。对每个 clip `i`：

\[
e_i=(stable\_id_i, asset_i, src_i, out_i, track_i, event_i, audio_i, subtitle_i, trans_i).
\]

`stable_clip_id` 是跨版本的逻辑标识，但不能替代属性比较。

### 9.2 跨版本匹配与新增/删除/替换代价

设旧版本元素集合 `O`、候选新版本元素集合 `N`。稳定 ID 仅用于候选匹配，不自动证明内容相同。匹配模型包含：

- `m_ik=1`：旧元素 `i` 与新元素 `k` 作为同一逻辑元素保留/替换；
- `d_i=1`：旧元素 `i` 被删除；
- `u_k=1`：新元素 `k` 被插入；
- 每个元素必须被匹配、删除或插入之一覆盖。

`m_ik=1` 后按字段计算代价：

\[
c_{ik}=w_s d_{src}+w_c d_{content}+w_o d_{order}
+w_p d_{position}+w_l d_{subtitle/audio/transition}.
\]

明确的新增/删除/替换：

\[
D_{\rm edit}=
\sum_i \delta_i d_i+\sum_k \eta_k u_k+\sum_{i,k} c_{ik}m_{ik}.
\]

若同位置换源，可同时表达为 `i→k` 匹配但置 `ASSET_SOURCE` 变化，或用显式替换代价；前者便于保留稳定 ID，不能因此声称来源未变。

`d_src` 对来源 ID、源区间端点和长度分别归一化；`d_order` 计算相对/绝对位置变化；`d_position` 使用微秒差；音字幕/转场联动分别计费。代价权重、归一化分母和比较条件必须持久化。

### 9.3 字典序编辑目标

目标区域 `Q` 由明确编辑意图定位。把 `Q` 之外的元素记为 `O\Q`。在满足全部硬约束与明确编辑意图的前提下，采用字典序：

\[
\operatorname{lexmin}\left(
D_{\rm outside}(T',T),\;
D_{\rm edit}(T',T),\;
-S_{\rm soft}(T')
\right).
\]

1. 第一优先：最小化目标区域之外的变化；
2. 第二优先：最小化总体编辑代价；
3. 第三优先：优化其他柔性偏好。

若明确编辑意图无法满足，不能返回“保持原片不变”冒充成功；必须返回冲突。软偏好不能与第一/第二级目标加权交换。

硬约束集合 `\mathcal F`：

- 素材授权和项目权限有效，优先级高于用户锁定；
- 用户锁定属性成立；
- 时间线结构、事件/时长/转场硬约束成立；
- 输出区间合法；
- 旧版本只读；
- 明确编辑目标达到可验证定义。

候选解 `T'` 只有满足 `\mathcal F` 才进入字典序比较。任何违规不能用权重补偿。

### 9.4 锁定属性

锁定不是单一布尔：

| 位/字段 | 含义 |
| --- | --- |
| `ASSET_SOURCE` | 不能换源素材 |
| `SOURCE_RANGE` | 裁剪范围不变 |
| `CONTENT` | 事件/内容语义不变 |
| `ORDER` | 相对顺序不变 |
| `OUTPUT_POSITION` | 输出微秒位置不变 |
| `SUBTITLE` | 文本/时间不变 |
| `AUDIO` | 原声/音量/混音不变 |
| `TRANSITION` | 入/出转场不变 |

验证器逐字段比较并计算 `LOCK_VIOLATION`。锁定子范围可以作用于轨道、事件或整片。

转场边界锁定需要特殊处理：转场使用相邻两侧画面，即使某个 clip 的源区间未变，改变/删除其相邻转场也会改变该锁定镜头边缘的可见画面。若 `TRANSITION` 或镜头可见边缘被锁定，必须保持两侧转场类型、时长和相邻源；否则报告 `LOCKED_VISIBLE_EDGE_CHANGED`。

`CONTENT` 锁定只能对已有人工确认事件/镜头版本、内容哈希或可验证标签执行；模型相似度不能作为“内容完全未变”的硬证明。

### 9.5 影响范围与“最小”的等级

构建依赖图 `H=(V,E)`，节点包括 clip、字幕、音频、转场、事件谷和输出锚点。边候选：

- clip 相邻/转场引用；
- 同一事件的候选替换；
- 字幕跨越 clip 边界；
- 音频/原声跨越；
- 输出位置锁定；
- 时长预算/事件顺序；
- 用户显式目标。

从目标 `Q` 做依赖闭包：

\[
\mathrm{Impact}(Q)=\mathrm{Closure}_H(Q\cup\mathrm{boundary\ nodes})
\]

闭包只采纳“改变的合法传播”。若某边界被锁定且无法同时满足，停止并返回冲突，不自动扩展删掉锁定。

必须区分：

| 概念 | 定义 | 可宣称 |
| --- | --- | --- |
| 候选影响范围 `C` | 依赖闭包/邻接得到的求解变量候选 | “启发式候选” |
| 实际变化集合 `A` | 新旧版本多字段 diff 中确实改变的元素 | “实际变化” |
| 启发式影响范围 `H` | 固定窗口/贪心/依赖闭包解 | “启发式” |
| 模型最优影响范围 `O*` | 在声明模型范围内由字典序优化证明的最优变化集合 | “模型范围内最优” |

依赖闭包不是数学最小集；只有求解器证明第一级目标最优，才可使用“模型范围内最优影响范围”，并记录模型/目标范围。

### 9.6 时长传播

修改片段长度 `Δ=d'-d` 后，后续未锁定输出位置可能需平移 `Δ`。若同轨后续片段 `OUTPUT_POSITION` 锁定，则：

\[
\text{start}'_{j}=start_j+\Delta
\]

可能冲突原锁定位置。处理方式：

1. 调整目标裁剪使 Δ=0；
2. 只平移允许移动的后续片段；
3. 调整转场重叠（必须锁定/合法）；
4. 目标范围内的局部重排；
5. 若都不可行，报告无法保持所有锁定。

不允许任意挤压时长导致源/音频/字幕失真。

## 10. 数据结构

```python
@dataclass(frozen=True)
class TimelineElement:
    stable_id: UUID
    kind: ElementKind
    source_ref: SourceRef | None
    output_range_us: HalfOpenRange
    dependency_ids: tuple[UUID, ...]
    lock_mask: int


@dataclass(frozen=True)
class EditRequest:
    base_version_id: UUID
    target_scope: TargetScope
    operation: EditKind
    desired_refs: tuple[UUID, ...]
    idempotency_key: str


@dataclass(frozen=True)
class ImpactResult:
    affected: tuple[UUID, ...]
    propagated: tuple[UUID, ...]
    unchanged: tuple[UUID, ...]
    conflicts: tuple[Conflict, ...]
```

状态以 immutable timeline document 为权威，数据库规范化表为查询投影。Undo 指向旧版本或追加反向操作，不覆盖历史。

## 11. 拟研究的自主改进

1. 细粒度锁定与多字段 diff。
2. 依赖图闭包而非固定时间窗口。
3. 时长变化向视频/音频/字幕/转场传播的显式建模。
4. 局部求解与全局硬约束验证分离。
5. 不可行时不自动解锁/扩大范围。
6. 版本化、幂等、可撤销操作与影响报告。

## 12. 完整算法伪代码

```text
DELTA_EDIT(T, request, locks, graph, auth_snapshot):
  validate_schema_version_and_idempotency()
  reject_unauthorized_target_or_locked_content(auth_snapshot, T, request)
  target = resolve_target(request.target_scope, T, graph)
  if target is empty or ambiguous:
      return CONFLICT(TARGET_AMBIGUOUS)

  dependencies = build_dependency_graph(T, graph)
  boundary = find_transition_audio_subtitle_time_boundaries(target, dependencies)
  impact = bounded_dependency_closure(target ∪ boundary, locks, dependencies)

  if locked_boundary_cannot_be_preserved(impact, request):
      return CONFLICT(LOCKED_BOUNDARY)

  candidates = fetch_authorized_candidates(
      event_scope=target.events, project=request.project, auth_snapshot)
  local = lexicographic_local_replanning(
      T, impact, candidates, request, locks,
      objective=(outside_change, total_edit_cost, -soft_preference))
  if local.infeasible:
      return CONFLICT(local.reason_set)

  T2 = apply_non_destructive_operations(T, local.operations)
  diff = multfield_diff(T, T2)
  if any_changed_id_not_in_impact_or_allowed_propagation(diff):
      return FAILED(IMPACT_ESCAPED)
  if not explicit_edit_intent_satisfied(T2, request):
      return CONFLICT(EDIT_INTENT_NOT_SATISFIED)

  validation = validate_locks_auth_constraints(T2, request, locks)
  if not validation.valid:
      return CONFLICT(validation.violations)

  persist_new_version(parent=T, document=T2, operation=request,
                      impact=diff.impact,
                      impact_level=local.level,
                      model_scope=local.model_scope,
                      status=APPLIED)
  return result(T2, diff)
```

局部求解可以复用 StoryOpt 的选择/调度器，但固定影响集外元素与所有锁定属性；不得以“重新生成更简单”替换局部问题。授权/隐私撤销优先于任何锁定，发现撤销时返回 `AUTH_REVOKED`。

## 13. 时间复杂度

设影响集 `k`、全时间线 `n`、依赖边 `e`、候选 `m`：

- 目标定位：图/索引查询，约 `O(log n)` 至 `O(n)`；
- 依赖闭包：`O(n+e)`；
- diff/锁定验证：`O(n)`；
- 局部求解：贪心/调度依赖候选，最坏指数类；`k` 越小越有优势；
- 记录版本：与 canonical 文档大小有关。

报告中必须分别测量目标定位、闭包、求解、diff、持久化，不只报总时。

## 14. 空间复杂度

依赖图/新旧文档 `O(n+e)`；局部候选 `O(m)`；版本存储应结构共享/对象引用，避免复制原始媒体。历史版本的完整快照大小需数据库/存储评估。

## 15. 参数及阈值设计

| 参数 | 候选 | 说明 |
| --- | --- | --- |
| 影响闭包层数/边类型 | 由依赖语义决定 | 不得固定窗口替代依赖 |
| 新增/删除/替换/字段权重 | 开发集/产品策略 | 只用于第二级总编辑代价；多字段分别报告 |
| 非目标变化目标 | 字典序第一优先级 | 不在同尺度加权交换 |
| 允许自动平移范围 | 用户/锁定策略 | 超出需确认 |
| 局部求解时限 | 交互级 | 超时返回冲突/降级 |
| 候选 top-k | Phase 10 benchmark | 保留意图/视角 |
| 锁定验证容差 | 微秒精确 | 除非用户明确允许 |

## 16. 边界条件

- 编辑目标指向已撤回素材：立即拒绝。
- 修改时长改变后续输出位置：分析传播。
- 字幕跨多个片段：作为整体影响。
- 转场锁定与源区间变化冲突：不自动解转场锁。
- 目标范围内无合适正视角：报告候选不足，不替换为任意镜头。
- 明确编辑意图无法满足：冲突，不得返回未编辑的原片。
- 用户未指定“其他不变”时仍默认保持未触及内容。
- 同一操作重复提交：幂等返回同一版本。
- 基准版本已被其他人更新：返回版本冲突，不在旧版本静默写入。

## 17. 失败案例

- 目标包含两个同名“登山”事件；
- 替换片段更短/更长破坏后面字幕；
- 目标音轨与原声锁定冲突；
- 删除带背景音乐桥接的片段导致音频断层；
- 锁定图形与前后转场重叠；
- 自然语言误识别目标事件；
- 授权撤回；
- 候选镜头无所需视角；
- 局部求解超时；
- 全量重生成基线改变大量非目标片段。

### 17.1 必做设计级编辑用例

| 用例 | 预期 |
| --- | --- |
| 等时长替换 | 目标 clip 变化；未触及片段多字段 diff 为空 |
| 非等时长替换 | 计算时长传播；只移动允许移动的后续位置 |
| 插入镜头 | 记录新增代价；顺序/输出位置/音字幕联动更新 |
| 删除镜头 | 记录删除和邻接变化；不得产生主路径断点 |
| 后续输出位置锁定 | 目标时长变化不得越过锁定位置；无解则冲突 |
| 音频跨片段 | 跨边界音频整体作为影响/锁定对象 |
| 字幕跨片段 | 字幕文本/时间边界保持并检查 |
| 转场边界锁定 | 相邻转场或可见边缘变化须冲突/保持 |
| 局部编辑无可行解 | 返回明确冲突，不返回无变化原片 |
| 求解超时 | 保留已验证可行解并标非最优，否则 `UNKNOWN`；不伪称最优 |
| 并发版本冲突 | 基准版本过期返回 409/`VERSION_CONFLICT`，不覆盖 |
| 授权撤回 | `AUTH_REVOKED` 优先于锁定，不得继续使用 |

这些是 Phase 00 设计审查案例，不是已执行自动测试。

## 18. 拒绝及降级机制

- 无法保持锁定：返回冲突，不自动解锁。
- 目标有歧义：要求澄清，不随机选择。
- 候选不足：保留原片段或明确候选不足。
- 局部求解超时：返回可行动冲突/允许用户缩小范围；未经确认不扩大影响集。
- 授权失效：作废处理，不写新版本。
- diff 发现越界变化：失败并不提交。

## 19. 对照实验方案

比较全量重生成、简单同位置替换、固定窗口、纯 ID 比较、DeltaEdit。指标：意图满足率、锁定保持率、非目标变化率、时间线编辑距离、影响范围、耗时、冲突识别、undo/redo。使用相同素材、基准版本和编辑请求。

## 20. 消融实验

- 去依赖闭包，改固定窗口；
- 去多字段锁定，只比 ID；
- 去时长传播；
- 去音频/字幕/转场依赖；
- 去全局验证；
- 不设影响边界；
- 不同局部求解预算。

## 21. 参数敏感性

扫描允许自动平移范围、变化权重、候选 top-k、依赖边范围、局部求解时限、锁定粒度。报告锁定保持、非目标变化、影响范围、成功率/冲突率和耗时。

## 22. 可解释性

界面显示：

- 识别出的目标片段；
- 受影响/传播/未变化片段；
- 每个变化字段；
- 锁定检查和冲突；
- 时长变化如何传播；
- 可恢复旧版本。

不得用“AI 已优化”替代具体原因。自然语言解释必须引用实际 diff/算法结果。

## 23. CPU 环境可行性

DeltaEdit 以图闭包、diff、局部 CP-SAT/贪心为主；初期不需要 GPU。影响集越小，求解越轻。当前未实现，CPU 可行性需通过真实时间线和控制规模测试验证。

## 24. 实际实现与测试计划

Phase 10 实现：

- 稳定 ID/不可变版本；
- 依赖图和闭包；
- 多字段 diff/锁定验证；
- 局部选择/调度；
- 冲突/幂等/undo；
- 八类锁定组合测试；
- 时长变化和跨字幕/音频/转场测试；
- 真实用户请求样本的失败分析。

## 25. 与正式产品集成

FastAPI Editing 模块读取基准时间线和授权，Worker 调用纯 `deltaedit` 包；验证器独立运行；只提交通过版本。Android 显示 diff/影响/锁定，Undo 切回历史版本。RenderJob 固定使用新版本 ID，防止编辑过程中时间线漂移。

## 26. 尚未解决的问题

- 自然语言目标定位歧义；
- 最小影响闭包的完备性和过扩展；
- 多轨音频/字幕的全局连续性；
- 目标范围与用户锁定冲突的表达；
- 大规模时间线 diff/局部求解性能；
- 锁定保持和用户感知“不变”的一致性；
- 与专业非线性编辑/结构版本系统的创新差异；
- 真实局部修改场景样本和用户研究。
