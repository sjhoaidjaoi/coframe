# Phase 03 候选数学模型与伪代码

Phase 03.0 只验证输入可行性。以下模型属于后续候选。文献对应 [调研表](literature-review.md)，对照/消融及验收值见 [评测计划](evaluation-plan.md)。时间统一为 [源时间契约](feature-contracts.md) 的微秒。所有阈值由预先划分的开发数据确定，按 profile 固定，任何诊断分数均保留量纲和公式版本。

## 1. 镜头边界

输入是按显示顺序读取的帧 $I_i$、真实 $t_i$、可用像素区域和色彩标记。输出包括 ShotSegment、切换类型、候选窗口、阈值和抑制/接受理由。在旅行快摇、校园闪光和聚会暗光中分别验证。变量 $N$ 为采样帧数，$P$ 为缩放后的像素数，$B$ 为固定直方图 bins，$W$ 为本地时间窗最大的帧数，$K$ 为每帧候选点数，$R$ 为 RANSAC 最大迭代数。

- 相邻亮度差 $d_L=\operatorname{mean}_{x\in M}|Y_i(x)-Y_{i-1}(x)|/255$。在合法色彩及足够饱和区域计算 HSV 直方图 L1 距离的一半 $d_H=\frac12\sum_b|h_{i,b}-h_{i-1,b}|$，各 $h$ 归一为和 1。$d_E$ 为双帧二值梯度边缘的 Jaccard 距离，空并集记缺证据。
- 先估计相邻帧的稀疏全局仿射 $A_i$。匹配内点数、比例和网格覆盖达阈值且尺度/位移合理时，在有效重叠区计算 $d_R=\mathrm{mean}|Y_i-Y_{i-1}\circ A_i^{-1}|/255$。同时保留原始差和有效覆盖；估计失败时回到原始差，并降低运动结论可用性。
- 计算 $s_i=\sum_{j\in V_i}w_j d_j/\sum_{j\in V_i}w_j$，其中可用分量按 profile 限制。引入 `available_features`，缺失组合单独校准阈值，分量不足则 `UNKNOWN`。对于前后 0.6 s，排除候选及其临近 0.1 s，求 $m=\mathrm{median}(s)$、$q=1.4826\,\mathrm{median}(|s-m|)$；局部门限 $\max(\theta_0,m+\kappa\max(q,\epsilon))$。窗口不足时使用固定阈值候选，并标记回退。
- 高峰经过按真实时间的局部极大值筛选。短暂亮度冲击且两端内容相似，产生 `FLASH_LIKE` 候选并降权。持续 0.2–1.5 s 的中等残差，具有有序色彩/亮度变化和端点充分差异时，提出渐变过渡 `[a,b)`，切点为近似过渡中点对齐源帧。运动内点覆盖强且补偿残差低时降低切换证据，运动估计失败和低光时保留拒绝理由。最短镜头按微秒约束，保留调参时的快切漏检分层。

```text
for each timestamped frame, keep one previous frame and a bounded score window:
    compute visible-pixel differences, histogram distance and available edge difference
    when raw change is high, attempt capped sparse motion estimation; store coverage and residual
    calculate component-aware score and enqueue
    once right context is complete, compare candidate with local median/MAD and the fixed floor
    before publishing, test flash recovery, motion dominance and short gradual trajectory
    merge nearby candidates deterministically by type, score, then earlier source time
    for borderline intervals, recheck a bounded window on source PTS if the proxy map is valid
emit ordered deduplicated boundaries and partition valid coverage
if no boundary survives in a valid continuous interval, emit that interval as one shot
if features or timing are unusable, return the unavailable interval and reason
```

逐帧上界 $O(N(P+B+K^2+RK+W\log W))$，稀疏暴力匹配 $K^2$ 只在候选窗启用，$O(P+K+W)$ 工作内存外加分块结果。固定阈值为 A0，PySceneDetect Content/Adaptive 为外部对照。相较滚动平均，待验证的集成差异是按 PTS 的邻域、MAD、显式运动/闪光分支和渐变证据。稳健统计、运动补偿与镜头检测各自均已有成熟方法。比较去除各分支、邻域半径、MAD 阈值与采样间距的影响。关闭时检查空镜头、无效时间、硬切 ±80 ms 和渐变区间指标。

## 2. 代表帧选择

