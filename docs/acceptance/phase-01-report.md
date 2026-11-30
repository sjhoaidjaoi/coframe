# CoFrame Phase 01 验收报告

## 1. Phase 01 实际完成范围

本阶段已建立可构建的 Monorepo、隔离 Python 3.12 环境、FastAPI 基础服务、SQLAlchemy/PyMySQL 连接层、Alembic 首个迁移、独立 Worker 空闲框架、四个算法包边界、Kotlin/Compose Android 工程、JVM 测试、CI 配置和开发文档。

未实现用户注册登录、项目管理、素材上传、媒体处理、拍摄/剪辑、核心算法和 Phase 02 功能。

当前建议状态：**BLOCKED**。代码与 Android 工程可运行，但本机没有 MySQL 管理凭据，且没有 Android 设备/模拟器，尚未完成“真实 MySQL 迁移/集成测试”和“APK 安装运行/Android→FastAPI”验收。

## 2. Phase 00 收尾修正

- Phase 00/V1.1 设计验收已由项目负责人发送 Phase 01 指令正式确认。
- 已保留初次 `BLOCKED` 和 `PASS_CANDIDATE` 历史，不抹除失败记录。
- 已修正 7.1 节布尔冲突判断：交集非空才是 `must/forbidden` 直接冲突。
- 案例输出：`must=1, forbidden=1 -> true`；`must=1, forbidden=0 -> false`。
- MySQL 表述统一为 MySQL 8.x；现有服务优先，8.4 LTS 仅为候选。

### 2.1 Windows PowerShell 5.1 MySQL 初始化修复

验收执行时 `scripts/setup_mysql.ps1` 报错：

```text
[System.Security.Cryptography.RandomNumberGenerator] does not contain a method named 'Fill'.
```

原因：Windows PowerShell 5.1 使用 .NET Framework，公开 API 不包含 `RandomNumberGenerator.Fill(byte[])`。

实际修复：

- 新增 `scripts/lib/CoFrame.PasswordTools.psm1`；
- 新增 `scripts/lib/CoFrame.MySqlTools.psm1` 与 `scripts/tests/test_powershell51.ps1`；
- 使用 `RandomNumberGenerator.Create()` + `GetBytes($bytes)`，在 `finally` 中 Dispose；
- 保留 32 个安全随机字节，即 256-bit 熵；Base64URL 去 padding 后长度为 43；
- `setup_mysql.ps1` 改为调用该模块；
- 普通重跑不再执行 `ALTER USER`；只有显式修复选项和归属确认才重置专用账号；
- 不包含 `DROP DATABASE` 或 `DROP USER`；
- 已有有效 `.env`/`.env.test` 时仅验证连接，不修改账号或密码；
- 发现同名数据库/账号但无法由当前 `.env` 验证时安全拒绝，不做任何修改；
- 增加 `-ValidateOnly`，只检查配置，不提示管理密码、不写文件、不改数据库。

Windows PowerShell 5.1 实测：

- 版本：`5.1.26100.9818`；
- 密码模块生成 2000 个样本，2000 个唯一值，长度均为 43，全部匹配 Base64URL 格式；没有输出任何密码；
- `scripts/**/*.ps1` 与 `.psm1` 共 12 个文件解析，0 语法错误；
- 未发现 `RandomNumberGenerator.Fill`、`-AsHashtable`、`-Parallel`、null-coalescing、`?.` 或 `$PSStyle` 等 PowerShell 7 专用用法；
- `check_environment.ps1`、`run_backend_tests.ps1`、`setup_backend.ps1` 已在 Windows PowerShell 5.1 实际运行，退出码均为 0；
- 当前 `.env` 因 `DB_PASSWORD` 为空仍是不完整配置，`.env.test` 不存在；`-ValidateOnly` 按设计退出 1，并验证 `.env` 文件哈希前后不变。

因此，MySQL 凭据初始化阻塞的脚本兼容问题已修复；真实数据库创建仍需负责人在本机安全输入管理密码。

### 2.2 MySQL 专用账号验证故障修复

后续执行显示：

```text
Dedicated development account validation failed.
```

