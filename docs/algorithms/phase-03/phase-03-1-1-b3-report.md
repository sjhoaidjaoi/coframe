# B3 PySceneDetect ContentDetector 基线

B3 是 CoFrame 镜头边界检测的外部成熟算法对照。它直接消费 Phase 03.1.1.1 的 `FrameSample` 流，使用锁定版本 `scenedetect==0.7.3` 的 `ContentDetector`，不建立第二条解码链路，不使用平均 FPS 重建 VFR 显示帧。正式配置为 `b3-pyscenedetect-content/v1`、阈值 `36.0`、最短镜头 `0.6s`、HSV/边缘权重 `(1,1,1,0)`、`luma_only=false`、`kernel_size=null`、`MERGE`。

本阶段只实现 B3。B4、CoShot、真实素材定量泛化和 blind_test 评分未启动。

## 上游算法

PySceneDetect 把每张已解码帧转换为上游 `FrameTimecode` 和 BGR 图像，由 Detector 逐帧返回切点。本适配器使用其公开的：

- `ContentDetector.process_frame(timecode, frame_img)`
- `ContentDetector.post_process(last_timecode)`
- `StatsManager.get_metrics(cut, ["content_val"])`

`ContentDetector` 在相邻显示帧之间计算 HSV 三个通道的平均绝对像素差：

```text
delta_hue = mean(abs(H_t - H_t-1))
delta_sat = mean(abs(S_t - S_t-1))
delta_lum = mean(abs(V_t - V_t-1))

content_val =
    (delta_hue * 1 + delta_sat * 1 + delta_lum * 1 + delta_edges * 0)
    / (abs(1) + abs(1) + abs(1) + abs(0))
```

`content_val >= threshold` 进入上游 `FlashFilter(MERGE)`。最短镜头限制由上游执行，适配器不复制或替换该过滤逻辑。`content_val` 是未校准算法分数，不是概率或 confidence。

## 精确帧时间适配

对每个已通过 Phase 03.1.1.1 身份校验的 `FrameSample`：

```text
relative_pts = FrameSample.pts - FrameSample.first_pts
time_base    = Fraction(time_base_num, time_base_den)
timecode     = FrameTimecode(Timecode(relative_pts, time_base), fps=1/1)
```

`fps=1/1` 只满足上游 API 对 frame-rate 参数的要求；显示帧恢复不使用它的 `frame_num` 或平均 FPS。适配器维护：

```text
(relative_pts, time_base.numerator, time_base.denominator)
    -> immutable FrameIdentity
```

当上游正常返回切点或在 `post_process` 迟发切点时，适配器用返回 timecode 的同一有理 `(pts,time_base)` 反查 `FrameIdentity`，再写回原始 `asset_id`、`source_sha256`、流索引、`frame_index`、原始 `pts`、有理时基和 `source_time_us`。未找到、重复或无法一一对应的切点会使该素材失败，绝不退回 `frame_num` 索引或平均 FPS 近似。

该机制已覆盖：

- 非零起始 PTS；
- VFR 不规则显示间隔；
- B 帧视频；
- 超过 2^56 的 PTS 输入（仍在项目 int64 微秒契约范围内）；
- 上游延迟释放的切点。

例如 `syn-flash-burst` 的 frame 93、PTS `47616`、源微秒 `3100000` 的切点在 frame 111 才由上游释放；CoFrame 输出仍精确指向 frame 93 的原始 PTS。

## 输入输出契约

输入只来自既有 `coframe.shot-frame-sample/v1`。检测器验证：

- 首帧 `frame_index=0`；
- 来源哈希、流索引、首帧 PTS、时基不变化；
- 显示序号连续、PTS 严格递增；
- 显示尺寸、预处理版本与 BGR8 载荷一致；
- `coframe.shot-detection/v1` 的公共字段未被改写。

每条 `HARD_CUT` 使用新镜头第一张显示帧的 `start` 身份。`score` 保存上游该帧的 `content_val`。`evidence` 保存：

- `detector_version=scenedetect-0.7.3`；
- `detector_class=ContentDetector`；
- 适配器、过滤器、阈值和权重；
- `cut_returned_during_frame_index`；
- `mapping=EXACT_RELATIVE_PTS_AND_TIME_BASE`。

检测进程不读参考标签。评分进程独立读取冻结 `shot-annotation/v1.1` 开发参考，并复用已验收 B1 的一对一匹配和指标函数。

## 参数选择与冻结

冻结设计指定 `ContentDetector`、`0.6s` 最短镜头、三颜色通道等权、不使用边缘、自动 kernel 和 `MERGE`。本阶段只允许在预登记的 train 阈值网格 `18/27/36` 中选择阈值；其余参数在 search 配置中固定。选择规则预登记为：

1. 100 ms 微平均 F1 最大；
2. 困难负窗 FPPM 最低；
3. 阈值最小。

| train 阈值 | TP | FP | FN | Precision | Recall | F1 | 困难负窗 FPPM |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 18 | 6 | 10 | 1 | 0.375 | 0.857 | 0.522 | 10.97 |
| 27 | 6 | 9 | 1 | 0.400 | 0.857 | 0.545 | 10.97 |
| **36** | **6** | **8** | **1** | **0.429** | **0.857** | **0.571** | **10.97** |

