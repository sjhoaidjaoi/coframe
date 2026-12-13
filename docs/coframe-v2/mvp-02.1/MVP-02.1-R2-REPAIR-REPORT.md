# MVP-02.1-R2 修复报告：缓存身份绑定与重复语义分析

日期：2026-12-13（Asia/Shanghai）
分支：`fix/mvp-02.1-provider-safety-r1`（在 R1 修复分支追加，不新建分支）
R2 起点 HEAD：`3ac6b9e102a41b4044c0a178d46e950097eee6f7`
R1 基线：`66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`
范围：只修复独立复核发现的缓存身份绑定、重复语义分析、A07 计数器和文档基线对比；不重做 MVP-02.1，不进入 MVP-02.2。

> 结论：R2 工程修复完成，`393/393` 全量回归通过。
> `MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`，`REAL_MODEL_TEST=NOT_RUN`，`MAIN_MERGE=NOT_GRANTED`。
> 未调用真实模型，未外发真实素材，未合并 `main`，未强推。

## 1. 修复前问题

| 编号 | 独立复核问题 | 风险 |
| --- | --- | --- |
| A | 缓存命中只比较 `sourceHash`/`schemaVersion`，未绑定当前请求的 `projectId`、`assetId`；manifest 也未校验身份与预期 analysis 路径 | 请求 `p1/clip-1` 可接受 `other-project/other-asset` 的缓存，并把其他项目关键帧交给 Provider |
| B | 模型证据 ID 固定为 `ev-model-<shotId>`；第二次语义分析再次合并同一镜头时产生重复 ID | `validateUnderstanding()` 报 `evidenceReferences contains duplicate ids`，同一素材无法连续语义分析 |
| C | A07 的 `fetchCount` 初始化为 0，但未在真实 Mock Fetch 入口累加 | 计数器永远为 0，不能证明恶意缓存没有触发外发 |
| D | 未在 R1 基线 `66e29e4` 上对比 `check_docs.ps1` 的失败列表 | 无法区分历史文档债与 R2 新增断链 |

## 2. 修复 A：缓存身份与实际请求绑定

涉及：`workbench/src/understanding/store.mjs`、`media-analyzer.mjs`、`service.mjs`、`errors.mjs`。

### 2.1 修复前

- `loadLatestUnderstanding(workspaceRoot, projectId, assetId)` 只按 `projectId/assetId` 计算目录，读取 `latest.json` 后未校验其中的 `projectId/assetId`；`analysis.json` 也未重新校验身份。
- `resolveVerifiedKeyframe()` 及 `keyframesForProvider()` 依赖缓存文档内部的 `projectId/assetId/sourceHash`，没有独立的可信请求身份。
- `saveUnderstanding()` 未绑定预期身份，理论上可把分析结果写入与请求不一致的槽位。

### 2.2 修复后

- 新增 `STORE_IDENTITY_MISMATCH` 错误码。
- 新增 `assertUnderstandingIdentity(document, expected, label)`：`projectId`、`assetId`、`sourceHash` 必须与当前请求完全一致，否则拒绝。
- `loadLatestUnderstanding()`：
  1. 校验 manifest 的 `projectId`、`assetId`；
  2. 校验 `relativePath` 必须精确等于 `<sourceHash>/analysis.json`；
  3. 校验解析后的文件必须等于 `roots.analysisFile(sourceHash)`；
  4. 校验分析文件位于 understanding 根目录内，并通过 `realpath` 包含检查；
  5. 完整执行 `validateUnderstanding()`；
  6. 校验文档 `projectId`、`assetId`；
  7. 校验文档 `sourceHash` 等于 manifest `sourceHash`。
