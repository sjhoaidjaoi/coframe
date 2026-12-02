# CoFrame Phase 02.0 验收报告

## 1. 建议验收状态

```text
PHASE_01_STATUS=PASS
TOOLCHAIN_STATUS=PASS
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_0_STATUS=PASS
PHASE_02_1_GATE=AUTHORIZED
REMOTE_CI_STATUS=NOT_RUN
```

Phase 02.0 的 Windows 媒体工具链已被独立审核确认 PASS。项目负责人已发送 Phase 02.1 正式研发指令，正式批准 Phase 02.0 验收结束并授权进入 Phase 02.1。负责人同时确认内部研发用途和保留期限；拍摄者授权不明确的素材在 Phase 02.1 中必须逐文件排除。

> 本报告中的真实素材基础 PASS 是 Phase 02.0 历史只读审计结论。Phase 02.1 对正式导入采用更严格的逐文件拍摄者授权门禁；当前真实导入状态以 [Phase 02.1 验收报告](phase-02-1-report.md)为准。

本轮未实现正式媒体 runner、素材 API、上传、ORM 媒体任务、Worker 媒体任务、裁剪/拼接业务、完整剪辑器或任何 Phase 02.1 功能。

## 2. Phase 01 正式归档

项目负责人发送 Phase 02.0 指令时已明确确认 Phase 01 PASS，并授权仅进入 Phase 02.0。归档更新写入 [phase-01-report.md](phase-01-report.md)，保留原有：

- 历史自动测试；
- 历史 ADB `NOT_RUN`；
- 负责人手动 Android 验收；
- 远程 CI `NOT_RUN`；
- 初始 APK 哈希和失败修复记录。

负责人早期手动验收 APK 没有历史哈希，因此不能证明与 Phase 02.0 最终 APK 字节完全一致。Phase 02.0 最终 APK 已单独安装和运行验证。

## 3. 实际开发范围

- 新增项目级 FFmpeg/FFprobe 安装、锁、检查和 smoke 脚本。
- 固定 Windows AMD64 FFmpeg 9.1 及发布者/二进制哈希。
- 实际检查编码器、解码器、容器、过滤器、协议和构建配置。
- 实际生成、探测、缩略图、代理、裁剪、拼接、拒绝截断文件和完整解码。
- 建立开发/测试媒体目录及项目根相对路径配置。
- 明确 GPLv3 内部使用和公开发行边界。
- 恢复 Android JDK 17/Gradle 9.6.0 基线并完成构建/设备回归。
- 更新 Phase 01/02.0 文档、风险和需求追踪。
- 新增 1 个配置路径隔离测试；原 118 个需求编号保持不变。

未新增数据库迁移，未改动数据库账号或密码，未重新初始化 MySQL。

## 4. 实际修改文件

代码、脚本和配置：

- `backend/src/coframe_backend/__init__.py`
- `backend/src/coframe_backend/config.py`
- `backend/src/coframe_backend/worker/main.py`
- `backend/tests/test_api.py`
- `backend/tests/test_config.py`
- `android/app/src/main/java/io/coframe/app/ui/HomeScreen.kt`
- `android/app/src/test/java/io/coframe/app/ui/MainViewModelTest.kt`
- `android/app/src/test/java/io/coframe/app/data/SystemApiClientTest.kt`
- `scripts/setup_ffmpeg.ps1`
- `scripts/check_ffmpeg.ps1`
- `scripts/test_ffmpeg_smoke.ps1`
- `scripts/check_environment.ps1`
- `scripts/media_audit/audit_media.py`
- `scripts/media_audit/audit_media.ps1`
- `scripts/media_audit/README.md`
- `scripts/media_audit/__init__.py`
- `tests/test_media_audit.py`
- `pyproject.toml`
- `infra/toolchains/ffmpeg.lock.json`
- `.env.example`
- `.gitignore`

文档：

