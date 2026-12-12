# R00.2.5-T01 编辑命令契约：`addText` 与 `addTransition`

- 状态：工程实现 DONE，负责人人工验收 `PASS_WITH_NOTES`（2026-12-12 观看 4 份视频；非高清成片验收）
- 授权来源：负责人书面指令 m01105（2026-12-11），仅授权 R00.2.5-T01
- 命令协议版本：`coframe.edit-command/v1`（见 `docs/coframe-v2/edit-command-protocol.md`）
- 结果协议版本：`coframe.edit-result/v1`
- 实现：`workbench/src/command-schema.mjs`、`workbench/src/op-plans.mjs`、`workbench/src/executor.mjs`
- 上游能力来源：`src/headless/edit-ops.ts`（`addText`、`addTransition`、`addTrack`）

本契约只增加两个命令操作类型，不改变 R00.2.3 已批准的 `EditCommand/v1` 外壳、修订号规则、幂等规则、事务日志和 `CoFrameTimeline/v1` 投影。授权范围外不新增 `setTransform`、`removeTransition`、`removeTrack` 或批量事务命令。

## 1. 支持的操作类型（共 8 个）

```text
addClip, moveClip, splitClip, trimClip, removeClip, setVolume, addText, addTransition
```

未列出的 `operationType` 一律返回 `UNSUPPORTED_OPERATION`，不做部分执行、不做降级模拟。例如 `removeTransition` 目前**没有命令层 planner**，因此必须拒绝，而不是伪造一个“已撤销”。

> **2026-12-11 事实更正**：本行原写作“上游没有对应的 headless 编辑操作（`EditOperationName` 不含它）”，与固定基线不符。
> 实测 `.tools/freecut-upstream/src/headless/edit-op-support.ts:29` 的 `EditOperationName` **包含** `removeTransition`，
> `edit-ops.ts:199-205` 有 `applyRemoveTransition` 并注册在 `:461`。真实缺口是 **CoFrame 命令层尚未实现 `removeTransition` planner**
> （`workbench/src/op-plans.mjs` 的 `PLANNERS` 无此项，`addTransition` 的 `inverse` 只在契约中声明），不是上游能力缺失。
> 补齐属于后续任务，需负责人授权，不在 R00.2.5-T01 范围内。

## 2. `addText`

### 2.1 参数

| 字段 | 类型 | 必填 | 约束 |
| --- | --- | --- | --- |
| `text` | string | 是 | 去空白后非空，最长 2000 字符 |
| `startFrame` | integer | 是 | `>= 0` |
| `durationInFrames` | integer | 是 | `> 0` |
| `trackId` | string | 否 | 必须是已存在的视频轨；显式指定时不得与已有片段重叠 |
| `fontSize` | number | 否 | `(0, 1000]` |
| `color` | string | 否 | `#rrggbb` 或 `#rrggbbaa` |
| `textAlign` | enum | 否 | `left` / `center` / `right` |
| `verticalAlign` | enum | 否 | `top` / `middle` / `bottom` |
| `fontWeight` | enum | 否 | `400` / `500` / `600` / `700` |

非法参数在进入上游之前返回 `TEXT_INVALID` 或 `TIMELINE_RANGE_INVALID`，修订号不变。

### 2.2 放置语义（可复现，不依赖当前预览帧）

1. 显式 `trackId`：必须存在、为视频轨、非 linked 子片段容器，且 `[startFrame, startFrame + durationInFrames)` 在该轨空闲；否则拒绝（`TRACK_NOT_FOUND` / `TEXT_INVALID` / `TIMELINE_RANGE_INVALID`）。
2. 未显式指定：按轨道 `order` 从小到大选第一条空闲视频轨。
3. 没有空闲轨道：先执行 `addTrack(kind: video, order = min(0, ...existingOrders) - 1)`，再在该新轨上执行 `addText`。新轨道名由上游 `getNextClassicTrackName` 生成（通常是 `V2`），轨道 ID 由上游生成，命令层不伪造 ID。
4. 第二步通过 `running.timeline` 重新解析刚创建的轨道 ID，并校验文本片段确实落在该轨且不重叠；校验失败返回 `VERIFICATION_FAILED`，整笔事务不提交。

### 2.3 结果与逆操作

- `affected.clipIds = [textItemId]`；`textItemId` 由命令层确定性生成（`text-<commandId>`）。
- 验证检查：片段存在、起点、时长、轨道、`kind === 'text'`、文字内容、字号、颜色、轨道数与 `order`。
- `inverse`：`removeClip { itemIds: [textItemId], linked: false }`。
- 已知残留：上游 headless 只暴露 `addTrack`，没有 `removeTrack`，所以逆操作后空 overlay 轨仍保留。这是上游能力边界，已在结果 `inverse.note` 中明示，不在本任务伪造“轨道也撤销”。