- `saveUnderstanding(workspaceRoot, document, expected)` 在写盘前执行同一身份校验；调用方必须传入当前请求身份。
- `resolveVerifiedKeyframe(..., { identity })` 只使用可信请求身份解析路径，不再使用缓存文档自称的 `projectId/assetId`；解析后再次执行词法包含、realpath 包含、普通文件、实际大小与 SHA-256 校验。
- `media-analyzer.mjs` 缓存命中时使用当前 `projectId/assetId/actualHash` 加载；身份不一致或关键帧不可用时 fail-closed，不把其他项目的结果当作本地结果。
- `service.mjs` 在 Provider 派发前再次调用 `assertUnderstandingIdentity(localResult.document, identity, ...)`；成功/失败保存均使用当前请求身份。
- 不向其他项目目录写入分析结果：所有保存路径由 `understandingRoots(projectId, assetId)` 与当前 `sourceHash` 派生，并由身份校验先行拦截。

## 3. 修复 B：重复语义分析

涉及：`workbench/src/understanding/provider.mjs`。

### 3.1 修复前

```js
const modelEvidenceId = `ev-model-${segment.shotId}`;
```

同一素材第二次分析同一镜头时，`evidenceReferences` 中会再次出现相同 ID，`validateUnderstanding()` 拒绝重复证据，导致第二次分析失败。

### 3.2 修复后

- 模型证据 ID 改为 `ev-model-<runToken>-<shotId>`；`runToken` 由本次 `requestId` 派生（`sha256("semantic-request:" + requestId)` 前 16 位）。
- 合并前从每个本地镜头的 `evidence` 中剔除旧的 `model_observation` 引用；本地镜头、关键帧、质量、音频等非模型证据保留。
- 当前请求的模型证据重新写入；`evidenceById` 覆盖同名 ID，而不是追加重复项。
- 本次未返回的镜头：
  - 保留本地镜头/关键帧/质量证据；
  - 清除旧模型语义（`description/scene/objects/actions/camera/creative` 置为明确的 unknown/null/空数组）；
  - `semanticSource='not_run'`；
  - 不把旧模型结果伪装成本轮新结果。
- `semanticStatus/status` 由本轮实际返回的镜头数推导：全部返回 `complete`，部分返回 `partial`。
- `provider.requestId`、`externalTransfer`、`evidenceReferences` 均对应当前分析结果。
- 第二次分析失败时，服务层保留原有本地分析、项目文件和时间线；失败路径只记录 job/审计，不覆盖已保存的合法分析。

## 4. 修复 C：A07 真实 Fetch 计数

涉及：`workbench/tests/understanding-provider-safety.test.mjs`。

- A07 现在通过真实 `createExternalProvider` + `fetchImpl` 执行；`fetchCount` 只在真实 Mock Fetch 入口累加。
- 恶意缓存（`relativePath='../outside.jpg'`）被拒绝并重新本地分析；此后允许一次经过完整授权的合法请求。
- 断言：
  - `fetchCount === 1`；
  - 实际发送的图片路径全部位于当前工作区；
  - 发送图片的 SHA-256 全部来自当前文档的关键帧集合；
  - 外部 JPEG 的字节/哈希从未出现在请求中。
- 该测试不再使用“永远为 0 的计数器”作为安全证据。

## 5. 新增定向测试

| 组 | 测试 | 结果 |
| --- | --- | --- |
| A | A10 缓存 `projectId` 不一致拒绝 | PASS |
| A | A11 缓存 `assetId` 不一致拒绝 | PASS |
| A | A12 manifest 身份不一致拒绝 | PASS |
| A | A13 跨项目恶意缓存 Fetch=0 | PASS |
| A | A14 跨素材恶意缓存 Fetch=0 | PASS |
| A | A15 正常缓存与正常外发不受影响 | PASS |
| B | B10 同一视频连续两次成功语义分析 | PASS |
| B | B11 同一镜头重复分析无证据 ID 冲突 | PASS |
| B | B12 第二次部分分析覆盖状态正确 | PASS |
| B | B13 第二次 Provider 失败保留本地分析与时间线 | PASS |
| B | B14 保存并重开项目后仍可重新分析 | PASS |

`understanding-provider-safety.test.mjs` 现为 48 项（R1 37 + R2 11），全部通过。

## 6. 文档检查基线对比

在独立临时 worktree 检出 `66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`，执行同一 `scripts/check_docs.ps1`：