- `README.md`
- `AGENTS.md`
- `docs/07-media-pipeline.md`
- `docs/08-technology-selection.md`
- `docs/09-privacy-and-licensing.md`
- `docs/10-risk-register.md`
- `docs/11-development-roadmap.md`
- `docs/12-testing-strategy.md`
- `docs/14-requirements-traceability.md`
- `docs/adr/006-media-toolchain.md`
- `docs/adr/007-phase-02-acceptance-gates.md`
- `docs/development/ffmpeg-setup.md`
- `docs/development/media-test-materials.md`
- `docs/development/phase-02-readiness.md`
- `docs/development/android-setup.md`
- `docs/development/local-setup.md`
- `docs/development/testing-guide.md`
- `docs/acceptance/phase-01-report.md`
- `docs/acceptance/phase-02-0-report.md`
- `docs/acceptance/phase-02-0-real-media-report.md`
- `docs/acceptance/phase-02-0-final-review.md`

`.tools/` 中的 FFmpeg、下载归档、smoke 产物、Android 工具链备份和设备截图均被 Git 忽略，不属于版本库交付文件。

## 5. 实际环境

| 项 | 本轮结果 |
| --- | --- |
| OS | Windows 11 10.0 AMD64 |
| Windows PowerShell | 5.1.26100.9818 |
| Python | 3.12.16 |
| Ruff | 0.17.6 |
| Mypy | 2.4.1 |
| Pytest | 9.2.0 |
| MySQL 服务端 | 8.0.46，`MySQL80` Running |
| Java | Temurin 17.0.21.1 |
| Gradle | 9.6.0 |
| AGP | 9.5.3 |
| Android AVD | Pixel 7，Android 15/API 35，x86_64 |
| FFmpeg/FFprobe | 9.1 Essentials，Gyan.dev |
| Docker/Linux 媒体实测 | `NOT_RUN` |

磁盘剩余：C: 88.52 GiB、D: 66.20 GiB、E: 16.19 GiB。

## 6. FFmpeg/FFprobe 工具锁

固定来源：

- FFmpeg 官方下载入口：<https://ffmpeg.org/download.html>
- Gyan.dev 构建页：<https://www.gyan.dev/ffmpeg/builds/>
- 固定归档：<https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip>
- 发布者校验：<https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip.sha256>

| 项 | 值 |
| --- | --- |
| 版本 | 9.1 |
| 构建 | `9.1-essentials_build-www.gyan.dev` |
| 编译器 | gcc 16.2.0 (Rev6, MSYS2) |
| 归档大小 | 119,467,219 bytes |
| 发布者 SHA-256 | `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd` |
| FFmpeg SHA-256 | `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07` |
| FFprobe SHA-256 | `df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08` |
| 安装路径 | `.tools/ffmpeg/9.1` |
| Authenticode | 两个 EXE 均 `NotSigned` |

实施命令：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ffmpeg.ps1
```

结果：脚本冷安装 `action=INSTALLED`、退出码 0；紧接着第二次执行 `action=REUSED`、退出码 0。固定归档、ZIP 路径安全、同包 FFmpeg/FFprobe 和两个二进制哈希均已验证，重复运行没有重新下载。

## 7. 构建配置与许可证

主要配置：

```text
--enable-gpl
--enable-version3
--enable-static
--enable-libx264
--enable-libx265
--enable-mediafoundation
--enable-libass
--enable-libfreetype
```

Gyan.dev 包内 README 标记为 GPL v3；`LICENSE` 为 GNU GPL v3。当前允许范围只有内部研发、测试和算法验证。

未完成事项：

- 公开发行 source offer 和整体发行包；
- H.264/AAC 专利/许可审查；
- 最终 CoFrame 许可证；
- Linux/Docker 分发组合。

独立进程调用不能自动免除全部 GPL/二进制分发义务，也不能据此宣称 CoFrame 整体已被 GPL 或无需 GPL。详见 [ADR-006](../adr/006-media-toolchain.md)。

## 8. 工具能力检查

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_ffmpeg.ps1
```

