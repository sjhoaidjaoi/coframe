# CoFrame Phase 03.1.0 R4–R7 修复与验收记录

2026-12-03（Asia/Shanghai）。起始 HEAD 为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。
本轮评审材料和实跑产物保存在本机 `.tools/phase-03-1-0-r4-r7/`。

## R4 原始素材与帧缓存完整性

帧索引内存命中、磁盘命中和精确 PNG 预览统一在操作入口对当前源视频执行完整 SHA-256 校验。
源文件缺失或摘要与登记值不符时，服务端返回可识别的错误码。重建索引和冷解码会在媒体工具完成后重新验算源文件，随后才发布派生缓存。
文件标识用于检测同一次操作内的变化，缓存命中仍需读取并哈希完整文件。

索引 JSONL 和共享 manifest 的读验与写入由索引目录的跨进程文件锁串行化。
同一素材的 PNG 和旁车元数据通过该素材预览目录的文件锁串行化。每次写入使用独占的同目录暂存文件并原子替换单个目标。
若进程在两个文件更新之间异常退出，下一次冷读会验证索引和 manifest 或 PNG 和旁车的绑定，随后重建不完整的缓存。
同一套缓存目录需要由采用该锁协议的进程共同使用。FFmpeg 以路径打开原件，校验覆盖操作前后可观察的状态，原件仍按数据集约定保持只读。

在本机对三段完整文件各重复 SHA-256 校验七次，文件已被预读。明细见 `source-sha256-benchmark.json`。

| 样本 | 字节 | 单次完整校验中位数 |
| --- | ---: | ---: |
| 最小样本 | 6,736 | 0.369 ms |
| 中位大小样本 | 3,359,655 | 2.141 ms |
| 最大样本 | 447,310,423 | 229.772 ms |

因此，每次逻辑帧查询或预览执行一次入口哈希，并将服务端查帧和预览合并在同一校验范围。
冷重建与冷解码承担第二次完整读盘。最长文件的完整读取会增加约 230 ms 的实测预读开销，冷盘和其他设备的耗时仍待测。

新增七项测试，覆盖冷读与两级缓存命中时换片、保留大小和修改时间的内容变化、重建过程换片，以及三个独立进程共享两个索引和同一帧预览。

## R5 缺失 PTS 的媒体审计

审计逐行统计 FFprobe 返回的全部显示帧，分别统计原始或最佳估计 PTS 缺失的帧和存在非法字段的帧。
缺失字段或 `N/A` 返回 `MISSING_PTS`。空序列、畸形帧行、非整数、重复或倒序返回 `INVALID_PTS`。
同一帧缺失一个字段且另一个字段非法时两个计数均保留，错误码为 `INVALID_PTS`。
PTS 不完整时，报告保留显示帧总数，帧间隔字段留空，cadence 为 `UNKNOWN`。
完整且递增的非等间隔序列仍可判为 VFR。R1 精确定位继续使用原始 PTS 和有理时基。
新的 `coframe.shot-probe/v2` 行带覆盖计数，历史 v1 行仍可读取，覆盖计数为未知。

新增 11 项断言案例，覆盖部分帧缺字段、`N/A`、非整数、混合异常、畸形行、空序列、重复、倒序和正常 VFR。
锁定 FFmpeg/FFprobe 9.1 重新审计并完整解码了 27 段正式真实及公开素材，27 段通过。
共审计 123,076 个显示帧，22 段 CFR、5 段 VFR，缺失和非法 PTS 计数均为 0。
原始审计文件保留，结果写入本轮 `fresh-media-pts-audit.json`。

## R6 自动化验收门禁

门禁读取 pytest 汇总，记录通过、失败、跳过和错误。Python 完整回归合并普通测试和必需 MySQL 测试的状态。
有跳过或未运行时为 `PARTIAL`，测试或强制检查失败时为 `FAIL`，全部执行且通过时为 `PASS`。
退出码依次为 2、1、0。另行启动 Node.js 执行十项竞态测试，并核对 Node 的 JSON 结果。
暂存区必须为空，路径门禁读取未暂存、已暂存和未跟踪文件的实际列表。敏感扫描记录文件名与位置，发现内容留在原文件中。
每轮以独立目录写入命令、完整 stdout、stderr、退出码、耗时和结构化汇总。

新增八项门禁测试，覆盖 Windows pytest 汇总换行、计数、跳过和未运行，以及 Git 命令本身成功却存在越界文件、暂存项或敏感内容。
首轮既有 MySQL 测试库包含 Phase 02.4 历史任务，迁移的回滚保护拒绝清空操作。
首轮 MySQL 的实际结果为 5 项通过、22 项 setup errors，失败记录保存在 `automation-integration-1/`。
该轮也暴露了 Windows 双回车换行解析问题，解析修正后从独立的空白本机 MySQL 实例重新验收。
第一次隔离库回归的 27 项 MySQL 测试均通过。该轮的进程级数据库变量干扰了一项 dotenv 用例，文档检查也遇到 PowerShell 模块加载失败。
两项记录保存在 `automation-final/`。隔离连接改用临时测试配置后，普通回归通过。
对同一验收环境中的两个 PowerShell 执行器进行了实测，`pwsh` 可加载文档检查使用的 `Get-FileHash`，门禁优先使用该执行器。
最终命令和逐项结果见 `automation-confirmed/automated_checks.json`。
最终门禁的 19 条命令均退出 0。Phase 03.1.0 定向测试通过 72 项，普通 Python 回归通过 168 项，
隔离 MySQL 回归通过 27 项，数据集检查通过 16 项，Node 竞态测试通过 10 项。
另行禁用 MySQL 做了跳过验证，pytest 明确报告 27 项跳过。新增用例的完整标识见 `test-inventory.json`。