- 基线：FAIL，18 条 `BROKEN_LINK`；
- 当前：FAIL，3 条 `BROKEN_LINK`；
- 当前 3 条：
  - `docs/algorithms/phase-03/coshot-baseline-failures.md` → `../../../phase-03-1-1-5-r1-acceptance.zip`（2 条）
  - `docs/algorithms/phase-03/coshot-data-experiment.md` → `../../../phase-03-1-1-5-r1-acceptance.zip`（1 条）
- 这 3 条在基线中同样存在；当前无新增失败。
- 基线多出的 15 条主要因为临时 worktree 不包含未跟踪的 `.tools/` 证据文件；不是 R2 修复引入。

结论：当前失败为**历史文档债**，不修改历史验收结论，不伪造 `check_docs.ps1` PASS。

日志：

- `docs/coframe-v2/evidence/MVP-02.1-R2/logs/check-docs-current-20261213-195032.log`
- `docs/coframe-v2/evidence/MVP-02.1-R2/logs/check-docs-baseline-66e29e4-20261213-195032.log`

## 7. 全量回归

```text
command      = cd workbench && npm test
tests        = 393
pass         = 393
fail         = 0
cancelled    = 0
skipped      = 0
todo_count   = 0
exit_code    = 0
duration_ms  = 194064.3078
wall_ms      = 195647
node         = v24.22.2
npm          = 11.19.1
platform     = Windows NT 10.0.26300.0
started_at   = 2026-12-13T19:50:51.131+08:00
finished_at  = 2026-12-13T19:54:06.778+08:00
log          = docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-195051.log
```

说明：首轮全量在 19:46 得到 `391/393`，两条失败均为旧测试仍断言固定证据 ID `ev-model-shot-0001`；生产代码行为正确。已将断言改为“存在当前 `model_observation` 证据且被镜头引用”，未关闭重复证据检测，随后全量 `393/393`。首轮日志保留：

`docs/coframe-v2/evidence/MVP-02.1-R2/logs/full-suite-npm-test-20261213-194632.log`

## 8. 单帧能力边界

R2 不改变 `MVP-02.1-SINGLE-FRAME-SEMANTIC-LIMITS.md` 的结论：

- 单张关键帧可支持场景、可见物体、构图和粗粒度景别；
- 不能证明动作持续时间、动作连续性、摄像机运动、离屏事件；
- 缺少时序证据的字段保持 `unknown`、空数组或明确不确定状态；
- 不为了字段齐全伪造视频时序理解，不开发完整时序模型。

## 9. Git 与交付

- 分支：`fix/mvp-02.1-provider-safety-r1`
- R2 起点：`3ac6b9e102a41b4044c0a178d46e950097eee6f7`
- R2 提交：见 `docs/coframe-v2/evidence/MVP-02.1-R2/POST-COMMIT.md` 与 `git-proof.txt`
- 远程：`PUSH_FAILED` 时如实记录，不声称远程分支已创建
- 未执行：`reset`、`rebase`、强推、合并 `main`、真实模型请求、真实素材外发

交付物：

- `docs/coframe-v2/mvp-02.1/MVP-02.1-R2-REPAIR-REPORT.md`
- `docs/coframe-v2/acceptance/MVP-02.1-R2-status.json`
- `docs/coframe-v2/evidence/MVP-02.1-R2/`
- `docs/coframe-v2/evidence/MVP-02.1-R2/CoFrame-MVP-02.1-R2-independent-review.zip`

## 10. 停止状态

```text
R00_2_5_STAGE_STATUS = PASS_WITH_SCOPE
MVP_02_1_STATUS      = IN_PROGRESS_NOT_PASS
REAL_MODEL_TEST      = NOT_RUN
MVP_02_1_D           = BLOCKED_PENDING_OWNER_MODEL_DECISION
MVP_02_2             = NOT_GRANTED
MAIN_MERGE           = NOT_GRANTED
```

完成最小修复后停止，等待负责人与 ChatGPT 独立审核；真实模型接入仍需负责人单独书面授权。