退出码 0，状态 `PASS`，以下命令均退出码 0：

| 命令 | 结果 |
| --- | --- |
| `ffmpeg -version` | PASS |
| `ffprobe -version` | PASS |
| `ffmpeg -buildconf` | PASS |
| `ffmpeg -encoders` | PASS |
| `ffmpeg -decoders` | PASS |
| `ffmpeg -formats` | PASS |
| `ffmpeg -filters` | PASS |
| `ffmpeg -protocols` | PASS |

实际确认：

- 视频编码：`libx264`；
- H.264 解码：`h264`；
- HEVC 解码：`hevc`；
- 音频编码/解码：native `aac`；
- 容器：MP4、MOV；
- 图像编码：MJPEG、PNG；
- 过滤器：scale、pad、crop、fps、trim、setpts、atrim、asetpts、aresample、concat、transpose；
- 协议表包含 `file`。

## 9. 真实合成媒体 Smoke Test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test_ffmpeg_smoke.ps1
```

退出码 0，总体 `PASS`，25 个 FFmpeg/FFprobe 子命令成功或被预期拒绝；18 个断言全部通过。

测试目录（Git 忽略）：

```text
.tools/media-smoke/Coframe 中文 空格 20261201T055634Z
```

该目录包含逐命令日志、`smoke-report.json` 和产物哈希。

| 测试 | 实际证据 | 结果 |
| --- | --- | --- |
| A 视频生成 | 1280×720、30fps、5.00s、H.264/AAC MP4 | PASS |
| B FFprobe | video=h264、audio=aac、time_base 存在 | PASS |
| C 无音轨 | 仅视频流，无 audio stream | PASS |
| K 过滤器链 | 真实执行 trim/setpts/fps/scale/crop/pad/transpose 和 atrim/asetpts/aresample；输出 240×360、AAC 44.1kHz | PASS |
| L MOV | MP4 实际封装为 MOV 并被 FFprobe 识别 | PASS |
| M HEVC | 生成 HEVC 样片、FFprobe 识别并全量解码 | PASS |
| D 缩略图 | JPEG 生成、FFprobe 识别、FFmpeg 解码 | PASS |
| E 代理 | 640×360 H.264/AAC、时长 5.00s | PASS |
| F 裁剪 | 1.0—3.0s，输出时长 2.00s | PASS |
| G 拼接 | 两个 2s 片段合成 4.00s MP4 | PASS |
| H 截断输入 | FFprobe 可读到 fast-start 元数据；`-xerror` 解码退出 `-1094995529`，正确拒绝 | PASS |
| I 中文/空格路径 | 所有产物及命令在上述路径执行 | PASS |
| J 输出完整性 | FFprobe + 视频/音频全量解码，退出码 0 | PASS |

逐命令退出码：

| 命令 | 退出码 |
| --- | ---: |
| `A_generate_h264_aac` | 0 |
| `B_ffprobe_main` | 0 |
| `C_generate_no_audio` | 0 |
| `C_ffprobe_no_audio` | 0 |
| `K_filter_graph` | 0 |
| `K_ffprobe_filter_graph` | 0 |
| `L_mov_remux` | 0 |
| `L_ffprobe_mov` | 0 |
| `M_generate_hevc` | 0 |
| `M_ffprobe_hevc` | 0 |
| `M_decode_hevc` | 0 |
| `D_thumbnail` | 0 |
| `D_ffprobe_thumbnail` | 0 |
| `D_decode_thumbnail` | 0 |
| `E_proxy` | 0 |
| `E_ffprobe_proxy` | 0 |
| `F_clip` | 0 |
| `F_ffprobe_clip` | 0 |
| `G_generate_red` | 0 |
| `G_generate_blue` | 0 |
| `G_concat` | 0 |
| `G_ffprobe_concat` | 0 |
| `H_probe_truncated` | 0 |
| `H_decode_truncated` | `-1094995529`（预期的损坏输入拒绝） |
| `J_decode_concat` | 0 |

主要产物：

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `A_h264_aac.mp4` | 1,814,412 | `df97b2df07913d2139b1ab3e6844b0e9e514aa954705ccd07a19154eadb9cfea` |
| `C_no_audio.mp4` | 181,612 | `58127983750608bbfb14e8b1a232aca77305694f211f2cfa7fe3c5397d0df138` |
| `D_thumbnail.jpg` | 63,481 | `2e2e631cf87e0b3383da53237e1532f35ed680aa1e8dbe06e191448e02cd9e14` |
| `E_proxy.mp4` | 270,825 | `81f3ab22fefd05214f400e830ccb6f29e59451762aea0802de25d8343dff7c83` |
| `F_clip.mp4` | 633,115 | `8bb3d9ff00cd362fa922a702cdc76dfa00474f68f28fd9c2e759aca6ee563fb8` |
| `G_concat.mp4` | 43,359 | `8ad4590d3fa3a6ed1abb39abaabf07be79b9f5ec48b755c428fc13187c00ff05` |
| `K_filter_graph.mp4` | 42,364 | `89974f3e69e97df3e38cd778aad3f733d4c192521365f07ced83dc0da0667a04` |
| `L_container.mov` | 377,427 | `f86feef641bc39409dad1a2288443828bdf664d93247d69d389eb2e75d7eceec` |
| `M_hevc.mp4` | 35,819 | `2602705aa8caa98c327fcff8890442464aa44d895353f43514f3fcdafcc35214` |

这些是合成测试信号，不是真实手机素材。

### 9.1 Smoke Test 自发现缺陷

第一次“截断文件拒绝”断言只检查 FFprobe。由于 MP4 使用 fast-start，截断副本保留了元数据，FFprobe 返回 0；它并不代表文件可完整解码。

修复：新增 `ffmpeg -v error -xerror` 全量解码检查。最终测试同时接受“结构探测拒绝”或“全量解码拒绝”，不再把文件存在或头部元数据当成完整证据。

### 9.2 负责人独立播放与文件检查

以下为项目负责人实际执行并提交的合成媒体验收证据，不是 Codex 本轮手动播放：

- 负责人已实际播放 4 个测试视频；
- `G_concat.mp4` 经过独立文件检查；
- 文件大小 43,359 bytes；
- 时长 4 秒，分辨率 640×360，30fps；
- 视频 H.264、音频 AAC；
- 共 120 帧，前 60 帧为红色、后 60 帧为蓝色；
- 完整解码成功；
- SHA-256 `8ad4590d3fa3a6ed1abb39abaabf07be79b9f5ec48b755c428fc13187c00ff05` 与 smoke report 一致。

该手动播放记录只确认合成工具级产物，不代表真实手机素材兼容性通过。

## 10. 媒体存储配置

代码解析路径：

- `MEDIA_ROOT` 默认 `./media_data`；
- `MEDIA_TEST_ROOT` 默认 `./media_data_test`；
- 相对路径按仓库根目录解析，不依赖当前终端目录；
- `APP_ENV=test` 时 `environment_media_root` 选择测试目录；
- 开发/测试目录均物理创建 `originals/proxies/thumbnails/exports/temp`；
- 两者均被 Git 忽略。

配额候选：

- 开发环境媒体总量：20 GiB；
- 最低剩余空间：10 GiB；
- 配置项 `MEDIA_QUOTA_GIB`、`MEDIA_MIN_FREE_GIB` 已进入示例和配置。

没有复制任何私人媒体，没有上传外部服务，没有因配额自动删除文件。

使用只读配置检查脚本分别加载现有 `.env` 与 `.env.test`，输出确认：

- 开发环境有效媒体根：`media_data`；
- 测试环境有效媒体根：`media_data_test`；
- 两者都是仓库根下的绝对路径且不相同；
- 两个环境解析到的 FFmpeg/FFprobe 均存在。

该检查没有输出数据库密码或其他凭据。

## 11. Python、MySQL 与迁移回归

静态检查：

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\mypy.exe
.tools\bin\uv.exe lock --check
```

