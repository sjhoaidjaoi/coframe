# CoFrame Phase 02.2 验收报告

## 1. 状态与边界

```text
PHASE_02_1_STATUS=PASS
PHASE_02_2_ENGINEERING_STATUS=PASS
PHASE_02_2_REAL_ENGINEERING_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_2_SUGGESTED_STATUS=PASS_CANDIDATE
PHASE_02_2_STATUS=PASS
OWNER_FORMAL_ACCEPTANCE=PERFORMED
PHASE_02_3_GATE=AUTHORIZED
REMOTE_CI_STATUS=NOT_RUN
```

本报告记录 2026-12-02 对 Phase 02.2 缩略图与代理视频引擎的真实开发、自动化与手动技术验证。负责人已完成实际功能验收并正式确认 Phase 02.2 `PASS`；此前技术自检的 `PASS_CANDIDATE` 作为历史状态保留。负责人随后单独授权进入 Phase 02.3。

本阶段只实现本机同步缩略图、指定时间画面提取、CPU 代理、派生存储/缓存/MySQL/API/CLI 和验证。未实现裁剪、拼接、成片 MP4 导出、异步媒体 Worker、语义关键帧、镜头质量评价或四项核心算法。

### 负责人正式验收记录

负责人实际执行 Git 与功能检查，确认：

1. 横屏及竖屏缩略图正常；
2. 派生媒体列表和详情 API 正常；
3. A-01 代理视频实际播放通过；
4. CLI 缓存命中及一致性检查通过；
5. 61 秒长视频时长正常；
6. 长视频拖动至 30 秒和 50 秒后均可继续播放；
7. 长视频声音、画面方向及比例正常；
8. Git 历史及 Phase 02.1 归档检查通过。

负责人同时确认最终 Python/真实 MySQL 回归为 `104 passed, 0 failed, 0 skipped`，Android JVM 为 `5 passed`，Ruff lint、Ruff format 和 Mypy strict 通过，开发库与测试库均为 `0003_phase022`。真实媒体数据为 7 个原件、28 张缩略图、7 个 Proxy 360、35 个派生对象和 35 次缓存复用；35 次 Range 读取返回 HTTP 206，7 个原件 SHA-256 未变化。

## 2. Phase 02.1 正式归档

Phase 02.1 本地归档提交为 `a69792f Archive Phase 02.1 authorized media import and owner acceptance`。负责人已在端口 18721 的独立验收域手动查询 7 个 `READY/FULLY_VALIDATED` 素材，并正式确认 PASS；Phase 02.2 随后单独授权。

归档报告明确区分：

- 历史自动化测试；
- Codex 本地真实集成测试；
- 负责人手动 API 验收；
- 早期拍摄者授权 `BLOCKED` 历史；
- 负责人补齐授权后的正式 PASS。

原有 89 项 Python/真实 MySQL 回归在归档阶段保持通过。归档后 Ruff 格式问题已整理，本轮最终回归扩大到 104 项并全部通过。8000 端口默认域为空是 scope 隔离，不是数据丢失；本阶段沿用正确的真实验收域，没有重新导入全部素材。

## 3. 实际实现

### 缩略图

- 使用真实 FFmpeg 解码和 JPEG 输出；
- 默认时刻为视频时长 10%，上限 3 秒；
- 支持多个相对微秒时刻，每次最多 100 个；
- 选择目标时刻已显示的最后一帧；
- 支持 `0/90/-90/180/270` 方向及 Display Matrix 一致性检查；
- 自动旋转一次，按 SAR 计算显示比例，保持宽高比，不放大；
- 默认长边 480、JPEG qscale 3、最大像素 2,073,600；
- 输出重新 FFprobe 并完整解码；
- 保存请求/实际时间、误差、PTS、时基、尺寸、大小和 SHA-256；
- 相同 Profile 可缓存复用。

### 代理视频