根因不是已确认的账号密码错误。旧验证逻辑未向 MySQL 客户端传入 `--database=coframe_dev`，但使用 `SELECT DATABASE()` 与数据库名比较。客户端未选择默认数据库时该值为空，因此正确账号也会被判失败。

修复：

- 专用连接显式传入目标数据库，并同时查询 `DATABASE()`、`CURRENT_USER()`、`VERSION()`；
- 保留脱敏 MySQL 错误码：1045/1044/1049/2002/2003/2059/1130/3118 等；
- 管理员阶段输出服务端版本、端口、bind address、`skip_name_resolve`；
- 输出 CoFrame 账号的 Host、认证插件、锁定状态与库级权限；
- 根据 `skip_name_resolve` 选择 `localhost` 或 `127.0.0.1` 作为专用账号 Host；
- 新增显式 `-RepairCredentials`。在重置任何已有 CoFrame 账号前，要求输入 `REPAIR COFRAME`，不清空数据库，不修改其他账号；
- 临时 `.env` 与 `.env.test` 使用同卷临时文件，并在双账号验证成功后发布；发布失败恢复原配置。

本轮真实验证：

- PowerShell 5.1 下 12 个脚本解析，0 错误；
- 安全随机密码 2000 样本全部唯一，长度为 43；
- 脱敏诊断函数对 1045/1044/1049/2003/2059/1130/3118 分别输出对应分类，合成密码和本地绝对路径被替换；
- 含特殊字符的合成 MySQL client option 文件可被客户端解析，输出密码被客户端掩码，未打印合成密码；
- `.env` + SQLAlchemy `URL.create()` 对含特殊字符的合成密码保持值往返，并使用隐藏密码的字符串表示；
- 当前 `.env` 的 `DB_PASSWORD` 为空、`.env.test` 不存在；`-ValidateOnly` 返回 1，`.env` 哈希不变且无临时文件残留；
- 真实 root 登录、现有账号诊断、修复和数据库迁移仍需负责人在本机交互式输入管理密码。

## 3. 实际文件变更

### 新增

- Git/Monorepo：`.github/`、`.dockerignore`、`algorithms/`、`android/`、`backend/`、`contracts/`、`evaluation/`、`infra/`、`tests/`、`pyproject.toml`、`uv.lock`、`.env.example`、`.env`（忽略）。
- 后端：配置、JSON 日志、请求 ID、异常处理、数据库 engine/session/UUID 类型/ORM、API、Worker、Alembic 配置与 `0001_phase01` 迁移。
- Android：AGP/Gradle Wrapper、Compose 页面、真实 health/ready/info HTTP 客户端、状态 ViewModel、SharedPreferences 服务地址、CameraX/Media3 依赖、图标与 Debug 明文网络隔离。
- 测试：配置/API/UUIDv7/Worker/MySQL 集成/算法依赖边界；Android JSON、ViewModel、Compose instrumentation。
- 脚本：环境、Python、MySQL、后端、Worker、测试、Android、Phase 01 复检。
- PowerShell 5.1 修复：新增密码模块，重写 MySQL 配置重复执行逻辑。
- 文档：`docs/development/*`、ADR-005 和本报告。

### 修改

- `README.md`、`AGENTS.md`、`docs/08-technology-selection.md`、`docs/10-risk-register.md`、`docs/11-development-roadmap.md`、`docs/14-requirements-traceability.md`。
- Phase 00/00.1 验收报告追加正式验收和更正记录。

### 删除

无。用户文件 `docs.zip` 保留且被忽略。

## 4. 实际项目目录树

以下排除 `.git/`、`.tools/`、`.venv/`、Gradle/Python 缓存、构建输出和 `docs.zip`；这些目录均由工具生成或用户原有。

