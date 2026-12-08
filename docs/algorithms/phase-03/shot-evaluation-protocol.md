# CoShot 镜头边界评测协议

协议版本：`shot-eval-v1.0.0`

冻结日期：2026-12-03（Asia/Shanghai）

冻结发生在正式检测算法和预测结果产生之前。若修改主容差、区间语义、匹配优先级或统计分母，必须创建新协议版本，不能静默覆盖本版本结果。

## 1. 评测单位

- 真值、预测和误差均使用原始显示 PTS；
- 时间先转换为微秒，区间保持左闭右开；
- 评测按素材、来源组、样本类别和难度类型分层；
- 硬切、渐变和困难负样本分别统计，不合并为一个好看的总分；
- 合成和真实结果分开报告；
- 真实数据的组级指标和 micro 指标同时报告。

## 2. 硬切

### 匹配

主容差为 ±100 ms，同时报告 ±50 ms 和 ±250 ms 敏感性。每个真值和预测最多匹配一次，优先级为：

1. 最大化匹配数量；
2. 匹配数相同时最小化匹配对的总绝对误差；
3. 仍相同时使用稳定 ID 字典序。

不得把同预测匹配多个真值，也不得让相邻错误互相抵消。

### 指标

\[
P=\frac{TP}{TP+FP},\quad R=\frac{TP}{TP+FN},\quad F_1=\frac{2PR}{P+R}
\]

- `Boundary Precision = P`；
- `Boundary Recall = R`；
- `F1`；
- `Mean Boundary Error`；
- `Median Boundary Error`；
- `P95 Boundary Error`。

无真值正例时 `P/R/F1` 为 `NOT_APPLICABLE`，不能填 100%。无预测时仍报告假阴性数。

## 3. 渐变

渐变使用区间匹配。主 IoU 阈值为 0.5，同时报告 0.25 和 0.75 敏感性。

\[
IoU(A,B)=\frac{|A\cap B|}{|A\cup B|}
\]

一对一匹配先最大化匹配数量，再最大化总 IoU。区间指标：

- Interval Precision；
- Interval Recall；
- Interval F1；
- Mean Interval IoU；
- 渐变类型分类准确率。

FADE_IN、FADE_OUT、DISSOLVE、WIPE 和 OTHER_GRADUAL 分别报告，另报全渐变汇总。端点误差单独记录，不能用硬切预测覆盖渐变结果。

## 4. 困难负样本

负样本窗口至少包括：

- 闪光；
- 快速运动/甩镜；
- 摄像机抖动；
- 前景遮挡；
- 连续曝光变化；
- 连续无切长镜头。

主指标为每有效分钟假阳性数：

\[
FPPM=\frac{\text{窗口内接受的假切点总数}}
{\text{困难负样本有效分钟数}}
\]

另报闪光、运动、抖动、连续镜头分类误报率。分母只使用完整观测的有效时间，不用全视频时长掩盖缺口。

## 5. 性能和资源

每个 profile 记录：

- Processing Time；
- Processing FPS；
- Real-time Factor；
- CPU 使用率；
- Peak Working Set；
- 长视频 CPU 秒、峰值内存、输入/输出 I/O 和存储占用。

冷启动和热缓存至少各三次，报告 median 和 P95。进程树 CPU 与内存必须有采样间隔、PID 生命周期和硬件/操作系统记录。未测指标写 `NOT_RUN`，不得写 0。

## 6. 统计和不确定性

- 以 `source_group` 为完整重抽样单位；
- bootstrap 1000 次；
- 固定种子 `20261203`；
- 报告 95% 区间和样本数；
- micro 汇总与按来源组 macro 汇总同时公布；
- 极小类样本只给逐例结果和“样本不足”，不伪造稳定概率。

## 7. 基线和调参边界

Phase 03.1.1 只能使用训练集选择参数，在验证集检查泛化和消融；盲测集只用于冻结版本的一次性评估。

本阶段未实现正式检测器、固定阈值检测器、PySceneDetect 基线、运动补偿、闪光抑制或渐变识别。评测配置先冻结，待后续授权实现。

## 8. 报告最低内容

每次实验必须输出：

```text
code_revision, algorithm_version, config_hash, dataset_version,
split_version, random_seed, hardware, ffmpeg_version,
cold_warm_mode, input_asset_ids, failed_inputs, runtime, peak_memory,
hard_cut_metrics, gradual_metrics, negative_metrics,
performance_metrics, per_source_group_results, bootstrap_intervals,
failure_examples, limitations
```

机器可读配置见 `evaluation/configs/evaluation_config.yaml`。没有原始结果、样本数和失败清单的汇总值不得进入验收报告。

## 9. 解释和失败分析

至少保留：

- 漏检和误报的源 PTS；
- 前后帧与相关接触表区域；
- 运动、闪光、遮挡、曝光等混淆类别；
- 代理/原件时间映射状态；
- 资源超限或降级原因；
- 对阈值、窗口、采样率和可用模态的敏感性。

解释数量不影响主指标，不能用大量“原因说明”替代准确率、召回率或完整资源测试。
