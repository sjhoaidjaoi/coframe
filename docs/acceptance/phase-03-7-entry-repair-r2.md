# Phase 03.7 公共审查后必要入场修复 R2

2026-12-07，Asia/Shanghai

## 历史对象授权

新增 [0008 补偿迁移](../../backend/migrations/versions/0008_phase040_artifact_auth_repair.py)。
迁移按特征版本授权快照和对象用途重选 grant，并验证 grant 的 scope、asset、
purpose、状态和过期时间。缺失/冲突/撤回身份被标为 `INVALIDATED`，旧物理对象、
运行和特征版本保留。当前隔离库对象引用 grant/asset 错配为 0。

## 单模块撤回

运行级读取现在只要求 `ORIGINAL_READ`；具体模块读取再使用该模块授权快照。
真实 Worker 验证：撤回 ASR 后视觉对齐仍可读，撤回 `VISUAL_ANALYSIS` 后依赖它的
对齐运行失效。

## 缓存和 FeatureBundle

- 缓存命中前验证帧索引、音频指纹、关键帧 PNG、ORB、嵌入的对象身份、摘要、大小、
  schema 和必要结构；损坏版本逻辑失效，重新分析可隔离坏文件并原子修复内容路径。
- 保留 `FeatureBundle/v1`，新增兼容 `/v2`，包含质量风险、不确定性、无关键帧镜头、
  模块依赖/授权身份、资源上限和禁止静默截断标记。
- 音频指纹为空或不可用时，不再声明精确音频匹配可用。

## 结果

真实 MySQL、Worker 和 API 定向测试通过；Phase 03.7 与 Phase 03 工程状态更新为
`PASS_WITH_APPROVED_SCOPE`，Phase 04 进入条件授权研发。

