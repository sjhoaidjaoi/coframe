# Phase 03.1.2.2 竞争解释验收报告

2026-12-05（Asia/Shanghai），最终产品版本 `coframe.coshot/v0.2.1`。阶段状态 `PARTIAL`。合成留出、旧硬切回归、逐帧身份、消融和 Windows 独立进程计量已核验。自然素材的两轮完整复核仍待执行，并留有一处可定位的自然短淡出失败。 [数学模型、算法流程与复跑](../algorithms/phase-03/coshot-03-1-2-2-implementation.md) · [下一阶段计划](../algorithms/phase-03/coshot-03-1-2-3-plan.md)

## 前置保护与分批研发

复核 v0.1 的冻结源码摘要 `ffa5ebbc8f8f1a0b008a2cc30e7cca938d077d1713717797b1b135c8982853ef`、训练验证与帧身份记录及 ZIP 中 300 个成员。v0.1 源码、旧配置、B1–B4、Phase 02、Phase 03.1.1 契约及历史实验保留。起止快照记录 HEAD、暂存区条目、工作区和可访问的历史保护文件。dotenv 文件族与盲测路径依指令排除。唯一修改的原有文件是 `pyproject.toml`，增加新算法包登记。

| 批次 | 实际编号和结果 |
| --- | --- |
| 闪光和曝光 | 6 项通过。编码后单帧、双帧、连闪、局部闪光、曝光坡道、带光照差的真实硬切 |
| 遮挡 | 5 项通过。两种进入/恢复轨迹、整屏遮挡未恢复、小前景、独立切换 |
| 运动 | 5 项通过。快速平移、旋转、缩放、透视及独立切换，比较无补偿、仿射与条件单应性 |
| 渐变 | 8 项通过。四类渐变、VFR、片末真实黑场端点、片末渐变未结束 |
| 竞争融合和修正 | 首批融合 4 项通过，补偿后局部持久残差修正后 5 项通过。物理截断控制在 39 帧后返回 `FFMPEG_NONZERO_EXIT`，输出目录只有审计 |

渐变批首轮有语法错误，已修正后复跑。融合批首个截断控制在探测阶段就损坏，改用可重复触发中途失败的旧训练控制。初次日志、复跑日志和截断故障审计随包保存。

## 数据与冻结过程

