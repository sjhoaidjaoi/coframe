# Phase 01 测试指南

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
