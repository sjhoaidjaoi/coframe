# FFmpeg 项目级安装与验证

## 1. 状态与边界

Phase 02.0 已安装项目级 FFmpeg/FFprobe，并完成真实工具级能力检查与合成媒体 smoke test。该工具链只作为后续内部研发、测试和算法验证依赖，不代表 Phase 02.1 媒体业务实现已经开始。

- 平台：Windows AMD64。
- 安装根：`.tools/ffmpeg/9.1`，被 `.gitignore` 忽略。
- 锁文件：[ffmpeg.lock.json](../../infra/toolchains/ffmpeg.lock.json)。
- 不修改系统 `PATH`、注册表或其他全局软件。
- 不把 FFmpeg 可执行文件放入 Android APK 或 Git。

## 2. 固定版本与来源

| 项 | 值 |
| --- | --- |
| 版本 | FFmpeg 9.1 |
| 构建 | Gyan.dev release essentials |
| 下载页 | <https://www.gyan.dev/ffmpeg/builds/> |
| 固定归档 | `ffmpeg-9.1-essentials_build.zip` |
| 归档大小 | 119,467,219 bytes |
| 发布者 SHA-256 | `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd` |
| FFmpeg SHA-256 | `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07` |
| FFprobe SHA-256 | `df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08` |

发布者 SHA-256 文件与固定版本归档一同下载并核对。两个 Windows 可执行文件没有 Authenticode 签名；项目以 HTTPS 来源、发布者校验文件、归档哈希和冻结的二进制哈希共同建立可复现性，不把自行计算的哈希描述成独立数字签名。

## 3. 安装和复用

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ffmpeg.ps1
```

脚本行为：

1. 读取锁文件；
2. 已存在且哈希正确的二进制直接复用；
3. 下载后先校验归档 SHA-256；
4. 检查 ZIP 条目不存在绝对路径、盘符、反斜杠和 `..`；
5. 解压到 `.tools` 下的专用暂存目录；
6. 验证同一包内的 `ffmpeg.exe`、`ffprobe.exe`、README 和 LICENSE；
7. 原子移动到固定版本目录；
8. 不覆盖已存在但哈希不匹配的安装。

脚本兼容 Windows PowerShell 5.1，不依赖 `RandomNumberGenerator.Fill()`、PowerShell 7 三元表达式或新版本专用 API。

## 4. 能力和锁验证

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_ffmpeg.ps1
```

实际命令包含：

```powershell
ffmpeg -version
ffprobe -version
ffmpeg -buildconf
ffmpeg -encoders
ffmpeg -decoders
ffmpeg -formats
ffmpeg -filters
ffmpeg -protocols
```

锁验证要求：

- `libx264` 视频编码；
- H.264/AVC 与 HEVC 解码；
- native AAC 编解码；
- `yuv420p` 输出由真实编码测试确认；
- MP4、MOV 容器；
- scale、pad、crop、fps、trim、setpts、atrim、asetpts、aresample、concat、transpose；
- JPEG/PNG 缩略图编码；
- `file` 协议存在；后续业务 runner 仍必须使用显式输入路径和协议白名单。

## 5. 真实合成媒体验证

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test_ffmpeg_smoke.ps1
```

默认产物位于 `.tools/media-smoke/`，目录名包含中文和空格，用于验证 Windows Unicode 路径。每次运行创建独立时间戳目录，并生成 `smoke-report.json` 及逐命令日志。

测试只使用 FFmpeg 测试信号，不是真实手机素材：

| 测试 | 内容 | Phase 02.0 结果 |
| --- | --- | --- |
| A | 5 秒 1280×720/30fps、libx264/yuv420p、AAC MP4 | PASS |
| B | FFprobe JSON、编码、分辨率、时长、时间基 | PASS |
| C | 无音轨素材正确识别 | PASS |
| K | trim/setpts/fps/scale/crop/pad/transpose 与 atrim/asetpts/aresample 组成真实过滤器链 | PASS |
| L | MP4 实际封装为 MOV 并由 FFprobe 识别 | PASS |
| M | 生成 HEVC 样片并完整解码 | PASS |
| D | 2 秒位置 JPEG 缩略图及解码 | PASS |
| E | 640×360 H.264/AAC 代理转码 | PASS |
| F | 1—3 秒区间裁剪 | PASS |
| G | 两段兼容素材拼接 | PASS |
| H | 截断文件识别 | PASS；FFprobe 可读入 fast-start 元数据，`-xerror` 全量解码返回非零 |
| I | 中文与空格路径 | PASS |
| J | 最终 MP4 FFprobe 和全量解码 | PASS |

截断文件测试说明：仅凭 FFprobe 可能看到完整头部和声明时长，不能据此宣布文件完整。后续输出验收必须同时执行可解码性检查。

## 6. 许可证边界

该 Gyan.dev Essentials 构建启用：

```text
--enable-gpl
--enable-version3
--enable-static
--enable-libx264
--enable-libx265
```

Gyan.dev README 将该构建标记为 GPL v3。当前只批准内部研发、测试和算法验证使用：

- 不将 FFmpeg 二进制提交 Git；
- 不将 FFmpeg 打入 Android APK；
- 不对外发布 FFmpeg 二进制或 CoFrame 发行包；
- 后续公开分发前提供对应源码、许可证、source offer 和构建记录；
- H.264/AAC 专利与许可义务仍需单独审查。

独立进程调用降低源码链接耦合，但不能自动消除二进制分发、对应源码、许可声明或编解码器专利义务。完整判断见 [ADR-006](../adr/006-media-toolchain.md)。

审查来源：

- <https://ffmpeg.org/legal.html>
- <https://www.gnu.org/licenses/gpl-faq.html>
- <https://ffmpeg.org/download.html#build-windows>

## 7. Windows 和 Linux

Windows AMD64 已实测。Linux、Docker 和 CI 当前为 `NOT_RUN`。后续 Linux 方案必须：

1. 固定可信发行来源、版本和 SHA-256；
2. 同时提供匹配的 FFmpeg 与 FFprobe；
3. 记录完整 build configuration；
4. 运行同一 smoke test；
5. 单独审查 Linux 分发包和 Docker 镜像的 GPL/source offer 义务；
6. 通过 `FFMPEG_PATH`、`FFPROBE_PATH` 注入路径，不依赖全局 PATH。

建议未来使用项目自建、可复现的固定构建，或在 Docker 镜像内固定版本和哈希。不得假设 Windows 与 Linux 构建行为完全相同。

## 8. 故障处理

- 哈希不匹配：停止，不执行二进制；检查下载源或锁文件。
- 安装目录已存在但哈希不符：脚本拒绝覆盖，由负责人审查后人工处理。
- 缺少 `ffprobe`：不是有效工具链，禁止进入媒体实现。
- 缺少 `libx264` 或 AAC：不得静默换成不受控编码器，需重新选型并记录许可。
- 文件可被 FFprobe 探测但解码失败：按损坏输入或不完整输出处理。
