# Phase 06 StoryOpt 必要入场修复 R2

2026-12-08，Asia/Shanghai

```text
ALGORITHM_VERSION=coframe.storyopt/v0.2
CONFIG_SCHEMA=coframe.storyopt-config/v2
PHASE_06_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_07_AUTHORIZATION=APPROVED
```

本修复保留原 `coframe.storyopt/v0.1`、Phase 06 公共归档和历史实验结果。

## 1. 硬约束与状态语义

负责人列出的六个反例均已转为自动回归：

- `MUST_INCLUDE_EVENT=event-a` 未实际选择 `event-a` 时不得满足；
- 不存在的 `MUST_INCLUDE_TERM` 不得被字符串或噪声匹配为满足；
- 无原声且无授权音乐的 `REQUIRE_AUDIO` 必须失败；
- `MAX_DURATION` 和 `MIN_DURATION` 同时检查选择、实际相邻转场和量化前上限；
- 最大候选数与片段预算按实际选择计数；
- 所有现有 `ConstraintKind` 经过同一个逐项验证入口。

报告状态区分 `SATISFIED`、`UNSATISFIED`、`UNKNOWN` 和 `UNSUPPORTED`。
求解状态区分 `FEASIBLE`、`PROVEN_INFEASIBLE`、`SEARCH_EXHAUSTED`、
`TIMEOUT` 和 `INVALID`；启发式搜索耗尽不冒充数学不可行证明。

## 2. 独立时间线验证

`validate_timeline` 现在从 EventGraph/StoryOpt 输入独立重建并检查：

- 事件、候选、素材、shot、源视频流和源音频流身份；
- 源区间与输出区间、序号、clip ID、candidate ID 和授权引用；
- 无变速声明时源时长与输出时长的 1:1 映射；
- 相邻转场身份、类型、端点、重叠和非法三重重叠；
- 同源不同 shot 的重叠时间不能绕过重复检测；
- 音轨、字幕、音乐、滤镜和转场是否符合执行能力；
- 总时长、意图摘要和输入身份。

校验失败的时间线不会进入 StoryOpt 发布事务，也不会生成可执行渲染计划。

## 3. 转场、多视角与裁剪局部证据

- 用户明确 `HARD_CUT` 时优先硬切，即使两侧是同一事件的不同视角；
- 非零多视角转场要求不同视角、独立证据、同一可信参考分量和实际源区间重叠；
- 普通叙事切换不自动声明为精确多机位同步；
- EventGraph v2 传递真实帧样本、局部窗口、音频/语义证据和可反解源范围；
- StoryOpt 裁剪变体只继承与裁剪区间相交的证据，无法精确映射时降级为
  `UNKNOWN/PARTIAL`，不复制整段候选证据。

新增真实反例覆盖同事件异视角、参考区间不相交、短片段和普通顺序切换。

## 4. 意图与音轨要求

规则解析器现在独立表达：

- 不要字幕；
- 不要重复内容；
- 关闭原声但要求背景音乐不是冲突；
- 至少 10 秒、最多 20 秒；
- 仅给最大时长；
- 必须保留与重点突出；
- 内容排除、否定、澄清和重复抑制。

无模型密钥时规则入口保持可用。未执行授权语言模型时只报告规则解析，
不声明 LLM 结果。

## 5. 音乐、字幕与发布依赖

音乐 v2 清单绑定：

- 真实本地文件、SHA-256 和实际音频流；
- `MediaAsset` 身份、媒体 scope 和 READY/FULLY_VALIDATED 状态；
- 内部使用、衍生、导出许可、授权版本和撤回状态；
- 当前清单与已发布 StoryOpt 依赖；
- 发布前后重新探测；
- 读取已发布时间线、渲染和成片时重新读取当前清单。

ASR 字幕只有在音视频分析授权、ASR 特征版本和源时间映射仍有效时进入
时间线。低可信文本标记待确认，并由许可审查后的 Noto CJK 字体渲染。

音乐撤回复测结果：自动成片成功完成后把清单改为 `withdrawn=true`，
成片读取立即返回 `403 STORYOPT_MUSIC_NOT_AUTHORIZED`。这是逻辑失效；
已缓存的本地 MP4 不因逻辑撤回自动物理删除，正式保留/删除策略仍属 Phase 08。

## 6. 搜索、基线与评测

Beam Search 修复了“双候选分支只加入一个候选”的路径。预算同时覆盖：

- 候选展开；
- 每事件候选上限；
- 最大片段数；
- 运行时间；
- 取消检查。

硬约束满足率、重复率和无事件覆盖基线使用实际时间线重算。原受控场景与
消融保留；新增修复反例不存在把固定时间线或预置 MP4 作为算法结果的情况。

## 7. 文件与验证

核心源码：

- `algorithms/src/storyopt/contracts.py`
- `algorithms/src/storyopt/core.py`
- `algorithms/src/storyopt/validation.py`
- `algorithms/src/storyopt/intent.py`
- `algorithms/src/storyopt/candidates.py`
- `algorithms/src/storyopt/evaluation.py`
- `algorithms/src/eventgraph/contracts.py`
- `algorithms/src/eventgraph/core.py`
- `backend/src/coframe_backend/storyopt/pipeline.py`
- `backend/src/coframe_backend/storyopt/repository.py`

真实执行：

- Phase 06/07 定向回归实际通过；
- 历史 MySQL/Worker/API StoryOpt 回归实际通过；
- 统一缺陷登记中的六类负责人反例全部为 `CLOSED`；
- 原 v0.1 公共归档和源码未被覆盖。

逐项证据见
[统一缺陷与技术债务登记](phase-03-1-2-4-deferred-issues.json)、
[Phase 07 报告](phase-07-report.md)和公共归档中的脱敏 JUnit。

## 8. 结论

必要正确性、授权和时间线完整性入场问题已在当前测试范围关闭：

```text
PHASE_06_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_07_AUTHORIZATION=APPROVED
```

该结论不等于自然叙事质量、真实用户满意度、独立多手机材料或完整
生产级编辑能力已经验证。
