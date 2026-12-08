# CoShot Phase 03.1.2.3 实现

本阶段在 `coframe.coshot/v0.2.1` 的候选、双侧状态、闪光、遮挡、运动、渐变和竞争解释之上交付 `coframe.coshot/v0.2.2`。B1—B4 和 v0.2.1 冻结实验没有被替换。新增能力集中在含局部运动的 EOF 淡出、运动中的闪光恢复、连续非剪辑事件合并，以及候选盲审和低算力计量。

## EOF 感知渐变

旧渐变入口要求候选前的像素状态完全稳定。Collier 片尾的人物仍在运动，因此 1778 已经开始的真实淡出被跳过，1784 的黑场又被 B1/B2 解释成硬切。v0.2.2 仍先用亮度、纹理和结构检查排除普通运动，但允许在亮度单调下降、结构相关保持、局部运动有限且候选接近片尾时进入渐变拟合。

对真实显示帧 $F_i$、前一稳定帧 $A$、观测右端 $B$，继续使用

$$
\alpha_i=\operatorname{clip}_{[0,1]}
\frac{\langle F_i-A,B-A\rangle}{\lVert B-A\rVert^2},
$$

并要求混合模板的归一化残差优于前后双状态模板。EOF 时若最后显示帧为黑，则首个可确认黑帧可作为左闭右开区间的右端点；若渐变尚未结束，则返回 `UNCERTAIN`、`EOF_INTERRUPTED`、空 `end_frame` 和空 `end_pts`，不伪造端点。

`TransitionBoundary` 升级为 `coframe.coshot-transition/v2`，新增 `eof_interrupted`。旧 v1 结果继续作为历史实验保留，不重写。

## 竞争解释修正

闪光检测新增运动不变路径：短时全局亮度脉冲必须在 230 ms 内恢复，才可与硬切竞争。若脉冲恢复已经由真实帧确认，则 B1 的亮场峰和恢复端不得重新发布成硬切。

持续运动不再逐帧重复发布。相同非剪辑类型在相邻候选间隔持续存在时，只保留一个原始事件；后续记录以 `continuation_of` 指向该事件并保留原始证据。硬切和渐变会清除这条合并轨迹，避免把切镜后的新运动归入旧事件。`UNCERTAIN` 不进入该删除/合并路径。

## 困难控制件

Phase 03.1.2.3 新增 14 个独立编码控制件：短淡出、含运动淡出、淡出后硬切、硬切后淡出、黑场往返、片尾未完成淡出、遮挡后切镜、快甩镜加闪光、持续纹理丢失、手持、多物体、近似重复、几何注册后的切镜和小视场。

每个控制件保存原始 PTS、`15360` 有理数时基、配方摘要、FFmpeg 参数和 `[start,end)` 参考。train 与 validation 使用不同种子。困难训练件只用于实现和消融；validation 在配置冻结后运行。

## 自然候选盲审

历史 397 条 `AI_ASSISTED_PROVISIONAL` 候选仍用于诊断和工作包分流，但不展示给标注者。盲审入口只提供：

- 9 个自然来源的原始播放；
- 冻结逐帧 PTS 索引；
- 精确显示帧预览；
- 人工选择的事件类别、非空渐变区间、确定性和证据文本。

`PASS1` 先签发。标注者可分批完成，浏览器自动保存草稿，并可下载覆盖进度和 JSONL。服务端重新校验每个帧身份。只有全部素材完整观看、PASS1 封存后，才允许签发 PASS2。PASS2 工作包不包含 PASS1 观察。两轮封存后，既有 `SINGLE_ANNOTATOR_TWO_PASS` 工具才能生成差异和最终复核记录。

该协议只衡量同一标注者的重复观察稳定性。`INTER_ANNOTATOR_AGREEMENT=NOT_APPLICABLE`，不得报告 Cohen's Kappa。

## 低算力档

`LOW_COMPUTE_CPU_V1` 固定 128 长边解码代理、单 FFmpeg/OpenCV 线程、42 帧环形缓存和条件单应性。预算为 Python 工作集 160 MiB、FFmpeg 工作集 160 MiB、进程树峰值提交 1 GiB、长片每媒体分钟墙钟 3 秒、取消延迟 2 秒。

Python 工作集和 FFmpeg 工作集分别计量。进程树使用 Windows Job Object 记录总提交峰值，不把两个工作集在任意时刻相加后冒充同步驻留。短片单独报告启动开销，墙钟预算只对至少 60 秒的冷启动素材应用。

## 复跑

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$py = '.tools/shot-baseline-venv/Scripts/python.exe'

& $py -B scripts/analyze_phase03123_collier.py `
  .tools/phase-03-1-2-3/collier-replay
& $py -B -m coframe_evaluation.coshot_phase03123.controls `
  .tools/phase-03-1-2-3/hard-replay validation
& $py -B scripts/run_phase03123_experiments.py `
  .tools/phase-03-1-2-3/experiment-replay
& $py -B -m coframe_evaluation.coshot_phase03123.performance `
  .tools/phase-03-1-2-3/performance-fixtures `
  .tools/phase-03-1-2-3/performance-replay
```

盲审启动：

```powershell
& $py -B -m coframe_evaluation.coshot_phase03123.cli `
  --root .tools/phase-03-1-2-3/review-final serve PASS1
```

封存 PASS1 后签发 PASS2：

```powershell
& $py -B -m coframe_evaluation.coshot_phase03123.cli `
  --root .tools/phase-03-1-2-3/review-final seal PASS1 `
  ANNOTATOR_A-PASS1.jsonl ANNOTATOR_A-PASS1-progress.json
& $py -B -m coframe_evaluation.coshot_phase03123.cli `
  --root .tools/phase-03-1-2-3/review-final issue-pass2
```