- CPU `libx264`，MP4、`yuv420p`、`+faststart`；
- Proxy 360 默认长边 640，Proxy 540 使用 `--long-edge 960`；
- 保留显示 PTS，使用 `VFR_PASSTHROUGH` 时间策略；
- 旋转后输出 `0°`，去除再次旋转风险；
- 有音轨时选首个单声道/双声道流，AAC 48 kHz，保留真实声道数；
- 无音轨时不生成假音轨；
- 使用 FFprobe、全流解码、逐帧相对 PTS 和音画起止检查发布；
- 正式渲染未来仍使用原件，不把代理当作高质量成片源。

### 存储、数据库和接口

- 复用 Phase 02.1 的 media scope、授权 manifest、Runner、Probe、Validation 和 Storage；
- 使用 `thumbnails/`、`proxies/`、`temp/`；
- 缓存身份包含原件 SHA-256、Profile、引擎版本和 FFmpeg 版本；
- 同存储域 advisory lock、原素材行锁、暂存、fsync、SHA-256、硬链接和 MySQL 事务；
- `0003_phase022` 新增 `media_derivatives` 与可选 `media_assets.derivative_expires_at`；
- 唯一约束 `(asset_id, cache_hash)`；
- 查询和缓存命中均重验 scope、授权、原件摘要和派生文件；
- 提供同步 CLI、派生列表/详情/Range content API；
- 生产环境默认关闭媒体读取，测试环境需显式开启，且只接受回环请求。

## 4. 派生架构与状态机

Original 是 `READY/FULLY_VALIDATED` 的不可变原始素材。Derivative 通过 `asset_id` 关联 Original；Thumbnail 是 JPEG 单帧，Proxy 是供预览的 MP4。Profile 是 `coframe.derivative-profile/v1`；DerivativeRecord 是 `coframe.derivative/v1`。

```text
REQUESTED
  -> GENERATING
  -> VALIDATED
  -> PUBLISHED
  -> CACHE_HIT

REJECTED / TIMEOUT / FAILED_COMPENSATED
```

数据库只登记发布成功且完整验证的对象。失败暂存文件清理；数据库提交结果不确定时，可能留下可检测孤立文件，只读一致性检查报告，不静默删除或报告成功。

完整决策见 [ADR-009](../adr/009-derivative-time-and-colour.md)。

## 5. 数据契约

`DerivativeProfile` 包含版本、类型、长边、质量、线程、可选时刻和最大像素数。代理拒绝单帧时刻；JPEG qscale 限制为 1—31。

`DerivativeRecord` 强制：

- `kind` 与 Profile 类型一致；
- `kind` 与 Result 类型一致；
- 缩略图 Profile 指定时刻等于 Result 请求时刻；
- 结果必须为 `FULLY_VALIDATED`；
- SHA-256 为 64 位小写十六进制。

`ProxyResult.mapping` 保存两端首显示 PTS、有理数时间基、输入/输出时长、时长差、帧数、首/中/末及最大相对时间误差，以及音频相对起止偏差。定义见 `contracts/src/coframe_contracts/derivative.py`。

## 6. 旋转、比例和方向

使用带时间及方向标记的合成素材测试实际像素，不只检查元数据：

| 输入方向 | 输出 | 结果 |
| --- | --- | --- |
| 0° | 显示方向不变 | PASS |
| 90° | 单次自动旋转，无二次旋转 | PASS |
| -90° | 竖屏显示 | PASS |
| 180° | 倒转归一化 | PASS |
| 270° | 规范化为 -90° 后输出 | PASS |

合成内容方向比对通过。真实两个 -90° 素材的 `1280×720` 编码画面均输出约 `360×640` 竖屏代理，旋转元数据为 0；Android 播放器不会再次旋转。非方形像素、奇数尺寸、特殊比例和单帧短视频通过合成测试。

## 7. 真实媒体处理结果

验收域为 `phase-02-1-real-acceptance-20261202`，媒体根为 `.tools/phase-02-1-real-acceptance-20261202-media`。7 个唯一原件共生成 28 张缩略图和 7 个 Proxy 360，共 35 个派生对象。