结果：Ruff `All checks passed!`、退出码 0；Mypy strict `Success: no issues found in 23 source files`、退出码 0；`uv.lock` 检查 `Resolved 41 packages`、退出码 0。

真实 MySQL 集成：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_backend_tests.ps1 -Integration

```

结果：32 passed、0 failed、0 skipped、1 warning，退出码 0。

- 原有 21 项仍通过；
- 新增 1 项配置目录隔离/项目根解析测试；
- 新增 10 项媒体审计工具 cadence/HDR/rotation/manifest 权限测试；
- 4 项真实 MySQL 测试验证 `coframe_test`、`coframe_test_app`、`utf8mb4`、迁移、ORM、事务、Worker 心跳和 `/ready`；
- 测试数据库名必须以 `_test` 结尾，否则测试直接失败。

最终汇总脚本：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_phase01.ps1 -RequireDatabase
```

在 Pixel 7 AVD 连接状态下，最终退出码 0：

```json
{
  "failures": [],
  "blockers": [],
  "notes": ["REMOTE_CI_NOT_RUN: repository has no remote"],
  "check_status": "PASS",
  "stage_status": "PASS"
}
```

同一次汇总中普通 pytest 为 18 passed、4 skipped；这 4 项是真实 MySQL 标记测试，随后由 `-Integration` 独立执行并全部通过，不是不合理跳过。

