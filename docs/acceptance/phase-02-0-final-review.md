# CoFrame Phase 02.0 最终验收收尾报告

## 1. 最终建议状态

```text
TOOLCHAIN_STATUS=PASS
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_0_STATUS=PASS
PHASE_02_1_GATE=AUTHORIZED
REMOTE_CI_STATUS=NOT_RUN
```

项目负责人发送 Phase 02.1 正式研发指令，已正式批准 Phase 02.0 验收结束并授权进入 Phase 02.1。该归档不把 Phase 02.1 的建议验收结果预设为 PASS。

> 本报告保留 Phase 02.0 历史只读媒体审计状态。Phase 02.1 正式导入使用逐文件授权 manifest；当前真实导入状态以 [Phase 02.1 验收报告](phase-02-1-report.md)为准。

## 2. 本轮确认的授权与来源

| 项目 | 负责人确认结果 | 记录状态 |
| --- | --- | --- |
| 设备映射 | 三台独立物理手机，对应匿名目录 A/B/C | CONFIRMED |
| A/B 文件来源 | 负责人确认原始文件 | CONFIRMED |
| 拍摄者授权 | 未逐文件明确，未知素材必须排除 | PARTIAL / PER-ASSET REQUIRED |
| 参与者同意 | 已获得内部测试同意 | GRANTED |
| 内部研发使用 | 已获得内部研发及测试授权 | GRANTED |
| 公开展示 | 未授权；明确要求不擅自公开 | NOT_GRANTED_IN_THIS_RECORD |
| 公开数据集分发 | 未授权；明确要求不上传外部服务、不提交 Git | NOT_GRANTED_IN_THIS_RECORD |
| 保留期限 | 项目研发及竞赛结束后 30 天，授权撤回时提前停止 | CONFIRMED |

本阶段只依赖合法的内部研发与测试使用范围。没有把内部授权扩大为公开展示或公开数据集授权。

设备标签 `Phone_A/B/C` 仅用于匿名映射，不包含或伪造型号、序列号或账号身份。`extra/d74...` 长视频未被负责人映射到具体 A/B/C 设备，登记为 `UNMAPPED`。

## 3. 真实素材扫描

扫描根目录：

```text
C:\Users\wangiii\Desktop\coframe-test-media
```

结果：

| 项 | 结果 |
| --- | ---: |
| 物理文件数 | 9 |
| SHA-256 唯一文件数 | 7 |
| 扩展名 | `.mp4` × 9 |
| 物理总大小 | 33,526,005 bytes |
| 唯一文件总大小 | 26,740,303 bytes |
| manifest 中授权处理文件 | 9 |
| manifest 外文件 | 0 |
| 匿名设备 | A、B、C，以及 1 个未映射长视频 |

重复文件仍为 `extra/a151...`、`extra/f719...` 与 `Phone_A/` 对应文件的字节副本，不重复计入唯一覆盖。

原始文件在审计前后 SHA-256 与大小均未变化。没有修改、转码、移动、删除或上传任何真实素材。

## 4. 新增长视频验证

新增长视频标识：`REAL-EXTRA-01`。

| 属性 | 实际值 |
| --- | --- |
| 大小 | 9,722,198 bytes |
| SHA-256 | `15cdac0a3176d879e7b358e8e8d6c048a83739dcef5ef13216970707767544ef` |
| 容器 | MP4 |
| 视频编码 | H.264 High |
| 音频编码 | AAC |
| 编码分辨率 | **1280×720** |
| 显示分辨率 | 1280×720，横屏 |
| 容器/视频/音频时长 | 61.463220 / 61.433333 / 61.463220 秒 |
| 帧数 | 1843 |
| avg/r 帧率 | 30 / 30 fps |
| 实际帧间隔 | 0.033333—0.033334 秒，无显著异常 |
| CFR/VFR | 严格 CFR |
| 视频 time_base | 1/90000 |
| 音频 time_base | 1/44100 |
| PTS | 0.0—61.400000 秒 |
| DTS | -0.100000—61.300000 秒，负起点来自 B 帧重排 |
| Pixel/位深 | yuv420p / 8-bit |
| 色彩 | BT.709 / BT.709 / BT.709，SDR |
| 音频 | AAC、44.1kHz、单声道 |
| 设备映射 | UNMAPPED |
| 原始状态 | UNKNOWN |
| 视频完整解码 | 退出码 0，481ms |
| 音频完整解码 | 退出码 0，102ms |
| 分析前后哈希一致 | PASS |

### 1080p 差异

负责人已确认接受新增长视频实际为 **1280×720**，不要求重新采集。本报告按实际文件记录，不把 1080p 标记为已覆盖。

该差异不阻断 Phase 02.1 的基础导入验证，但 1080p 场景继续留在 Phase 02.4 完整媒体引擎验收中。

## 5. 七个唯一素材汇总

