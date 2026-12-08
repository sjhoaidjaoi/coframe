# B4 Multi-Baseline Evidence Fusion

日期：2026-12-04（Asia/Shanghai）。本阶段实现 B4 多基线证据融合、扩充独立验证数据并完成工程审计。B1、B2、B3 的算法代码和冻结参数未修改。B4 配置只在冻结 train 上选择，原始 validation、真实扩充 validation 和 synthetic validation 只用于冻结后评分。

## 设计目标

B4 不直接重复计算像素分数，而是消费 B1、B2、B3 已发布的最终 `HARD_CUT` 候选。它解决四个问题：

1. 将同一硬切在不同算法中产生的时间接近候选分组；
2. 限制组内最大时间跨度，避免传递式聚类吞并邻近切点；
3. 同一算法在组内最多贡献一票，并按明确规则去除重复候选；
4. 从真实存在的候选帧中选择代表帧，并保存完整可解释证据。

该结构适合产品中的异步分析：三个基线可各自运行并缓存；B4 只做确定性、可重放的候选融合。

## 数学模型

设素材 $s$ 的基线算法集合为 $A=\{B1,B2,B3\}$，候选为

\[
c_{a,i}=(a, s, f_{a,i}, p_{a,i}, b_{a,i}, score_{a,i}),
\]

其中 `frame_index`、整数 PTS、有理时间基和源微秒均为真实源帧身份。候选按精确源时间排序。对容差 $\tau\in\{0,50,100,150\}$ ms，以尚未消费的最早候选为锚点 $t_0$，只接受：

\[
|t(c)-t_0|\le\tau.
\]

因此组内最大跨度不超过 $\tau$，不存在 $a\sim b\land b\sim c\Rightarrow a\sim c$ 的传递扩张。每组按算法去重：

\[
S_g(a)=\arg\max_{c\in g,\,algorithm(c)=a}(score(c), -frame\_index(c)).
\]

投票数为

\[
v_g=|\{a\in A:S_g(a)\text{ exists}\}|,
\]

当 $v_g\ge\theta$ 时输出。预登记搜索范围为：

\[
\theta\in\{1,2,3\},\quad
\tau\in\{0,50,100,150\}\text{ ms}.
\]

代表帧策略为：

- `median_closest`：最接近候选时间中位数的真实候选帧，按分数和稳定 ID 消歧；
- `minimum_total_distance`：到组内其他候选总绝对时间距离最小的真实候选帧；
- `fixed_priority`：按 B3、B1、B2 的固定优先级选择真实候选帧。

输出分数只是组内基线分数的算术平均，不是概率，也不命名为 `confidence`。

## 数据结构

输入与输出沿用 `coframe.shot-detection/v1`。每个输出保留：

- 素材 ID、源 SHA-256、实际视频流索引；
- 代表帧 `frame_index`、原始整数 PTS、有理时基与源微秒；
- B1/B2/B3 投票算法及各自原始候选帧、时间和未校准分数；
- 投票数、阈值、对齐容差和组内精确时间跨度；
- 代表策略、被排除的重复算法候选及排除原因；
- 三个输入算法版本、各自配置 SHA-256 和 B4 配置 SHA-256。

候选时间比较使用 `Fraction(pts * time_base_num, time_base_den)`，不先转浮点秒。输出代表帧只能是输入中已存在的真实帧身份。

## 伪代码

```text
for each source asset:
    validate all candidates are HARD_CUT and share exact source identity
    sort candidates by exact source time, frame index, stable detection ID
    for each anchor-bounded window:
        select highest-scoring candidate for each B1/B2/B3
        record lower-scoring same-algorithm candidates as excluded
        if distinct algorithm votes < threshold:
            discard window
        else:
            choose representative from actual remaining candidates
            optionally suppress a non-B3 temporal doublet
            emit Detection with full evidence
```

## 复杂度

设某素材候选数为 $N$，每个算法候选均有序。当前实现排序为 $O(N\log N)$，线性扫描与组内处理为 $O(N)$；每个组最多保留三个算法候选，因此空间为 $O(N)$ 输出或 $O(1)$ 流式状态。实际 B4 不做视频解码，性能远低于任何像素基线。

## 参数选择

搜索配置在查看 B4 validation 结果前登记于 `evaluation/configs/b4_evidence_fusion_search.yaml`。train 网格共 72 个组合：3 个投票阈值 × 4 个时间容差 × 3 个代表策略 × 2 个双峰抑制开关。选择规则：

1. 100 ms 微平均 F1 最大；
2. 困难负窗 FPPM 最低；
3. 投票阈值较低者；
4. 对齐容差较小者；
5. 稳定 candidate ID 字典序。

train 选择结果为 `v3-t000-fixed_priority-d0`，即：

```text
vote_threshold=3
alignment_tolerance=0 ms
representative_strategy=fixed_priority
doublet_suppression=OFF
```

冻结配置 SHA-256：`d19217566ec6ffe4d35922801787f10dc1304389bff616e9d8ec7c9177e0419d`。

0 ms 与 50/100/150 ms 在 train 上得到相同的 6 TP、5 FP、1 FN；按预登记规则选择更小容差。三个代表策略和双峰开关在该 train 集上同样没有改变主指标，因此优先选择无额外交互的固定优先级与关闭双峰抑制。

## 消融

