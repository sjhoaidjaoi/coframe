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

脚本使用 PowerShell 5.1 兼容的密码学随机数 API，不打印生成的密码。重跑安全规则：

- 如果两个 `.env` 完整且两个专用账号均可连接，只验证，不修改数据库、账号或密码；
- 如果发现同名数据库/账号但当前 `.env` 无法验证，脚本默认拒绝继续，不删除数据库，也不通过 `ALTER USER` 重置密码；
- 只有显式 `-RepairCredentials` 且输入 `REPAIR COFRAME` 后，才允许重置/解锁两个 CoFrame 专用账号；
- 不再提供 `-Force` 覆盖选项；
- 不删除或清空任何已有数据库。

### 已有部分初始化状态的安全修复

如果上一次执行已经在 MySQL 中创建了数据库或专用账号，但 `.env` 尚未生成完整，正常重跑会只输出状态并安全停止。确认这些 `coframe_dev`、`coframe_test`、`coframe_app`、`coframe_test_app` 资源属于 CoFrame 后，使用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1 -RepairCredentials
```

流程会：

1. 隐藏输入管理密码；
2. 输出 MySQL 版本、端口、监听地址、`skip_name_resolve`；
3. 输出现有 CoFrame 数据库、账号 Host、认证插件、锁定状态和库级权限；
4. 要求手工输入 `REPAIR COFRAME` 作为归属确认；
5. 只重置或解锁 `coframe_app`、`coframe_test_app`，补充对应数据库授权；
6. 不使用 `DROP DATABASE`/`DROP USER`；
7. 在专用账号真实连接验证成功后，才替换 `.env`/`.env.test`。

### 脱敏错误诊断

专用账号验证会显式传入 `--database`，并保留可解析的 MySQL 错误码。常见分类：

| MySQL 错误 | 分类 | 含义 |
| --- | --- | --- |
| 1045 | `AUTHENTICATION_FAILED` | 账号 Host、密码或认证插件不匹配 |
| 1044 | `DATABASE_PERMISSION_DENIED` | 账号存在但没有目标数据库权限 |
| 1049 | `DATABASE_NOT_FOUND` | 目标数据库不存在 |
| 2002/2003 | `SERVER_UNREACHABLE` | 服务、监听地址或端口不可达 |
| 2059 | `AUTH_PLUGIN_INCOMPATIBLE` | 客户端与账号认证插件不兼容 |
| 1130 | `ACCOUNT_HOST_NOT_ALLOWED` | 账号 Host 不匹配 |
| 3118 | `ACCOUNT_LOCKED` | 账号被锁定 |

输出不包含密码、完整连接字符串或客户端配置文件路径。此前“dedicated development account validation failed”已定位为验证命令未指定 `--database`，却比较 `SELECT DATABASE()` 结果，属于脚本验证缺陷，而非已确认的账号密码故障。

只检查本地配置、不修改且不提示管理密码：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1 -ValidateOnly
```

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
