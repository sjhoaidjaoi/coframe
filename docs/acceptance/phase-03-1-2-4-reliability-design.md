# CoFrame Phase 03.1.2.4 REL-01 可靠性设计

沿用 ADR-011 的 MySQL 持久化任务、独立 Worker 和本地存储适配器。保留 `coframe.media-task/v1` 以及既有 API、任务表和迁移头 `0005_phase024`。任务入口继续使用授权清单、媒体域和锁定工具链。

## 状态机

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING: 领取
    QUEUED --> CANCELLED: 取消
    QUEUED --> FAILED: 前置失败
    RETRY_WAIT --> RUNNING: 退避结束后领取
    RETRY_WAIT --> CANCELLED: 取消
    RETRY_WAIT --> FAILED: 前置失败
    RUNNING --> VALIDATING: 验证输出
    RUNNING --> CANCELLING: 请求取消
    VALIDATING --> CANCELLING: 请求取消
    CANCELLING --> CANCELLED: Worker 停止或租约过期
    RUNNING --> SUCCEEDED: 结果事务提交
    VALIDATING --> SUCCEEDED: 结果事务提交
    RUNNING --> RETRY_WAIT: 可重试且仍有预算
    VALIDATING --> RETRY_WAIT: 可重试且仍有预算
    RUNNING --> FAILED: 永久失败或耗尽预算
    VALIDATING --> FAILED: 永久失败或耗尽预算
    SUCCEEDED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]
```

`QUEUED` 对应等待执行，`RETRY_WAIT` 对应退避中的等待，`CANCELLING` 对应已请求取消。领取事务递增 `attempt` 并记录 Worker ID 和租约。续期、失败、完成和取消竞争同一任务行锁。普通进度更新无法越过终态或过期尝试。任务进度为跨尝试高水位，重试重置处理阶段，保留已报告进度。只有成功提交写入 `100`。重复取消沿用当前状态，重复提交沿用同一媒体域内的任务 ID。

取消先取得任务行锁时，后续检查点终止处理，发布前的执行权检查拒绝写入成功。发布先锁定任务行且提交成功时，取消返回已提交的成功状态。发布事务回滚时，等待中的取消仍可取得执行权。FFmpeg 轮询检查点触发进程树终止；Windows Job Object 还保护已挂接的子进程在 Worker 退出后终止。文件读写和校验之间也有检查点。

## 恢复与文件交付

租约从 MySQL 会话读取 UTC 时间。活动 Worker 定期续期；过期后由领取扫描以行锁回收。退避为 `min(2 ** attempt, 30)` 秒，最多执行 `1 + max_retries` 次。每个尝试使用独立临时文件前缀，重试从输入重新执行。池的健康检查和 Worker 退避用于短时数据库断开后的恢复。

媒体根的 advisory lock 绑定独立 MySQL 连接。任务检查点、发布时以及恢复执行删除前核验该连接仍持锁；连接失效时中止执行并按已配置边界重试。发布依次验证输入与执行权、记录候选摘要和大小、原子链接、提交媒体引用与任务终态。计划任务导入的运行记录在同一发布事务收尾，提交响应丢失后也保留已经持久化的审计终态。

Worker 在领取新任务前检查恢复日志。存储锁忙时本轮延后清理。失效尝试的日志在存储锁中再次核对任务代数、文件归属、摘要和所有数据库引用；仅补偿能够确认归属且无引用的存储链接和该尝试的暂存文件。解析失败或孤立候选摘要不匹配时保留 `.quarantine` 证据和可疑文件，后续任务可继续执行。导入运行使用既有 UUID 主键记录，不同尝试分开，按同一确定性标识将未完成记录标记为中断；原有无尝试关联的导入历史保持原状。

发布后的文件若被外部删除或改写，历史任务终态保留，结果端点通过已有文件校验拒绝交付。`task check` 检查队列表约束和租约，媒体完整性还应使用结果端点或现有媒体一致性检查。恢复处理只访问受控媒体根与尝试前缀；授权上传目录内的源文件不进入补偿删除范围。

## 迁移和运行边界

本轮无 DDL 或回填。`0005_phase024` 的三个表、索引及降级保护沿用。回滚代码前先停 Worker，等待活动租约结束，并用当前版本处理待恢复日志；无需降级数据库。带任务数据的 `0005` 降级必须先排空并归档，保护逻辑由真实 MySQL 测试验证。`.quarantine` 需要人工核对和处理。文件级恢复依赖当前本地存储假设；本轮不扩大到跨主机存储或编码断点续传。
