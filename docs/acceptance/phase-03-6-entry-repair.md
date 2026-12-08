# Phase 03.6 必要入场修复报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_6_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_7_AUTHORIZATION=APPROVED
```

本报告只覆盖负责人指定的入场修复。Phase 03.6 原公共归档
`927eea60a7dbcd536349631c11fe39095c1508a8d7e1751f45c706add3079acc`
保持不变。

## 1. 物理对象与逻辑授权分离

原 `analysis_artifacts` 以 `scope_id + sha256 + kind` 去重，同时在该行记录
单个 `asset_id`、`authorization_grant_id` 和创建 run。相同内容被多个素材
复用后，撤回一个素材会误影响或错误保留其他素材的逻辑资格。

修复采用迁移
[`0007_phase037_artifact_references.py`](../../backend/migrations/versions/0007_phase037_artifact_references.py)：

- `analysis_artifacts` 保留物理内容身份、大小和对象 Key。
- 新增 `analysis_artifact_references`，对素材、特征版本、授权和环境独立
  建立逻辑引用。
- 撤回按特征版本和逻辑引用失效，不再改写共享物理对象。
- 物理对象读取必须同时满足 committed 引用、有效授权、scope、大小、SHA-256、
  schema 和内容结构验证。

隔离 MySQL 升级实测：

- 升级前：45 个运行、180 个物理对象、214 个特征-对象链接。
- 升级后：运行和物理对象数量不变，214 个链接回填为 214 个逻辑引用，
  孤儿引用为 0。
- `alembic current`：`0007_phase037 (head)`。
- `alembic check`：无待生成操作。

真实测试发现两个素材可共享同一关键帧图片物理对象，共观察到 2 个共享对象。
撤回素材 A 的 `ORIGINAL_READ` 后，A 的引用失效，B 仍可读取，物理对象仍为
`COMMITTED`。

## 2. 完整授权依赖

所有新增特征版本现在绑定：

- 必要的 `ORIGINAL_READ`。
- 模块专属用途，例如 `AUDIO_FEATURE`、`ASR_TRANSCRIPT`、
  `SEMANTIC_EMBEDDING`。
- 上游模块的授权版本和依赖关系。

读取时不仅检查授权记录，还核对当前授权清单的 reference、manifest SHA-256、
用途和过期时间。清单替换后，旧运行不会被旧 ACTIVE 记录绕过。重新授权会
生成新版本引用；已撤回的引用不会因为修改清单而恢复为 committed。

## 3. 查询与撤回一致性

Repository 现在在同一 Session/事务内：

1. 锁定当前有效授权。
2. 验证当前授权清单和原始媒体授权。
3. 验证运行、模块 publication state 和依赖。
4. 读取对应特征和对象。

分析详情将 `modules`（当前可读）与 `inactive_modules`（历史但已失效）分开；
运行详情契约为 `coframe.analysis-run-detail/v2`。版本列表只返回当前满足
授权和 publication 条件的运行。

## 4. 缓存恢复

缓存分类已区分：

- 正常可用。
- 确定性部分结果。
- 确定性无音轨。
- 用户明确关闭。
- 临时模型不可用。
- 超时。
- 部分失败。
- 数据损坏。
- 授权失效。

临时模型失败不会成为永久缓存；真实注入的
`ANALYSIS_MODEL_TEMPORARY_FAILURE` 进入 `RETRY_WAIT`，第二次执行成功。
`COAUDIO/PARTIAL/UNRELIABLE_PCM_TIME` 等确定性结果可以复用。

同一缓存键并发发布通过素材行锁和发布期再次合并解决。两个并发任务最终引用
完全相同的模块特征版本；历史版本不再被唯一索引强制覆盖。

## 5. 派生对象读取

统一可信读取入口验证：

- scope、asset、feature version、grant、publication state。
- 逻辑引用状态。
- artifact kind、schema、大小和 SHA-256。
- JSON/JSONL/PNG/音频指纹必要结构。

Phase 04 输入接口可读取可信帧索引、关键帧图片、ORB 描述子、视觉嵌入、
PCM 运行段、实际音频指纹和 ASR 证据。缺失、损坏、撤回或版本不兼容时明确
拒绝，不返回空向量或假时间戳。

## 6. 故障注入

真实 `MULTIMODAL_ANALYSIS`、隔离 MySQL 和正式 Worker 上已执行：

- 多对象写入后持久化失败：事务回滚，无部分分析运行。
- 对象提交后数据库失败：无结果发布，重启后任务保持失败状态。
- 取消与发布边界竞争：任务 `CANCELLED`，无分析运行。
- 授权撤回与发布竞争：发布拒绝，无分析运行。
- 授权撤回与读取：Repository 在当前事务内拒绝。
- 同 scope 不同素材相同对象：逻辑引用分离通过。
- 撤回后重新授权：生成新授权版本，旧引用保持失效。
- 缓存对象损坏：SHA-256/大小校验拒绝。
- 临时模型故障：真实重试恢复。
- 同素材同缓存键并发：最终版本一致。

## 7. 迁移回滚审查

首次历史 MySQL 回归发现 `0007` 降级顺序错误，且允许重复缓存键历史后不能
无损恢复 `0006` 的唯一索引。迁移现为：

- 在任何 0007 DDL 前检测重复缓存键。
- 有重复历史时明确拒绝降级并提示先归档/评审，不产生半降级。
- 干净数据库按新增表删除和索引恢复顺序降级。

从空库重建 `0001 -> 0007`、历史任务/REL-01、媒体/API 和历史迁移用例均通过。

## 8. 证据

- Phase 03.6 回归：
  `.tools/phase-03-7-integration/phase036-regression.junit.xml`。
- Phase 03.7 定向闭环：
  `.tools/phase-03-7-integration/phase037-mysql.junit.xml`。
- 最新真实运行：
  `.tools/phase-03-7-integration/run-6d451929be244a7584744cdcb001f1c0/summary.json`。
- 统一缺陷登记表：
  [phase-03-1-2-4-deferred-issues.json](phase-03-1-2-4-deferred-issues.json)。