## R7 真实 Chromium

Playwright 1.58.0 仅列入可选开发依赖组 `browser`。锁定的 Playwright 为 Apache-2.0，
其开发依赖 pyee 为 MIT，greenlet 为 MIT 和 PSF-2.0。Windows Python 3.12 安装和 Chromium 启动均实际执行成功。

Chromium 145.0.7632.6 启动真实回环标注页，用已登记授权的公开 CFR、VFR 和备用素材实际解码了 HTMLVideoElement。
用 Playwright 鼠标拖动 Chromium 原生进度条。重复 `pause` 和 `seeked` 均由实际播放、暂停和 seek 操作产生。
乱序场景使用两条真实后端响应，仅在该用例中允许旧请求忽略取消并排在新响应之后交付。
独立的取消场景保留默认 AbortSignal，并断言 Chromium 记录旧请求为 `net::ERR_ABORTED`。
VFR 相邻三帧的原始 PTS 为 0、17、33，时基 1/1000，相邻 PNG 摘要不同。

| 场景 | 结果 |
| --- | --- |
| 正常前进和后退 | PASS |
| 快速连续逐帧 | PASS |
| 播放期间逐帧 | PASS |
| 原生进度条拖动 | PASS |
| 重复 pause 和 seeked 合并 | PASS |
| 两条响应乱序 | PASS |
| 快速切换素材 | PASS |
| 旧请求取消后新请求显示 | PASS |
| 页面帧号、PTS 和 PNG 与后端一致 | PASS |
| VFR 相邻显示帧区分 | PASS |

浏览器版本、每项截图、真实媒体事件、请求与异常日志见 `chromium-final/`。
首次通过的十场景、Range 请求因素材切换中止时的服务端日志和截图保留在 `chromium-attempt-1/`。
本轮验证使用本机 Chromium，真实标注员操作及其他浏览器待复核。

## 数据完整性与 Git 审计

用完整哈希对照 52 项正式源文件与登记值，逐项比对本轮前后的 21 个保护文件摘要。
覆盖许可登记、授权、数据清单、冻结划分、标注工作包和参考标签。
结果见 `data-integrity.json`，基线见 `integrity-before.json`。
阶段范围、空暂存区、敏感扫描记录和本轮文件清单见 `automation-confirmed/git-audit.json` 与 `changed-files.txt`。

本轮修改了 `frames.py`、`jsonio.py`、`media.py`、`models.py`、`toolchain.py`、`validation.py`、`viewer.py`，
入口 `scripts/check_phase0310.ps1` 与 `scripts/run_phase0310_checks.py`，开发依赖的 `pyproject.toml` 和 `uv.lock`，
以及 `tests/test_frame_index.py`、`tests/test_shot_dataset.py`。新增 `tests/test_phase0310_checks.py`、
`tests/viewer_chromium_e2e.py` 和本报告。

## 复跑命令

以下命令从仓库根目录运行。输出目录使用新的名称可保留既往证据。

```powershell
.tools/bin/uv.exe sync --locked --group browser
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.tools/playwright-browsers'
.venv/Scripts/python.exe -m playwright install chromium
.venv/Scripts/python.exe tests/viewer_chromium_e2e.py --output .tools/phase-03-1-0-r4-r7/chromium-rerun
.venv/Scripts/python.exe .tools/phase-03-1-0-r4-r7/run_isolated_mysql.py .tools/phase-03-1-0-r4-r7/mysql-rerun .tools/phase-03-1-0-r4-r7/automation-rerun
.venv/Scripts/python.exe .tools/phase-03-1-0-r4-r7/measure_integrity.py benchmark
.venv/Scripts/python.exe .tools/phase-03-1-0-r4-r7/measure_integrity.py pts-audit
.venv/Scripts/python.exe .tools/phase-03-1-0-r4-r7/measure_integrity.py after
.venv/Scripts/python.exe .tools/phase-03-1-0-r4-r7/seal_evidence.py
```

门禁直接入口为 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_phase0310.ps1`。
已有隔离测试库为空时可传入 `-Integration` 使用现有 `.env.test`。
完整命令与各子命令的退出码见自动化汇总。证据文件和本轮源码摘要见本机 `SHA256SUMS`。

## 阶段状态

```text
R4_SOURCE_CACHE_INTEGRITY=PASS
R5_MISSING_PTS_VALIDATION=PASS
R6_AUTOMATION_GATE=PASS
R7_CHROMIUM_E2E=PASS
PHASE_03_1_0_STATUS=PARTIAL
```

等待负责人复核。Phase 03.1.1 保持未启动。Git 暂存区为空，HEAD 保持为本轮起始值。
