# CoFrame Workbench：编辑命令控制层

面向 R00.2 授权范围（R00.2.2 / R00.2.3 / R00.2.4）。

本目录是 CoFrame 自研代码，位于固定 FreeCut 工作台之上，提供：

- `CoFrameTimeline/v1` 只读投影（时间单位、帧率换算）；
- `EditCommand/v1` 结构化命令协议；
- revision 侧车、幂等索引、append-only 操作日志；
- 严格 schema 的 v1 历史迁移、不可重放 tombstone 和无上限幂等账本；
- 项目锁、预写事务 journal、人工修改冲突保护；恢复写操作只经 owner-HMAC 一次性授权（AI CLI `recover`/`migrate` fail-closed）；
- 八种真实剪辑工具：`addClip` / `moveClip` / `splitClip` / `trimClip` / `removeClip` / `setVolume` / `addText` / `addTransition`（后两者为 R00.2.5-T01）；
- 开发者命令行入口。

它**不是**第二套编辑器：所有编辑最终都经 FreeCut 的真实动作层执行，并落盘到该工程的 `project.json`。

## 1. 前置条件

| 项 | 要求 |
| --- | --- |
| Node.js | `>= 22` |
| FreeCut 固定版 | `.tools/freecut-upstream`，commit `5ceeeb388eef5423640b7db157706274bf1b8165` |
| FreeCut 构建 | 需要 `dist/`（首次用 `--build`，或先跑 R00.1 的 `scripts/r00_1/setup_freecut.ps1`） |
| 浏览器 | 官方 Chrome / Edge 113+（WebCodecs、OPFS、WebGPU） |
| workspace | 符合 FreeCut 目录布局的工程工作区 |

若 `.tools/freecut-upstream` 不存在，先用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/r00_1/setup_freecut.ps1
```

## 2. workspace 目录布局

```text
<workspace>/
  projects/<projectId>/project.json          # FreeCut 权威时间线（CoFrame 只原子写它）
  projects/<projectId>/coframe/edit-state.json   # CoFrame 侧车：revision + 幂等索引
  projects/<projectId>/coframe/oplog.jsonl       # CoFrame 侧车：append-only 日志
  media/<mediaId>/metadata.json              # 媒体元数据（时长、帧率、mimeType 等）
  media-links.json                           # 工程↔媒体引用登记
```

## 3. 命令行入口

```bash
# 只读：查看 revision 与时间线摘要
node workbench/bin/coframe-edit.mjs state    --workspace <dir> --project <id>

# 只读：输出 CoFrameTimeline/v1 投影（微秒 + 有理数帧率）
node workbench/bin/coframe-edit.mjs timeline --workspace <dir> --project <id>

# 只读：查看最近操作日志
node workbench/bin/coframe-edit.mjs oplog    --workspace <dir> --project <id> --limit 20

# 只读恢复诊断：检查 journal / project.json / edit-state.json 与恢复计划，输出风险与建议（永不写盘）
node workbench/bin/coframe-recover.mjs --workspace <dir> --project <id>

# 恢复写操作（仅 owner）：签发一次性 HMAC 授权并执行恢复，审计追加写入工程 sidecar
node workbench/bin/coframe-owner-console.mjs recover --workspace <dir> --project <id> --reason "<原因>" --ttl-seconds 300

# AI CLI 的 recover / migrate 已被拒绝（fail-closed），migrate 未实现
# node workbench/bin/coframe-edit.mjs recover ...  → RECOVERY_OWNER_INTERACTION_REQUIRED
# node workbench/bin/coframe-edit.mjs migrate ...  → MIGRATE_NOT_SUPPORTED

# 执行单条命令
node workbench/bin/coframe-edit.mjs apply --workspace <dir> --command <cmd.json> --build