新训练 24 个控制件，原验证 24 个独立控制件，v0.2.1 另设 25 个独立留出控制件。沿用旧合成 28 个控制件以及旧 7 个自然来源。本轮新增两部授权原件和逐帧索引。训练、验证的作品 ID、来源依赖组和 SHA-256 核对通过。新增原件下载后均匹配作品页发布的 SHA-1。训练和验证用独立场景种子，参考均为 `EXACT_BY_CONSTRUCTION`。 [日本雨滴，Nesnad，CC BY 4.0](https://commons.wikimedia.org/wiki/File:Rain_drops_-_Japan_-2016_July_20.webm) · [优胜美地日落，G. Edward Johnson，CC BY 4.0](https://commons.wikimedia.org/wiki/File:Sunset_on_Halfdome_timelapse_Yosemite_CA_2023-07-15_20-11-06_1.webm)

四组参数只在新训练控制件评分。两次冻结均选零基试验 1，前瞻 820 ms，闪光门槛 0.105，条件单应性，最低重叠 0.68。v0.2 在旧训练和旧验证中各将一处相似场景硬切误判为相机运动。旧训练案例的全局补偿残差约 0.00685，但多个块在连续三帧仍出现持续差异，最大约 0.14。四类新训练运动样本的最大块误差约 0.016。由训练差异确定局部持久门槛 0.055，并以新版本重新冻结。原验证与第一冻结的结果保留。新的 25 个留出控制件在第二次冻结后才生成和评测，含独立种子的相似硬切。旧验证重跑只用作 v0.2.1 的历史回归复核。

九部自然素材均用暂定 SDR 路径通过精确帧推理。结果只作为 `AI_ASSISTED_PROVISIONAL`，导出 397 条待复核候选及精确索引。已有两轮协议继续适用，实际 `SINGLE_ANNOTATOR_REVIEWED` 覆盖本阶段尚未取得。待复核队列用于两轮封存之后的审阅；两轮各自只看原始素材与索引。自然集没有完整 F1 或完整负例误报率。

## 独立验证与消融

一对一匹配采用 55 ms PTS 容差。事件 TP/FP/FN 按类型计数，`UNCERTAIN` 单独计入拒判诊断。旧 28 个控制件按原有硬切口径复核，训练和验证各为 12 TP、0 FP、0 FN。下表为最终 v0.2.1 的独立留出结果。第一冻结在旧新建验证组的完整结果是 21 TP、0 FP、0 FN。

| 留出变体 | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 完整 | 22 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| 去掉闪光/曝光 | 17 | 2 | 5 | 0.895 | 0.773 | 0.829 |
| 去掉遮挡 | 20 | 1 | 2 | 0.952 | 0.909 | 0.930 |
| 去掉运动、无补偿 | 18 | 4 | 4 | 0.818 | 0.818 | 0.818 |
| 去掉渐变 | 15 | 1 | 7 | 0.938 | 0.682 | 0.789 |
| 去掉竞争融合 | 17 | 8 | 5 | 0.680 | 0.773 | 0.723 |
| 仅仿射 | 21 | 1 | 1 | 0.955 | 0.955 | 0.955 |
| 条件单应性 | 22 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| 460 ms | 16 | 1 | 6 | 0.941 | 0.727 | 0.821 |
| 1,050 ms | 22 | 0 | 0 | 1.000 | 1.000 | 1.000 |

完整留出集候选召回 100%，额外候选 14 个，约 13.92 个/分钟。最终分类误报 0 个/分钟。7 个渐变的首帧和真实排他端点误差均为 0 ms，VFR 溶解亦精确匹配。49 条输出记录中有 27 条 `UNCERTAIN`（55.1%，含已解释区间内带关联 ID 的抑制证据）。全部评测核对 42,732 个帧引用及 185 个可观察排他端点，两份冻结的验证共 49 个结果文件通过重复运行 SHA-256 核对。

## 失败与资源

- Collier 片尾原有的暂定短淡出约在帧 1778–1784，当前仅在帧 1782 给待定，在帧 1784 报为硬切。该自然案例待人工复核。部分渐变候选需要两张稳定的前置观察帧；极短、片首即变化或本身在运动的渐变仍是弱项。 [Collier 原发布页](https://www.dvidshub.net/video/1024846/collier-community-fitness-center-hosts-servicemember-graduation-ceremony)
- 纯仿射在透视控制件失去解释，条件单应性恢复，额外残差收益和重叠面积同时达标。持续运动素材可能产生连续多个非剪辑提议，旧控制件的候选 FP 是相对于旧硬切参考的额外锚点数量。
- 原始素材上的 `confidence` 保留空值。当前复核覆盖量不足以做自然概率校准。精确合成集分数只适用于所列构造场景。

Windows 11（10.0.26300）、AMD Ryzen 9 8945HX（32 逻辑处理器）。在 25 部留出视频、1,800 个显示帧的完整运行中，Python CPU 约 7.19 秒，含解码墙钟约 8.94 秒，Python 生命周期工作集峰值约 91.6 MiB。用同一锁定解码命令独立复放，FFmpeg 子进程 CPU 合计约 3.09 秒，最高峰值工作集约 19.3 MiB，子进程墙钟合计约 3.78 秒。FFmpeg 计量排除 FFprobe，两个进程的峰值各自报告。留出缓存峰值为 72 帧，长公开素材达到 108 帧配置上限。低算力机器专项未运行。 [Win32 进程时间](https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes) · [Win32 进程内存](https://learn.microsoft.com/en-us/windows/win32/psapi/process-memory-usage-information)

## 测试与交付

Python 最终回归 373 项通过，33 项因 MySQL 与盲测范围筛除，1 条既有 Starlette/httpx 弃用警告。Node 查看器测试、Ruff、mypy 122 个源文件、文档和 Git 空白检查通过。本阶段未变更数据库，MySQL 专项与负责人手动验收为 `NOT_RUN`。验收 ZIP 内有新增源码、冻结配置、精确生成配方、数据来源与两轮赋值清单、每项消融原始证据、性能、Git 起止快照和逐文件 SHA-256。公开视频原件保存在本机，验收包保留取得回执、原件哈希和索引。阶段停止等待负责人验收。

```text
PHASE_03_1_2_2_STATUS=PARTIAL
FLASH_DETECTION=PASS
OCCLUSION_DETECTION=PASS
MOTION_ESTIMATION=PASS
MOTION_COMPENSATION=PASS
TRANSITION_DETECTION=PARTIAL
EVIDENCE_FUSION=PASS
PTS_IDENTITY=PASS
TRAIN_EVALUATION=PASS
VALIDATION_EVALUATION=PARTIAL
ABLATION=PASS
PERFORMANCE=PASS
REGRESSION=PASS
GIT_PROTECTION=PASS
EVIDENCE_PACKAGE=PASS
```