| 素材 | 容器/编码 | 编码→显示 | 方向/旋转 | Cadence | 色彩 | 音频 | 完整解码 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REAL-PHONE_A-01 | MP4/H.264 | 1280×720→720×1280 | 竖屏/-90° | 名义 CFR* | UNKNOWN | AAC 48k 2ch | PASS |
| REAL-PHONE_A-02 | MP4/H.264 | 1280×720→1280×720 | 横屏/0° | 名义 CFR* | UNKNOWN | AAC 48k 2ch | PASS |
| REAL-PHONE_B-01 | MP4/H.264 | 1280×720→1280×720 | 横屏/0° | VFR | UNKNOWN | AAC 48k 2ch | PASS |
| REAL-PHONE_B-02 | MP4/H.264 | 1280×720→720×1280 | 竖屏/-90° | 名义 CFR* | UNKNOWN | AAC 48k 2ch | PASS |
| REAL-PHONE_C-01 | MP4/HEVC | 720×1280→720×1280 | 竖屏/0° | VFR | SDR BT.709 | AAC 44.1k mono | PASS |
| REAL-PHONE_C-02 | MP4/HEVC | 1280×720→1280×720 | 横屏/0° | VFR | SDR BT.709 | AAC 44.1k stereo | PASS |
| REAL-EXTRA-01 | MP4/H.264 | 1280×720→1280×720 | 横屏/0° | 严格 CFR | SDR BT.709 | AAC 44.1k mono | PASS |

`*` 名义 CFR 的原始首部包含约 11µs 的极小帧间隔，排除该预卷/重复时间戳后剩余间隔稳定。它不冒充严格 CFR。严格 CFR 由新增 `REAL-EXTRA-01` 真实覆盖。

所有唯一素材视频流退出码 0，所有现有音轨退出码 0，无超时、无解码错误。

## 6. 更新后的完整兼容性矩阵

| 场景 | 更新状态 | 证据/后移阶段 |
| --- | --- | --- |
| H.264 | PASS | 5 个唯一真实文件（含新增长视频） |
| HEVC | PASS | 2 个唯一真实文件 |
| MP4 | PASS | 7 个唯一真实文件 |
| MOV | NOT_COVERED | Phase 02.4 前补充真实 MOV |
| 横屏 | PASS | 4 个唯一文件 |
| 竖屏 | PASS | 3 个唯一文件 |
| Rotation/Display Matrix | PASS | 2 个 -90° 样本 |
| 严格 CFR | PASS | 新增 61.46 秒、1843 帧样本，实际帧间隔稳定 |
| VFR | PASS | 3 个唯一文件实测非恒定帧间隔 |
| SDR | PASS | 3 个唯一文件明确 BT.709/8-bit |
| HDR | NOT_COVERED | Phase 02.2 做支持/限制/拒绝策略 |
| 有音频 | PASS | 7 个唯一文件均有 AAC |
| 无音频 | NOT_COVERED | Phase 02.1/02.2 增加测试，可用明确派生样本 |
| 三台独立设备 | PASS | 负责人确认 A/B/C；仅目录匿名映射 |
| 原始手机文件 | PARTIAL | A/B 由负责人确认原始；C 与 extra 原始状态 UNKNOWN |
| 不同编码分辨率 | NOT_COVERED | 只有 1280×720/720×1280；1080p 未实测 |
| 1—3 分钟长视频 | PASS（基础） | 新增 61.46 秒真实长视频完整解码 |
| 正式引擎输出兼容 | NOT_IMPLEMENTED | 不属于 Phase 02.0 |

## 7. 阶段门禁拆分

项目负责人已批准将验收集拆成：

- Phase 02.1 启动基础条件；
- Phase 02.4 完整媒体引擎兼容条件；
- Phase 04 跨设备对齐数据条件。

决策记录：[ADR-007](../adr/007-phase-02-acceptance-gates.md)。

### Phase 02.1 启动条件核对

| 条件 | 证据 | 状态 |
| --- | --- | --- |
| 工具链锁定 PASS | FFmpeg/FFprobe 9.1 哈希、能力和 smoke | PASS |
| 合成 smoke PASS | 25 命令、18 断言 | PASS |
| Python/MySQL/Android 回归 | 已由独立审核确认；本轮不动相关工具链 | PASS |
| 来源明确内研授权 | A/B/C 独立设备、内部研发/测试授权 | PASS |
| 可完成真实导入探测 | 7 个唯一文件真实 FFprobe | PASS |
| 授权素材完整解码 | 7 个视频 + 7 个现有音轨退出码 0 | PASS |
| 至少一个原始相机视频 | A/B 负责人确认原始并通过完整解码 | PASS |
| 存储/配额/隔离 | `media_data/` 与 `media_data_test/` 分离，20 GiB/10 GiB 已记录 | PASS |
| FFmpeg 仅内研 | GPLv3 限制及不公开分发已记录 | PASS |
| 验收/授权记录 | 本报告和 manifest 可审计；正式阶段确认待负责人 | READY |

结论：Phase 02.0 已正式 PASS，Phase 02.1 已获准启动。Phase 02.1 内的真实素材授权门禁另行按 manifest 逐文件执行。

### 后续阶段必做

