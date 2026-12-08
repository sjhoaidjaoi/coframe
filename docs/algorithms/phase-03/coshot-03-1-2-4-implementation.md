# CoShot Phase 03.1.2.4 定版候选实现

当前候选版本为 `coframe.coshot/v0.2.3`。它保持 `coshot` v0.1 和 `coshot_explain` v0.2.2 源码不变，在新包 `coshot_explain_v023` 中增加运动感知淡出起点、突发曝光解释和镜头区间构造。

## 失败原因

`fade-motion` 的旧失败不是单一“运动估计失败”。帧 39→40 的全图亮度从 0.3921 降至 0.3475，结构相关仍为 0.9455，但局部前景运动令相邻 MAE 为 0.0512、前一相邻步为 0.0246。v0.2.2 的稳定起点条件只差约 `3.7e-5` 未通过，后续三个核心候选只能输出 `UNCERTAIN`。

## 运动感知渐变起点

对前一帧 $A$、当前帧 $F_i$ 和更早帧 $E$：

1. 保留 v0.2.2 的稳定起点路径。
2. 当稳定路径失败时，使用相位相关估计平移，只在响应至少 0.35、位移不超过画面短边 10% 时对齐。
3. 在对齐帧上使用 $8\times8$ 分块中位亮度差 $\Delta_b$。
4. 要求全局亮度变化 $|\bar Y_i-\bar Y_A|$、分块中位变化 $|\mathrm{median}(\Delta_b)|$ 均至少 0.008。
5. 与亮度方向一致的块至少占 55%，前一相邻步不超过 0.035，结构相关至少 0.82。
6. 对进入统一渐变模板的淡入/淡出，再要求第一张活动帧的混合系数至少 0.03，防止把长时间静止后发生的淡出起点提前到运动噪声。

```text
base = v022_fade_onset(earlier, before, start)
if base:
    candidate = true
else:
    aligned, shift, response = phase_align(before, start)
    block_delta = tile_luminance(start) - tile_luminance(aligned)
    candidate = absolute_global_change >= 0.008
        and absolute_median_block_change >= 0.008
        and directional_block_fraction >= 0.55
        and previous_step <= 0.035
        and structure_correlation >= 0.82
if candidate:
    fit v022 blend/dissolve/wipe templates
    if fade and first_alpha < 0.03:
        reject the early start
```

该步骤只改变渐变起点资格。端点、黑场、淡入/淡出、溶解、擦除和竞争解释仍复用 v0.2.2 的冻结实现。

## 完整处理伪代码

```text
validate contiguous exact display frames and immutable source identity
initialize bounded frame cache, local background histories and candidate queue
for each displayed frame:
    extract 4x4 luminance, structure and colour features
    compare with previous frame and exact-PTS 100/250/500 ms anchors
    update local median/MAD background when outside candidate guards
    emit neighbor-peak, state-change or sustained-change proposals
    validate proposals whose right context is observed:
        record bilateral state evidence and spatial coverage
        run flash recovery, foreground occlusion and motion tests conditionally
        fit fade/dissolve/wipe interval and exact endpoints
        apply motion-aware fade-onset gate when ordinary onset is ambiguous
        explain pure abrupt intensity mapping as EXPOSURE_CHANGE
        arbitrate competing edit/non-edit hypotheses and emit decision
at EOF:
    flush observed candidates without inventing missing right context
    preserve incomplete transition uncertainty
after verified decoder EOF and source/index recheck:
    construct half-open SHOT and TRANSITION segments from primary decisions
    assign detector/config hashes and stable interval IDs
    atomically publish decisions, evidence and intervals
```

## 突发曝光解释

若硬切候选两端纹理比例保持在 0.55–1.65，并且亮度差至少 0.045，使用强度仿射

$$
F_i(x)\approx aA(x)+b
$$

拟合两帧。只有 $a\in[0.42,1.85]$ 且全图残差不超过 0.022 时，才解释为 `EXPOSURE_CHANGE`。这保留纯亮度阶跃，同时让真正结构变化的硬切继续进入竞争。

## 镜头区间

CoShot 输出仍以真实显示帧为唯一身份。镜头区间构造规则：