此外运行了历史 `scripts/check_phase00_docs.ps1`。它正确解析 101 个 Markdown 文件并确认 118/118 需求 ID 映射、无 broken link 或未声明占位符，但最终退出码 1，原因是该脚本仍强制要求 Phase 00 的 `android/backend/algorithms/evaluation/contracts/infra` 目录为空；Phase 01 后该边界检查已自然失效。本阶段不修改这一历史 Phase 00 校验器，也不把其退出 1 描述为当前文档缺陷。

迁移版本：

```powershell
alembic current
```

- `coframe_dev`：`0001_phase01 (head)`，退出码 0；
- `coframe_test`：`0001_phase01 (head)`，退出码 0。

没有重新初始化、删除数据库、修改账号密码或新增迁移。

## 12. FastAPI 实际验证

使用现有 `.env` 启动 FastAPI 后：

| 接口 | 状态码 | 摘要 |
| --- | ---: | --- |
| `/health` | 200 | alive |
| `/ready` | 200 | MySQL 8.0.46、coframe_dev、UTC |
| `/api/v1/system/info` | 200 | Phase 02.0、API v1、contract v1 |
| `/docs` | 200 | Swagger 页面 |
| `/openapi.json` | 200 | OpenAPI 文档 |

`/api/v1/system/info` 实际返回：

```json
{
  "project_name": "同幕 CoFrame",
  "application_version": "0.1.0",
  "phase": "Phase 02.0",
  "api_version": "v1",
  "contract_version": "coframe.contracts/v1"
}
```

测试后只停止本轮启动的 FastAPI 进程，MySQL80 保持运行。

## 13. Worker 实际运行

实际以 0.5 秒轮询启动独立 Worker，使用唯一测试 Worker ID，约 3.2 秒后发送 Windows `CTRL_BREAK`：

```json
{
  "process_exit_code": 0,
  "heartbeat_log_count": 5,
  "worker_stopped_log_count": 1,
  "database_row": {
    "status": "IDLE",
    "app_version": "0.1.0",
    "row_version": "4"
  }
}
```