| 场景 | 负责阶段 | 完成条件 |
| --- | --- | --- |
| 真实 MOV | Phase 02.4 前 | 真实手机 MOV 实际探测、解码、裁剪/拼接回归 |
| HDR 策略 | Phase 02.2 | 明确定义支持、限制或拒绝，不得静默错转 SDR |
| 无音轨 | Phase 02.1/02.2 | 合成或明确派生无音轨 + 可用时真实无音轨 |
| 1080p/多分辨率 | Phase 02.4 | 1920×1080 和至少一种不同真实分辨率 |
| 长视频性能/取消 | Phase 02.4 | 1—3 分钟素材的代理、取消、重试、磁盘/CPU 记录 |
| 跨设备时间可信度 | Phase 04 | 稳定设备映射、可靠时间参考、多设备同活动证据 |

## 8. 可复现审计工具

工具已从 Git 忽略的一次性脚本整理为：

- `scripts/media_audit/audit_media.py`
- `scripts/media_audit/audit_media.ps1`
- `scripts/media_audit/README.md`
- `tests/test_media_audit.py`

特性：

- 媒体根、manifest、输出均通过参数传入；
- 不硬编码私人绝对路径；
- 从工具锁读取并验证 FFmpeg/FFprobe；
- 只处理 manifest 中 `authorized_internal_use=true` 的文件；
- manifest 外文件不哈希、不探测、不解码；
- 区分 `AUTHORIZED_REAL/SYNTHETIC/DERIVED`；
- 输出必须位于媒体根之外，且拒绝覆盖已有审计记录；
- Windows PowerShell 5.1 wrapper 已实际运行；
- 不调用 shell 拼接 FFmpeg 命令，不实现正式媒体 Runner。

本轮运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts/media_audit/audit_media.ps1 `
  -MediaRoot "C:\Users\wangiii\Desktop\coframe-test-media" `
  -Manifest ".tools/real-media-audit/manifest-authorized.json" `
  -Output ".tools/real-media-audit/phase-02-0-authorized-20261201T112142Z.json"
```

退出码：0。

审计结果：

- 9 个物理文件、9 个 manifest 文件；
- 7 个唯一哈希；
- 0 个 manifest 外文件；
- 35 个 FFprobe/FFmpeg 命令；
- 所有命令退出码 0；
- 7 个视频完整解码、7 个现有音频完整解码；
- 7 个分析前后哈希全部一致；
- 无超时、无解码 stderr。

参数安全测试：

- 缺少 `-MediaRoot`：预期退出码 1，未运行；
- 输出路径位于真实媒体根内：预期退出码 1，未创建输出文件。

工具单元测试：10 passed。包含真实 MySQL 的完整 Python 回归为 32 passed、0 skipped、1 warning，退出码 0；原有 22 项未被破坏。

工程回归：

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\mypy.exe
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_backend_tests.ps1 -Integration
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test_powershell51.ps1
```

- Ruff：PASS；
- Mypy strict：PASS，23 source files；
- Pytest + 真实 MySQL：32 passed、0 failed、0 skipped、1 warning；
- PowerShell 5.1：16 scripts parsed，0 syntax errors；
- 唯一 warning 仍是既有 Starlette TestClient/httpx2 迁移提示，未升级依赖。

## 9. 历史与当前审计记录

- 首轮 6 个唯一文件报告保留在 [phase-02-0-real-media-report.md](phase-02-0-real-media-report.md)；
- 最终补充运行使用新的时间戳输出，不覆盖旧报告或新输出文件；
- 本地审计 JSON 位于 Git 忽略的 `.tools/real-media-audit/`，不提交；
- 真实媒体目录位于仓库外，不提交；
- manifest 仅含相对路径和非敏感授权状态。

## 10. 风险与限制

- 拍摄者授权未逐文件明确，Phase 02.1 必须排除；
- 保留期限已确认为研发及竞赛结束后 30 天或撤回时提前停止；
- C 与 extra 原始状态为 `UNKNOWN`；只有 A/B 由负责人明确确认原始；
- 新增长视频实际为 720p，不是 1080p；
- MOV、HDR、无音轨和不同编码分辨率仍未覆盖；
- A/B 的 `Lavf58.20.100` 仅作为封装/处理线索，不能单独证明重编码；负责人已确认原始文件；
- 完整解码不等于正式媒体 Runner、API、Worker 或导出链路已经验证；
- 授权真实基线 PASS 不等于完整媒体矩阵 PASS。

## 11. Git 与敏感信息

- 不包含真实媒体、原始审计 JSON 或公开下载链接；
- `git diff --check`：退出码 0；
- 118 个原需求 ID 保留；
- 当前分支 `main`，无远程仓库，未 push；
- 远程 CI：`NOT_RUN`；
- 提交前工作区：26 个已跟踪修改、16 个新文件，均属于 Phase 02.0；
- 只有全部本地静态、单元、真实媒体和敏感信息检查完成后，才允许准备本地归档提交；
- 不包含用户其他无关文件。

## 12. 最终建议

Phase 02.0 建议状态为 **`PASS_CANDIDATE`**。

项目负责人已正式批准 Phase 02.0 PASS 并授权进入 Phase 02.1。Phase 02.1 的逐文件拍摄者授权门禁另行执行。