- `HARD_CUT` 在新镜头首帧切分。
- 渐变区间 `[start,end)` 作为独立 `TRANSITION` segment。
- 非剪辑变化和不确定诊断不切分镜头。
- 空视频返回空区间；最终右端点仅在已有下一显示 PTS 或冻结末帧 duration 时给出，否则为 `UNKNOWN`。
- 所有 SHOT/TRANSITION segment 必须首尾相接、完整覆盖且不重叠。

## 复杂度

设显示帧数为 $T$、每帧解码代理像素为 $N$、候选数为 $C$、每个候选的运动估计上限为
$Q$ 个角点、局部观察窗口为 $W$。逐帧分块特征与竞争扫描为 $O(TN)$；候选复核、
稀疏光流和配准仅对有限候选运行，上界为 $O(CQ(N+W))$；渐变模板在固定 alpha 网格
$G$ 上运行，为 $O(CWG)$。默认 42 帧低算力 profile 的驻留图像缓存有界，长视频
内存不随 $T$ 线性增长。实际 30 分钟运行中缓存容量和峰值均为 42 帧。

## 配置

冻结文件为 `evaluation/configs/coshot/phase03124-final.json`。关键值：

- base `state_threshold=3.0`，其余 v0.1 参数保持冻结值。
- fusion 前瞻 820 ms、108 帧竞赛缓存、渐变阈值 0.0038。
- 运动淡出启用，分块最小变化 0.008、同向块比例 0.55、前一步上限 0.035、结构相关下限 0.82。
- 低算力 profile 独立保持 128 长边、单线程、42 帧缓存。

## 实验结果

- 含运动淡出旧困难验证：v0.2.2 为 10 TP、1 FP、1 FN；v0.2.3 修正该失败，旧困难验证硬切与渐变最终分类均为 100%。
- 新独立开发集：硬切 F1 0.909，渐变区间 F1 0.889，Candidate F1 0.900。
- 新独立验收集在参数冻结后运行：硬切 F1 0.909，渐变区间 F1 0.889，Candidate F1 0.900；硬切边界误差 0 ms。
- Collier：`FADE_OUT [1778,1784)`，精确 PTS `[1779778,1785784)`。
- R2 AI 参考：45 个事件中匹配 41 个，`AI_REFERENCE_EVENT_MATCH_RATE=0.9111`。该数字不是自然准确率。
- 真实公开硬切验证：30 个已知切点命中 29 个；与 B1–B4 的共同硬切任务按相同覆盖规则报告，完整 P/R/F1 因缺少全视频完整标注为 `NOT_APPLICABLE`。

## 新独立验证限制

14 段独立控制件覆盖普通/低对比度/相似场景硬切、短镜头、运动淡出、运动叠化、擦除、片尾短淡出、未完成渐变、遮挡、快摇、闪光混合、曝光和 VFR。独立验收集在参数选择前登记；第一次控制构造曾因“相似场景”只产生可仿射解释的局部物体位移而被弃用，相关目录记录为已暴露诊断，不进入最终指标。

## 复现

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$py = '.tools/shot-baseline-venv/Scripts/python.exe'

& $py -B -m coframe_evaluation.coshot_phase03124.runner `
  .tools/phase-03-1-2-4/independent-controls-r3 validation `
  .tools/phase-03-1-2-4/independent-results-replay

& $py -B scripts/analyze_phase03124_collier.py `
  .tools/phase-03-1-2-4/collier-replay

& $py -B -m coframe_evaluation.coshot_phase03124.natural `
  .tools/phase-03-1-2-4/natural-replay
```

## 已知限制

- 没有独立人工 Ground Truth，不能将 AI 参考一致率或双轮一致率称为自然 Precision、Recall 或 F1。
- 运动叠化仍存在漏检；运动补偿模块不是对所有非刚性运动都有效。
- 低对比度硬切的分层性能依数据而异，不能从当前小集外推。
- 30 分钟 30 FPS 合成压力测试已实际完成，但未达到既有 3 秒/媒体分钟的墙钟预算。
- 低端物理设备、MySQL 生产任务队列取消和大规模并发不属于当前本地算法验收结果。
