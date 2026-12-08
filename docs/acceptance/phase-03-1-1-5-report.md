# Phase 03.1.1.5 验收报告

日期：2026-12-04（Asia/Shanghai）。本阶段完成 B3 追溯审计、独立验证数据扩充、B4 多算法证据融合、实验与工程回归。负责人正式验收前状态为 `PASS_CANDIDATE` 或 `PARTIAL`，以验收包 `final-status.json` 为准。

## 历史保护

- 起始 HEAD：`4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。
- 未执行 `git reset/clean/checkout/restore/stash/add/commit/push/switch/pull/rebase/cherry-pick/revert`。
- B3 起始快照 92/92 文件当前仍存在，大小与 SHA-256 全部一致。
- B3 的 12 个交付文件与历史验收 ZIP 中的摘要一致。
- B3 ZIP CRC 通过，71 个内部 SHA-256 条目全部验证；ZIP 自身 SHA-256 记录在追溯审计 JSON。
- B3 包没有完整历史结束快照，故 `HISTORICAL_END_SNAPSHOT=MISSING`；本阶段没有补造。
- 未访问 blind_test 媒体或标签，未修改 B1/B2/B3 冻结算法、配置和原实验结果。

## 独立数据

真实扩充集位于 `datasets/shot_detection/supplemental_validation/`，包含 10 个独立公开来源、30 个经相邻原始帧确认的硬切、30 个无切困难窗口。素材覆盖毕业典礼、校园活动、夜市/市场和运动/街景。每个文件保存来源页面、许可、来源哈希、本地哈希、大小、流索引、帧数、时基和逐帧 PTS。

许可为 CC0、CC BY 3.0、CC BY 4.0 或 Public domain。AutoShot/SHOT 与 ClipShots 作为官方 SBD 数据源被检索，但其仓库许可证不能自动证明所采集平台视频可重分发，因此只记录为 `SCREENED_NOT_ADOPTED`，未纳入正式评测。

真实标签是 `AI_ASSISTED_PROVISIONAL`：先用 1 fps 接触表提出候选，再检查切点前后连续原始帧；算法预测没有反向用于生成标签。由于没有独立人工双标，Ground Truth 状态保留 `PARTIAL`。未完整标注视频中的其他区域不参加 FP/FN 分母。

合成验证集包含 8 段派生视频、9 个构造式硬切，并包含淡入、溶解、擦除、闪光和遮挡负例。合成结果不用于冒充自然泛化。

## B4

B4 实现在 [`algorithms/src/shot_baselines/b4_evidence_fusion.py`](../../algorithms/src/shot_baselines/b4_evidence_fusion.py)，采用锚点限宽分组、同一算法单票、1/3–3/3 投票、真实代表帧选择和完整输入证据。配置在 train 的 72 个预登记组合中选择，随后冻结为：

```text
B4_FROZEN_CONFIG=v3-t000-fixed_priority-d0
B4_CONFIG_SHA256=d19217566ec6ffe4d35922801787f10dc1304389bff616e9d8ec7c9177e0419d
```

原始 train 100 ms：6 TP、5 FP、1 FN，Precision 0.545、Recall 0.857、F1 0.667，困难负窗 FPPM 8.78。相对 B3 减少 3 个 FP，F1 从 0.571 提升到 0.667。

原始 validation 仍只有 6 段、1,110 帧且无硬切正例；P/R/F1 为 `NOT_APPLICABLE`。B4 输出 0 个候选，不能据此宣称自然泛化通过。

真实扩充 validation 100 ms：22 TP、35 FP、8 FN，Precision 0.386、Recall 0.733、F1 0.506。B1/B2/B3 的 FP 分别为 97/46/58；B4 明显降低误报，但比 B3 增加 5 个漏检。

合成 validation 100 ms：4 TP、1 FP、5 FN，Precision 0.800、Recall 0.444、F1 0.571。低对比度硬切全部漏检，说明三票融合不能修复三个基线的共同缺失。

完整设计、数学、伪代码、复杂度、消融、性能、失败和局限见 [B4 技术报告](../algorithms/phase-03/phase-03-1-1-b4-report.md)。

## 工程验证

新增 20 个 B4 定向用例和 6 个补充数据完整性用例。实际全量回归、Ruff、格式、Mypy、pip check、文档检查、API、非 API 和隔离 MySQL 的结果记录在验收包日志。B4 在真实素材上的运行与评分不是只用模拟数据。

真实扩充集包含未标注色彩元数据的 WebM/AV1。验证适配层记录 `BT601_LIMITED_FALLBACK_ASSUMED`；Phase 03.1.1.1 冻结契约未修改。精确源帧身份验证仍由逐帧 PTS 和时基完成。

## 状态

```text
B3_RETROSPECTIVE_AUDIT=PARTIAL
GIT_START_SNAPSHOT=PASS
DATASET_ACQUISITION=PASS
DATASET_LICENSE_AUDIT=PASS
SUPPLEMENTAL_VALIDATION=PASS
GROUND_TRUTH_VALIDATION=PARTIAL
NATURAL_HARD_CUT_COVERAGE=PASS
SYNTHETIC_VALIDATION=PASS
B4_IMPLEMENTATION=PASS
B4_TRAIN_EXPERIMENT=PASS
B4_VALIDATION=PARTIAL
B4_FUSION=PASS
B4_PTS_MAPPING=PASS
COSHOT_IMPLEMENTATION=NOT_STARTED
BLIND_TEST_SCORING=NOT_RUN
```

最终 Git 结束快照、变化审计、完整自动化结果和 ZIP 摘要以验收包机器文件为准。本报告不替代最终文件哈希。
