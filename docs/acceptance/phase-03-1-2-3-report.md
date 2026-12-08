# Phase 03.1.2.3 验收报告

2026-12-05（Asia/Shanghai）。本阶段状态为 `PARTIAL`：Collier EOF 淡出、困难案例、自然数据隔离、盲审工具、候选合并和低算力实测已完成；9 部自然素材的 PASS1/PASS2 人工复核尚未由负责人执行，因此不得宣称自然视频完整泛化通过。

## Collier 专项

原始 Collier 视频 SHA-256 为 `a0dfa4feacb4af3c4ea080cb4de5aca951212d05ac30a934cea3db317a0935c0`，与发布页 SHA-1 回执、1799 个显示帧、`1/30000` 时基和末 PTS `1799798` 均核对通过。逐帧亮度证据为：

| frame | PTS | Y |
| ---: | ---: | ---: |
| 1777 | 1778777 | 0.3266 |
| 1778 | 1779778 | 0.3186 |
| 1779 | 1780779 | 0.2967 |
| 1780 | 1781780 | 0.2623 |
| 1781 | 1782781 | 0.2153 |
| 1782 | 1783782 | 0.1583 |
| 1783 | 1784783 | 0.0890 |
| 1784 | 1785784 | 0.0000 |

1784—1798 连续为黑。原 v0.2.1 在 1782 输出 `UNCERTAIN`，在 1784 输出 `HARD_CUT`。v0.2.2 输出 `FADE_OUT [1778,1784)`，起止 PTS `[1779778,1785784)`；1782 和 1784 的原记录通过 `continuation_of` 关联到同一渐变，不再作为硬切计分。

Collier 已登记为 `DEVELOPMENT_FAILURE_CASE_NOT_INDEPENDENT_VALIDATION`。历史检测结果、原始帧表和接触表均保留。证据在 `.tools/phase-03-1-2-3/collier-baseline-v021-final/` 与 `.tools/phase-03-1-2-3/collier-v022-start1778/`。

## 困难案例与验证

新增的 13 项定向测试全部通过，覆盖正常/短/片尾淡出、淡出接硬切、硬切接淡出、黑场转场、渐变中运动、未完成 EOF 渐变、遮挡后切镜、快甩镜加闪光、注册几何后的切镜，以及手持、多物体、近似重复和小视场负例。

25 个独立重建合成留出件上，v0.2.2 最终分类为 22 TP、0 FP、0 FN，F1 1.000。候选指标为 22 TP、11 FP、0 FN，Candidate Precision 0.667、Recall 1.000、F1 0.800；v0.2.1 历史候选 F1 为 0.759、额外候选 14 个。结果是同一冻结留出协议上的新版本复跑，不是修改旧结果。

冻结源摘要为 `c1f3fcf38e28c3fae2fa5f870416485a1e3dbdc2f53f4acf449d72eb3e42be8b`，配置摘要为 `f82e87e89509e7d0a479483444540b33d92ab380db3c34b89db0e7fb693d1a2a`。

另一套种子的 14 个困难 validation 件上，v0.2.2 为 10 TP、1 FP、1 FN，F1 0.909，分类覆盖率 0.909，Candidate F1 0.714，UNCERTAIN Rate 0.353。失败项是 `fade-motion`：该验证件仍只有 3 个待定候选，没有完成 FADE_OUT 分类。该失败没有用于回改参数。

主要消融：

| 留出变体 | TP / FP / FN | F1 |
| --- | ---: | ---: |
| 完整 | 22 / 0 / 0 | 1.000 |
| 去掉闪光 | 17 / 2 / 5 | 0.829 |
| 去掉遮挡 | 20 / 1 / 2 | 0.930 |
| 去掉运动 | 18 / 4 / 4 | 0.818 |
| 去掉渐变 | 15 / 1 / 7 | 0.789 |
| 去掉竞争融合 | 17 / 9 / 5 | 0.710 |
| 仅仿射 | 21 / 1 / 1 | 0.955 |

B1—B4 历史对照保持原报告口径：train F1 分别为 B1 0.545、B2 0.429、B3 0.571、B4 0.667。不同阶段候选和容差定义不能拼接成新分数；完整对照与原始证据在 `.tools/phase-03-1-2-3/experiments-final-2/results.json`。

## 自然数据

9 部公开自然素材按来源组隔离为 4 部 train 与 5 部 validation，总显示时长约 4.26 分钟；`BLIND_TEST` 为空且未访问。来源、作者、许可、页面、下载地址、SHA-256、流信息和逐帧索引保留在 provenance 与 catalog 中。素材只作本地图像分析，不发送外部模型。

