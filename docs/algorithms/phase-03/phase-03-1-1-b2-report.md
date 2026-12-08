# B2 HSV 颜色直方图镜头边界检测

B2 在相邻显示帧间比较全局颜色分布。正式配置为 `b2-hsv-histogram/v1`、HSV 三维联合直方图 `12×6×6`、L1 归一化、Bhattacharyya 距离和固定阈值 `0.50`。

## 算法与契约

使用 OpenCV `COLOR_BGR2HSV` 转换 Phase 03.1.1.1 的 BGR8 图像。8 位 H 取 0–179，S 和 V 各取 0–255。各通道在这些半开区间等宽分箱，计数对应全部有效像素。令 $p_t(k)=n_t(k)/\sum_j n_t(j)$，按冻结设计计算：

```text
coefficient = sum(sqrt(p_current[k]) * sqrt(p_previous[k]))
distance = sqrt(1 - clamp(coefficient, 0, 1))
if distance >= threshold:
    emit HARD_CUT at the current display frame
```

直方图相同距离为 0，支持完全分离时距离为 1。当前仅保留前一帧的直方图平方根，原色帧逐帧消费。输入首帧仅建立前驱。显示序号、源身份、PTS 单调性、图像尺寸和预处理一致性均被验证。$T$ 帧、每帧 $N$ 个像素、$K$ 个直方图箱时，时间复杂度为 $O(T(N+K))$，驻留空间为 $O(N+K)$。

使用既有 `FrameSample` 与 `coframe.shot-detection/v1`。事件保留当前帧源 SHA-256、流索引、显示序号、整数 PTS、有理时基以及微秒。诊断包含配置中的通道、箱数、阈值、Bhattacharyya 系数和前一显示帧身份。分数为颜色分布距离。检测过程只读合成开发素材和冻结帧索引，评分进程单独加载开发参考。素材校验失败时撤销该素材的暂存预测。

## 参数与归一化验证

按 [冻结设计](shot-baseline-design.md) 从建议的 `18×8×8` 出发。预登记正式 HSV 网格覆盖三组分箱与三个阈值，同时对固定的 `18×8` H-S 二维做 train 消融。只有正式 HSV 候选可入选。排序先取 100 ms 微平均 F1 最大值，再比较困难负窗 FPPM 和候选 ID。validation 只使用冻结的入选参数。

| 通道与分箱 | 0.20 训练 F1 | 0.35 训练 F1 | 0.50 训练 F1 |
| --- | ---: | ---: | ---: |
| HSV 12×6×6 | 0.182 | 0.308 | **0.429** |
| HSV 18×8×8 | 0.130 | 0.255 | 0.400 |
| HSV 24×12×12 | 0.079 | 0.207 | 0.316 |
| H-S 18×8，train 消融 | 0.222 | 0.343 | 0.273 |

省略 V 降低了部分训练误报。H-S 阈值 0.50 时只保留 3 个训练 TP，正式入选配置保留 6 个。用两个 train 素材的 358 个邻帧对核对归一化。OpenCV 独立比较函数分别接收原始计数、L1 和 L2 直方图，其内部的 Bhattacharyya 归一化对整体比例缩放不变。与 B2 的 float64 L1 实现比较，最大分数差为 $7.49\times10^{-9}$，阈值决策差异为 0。正式评测继续使用 L1 概率直方图。

## 冻结数据结果与 B1 对照

沿用 [冻结评测协议](shot-evaluation-protocol.md) 与已验收 B1 的精确有理时间匹配、指标与困难负窗并集。以下结果在 50、100、250 ms 三档均相同。所有已匹配的参考边界与预测落在同一张显示帧。

| 划分 | 算法 | 素材 / 显示帧 | TP / FP / FN | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| train | B1 | 14 / 2,565 | 6 / 9 / 1 | 0.400 | 0.857 | 0.545 |
| train | B2 | 14 / 2,565 | 6 / 15 / 1 | 0.286 | 0.857 | 0.429 |
| validation | B1 | 6 / 1,110 | 0 / 0 / 0 | 未定义 | 未定义 | 未定义 |
| validation | B2 | 6 / 1,110 | 0 / 5 / 0 | 未定义 | 未定义 | 未定义 |

