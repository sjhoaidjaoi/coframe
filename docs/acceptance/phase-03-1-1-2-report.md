# Phase 03.1.1.2 B1 验收报告

2026-12-04（Asia/Shanghai）。负责人已正式验收 Phase 03.1.1.1 为 `PASS` 并授权实施 B1。Phase 03.1.0 保持 `PARTIAL`。本阶段提交 `PASS_CANDIDATE`，等待负责人验收。

## 交付

| 内容 | 文件 |
| --- | --- |
| B1 算法与固定阈值配置 | [灰度帧差实现](../../algorithms/src/shot_baselines/b1_grayscale_diff.py) · [冻结参数](../../evaluation/configs/b1_grayscale_diff.yaml) · [训练网格](../../evaluation/configs/b1_grayscale_diff_search.yaml) |
| 独立检测与评测入口 | [检测](../../evaluation/src/coframe_evaluation/shot_baselines/b1_runner.py) · [评分](../../evaluation/src/coframe_evaluation/shot_baselines/b1_evaluation.py) · [一对一匹配](../../evaluation/src/coframe_evaluation/shot_baselines/b1_matching.py) |
| 测试与实验复跑 | [测试矩阵](../../tests/test_b1_grayscale_diff.py) · [阈值与分区实验](../../scripts/run_b1_experiment.py) · [资源实测](../../scripts/measure_b1.py) |
| 公式、结果、局限与复跑命令 | [B1 技术报告](../algorithms/phase-03/phase-03-1-1-b1-report.md) |

输入与检测 JSONL 延用 Phase 03.1.1.1。主判定采用本轮授权的 `mean(absdiff) / 255 >= threshold`。变化像素比例随候选作为诊断输出。检测和评分在不同进程运行。所有正式预测在原件哈希、冻结索引和 FFmpeg 退出状态确认后发布。

## 实验结果

- train 实际处理 14 段、2,565 张图像，确认 7 个硬切参考。阈值 `0.15` 在 100 ms 主容差下得到 6 TP、9 FP、1 FN，Precision 0.400、Recall 0.857、F1 0.545。50 和 250 ms 容差结果相同，已匹配边界的误差为 0。训练阈值结果和重复运行的逐素材检测摘要保存在验收包。
- validation 独立处理 6 段、1,110 张图像。检测数为 0，硬切参考数为 0。硬切 Precision、Recall、F1 及边界误差均不可计算。18 秒已知困难负窗的 FPPM 为 0.00。运行成功，验证覆盖为 `PARTIAL`。
- 已核查闪光双峰误报，以及 `syn-mixed-transitions` 的源 PTS `130560` 漏报。冻结标签沿用原记录。验收包包含逐素材 TP、FP、FN、时间、案例与合成图像联系表。
- 实测 CPU 流式运行覆盖 128×72、256×144、512×288 三种输入分辨率，每种各 3 次新 Python 进程和 3 次同进程重复。验收包保留每帧时间、CPU、工作集、样本和测量范围。

## 自动化回归

| 检查 | 实际结果 |
| --- | --- |
| B1 定向 `pytest -vv tests/test_b1_grayscale_diff.py` | 42 通过，退出 0 |
| 普通 Python `pytest -m 'not mysql'` | 265 通过，退出 0 |
| `pytest -m mysql backend/tests` | 独立临时 MySQL 8.0 实例 27 通过，退出 0，实例已关闭 |
| `ruff check`、`ruff format --check`、`mypy` | 全部退出 0，格式覆盖 227 文件，Mypy 覆盖 89 个源文件 |
| `pip check`、文档验证、`git diff --check` | 原始输出和退出码随包提交 |

定向用例包括手算灰度差与阈值等号、变动像素诊断、灰度等值换色、显示序号、VFR 与 B 帧、非零与超大 PTS、损坏输入、重复哈希、失败时不发布、负窗并集和一对一匹配的穷举对照。独立验证了验证集无正例和盲测门禁。已知一般回归警告是现有 Starlette TestClient 的 httpx 弃用提示。

## 工作区保护与待验收

起始 HEAD 为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，Phase 02 最终归档 `165377f0057326a1d9c5b004b6cbb41657303d98` 是其祖先。起始既有未提交文件及暂存区已建立快照。阶段差异为新增 B1 文件，所有 70 个起始修改或未跟踪文件按 SHA-256 复核。开发集媒体、冻结配置、帧索引和参考标签按原摘要读校验。B1 未打开盲测标签或真实用户素材。三条延期端点继续沿用现有排除规则。

盲测评分、真实素材硬切定量评测、渐变识别和 B2/B3/B4/CoShot 处于相应的未运行或未启动状态。负责人手动验收待进行。
