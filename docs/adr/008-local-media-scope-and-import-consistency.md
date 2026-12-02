# ADR-008 Phase 02.1 本地媒体域与导入一致性

## 背景

Phase 02.1 需要真实 MySQL 持久化媒体元数据，但完整用户、项目和多人权限模块属于后续阶段。数据库总体设计要求素材最终归属于项目并受权限控制；直接伪造用户/项目或关闭外键会掩盖真实设计问题。

同时，文件系统和 MySQL 不能组成单一 ACID 事务。导入必须明确文件暂存、校验、原子提交、数据库提交和失败补偿边界。

## 决策

### 本地媒体域

引入最小 `media_scopes` 表：

- `code` 标识受限本地命名空间；
- `environment` 只允许 `development/test`；
- 每个 storage object 和 media asset 必须引用一个 scope；
- API 只查询当前环境配置的 scope；
- 该表不是用户或项目模型，不提供多人权限。

Phase 08 引入正式 Project/权限后，新增迁移把本地 scope 映射到项目范围或迁移为明确的系统项目，不能通过删除外键或假造用户绕过。

### 物理对象与逻辑素材

- `storage_objects` 保存物理对象身份、SHA-256、大小和受控 Key；
- `media_assets` 保存逻辑素材身份、来源类别、授权引用、状态和物理对象引用；
- `media_metadata` 保存版本化探测/验证结果和常用查询字段；
- `media_import_runs` 保存每次导入尝试的中间状态、耗时与脱敏错误。

物理对象在同一 scope 内按 SHA-256 去重；逻辑素材使用 `(scope, sha256, kind)` 幂等键。相同内容不会自动授予不同用户访问权，因为 Phase 02.1 尚无跨用户 API。

### 导入顺序

1. 授权 manifest 验证；
2. 源文件路径、类型、大小和配额检查；
3. MySQL advisory lock 串行化同一 scope 的容量判断；
4. 流式复制到 `temp/`，同时计算 SHA-256；
5. 安全 FFprobe 探测；
6. 视频及所有现有音轨完整解码；
7. 内容哈希路径原子提交；
8. MySQL 单事务写入 storage object、asset、metadata 和最终 import run 状态；
9. 释放 advisory lock。

### 状态机

```text
STARTED -> STAGED -> PROBED -> VALIDATED -> COMMITTED
                                      \-> FAILED
STARTED/STAGED ------------------------> FAILED
existing content ----------------------> DUPLICATE
authorization rejected ---------------> EXCLUDED
```

### 文件/数据库一致性

- 文件先写入 `temp/`，完整写入并 fsync 后才进入内容寻址路径；
- 使用硬链接在目标 Key 原子创建，已存在时验证内容，不覆盖；
- 数据库失败时不删除可能被其他请求使用的最终对象；
- 只读一致性检查报告 DB 引用缺失、哈希不匹配和孤立文件；
- Phase 02.1 不自动删除 orphan；
- 测试/开发媒体根隔离，不触碰原始采集目录。

## 后果

- 当前 API 是 loopback 开发目录服务，不是生产权限 API；
- 所有素材记录都有 scope 边界，可迁移到正式项目；
- MySQL 失败可能留下可检测的孤立文件，这是显式、可审计的降级；
- 同一内容重复导入返回既有逻辑素材，不新建资产；
- 配额判断在跨进程 advisory lock 内完成，防止本应用并发绕过。

## 重新评估条件

Phase 08 引入正式项目权限、对象存储或分布式 Worker 时，必须新增 ADR 和迁移，重新评估 scope、锁、租约、对象事务和孤儿清理。
