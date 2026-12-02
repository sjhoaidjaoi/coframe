# CoFrame 本地开发环境

## 当前阶段

Phase 02.2。包含 Phase 01 工程基线、项目级媒体工具锁、Phase 02.1 媒体导入/探测、MySQL 元数据、本机只读 API/CLI、Android 环境验证页，以及本阶段同步缩略图/代理 CLI 与派生只读 API。裁剪、拼接、导出和异步 Worker 仍未授权。

## 已安装的隔离工具

| 工具 | 实际版本/路径 |
| --- | --- |
| Python | 3.12.16，`.tools/python/cpython-3.12-windows-x86_64-none/python.exe` |
| 虚拟环境 | `.venv` |
| JDK | Temurin 17.0.21.1，`.tools/jdk17/jdk-17.0.21.1+2` |
| Gradle Wrapper | 9.6.0，`android/gradlew.bat` |
| Android SDK | `.tools/android-sdk` |
| Android Platform | API 37.1 |
| Build Tools | 37.0.0 |
| Platform Tools | 37.0.3 |
| FFmpeg/FFprobe | 9.1 Gyan.dev Essentials，`.tools/ffmpeg/9.1` |
| uv | 0.13.10，`.tools/bin/uv.exe` |

系统 Python 3.14.2、JDK 21、MySQL 8.0 服务及其他软件没有被卸载或替换。`.tools`、`.venv`、`.env`、`.env.test` 和 `docs.zip` 均被 Git 忽略。

## Windows 快速检查

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_environment.ps1
```

该脚本只读取环境，不改 PATH，不连接业务数据库。

## 重建 Python 环境

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_backend.ps1 -Reinstall
```

脚本使用 `uv sync --locked --link-mode copy`。Windows 沙箱可能无法读取 uv 默认硬链接，因此本项目显式用复制模式。Linux 开发环境可直接使用：

```bash
python3.12 -m venv .venv
. .venv/bin/activate
uv sync --locked
```

## 配置顺序

1. 阅读 [MySQL 配置](mysql-setup.md)，在本地终端运行安全初始化脚本。
2. 阅读 [后端指南](backend-guide.md)，启动 API 和 Worker。
3. 阅读 [FFmpeg 安装与验证](ffmpeg-setup.md)，安装/校验项目级媒体工具。
4. 阅读 [Android 配置](android-setup.md)，构建并安装 APK。
5. 按 [测试指南](testing-guide.md) 执行复检。

不要把数据库密码、Token、真实素材或 Android 签名密钥写入 Git。
