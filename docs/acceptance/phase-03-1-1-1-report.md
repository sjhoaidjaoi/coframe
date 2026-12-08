# Phase 03.1.1.1 验收报告

2026-12-04（Asia/Shanghai）。负责人正式验收 Phase 03.1.1.0 为 `PASS`，仅授权执行 Phase 03.1.1.1。当前状态为 `PASS_CANDIDATE`，等待负责人验收。Phase 03.1.0 仍为 `PARTIAL`。

## 交付及范围

- [纯算法类型与接口](../../algorithms/src/shot_baselines/contracts.py)提供 `FrameSample`、源时钟、检测行结构和算法协议。
- [离线输入模块](../../evaluation/src/coframe_evaluation/shot_baselines/)负责授权、冻结索引、同次解码逐帧校验、显示预处理、批次和 CLI。 [运行手册](../development/shot-input-guide.md) · [精确帧契约](../algorithms/phase-03/shot-frame-input.md)
- [实验依赖锁](../../evaluation/dependencies/shot-baselines-win-amd64.lock)固定 13 个实际 Windows x64 运行 wheel。Python 3.12.16、PySceneDetect 0.7.3、NumPy 2.5.5、OpenCV 5.1.0.95 和 SciPy 1.18.1 的安装、导入与 `pip check` 有原始日志。
- [自动化矩阵](../../tests/test_shot_baseline_input.py)和[性能入口](../../scripts/measure_shot_input.py)分别覆盖类型、真实媒体解码、失败与资源生命周期、隔离和实测。
- B1、B2、B3、B4 与 CoShot 自主算法均处于 `NOT_STARTED`。本阶段 `detections.jsonl` 为空，盲测评分为 `NOT_RUN`。后续检测器和计分阶段仍以负责人授权为前提。

## 实际工程证据

冻结的 14 段 train、6 段 validation 合成视频共 **3,675 张显示帧**，各完整运行两次。两次逐素材、逐帧审计 JSONL 摘要完全一致。逐行独立复查冻结帧身份、解码序号、精确呈现时间和验证摘要。冻结开发样本在本次统计下均为 CFR。VFR、非零首帧 PTS、B 帧和显示边界由单独媒体夹具实测。

| 自动化矩阵 | 运行证据 |
| --- | --- |
| 时间与类型 | 大 PTS、非零 PTS、负 PTS、半微秒舍入、非法时基、类型与 JSONL 往返 |
| 媒体 | CFR、VFR、B 帧、非零起始、空或损坏输入、单帧、竖屏、三种直角旋转、SAR、未知尾长、标记 SDR、明确拒绝 HDR 和色彩未知素材 |
| 完整性 | 缺失、重复及逆序 PTS、同大小同修改时间的字节篡改、冻结索引变化、错误流、相同帧数但 PTS 不一致、像素多余或截断、损坏和截断媒体 |
| 资源与发布 | 大 stderr、退出异常、超时、提前关闭、子进程和管道回收、失败素材无正式逐帧文件、成功结果重复一致、整批目录发布 |
| 访问控制 | train 及显式 validation、盲测拒绝、待审核及拒绝状态、越出许可范围拒绝、输入端不读取人工标签、原件和冻结索引写入保护 |

真实 CLI 混合失败运行退出 1，保留成功素材的逐帧审计，错误素材只有资源状态和原因。矩阵也实测素材处理到尾部才发现冻结索引不一致时，暂存的像素摘要及逐帧文件均被撤销。

起始 HEAD 为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，Phase 02 归档 `165377f0057326a1d9c5b004b6cbb41657303d98` 为其祖先。起始快照保存原有工作区状态、补丁和文件 SHA-256。最终两次开发集复核前后比较冻结清单、评测配置、帧索引、受控媒体、FFmpeg 工具链与 Ground Truth 的字节摘要。盲测标签只在独立完整性检查中执行不解析的文件散列，验收包只保留聚合结果。

## 性能实测

硬件为 AMD Ryzen 9 8945HX（32 逻辑处理器），Windows 11 10.0.26300，CPython 3.12.16，锁定 FFmpeg 9.1。源分辨率 640×360，算法输入 256×144。素材并发一，解码、滤镜和 rawvideo 输出各配置一线程。相同样本各运行三次 fresh-Python 和三次同进程立即重复。两组都重新校验 SHA-256，操作系统磁盘缓存没有人为清空。

| 运行 | 帧数及源时长 | 全链路中位 / P95（s） | 解码中位 FPS | RTF 中位 | 两进程最高同步采样工作集 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 冻结合成素材，fresh-Python | 180 / 6 s | 0.222 / 0.247 | 1,237 | 0.0371 | 67.43 MiB |
| 冻结合成素材，同进程重复 | 180 / 6 s | 0.216 / 0.224 | 1,233 | 0.0360 | 67.50 MiB |
| 60 秒独立夹具，fresh-Python | 1,440 / 60 s | 0.630 / 0.653 | 2,624 | 0.0105 | 70.77 MiB |
| 60 秒独立夹具，同进程重复 | 1,440 / 60 s | 0.631 / 0.636 | 2,597 | 0.0105 | 69.12 MiB |

全链路时段含原件前后两次 SHA-256、FFprobe、索引校验、FFmpeg 解码、颜色转换、缩放、像素摘要和退出确认。代表素材哈希中位耗时 2.75/2.09 ms，长夹具为 7.08/6.40 ms。独立的 FFmpeg `bench` 滤镜夹测每组 540 帧，`scale` 含颜色转换，fresh-Python 组和重复组均为 0.149 ms/帧中位，P95 为 0.334/0.331 ms。

20 ms 同步采样覆盖 Python 工作进程和其主 FFmpeg 解码子进程，两者各自的峰值工作集和 CPU 时间保存在原始 JSON。FFprobe 的墙钟耗时进入全链路，资源采样不含 FFprobe、外层驱动或独立缩放探针。长夹具的 I/O 为 Windows 进程读写传输计数，包含管道数据。12 次主解码均正常退出并关闭管道。P95 在每组 3 次实测之间线性插值。

## 工程回归

| 检查 | 结果 |
| --- | --- |
| `pytest -vv tests/test_shot_baseline_input.py` | 46 通过，退出 0 |
| `pytest -m 'not mysql'` | 223 通过，27 项 MySQL 用例单独运行，退出 0 |
| `pytest -m mysql backend/tests` | 27 通过，退出 0。独立临时 MySQL 8.0 实例验证数据库、数据目录与端口，测试后关闭 |
| 既有本机 `coframe_test` 回归首次执行 | 5 通过、22 项准备阶段因 Phase 02.4 回滚保护失败，退出 1。历史保留，采用上列独立实例复检 |
| `ruff check`、`ruff format --check`、`mypy` | 退出均为 0。格式 219 文件，静态检查 85 源文件 |
| 离线安装、`pip check`、`uv lock --check --offline` | 退出均为 0 |
| `scripts/check_docs.ps1`、`git diff --check`、Git 范围与冻结文件检查 | 实际输出收录在验收材料 |

## 留待后续

真实手机原件与公开片段的输入兼容性本轮 `NOT_RUN`，本阶段以批准的合成开发集和独立生成的边界夹具为验收范围。真实素材已有人工定量参考缺口继续沿用 03.1.0 的 `PARTIAL` 状态。HDR、未知色彩、复杂显示矩阵及动态格式的处理边界见[帧契约](../algorithms/phase-03/shot-frame-input.md)。负责人手动验收待进行。