| 素材 ID | 特征 | 缩略图 | 代理 |
| --- | --- | --- | --- |
| `01a23429-384e-7711-80d6-ef8e1fbf486a` | H.264、-90°、首部异常 | 270×480 | 360×640 |
| `01a23429-3f0e-7cb7-9313-24c0f338d398` | H.264、首部异常 | 480×270 | 640×360 |
| `01a23429-4583-7313-900d-0225c926c5eb` | H.264、VFR | 480×270 | 640×360 |
| `01a23429-4c47-7f1f-8dfe-26ab11647165` | H.264、-90°、首部异常 | 270×480 | 360×640 |
| `01a23429-53a4-7e6d-baa4-c5ae42f0e325` | HEVC、VFR、44.1 kHz 单声道 | 270×480 | 360×640 |
| `01a23429-5b94-7aa2-a1d4-c3cb85ccf388` | HEVC、VFR、44.1 kHz 双声道 | 480×270 | 640×360 |
| `01a23429-6e99-7bdf-bd0e-026ec6e38751` | H.264、严格 CFR、61.463220 秒 | 480×270 | 640×360 |

每个素材均生成默认封面和至少 3 个合法时间点，共 4 张。缩略图有符号误差的绝对范围为 `0—31610 µs`；这是相对首显示帧、选择目标前最近显示帧的明确结果，不是逐帧精确定位。

代表对象：

- A-01 默认缩略图：`01a23449-3908-7966-b149-387e05611c19`；
- A-01 Proxy 360：`01a23449-595c-74da-a4dc-5d1d15d14e81`；
- 长视频 Proxy 360：`01a2344a-7928-7c50-82cb-0e5f8ce18391`。

完整对象 ID 与结果见 `.tools/phase-02-2-acceptance/02-thumbnail-generation.json`、`04-proxy-generation.json`。该目录被 Git 忽略，不提交私人媒体或画面。

## 8. 时间映射结果

所有 7 个真实代理显示帧数量与原件相同，逐帧相对 PTS 最大误差为 `0 µs`；输入/输出视频时长差均为 `0 µs`。使用 `-copyts` 与 `VFR_PASSTHROUGH`，没有用 `frame_index / fps` 推算 VFR 时间。

| 类型 | 真实素材 | 验证 |
| --- | --- | --- |
| VFR | B-01、C-01、C-02 | 帧数及相对 PTS 逐帧一致 |
| 严格 CFR | 61.463220 秒长视频，1843 帧 | 帧数及相对 PTS 逐帧一致 |
| 名义 CFR + 首部异常 | A-01、A-02、B-02 | 保留首部时间结构，无丢帧/补帧 |

音视频相对起点误差均为 `0 µs`；最长视频的相对末端偏差为 `9 µs`，低于 `50000 µs` 门槛。无音轨合成素材与单声道合成素材也通过；单声道在代理中仍为单声道。

“容器时长接近”没有被当作映射证明。验证同时比较完整显示帧序列和抽取内容，内容对齐证据在 `06-content-alignment.json`。

## 9. 音频结果

- 4 个真实素材由 AAC 48 kHz 双声道输入生成 AAC 48 kHz 双声道代理；
- 2 个真实素材由 AAC 44.1 kHz 单声道输入生成 AAC 48 kHz 单声道代理；
- 1 个真实素材由 AAC 44.1 kHz 双声道输入生成 AAC 48 kHz 双声道代理；
- 无音轨合成视频生成无音轨代理，不判为无效；
- 不增加背景音乐、不增强响度、不降噪；
- 原始音频未修改；后续指纹/对齐仍应使用原件。

全部代理视频和现有音轨完整解码通过。

## 10. 色彩与 HDR 策略

- 3 个真实素材为明确 SDR BT.709；
- 4 个 H.264 真实素材保持 `UNKNOWN`，未伪造 BT.709；
- 已发布代理的 primaries/transfer/matrix 与对应源信令一致；
- UNKNOWN 的显示色彩依赖播放器解释，保真未经显示设备标定；
- 合成 PQ/HDR 标签素材对缩略图和代理均明确返回 `HDR_DERIVATIVE_UNSUPPORTED`；
- BT.2020 或超过 8 bit 返回 `WIDE_GAMUT_PREVIEW_UNSUPPORTED`；
- 不静默执行未经标定的 HDR→SDR tone-map。

