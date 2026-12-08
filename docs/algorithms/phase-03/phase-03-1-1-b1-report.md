# B1 固定阈值灰度帧差

B1 在一段视频的连续显示帧之间检测硬切候选。算法逐帧使用 Phase 03.1.1.1 的 BGR8 输入，新镜头的第一张显示帧作为边界。冻结配置为 `b1-grayscale-diff/v1`、阈值 `0.15`、像素变化诊断阈值 `24`。

## 算法

令 $G_t=\mathrm{cvtColor}(F_t,\mathrm{COLOR\_BGR2GRAY})$，$D_t(x)=|G_t(x)-G_{t-1}(x)|$。$N$ 为有效画面像素数。现阶段每个输入像素都有效。

```text
mean_absolute_difference = sum(D) / N
score = mean_absolute_difference / 255.0
changed_pixel_ratio = count(D >= changed_pixel_delta) / N
emit HARD_CUT at frame[t] if score >= threshold
```

按本轮书面授权使用归一化平均帧差作为唯一判定分数。既有设计中的像素变化占比进入候选诊断。用 OpenCV `absdiff` 计算 uint8 的绝对差，用 uint64 求和后归一化。分数表示画面亮度差异，尚未做概率校准。

```text
previous = first frame converted to grayscale
for current in remaining display frames:
    confirm consecutive display index, increasing PTS and consistent source and geometry
    gray = convert current BGR8 to grayscale
    diff = OpenCV absdiff(previous, gray)
    if mean(diff) / 255 >= threshold:
        emit detection with current's frozen identity and diagnostic evidence
    previous = gray
```

首帧只建立前驱，空输入和单帧输入无候选。相邻帧的源、时基、显示顺序、尺寸或预处理身份变化时拒绝处理。B1 沿用 [FrameSample 契约](shot-frame-input.md) 的显示顺序、缩放和图像类型。输出继续使用 `coframe.shot-detection/v1`。源哈希、流索引、精确 PTS、时基和微秒在 `start` 中保存，版本和配置哈希在顶层保存，阈值和前驱 PTS 在 `evidence` 中保存。稳定 ID 由版本、配置哈希和源帧身份计算。已输出的候选在素材完整校验和子进程正常退出后原子发布。

(T) 帧、每帧 (N) 像素时，算法时间复杂度 (O(TN))、驻留像素空间 (O(N))。内存只持有当前 BGR8、上一灰度、当前灰度和差分缓冲。批处理以素材为单位暂存 JSONL，算法迭代器无需预加载视频。

## 参数选择与运行

[预登记搜索网格](../../../evaluation/configs/b1_grayscale_diff_search.yaml) 在 train 的 14 段冻结合成视频上逐一执行。优先选择 100 ms 微平均 F1，平局依次按困难负窗 FPPM 最低、阈值最小。阈值 `0.15` 与 `0.20` 的 F1 和 FPPM 相同，按规则选择前者。选定值在运行 validation 前写入 [独立冻结配置](../../../evaluation/configs/b1_grayscale_diff.yaml)。训练网格、冻结 train 与再次运行 train 的入选候选 JSONL 哈希一致。

