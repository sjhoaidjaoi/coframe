# MVP-02.1-R2 修复前后证据

本文件记录 R2 两个缺陷的实际复现口径、修复边界和验证结果。所有测试使用临时项目、合成素材和 Mock Fetch；未调用真实模型，未外发真实视频、音频或关键帧。

## A. 缓存身份绑定

### 修复前

- 缓存命中只比较 `sourceHash` 与 `schemaVersion`，没有比较当前请求的 `projectId`、`assetId`。
- `document.projectId` / `document.assetId` 被直接用于解析关键帧目录，因此一个指向其他项目的恶意缓存可以把其他项目的关键帧交给 Provider。
- 独立复现：请求 `projectId=p1`、`assetId=clip-1`，缓存内为 `other-project/other-asset`，旧实现接受缓存并构造了包含外部关键帧的请求。

### 修复后

- `loadCachedAnalysis()` 接收可信的 `projectId`、`assetId`、`sourceHash`，并逐项校验：
  - `document.projectId === projectId`
  - `document.assetId === assetId`
  - `document.sourceHash === sourceHash`
  - manifest 的 `projectId`、`assetId`、`sourceHash` 与当前请求一致
  - manifest 的 `analysisJson` 必须等于当前 `<project>/<asset>/<sourceHash>/analysis.json`
- 关键帧路径使用可信请求身份解析，不再使用缓存文档中的身份作为边界。
- 不一致时返回 `STORE_IDENTITY_MISMATCH`，且不会读取其他项目素材，不会进入 Provider。
- 对应测试：A10（项目不一致）、A11（素材不一致）、A12（manifest 不一致）、A13（跨项目 Fetch=0）、A14（跨素材 Fetch=0）、A15（正常缓存和外发不受影响）。

## B. 重复语义分析

### 修复前

- `mergeSemanticResult()` 使用固定 `ev-model-${shotId}` 作为当前模型证据 ID。
- 对同一镜头第二次合并时，新旧证据 ID 相同，`validateUnderstanding()` 报：
  `SCHEMA_INVALID: evidenceReferences contains duplicate ids`
- 第二次分析无法完成，且旧模型结果与新一轮结果的边界不清晰。

### 修复后

- 当前模型证据 ID 改为 `ev-model-${requestId}-${shotId}`，每次真实请求具有独立前缀。
- 合并前移除旧的 `model_observation` 证据引用，保留本地镜头、关键帧和质量分析证据。
- 只更新本轮实际返回且具有视觉证据的镜头；未发送镜头的旧模型语义被清空并保持 `not_run`。
- `semanticStatus`、请求 ID、证据来源和实际镜头集合保持一致；失败时不提交新文档，原有本地分析和项目时间线不变。
- 重复证据检测没有被关闭；`validateUnderstanding()` 仍然拒绝重复 ID。
- 对应测试：B10（连续两次成功）、B11（重复合并不冲突）、B12（第二次部分分析覆盖状态）、B13（第二次失败保留本地状态）、B14（保存重开后仍可分析）。

## C. A07 请求计数

- 修复前：`fetchCount` 初始化为 0，但没有在 Mock Fetch 入口累加，因此“0 次请求”不能证明恶意缓存被拒绝。
- 修复后：计数只在真正的 Mock Fetch 入口 `fetchCount += 1`；A07 对恶意缓存断言 `fetchCount === 0`，A15 对合法重分析断言实际请求发生且请求图片来自当前合法素材。
- 没有使用永远为 0 的计数器作为安全证据。

## D. 文档检查基线对比

- 基线：`66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`，在独立临时工作树执行 `pwsh -NoProfile -File scripts/check_docs.ps1`，得到 18 条断链。
- 当前：R2 代码提交 `d7cb8878ff44d543a87e652829920896eec5193e`，同一脚本得到 3 条断链。
- 三条均为历史 Phase 03 ZIP 引用：
  - `docs/algorithms/phase-03/coshot-baseline-failures.md`（2 条）
  - `docs/algorithms/phase-03/coshot-data-experiment.md`（1 条）
  - 目标：`phase-03-1-1-5-r1-acceptance.zip`
- 基线多出的 15 条主要来自临时工作树中不存在的未跟踪 `.tools` 证据，不是本轮新增失败。
- 未修改历史验收结论，未把 `check_docs.ps1` 报告为 PASS；该 3 条记录为历史文档债。
- 日志：
  - `logs/check-docs-baseline-66e29e4-20261213-195032.log`
  - `logs/check-docs-current-20261213-195032.log`
  - `logs/check-docs-after-r2-docs-20261213-1957.log`

## E. 单帧能力边界

本阶段每个镜头只有一张代表性关键帧：

- 可支持：场景、可见物体、构图、粗粒度景别、静态画面中的明显动作姿态。
- 不可可靠证明：完整动作持续时间、动作连续性、摄像机运动、离屏事件。
- 缺少时序证据时，相关字段必须保持 `unknown`、空数组或明确的不确定状态；不得为了字段齐全伪造视频时序理解。
- 本任务未开发完整视频时序模型。

## 复现命令

```powershell
cd workbench
node --test tests/understanding-provider-safety.test.mjs
node --test tests/understanding-contract.test.mjs tests/understanding-service.test.mjs
npm test
```
