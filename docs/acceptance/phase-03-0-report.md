# CoFrame Phase 03.0 正式验收报告

负责人正式确认日期为 2026-12-03（Asia/Shanghai），来源为当前对话中的书面确认。

| 检查 | 结论 |
| --- | --- |
| Phase 02 前置 | `PASS`，历史提交 `165377f0057326a1d9c5b004b6cbb41657303d98` 可追溯 |
| 负责人授权 | `PHASE_03_OWNER_AUTHORIZATION=APPROVED`，本次仅批准 Phase 03.0 |
| Phase 03.0 | `PASS`，最终审计及负责人验收通过 |
| Phase 03.1 | `PENDING` 授权，`NOT_STARTED` |

```text
PHASE_03_0_OWNER_ACCEPTANCE=APPROVED
PHASE_03_0_FINAL_STATUS=PASS
PHASE_03_0_FINAL_AUDIT=PASS
PHASE_03_0_ARCHITECTURE_REVIEW=APPROVED
PHASE_03_0_REQUIREMENTS_TRACEABILITY=PASS
PHASE_03_0_REGRESSION=PASS
PHASE_03_1_OWNER_AUTHORIZATION=PENDING
PHASE_03_1_IMPLEMENTATION=NOT_STARTED
```

负责人接受算法调研、总体设计、数学模型、技术选型、数据契约、实验方案和架构补充，批准 Phase 03.0 独立 Git 归档。实际模型推理、正式算法效果和真实数据集盲测留在后续子阶段。Phase 02 已验收内容保持原状。

## 1. 仓库与交付范围

初次候选验收以 Phase 02 最终归档为起点，工作区干净。候选快照收录 13 份 Markdown 和只读实测，数据库预检为 `coframe_dev / 0005_phase024`。架构补充后的最终审计核对 16 份交付文档，生产媒体代码、共享代码契约、迁移、依赖锁和 Android 工程保持原状。

| 工作产物 | 文件 |
| --- | --- |
| 架构、复用组件、后续算法接口 | [overview.md](../algorithms/phase-03/overview.md) |
| 调研、来源、许可和 CPU 参考 | [literature-review.md](../algorithms/phase-03/literature-review.md) |
| 六类模型、伪代码和复杂度 | [algorithm-design.md](../algorithms/phase-03/algorithm-design.md) |
| 真实时间轴及 10 类版本化特征 | [feature-contracts.md](../algorithms/phase-03/feature-contracts.md) |
| MySQL、对象、Worker、缓存与 API 草案 | [storage-and-task-design.md](../algorithms/phase-03/storage-and-task-design.md) |
| 数据集、授权及人工标注 | [dataset-and-annotation.md](../algorithms/phase-03/dataset-and-annotation.md) |
| 基线、对照、消融与候选门槛 | [evaluation-plan.md](../algorithms/phase-03/evaluation-plan.md) |
| 03.1–03.7 逐阶段关闭 | [implementation-roadmap.md](../algorithms/phase-03/implementation-roadmap.md) |
| 状态和需求索引 | [AGENTS.md](../../AGENTS.md)、[README.md](../../README.md)、[路线图](../11-development-roadmap.md)、[需求追踪](../14-requirements-traceability.md)、本报告 |

## 2. 真实可行性实验

只读调用复用 Phase 02 的 `MediaSourceResolver` 和 `DerivativeService.lookup`。按照现有授权逐项确认内部算法验证、拍摄者授权、参与者同意、在期和当前 scope，再读取两份源素材及选中的已发布 Proxy 360。测试结束重新核实授权与哈希。原件、代理、清单和数据库记录保持原样。实验处理使用 FFmpeg/FFprobe 9.1 锁定二进制，SHA-256 与项目锁一致。

| 样本 | 原件与代理逐显示帧 | 时间基和实际证据 | PCM |
| --- | --- | --- | --- |
| 匿名真实 CFR | 原件/代理各 1,843 帧，逐帧相对 PTS 最大差 0 µs | 原件/代理均为 1/90000，单一帧间隔，选定视频起点 0，视频有效长度 61.433333 s | 原 AAC 解码为 44.1 kHz 单声道，重采样输出 16 kHz、48,000 样本、96,000 字节，130 个连续块 |
| 匿名真实 VFR | 原件/代理各 468 帧，逐帧相对 PTS 最大差 0 µs | 原件/代理均为 1/600，两个帧间隔，选定视频起点 0。若按帧序除平均 FPS，最大时间误差 18,661 µs | 原 AAC 解码为 44.1 kHz 单声道，重采样输出 16 kHz、48,000 样本、96,000 字节，130 个连续块 |

