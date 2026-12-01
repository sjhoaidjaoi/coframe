# Phase 02 前置环境调查与就绪评估

## 1. 状态与边界

调查日期：2026-12-01。仅执行只读检查，不安装 FFmpeg，不修改系统 PATH，不实现媒体处理、裁剪、拼接、转码或导出代码。

结论：Phase 01 验收候选已完成；Phase 02 工程启动仍为 **BLOCKED**，缺少可独立部署、同时提供 `ffmpeg` 与 `ffprobe` 的项目级媒体工具。

## 2. 当前已满足条件

- Windows 11 AMD64，Ryzen 9 8945HX，32 logical processors。
- Python 3.12.16 独立环境及 41 包 lockfile。
- FastAPI、SQLAlchemy、Alembic、MySQL 8.0.46 已运行。
- `coframe_dev`、`coframe_test` 均为 `0001_phase01`。
- API `/health`、`/ready`、`/system/info` 已通过真实通信。
- Android Pixel 7/API 35/x86_64 手动通信验收已由负责人完成。
- 磁盘剩余：
  - C: 89.03 GiB
  - D: 66.20 GiB
  - E: 16.19 GiB
- 媒体目录规划为 `MEDIA_ROOT=./media_data`；当前尚未创建。
- `.gitignore` 忽略 `media_data/`、`test-media/`、`uploads/`、`exports/`、`proxies/`、`thumbnails/` 和常见视频/音频扩展名。

这些条件足以开始 Phase 02 设计验证，但不足以开始正式媒体实现验收。

## 3. FFmpeg/FFprobe 实测

### PATH

- `ffmpeg`：未在 PATH。
- `ffprobe`：未在 PATH。
- `docker`：未在 PATH。

### 已发现的孤立 FFmpeg

全局 Python 包 `imageio_ffmpeg` 包含：

```text
D:\develop\Python\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe
```

实测：

- 版本：FFmpeg 7.1 essentials，Gyan.dev 构建。
- SHA-256：`2CE797A0F88D7F067180338FB227F7B1928EA727BD9A4D7A1D022F7C52AF71A3`
- 配置包含 `--enable-gpl --enable-version3 --enable-static`。
- H.264 编码：`libx264`、硬件 AMF/NVENC/QSV/VAAPI 编码器存在。
- AAC 编码：native `aac` 与 `aac_mf` 存在。
- 容器：`mp4`、`mov` 支持。
- 解码：H.264、HEVC 软件解码器存在。
- 同一目录没有独立 `ffprobe.exe`。

系统常见目录另发现：

```text
C:\Program Files (x86)\Kingsoft\xiezuo\resources\ffmpeg\ffmpeg.exe
```

该文件属于第三方应用的私有运行时，构建和许可状态不明，不用于 CoFrame。

### 可用性判断

当前发现的 FFmpeg：

- 仅能作为能力探测参考；
- 没有配套 FFprobe，不满足项目探测、时间基、流信息和输出校验要求；
- 是 GPLv3 静态构建，是否适合最终分发取决于许可证策略；
- 位于全局 Python 环境，不属于项目锁定依赖；
- 不能写入 Phase 02 正式实现。

## 4. 推荐安装方案

### Windows 开发环境

Phase 02 获得授权后，优先下载项目级、固定版本和校验哈希的官方推荐 Windows 构建，解压到：

```text
.tools/ffmpeg/<version>/bin/ffmpeg.exe
.tools/ffmpeg/<version>/bin/ffprobe.exe
```

通过环境变量或配置注入 `FFMPEG_PATH`、`FFPROBE_PATH`，不修改系统 PATH。

官方入口：

- <https://ffmpeg.org/download.html#build-windows>
- <https://ffmpeg.org/legal.html>

选择时必须记录：

- 构建提供者及下载 URL；
- 版本/tag；
- SHA-256；
- `ffmpeg -version` 完整 configuration；
- LGPL/GPL 状态；
- H.264/AAC/MP4/HEVC 实际能力；
- `ffprobe` 是否同版本。

### 许可候选

1. LGPL 构建：更容易控制分发约束，但可用编码器可能受限。
2. GPL 构建：H.264 等能力更全，但会扩大源码分发义务；最终项目许可未定，不能默认采用。

H.264/AAC 还涉及编解码器专利/分发条件，不能只依据 FFmpeg 源码许可证判断。

### Linux 部署

Linux 不得直接假设发行版包与 Windows 版本行为一致。候选：

- 锁定版本的自建/可信静态构建；
- 与 Windows 同主版本的 Docker 镜像内 FFmpeg；
- CI 和部署镜像固定 SHA/版本并执行同一媒体 smoke test。

## 5. 需要负责人准备的真实测试素材

Phase 02 开始前准备书面授权、可删除副本，并保留原始文件只读：

- 至少 3 台手机的 MP4/H.264/AAC 视频；
- MOV/HEVC 视频；
- 竖屏与旋转元数据；
- 可变帧率；
- 无音轨；
- 单/双声道；
- HDR；
- 损坏或截断文件；
- 不同分辨率、宽高比；
- 一个 1—3 分钟真实活动素材组，用于后续代理和渲染性能初测。

真实素材不得提交 Git；测试记录只保存授权编号、哈希和非敏感元数据。

## 6. Phase 02 预期边界

获得正式授权后，Phase 02 只实现：

- 安全 FFmpeg/FFprobe runner；
- 真实视频导入与真实格式探测；
- metadata、缩略图；
- 代理视频；
- 基础单片段裁剪、多片段拼接；
- H.264/AAC MP4 导出；
- 导出进度、取消、失败恢复；
- FFprobe 输出完整性校验。

不在 Phase 02 实现 CoAlign、EventGraph、StoryOpt、DeltaEdit、正式拍摄 UI、多人上传业务或完整剪辑器。

## 7. 主要风险

| 风险 | 缓解 |
| --- | --- |
| 缺少同版本 FFprobe | Phase 02 启动前安装并验证 |
| 当前 FFmpeg 为 GPLv3 静态构建 | 不纳入产品；先完成许可决策 |
| H.264/AAC 专利与分发 | 单独审查构建和发布方式 |
| Windows/Linux 版本差异 | 固定版本并执行相同样例矩阵 |
| VFR/HDR/旋转不一致 | Phase 02 首轮兼容矩阵实测 |
| CPU 转码耗时/温度 | 使用代理、限并发、进度检查点 |
| 原素材被覆盖 | 原文件只读、派生对象独立存储、哈希校验 |
| FFmpeg 参数注入 | 参数数组、白名单滤镜、禁网络协议 |
| 测试素材版权/隐私 | 书面授权、哈希登记、禁止提交 Git |

## 8. 建议开发顺序

1. 接受产品级 FFmpeg/FFprobe 版本与许可方案。
2. 建立 runner、路径配置和真实版本测试。
3. 实现流式 FFprobe 和输入兼容矩阵。
4. 实现缩略图与代理视频。
5. 实现单段裁剪基线。
6. 实现多段归一化、拼接和输出校验。
7. 增加取消、重试、临时文件清理和完整性测试。
8. 完成真实素材性能记录后再进入 Phase 03。

## 9. Phase 02 启动门禁

- Phase 01 由项目负责人正式确认 `PASS`。
- 提供项目级 `ffmpeg` + `ffprobe` 同版本工具。
- 固定版本、哈希、完整编译配置和许可证结论。
- 准备获授权的真实测试素材。
- 确认媒体存储根目录、配额和备份策略。
- 明确批准进入 Phase 02。

当前未满足工具与素材门禁，不开始 Phase 02。