结论：真实 MySQL 心跳连续更新、空闲状态为 IDLE、优雅停止日志存在、进程退出码 0。没有伪造媒体任务成功。

## 14. Android 工具链整理

工作区原有两个 Android Studio 生成改动：

- `android/gradle.properties`：`org.gradle.tooling.parallel=true`；
- `android/gradle/gradle-daemon-jvm.properties`：Java 25 toolchain。

判断：

- 两者会改变 IDE tooling/daemon JVM 选择；
- 与经 Phase 01 验收的 JDK 17/Gradle 9.6.0 基线冲突；
- 没有证据表明这个 Java 25 组合经过本阶段兼容论证。

处理：

1. 备份到 `.tools/backups/phase-02-0-android-toolchain/`；
2. 移除额外 tooling 配置；
3. 将 Java 25 daemon 文件移出项目；
4. 未卸载或升级系统 JDK；
5. 未修改 Gradle、AGP、Kotlin 版本。

`gradlew --version` 实际输出：

```text
Gradle 9.6.0
Launcher JVM: 17.0.21.1 (Eclipse Adoptium)
Daemon JVM: .tools/jdk17/jdk-17.0.21.1+2
(no Daemon JVM specified, using current Java home)
```

构建回归：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_android.ps1
```

退出码 0：

- `assembleDebug` PASS；
- `lintDebug` PASS；
- `testDebugUnitTest` PASS；
- JVM tests：5 passed、0 failed、0 skipped；
- Lint：0 errors、2 warnings；
- 警告 1：Gradle 9.9.3 可用，但项目按 AGP 9.5 兼容表固定 9.6.0；
- 警告 2：`mipmap-anydpi-v26` 对 minSdk 29 是冗余目录。

两条 warning 都不是构建错误；本阶段未擅自升级或改资源结构。

## 15. 最新 APK 与模拟器真实回归

最终 APK：

```text
android/app/build/outputs/apk/debug/app-debug.apk
```

| 项 | 值 |
| --- | --- |
| 大小 | 47,207,191 bytes |
| SHA-256 | `52D19227E8B6DD450F12693F6506383DF876CE556CF851A8FD9F37168D0775FF` |

本次实际启动 Pixel 7 AVD 并执行：

1. `adb install -r app-debug.apk`：Success，退出码 0；
2. `am start -n io.coframe.app/.MainActivity`：成功；
3. UIAutomator 读取正常状态；
4. 输入 `http://10.0.2.2:8009`，点击“保存并检测”；
5. 再恢复 `http://10.0.2.2:8000`。

正常连接实际 UI：

- 后端进程：可用；
- MySQL 就绪：可用；
- API：v1；
- 契约：`coframe.contracts/v1`；
- MySQL：8.0.46。

错误地址实际 UI：

- 后端进程：不可用；
- MySQL 就绪：未知；
- API/契约/MySQL 版本：`—`；
- 错误：`Failed to connect to /10.0.2.2:8009`；
- APP 未闪退。

恢复后正常状态再次出现。设备截图保存在 Git 忽略的 `.tools/coframe-phase-02-0-android.png`。

这是 Codex 本轮自动 UI 操作结果，与负责人早期手动验收分开记录。

## 16. StarletteDeprecationWarning

实际 warning：

```text
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated;
install `httpx2` instead.
```

当前版本：FastAPI 0.165.0、Starlette 1.10.0、HTTPX 0.29.0。

原因：Starlette TestClient 在测试导入路径提示未来迁移到 `httpx2`。当前正式 FastAPI HTTP 服务正常，所有 API smoke 200。

处理计划：

- 本阶段不盲目增加依赖或修改锁文件；
- 单独审查 `httpx2` 的维护状态、许可证和 API 差异；
- 更新后运行完整 Python/MySQL/API 回归；
- 在该独立变更完成前保留为技术债务。

## 17. 历史故障归档