输入为一个有效镜头、最多 $n=120$ 个按 PTS 取样的候选、版本化描述子和可选可解释质量 $q_j\in[0,1]$。先按 0.25–0.5 秒网格抽样并补首/中/末有效显示帧，去除同一身份，过滤已确认不可用帧。对时长为 $D$ 秒的镜头，初始预算 $b=\min(n,5,1+\lfloor D/8\rfloor+\mathbb{1}[v>v_0])$，$v$ 为开发集定义的内容变化聚合。高变化加额只能在同总预算或独立动态预算实验中报告。

对代表候选 $j$ 与被覆盖帧 $i$，定义 $s_{ij}\in[0,1]$ 为由归一化直方图交集、截断 pHash 相似度及可选同嵌入版本的视觉相似线性组合。时长权重 $u_i$ 为该候选负责的相邻时间单元占镜头时长比例。优化

```text
F(S) = α Σ_i u_i max_{j∈S} s_ij
     + β Σ_{j∈S} q_j / b
     + γ Σ_{time_bin covered by S} time_bin_weight
     − λ Σ_{j<k, j,k∈S} max(0, s_jk − τ) / max(1,b(b−1)/2)
constraints: 1 ≤ |S| ≤ b, all j within shot and authorized, separation ≥ δ when possible
```

若 $q_j$ 全缺，profile 统一关闭质量项并记录原因。局部缺失使用全镜头独立的无质量策略，避免对缺失者隐性惩罚。均匀非负项的纯覆盖变体可用经典单调子模基线；显式冗余惩罚和时间可行约束下用启发式，保留每步边际收益，不承诺全局最优。

```text
verify candidate identities and apply exclusions; build bounded similarity matrix
derive b from duration and candidate change; choose consistent quality availability branch
start with empty set and all coverage scores at zero
repeat until b or no positive gain:
    evaluate feasible frames against cached coverage, quality, time-bin gain and redundancy
    choose largest marginal gain; ties use earlier source time then stable frame ID
    update coverage maxima, bins and redundancy sums
if empty with a valid frame, select the best feasible single frame with fallback reason
optionally test a bounded 1-swap sweep on small sets; retain only strict gain
return ordered selection, budget, contributors and quality version
```

描述子维数 $d$ 时，预计算 $O(n^2d)$ 时间和 $O(n^2)$ 空间，贪心 $O(bn(n+b))$，一轮 1-swap 增加 $O(bn(nb+b^2))$ 的直接重算上界。比较固定间隔、中点、k-medoids/中心近邻、质量排序。消融质量、时间覆盖和冗余，扫 $b,\lambda,\delta$。验收关注同预算内容覆盖率、冗余率和人工质量，避免为同场景美学直接定真值。

## 3. 画面质量与无效区间

输入为帧时间、选定色彩转换、镜头边界及有效像素掩码，输出每个窗口各分量、可用性、质量综合评分与左闭右开 InvalidInterval。$P,N,W,K,R$ 与镜头定义相同，$M$ 为窗口数。

- 清晰度计算 $V_L=\mathrm{Var}(\Delta Y)$ 和 $G=\mathrm{mean}(G_x^2+G_y^2)$，采用统一尺度，保留原始值。梯度稀疏时 `LOW_TEXTURE` 并标记焦点质量不可判，避免艺术模糊被作为自动删除理由。
- 曝光保留 p05/p50/p95 和暗区/亮区比例 $p_d=\#(Y<d)/P,p_b=\#(Y>h)/P$。真正黑场需要持续低亮、极低动态范围和低边缘。夜景若存在亮点结构或合理变化，保留低光标签。遮挡要求内容/边缘的突降、覆盖比例与持续性，低纹理本身只给不足证据。
- 相机变换的位移按图像对角线归一并除真实间隔得到每秒速率，旋转用度/秒独立记录。滚动中位数估计低频路径 $\hat v$，小窗内 $\mathrm{MAD}(v-\hat v)$ 体现高频抖动，稳态平移不自动加罚。运动估计的可靠性证据来自内点和覆盖，低纹理、高视差等无法解释运动时标记 `UNKNOWN`。
- 冻结检测结合重复签名、真实 PTS 持续增长、重复时长与上下文异常。静止场景中存在正常传感器噪声或细微变化时只标 `STATIC`。单纯相同签名降为 `FROZEN_CANDIDATE`，缺故障证据时可弃权。
- 将可比原值通过开发集预先冻结的分位数/方向变换为 $q_{k,w}\in[0,1]$，融合 $Q_w=\sum_{k\in V}w_k q_{k,w}/\sum_{k\in V}w_k$，权重和覆盖度另存。缺必需分量或覆盖度低于门限时 $Q_w=null$。该分数仅为技术可用性，不是概率或审美评分。

