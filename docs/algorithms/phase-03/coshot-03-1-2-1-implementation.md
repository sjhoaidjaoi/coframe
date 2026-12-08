# CoShot Phase 03.1.2.1 核心检测器

实现版本 `coframe.coshot/v0.1`。本阶段沿用 [Phase 03.1.2.0 的算法设计](coshot-algorithm-design.md)，实现硬切候选、双侧状态验证和候选证据。渐变、闪光、遮挡和相机运动的专用解释留给 Phase 03.1.2.2。候选置信依据用 `score` 和原始证据表达，校准实验另行验收。

## 数学模型

以 Phase 03.1.1.1 的 `FrameSample` 和 `FrameIdentity` 为输入。第 $i$ 张显示帧的相对时间为 $t_i=(PTS_i-PTS_0)\,n/d$。索引、候选、状态中心和检测直接持有原始帧身份。窗口选择和位置比较用有理数。连续帧索引、严格递增 PTS、稳定源哈希、视频流、时基和图像契约在入口检查。

输入长边上限 128。特征图长边上限 48，面积低通采样后划为 $4\times4$ 个块。每块的亮度距离为 $0.7|\mu_i-\mu_j|+0.3\operatorname{mean}|Y_i-Y_j|$。可信纹理块的结构距离为 $(1-\operatorname{corr}(g_i,g_j))/2$，其中 $g=(Y-\bar Y)/\max(\sigma,0.005)$。低纹理块给结构项缺失值。色度采用 8 个循环 Hue 箱和 3 个饱和度箱，线性分摊、以饱和度加权。双侧有色块用 Hellinger 距离，单侧有色块用饱和度差。

每个通道、块、锚定尺度和 PTS 间隔桶保留有界观测历史。背景窗口 1,250 ms，保护窗 65 ms。每桶用最近至多 24 个候选观测，背景少于四个样本时使用固定噪声地板。令 $m$ 为中位数，$s=\max(1.4826\operatorname{MAD},\epsilon)$，三个通道的 $\epsilon$ 分别为 0.022、0.065、0.085。标准化距离 $z=\min(16,\max(0,(d-m)/s))$。块分数取有效通道最大值，整体距离用块分数的截尾均值。邻帧及 100、250、500 ms 锚点都使用真实显示帧。锚点不足时该尺度缺席。

B1 的邻帧局部峰值越过冻结阈值进入硬切复核队列。100 ms 状态证据可支持较弱的邻帧峰值；两处较长尺度都很活跃时产生持续变化诊断。B2 在候选两侧各取至多 170 ms，遇到附近的独立峰时把窗口截到该峰。通过均匀 PTS 锚点各保留至多六个代表帧。两侧分开估计背景，跨侧比较取更保守的尺度。每组中心为最小化截断距离加权和的真实帧。使用截断 PTS 覆盖时长作权重，分割收益为

$$G_i=\frac{C(L_i\cup R_i)-C(L_i)-C(R_i)}{\sum_{j\in L_i\cup R_i}w_j}.$$

状态分离度采用 medoid 间距离减去两侧至各自 medoid 距离的 75% 分位数。块覆盖率统计跨中心标准化分数达到 2.2 的有效块。分离度、分割收益和覆盖率都达标时接受硬切。发生状态回归且中间只有两张支持帧时，候选保留 `AMBIGUOUS_TRANSIENT`。三帧短镜头与六帧 A→B→A 控制件都可保留两个边界。无法满足双侧支持、时间间隔、预算或状态分离时，生成明确诊断。B3 `Evidence` 记录两侧全部被选帧、medoid、背景支持、间隔锚点、覆盖、收益和硬切余量。闪光、遮挡、运动和补偿字段保持待验证状态。

## 流程

```mermaid
flowchart TD
    A[锁定媒体与显示帧索引] --> B[按真实 PTS 顺序读取 FrameSample]
    B --> C[低分辨率分块特征]
    C --> D[局部中位数和 MAD 归一化]
    D --> E[邻帧峰值和多尺度状态候选]
    E --> F[双侧 medoid 和覆盖率验证]
    F --> G[暂存硬切或不确定诊断]
    G --> H{EOF 后源和索引复核通过}
    H -->|通过| I[发布 Detection 和 Evidence]
    H -->|失败| J[只发布运行故障审计]
```

```text
for each exact frame:
    reject mixed input, repeated PTS or missing display ordinals
    extract compact tile features
    compare previous frame and observed time anchors against local noise
    enqueue local peaks and sustained evidence with bounded lookahead
    for each ready candidate:
        select true pre/post frames and evaluate robust split gain
        yield exact-frame HARD_CUT or a versioned diagnostic for staging
flush candidates with the frames actually available at EOF
commit the staged result after full decode and source/index verification
```

检测器驻留缓存至多 100 帧，候选队列约束为其中一半，历史队列按固定尺度及间隔桶限长。全帧特征开销随输入长度线性累积，双侧矩阵只对候选计算，每侧样本数有固定上限。评测端临时写入 JSONL，待完整解码后原子发布。训练和验证复用相同的锁定 FFmpeg 9.1、显示帧解码和精确一对一匹配工具。候选生成直接读取帧；训练网格和验证只用自身完整参考计分。

## 复跑顺序

在仓库根目录使用现有的基线实验环境。NumPy 和 OpenCV 复用 `evaluation/dependencies/shot-baselines-win-amd64.lock`。运行目录须独立。

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$py = '.tools/shot-baseline-venv/Scripts/python.exe'
$out = '.tools/coshot-independent-replay'
& $py -B -m coframe_evaluation.shot_dataset.coshot_controls "$out/controls"
& $py -B -m coframe_evaluation.coshot.experiment search "$out/controls" "$out/search" --freeze "$out/frozen.json"
& $py -B -m coframe_evaluation.coshot.experiment evaluate "$out/controls" "$out/train" --split train --ablate --freeze "$out/frozen.json"
& $py -B -m coframe_evaluation.coshot.experiment evaluate "$out/controls" "$out/validation" --split validation --ablate --freeze "$out/frozen.json"
```

归档的正式冻结配置绑定归档训练清单 SHA-256。要重放正式冻结文件，在重建视频后使用 ZIP 中对应的原始 `train.json`、`validation.json` 和 `indexes/`。新生成清单的记录时间会改变其文件摘要。七部公开原件可由逐项来源清单下载，核对 SHA-256 后放入独立目录，使用原始取得回执和以下入口重建其帧索引。

```powershell
& $py -B -m coframe_evaluation.shot_dataset.coshot_collection "$out/public"
& $py -B -m coframe_evaluation.coshot.experiment evaluate "$out/public" "$out/public-validation" --split validation --freeze "$out/frozen.json"
```

`--provisional-public-colour` 仅允许自然暂定素材。该探索路线复用已存在的 SDR 色彩解释补充工具，在缺标签时采用其已记录的归一化策略。探索结果保留独立运行审计和原始帧身份，只用于调阅和失败分析。
