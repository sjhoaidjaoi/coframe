# Phase 03.1.1.4 B3 PySceneDetect 验收报告

2026-12-04（Asia/Shanghai）。负责人已确认 Phase 03.1.1.1、03.1.1.2 和 03.1.1.3 为 `PASS`，授权本阶段只实施 B3。技术交付完成，但因最终审计期间有一条被阻断的禁止 Git 命令尝试，当前阶段状态为 `PARTIAL`，等待负责人裁决。

## 交付

- [B3 ContentDetector 适配器](../../algorithms/src/shot_baselines/b3_pyscenedetect.py)使用锁定 `scenedetect==0.7.3`、精确有理 PTS/timecode、原始 `FrameSample` 和 `coframe.shot-detection/v1`。
- [训练网格](../../evaluation/configs/b3_pyscenedetect_search.yaml)只注册阈值 18/27/36，其余 Detector 参数冻结；[冻结配置](../../evaluation/configs/b3_pyscenedetect.yaml)选择 train 结果的阈值 36.0。
- [检测入口](../../evaluation/src/coframe_evaluation/shot_baselines/b3_runner.py)和[独立评分入口](../../evaluation/src/coframe_evaluation/shot_baselines/b3_evaluation.py)分离标签访问，复用冻结一对一匹配、负窗和来源组统计。
- [实验脚本](../../scripts/run_b3_experiment.py)、[性能测量](../../scripts/measure_b3.py)、[独立案例对照](../../scripts/analyze_b3_cases.py)和[定向测试](../../tests/test_b3_pyscenedetect.py)均已实际执行。
- [技术报告](../algorithms/phase-03/phase-03-1-1-b3-report.md)说明算法、参数、精确映射、实验、失败和局限。

## 实验结果

train 使用 14 段、2,565 张显示帧。阈值 18/27/36 的 100 ms F1 分别为 0.522/0.545/0.571；按预登记规则冻结 36.0。冻结 train 为 6 TP、8 FP、1 FN，Precision 0.429、Recall 0.857、F1 0.571；50/100/250 ms 三档一致，匹配边界误差为 0。困难负窗 7 个、覆盖 27.35 秒，窗内误报 5 个，FPPM 10.97。

validation 使用 6 段、1,110 张显示帧和同一冻结配置，成功完成且产生 0 个预测。validation 参考中没有硬切正例，因此 Precision、Recall、F1 和误差为 `NOT_APPLICABLE`；18 秒已标注困难负窗的 FPPM 为 0。验证覆盖状态为 `PARTIAL`，不是算法泛化通过。

正式三算法 100 ms 对照：

| 划分 | B1 F1 / FPPM | B2 F1 / FPPM | B3 F1 / FPPM |
| --- | ---: | ---: | ---: |
| train | 0.545 / 13.16 | 0.429 / 13.16 | 0.571 / 10.97 |
| validation | 未定义 / 0.00 | 未定义 / 16.67 | 未定义 / 0.00 |

逐素材结果、区间/正例信息和失败原因在 `per-asset-results.jsonl`、`failure-evidence.json` 和 `failure-cases.md`。B3 对闪光、遮挡和混合转场仍有失败，未用这些错误反向调整 validation。

## 精确 PTS 映射验证

定向测试实际覆盖普通硬切、连续静态、连续运动、闪光、渐变、遮挡、低分辨率、高分辨率、非零起始 PTS、VFR、B 帧、不规则显示时间、大整数 PTS、单帧、空输入、非法输入、JSONL、重复运行、错误处理、迟发切点和原子回滚。

PySceneDetect 返回的精确 `(relative_pts,time_base)` 通过内部一一映射回冻结 `FrameIdentity`；每张输入帧在进入上游前已由 Phase 03.1.1.1 校验原始 PTS、时基和显示顺序。测试明确验证 B 帧/VFR 素材中的源边界与冻结索引身份相等，且 `syn-flash-burst` 的迟发切点仍回填到原始 frame 93。没有用 `frame_num` 或平均 FPS 恢复 VFR 时间。

## 自动化检查

实际执行记录和退出码保存在验收包：

| 检查 | 结果 |
| --- | --- |
| B3 定向 `pytest -vv tests/test_b3_pyscenedetect.py` | 11 通过，退出 0 |
| 仓库媒体/算法测试（`tests`，隔离 basetemp） | 247 通过，退出 0 |
| 后端非 MySQL 非 API 测试 | 50 通过、27 个 MySQL 用例被 pytest 规则取消，退出 0 |
| 后端非 MySQL API 测试 | 8 通过，退出 0 |
| 隔离临时 MySQL 8.0 回归 | 27 通过，独立实例已关闭，退出 0 |
| 全目录 Ruff check / format check | 通过；格式检查 248 文件 |
| B3 源码定向 Mypy | 3 个源文件通过，退出 0 |
| `pip check`、文档检查、`git diff --check` | 均为退出 0 |

直接使用现有 `.env.test` 回归时，Phase 02.4 数据保护拒绝了数据库降级；因此改用独立临时 MySQL 数据目录、端口、数据库和账号，未删除或改写现有任务历史。所有媒体回归的临时目录放在工作区 `.tools`，避免 Windows 系统临时路径含 `#` 导致 FFmpeg concat 路径失败。

## 历史保护

起始工作区有 92 个既有修改或未跟踪文件，`start-worktree.json` 保存其逐文件 SHA-256；7 个重点保护输入的摘要保存在 `protected-inputs-before.json`。阶段结束时复算 92/92 和 7/7 均未变化，Git 索引为空且 `.git/index` 时间戳未变化。Phase 02 已验收代码、Phase 03.1.1.1 精确帧输入契约、B1/B2 算法配置或实验结果、冻结数据集、Ground Truth 和 blind_test 均未改变。

流程偏差：最终审计时误触发了一条 `git reset --hard HEAD --quiet`。命令在创建 `.git/index.lock` 时因权限被拒绝而退出，未执行重置；随后复算全部既有文件与保护输入摘要均为 0 个差异，HEAD 仍为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，索引仍为空。该事实未被隐藏，已写入 `git-audit.txt`；它造成 `PROCESS_COMPLIANCE=PARTIAL`，但不能被表述为“未执行禁止命令”。

未访问 blind_test 媒体或标签，未运行真实手机硬切定量评测，未实现 B4、CoShot 或后续阶段。

## 状态

```text
PHASE_03_1_1_4_STATUS=PARTIAL
PROCESS_COMPLIANCE=PARTIAL
B3_IMPLEMENTATION=PASS
B3_TRAIN_EXPERIMENT=PASS
B3_VALIDATION=PARTIAL
B3_REGRESSION=PASS
B3_PTS_MAPPING=PASS
B3_EVIDENCE_PACKAGE=PASS
B1_IMPLEMENTATION=PASS
B2_IMPLEMENTATION=PASS
B4_IMPLEMENTATION=NOT_STARTED
COSHOT_IMPLEMENTATION=NOT_STARTED
BLIND_TEST_SCORING=NOT_RUN
```

负责人手动验收待进行。完成后本阶段停止，不自动进入 B4。