| 故障 | 原因 | 修复与验证 |
| --- | --- | --- |
| PowerShell 5.1 `RandomNumberGenerator.Fill()` 不存在 | .NET Framework API 差异 | `RandomNumberGenerator.Create()` + `GetBytes` + `Dispose`；500 样本、43 字符 Base64URL 测试通过 |
| MySQL 专用账号验证失败 | 中间状态/诊断不足 | 保留脱敏 MySQL 错误码、账号/库验证和安全恢复；真实账号最终通过 |
| 初始化部分成功后凭据恢复 | 文件/数据库可能不一致 | 完整验证后原子写入 env；不删除数据库；不擅自重置密码 |
| `CURRENT_USER` 别名导致 ERROR 1064 | MySQL 保留关键字 | 使用安全别名并同步结果映射；真实 `/ready` 200 |
| `/ready` 返回 503 | 数据库探测 SQL 失败 | 修复 probe；不通过吞异常返回 200 |
| Android SDK 路径识别问题 | 项目级 SDK 与环境变量/IDE 配置 | 脚本显式设置 `ANDROID_HOME`/`ANDROID_SDK_ROOT`；构建和 AVD 实测 |
| PowerShell 读取 UTF-8 中文乱码 | Windows PowerShell 5.1 编码差异 | 脚本保持 ASCII 源码/兼容输出；文档读取使用 UTF-8；中文空格媒体路径实测 |
| Smoke Test 截断文件被 FFprobe 接受 | fast-start 元数据仍在截断副本 | 增加 `-xerror` 全量解码拒绝测试 |
| Android Studio 写入 Java 25 daemon 配置 | IDE 自动生成 | 备份后恢复 JDK 17 基线并完整构建/设备回归 |

## 18. 真实素材状态

```text
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
```

本轮实际扫描到：

- 9 个物理 MP4 文件；
- 7 个 SHA-256 唯一文件；
- 3 个负责人提供的匿名设备目录；
- 1 个新增未映射长视频；
- 5 个 H.264 唯一样本、2 个 HEVC 唯一样本；
- 横屏和竖屏；
- 2 个 -90° Display Matrix 旋转样本；
- 严格 CFR、名义 CFR 和 VFR 时间戳；
- 3 个明确 BT.709/8-bit SDR 样本；
- 7 个唯一样本均含 AAC 音轨；
- 1 个 61.463 秒、1843 帧真实长视频。

7 个视频流和 7 个现有音轨均以退出码 0 完整解码，无超时和错误输出；分析前后 7 个哈希全部不变。

负责人已确认：

- A/B/C 为三台独立物理手机；
- A/B 文件为原始文件；
- 已获参与同意；
- 已获内部研发及测试授权；
- 不允许公开、上传外部服务或提交 Git；
- 保留期限为项目研发及竞赛结束后 30 天，授权撤回时提前停止；
- 拍摄者授权未逐文件明确，未知素材必须排除；公开显示和公开数据集分发未授权。

负责人已确认接受新增长视频 FFprobe 实际为 1280×720，不要求重新采集；1080p 仍为 `NOT_COVERED`。

仍缺少：

- MOV 容器；
- 确认 HDR（PQ/HLG）；
- 真实无音轨；
- 1080p 和明显不同编码分辨率；
- 正式媒体引擎兼容测试。

详细证据见 [Phase 02.0 真实素材验收报告](phase-02-0-real-media-report.md)、[最终收尾报告](phase-02-0-final-review.md)和 Git 忽略的 `.tools/real-media-audit/phase-02-0-authorized-20261201T112142Z.json`。

## 19. Git 与敏感信息

Phase 02.0 实施前 HEAD 为 `07a4812`，分支 `main`。最终复检时工作区包含 26 个已跟踪修改文件和 16 个新文件；当前仓库无远程 URL，未 push，远程 GitHub Actions 继续为 `NOT_RUN`。这些仅属于 Phase 02.0 的变更构成本地归档提交候选。