历史队列实际为 397 条：42 `HARD_CUT`、276 `NON_EDIT_CHANGE`、79 `UNCERTAIN`。v0.2.2 复跑为 98 条诊断候选：41 `HARD_CUT`、1 `GRADUAL_TRANSITION`、15 `NON_EDIT_CHANGE`、41 `UNCERTAIN`，每分钟 23.02 条。由于没有完整 `SINGLE_ANNOTATOR_REVIEWED` 区间，自然 Precision、Recall、F1 均不计算。

## 单人双轮盲审

本机入口已交付并通过回环烟测：根页面、9 个来源、无预测字段、精确 frame 0/PTS、PNG 预览和 JSONL 服务端校验全部通过。PASS1 工作包已签发；PASS1 记录数、完整观看数和封存状态均为 0/未运行。PASS2 按规定保持未签发，必须等 PASS1 封存。

启动：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& '.tools/shot-baseline-venv/Scripts/python.exe' -B `
  -m coframe_evaluation.coshot_phase03123.cli `
  --root .tools/phase-03-1-2-3/review-final serve PASS1
```

进度、工作包和候选盲审目录在 `.tools/phase-03-1-2-3/review-final/`。未获得人工输入前，`NATURAL_REVIEW_PROGRESS=NOT_RUN`，`SINGLE_ANNOTATOR_TWO_PASS=PARTIAL`。

## 低算力

固定配置 `LOW_COMPUTE_CPU_V1` 使用 128 长边代理、单线程和 42 帧缓存。以下是冷启动实测：

| 素材 | 显示帧 | 墙钟 s | 秒/媒体分钟 | Python CPU s | FFmpeg CPU s | Python / FFmpeg 峰值 MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 720p CFR | 240 | 0.858 | 6.462 | 0.797 | 0.375 | 69.1 / 30.1 |
| 1080p CFR | 180 | 0.668 | 6.722 | 0.625 | 0.422 | 69.1 / 43.4 |
| 4K CFR | 90 | 0.728 | 14.716 | 0.297 | 0.703 | 69.1 / 116.8 |
| 720p VFR | 240 | 0.836 | 6.042 | 0.781 | 0.312 | 69.1 / 25.8 |
| 10 分钟 720p | 6,000 | 19.480 | 1.948 | 19.188 | 7.781 | 69.1 / 30.6 |
| 30 分钟 720p | 10,800 | 24.516 | 0.817 | 24.219 | 14.188 | 69.5 / 30.6 |

短片墙钟包含固定启动开销，3 秒/媒体分钟预算只对至少 60 秒素材应用。进程树 Job Object 峰值总提交最高 821.5 MiB，固定预算 1 GiB；它不是 Python 与 FFmpeg 工作集的同步相加。取消在第 120 帧发生，用时 0.580 秒，已暂存原始诊断 8 条，最终发布 0 条。截断文件测试只发布失败审计。

## 工程检查

实际执行：

| 检查 | 结果 |
| --- | --- |
| 全量非 MySQL 回归 | 391 passed，1 skipped，27 deselected，退出 0 |
| 新增困难控制件 | 13 passed |
| Ruff check / format | 通过，330 个文件 |
| Mypy | 126 个源文件通过 |
| 文档检查 | 118/118，通过 |
| Node 查看器状态机 | 10/10，通过；真实浏览器为 `NOT_RUN` |
| Git diff whitespace | 通过 |

唯一回归跳过项是历史 `phase-03-1-2-1/controls` 媒体在当前 Windows ACL 下返回 `ACCESS_DENIED`；没有把它报告为通过。MySQL 无本阶段变更，专项为 `NOT_APPLICABLE`。

Git HEAD 起止均为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，索引无变化。显式保护的 25 个历史文件/归档摘要全部一致；Phase 03.1.2.2 未进入旧工作区快照的 5 个证据文件改为与已核验验收 ZIP 成员比较。未读取 dotenv 或 blind 数据，未执行 reset/clean/restore。

## 结论

```text
PHASE_03_1_2_3_STATUS=PARTIAL
COLLIER_FADE_FIX=PASS
EOF_TRANSITION_HANDLING=PASS
NATURAL_DATA_PROVENANCE=PASS
NATURAL_DATA_ISOLATION=PASS
SINGLE_ANNOTATOR_TWO_PASS=PARTIAL
NATURAL_REVIEW_PROGRESS=NOT_RUN
CANDIDATE_QUALITY=PASS
CLASSIFICATION_COVERAGE=PARTIAL
UNCERTAINTY_HANDLING=PASS
PERFORMANCE=PASS
MEMORY=PASS
PTS_IDENTITY=PASS
ABLATION=PASS
REGRESSION=PASS
GIT_PROTECTION=PASS
EVIDENCE_PACKAGE=PASS
```

本阶段完成后停止，等待负责人验收。不得自动进入 Phase 03.1.2.4。