两份源样本的第一解码音频 PTS 和所选视频首显示 PTS 恰好为零，首输出 PCM PTS 为 0，重采样起点与原音相符。该实测只覆盖该两段的零偏移与连续块，非零起点、priming 的多种表现、缺口和多设备偏差安排在 03.4 验证。无音轨、HDR 像素、复杂 display matrix、Linux/Docker、Android 本地分析和本地模型推理均未在本轮运行。

两份原件分别解码前 12 帧到 96×54 灰度内存缓冲，逐帧检查 16-bin 直方图总量，并计算左右梯度及相邻差。24 帧共读取 124,416 字节，灰度统计仅核验输入可供计算。CPU 数值不足以区分小批运算速率。Windows x64、Python 3.12.16，系统可见 32 个逻辑处理器。本次验证脚本墙钟约 5.328 秒，Python 进程峰值工作集 81,633,280 字节（约 77.9 MiB），FFmpeg/FFprobe 子进程峰值未测。两份源和两份代理的前后 SHA-256 都一致。未保留画面、PCM 内容或原始指纹。

NumPy、SciPy、OpenCV headless、ONNX Runtime 和 PyTorch 未安装。发行资料核对了候选 Windows x64 wheels、CPU 支持和许可证入口。模型运行及内存实测为 `NOT_RUN`，无依赖锁变动。

## 3. 早期候选验收命令及证据

| 命令或入口 | 结果 |
| --- | --- |
| `git log -5 --oneline`、`git rev-parse HEAD`、`git status --short`、`git diff --check` | 起始检查退出 0；结尾按相同命令核对 |
| `.venv/Scripts/python.exe .tools/phase-03-0-feasibility/probe_inputs.py` | 最终退出 0，10 次 FFprobe/FFmpeg 子命令均退出 0。首次 FFprobe 返回 0 但字段投影前误输出过大的 JSON，驱动退出 1；调整为紧凑字段投影后复跑通过 |
| `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1` | 85 份 Markdown、14 个 Mermaid 图、118 项需求追踪，0 警告、0 失败，退出 0 |
| `python -m pytest -q tests/test_media_time_contract.py tests/test_media_probe_rules.py backend/tests/test_edit_plan.py` | 既有时间、探测与剪辑契约 22 通过、0 失败、0 跳过，退出 0。Phase 02 全量回归以历史归档为准 |
| 证据检查 | 118 个原始 ID 与 Phase 02 归档逐 ID 比较。跟踪和未跟踪变更范围核查，JSON 示例校验，证据敏感信息扫描，ZIP 文件清单、成员 CRC 和 SHA-256 |

原始实验命令、标为失败的第一次尝试、真帧 PTS、汇总、资源、逐 ID 关联、文档检查、变更清单和最终候选状态在本机 `.tools/phase-03-0-acceptance/`。独立 ZIP 为 `phase-03-0-evidence.zip`，包外 `zip-verification.json` 记录 SHA-256、CRC 及成员数。源文件私有摘要及独立脚本留在 Git 忽略的 `.tools/phase-03-0-feasibility/`。

## 4. 最终审计与后续事项

最终审计建议为 `PASS_READY`。审计时重新执行文档检查、`git diff --check`、`git diff --cached --check`，均退出 0。核对 16 份交付文档和引用，逐 ID 核对 118 项需求并保留 Phase 00–14 阶段顺序。与归档基线比较，Phase 02 历史代码、迁移、契约和证据未变。

审计在 Windows 真实仓库路径用现有合成夹具重新执行 `python -m pytest -q tests/test_media_time_contract.py tests/test_media_probe_rules.py backend/tests/test_edit_plan.py backend/tests/test_derivative_engine.py backend/tests/test_media_runner_probe.py --tb=short`，结果为 51 通过、0 失败、0 跳过，耗时 26.53 秒，退出 0。完整日志、用例清单和审计报告在本机 `.tools/phase-03-0-final-audit/`。其中 `contract-regression-51.txt` 是最终审计回归，原证据包继续保留早期 22 项回归。

当前的镜头阈值、关键帧预算、质量融合和音频密度均是试验前候选。效果、人工真值、CPU 长视频成本、模型内存及各项下游收益留待后续子阶段。MobileCLIP-S0 权重限其研究条款范围。Chinese-CLIP 拟用权重的独立再分发条款待核，受限公开评测数据也按记录保持待决。ASR 保留计划内 Should，地理信息继续需要单独授权，Phase 02 已批准延期项目和 HDR 成片边界保持。

负责人确认 `QualityWindow` 的窗口级和分量级 `AVAILABLE` 歧义为非阻塞事项。应在 Phase 03.3 契约定版前明确这两个层级，并核对覆盖不足、综合分为空时的候选消费行为。

Phase 03.1 的授权仍为 `PENDING`，实施状态为 `NOT_STARTED`。
