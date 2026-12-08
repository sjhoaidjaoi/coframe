# Phase 03.1.1.0 镜头边界检测基线研发设计

设计日期 2026-12-04（Asia/Shanghai）。负责人正式授权启动 Phase 03.1.1，并指定先完成 `.0` 的数据核查与设计。Phase 03.1.0 保持 `PARTIAL`。本设计等待负责人验收，算法、调参和实验目前为 `NOT_RUN`。

## 历史约束与复用

| 历史阶段 | 本阶段采用的结果 |
| --- | --- |
| Phase 00/V1.1 | 采用可追踪的研发和验收门禁，按既有范围保留自主算法边界。[Phase 00 设计验收](../../acceptance/phase-00-revision-01-report.md) |
| Phase 01 | Python 3.12、FastAPI、MySQL 8.x 和独立 Worker 沿用。基线离线运行，正式数据库及迁移不变。[Phase 01 负责人验收](../../acceptance/phase-01-report.md#24-项目负责人正式阶段验收) |
| Phase 02 | 复用授权后的媒体读取、只读原件、FFmpeg 锁、源时间模型。媒体核心仍以 `165377f` 的验收归档为基础。[Phase 02 正式验收](../../acceptance/phase-02-final-report.md) |
| Phase 03.0 | 复用 PTS、显示顺序、映射来源、可用性和未校准分数的设计。Phase 03.0 已验收并归档为 `4d28cb4`。[Phase 03.0 正式验收](../../acceptance/phase-03-0-report.md) · [特征契约草案](feature-contracts.md) |
| Phase 03.1.0 | 复用冻结的 `shot-annotation/v1.1`、`coframe.frame-index/v1`、`shot-eval-v1.0.0` 和来源组划分。R1–R7 的工程证据保留，人工标注覆盖仍有缺口。[阶段报告](../../acceptance/phase-03-1-0-report.md) · [R1–R3](../../acceptance/phase-03-1-0-r1-vfr-frame-accuracy-report.md) · [R4–R7](../../acceptance/phase-03-1-0-r4-r7-report.md) |

## 冻结数据审计

- 锁定 FFmpeg/FFprobe 9.1 对 **25/25** 合成视频重新探测并完整解码。媒体 SHA-256、文件大小、逐帧 PTS、时基、帧索引与生成清单一致。共 19,390,968 字节、4,635 张显示帧。34 条 `SYNTHETIC_REFERENCE / COMPLETE` 记录全部与生成器事件及冻结 v1.1 帧身份匹配。
- 正式清单 52 段、47 个 `source_group`，全量划分为 `train` 30、`validation` 11、`blind_test` 11。复算未发现来源组、相同 SHA-256 或已知派生父子跨集合。合成数据共享生成程序，指标只反映有限的受控场景。
- 合成视频按冻结划分为 **14 / 6 / 5** 段。开发参考含 26 条，盲测参考含 8 条，盲测部分仅作机器完整性核查，未公开逐素材标签或端点。本轮未运行检测或盲测评分。
- 原始试点 PASS1 有 4 条，PASS2 有 3 条，均可通过工作包范围与技术验证。裁决停办的三条记录已登记在[评测排除清单](../../../evaluation/configs/phase-03-1-1-pilot-exclusions.json)。清单按轮次、素材和原始 `annotation_id` 生效，未知区间不构造掩码、不计正例或负样本时间。Artemis 和火星车已排除的旧硬切按原负责人裁决处理。
- 冻结真实标注中找到 0 条 `COMPLETE`，在试点的正式输出位置未找到已发布的参考标签。历史 PASS1 飞机纠正副本使用 `manual-1796294304942`，确有正式服务端验证证据，记录仍为 `IN_PROGRESS`，且不同于正式试点导出的记录 ID。保留为局部人工证据。当前设计将真实试点定量指标标为 `NOT_APPLICABLE`，待同一记录的正式审核输出及可计分覆盖均可追溯时再纳入。三段真实素材也可在后续按许可作定性案例，标明标签状态。

| 受控类别 | 全集合事件 | train 事件 | validation 事件 |
| --- | ---: | ---: | ---: |
| HARD_CUT | 12 | 7 | 0 |
| FADE_IN | 2 | 1 | 0 |
| FADE_OUT | 2 | 1 | 0 |
| DISSOLVE | 5 | 2 | 2 |
| WIPE / OTHER_GRADUAL | 2 / 1 | 1 / 1 | 1 / 0 |
| OCCLUSION_NEGATIVE / FLASH_NEGATIVE | 1 / 2 | 1 / 2 | 0 / 0 |
| MOTION_NEGATIVE / EXPOSURE_NEGATIVE / CONTINUOUS | 4 / 2 / 1 | 2 / 1 / 1 | 2 / 1 / 0 |

验证集对无正例类别仍可报告有效覆盖中的预测数和误报数，P/R/F1 按冻结规则写 `NOT_APPLICABLE`。不补入盲测样本，不重划数据。遮挡和闪光两类在验证集也无相应困难窗口。受控样本很小，分类型结果需附样本数与失败案例。

## 模块及运行边界

| 边界 | 计划实现 |
| --- | --- |
| `algorithms/src/shot_baselines` | 四个检测器、类型和共享分数。纯 Python 接口接受逐帧 `FrameSample` 迭代器与已解析参数，返回按源时间排序的候选与诊断。依赖 NumPy 和 OpenCV，外部基线经单独适配器加载。无 FastAPI、SQLAlchemy、数据库或文件路径依赖。 |
| `evaluation/src/coframe_evaluation/shot_baselines` | 读取批准范围、复用 Phase 03.1.0 的清单模型与工具链，逐帧解码，运行 CLI、配置与批处理，独立执行匹配和评分。SciPy 用于匹配基数校验和统计实现。算法进程只接触媒体帧和已锁参数，评分进程单独接触相应标签。 |
| 配置及产物 | 在 `evaluation/configs/` 新增版本化的检测器参数配置，继续读取原冻结容差，不在其上原地改写。实验写入独立本机目录，原件、索引和 Ground Truth 只读。已有 MySQL 保留正式业务数据职责，离线结果文件是实验制品。 |

每帧输入包含 `asset_id`、所选视频流索引、`frame_index`、原始整数 `pts`、有理时间基、显示画面和预处理版本。候选字段包含 schema、算法/配置版本、稳定 ID、素材及来源哈希、流索引、类别、`score`、证据和时间来源。硬切记录新镜头的第一张显示帧。渐变记录 `[start_pts,end_pts)`，附起点和所选结束帧身份、右开端点依据及微秒。绝对微秒使用项目的有理数换算与半值远离零规则，比较只在同一素材、同一源时间域内。JSONL 对外时间用规范十进制字符串编码以保留 int64 精度。`score` 仅为解释用分数。

原件首先校验许可、scope 与完整 SHA-256。正式编排用锁定 FFmpeg 顺序解码同一视频流，采用显示旋转/SAR 与色彩归一规则，再等比缩放至候选预算 `long_edge=256`，不放大、无 padding。BGR8 输出与所选尺寸固定，并配对同次解码的帧计数、PTS 侧带和冻结索引。每帧按有理时基精确比较，完整核对序号、末帧与进程退出状态。VFR 显示身份不使用平均 FPS。解码失败、缺失/重复/倒退 PTS、无支持的 HDR 像素转换或复杂显示矩阵须报告原因。尾端仅使用冻结索引支持的有效结束依据。基线流式处理两到三张像素帧和紧凑标量状态，批处理时设置有限并发与线程数。`showinfo` 侧带需并发、有界读取，避免长视频输出堵塞。[FFmpeg showinfo](https://ffmpeg.org/ffmpeg-filters.html#showinfo)

批工具按同版 manifest、split 和排除清单运行，区分成功且无候选与校验失败、跳过或不可用。输出 `detections.jsonl`、`asset-results.jsonl`、`run-manifest.json`、`metrics.json` 及分层失败记录。每素材完成后校验并原子发布，失败单列。复现依据包括代码修订及未提交文件摘要、锁文件、FFmpeg 二进制摘要、配置/划分/标签/排除清单哈希、种子、硬件、线程和解码配置。重复运行在相同环境下应产生同序的候选 ID、源时间和类别。运行时间独立记录。

## 四项候选基线

### 1. 固定灰度帧差

问题是发现相邻显示帧之间的大面积灰度突变。用 OpenCV 从 BGR 转灰度，`absdiff` 计算无溢出的绝对差。对有效像素集合 $M$ 计算 $D_i(x)=|G_i(x)-G_{i-1}(x)|$ 和 $r_i=\sum_{x\in M}[D_i(x)\ge\delta]/|M|$。当 $r_i\ge\tau_r$ 时在当前显示帧产生 `HARD_CUT` 候选。第一帧没有前驱，空有效像素为输入无效。诊断保存变化像素数、比例与阈值。闪光、运动或相近灰度切换是预期失败类型。

### 2. HSV 颜色直方图

问题是发现全局颜色分布突变。对每帧使用同一 OpenCV 8 位 HSV 范围构造 H/S/V 联合直方图，建议初始分箱 `18×8×8`，在有效像素内 L1 归一得到 $p_i(k)$。分数 $h_i=\sqrt{\max(0,1-\sum_k\sqrt{p_i(k)p_{i-1}(k)})}$，当 $h_i\ge\tau_h$ 输出当前帧的 `HARD_CUT` 候选。全局分布相似但空间布局变化、色调跨分箱边界、低饱和场景是预期弱点。[OpenCV 直方图 API 与距离定义](https://docs.opencv.org/4.x/d6/dc7/group__imgproc__hist.html)

### 3. PySceneDetect 外部对照

候选锁定 `scenedetect==0.7.3` 的 `ContentDetector` Python API，使用与其他基线同源的预处理帧，保留上游实现的过滤与输出。初始配置显式指定 `threshold=27.0`、`min_scene_len=0.6s`、HSV/边缘权重 `(1,1,1,0)`、`luma_only=false`、`kernel_size=null`、`MERGE`。记录实际安装版本、适配器版本、配置及原始 `content_val` 和切点。权重分数为各通道平均绝对像素差按绝对权重和归一，上游闪光过滤负责最终候选。禁止在适配器再执行另一套同名阈值逻辑。[官方 API](https://www.scenedetect.com/docs/latest/api/detectors.html#contentdetector) · [v0.7.3 源码](https://github.com/Breakthrough/PySceneDetect/blob/v0.7.3/scenedetect/detectors/content_detector.py)

通过 PTS-backed timecode 传入与首帧相减后的精确 PTS、有理时基。上游迟发切点也按返回的精确 `(pts,time_base)` 反查源索引，校验一一对应并回填源 PTS。禁止使用 VFR `frame_num` 或平均 FPS 恢复显示帧。用 CFR 与 VFR 小样校验适配器、过滤后的切点及末尾收尾。不能建立精确映射时，将该素材的外部基线标为不可用，保留失败原因。[PySceneDetect 时间码约束](https://www.scenedetect.com/docs/latest/api/common.html)

### 4. 可解释综合对照

在同一源帧身份上合并前三种方法的最终候选。三个方法均有有效观测时，令 $v_i=a_i+b_i+c_i$，其中每项为是否投票的 0/1，基础规则为 $v_i\ge2$。分数、投票来源和被否决原因分别保留。候选双侧都超阈值且 $F_{i+1}$ 在灰度比例和 HSV 距离上均接近 $F_{i-1}$ 时，可按固定的返回阈值否决帧 $i$ 与 $i+1$ 的双峰闪光候选。三帧时间跨度用真实 PTS 限制。分别报告纯投票与启用闪光规则的消融。任一基线不可用时记录覆盖缺口，禁止临时降低票数门槛。真实短镜头可能被误抑制，必须回看片段。

为避免把渐变指标建立在硬切单点上，综合基线拟加入独立的固定规则区间分支。候选方法为连续受控变化跨度，记录 $L_i=\operatorname{mean}(G_i)/255$、$g_i=(L_i-L_{i-1})/\Delta t_i$ 和 HSV 距离。判定全部使用固定的时长及分数阈值：亮度单向、累计变化达标且临近一侧足够暗时区分 `FADE_IN` 与 `FADE_OUT`；变化持续、首尾直方图距离达标且不满足淡入淡出证据时才允许 `DISSOLVE` 候选。起点为首个支持变化的显示帧，结束端由最后一个受影响显示帧的覆盖上界给出。证据冲突给出未分类诊断。摄像机运动和连续曝光可能模仿这组规则，需用负窗口检查。`WIPE` 和 `OTHER_GRADUAL` 参考行保留，报告类别支持状态。渐变分支的持续性、单调比例和阈值须在训练上验证。整套方法是工程对照基线，用于之后的 CoShot 对比。

## 计分与实验计划

- 硬切按素材独立一对一匹配，$|\Delta t|\le100$ ms 为主评测，50/250 ms 为协议敏感性。先最大化匹配数，再最小化总绝对误差，最后用稳定 ID 字典序消歧。记录 TP/FP/FN、$P=TP/(TP+FP)$、$R=TP/(TP+FN)$、$F_1=2TP/(2TP+FP+FN)$ 及匹配误差均值、中位数和 P95。有正例但无预测时召回与 F1 为 0，Precision 没有定义。零匹配时误差为 `NOT_APPLICABLE`。SciPy 可计算二分图最大匹配基数，次级目标用精确整数/有理数代价和稳定消歧，测试覆盖贪心反例。
- 渐变使用半开区间 $IoU=|A\cap B|/|A\cup B|$，主阈值 0.5，敏感性 0.25/0.75。优先匹配数，再最大化总 IoU。全渐变匹配独立于类别，以其匹配对报告类型准确率及起止误差。分型指标固定使用同类别子集各自匹配，错类结果由分类混淆表追溯。B1–B3 的渐变检测能力标为 `UNSUPPORTED`，保留数据类别及样本数，禁止用硬切点替代区间。
- 困难负样本按类别列出有效窗口数、覆盖分钟、窗口误报率与 FPPM。只有落入已完整标注的有效半开窗口的假硬切计入 FPPM。汇总按相同素材的区间并集算时长并对同一预测去重。运动和抖动子类沿用来源元数据现有标记。未标注区域和三个排除项均不参加分母。
- 阈值敏感性与计分容差敏感性分开。预注册训练搜索网格，例如 B1 的 `pixel_delta=[12,24,36]`、`changed_ratio=[0.15,0.30,0.45]`，B2 的 `distance=[0.20,0.35,0.50]`，B3 的 `threshold=[18,27,36]`，B4 的投票数 `2/3` 与闪光规则开关。B4 区间参数在实现测试前登记有限网格。训练主 F1 优先，等分时低 FPPM、再按配置 ID 顺序确定，选择前冻结此规则。验证只检查固定候选与预先声明的消融，不用其结果回调参数。只有锁定 code/config/split 哈希且负责人允许后启动一次性盲测。按样本类、来源组分别报告，按冻结协议以 `source_group` 为单位 bootstrap 1000 次、种子 `20261203`，报告 micro/macro 和小样本限制。
- 冷/热各至少 3 次，记录计时边界、进程树范围、采样间隔、CPU 和峰值内存。报告耗时、帧/秒和 RTF（处理秒数/有效视频秒数），保留长视频独立资源测试。算法核耗时和完整流水线耗时分列，区分原件哈希与解码开销。TSV/JSONL 保留失败素材、分类混淆、实测帧 PTS、前后关键画面线索与来源。

当前虚拟环境未安装 OpenCV、NumPy、SciPy 或 PySceneDetect。后续验收候选需为 Python 3.12/Windows 单独锁定离线实验依赖，核对 wheels、许可证、转分发通告及线程选项。本阶段只核查工具链和上游资料，未安装依赖。保留 FFmpeg 项目锁和现有 MySQL 架构。[PySceneDetect 许可证](https://github.com/Breakthrough/PySceneDetect/blob/v0.7.3/LICENSE) · [OpenCV 许可证](https://github.com/opencv/opencv/blob/4.x/LICENSE) · [NumPy 许可证](https://numpy.org/doc/stable/license.html) · [SciPy 许可证](https://github.com/scipy/scipy/blob/main/LICENSE.txt)

[冻结评测协议](shot-evaluation-protocol.md) · [标注规范](shot-annotation-guidelines.md) · [任务清单与设计验收](shot-baseline-checklist.md)

