# MySQL 8.x 本地配置

## 原则

- 正式服务端主数据库只使用真实 MySQL 8.x。
- 优先使用本机已有 MySQL80 服务。
- 不卸载、不重装、不修改其他项目的数据库和账号。
- 不使用 root 作为 FastAPI 长期运行账号。
- 不在聊天、命令行参数、日志或文档中公开密码。

## 当前状态

- Windows 服务：`MySQL80`。
- 可执行文件：`D:\MySQL\MySQL Server 8.0\bin\mysqld.exe`。
- 客户端版本：8.0.46。
- TCP：`127.0.0.1:3306` 可连接。
- root 无密码登录失败；当前没有可用于初始化的管理凭据。

## 安全初始化

在项目负责人可操作的本机 PowerShell 中运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1
```

脚本会：

1. 通过隐藏输入读取 MySQL 管理账号密码；
2. 使用临时客户端配置而不是命令行明文传递管理密码；
3. 检查 `coframe_dev`/`coframe_test` 是否已存在，默认不覆盖；
4. 创建两个 `utf8mb4` 独立数据库；
5. 创建仅访问各自数据库的 `coframe_app@localhost` 与 `coframe_test_app@localhost`；
6. 在忽略的 `.env` 与 `.env.test` 中保存各自随机密码；
7. 删除临时凭据文件。

如果同名数据库已存在，必须先确认属于 CoFrame，才可使用 `-Force` 重跑。脚本不会删除其他 schema。

## 手工验收

```powershell
$env:COFRAME_ENV_FILE = (Resolve-Path .env.test).Path
.\.venv\Scripts\python.exe -c "from coframe_backend.config import get_settings; from coframe_backend.db.engine import create_database_engine, probe_database; s=get_settings(); e=create_database_engine(s); print(probe_database(e)); e.dispose()"
```

输出应包含 MySQL 8.x 版本、`coframe_test`、`utf8mb4` 和 UTC session time zone。

## 迁移

开发库：

```powershell
$env:COFRAME_ENV_FILE = (Resolve-Path .env).Path
.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.\.venv\Scripts\alembic.exe -c backend/alembic.ini current
.\.venv\Scripts\alembic.exe -c backend/alembic.ini heads
```

只有测试构建会自动执行 downgrade/upgrade，并且强制要求数据库名以 `_test` 结尾。不得对非测试数据库执行降级。

## 已知阻塞

若负责人尚未运行安全初始化脚本，MySQL 集成测试、真实 `/ready` 200、Alembic 实际迁移和 Worker 心跳均标记 `BLOCKED`，不得用 SQLite 或 mock 宣称通过。