```text
for each timestamped frame:
    compute bounded luma and gradient statistics, sparse motion when sufficient texture
    aggregate time-weighted contributions to the independent windows; keep evidence of gaps
for each window and reason:
    apply reason-specific entry and exit thresholds for a minimum duration
    do not span shot cuts, unavailable windows or timestamp gaps when joining intervals
    retain peak/range/raw components and distinguish ambiguous from confirmed by evidence
construct valid_duration = covered_time − union(confirmed_invalid) and report unknown duration separately
emit QualityWindow, InvalidInterval and coverage summaries without changing source or edit plan
```

稀疏运动主项 $O(N(P+K^2+RK)+MW\log W)$，流式工作集 $O(P+K+W)$，窗口与区间结果按块输出。基线为 Laplacian、FFmpeg blackdetect/freezedetect 和未补偿差分。消融运动趋势、场景上下文、缺失门控和滞回，扫持续时间和亮度门槛。验收按异常类别、错误删除率及主观分歧分组统计。

## 4. 音频局部特征和指纹

输入为授权原件选定轨的连续 PCM 段和映射。PCM 优先 16 kHz 单声道，有反相风险保留通道方案和低能诊断；加窗无需跨 PTS 缺口。输出能量、过零、谱形/节律、有效区间、带局部源时间的峰值和指纹。$A$ 为样本数，窗口 $L$ 初值 1024，hop $H=256$ 样本，时窗数 $J=1+\lfloor(A-L)/H\rfloor$（不足一窗单独标记），$F=L/2+1$，$U$ 为保留峰值数，$G$ 为单锚配对数。

- RMS $e=\sqrt{\sum_n x_n^2/L}$，dBFS 为 $20\log_{10}(\max(e,\epsilon))$，过零率按相邻符号改变数除以 $L-1$。$S[j,k]=|\sum_n x[jH+n]h[n]e^{-2\pi\mathrm{i}kn/L}|^2$；谱质心为 $\sum_k f_k S/\sum_k S$，onset flux 验证可用于低置信节律，自相关仅在证据充分的窗口给节律候选。
- 对局部时频邻域用对数谱稳健白化，保留严格局部极大值以及有显著性的时频区。用时域能量、谱平坦度、占用频带与重复峰间距识别低信息量和周期背景。每秒密度、每频带峰数与近重复哈希比例均设上限。高频量化敏感性和拾音混响通过分层实验验证。
- 锚 $(f_a,s_a)$ 和目标 $(f_b,s_b)$ 的候选距离取 0.2–2 s，量化 $(q_f(f_a),q_f(f_b),q_t(s_b-s_a))$，加上版本后规范编码并截断摘要为 uint64，二级索引保留原量化元组或碰撞计数。锚时间从运行段和真实样本索引获得，音频全局偏移不在此处求解。

```text
if no track or no allowed audio, emit explicit unavailable reason and stop
for each contiguous PCM run:
    stream windows and calculate energy, ZCR, spectrum, flux and valid-audio evidence
    estimate robust band floors; mark silence, gap, low entropy or periodic noise
    keep stable local maxima subject to prominence and per-band quotas
    for each anchor choose up to G valid targets in a bounded future time region
    retain anchor time, quantized pair fields, versioned hash and reliability diagnostics
write bounded blocks and a local-time index, expose no raw PCM through metadata routes
```

FFT $O(JL\log L)$，固定极大邻域 $O(JF)$。若每锚最多审查 $B_a$ 个候选并维护大小 $G$ 的堆，配对 $O(UB_a\log (G+1))$，工作内存 $O(L+W_aF+U_a)$（$W_a$ 缓冲时窗，$U_a$ 为活跃峰）。星座配对来自 Wang。拟验证的增量是手机降噪变化、周期拒绝、密度预算及严格局部映射。消融白化、稀有度/周期惩罚和时间窗，扫 FFT/hop/配对数，比较固定原始能量、传统指纹和增强候选。输出 `NO_AUDIO` 时不产生指纹。

## 5. 传统视觉特征与相似性

