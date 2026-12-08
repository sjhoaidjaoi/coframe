# CoShot Phase 03.1.2.2 竞争解释模型

本阶段最终实现为 `coframe.coshot/v0.2.1`。它直接消费精确的 `FrameSample`，复用冻结 v0.1 的候选及双侧状态证据。新版本位于 `algorithms/src/coshot_explain/`，与此前的独立实验入口共存。原始候选、各模块提议、补偿尝试和最终选择各有可核验的记录。

## 观测、候选与缓存

令第 $i$ 帧的时间为 $t_i=(PTS_i-PTS_0)\,n/d$。每帧缓存长边至多 128 的 BGR/灰度代理、$8\times8$ 分块和精确身份。流水线同时接收 v0.1 的中位数/MAD 峰值与 medoid 证据，以相邻低幅起始变化补充缓慢转场；运动估计仅对具备局部活动的候选运行。默认前瞻 820 ms，代理环形缓存至多 108 帧。候选状态中的关键时刻继续引用实际缓存帧。触及容量且前瞻不足时保留预算诊断。额外滤镜或模型不由外部请求选择。

## 闪光与曝光

对预观察 $A$ 和候选 $F_i$，令 $d_b=\operatorname{mean}_{p\in b}(F_i(p)-A(p))$。记录亮度升高超过门槛的块比例及剪裁加性光照模型 $\min(1,A+d_b)$ 的残差。全局结构相关或局部块内部残差支持光照解释。随后要求真实 PTS 内出现连续两张原背景恢复帧，复核 RGB 距离与结构相关。连闪中的单个恢复帧只能占据闪光内部。每个活跃帧还需满足亮度模型或结构保留约束，避免将异常段中的独立镜头一并归为闪光。连续曝光由同一结构下的单调亮度阶梯与纹理保持证据支持。保存闪前、闪中、闪后的原帧序号、PTS 和时基。

## 遮挡

背景为候选前已观察到的稳定画面。第 $i$ 帧在块 $b$ 的背景差 $e_{i,b}=\operatorname{mean}_{p\in b}|F_i(p)-A(p)|$ 形成掩码。对前景聚类计算主要四连通分量比例、掩码面积与质心轨迹。用未遮挡块直接检验背景连续性，再用进入、退出及连续恢复帧封闭事件。面积或质心轨迹太弱时保留原判断。整屏纹理突失且几何关系无法证实时输出 `UNCERTAIN`。掩码、重叠分母和可见残差进入证据。

## 相机运动与切换保护

每个候选最多取 96 个角点。相位相关在可靠时初始化 LK 跟踪，前后向误差过滤后用 RANSAC 估计相似仿射（平移、旋转和等比缩放）。条件单应性还须通过凸视域、面积、相同重叠范围及额外残差收益的检查。两种模型都记录内点、空间象限支持、变换矩阵和真实像素重叠。未补偿误差与补偿误差使用同一掩码 $M$。设 $A_T$ 为变换后的前帧，收益为

$$q=1-\frac{\operatorname{MAE}_M(A_T,B)}{\max(\epsilon,\operatorname{MAE}_M(A,B))}.$$

全局低误差可能掩盖局部改变。若 B2 已支持硬切，v0.2.1 在同一几何模型及真实重叠区域复核候选后连续三帧。对具有至少 72% 有效像素的块，保留满足 $\min_j\operatorname{MAE}_{b\cap M}(A_T,B_j)\ge 0.055$ 的残差掩码。至少两块出现持续变化、切后状态又稳定时，保留硬切并保存原运动提议及残差。该门槛由旧训练相似硬切和新训练相机运动的残差分离得到。 [OpenCV 光流](https://docs.opencv.org/4.x/dc/d6b/group__video__track.html) · [OpenCV 几何估计](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

## 渐变与精确端点

用前后稳定状态 $A,B$ 拟合连续帧，找到首个活跃显示帧和首个确认的新状态显示帧。混合位置 $\alpha_i=\operatorname{clip}_{[0,1]}\langle F_i-A,B-A\rangle/\|B-A\|^2$，以多帧单调趋势和归一化像素残差与突变模板竞争。黑场在不同端点时区分 `FADE_IN/FADE_OUT`，两端有结构且状态独立时可判 `DISSOLVE`。`WIPE` 计算有效块的首次跨中点位置，比较横向或纵向进度相关性与空间二态残差。空间前沿的残差收益须胜过混合模型。输出 `[start,end)`，`end_frame` 指向实际右端显示帧，最后一张真实黑场帧可以是右端点。片尾仍在渐变时返回 `NO_OBSERVED_END_FRAME`，对应端点字段为空。

`confidence` 留空，`score` 表示模型证据等级。融合保留 v0.1 原始记录和各模块提议，近似同级的竞争转入 `UNCERTAIN`。已由同一模型解释的内部峰或恢复端点关联到原事件，避免重复报切。审核者可用稳定 `decision_id` 关联更正记录，原始推理结果与标注仍独立保存。

```text
verify frozen frame index and original media
for each displayed frame:
    update bounded proxy cache and feed frozen B1–B3
    when a candidate has the requested observed context:
        collect light, foreground, geometry and transition evidence
        preserve non-rigid persistent state after reliable geometric alignment
        select cut, gradual transition, explained non-edit or uncertainty
        stage raw evidence and exact frame references
at verified EOF:
    close visible endpoints and keep incomplete endpoints unknown
    publish the complete staged record, or publish a failure-only audit
```

## 复跑与计量

实验使用锁定的 Python 3.12.16、NumPy 2.5.5、OpenCV 5.1.0、FFmpeg 9.1。关闭 OpenCL，OpenCV 和 FFmpeg 采用单线程设置。按 55 ms PTS 容差最大匹配且最小化误差，分别计算类型、混淆、候选、未知和端点。旧 28 个控制件只按原硬切参考计分。自然源作为暂定探索，无完整集 F1。

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$py = '.tools/shot-baseline-venv/Scripts/python.exe'
$out = '.tools/phase-03-1-2-2-replay'
& $py -B -m coframe_evaluation.coshot_competition.controls "$out/train" train
& $py -B -m coframe_evaluation.coshot_competition.experiment search "$out/train" "$out/search" --freeze "$out/frozen.json"
& $py -B -m coframe_evaluation.coshot_competition.controls "$out/holdout" validation --holdout
& $py -B -m coframe_evaluation.coshot_competition.experiment evaluate "$out/holdout" "$out/report" --split validation --training "$out/train" --freeze "$out/frozen.json" --ablate
& $py -B -m coframe_evaluation.coshot_competition.performance "$out/holdout" "$out/ffmpeg.json"
```

正式冻结文件绑定归档训练清单的字节摘要。使用已打包控制件和清单可直接复跑正式冻参。Python 进程报告本进程 CPU、工作集高水位与包含解码的运行墙钟。另一路用同一锁定命令独立回放，通过 Win32 计量 FFmpeg 子进程 CPU 和工作集峰值，校验 rawvideo 输出字节数。两路工作集峰值可能出现在不同时刻，只按各进程报告。 [Windows 进程时间](https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes) · [Windows 工作集](https://learn.microsoft.com/en-us/windows/win32/psapi/process-memory-usage-information)
