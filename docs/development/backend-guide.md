# 后端开发指南

## 启动 API

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_backend.ps1
```

默认地址：<http://127.0.0.1:8000>。Swagger：<http://127.0.0.1:8000/docs>。

如果 8000 已被其他项目占用，不终止该进程；通过 `APP_HOST`/`APP_PORT` 或直接 Uvicorn 参数使用其他端口。

## API

| API | 行为 |
| --- | --- |
| `GET /health` | 应用进程存活；不依赖数据库 |
| `GET /ready` | 真实执行 MySQL 查询；成功 200，失败 503 |
| `GET /api/v1/system/info` | 项目、阶段、API/契约版本 |

本阶段没有注册、登录、项目、上传或剪辑 API。

## 配置

配置由 Pydantic Settings 从环境变量或 `.env` 读取。`COFRAME_ENV_FILE` 可指定 `.env.test` 等文件。

缺失 `DB_PASSWORD` 时：

- `/health` 仍可运行；
- `/ready` 返回 503；
- Worker 以明确数据库初始化错误退出；
- 不自动回退 SQLite/JSON/内存。

## 数据库层

- SQLAlchemy 2.1 + PyMySQL。
- 池参数、`pool_pre_ping`、连接/读写超时、UTF-8、UTC session。
- `session_scope` 显式提交/回滚。
- UUIDv7 由 `uuid6==2025.0.1` 生成，BINARY(16) 自定义类型往返。
- 不在应用启动时调用 `create_all`；迁移由 Alembic 执行。

## Worker

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_worker.ps1
```

单次探针：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_worker.ps1 -Once
```

Worker 只写 `worker_heartbeats` 工程探针，不领取或伪造媒体任务。Phase 02 才实现任务租约、心跳任务状态、取消和恢复。

## Linux

```bash
python3.12 -m venv .venv
. .venv/bin/activate
uv sync --locked
COFRAME_ENV_FILE=.env uvicorn coframe_backend.main:app --host 127.0.0.1 --port 8000
COFRAME_ENV_FILE=.env python -m coframe_backend.worker.main
```
