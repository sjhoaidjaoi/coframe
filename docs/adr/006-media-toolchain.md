# ADR-006 Phase 02.0 项目级 FFmpeg 媒体工具链

## 决策编号

ADR-006。

## 背景

Phase 02 的媒体探测、缩略图、代理、裁剪、拼接和最终 MP4 导出需要稳定、可复现且同时包含 FFmpeg/FFprobe 的独立工具链。Windows PATH 中没有项目认可的 FFprobe；全局 Python 包 `imageio_ffmpeg` 只有孤立 FFmpeg，不能作为正式依赖。

项目负责人已正式确认 Phase 01 PASS，并授权在 Phase 02.0 安装项目级媒体工具，但不授权开始媒体业务功能。

## 约束

- 不改系统 PATH、注册表或全局 Python 环境。
- 不将 FFmpeg 二进制提交 Git 或打入 Android APK。
- 必须来自可信 Windows AMD64 来源，固定稳定版本、归档哈希和二进制哈希。
- FFmpeg 与 FFprobe 必须来自同一发行包和匹配版本。
- CPU 软件编码是可复现基线，不依赖 GPU。
- 当前只批准内部研发、测试和算法验证。
- 公开分发前必须单独完成 GPL、对应源码、许可声明和编解码器专利审查。

## 候选方案

| 方案 | 结果 |
| --- | --- |
| A. 项目级固定 Gyan.dev 9.1 Essentials | 采用 |
| B. 使用全局 `imageio_ffmpeg` 孤立 FFmpeg | 拒绝；没有 FFprobe、难以独立锁版本 |
| C. 使用第三方桌面软件内部 FFmpeg | 拒绝；来源、构建和许可不明 |
| D. 追踪每日 Git 构建或浮动 latest | 拒绝；不可复现 |
| E. 系统包管理器全局安装 | 本阶段拒绝；改变全局环境且不满足项目目录锁定 |

## 最终决定

Windows 开发环境采用：

- FFmpeg/FFprobe 9.1；
- Gyan.dev release essentials ZIP；
- 项目目录 `.tools/ffmpeg/9.1`；
- 固定归档、发布者 SHA-256 和两个二进制的 SHA-256；
- 通过 `scripts/setup_ffmpeg.ps1` 安装/复用；
- 通过 `scripts/check_ffmpeg.ps1` 验证版本、哈希和必需能力；
- 通过 `scripts/test_ffmpeg_smoke.ps1` 运行真实合成媒体测试。

锁文件为 [ffmpeg.lock.json](../../infra/toolchains/ffmpeg.lock.json)，安装说明见[FFmpeg 安装与验证](../development/ffmpeg-setup.md)。

## 选择理由

- 官方 FFmpeg Windows 下载入口提供 Gyan.dev 构建链接。
- Essentials 包含本项目基线所需的 libx264、native AAC、HEVC 解码、MP4/MOV 和基础过滤器。
- 固定版本和哈希避免浮动下载造成不可复现。
- 独立进程便于限制参数、协议、超时和资源，不与 FastAPI/Android 直接链接。
- 项目级目录不会破坏其他应用或系统环境。

## 许可判断

该构建 README 声明 GPL v3，配置包含 `--enable-gpl`、`--enable-version3` 和 `--enable-static`。当前仅内部使用，不公开分发。

需要明确：

- 独立进程调用不等于当然免除所有 GPL 义务；
- 分发 FFmpeg 二进制时仍需满足对应源码和许可证要求；
- H.264/AAC 还可能涉及独立于 FFmpeg 源码许可证的专利/许可问题；
- GPL FFmpeg 不会自动把整个 CoFrame 源码统一定为 GPL，也不能据此宣称所有分发义务已解决；
- Android Media3/应用包与后端媒体工具必须保持隔离；
- 不得在最终许可策略未决定时公开发布安装包或 Docker 镜像。

审查依据：

- <https://ffmpeg.org/legal.html>
- <https://www.gnu.org/licenses/gpl-faq.html>
- <https://ffmpeg.org/download.html#build-windows>
- <https://www.gyan.dev/ffmpeg/builds/>

## 风险

- 未签名二进制依赖发布者的 HTTPS 和校验文件。
- GPLv3 静态构建限制公开发行方案。
- H.264/AAC 专利和商业化条件未审查。
- Windows 实测不代表 Linux/Docker 兼容。
- 合成 smoke test 不覆盖真实手机 VFR、HEVC、HDR、旋转和音轨差异。

## 后续验证

- Phase 02.1 用获授权真实手机素材复测同一能力矩阵；
- Phase 11 完成 Android Media3 与服务端 FFmpeg 的一致性验证；
- Phase 14 完成 SBOM、许可证、源码提供和公开发行审查；
- Linux/Docker 环境建立后固定同主版本工具并重跑 smoke test。

## 重新评估条件

公开发行需要更宽松的分发方案、真实素材证明当前构建不兼容、安全维护状态恶化、Linux 部署要求与 Windows 行为不一致，或专利/许可审查要求更换构建。任何替换都必须更新锁文件、哈希、构建配置、许可证记录和完整测试。