## 3. `addTransition`

### 3.1 参数

| 字段 | 类型 | 必填 | 约束 |
| --- | --- | --- | --- |
| `leftClipId` | string | 是 | 与 `rightClipId` 不同 |
| `rightClipId` | string | 是 | 与 `leftClipId` 不同 |
| `type` | enum | 否 | 默认 `crossfade`；FreeCut 目前只实现 `crossfade` |
| `durationInFrames` | integer | 是 | `> 0` |
| `alignment` | number | 否 | `[0, 1]`，默认 `0.5` |
| `presentation` | enum | 否 | 上游 `transitionPresentation` 允许值；默认不上送 |

### 3.2 上游真实语义（来自 `src/headless/edit-ops.ts` / `edit-op-support.ts`）

- 过渡以剪切点为中心：`leftPortion = floor(duration * alignment)`，`rightPortion = duration - leftPortion`。
- 左片段必须正好在剪切点结束，右片段必须正好在剪切点开始（`areFramesAligned(leftEnd, right.from)`），否则 `TRANSITION_INVALID`。
- 右片段起点到 `+rightPortion` 必须落在右片段真实素材内，左片段剪切点往前 `leftPortion` 必须落在左片段真实素材内，否则 `TRANSITION_HANDLE_INSUFFICIENT`。
- 一段素材对（同一对片段）只允许一个过渡，重复添加返回 `TRANSITION_EXISTS`。
- 同一轨道、类型必须是 video / image / composition；text 与 audio 片段不参与画面过渡。
- 上游会把超长时长静默截断到 `min(左片段真实头部余量, 右片段真实尾部余量) - 1`，命令层无法从结果里区分“被截断”和“未截断”，所以调用方必须显式给足句柄；本任务现实调用给了 10 帧，两端都能容纳。

### 3.3 结果与逆操作

- `affected.clipIds = [leftClipId, rightClipId]`。
- 验证检查：过渡存在、数量、类型、时长、对齐、轨道、`startFrame = cut - leftPortion`、左右片段起点/时长未被改动。
- `inverse`：`removeTransition { transitionId }`。该逆操作**只在契约中声明**，命令层当前不实现（无 planner），真实撤销依赖编辑器 UI 的 `Ctrl+Z`，必须由负责人在浏览器人工确认。（2026-12-11 更正：原因是命令层缺 planner，上游 `applyRemoveTransition` 已存在。）

## 4. 事务、幂等与修订

- 两个命令都走同一 `EditCommandExecutor`：写前锁、读文档、计划、真实上游应用、验证、原子提交、事务日志、幂等表。
- 成功即 `revisionAfter = revisionBefore + 1`；拒绝时修订号不变，只写拒绝结果，不写项目文档。
- 幂等：相同 `commandId` + 相同 `idempotencyKey` + 相同指纹 → 返回 `idempotentReplay: true` 的旧结果，不产生第二次编辑。
- 相同 `commandId` 但参数不同 → `DUPLICATE_COMMAND`，不执行、不覆盖历史。
- `expectedRevision` 过期 → `REVISION_CONFLICT`，不执行。
- `addText` 的两步（建轨 + 建文本）是**一笔事务**：任一步失败，整笔不提交，不会留下半条轨道或半段文字。

## 5. 与 `CoFrameTimeline/v1` 的投影

- 文本片段：`kind: 'text'`，`text: { content, fontSize, color, textAlign, verticalAlign, fontWeight }`；`mediaId: null`。
- 过渡：`id, trackId, leftClipId, rightClipId, type, startFrame, durationFrames, alignment, presentation`。上游 `startFrame` 缺省时投影为 0，因此命令层强制校验真实起点，不允许伪造“过渡在剪切点”。
- 哈希：仍由 `authoritativeEditStateHash` 与 `timelineStateHash` 计算，过渡参与哈希；`addText`/`addTransition` 不绕过哈希。

## 6. 验证与测试

| 测试 | 覆盖 | 结果 |
| --- | --- | --- |
| `workbench/tests/command-schema.test.mjs` | 参数校验、错误码 | PASS |
| `workbench/tests/add-text-transition.test.mjs` | 计划、建轨、重叠拒绝、inverse | 10/10 PASS |
| `workbench/tests/integration-t01.test.mjs` | 真实 Chrome + 真实上游：addText、幂等重放、同 ID 不同参数拒绝、addTransition、过期修订、非相邻拒绝、重新打开、逆操作边界 | 1/1 PASS（node:test） |

真实执行证据与 4 份 MP4 见 `docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md`。

## 7. 明确不在本任务范围

- `removeTransition` / `removeTrack` / `setTransform` / 批量事务命令。
- 文本动画、字体文件管理、字幕导入。
- 过渡类型扩展（wipe/slide/…）。
- 负责人人工验收结论或阶段 PASS。
