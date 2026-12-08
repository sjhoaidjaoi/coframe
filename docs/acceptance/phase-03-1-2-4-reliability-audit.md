# CoFrame Phase 03.1.2.4 REL-01 现有工程审计

## 实际执行链

- `backend/migrations/versions/0005_phase024_media_task_queue.py` 是现有迁移头，继承 `0001_phase01` 至 `0004_phase023`。`media_tasks` 持久化输入、去重键、状态、尝试号、租约、截止时间、进度和错误。`media_task_events` 按任务与序号追加事件，`media_task_dependencies` 关联已存在的同域前置任务。SQLAlchemy 模型位于 `backend/src/coframe_backend/db/models.py`。
- `media/task_api.py` 提供提交、列表、查询、事件、取消和结果接口。提交在线程池里核对输入授权和摘要，再调用 `TaskQueue.submit`。MySQL 以 `(scope_id, idempotency_key)` 唯一索引去重；队列锁定媒体域串行检查容量和幂等。同输入的重复提交沿用已有任务及其首次提交的调度策略。
- `worker/main.py::WorkerLoop` 独立执行任务。`TaskQueue.claim` 在 `READ COMMITTED` 事务内使用 `FOR UPDATE SKIP LOCKED`，按优先级领取并递增尝试号。`TaskService.execute` 调用授权导入、代理、缩略图、剪辑渲染和验证。当前入口在本机授权媒体域内启用，未连接 CoShot 算法。
- `task_queue.py` 管理 `QUEUED`、`RUNNING`、`VALIDATING`、`RETRY_WAIT`、`CANCELLING`、`CANCELLED`、`SUCCEEDED` 和 `FAILED`。`submit` 写入排队，`claim` 和 `renew` 领取及推进，`cancel` 阻止排队任务或请求运行任务中断，`succeed` 与 `_failure` 终结或安排重试。任务状态与事件随同一个 MySQL 事务提交。
- Worker 在 FFmpeg 等待、文件复制和散列过程中执行检查点。Windows 使用 Job Object 处理取消、超时和进程退出。等待任务直接取消，运行任务进入 `CANCELLING`。最终发布与取消竞争同一任务行锁，成功提交后重复取消返回既有终态。
- 任务使用 MySQL UTC 时钟租约，校验 Worker ID 和尝试号。过期任务在下次领取扫描中进入有限退避、失败或取消。媒体结果引用和任务成功同事务提交；文件使用临时文件及原子硬链接。事务失败或 Worker 中断时，尝试日志支持核对 MySQL 引用并补偿可确认的孤立链接。

## 具体缺口

| 位置 | 发现 | 影响 |
| --- | --- | --- |
| `task_queue.py::claim` | 新一轮领取把已有进度重置为 `NULL` | 用户跨重试看到进度回退为未知 |
| `worker/main.py::run_once`、`task_artifacts.py::recover_attempts` | 领取后才执行恢复；单条损坏日志或恢复等待存储锁失败可中断整个 Worker | 已领取任务没有执行，健康任务被历史故障阻挡 |
| `media/service.py::storage_lock`、`task_service.py::AttemptControl` | 存储 advisory lock 连接与任务连接独立，原检查点只续任务租约 | 专用连接断开时，Worker 可能持有效任务租约继续计算，直到释放锁或发布时才发现问题 |
| `media/service.py::import_one` | 导入资产与任务成功先提交，导入运行记录随后另行终结 | 成功已可查询，但导入审计可能停在 `STAGED` 或 `VALIDATED` |
| `task_artifacts.py::recover_attempts` | 候选文件存在但大小或哈希不匹配时，原日志仍会删除 | 无法证明归属的文件留存，丢失其待人工核对的证据 |
| `task_service.py::result` 与 `task_queue.py::consistency` | 结果接口已核验实际文件；队列一致性检查只验证关系状态和租约 | 文件后来被外部删除时，历史 `SUCCEEDED` 仍可查询，实际结果请求应明确失败 |

## 基线证据

既有 MySQL 测试覆盖并发领取、去重、租约隔离、依赖失败和重试。既有媒体集成还有真实 FFmpeg 取消、进程强制终止、超时和发布故障。REL-01 另行验证真实连接中断、写出后崩溃、取消与完成两种锁顺序，以及故障后文件引用与源文件完整性。

已在独立本机 MySQL 8.0.46 测试库从空库迁移到 `0005_phase024`，会话时区为 `+00:00`。Python 3.12.16。修改前 `backend/tests/test_task_queue_mysql.py` 通过 4 项，退出码为 `0`。原始基线日志位于 `.tools/phase-03-1-2-4/rel-01/baseline.log`。