合成 HDR 测试只证明限制机制，真实手机 HDR 仍为 `NOT_COVERED`。详细策略见 [媒体色彩说明](../development/media-colour-policy.md)。

## 11. 合成边界覆盖

| 场景 | 结果 |
| --- | --- |
| 1080p、不同分辨率、特殊比例 | PASS |
| MOV 输入 | PASS |
| 无音轨 | PASS |
| 严格 CFR / 不规则 VFR | PASS |
| 非零首帧 PTS / 首部异常 | PASS |
| 0/90/-90/180/270 和方向内容 | PASS |
| 非方形像素、奇数宽高、极短视频 | PASS |
| 中文及空格路径 | PASS |
| 非法负时刻/越界时刻/参数 | 明确拒绝 |
| 截断/损坏媒体 | 明确拒绝 |
| 配额、超时、事务失败 | 明确失败并补偿/报告 |
| 并发相同请求 | 单对象、单永久文件 |
| 派生文件损坏 | 一致性检查识别，读取/缓存拒绝 |
| 跨 media scope | 404，不允许错误共享 |
| 授权到期/撤回状态 | 生成和读取拒绝 |
| HTTP Range/越界 Range | 206/416 |

合成素材全部标记为 `SYNTHETIC`，没有冒充真实手机素材。

## 12. 存储、缓存、并发和事务

- 首次真实批量生成 35 个对象；每个相同请求复跑均 `cache_hit=true`；
- 35 次复跑均未增加永久文件；
- 35 个数据库记录与 35 个永久文件一一对应；
- 一致性检查：`consistent=true`、`invalid=0`、`orphans=0`、`skipped=0`；
- 两个并发相同代理请求只产生一个记录和一个永久文件；
- 唯一约束、外键和事务回滚通过真实 MySQL 测试；
- 人为提交失败留下 1 个可检测 orphan，未被标记成功，后续检查能报告；
- 文件损坏会检测 SHA-256/大小不符，不能继续缓存复用或 API 读取；
- 临时文件失败清理；不自动删除原始素材。

## 13. 原始素材保护

7 个原件在派生前后 SHA-256 完全一致：

- A-01 `d28401f91b308f9a40ecebaa55fea069b68841d027ad11b5714dbc9b662eaa54`
- A-02 `9b7dad2b6ed970017065edb848af83a98b286011d40e1ef3c9a6aee90d930af1`
- B-01 `e793238a9809a48836f94c5bbf32d3bddcc7a4931cce09c57c13be2f7a61147d`
- B-02 `86d4ea8ef549d35a4031451178044aefbe89bb7ad2ed956a54a32a28469cd886`
- C-01 `17c36115f0bbea13da7c7cecdeb6af7e84d174fa65623905efcac58d00be7e91`
- C-02 `36b66978a290d1bf66589765017505b8a8b7b54db916845b0d5f3336c0d5d55d`
- 长视频 `15cdac0a3176d879e7b358e8e8d6c048a83739dcef5ef13216970707767544ef`

`09-original-consistency.json` 同时显示 7 个数据库对象均为现存的 `COMMITTED` 文件，无缺失、无效或 orphan。

## 14. 数据库与实际数据

- MySQL 服务端：8.0.46；
- 开发库：`coframe_dev`，迁移 `0003_phase022 (head)`；
- 测试库：`coframe_test`，迁移 `0003_phase022 (head)`；
- 开发库真实 scope 中 7 个原件、35 个派生记录；
- 测试库完成 upgrade/downgrade/upgrade；
- 两库 `alembic check` 均为 `No new upgrade operations detected`；
- 迁移保留原有用户、Worker、媒体和授权数据。

迁移说明包含 DDL 元数据锁、备份、原件计数、授权截止时间和 rollback 拒绝条件。未重新初始化开发库。

## 15. API 与 CLI

只读 API：

