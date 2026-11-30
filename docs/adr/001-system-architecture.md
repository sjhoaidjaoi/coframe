# ADR-001 采用模块化单体、独立 Worker 与原生 Android

## 决策编号

ADR-001。

## 背景

CoFrame 同时包含 Android 拍摄、多人项目、素材上传、媒体分析、四项算法、时间线编辑和渲染。团队为本科生团队，设备与算力有限，但产品最终必须真实运行并支持多人协作。

## 当前状态

Proposed for Phase 00 baseline；由项目负责人正式验收后成为 Accepted。

## 约束

- 必须使用 Android Kotlin 原生、FastAPI 后端。
- 服务端正式主数据库必须是 MySQL。
- 耗时媒体任务必须独立 Worker。
- 初期禁止过度微服务化。
- 核心算法必须脱离 Web/数据库测试。
- 可替换模型适配器，不能绑定单一付费服务。

## 候选方案

| 方案 | 优点 | 缺点 |
| --- | --- | --- |
| A. 模块化单体 + 独立 Worker + Android | 事务简单、部署成本低、保留媒体隔离与横向 Worker | 单机资源上限；模块边界需纪律 |
| B. 大量微服务 | 独立扩缩容 | 部署、网络、调试和一致性成本高 |
| C. BaaS/低代码后端 | 起步快 | 数据库、GPU/FFmpeg、隐私与部署控制不足 |
| D. 移动端全本地 | 隐私好、无服务器 | 多人协作、MySQL 与跨设备计算难满足最终目标 |

## 优缺点分析

方案 A 让 API 保持业务事务一致，Worker 通过 MySQL 持久任务执行长作业，算法包独立。Android 负责采集和交互，服务端负责权威协作和渲染。初期单机 Compose 可部署；只有真实瓶颈出现才扩展 Redis/队列/对象存储。

## 最终决定

采用方案 A。后端按 Authentication、Users、Projects、Membership、Assets、Uploads、Permissions、MediaJobs、Analysis、Alignment、Events、CreationIntent、Timelines、Editing、Rendering、Evaluation、Audit 模块组织，但共同运行在同一 FastAPI 应用。

## 选择理由

- 符合团队研发成本与阶段制度。
- MySQL 事务覆盖项目、授权、版本与任务状态。
- Worker 隔离 CPU 密集媒体，不阻塞 API。
- 纯算法包降低测试耦合。
- 后续可在保持 API/契约时单独扩容 Worker 或迁移对象存储。

## 风险

- 单体模块可能逐渐循环依赖。
- 本地媒体卷限制多节点。
- MySQL 队列在高吞吐时成为瓶颈。
- Worker 崩溃与文件/DB 原子性复杂。

## 后续验证

- Phase 01 模块依赖 lint 和 API/Worker/MySQL smoke。
- Phase 02 任务租约、幂等、崩溃恢复和 FFmpeg 隔离。
- Phase 12 用真实并发决定是否引入 Redis/消息队列/对象存储。

## 重新评估条件

出现可复现的多节点需求、任务领取延迟/DB 争用持续超出目标、媒体卷无法共享、单体发布风险导致严重交付问题，或负责人批准新架构。
