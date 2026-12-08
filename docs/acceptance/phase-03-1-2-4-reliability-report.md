# CoFrame Phase 03.1.2.4 REL-01 验证报告

复检日期为 2026-12-06（Asia/Shanghai）。本专项保留既有 MySQL 8.x 架构、媒体任务契约及迁移链。主要修复包括跨重试进度、恢复与领取顺序、专用存储锁连接断开、导入审计的事务原子性，以及损坏日志与待核对文件的隔离。

## 实际环境

测试使用本机已安装的 MySQL Community Server **8.0.46** 和 Python **3.12.16**。启动绑定 `127.0.0.1` 的独立临时实例，使用工作区内独立数据目录和测试库 `coframe_test`。应用连接会话时区为 `+00:00`。历史实例和真实业务数据不参与本次测试。根目录既有 `.env.test` 在当前权限下不可读取，因此测试使用本轮单独的本机测试配置。

从空库实跑 Alembic `upgrade head`，应用到 `0005_phase024`。真实 MySQL 的降级保护拒绝丢弃带有任务记录的队列表，拒绝后版本和任务均可查询。既有集成夹具还在同一个独立实例中执行清空后的降级与升级。REL-01 无迁移、改列或数据回填。代码回退与归档顺序见可靠性设计。

## 复现命令

以下命令使用已经初始化且仅绑定回环地址的 REL-01 MySQL 实例。测试配置仅存于本机，用于独立的 `_test` 数据库。全量测试的迁移夹具会清空并重建该测试库。

```powershell
$rel = '.tools/phase-03-1-2-4/rel-01'
$env:COFRAME_ENV_FILE = "$rel/mysql-test.env"
$env:COFRAME_RUN_MYSQL_TESTS = '1'
$env:PYTHONPATH = "$PWD;$PWD/backend/src;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& .venv/Scripts/python.exe -B -m alembic -c backend/alembic.ini upgrade head
& .venv/Scripts/python.exe -B -m pytest -v --color=no --no-header backend/tests/test_rel01_mysql.py `
  --basetemp "$rel/pytest-faults" --junitxml "$rel/faults.junit.xml"
& .venv/Scripts/python.exe -B -m pytest -q --color=no backend/tests tests `
  --basetemp "$rel/pytest-full" --junitxml "$rel/full.junit.xml"
```

原始命令、进程退出码、pytest 输出和 JUnit 位于 `$rel` 内的 `baseline`、`existing-targeted`、`faults`、`full` 对应日志。终端输出中的本机工作区路径已脱敏。

## 故障注入结果

| 场景 | 实际观测 |
| --- | --- |
| 正常任务 | 从任务 API 提交，经独立 Worker 发布文件，状态、结果与事件可查询 |
| 排队任务取消 | 持久化为 `CANCELLED`，重建服务后仍无法领取 |
| 运行中取消 | 旧有真实 FFmpeg 生命周期测试确认子进程实际退出 |
| 重复取消 | 返回同一终态，事件序号无追加 |
| 重复提交 | 两个并发提交得到同一任务 ID |
| 领取后崩溃 | 强制终止刚领取的独立进程，替换 Worker 在第二次尝试成功 |
| 执行中崩溃 | 强制终止真实编码中的 Worker，已挂接的 FFmpeg 子进程退出，任务后续成功 |
| 部分文件中断 | 写出部分暂存文件后强制终止，旧暂存件清理，重试后仅有一个结果 |
| 文件已写出、成功事务未完成 | 发布硬链接后、提交前终止进程。可见任务无结果引用，旧导入审计收尾为中断，新尝试的审计和结果同事务提交，源文件摘要一致。已有的提交异常注入也通过 |
| MySQL 临时断开 | 在真实 MySQL 中终止实际存储锁连接，任务检查点中止计算，提交为空并记录失败；新连接完成重试 |
| 租约过期 | 强制结束进程后自然等待租约过期，旧尝试无法改写新尝试；跨重试进度保留 |
| 多 Worker 并发领取 | 同一任务仅有一个 Worker 获得执行权 |
| 服务重启恢复 | 替换 Worker 和重建队列服务通过持久化数据恢复，未依赖原进程内存 |
| 失败后重试 | 瞬时发布故障和实际连接丢失均进入有限退避，第二次完成实际处理 |
| 重试耗尽 | 达到尝试上限后固定为 `FAILED`，记录两次错误且不再领取 |
| 取消／完成竞争 | 取消先赢时拒绝发布，完成提交先赢时返回 `SUCCEEDED`；陈旧进度写入被拒绝 |
| 文件与状态不一致 | 无法确认归属的文件和日志保留以供核对。成功记录的文件被暂时移走时拒绝交付，恢复该文件后结果可读 |