- `GET /api/v1/media/{media_id}/derivatives`
- `GET /api/v1/media/{media_id}/derivatives/{derivative_id}`
- `GET /api/v1/media/{media_id}/derivatives/{derivative_id}/content`

真实 API 结果：

- 35/35 派生元数据返回 HTTP 200 并通过共同契约；
- 35/35 `Range: bytes=0-31` 返回 HTTP 206 和 32 字节；
- 越界 Range 返回 416；
- 其他 scope 读取返回 404；
- 测试 API 未显式开启时返回 403；
- 生产环境不开放这些本机媒体读取端点。

同步 CLI：

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-1-real-acceptance-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-1-real-acceptance-20261202-media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-1-acceptance-run/authorization-granted-20261202.json'
$mid = '01a23429-384e-7711-80d6-ef8e1fbf486a'
$py = '.venv/Scripts/python.exe'
& $py -m coframe_backend.media.derivative_cli thumbnail $mid
& $py -m coframe_backend.media.derivative_cli thumbnail $mid --time-us 0 8149000 14668200
& $py -m coframe_backend.media.derivative_cli proxy $mid
& $py -m coframe_backend.media.derivative_cli list $mid
& $py -m coframe_backend.media.derivative_cli check
```

CLI 不接受服务器任意路径或任意 FFmpeg 参数，只接受已持久化素材 ID 和有界 Profile。

## 16. 实际播放

使用本机回环 FastAPI 和无头 Chrome `HTMLVideoElement` 逐项验证 7 个真实代理：

- 全部加载元数据；
- 全部实际播放并产生视频帧；
- 全部 seek 到中点附近并继续产生帧；
- 输出宽高与派生记录一致；
- 代理 content 使用 HTTP 206 Range；
- 35 个派生元数据响应再次通过契约。

该结果证明当前本机 MP4/HTTP Range 可播放，不等同于 Android Media3 真机验收。Android 播放器页面不在本阶段范围。

## 17. 性能实测

测试机：Windows 11、AMD64 Family 25 Model 97；代理编码固定 2 线程，CPU 软件编码。单次小样本不构成生产基准。所有体积同时给出十进制 MB 与二进制 MiB，二者不再混用。

`12-performance.json` 的最终采样记录均来自对象已存在后的复跑，`initial_cache_hit=true`；其中 `operation_ms` 和 `cache_ms` 不能冒充首次编码或首次完整渲染耗时。正式对象内保存有创建时记录的编码与验证耗时，但没有同一批次首次生成的总墙钟时间。

| 证据类别 | 缩略图 | Proxy 360 | 边界说明 |
| --- | ---: | ---: | --- |
| 创建结果内记录的编码耗时 | 87—1551 ms | 752—2157 ms | 来自派生结果，不是最终缓存复跑 |
| 创建结果内记录的验证耗时 | 148—243 ms | 1112—2728 ms | FFprobe/内容与完整性检查，不含编码 |
| 已有缓存复用完整请求 | 198—204 ms | 200—218 ms | `08-cache-reuse.json`，35/35 命中 |
| 首次生成总墙钟 | `NOT_MEASURED` | `NOT_MEASURED` | 没有保留同批次首次调用总耗时 |
| 强制重新生成总墙钟 | `NOT_MEASURED` | `NOT_MEASURED` | 未做独立强制重建基准 |
| CPU 利用率 | `NOT_MEASURED` | `NOT_MEASURED` | 不采用工具 CPU 时间推算整个进程 CPU 利用率 |
| 峰值内存 | `NOT_MEASURED` | `NOT_MEASURED` | 未保留可复核的系统或工具峰值内存序列 |

最长 61.463 秒代理的结果记录显示视频解码 875 ms、编码 2157 ms、完整验证 2728 ms；这些是分段工具耗时，不能相加后冒充完整首次请求墙钟。其已有缓存复用实测为 217 ms。

按 `12-performance.json` 重新计算，并保存脱敏汇总至 `.tools/phase-02-2-acceptance/15-performance-correction.json`：

| 项目 | 字节 | MB（10^6） | MiB（2^20） |
| --- | ---: | ---: | ---: |
| 7 个原始视频 | 26,740,303 | 26.740303 | 25.501540 |
| 7 个 Proxy 360 | 18,517,825 | 18.517825 | 17.659974 |
| 减少 | 8,222,478 | 8.222478 | 7.841566 |

总代理体积相对原件降低 `30.7494%`。实际共有两个 HEVC 输入 C-01 与 C-02 的 H.264 代理大于原件，分别约为原件的 `127.7%` 和 `133.7%`；因此不宣称代理在所有素材或所有编码条件下都会节省磁盘。CPU、系统峰值内存、并发吞吐和长期压力仍为 `NOT_MEASURED`。

## 18. 回归与退出码

本轮实际最终结果：

```text
Python + real MySQL: 104 passed, 0 failed, 0 skipped, 1 warning, exit 0
Ruff format --check: exit 0
Ruff lint: exit 0
Mypy strict: 40 source files, exit 0
PowerShell 5.1 parse/compat: 17 scripts, exit 0
FFmpeg lock/capability: PASS, exit 0
FFmpeg synthetic smoke: PASS, exit 0
Android assembleDebug: exit 0
Android lintDebug: exit 0
Android JVM tests: 5 passed, 0 failed, exit 0
MySQL dev/test alembic current: 0003_phase022 (head)
MySQL dev/test alembic check: no new operations
Real derivative consistency: 35 records, consistent=true
Local Chrome playback: 7 played and sought; 35 metadata responses valid
```

保留的 warning 是既有 `StarletteDeprecationWarning`，没有为此升级依赖。完整测试日志见 `.tools/phase-02-2-acceptance/python-final.txt`。

本轮失败与处置：

- 直接运行 `mypy .` 把测试工具识别为两个模块名，检查命令改为项目规定的 40 个源码目录，Mypy strict 通过；
- 首次在受限沙箱运行 Python 测试无法读取本机 `.env`，使用项目已有隔离测试脚本后 104 项通过；
- 首次 Android Wrapper 因本机无 Wrapper 缓存而尝试联网，随即改用项目内锁定 Gradle 9.6.0 与现有离线缓存；assemble、lint 和强制重跑 JVM 测试均通过。

## 19. 隐私、安全和 Git

- 无外部模型或第三方媒体处理；
- 不返回服务器绝对路径、对象 Key、授权 manifest 内容或私人元数据；
- 真实媒体、缩略图、代理和授权记录位于 Git 忽略目录；
- 未提交 FFmpeg 二进制；
- 未修改系统 PATH、MySQL 账号、Android 工具链或原始手机视频；
- API 只接受回环客户端；派生读取在非开发环境默认关闭；
- 所有 FFmpeg 调用使用固定参数数组、锁定工具、超时、输出上限和进程树清理；
- 不提供任意命令、滤镜、协议或路径入口。

## 20. 真实兼容性矩阵

继续保持 `REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL`：

| 场景 | 当前状态 |
| --- | --- |
| 真实 H.264、HEVC、MP4 | COVERED |
| 真实横竖屏、-90°、VFR、严格 CFR、首部时间异常 | COVERED |
| 真实 44.1/48 kHz、单/双声道 | COVERED |
| 真实 MOV | `NOT_COVERED`，仅合成 MOV |
| 真实无音轨 | `NOT_COVERED`，仅合成无音轨 |
| 真实 HDR | `NOT_COVERED`，仅合成 PQ 拒绝机制 |
| 真实 1080p/更多编码分辨率 | `NOT_COVERED`，仅合成 1080p |
| Android Media3 真机播放/seek | `NOT_RUN`，后续 Android 阶段 |
| 远程 CI、Linux/Docker | `NOT_RUN` |

完整矩阵按 [ADR-007](../adr/007-phase-02-acceptance-gates.md) 后移，不因合成测试关闭真实兼容性风险。

## 21. 已知限制与风险

- 同步生成占用数据库连接和存储锁，不适合作为 Phase 02.4 异步 Worker 实现；
- 完整帧时间验证受 `media_max_frame_samples` 和工具输出上限约束；
- 当前 VFR passthrough 已通过 Chrome，但未完成 Android Media3 真机矩阵；
- 复杂 Display Matrix、超过 8 bit、HDR 和宽色域明确拒绝，尚无生产色彩转换；
- 小样本代理可能大于原件，不承诺固定压缩率或固定处理耗时；
- 本地 media scope 不是正式项目权限模型，Phase 08 必须迁移到 Project/授权体系；
- 生产发布仍需 FFmpeg GPL/source offer、H.264/AAC 专利和最终项目许可审查。

## 22. 变更文件

新增文件：

- `contracts/src/coframe_contracts/derivative.py`
- `backend/src/coframe_backend/media/derivative_engine.py`
- `backend/src/coframe_backend/media/derivatives.py`
- `backend/src/coframe_backend/media/derivative_cli.py`
- `backend/migrations/versions/0003_phase022_derivatives.py`
- `backend/tests/test_derivative_engine.py`
- `docs/adr/009-derivative-time-and-colour.md`
- `docs/development/media-thumbnail-guide.md`
- `docs/development/media-proxy-guide.md`
- `docs/development/media-colour-policy.md`
- `docs/acceptance/phase-02-2-report.md`

修改文件：

- `AGENTS.md`
- `README.md`
- `backend/src/coframe_backend/__init__.py`
- `backend/src/coframe_backend/config.py`
- `backend/src/coframe_backend/db/models.py`
- `backend/src/coframe_backend/main.py`
- `backend/src/coframe_backend/media/__init__.py`
- `backend/src/coframe_backend/media/api.py`
- `backend/src/coframe_backend/media/runner.py`
- `backend/src/coframe_backend/media/service.py`
- `backend/src/coframe_backend/media/storage.py`
- `backend/tests/test_api.py`
- `backend/tests/test_config.py`
- `backend/tests/test_media_mysql_integration.py`
- `contracts/src/coframe_contracts/__init__.py`
- `docs/04-system-architecture.md`
- `docs/05-database-design.md`
- `docs/06-data-contracts.md`
- `docs/07-media-pipeline.md`
- `docs/08-technology-selection.md`
- `docs/09-privacy-and-licensing.md`
- `docs/10-risk-register.md`
- `docs/11-development-roadmap.md`
- `docs/12-testing-strategy.md`
- `docs/14-requirements-traceability.md`
- `docs/acceptance/phase-02-1-report.md`
- `docs/development/local-setup.md`
- `docs/development/media-test-materials.md`
- `docs/development/media-time-model.md`
- `docs/development/phase-02-readiness.md`

Phase 02.1 正式归档提交为 `a69792f`；Phase 02.2 使用独立本地归档提交，不与该归档或后续 Phase 02.3 变更混合。正式归档提交哈希由最终 Git 记录补充。

## 23. 负责人手动验收

完整命令与可查询 ID 见 `.tools/phase-02-2-acceptance/README.md`。负责人应在正确验收域启动本机服务并使用端口 18722，确认：

1. CLI 列表返回 35 个派生对象；
2. 默认缩略图与三个指定时刻缩略图方向正确；
3. A-01/B-02 竖屏代理为 `360×640`，不是横屏；
4. 代理可播放、拖动并听到原有声音；
5. 元数据 API、HTTP 206 Range 和一致性检查符合报告；
6. 截图不含私人画面、绝对路径、账号、Token 或授权清单内容。

负责人需提交：CLI 缩略图生成结果、缓存命中、代理元数据、浏览器播放/拖动、MySQL 派生记录、测试与迁移结果截图。

## 24. 最终结论

Phase 02.2 的关键功能、真实 7 素材处理、缓存/并发、MySQL、原素材保护、API/CLI、播放和工程回归均已完成。真实 HDR/MOV/无音轨/1080p 及 Android Media3 真机仍明确保持未覆盖，完整矩阵继续为 `PARTIAL`。

结论：`PASS`，负责人已完成实际验收。Phase 02.3 已另行授权，并按正式指令继续实施。
