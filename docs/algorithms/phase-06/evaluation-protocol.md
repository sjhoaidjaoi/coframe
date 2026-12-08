# Phase 06 StoryOpt 评测协议

## 1. 数据分类

评测严格区分：

- `CONTROLLED_ENGINEERING_FIXTURES`：验证约束、优化和失败路径；
- `REAL_PUBLIC_ENGINEERING_DERIVATIVES`：验证真实分析、Worker、MySQL、API、
  时间线和基础 MP4 渲染；
- `INDEPENDENT_HUMAN_GROUND_TRUTH`：当前未提供，不得由前两类冒充；
- `REAL_USER_SATISFACTION`：本阶段未执行，留待 Phase 13。

## 2. 公平基线

所有基线使用相同授权候选、硬约束和目标时长：

1. 原始顺序拼接；
2. 均匀采样；
3. 质量 Top-K；
4. 相关度 Top-K；
5. 固定模板；
6. 无事件覆盖约束的选择。

## 3. 工程指标

- 硬约束满足率；
- 目标时长误差；
- 重要事件覆盖率；
- 重复比例；
- 可用授权素材使用率；
- 时间线合法率；
- 启发式软目标；
- 耗时；
- 明确失败原因。

StoryOpt 自身目标分数不能作为唯一评测依据；独立验证器、基线、消融和真实渲染
共同提供工程证据。

## 4. 消融

- 移除事件覆盖；
- 移除意图相关度；
- 移除重复惩罚；
- 移除多视角互补；
- 移除节奏/目标时长。

消融只修改软权重，不删除用户硬约束。

## 5. 必要场景

受控实验覆盖 30 秒旅行、60 秒校园、轻快 vlog、重点事件、排除内容、原声、
无音轨、无合法音乐、重复素材、多视角、未知时间、目标不可满足、用户冲突、
模型不可用和授权撤回。

## 6. 真实闭环证据

- MySQL 8.x 持久化；
- TaskService 与 Worker；
- EventGraph/v2 输入；
- StoryOpt 结构化时间线；
- API detail/timeline/clips/reasons/unmet/visualization；
- 720p H.264/AAC 实际预览；
- 授权撤回后结果 404。

## 7. 限制

受控和真实工程样例不能证明：

- 用户主观喜爱；
- 自然内容准确率；
- 专业叙事质量；
- Android 最终交互；
- 音乐、字幕、滤镜和复杂转场的正式渲染；
- Phase 07 完整自动成片。