输入为代表帧、显示空间映射和颜色/版本标识。输出 HSV 归一化直方图、粗检 pHash、ORB 点及二进制描述子、坐标与匹配证据接口。$P$ 为有效像素，$K$ 为上限关键点，$D_b$ 为每描述子比特数，$R$ 为几何试验次数，$T$ 为照片/帧库规模。

- 粗检用颜色交集 $s_H=\sum_b\min(h_{1b},h_{2b})$ 和 $s_p=1-\mathrm{Hamming}(b_1,b_2)/64$，pHash 候选以固定 DCT/中位阈值处理灰度低频。光流只用于同素材的局部追踪及运动证据。
- 局部用 ORB 的尺度/方向与二进制描述子，进行双向最近邻、最近/次近比值（两者并列或缺次近则弃权），以及 RANSAC 几何重投影。若平面假设或覆盖度不成立，仅保留原始匹配证据。用内点比、网格覆盖、重投影像素误差与曝光信号描述可靠性，不能由视觉匹配推导同一物理时刻。

```text
normalize display coordinates and resize; keep source-to-display transform
emit valid independent histogram and perceptual hash scores
when keypoints are sufficient, compute capped ORB and save positions/orientation
for candidate comparison, coarse-rank and verify top-k with mutual descriptor matching
estimate robust geometry only on sufficient diverse matches, rejecting low coverage/repeated texture
return scores, availability and reasons; optional dense semantic branch remains independent
```

固定尺寸 pHash，单帧 $O(P+K\log K+KD_b)$ 为选关键点与描述子的粗上界（固定 pyramid 层/采样点），空间 $O(P+KD_b)$。两帧暴力比较 $O(K^2 D_b + RK)$，库内粗检 $O(T(B+64))$ 且可分块，复核只对有限 top-k。至少比较 hist-only、pHash-only、ORB-only 及两层融合，按跨视角、低纹理、旋转/曝光和相似异事件验收 Recall@K、mAP 与拒绝。

## 6. 语义及 ASR

输入为关键帧或经用户授权的原音有效段、已审查本地模型以及已冻结预处理。输出模型版本锁定的图像嵌入、语义证据、分段中文转写及局部时戳。$T$ 为帧数，$S$ 为音频窗数，$d$ 为向量维数，$C_v,C_a$ 分别是视觉/ASR 单窗模型成本，$W_m$ 为权重驻留，$A_v,A_a$ 为 batch=1 激活峰值。视觉 $u=f_\theta(I)/\|f_\theta(I)\|_2$；零范数或非有限返回不可用。同模型/预处理下 $\cos(u,v)=u^Tv$，原始相似度范围 ([-1,1])。提示词匹配可用少量受控中文标签，场景文本可为可解释标签集合，模型训练语言和标签使用许可单独验证。主体采用授权标签或作用域内匿名聚类 ID。

ASR 使用可替换 CPU 适配器。每个连续运行段按源时基裁剪，段内 token 时戳加窗起点再按映射归一。重叠窗仅在可验证文本/时戳一致时按确定性规则去重，失配保留状态。检测静音/VAD 与模型无语音信号的组合可拒绝片段，音频断点不得通过拼接制造连续句或时戳。中文 CER 与位置误差在双标小集上评估，拒绝噪声幻觉。原始转写对象独立存储、默认不出作用域。

```text
require modal consent, checked license/weight digest, supported runtime and memory cap
if unavailable, return stable reason and preserve traditional features
for bounded frame batches, infer then validate dimensions and finite unit vector
write versioned embeddings and optional approved scene labels with valid time references
for each contiguous, authorized speech-audio segment:
    run local ASR with a timeout; map timestamped segments to source-local time
    validate range and deduplicate overlap only under the same attribution/clock
    abstain on no-speech conflict, preserve model/version and output content separately
publish each successful branch independently, exposing unavailable branches with their reasons
```

计算 $O(T(C_v+d)+S C_a)$，空间 $O(W_m+\max(A_v,A_a)+bd+A_{audio})$，$b$ 是 batch，$A_{audio}$ 是有界输入分段缓冲。模型向量与文本检索按模型版本分区。实现候选为传统基线＋轻量 CPU 模型可选项、Whisper tiny 多语言本地试点；对照无模型/模板标签或基准转写，分别消融语义层、VAD、量化与采样窗口。视觉 CER 等指标不混用，ASR 主测 CER、边界误差、静音误产；检索主测 Recall@K、mAP 和相似异事件误报。