# 顺序执行命令列表（遇到 rejected 立即停止）
node workbench/bin/coframe-edit.mjs run --workspace <dir> --commands <list.json> --build
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--freecut-root <path>` | 覆盖默认 FreeCut 路径（默认 `.tools/freecut-upstream`） |
| `--build` | 执行前先构建 FreeCut（首次或源码变更后需要） |

退出码：

| 码 | 含义 |
| --- | --- |
| `0` | 成功 / 幂等重放 / 只读成功 / 恢复成功 |
| `2` | 至少一条命令被拒绝（未写盘） |
| `1` | 用法错误或环境错误（如 FreeCut 未构建、workspace 不存在） |

## 4. 最小可运行示例

### 4.1 新增一个视频片段

`cmd-add.json`：

```json
{
  "schemaVersion": "coframe.edit-command/v1",
  "commandId": "demo-add-001",
  "projectId": "demo",
  "expectedRevision": 0,
  "operationType": "addClip",
  "params": {
    "mediaId": "media-video-01",
    "startFrame": 0,
    "sourceInFrame": 15,
    "sourceOutFrame": 195
  },
  "source": { "kind": "human", "actor": "developer", "tool": "coframe-edit" },
  "idempotencyKey": "demo-add-001",
  "reason": "把素材前 6 秒放到时间线开头"
}
```

```bash
node workbench/bin/coframe-edit.mjs apply --workspace <dir> --command cmd-add.json --build
```

成功时输出 `EditResult/v1`，`status: "applied"`，`revisionBefore: 0 → revisionAfter: 1`。

幂等重放使用外层 `coframe.edit-result-replay/v1`。原始 `EditResult/v1`
完整保存在 `result`，重放标识、时间、耗时和 `replayOf` 只放在 `replay`，
不会覆盖原始 `status`、`message`、`durationMs`、`executedAt`、`affected`、
`verification`、`inverse`、revision 或 `txnId`。

### 4.2 分割

```json
{
  "schemaVersion": "coframe.edit-command/v1",
  "commandId": "demo-split-001",
  "projectId": "demo",
  "expectedRevision": 1,
  "operationType": "splitClip",
  "params": { "itemId": "<上一步返回的 clipId>", "frame": 45, "linked": true },
  "source": { "kind": "ai", "actor": "planner", "tool": "coframe-edit" },
  "idempotencyKey": "demo-split-001"
}
```

注意 `expectedRevision` 必须用上一步的结果值。用旧 revision 会得到 `REVISION_CONFLICT`，这是设计特性而非缺陷。

### 4.3 修剪（无符号语义）

```json
{
  "params": { "itemId": "clip-abc", "edge": "start", "change": "shrink", "frames": 10, "linked": true }
}
```

`edge` + `change` + 正数 `frames`，永不使用负值。

## 5. 八种操作速查

| operationType | 关键参数 | 结果关键字段 |
| --- | --- | --- |
| `addClip` | `mediaId`, `startFrame`, [trackId], [durationInFrames], [sourceInFrame+sourceOutFrame] | `affected.clipIds`（视频+伴生音频） |
| `moveClip` | `itemId`, `startFrame`, [trackId], [linked=true] | `affected.clipIds` |
| `splitClip` | `itemId`, `frame`, [linked=true] | `affected.clipIds`（左+右） |
| `trimClip` | `itemId`, `edge`, `change`, `frames`, [linked=true] | `affected.clipIds` |
| `removeClip` | `itemId` 或 `itemIds`, [linked=true] | `affected.clipIds` + `linkedClipIds` |
| `setVolume` | `itemId`, `volumeDb` ∈ [-60, 12] | `verification.checks` |
| `addText` | `text`, `startFrame`, `durationInFrames`, [trackId], [fontSize], [color], [textAlign], [verticalAlign], [fontWeight] | `affected.clipIds`（文本片段；必要时自动新建 overlay 轨） |
| `addTransition` | `leftClipId`, `rightClipId`, `durationInFrames`, [type=crossfade], [alignment], [presentation] | `affected.clipIds`（左+右）；`startFrame` 由剪切点与 alignment 推出 |

`addText` 的逆操作是 `removeClip`；`addTransition` 的逆操作 `removeTransition` 上游 headless 未提供，只能由编辑器 UI 的 `Ctrl+Z` 撤销。两者语义详见 `docs/coframe-v2/t01-edit-command-contract.md`。

## 6. 常见拒绝与处置

| code | 原因 | 处置 |
| --- | --- | --- |
| `REVISION_CONFLICT` | 时间线在命令之后被人手动改过 | 重读 `state`/`timeline`，用新 revision 重下 |
| `TIMELINE_RANGE_INVALID` | 目标帧与该轨已有片段重叠（上游会静默推挤） | 换空帧或其他轨道，或先 `moveClip` 腾位 |
| `TRIM_CLAMPED` | 请求修剪量被源边界/相邻片段夹紧 | 缩小 `frames`，或先腾出空间 |
| `SOURCE_RANGE_OUT_OF_BOUNDS` | 源窗口超出媒体时长 | 检查素材真实时长后再定窗口 |
| `SPLIT_OUT_OF_RANGE` | 分割帧不在片段内 | 用 `timeline` 确认片段 `startFrame`/`durationFrames` |
| `TEXT_INVALID` | 文字为空/超长、字号、颜色、对齐或字重非法 | 按 `command-schema.mjs` 的枚举与范围修正 |
| `TRANSITION_INVALID` | 两片段不相邻、同轨但非画面片段、类型不支持、alignment 越界 | 先确认右片段 `startFrame === 左片段 endFrame`，且都在视频轨 |
| `TRANSITION_HANDLE_INSUFFICIENT` | 片段真实素材余量不足以覆盖过渡 | 缩短 `durationInFrames` 或换用有足够句柄的片段 |
| `TRANSITION_EXISTS` | 同一对片段已有过渡 | 先由 UI 删除旧过渡，或换一对片段 |
| `DUPLICATE_COMMAND` | 复用 `idempotencyKey` 但内容不同 | 换新键；同内容重放应保持键不变 |
| `RECOVERY_REQUIRED` | sidecar 只能从未验证历史恢复，或需要先 reconcile | 由 owner 运行 `coframe-owner-console.mjs recover`（AI CLI 调用会被拒绝） |
| `OWNER_REVIEW_REQUIRED` | 人工 project 与 AI journal 目标冲突，或迁移身份冲突 | 停止 AI 写入，保留双方证据并交负责人处理 |
| `LOCK_OWNER_HOST_UNKNOWN` | 锁来自另一主机 | 当前版本只支持同机本地工作区；不要共享盘并发写 |
| `MEDIA_NOT_FOUND` | `mediaId` 不在媒体库 | 先确认 `media/<id>/metadata.json` 存在 |
| `ITEM_NOT_FOUND` | `itemId` 不在时间线 | 用 `timeline` 取真实 id |

## 7. 测试

```bash
cd workbench
npm test                  # 完整测试套件（实际数量以测试日志为准）
npm run test:integration  # 真实 FreeCut 集成测试（需 Chrome 与已构建 harness）
```

集成测试会启动真实 Chrome、加载构建后的 FreeCut、经 `window.freecut.editProject` 驱动真实动作层，并在结束时把摘要写入 `.tools/r00.2/evidence/integration-summary.json`。

## 8. 设计约束（不可违反）

1. FreeCut 是唯一权威可写状态，本目录不产生第二套可写时间线（ADR-014）。
2. 命令必须先校验、后执行；拒绝时 `project.json` 字节不变。
3. `trimClip` 只接受 `edge + change + 正数 frames`。
4. 撤销一律走 FreeCut 快照栈；本目录的 `inverse` 只用于审计。
5. 不修改 FreeCut 的 `project.json` 格式，revision 只存在侧车。
6. 不复制任何上游源码；`.tools/` 被 Git 忽略。
7. `state` 是纯只读摘要，不初始化、不迁移、不恢复、不推进 revision。
8. 项目锁仅由 CoFrame 命令进程遵守，FreeCut 浏览器编辑器不取锁；AI 与人工采用顺序交接，不宣称真正并发互斥。