按规则选择阈值 `36.0`，写入独立[冻结配置](../../../evaluation/configs/b3_pyscenedetect.yaml)。validation 只使用该配置。搜索参数、冻结配置、search 文件哈希和运行清单共同记录在验收包。

## 正式结果

使用 `shot-eval-v1.0.0` 的 50/100/250 ms 双侧容差。三个容差下 train 和 validation 的 TP/FP/FN 均相同。train 的 6 对匹配均落在同一显示帧，绝对边界时间误差为 0。

| 划分 | 资产 / 显示帧 | TP / FP / FN | Precision | Recall | F1 | 平均 / 中位 / P95 误差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 14 / 2,565 | 6 / 8 / 1 | 0.429 | 0.857 | 0.571 | 0 / 0 / 0 ms |
| validation | 6 / 1,110 | 0 / 0 / 0 | 未定义 | 未定义 | 未定义 | 无匹配 |

validation 没有硬切正例，因此硬切 Precision、Recall、F1 和误差为 `NOT_APPLICABLE`；不能把零预测或空分母写成 1.0。validation 成功运行并产生 0 个 B3 候选，18 秒已知困难负窗 FPPM 为 0。其覆盖仍记为 `PARTIAL`，因为缺少硬切、闪光、遮挡、渐变正例。

train 的 7 个困难负窗共覆盖 `547/20` 秒，5 个未匹配候选落入窗内，FPPM 为 10.97。来源组 bootstrap 使用固定种子 `20261203` 和 1,000 次重抽样，详细区间在 `train-experiment.json`。

## 每段素材结果

### train

| 素材 | 参考类型 | 帧数 | 检测数 | TP | FP | FN | 检测 frame_index |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| syn-circle-open | OTHER_GRADUAL | 180 | 0 | 0 | 0 | 0 | - |
| syn-continuous-motion | MOTION_NEGATIVE | 210 | 0 | 0 | 0 | 0 | - |
| syn-continuous-static | CONTINUOUS | 150 | 0 | 0 | 0 | 0 | - |
| syn-dissolve-04s | DISSOLVE | 150 | 0 | 0 | 0 | 0 | - |
| syn-fade-in-out | FADE_IN, FADE_OUT | 180 | 0 | 0 | 0 | 0 | - |
| syn-fast-motion | MOTION_NEGATIVE | 150 | 0 | 0 | 0 | 0 | - |
| syn-flash-burst | FLASH_NEGATIVE | 180 | 3 | 0 | 3 | 0 | 60, 93, 120 |
| syn-flash-single | FLASH_NEGATIVE | 180 | 1 | 0 | 1 | 0 | 90 |
| syn-hard-cut-portrait | HARD_CUT | 180 | 1 | 1 | 0 | 0 | 75 |
| syn-hard-cut-rapid | HARD_CUT | 180 | 4 | 4 | 0 | 0 | 30, 75, 114, 150 |
| syn-hard-cut-two | HARD_CUT | 180 | 1 | 1 | 0 | 0 | 90 |
| syn-low-light | EXPOSURE_NEGATIVE | 180 | 0 | 0 | 0 | 0 | - |
| syn-mixed-transitions | DISSOLVE, HARD_CUT, WIPE | 285 | 2 | 0 | 2 | 1 | 150, 240 |
| syn-occlusion-pass | OCCLUSION_NEGATIVE | 180 | 2 | 0 | 2 | 0 | 60, 127 |

### validation

| 素材 | 参考类型 | 帧数 | 检测数 | TP | FP | FN |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| syn-camera-pan | MOTION_NEGATIVE | 180 | 0 | 0 | 0 | 0 |
| syn-dissolve-1s | DISSOLVE | 180 | 0 | 0 | 0 | 0 |
| syn-dissolve-moving | DISSOLVE | 210 | 0 | 0 | 0 | 0 |
| syn-exposure-ramp | EXPOSURE_NEGATIVE | 180 | 0 | 0 | 0 | 0 |
| syn-handheld-shake | MOTION_NEGATIVE | 180 | 0 | 0 | 0 | 0 |
| syn-wipe-left | WIPE | 180 | 0 | 0 | 0 | 0 |

逐素材完整字段、参考 ID、源 PTS 和匹配误差保存在验收包的 `per-asset-results.jsonl` 与两个实验 JSON 中。

## B1、B2、B3 对照

三者使用相同冻结划分、参考 SHA-256、100 ms 主容差、困难负窗并集和来源组 bootstrap。下表只汇总硬切，不把渐变区间当作硬切真值。