版本与迁移边界、每项场景与 pytest 测试身份的对应及原始记录见 `phase-03-1-2-4-reliability-comparison.json`。

## 回归和保护核对

| 执行范围 | 总数 | 通过 | 失败 | 错误 | 跳过 | 退出码 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 修改前 MySQL 队列基线 | 4 | 4 | 0 | 0 | 0 | 0 |
| 修改后既有队列与媒体 Worker 定向 | 9 | 9 | 0 | 0 | 0 | 0 |
| 新增真实 MySQL 故障测试 | 8 | 8 | 0 | 0 | 0 | 0 |
| 全量 `backend/tests tests` | 441 | 440 | 0 | 0 | 1 | 0 |
| 全量中的真实 MySQL 集成 | 35 | 35 | 0 | 0 | 0 | 0 |
| 锁定 PySceneDetect 0.7.3 定向 | 11 | 11 | 0 | 0 | 0 | 0 |

全量耗时 296.07 秒，覆盖上一专项的全部 406 个非 MySQL 用例身份。主环境保留 1 项 PySceneDetect 模块跳过，该模块在既有锁定环境另行通过 11 项。另有 1 条 Starlette 测试客户端依赖弃用警告。Ruff 静态检查与格式验证覆盖本轮 9 个 Python 文件，Mypy 覆盖后端和共享契约 52 个文件，`git diff --check` 通过。项目环境本次未提供 pip 或 uv 命令，未执行包管理器完整性检查；依赖文件未改动。

R5 公共包、R5 内部包和 R6 公共包的 SHA-256 与任务开始前一致，冻结实验配置哈希也一致。最终 `main` 的 HEAD 为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。工作区有 17 个已跟踪文件未暂存的修改、146 个未跟踪条目、0 个已暂存文件，既有工作保留。独立 MySQL 实例在最终迁移版本核验后关闭，测试专用凭据内容已清空。复现需先重建独立测试实例及其本机配置。

## 代码变更

| 文件 | 职责 |
| --- | --- |
| `backend/src/coframe_backend/media/task_queue.py` | 重试继续保留已记录进度 |
| `backend/src/coframe_backend/worker/main.py` | 领取前检查历史恢复日志 |
| `backend/src/coframe_backend/media/control.py` | 当前媒体根锁的所有权检查和尝试工件标识契约 |
| `backend/src/coframe_backend/media/service.py` | 存储锁连接超时与核验，导入审计随任务结果提交 |
| `backend/src/coframe_backend/media/repository.py` | 接收计划任务的确定性导入运行 ID |
| `backend/src/coframe_backend/media/task_service.py` | 核验存储锁、处理清理延后和可重试错误 |
| `backend/src/coframe_backend/media/task_artifacts.py` | 严格补偿、隔离异常日志并收尾中断审计 |
| `backend/tests/test_task_queue_mysql.py` | 验证进度高水位跨重试保留 |
| `backend/tests/test_rel01_mysql.py` | 真实 MySQL 下的进程、连接、事务和文件故障测试 |

CoShot v0.2.3 核心、冻结实验配置、人工标签、源视频与 R5/R6 归档保留。REL-01 使用现有导入、缩略图、代理、渲染和验证任务；未重新运行 30 分钟性能实验或 PASS1/PASS2。

## 待验证边界

已验证的是本机 Windows Worker 进程故障及 MySQL 真实连接中断。整机断电、整个数据库服务长时间离线、Linux Worker 子进程崩溃恢复未做专项实测。隔离日志中的异常文件由人工核对归属后处理。

```text
PHASE_03_1_2_4_RELIABILITY_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_1_2_4_STATUS=PARTIAL
```