```text
coframe/
├── .env.example
├── .dockerignore
├── .github/workflows/{backend-ci,android-ci}.yml
├── AGENTS.md
├── README.md
├── pyproject.toml
├── uv.lock
├── algorithms/
│   ├── README.md
│   └── src/{coalign,eventgraph,storyopt,deltaedit}/{__init__.py,README.md}
├── android/
│   ├── build.gradle.kts
│   ├── settings.gradle.kts
│   ├── gradle.properties
│   ├── gradlew, gradlew.bat
│   ├── gradle/wrapper/{gradle-wrapper.jar,gradle-wrapper.properties}
│   └── app/
│       ├── build.gradle.kts
│       └── src/{main,debug,test,androidTest}/...
├── backend/
│   ├── alembic.ini
│   ├── migrations/{env.py,script.py.mako,versions/0001_phase01_foundation.py}
│   ├── src/coframe_backend/{config.py,main.py,middleware.py,logging_config.py,errors.py}
│   ├── src/coframe_backend/{api,db,worker}/...
│   └── tests/{test_api,test_config,test_uuid7,test_worker,test_mysql_integration}.py
├── contracts/{README.md,src/coframe_contracts/__init__.py}
├── docs/
│   ├── ...V1.1设计文档与算法/ADR/参考资料...
│   ├── development/{local-setup,mysql-setup,backend-guide,android-setup,testing-guide,dependency-lock}.md
│   └── acceptance/{phase-00-report,phase-00-revision-01-report,phase-01-report}.md
├── evaluation/{README.md,src/coframe_evaluation/__init__.py}
├── infra/{backend.Dockerfile,docker-compose.yml}
├── scripts/{check_environment,setup_backend,setup_mysql,start_backend,start_worker,run_backend_tests,build_android,check_phase01,check_phase00_docs}.ps1
└── tests/test_algorithm_boundaries.py
```

## 5. 当前环境真实版本

| 项 | 实测 |
| --- | --- |
| OS | Windows NT 10.0.26200.0，AMD64 |
| CPU | AMD Ryzen 9 8945HX，32 logical processors |
| Git | 2.56.0.windows.2 |
| 系统 Python | 3.14.2（保留） |
| 项目 Python | 3.12.16（uv 隔离） |
| uv | 0.13.10 |
| 系统 Java | 21.0.12.1（保留） |
| 项目 JDK | Temurin 17.0.21.1 |
| Gradle Wrapper | 9.6.0 |
| Android SDK | Project-local；API 37.1、Build Tools 37.0.0、Platform Tools 37.0.3 |
| Android Studio | 未发现；命令行构建可用 |
| FFmpeg/FFprobe | 未在 PATH；Phase 02 处理 |
| Docker | 未在 PATH；Compose 未运行 |
| MySQL | 客户端 8.0.46；MySQL80 service Running；3306 TCP 成功 |
| Android 设备 | `adb devices` 为空 |

## 6. Python 虚拟环境及锁定

- `.venv` 由 uv 使用 CPython 3.12.16 创建。
- `uv.lock` 解析 41 个包。
- 直接运行依赖：FastAPI 0.165.0、Uvicorn 0.55.0、SQLAlchemy 2.1.9、Alembic 1.20.1、Pydantic 2.14.4、pydantic-settings 2.16.3、PyMySQL 1.2.4、cryptography 50.0.2、uuid6 2025.0.1。
- 开发依赖：HTTPX 0.29.0、Pytest 9.2.0、Ruff 0.17.6、Mypy 2.4.1。
- `uv sync --locked --link-mode copy` 成功。
- 未安装 NumPy/SciPy/OpenCV/NetworkX/OR-Tools 或 AI 模型。

## 7. MySQL 真实服务端

- `MySQL80` 服务真实运行。
- `127.0.0.1:3306` 真实 TCP 可连接。
- 客户端 8.0.46。
- 尝试 `root` 无密码登录收到 `ERROR 1045`，未获得管理权限。
- `SELECT VERSION()`、`SELECT DATABASE()` 等服务端查询尚未执行；服务端版本为 `NOT_VERIFIED`，不把客户端版本冒充服务端版本。
- `coframe_dev`/`coframe_test`、专用账号尚未创建。

## 8. 数据库连接测试

| 检查 | 状态 |
| --- | --- |
| SQLAlchemy/PyMySQL engine 实现 | 代码存在 |
| pool pre_ping/timeouts/UTC/utf8mb4 | 代码存在 |
| 真实连接 | BLOCKED（无凭据） |
| 真实 MySQL 单测 | 4 个集成 tests 被跳过 |
| SQLite/JSON fallback | 未发现，依赖边界测试覆盖 |

负责人需先在本机运行 `scripts/setup_mysql.ps1`。脚本不接收聊天密码，不修改其他 schema。

## 9. 数据库表及迁移