train 的 B2 困难负窗有 6 个误报，覆盖 27.35 秒，FPPM 为 13.16，与 B1 相同。B2 多出的 6 个训练误报均在困难负窗外，出现在渐变和混合转场素材。validation 的 5 个误报均在曝光变化负窗，整体 FPPM 为 16.67（18 秒），曝光类 FPPM 为 50.00（6 秒）。该划分没有硬切参考，验证覆盖记为 `PARTIAL`。训练结果采用 13 个来源组做 1,000 次 bootstrap，972 次 F1 有定义，100 ms 下 B2 F1 的 95% 区间为 [0, 0.857]。

### 独立对照夹具

在正式参数冻结后，对相同的受控像素序列运行两种算法。分数使用各自量纲，按对应冻结阈值判定。

| 情况 | B1 | B2 |
| --- | --- | --- |
| 普通硬切 | 检出 | 检出 |
| 低亮度异色硬切、高亮度异色硬切、灰度相等的换色 | 漏报 | 检出 |
| 同直方图的连续空间位移 | 误报 | 无候选 |
| 同直方图但空间布局明显改变的硬切 | 检出 | 漏报 |
| 闪光、前景遮挡、连续镜头突然换色 | 均产生误报 | 均产生误报 |
| 缓慢增亮恰好跨越 V 分箱界线 | 无候选 | 误报 |

全局直方图能捕捉灰度相似时的色彩变化，也会丢失像素位置。较粗分箱降低部分量化噪声，渐变或曝光使颜色质量跨过边界时，仍可能产生较大的单帧分数。固定阈值对闪光、遮挡和真实硬切无法仅靠全局距离消歧。

### 失败案例

- train 的 `syn-flash-single` 在帧 90（PTS 46080）和帧 94（PTS 48128）均产生距离 1.0。帧 94 超过冻结闪光负窗右端点，因此只进入全局硬切 FP。连同闪光连发素材，B1 与 B2 各产生 8 个闪光相关候选。
- `syn-mixed-transitions` 的硬切参考在帧 255（PTS 130560），B2 相邻差为约 0.00808。帧 240（PTS 122880）出现距离 1.0 的候选，与参考相差 500 ms。两者在三档容差下均不匹配，B1 也出现同一对误报和漏报。冻结参考保留原值。
- validation 的 `syn-exposure-ramp` 在帧 20、56、91、135、170 产生 5 个候选，距离约 0.664–0.712。联系表可见帧 19–20、55–56 的视觉内容连续。阈值和分箱在看到该结果之前已经冻结。

## 性能与复跑

Windows 11、AMD Ryzen 9 8945HX（32 逻辑处理器）、Python 3.12.16、OpenCV 5.1.0、锁定 FFmpeg 9.1。代表素材 `syn-hard-cut-rapid` 为 640×360、180 帧、6 秒。每个输入尺寸各运行三次新 Python 进程和三次同进程重复。原始采样包括每帧 B2 耗时、Python 与主 FFmpeg 进程 CPU 时间和 20 ms 同步工作集。全链路 FPS 包括 FFprobe、校验、解码及 B2，工作集统计范围为 Python 和主 FFmpeg 两个进程。

| 输出尺寸 | 每帧 B2 中位耗时，新进程 / 重复 | 全链路 FPS，新进程 / 重复 | 两进程联合工作集峰值 |
| --- | ---: | ---: | ---: |
| 128×72 | 0.070 / 0.066 ms | 789 / 903 | 84.54 MiB |
| 256×144 | 0.123 / 0.125 ms | 808 / 851 | 85.40 MiB |
| 512×288 | 0.320 / 0.321 ms | 612 / 642 | 88.68 MiB |

在仓库根目录使用 [锁定实验环境](../../development/shot-input-guide.md)：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$shotPython = ".tools/shot-baseline-venv/Scripts/python.exe"
& $shotPython -B -m coframe_evaluation.shot_baselines.b2_runner --split validation --run-id b2-validation-local
& $shotPython -B -m coframe_evaluation.shot_baselines.b2_evaluation --split validation --run-id b2-validation-local
& $shotPython -B scripts/run_b2_experiment.py
```

本报告的实测范围为冻结合成开发素材与独立像素夹具。真实视频、盲测、渐变类型识别和后续基线等待其各自阶段验收。