本阶段 118 个原需求 ID 仍完整存在；没有新增需求 ID。当前 Python 回归总数为 32（原 21 + 配置测试 1 + 媒体审计工具测试 10）。

安全检查：

- `.env`、`.env.test`、`.local.properties`、`.tools`、`.venv`、签名密钥和 Android SDK 不进入 Git；
- FFmpeg 归档和 EXE 不进入 Git；
- `media_data/`、`media_data_test/`、smoke 媒体和私有截图不进入 Git；
- `.env.example` 仅保留键名/示例，不含真实密码；
- 没有公开仓库、Release、APK 或真实素材。

`git diff --check` 退出码 0；`git ls-files -- .env .env.test android/local.properties` 为空；所有测试媒体、工具二进制、原始审计 JSON 和敏感配置文件均被忽略。不会提交或推送任何用户无关改动、真实素材或远程仓库。

## 20. 未解决问题与技术债务

| 项 | 状态 | 后续 |
| --- | --- | --- |
| 真实手机素材基础门禁 | PASS | 7 个唯一授权文件完整解码；A/B 原始状态和三设备映射已确认 |
| 完整媒体兼容矩阵 | PARTIAL | 缺 MOV、确认 HDR、无音轨、1080p/不同编码分辨率 |
| GPLv3/source offer/H.264/AAC 专利 | OPEN | Phase 14 前完成公开发行审查 |
| Linux/Docker FFmpeg | NOT_RUN | 固定同主版本并重跑 smoke |
| Starlette/HTTPX 迁移 warning | ACCEPTED | 独立依赖审查和完整回归 |
| Android ObsoleteSdkInt lint warning | ACCEPTED | 可在独立 Android 清理变更处理 |
| Android 最终 APK 与早期手动 APK 字节一致性 | 无法证明 | 最终 APK 已有本轮独立设备证据 |
| 正式媒体 runner/API/Worker 任务 | NOT_IMPLEMENTED | 必须等待 Phase 02.1 授权 |
| 媒体备份/引用一致性/配额执行 | DESIGNED_ONLY | Phase 02.1+ 实现 |

## 21. 负责人需要执行的验收命令

按顺序执行；不会重初始化 MySQL，也不会重置密码：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test_ffmpeg_smoke.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test_powershell51.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_backend_tests.ps1 -Integration
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_android.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_phase01.ps1 -RequireDatabase
.venv\Scripts\python.exe -m pytest -q tests\test_media_audit.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\media_audit\audit_media.ps1 -MediaRoot "<authorized-media-root>" -Manifest "<manifest.json>" -Output ".tools\media-audit\audit.json"
```

如果要复核设备通信：

1. 启动后端；
2. 启动 Pixel 7 AVD；
3. 安装 `android/app/build/outputs/apk/debug/app-debug.apk`；
4. 打开应用；
5. 依次测试 `http://10.0.2.2:8000`、`http://10.0.2.2:8009` 和恢复 8000。

## 22. Phase 02.1 前置条件

在负责人完成以下事项前，不得启动 Phase 02.1：

1. 正式验收 Phase 02.0；
2. 明确书面授权 Phase 02.1；
3. 在真实媒体进入产品存储前确认保留期限和删除策略；
4. 继续限制为内部研发/测试，不公开、不提交 Git、不上传外部服务；
5. 确认媒体存储目录、20 GiB 配额、10 GiB 最低空间和备份策略；
6. 确认 GPLv3 FFmpeg 当前仅内部使用，公开发行另行审查。

MOV、HDR、真实无音轨、1080p/多分辨率和完整媒体引擎兼容测试已按 ADR-007 后移至 Phase 02.2/02.4，不再是 Phase 02.1 启动阻断。

Phase 02.1 仍只允许实现媒体基础处理，不得进入核心算法或完整产品。