首个迁移 `0001_phase01` 包含：

- `users`：BINARY(16) UUIDv7、唯一邮箱、密码哈希、状态、row version、UTC DATETIME(6)；
- `worker_heartbeats`：工程探针、Worker ID、状态、版本、开始/最后心跳；
- 状态 CHECK、主键、唯一约束和心跳索引。

`alembic heads` 实际返回 `0001_phase01 (head)`。真实 `upgrade/current` 和 MySQL 表检查因凭据缺失为 `BLOCKED`。没有创建全部后续业务表，也没有使用 `create_all`。

## 10. FastAPI 启动与真实响应

服务以 `scripts/start_backend.ps1` 真实运行于 `127.0.0.1:8000`。

| API | 实际结果 |
| --- | --- |
| `/health` | HTTP 200，`status=alive` |
| `/ready` | HTTP 503，`database=unavailable`（符合当前缺少数据库配置） |
| `/api/v1/system/info` | HTTP 200，Phase 01、API v1、contract v1 |
| `/docs` | HTTP 200 |
| `/openapi.json` | HTTP 200 |

所有响应带 request ID。响应未返回密码或连接字符串。

## 11. Worker

- 独立入口：`python -m coframe_backend.worker.main`。
- 支持 `--once`、配置加载、日志、空闲轮询、信号停止、有限退避和数据库初始化检查。
- 当前 `.env` 无密码，真实单次启动实际输出 `worker_database_initialization_failed`，错误类型 `ConfigurationError`，退出码 1。
- 正常连接 MySQL、写真实 heartbeat、空闲运行和优雅退出：`BLOCKED`，等待 MySQL 凭据。
- 没有伪造媒体任务 SUCCESS。

## 12. Android 构建

实际执行：

```powershell
.\gradlew.bat assembleDebug
.\gradlew.bat lintDebug
.\gradlew.bat testDebugUnitTest
```

三次最终任务退出码 0。首次构建曾因 compileSdk 36 与 Compose AAR 要求 API 37.1 冲突而失败，后按官方 AAR 元数据修复并记录 ADR-005。

Lint：0 errors、1 accepted warning（Gradle 9.9.3 已发布，但本项目依据 AGP 9.5 兼容表固定 9.6.0）。

## 13. APK 路径及大小

`android/app/build/outputs/apk/debug/app-debug.apk`

- 大小：47,984,115 bytes。
- SHA-256：`1EE154765791191FA55423A39520A84657CEE88D63C47C12D7C4DF02099F50C5`。

## 14. 真机/模拟器安装

`adb devices -l` 返回空列表。没有安装系统镜像，也没有启动模拟器。

APK 安装、首页显示、真实设备 HTTP、网络断开重试和 Android→FastAPI 端到端验证均标记 `NOT_RUN`，未生成虚假截图。

## 15. Ruff 与类型检查

- Ruff：`All checks passed!`，退出码 0。
- Mypy strict：`Success: no issues found in 23 source files`，退出码 0。

## 16. Pytest

- 当前无数据库：17 passed，4 skipped，0 failed。
- 4 个 skipped 均为真实 MySQL 集成测试，原因是没有 `.env.test` 专用凭据。
- UUIDv7 测试覆盖 version/variant、16 字节往返、线程并发唯一性与时间戳前缀顺序；不声称严格全局单调或绝对无碰撞。
- 存在一个上游 Starlette TestClient/httpx 迁移 warning；不影响测试通过，记录为依赖治理事项。

## 17. MySQL 集成

已编写但未执行：

- 真实 MySQL 8.x 与 utf8mb4 查询；
- 测试库迁移 downgrade/upgrade；
- ORM 插入/读取；
- 唯一约束；
- 事务回滚；
- Worker 真实 heartbeat；
- `/ready` 200。

所有 MySQL integration 测试强制检查数据库名以 `_test` 结尾。当前状态 `BLOCKED`。

## 18. CI

- `backend-ci.yml`：Ubuntu、Python 3.12、MySQL 8.0 service、lock install、Ruff、Mypy、Alembic、Pytest。
- `android-ci.yml`：JDK 17、API 37.1、Build Tools 37、assemble/lint/unit。
- 两份 YAML 已用 PyYAML 解析。
- 没有 GitHub remote、没有 push/PR，因此远程 Actions 未运行，状态 `NOT_RUN`。