| 划分 | 算法 | TP / FP / FN | Precision | Recall | F1 | 困难负窗 FPPM |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| train | B1 | 6 / 9 / 1 | 0.400 | 0.857 | 0.545 | 13.16 |
| train | B2 | 6 / 15 / 1 | 0.286 | 0.857 | 0.429 | 13.16 |
| train | **B3** | **6 / 8 / 1** | **0.429** | **0.857** | **0.571** | **10.97** |
| validation | B1 | 0 / 0 / 0 | 未定义 | 未定义 | 未定义 | 0.00 |
| validation | B2 | 0 / 5 / 0 | 未定义 | 未定义 | 未定义 | 16.67 |
| validation | **B3** | **0 / 0 / 0** | **未定义** | **未定义** | **未定义** | **0.00** |

这些差异只说明当前 20 段受控合成集上的工程对照，不说明 B3 在真实手机素材上更好。B3 对当前样本的闪光、遮挡和多转场混合素材仍有错误，validation 的类别覆盖不足，不能以零 FP 推断泛化能力。

## 失败案例

- `syn-flash-burst`：上游检出 frame 60、93、120，均落在完整 `FLASH_NEGATIVE` 窗口内。frame 93 的切点由上游在 frame 111 迟发；精确 PTS 映射仍然指回 frame 93。上游 `MERGE` 降低了部分双峰，但没有消除全部闪光误报。
- `syn-flash-single`：frame 90、PTS `46080` 的闪光候选 `content_val=110.63`，高于冻结阈值。单帧内容差无法区分闪光和真实硬切。
- `syn-occlusion-pass`：frame 60 和 127 的前景遮挡边界被报为硬切，分数约 37.48。该素材的冻结参考是困难负样本，B3 产生 2 个 FP。
- `syn-mixed-transitions`：frame 150 位于 WIPE 区间，frame 240 是未被参考接受的额外候选；参考硬切 frame 255、PTS `130560` 漏检。因此 100 ms 下为 0 TP、2 FP、1 FN。
- 渐变素材 `syn-circle-open`、`syn-dissolve-04s`、`syn-fade-in-out` 和无正例 validation 渐变素材没有 B3 硬切候选。B3 只输出 `HARD_CUT`，不能把这一行为解释为渐变识别成功。

## 性能与资源

Windows 11 10.0.26300、AMD Ryzen 9 8945HX、32 个逻辑处理器、Python 3.12.16、OpenCV 5.1.0、PySceneDetect 0.7.3、锁定 FFmpeg 9.1。OpenCV、FFmpeg 解码、滤镜和 rawvideo 输出均配置为单线程；素材并发为 1。

代表素材 `syn-hard-cut-rapid` 为源 640×360、180 帧、6 秒。每种输入尺寸运行 3 次新 Python 进程和 3 次同进程重复，共 18 次实际运行，全部 FFmpeg 退出 0。

| 输入尺寸 | 模式 | 全链路 FPS 中位 | 每帧 B3 P50 / P95 (ms) | 两进程峰值工作集中位上限 (MiB) |
| --- | --- | ---: | ---: | ---: |
| 128×72 | 新进程 / 重复 | 660 / 697 | 约 0.56–0.58 | 85 |
| 256×144 | 新进程 / 重复 | 570 / 578 | 约 0.79–0.81 | 86 |
| 512×288 | 新进程 / 重复 | 218 / 229 | 约 3.17–3.26 | 92 |

上表是代表性素材的实测，不等于长视频或手机 4K 性能。性能原始 JSON 保留每次运行的帧级耗时、CPU 秒、工作集、管道关闭和 FFmpeg 退出码。

## 复杂度与依赖

对 `T` 张显示帧、每帧 `N` 个像素，`ContentDetector` 每帧执行 BGR→HSV 和三次平均绝对差，时间复杂度为 `O(TN)`；适配器主要保存上一帧 HSV 平面和当前帧，像素空间为 `O(N)`。`StatsManager` 额外保存每帧标量分数，空间为 `O(T)`。切点过滤对候选做常数次比较，不增加另一层阈值。

PySceneDetect 和 OpenCV 位于独立实验锁 `evaluation/dependencies/shot-baselines-win-amd64.lock`，版本由 SHA-256 锁定；没有升级项目主依赖或改变 FFmpeg 锁。上游包没有完整 PEP 561 类型标记，因此 B3 源码使用显式 adapter 边界并在定向 Mypy 检查中通过。

## 当前局限

- 只在 14 段 train 和 6 段 validation 冻结合成视频上完成正式硬切实验，真实视频泛化未验证。
- validation 无硬切正例；P/R/F1 不可计算，不能根据零 FP 宣称 F1 或泛化通过。
- 低亮度、高亮度、闪光、遮挡、运动和渐变存在预期混淆；`ContentDetector` 本身不提供渐变区间输出。
- `fps=1/1` 只用于满足 PySceneDetect 的 timecode 构造 API；本阶段没有证明上游内部所有可选的 frame-number 功能都适合 VFR。当前正式路径只依赖精确 PTS/time_base 和逐帧顺序。
- 未运行 blind_test，未读取盲测标签，未作真实手机镜头边界定量评测。
- 未实现 B4 投票、闪光消融、渐变分支、CoShot 或后续叙事算法。

[冻结评测协议](shot-evaluation-protocol.md) · [精确帧输入](shot-frame-input.md) · [验收报告](../../acceptance/phase-03-1-1-4-report.md)