使用 Phase 03.1.1.1 的 [实验环境](../../development/shot-input-guide.md)，在仓库根目录运行。

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$shotPython = ".tools/shot-baseline-venv/Scripts/python.exe"
& $shotPython -B -m coframe_evaluation.shot_baselines.b1_runner --split validation --run-id b1-validation-local
& $shotPython -B -m coframe_evaluation.shot_baselines.b1_evaluation --split validation --run-id b1-validation-local
& $shotPython -B scripts/run_b1_experiment.py
```

检测进程只读清单、索引和视频。评测进程单独读取预定 SHA-256 的开发参考和完整运行制品。train-only 搜索入口只接受预登记阈值，validation 入口只使用冻结配置。

## 评测结果

采用 [冻结评测协议](shot-evaluation-protocol.md) 的 50、100、250 ms 双侧容差。用源 PTS 计算精确有理时间，先最大匹配数，再最小化总绝对误差，再按预测 ID 与参考 ID 字典序选择。保持每个预测和参考最多使用一次。报告误差为匹配的绝对时间差。

| 划分 | 资产 / 显示帧 | 容差 | TP / FP / FN | Precision | Recall | F1 | 平均 / 中位 / P95 误差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| train | 14 / 2,565 | 50、100、250 ms 各自结果 | 6 / 9 / 1 | 0.400 | 0.857 | 0.545 | 0 / 0 / 0 ms |
| validation | 6 / 1,110 | 50、100、250 ms 各自结果 | 0 / 0 / 0 | 未定义 | 未定义 | 未定义 | 无匹配 |

三个容差下，训练数据的六对匹配均落在参考帧本身。训练来源组 13 个，3 个具备硬切正例并参与有效组指标。按冻结种子 `20261203` 做 1,000 次来源组重抽样，训练 100 ms 的 F1 在 972 次有定义，95% 区间为 [0, 1]。有定义组的宏平均 F1 为 0.667。validation 的五个来源组均无硬切正例。

训练困难负窗为 7 段、27.35 秒，按素材取区间并集。6 个未匹配候选落在窗内，FPPM 为 13.16。9 个训练误报中，其余 3 个落在困难负窗外。validation 有 3 段困难负窗，覆盖 18.0 秒，窗内误报 0，FPPM 为 0.00。其类别覆盖为运动、手持抖动（冻结标签归入运动）和曝光变化。

| 训练阈值 | TP | FP | FN | F1 | 负窗 FPPM |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.02 | 6 | 221 | 1 | 0.051 | 425.59 |
| 0.04 | 6 | 138 | 1 | 0.079 | 291.77 |
| 0.06 | 6 | 122 | 1 | 0.089 | 256.67 |
| 0.08 | 6 | 85 | 1 | 0.122 | 177.70 |
| 0.10 | 6 | 54 | 1 | 0.179 | 109.69 |
| 0.12 | 6 | 16 | 1 | 0.414 | 26.33 |
| **0.15** | **6** | **9** | **1** | **0.545** | **13.16** |
| 0.20 | 6 | 9 | 1 | 0.545 | 13.16 |
| 0.25 | 4 | 8 | 3 | 0.421 | 13.16 |
| 0.30 | 4 | 8 | 3 | 0.421 | 13.16 |

## 失败案例

- `syn-flash-single` 的闪光进入帧 90（PTS `46080`）和恢复帧 94（PTS `48128`）得到 0.495 与 0.497，均超阈值。两个方向的亮度突变解释了双峰。恢复帧在冻结负窗右端点之后，计入硬切 FP。负窗分母保留原范围。
- `syn-flash-burst` 共 6 个误报，其中 5 个在负窗内。单一相邻帧强度差无法辨别反复亮度突变及内容切换。
- `syn-mixed-transitions` 的候选帧 240（PTS `122880`，8.000 秒）得分 0.2395。参考硬切位于帧 255（PTS `130560`，8.500 秒），其相邻帧得分只有 0.00089。两个位置相距 500 ms，三个容差均无法匹配。联系表可看到帧 239–240 有明显画面变化，帧 254–255 画面接近。计分沿用冻结参考。

验收包包含两处典型案例的前后帧联系表与精确诊断。独立的纯色、低/高对比度、连续运动、闪光、渐变、遮挡和连续镜头夹具覆盖算法预期边界。

## 资源与适用范围

使用 Windows 11、AMD Ryzen 9 8945HX（32 逻辑处理器）、Python 3.12.16、OpenCV 5.1.0、FFmpeg 9.1。B1 使用 CPU，OpenCV、FFmpeg 解码、滤镜和 rawvideo 输出各配置一线程。代表性冻结 train 视频为 640×360、180 帧、6 秒。三个输入长边预算，各执行 3 次新 Python 进程和 3 次同进程立即重复。操作系统缓存未人为清空。

在正式输入 256×144 下，B1 每帧开销中位数约 0.07 ms，P95 约 0.15–0.17 ms。全链路中位吞吐约 820–910 FPS。128×72 和 512×288 分辨率用于资源对照，每帧中位开销分别约 0.03 ms 和 0.14 ms。这三组测试均产生 4 个候选。在 20 ms 同步抽样下，Python 与主 FFmpeg 子进程的联合工作集峰值约 84–89 MiB，单逻辑核 CPU 用量定义为两进程 CPU 秒数除以墙钟秒数。原始资源记录包含每帧耗时、各进程 CPU 秒、工作集、传输 I/O 和子进程退出。全链路计入探测与校验，资源采样覆盖 Python 和主 FFmpeg 解码子进程。

B1 的正式评测只覆盖受控合成硬切。低亮度对比、亮度相同的换色、运动、闪光和遮挡均可能造成漏报或误报。渐变类型与真实手机素材的定量泛化尚未验证。B2 后续使用同一帧契约比较颜色分布，B3 提供外部对照，B4 可在同一精确帧身份上组合候选。三者均等待各自阶段授权。
