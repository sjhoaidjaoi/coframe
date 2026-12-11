# CoFrame 可复现开发环境

更新日期：2026-12-10

## 0. R00.2 命令控制层环境

| 项 | 值 |
| --- | --- |
| 代码位置 | `workbench/`（Node ESM，`type: module`） |
| Node 要求 | `>= 22`；R00.2-R1 最终实测 v24.22.2 |
| npm | 最终真实测试可用；受管沙箱的进程创建曾失败，已在负责人批准的沙箱外执行 |
| 依赖 | workbench 无第三方依赖；复用 FreeCut 已安装 Playwright |
| 测试 | `cd workbench && npm test`（最终 172 项） |
| 集成测试前置 | FreeCut `dist/` 已构建（`--build` 或 `scripts/r00_1/setup_freecut.ps1`） |
| CLI | `node workbench/bin/coframe-edit.mjs help` |
| 证据目录 | `.tools/r00.2/{logs,evidence,artifacts,workspace}` |

## 1. 当前实测

| 项 | 值 |
| --- | --- |
| OS | Windows，本项目在 `C:\Users\wangiii\Desktop\coframe` |
| Shell | PowerShell |
| Python | `.venv` = 3.12.16 |
| Node | v24.22.2 |
| npm | 11.19.1 |
| Git | 2.56.0.windows.2 |
| Java | 系统 Java 可用；项目 JDK 17 位于 `.tools/jdk17/jdk-17.0.21.1+2` |
| Android | Gradle Wrapper 9.6.0；本地 SDK `.tools/android-sdk` |
| FFmpeg | `.tools/ffmpeg/9.1`，GPLv3，仅开发/测试 |
| MySQL | 最近记录 8.0.46，Alembic `0011_phase070`；本次服务实时状态无法读取 |

Windows Service Control Manager 在当前沙箱不可访问。`CURRENT_STATE.md` 因此把 MySQL/API 服务实时状态标为 `UNVERIFIED`。

## 2. 环境变量名称

不要记录值。`.env.example` 中的变量：

```text
APP_ENV
APP_NAME
APP_HOST
APP_PORT
LOG_LEVEL
DB_HOST
DB_PORT
DB_NAME
DB_USER
DB_PASSWORD
DB_POOL_SIZE
DB_POOL_RECYCLE
DB_CONNECT_TIMEOUT
CORS_ORIGINS
MEDIA_ROOT
MEDIA_TEST_ROOT
MEDIA_QUOTA_GIB
MEDIA_MIN_FREE_GIB
MEDIA_SCOPE_CODE
MEDIA_RETENTION_POLICY
MEDIA_MAX_FILE_BYTES
MEDIA_MAX_DURATION_US
MEDIA_PROBE_TIMEOUT_SECONDS
MEDIA_DECODE_TIMEOUT_SECONDS
MEDIA_MAX_TOOL_OUTPUT_BYTES
MEDIA_MAX_FRAME_SAMPLES
MEDIA_CHUNK_SIZE_BYTES
MEDIA_API_ENABLED
FFMPEG_PATH
FFPROBE_PATH
WORKER_ID
WORKER_POLL_INTERVAL
```

额外测试/任务变量可从源码读取；不要在文档中写真实密码。

## 3. 安装与初始化

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_ffmpeg.ps1
```

重建 Python 环境时脚本使用 `uv sync --locked --link-mode copy`。不要跨平台复制 `.venv` 或 Windows FFmpeg 二进制。

## 4. 数据库

```powershell
$env:COFRAME_ENV_FILE='.env.test'
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
```

不要显示 `.env` 内容。正式迁移升级前先核对目标和备份。

## 5. 后端与 Worker

优先使用仓库脚本：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_backend.ps1
```

也可使用 `pyproject.toml` 定义的 `coframe-api`、`coframe-worker` 和 `coframe-media` 入口。具体启动参数以 `docs/development/backend-guide.md` 和源码为准。

## 6. FreeCut CoFrame 模式

```powershell
cd C:\Users\wangiii\Desktop\coframe\.tools\freecut-upstream
npm run dev:coframe
```

生产预览：

```powershell
cd C:\Users\wangiii\Desktop\coframe\.tools\freecut-upstream
npm run build:coframe
npm run preview:coframe
```

默认地址：

```text
开发：http://127.0.0.1:5173/
预览：http://127.0.0.1:4174/
```

## 7. 测试

旧 CoFrame：

```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_storyopt.py tests/test_eventgraph.py tests/test_eventgraph_metrics.py backend/tests/test_storyopt_contracts.py backend/tests/test_eventgraph_contracts.py
.venv\Scripts\python.exe -m ruff check backend/src algorithms/src contracts/src evaluation/src backend/tests tests
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
```

FreeCut：

```powershell
cd .tools\freecut-upstream
npm run test:run
npm run headless:test:node
$env:PATH='C:\Users\wangiii\Desktop\coframe\.tools\ffmpeg\9.1\bin;' + $env:PATH
npm run headless:test:chrome
npm run lint
npm run build:coframe
```

Chrome/Node/fallow/Alembic 需要本机回环或依赖代理；沙箱阻断写 `BLOCKED_BY_SANDBOX` 后在有权限环境重跑。

## 8. Android

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_android.ps1
```

详细工具链和真机要求见 `docs/development/android-setup.md`。

## 9. 文档检查

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agent/check_handoff_docs.ps1
```

## 10. 常见问题

- 本地回环被沙箱拒绝：记录环境错误，不修改产品代码规避。
- Windows 符号链接/Service Manager 权限不足：使用已授权环境重跑。
- 不得复制旧 `.venv`、硬链接缓存或 Windows 二进制到其他平台。
- 服务实时状态不明时写 `UNVERIFIED`，不要根据历史日志声称正在运行。

