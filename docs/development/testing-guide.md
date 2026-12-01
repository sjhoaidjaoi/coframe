# Phase 01/02.0 测试指南

## 单元测试与静态检查

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe
.\.venv\Scripts\python.exe -m pytest -q
```

## 真实 MySQL 集成测试

先完成 [MySQL 配置](mysql-setup.md)，然后：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_backend_tests.ps1 -Integration
```

脚本设置 `COFRAME_ENV_FILE=.env.test` 和 `COFRAME_RUN_MYSQL_TESTS=1`。测试要求数据库名以 `_test` 结尾，执行真实迁移、ORM 插入/读取/唯一约束/回滚、Worker 心跳和 `/ready`。

## Android

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_android.ps1
```

JVM 单测覆盖 JSON 解析、无效 URL、网络失败、后端/数据库状态分离和成功状态。Compose instrumentation 测试需要设备/模拟器，使用：

```powershell
Set-Location android
.\gradlew.bat connectedDebugAndroidTest
```

没有设备时必须标记 `NOT_RUN`。

## Windows PowerShell 5.1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test_powershell51.ps1
```

该检查用 Windows PowerShell 5.1 解析全部脚本，并回归安全随机密码、错误脱敏和 MySQL 安全初始化静态约束。

## FFmpeg/FFprobe

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test_ffmpeg_smoke.ps1
```

`setup_ffmpeg.ps1` 已存在正确哈希时只复用；`check_ffmpeg.ps1` 验证锁、版本和能力；`test_ffmpeg_smoke.ps1` 在 Git 忽略目录生成合成媒体、FFprobe JSON、缩略图、代理、裁剪、拼接和损坏输入测试。

合成媒体测试通过不等于真实手机素材兼容通过。真实素材未提供或未获内部授权时 `AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=BLOCKED`；完整兼容矩阵仍需独立记录。

## 授权真实媒体审计

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts\media_audit\audit_media.ps1 `
  -MediaRoot "<authorized-media-root>" `
  -Manifest "<authorized-manifest.json>" `
  -Output ".tools\media-audit\audit.json"
```

工具只处理 manifest 中明确授权的文件，验证锁定工具哈希，读取 PTS/DTS/帧间隔并执行视频/音频完整解码。输出不得位于真实媒体根内，已存在的输出文件不会被覆盖。

## 汇总检查

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_phase01.ps1
```

要求数据库时加 `-RequireDatabase`。

## 结果解释

- `PASS`：命令实际退出 0。
- `FAIL`：实际测试或构建失败。
- `BLOCKED`：缺少凭据、SDK、设备或必须由负责人完成的条件。
- `NOT_RUN`：未执行；不得用设计或代码检查代替。