## 19. 实际命令和退出码

| 命令 | 结果 | 退出码 |
| --- | --- | --- |
| `uv lock` | 41 packages resolved | 0 |
| `uv sync --locked --link-mode copy` | 安装成功 | 0 |
| `ruff check .` | 通过 | 0 |
| `mypy` | 23 files，通过 | 0 |
| `pytest -q` | 17 passed，4 skipped | 0 |
| `alembic heads` | `0001_phase01 (head)` | 0 |
| FastAPI HTTP smoke | health/info/docs/openapi 200；ready 503 | 0 |
| `worker --once` | 明确配置错误 | 1（预期，数据库未配置） |
| `gradlew assembleDebug` | APK 生成 | 0 |
| `gradlew lintDebug` | 0 errors，1 accepted warning | 0 |
| `gradlew testDebugUnitTest` | 5 passed | 0 |
| `adb devices -l` | 无设备 | 0 |
| root 无密码 MySQL | Access denied | 1 |

Phase 01 汇总复检 `scripts/check_phase01.ps1` 实际输出（`2026-11-30T12:38:21.0856832Z`）：

```json
{
  "failures": [],
  "blockers": [
    "MYSQL_INTEGRATION_NOT_RUN: .env.test is absent",
    "ANDROID_DEVICE_NOT_RUN: adb has no connected device"
  ],
  "notes": ["REMOTE_CI_NOT_RUN: repository has no remote"],
  "check_status": "PASS",
  "stage_status": "BLOCKED"
}
```

`check_status=PASS` 只表示已执行的代码检查通过；`stage_status=BLOCKED` 是阶段验收结论。

## 20. 安全及隐私检查

- `.env`、`.env.test`、`.tools`、`.venv`、`docs.zip`、`android/local.properties` 均被 Git 忽略。
- `.env.example` 不含密码。
- MySQL 初始化脚本隐藏输入管理密码、使用临时 client 配置、限制临时文件访问并清理。
- FastAPI `/ready` 不回传敏感连接信息；请求日志不记录 headers/password。
- Worker 日志只记录错误类型，不打印连接凭证。
- Debug cleartext 仅由 debug manifest 开启；main/release manifest 不默认允许明文。
- 没有远程仓库、没有 push、没有公开附件 Release。

## 21. 未解决与阻塞

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 本机现有 MySQL 服务连接 | BLOCKED | 缺乏管理凭据 |
| coframe_dev/test 及账号 | BLOCKED | 同上 |
| Alembic 真实 upgrade/current | BLOCKED | 同上 |
| MySQL集成 tests | BLOCKED（4 skipped） | 同上 |
| Worker 正常心跳/空闲/优雅退出 | BLOCKED | 同上 |
| Android 安装与运行 | NOT_RUN | 无设备/模拟器 |
| Android/FastAPI 真机通信 | NOT_RUN | 无设备 |
| Remote GitHub CI | NOT_RUN | 无远程仓库和 push |
| 算法/媒体业务 | 按阶段未实现 | 不属于 Phase 01 |

## 22. 项目负责人需要手动完成的验收步骤

1. 在本机交互式 PowerShell 运行：

   ```powershell
   Set-Location C:\Users\wangiii\Desktop\coframe
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_mysql.ps1
   ```

   按提示隐藏输入 MySQL 管理密码；不要把密码发到聊天。

2. 运行：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_backend_tests.ps1 -Integration
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_worker.ps1 -Once
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_backend.ps1
   ```

3. 用另一终端确认 `/ready` 200、`coframe_dev`/`coframe_test` 和迁移版本。
4. 连接已授权 Android 设备或启动模拟器，安装 APK，设置后端地址，核对后端与 MySQL 两个状态。
5. 把实际输出交给项目负责人复核。不得由开发者代替负责人输入密码。

## 23. 下一阶段前置条件

- Phase 01 正式 PASS：MySQL 真实迁移/集成/Worker 和 Android 设备运行验收完成。
- 所有 Must 阶段检查有真实日志。
- 项目负责人明确批准后才能启动 Phase 02。
- 本报告当前建议状态为 **BLOCKED**，不是 PASS_CANDIDATE。