| 变量 | 最佳 F1 | FP | FPPM | 结论 |
| --- | ---: | ---: | ---: | --- |
| 1/3 投票 | 0.480 | 12 | 10.97 | 单算法票放大了误报 |
| 2/3 投票 | 0.632 | 6 | 8.78 | 比单票更稳 |
| **3/3 投票** | **0.667** | **5** | **8.78** | train 最优 |
| 0/50/100/150 ms | 0.667 | 5 | 8.78 | train 不区分，按规则取 0 ms |
| median / minimum-distance / priority | 0.667 | 5 | 8.78 | train 无差异，取稳定固定优先级 |
| 双峰抑制关/开 | 0.667 | 5 | 8.78 | train 无收益，关闭 |

机器可读结果在验收包的 `ablation-results.json`。

## 对比实验

100 ms 主容差。原始 validation 无硬切正例，因此 P/R/F1 为 `NOT_APPLICABLE`。

| 数据集 | 方法 | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 原始 train | B1 | 6 | 9 | 1 | 0.400 | 0.857 | 0.545 |
| 原始 train | B2 | 6 | 15 | 1 | 0.286 | 0.857 | 0.429 |
| 原始 train | B3 | 6 | 8 | 1 | 0.429 | 0.857 | 0.571 |
| 原始 train | **B4** | **6** | **5** | **1** | **0.545** | **0.857** | **0.667** |
| 真实扩充 | B1 | 30 | 97 | 0 | 0.236 | 1.000 | 0.382 |
| 真实扩充 | B2 | 25 | 46 | 5 | 0.352 | 0.833 | 0.495 |
| 真实扩充 | B3 | 27 | 58 | 3 | 0.318 | 0.900 | 0.470 |
| 真实扩充 | **B4** | **22** | **35** | **8** | **0.386** | **0.733** | **0.506** |
| 合成验证 | B1 | 6 | 17 | 3 | 0.261 | 0.667 | 0.375 |
| 合成验证 | B2 | 5 | 2 | 4 | **0.714** | **0.556** | **0.625** |
| 合成验证 | B3 | 5 | 5 | 4 | 0.500 | 0.556 | 0.526 |
| 合成验证 | B4 | 4 | **1** | 5 | **0.800** | 0.444 | 0.571 |

在真实扩充集上，B4 相对 B1/B2/B3 分别减少 62/11/23 个 FP，但比 B3 增加 5 个 FN。在合成集上 B4 精度最高，却不是 F1 最优；不能宣称 B4 全面优于所有基线。

## 性能

在保存候选上执行 21 次融合：

| 验证集 | 输入候选 | 输出候选 | 融合中位 | P95 | Python 峰值中位 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 真实扩充 | 1,141 | 127 | 54.056 ms | 56.267 ms | 389.3 KiB |
| 合成 | 53 | 8 | 2.817 ms | 2.845 ms | 27.1 KiB |

B1/B2/B3 分别解码检测的真实扩充总耗时为 353.139 s；B4 融合约占完整路径的 0.015%。该计时只覆盖融合，不含三个基线的视频解码与检测，也不是进程工作集上界。

## 失败案例

- 真实夜市素材：B4 为 4 TP、27 FP、4 FN。快速连续剪辑、手持运动与食品特写形成大量候选冲突；3/3 高门槛减少误报但确认召回下降。
- APSAN 校园：8 TP、5 FP、3 FN。相邻采访/活动切换存在漏检。
- UMGC 毕业典礼：10 TP、3 FP、1 FN。多种景别切换总体较好，但仍有相邻边界冲突。
- 合成低对比度硬切：0 TP、3 FN。三个冻结基线都缺少足够证据，投票无法创造不存在的信息。
- 合成擦除负例：1 FP。密集中间帧可能形成三算法局部一致，但不应被解释为擦除已被正确识别。
- 真实 `golf`、`beach`、`traffic` 的 30 个无切窗口中为 0 FP；这覆盖快速/连续运动，但不等于真实闪光、遮挡和曝光泛化通过。

## 数据与标注边界

真实扩充集实际获取 10 个独立公开来源，新增 30 个 HARD_CUT 正例和 30 个困难负窗，覆盖毕业典礼、校园活动、夜市/市场、运动和城市街景。硬切标签来自每秒接触表粗筛和相邻原始帧审阅，状态为 `AI_ASSISTED_PROVISIONAL`，不是独立人工双标；因此 `GROUND_TRUTH_VALIDATION=PARTIAL`。

合成集包含 8 段派生视频，其中三个多镜头拼接素材共 9 个已知硬切，以及淡入、溶解、擦除、闪光和遮挡构造负例。合成结果与真实结果分开报告。

部分 WebM/AV1 素材缺少色彩矩阵或原色标签。冻结 Phase 03.1.1.1 输入契约未被修改；独立验证适配层读取实际解码器的首帧色彩解释，并记录 `BT601_LIMITED_FALLBACK_ASSUMED` 的兼容假设。精确 PTS、时基和帧身份仍与原始源一致。

## 局限与后续

- 当前真实硬切正例集中在三个有完整标签的素材；其余 7 个来源用于来源多样性和后续标注扩展，未标注区段不计作负样本。
- 标签仍待负责人或独立人工复核，不能宣称自然场景 Ground Truth 已正式通过。
- 冻结 `3/3 + 0 ms` 偏保守，真实扩充上新增漏检；若研究允许使用真实训练扩展集，应在新阶段重新设计 train，而不是用当前 validation 调参。
- 未实现渐变识别、时序上下文的闪光分类和运动补偿；现有融合只在硬切候选层面工作。
- 未访问 blind_test，未开发 CoShot，未扩展到后续阶段。

后续改进应优先增加独立人工确认、按来源组扩充真实训练数据、研究运动补偿和单帧闪光证据，并在新 schema/配置版本下比较“保守三票”和“二票加上下文否决”，而不是修改本次冻结结果。
