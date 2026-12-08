# 离线镜头输入运行手册

## 独立实验环境

在仓库根目录使用已安装的 CPython 3.12 Windows x64。依赖清单见 [直接依赖](../../evaluation/dependencies/shot-baselines.in) 和 [Windows x64 wheel 锁](../../evaluation/dependencies/shot-baselines-win-amd64.lock)。

```powershell
$env:UV_CACHE_DIR = "$PWD/.tools/uv-cache-shot"
& .tools/bin/uv.exe venv .tools/shot-baseline-venv --python .venv/Scripts/python.exe --seed
$shotPython = ".tools/shot-baseline-venv/Scripts/python.exe"
$shotLock = "evaluation/dependencies/shot-baselines-win-amd64.lock"
& $shotPython -m pip download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r $shotLock -d .tools/shot-baseline-wheels
& $shotPython -m pip install --no-index --find-links .tools/shot-baseline-wheels --only-binary=:all: --require-hashes -r $shotLock
& $shotPython -m pip check
```

锁收录 PyPI 发布记录中实际下载的 13 个 wheel，逐个校验 SHA-256。PySceneDetect 使用设计指定的 `scenedetect==0.7.3`。它直接依赖 `opencv-python`，环境中仅安装这一个 OpenCV CPU wheel。Python 3.12.16 x64 下已导入并核对 `ContentDetector.process_frame` 和 `FrameTimecode` 签名。OpenCV 色彩运算和 SciPy 稀疏匹配通过导入冒烟。外部检测器的 VFR 映射留待已规划的后续适配验收。 [PySceneDetect 0.7.3 发布信息](https://pypi.org/project/scenedetect/0.7.3/) · [OpenCV wheel 说明](https://pypi.org/project/opencv-python/5.1.0.95/)

| 依赖 | 项目或 wheel 许可概况 |
| --- | --- |
| NumPy 2.5.5 | BSD-3-Clause，wheel 元数据另列 0BSD、MIT、Zlib、CC0-1.0 |
| OpenCV 5.1.0.95 | OpenCV Apache-2.0，wheel 另有第三方许可和通告，包括 FFmpeg 相关条款 |
| SciPy 1.18.1 | 项目 BSD-3-Clause，Windows wheel 含随包第三方许可，如 OpenBLAS 与运行库 |
| PySceneDetect 0.7.3、Click、Colorama | BSD 系列，PySceneDetect 与 Click 为 BSD-3-Clause |
| Pydantic、pydantic-core、annotated-types、platformdirs、typing-inspection | MIT |
| tqdm、typing-extensions | tqdm 随包列 MPL-2.0 与 MIT，typing-extensions 为 PSF-2.0 |

验收包中的 `wheel-provenance.json` 保存各文件的来源、版本、许可证元数据、许可文件名和 `Requires-Dist`。本阶段许可核对覆盖项目内部开发、安装和验证，外部再分发需按每个 wheel 的完整通告单独审查。锁定的独立 FFmpeg 9.1 继续按 Phase 02 的 GPLv3 内部验证边界使用。

## CLI

```powershell
$env:PYTHONPATH = "$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& $shotPython -B -m coframe_evaluation.shot_baselines.cli --help
& $shotPython -B -m coframe_evaluation.shot_baselines.cli --split validation --asset syn-camera-pan
& $shotPython -B -m coframe_evaluation.shot_baselines.cli --split train --split validation --run-id development-check
```

默认只运行 train 的合成素材。重复使用 `--split` 选择 validation，使用 `--allow-public` 显式纳入权利已接受且属于开发划分的公开素材。当前输入范围为受控合成和批准的公开素材。盲测和私人素材请求在访问媒体前拒绝。检测进程只打开清单、划分、索引、冻结配置和合法媒体，三项停办端点继续遵循原冻结排除记录。

输出位于 `.tools/shot-baseline-runs/<run-id>/`。运行目录在全部制品写完后一次重命名发布。单个素材失败后继续处理其余素材，失败者只保留资产结果和错误代码。成功素材保留逐帧核验证据。退出码 0 表示所有素材解码成功，1 表示部分失败或取消，2 表示输入或启动参数非法。

| 文件 | 内容 |
| --- | --- |
| `run-manifest.json` | 代码、输入、配置、设备和 FFmpeg 锁身份。消费者明确标记为帧计数和像素摘要测试 |
| `asset-results.jsonl` | 逐素材状态、输入哈希、帧数、耗时、像素摘要与错误原因 |
| `detections.jsonl` | 空发布文件，保留后续检测契约 |
| `failure-report.json` | 失败、取消及后续未运行素材 |
| `frame-audit/*.jsonl` | 通过整段验证后的帧身份、显示预处理与像素摘要 |

状态包括 `DECODE_SUCCESS`、`INPUT_UNSUPPORTED`、`INPUT_VALIDATION_FAILED`、`DECODE_FAILED`、`CANCELLED` 和 `NOT_RUN`。帧契约及媒体处理边界见 [精确帧输入](../algorithms/phase-03/shot-frame-input.md)。
