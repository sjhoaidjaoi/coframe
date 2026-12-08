# Phase 03.1.1.3 B2 验收报告

2026-12-04（Asia/Shanghai）。负责人已确认 Phase 03.1.1.1、Phase 03.1.1.2 为 `PASS` 并授权 B2。当前阶段为 `PASS_CANDIDATE`，等待负责人验收。

## 交付

- [B2 算法](../../algorithms/src/shot_baselines/b2_hsv_histogram.py)沿用精确帧输入契约，计算 HSV 三维联合直方图、L1 归一化与 Bhattacharyya 距离。
- [训练网格](../../evaluation/configs/b2_hsv_histogram_search.yaml)含 9 个正式 HSV 候选及 3 个 H-S 二维消融。正式入选配置在 train 选择后写入[独立冻结文件](../../evaluation/configs/b2_hsv_histogram.yaml)。
- [检测入口](../../evaluation/src/coframe_evaluation/shot_baselines/b2_runner.py)负责顺序解码和按素材原子发布，[评分入口](../../evaluation/src/coframe_evaluation/shot_baselines/b2_evaluation.py)复用已验收的硬切匹配和指标实现。检测进程不读标注。
- [实验入口](../../scripts/run_b2_experiment.py)、[对照和失败诊断](../../scripts/analyze_b2_cases.py)、[性能测量](../../scripts/measure_b2.py)、[自动化矩阵](../../tests/test_b2_hsv_histogram.py)和[B2 技术报告](../algorithms/phase-03/phase-03-1-1-b2-report.md)可复跑。

## 实验与回归

正式配置为 HSV `12×6×6`、阈值 `0.50`。train 的 14 段合成视频（2,565 帧）在 100 ms 得到 6 TP、15 FP、1 FN，F1 为 0.429。50 和 250 ms 结果相同。入选网格、冻结 train 和重复运行的检测 JSONL 字节摘要一致。

validation 的 6 段视频（1,110 帧）没有硬切正例。B2 预测 5 个边界，均为曝光坡道上的误报。Precision、Recall、F1 和时间误差不可定义，验证覆盖为 `PARTIAL`。同一协议下，已验收 B1 train 的 F1 为 0.545，validation 为零预测。对照结果、逐素材预测、训练查分、失败案例、三种尺寸及 18 次 CPU 实测见验收包。

| 检查 | 实际执行结果 |
| --- | --- |
| B2 定向 pytest | 29 通过，退出 0 |
| 普通 Python 回归 | 294 通过，退出 0 |
| 隔离 MySQL 8.0 回归 | 27 通过，退出 0，临时实例已关闭 |
| Ruff、格式检查、Mypy | 全部退出 0。格式检查覆盖 238 文件，Mypy 覆盖 92 个源文件 |
| 文档、pip check、Git diff --check | 实际命令及退出码随包归档 |
| 盲测和 validation 网格门禁 | 两个入口拒绝盲测，检测入口拒绝在 validation 上运行搜索候选 |

定向测试实测 HSV 范围、L1、手算距离、不同亮度、空间换位、非法样本、VFR、B 帧、非零及大整数 PTS、重复性、JSONL 与解码迟发错误的回滚。

## 历史保护与限制

验收时比较起始工作区文件与已有 B1 实验制品的 SHA-256。Phase 02 代码、B1、Phase 03.1.1.1 精确帧输入契约、冻结评测协议与标注配置沿用原值。用原摘要核对 20 个开发素材及冻结索引。未访问盲测媒体或标注。本阶段没有提交或推送。

验证覆盖缺少硬切正例。真实素材上的硬切泛化与渐变识别未验证，负责人手动验收待进行。B3、B4、CoShot 保持 `NOT_STARTED`。
