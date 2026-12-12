# CoFrame 编辑命令协议 EditCommand/v1

版本：`coframe.edit-command/v1`
结果契约：`coframe.edit-result/v1`
状态侧车：`coframe.edit-state/v1`
实现：`workbench/src/command-schema.mjs`、`workbench/src/executor.mjs`、`workbench/src/op-plans.mjs`
日期：2026-12-09（R00.2.3）

本协议只定义"如何向权威时间线安全地提出一次编辑"，不定义 AI 如何规划剪辑。任何命令最终都必须落到 FreeCut 的真实动作层（ADR-014），不存在旁路写入。

## 1. 设计目标

| 目标 | 实现手段 |
| --- | --- |
| 机器可校验 | 全字段严格校验，先校验后执行，畸形命令永不触达编辑层 |
| 可重放 | `commandId` + `idempotencyKey` 幂等索引 |
| 可并发安全 | `expectedRevision` 乐观并发，陈旧命令确定性拒绝 |
| 可审计 | append-only `oplog.jsonl`，每次尝试都留痕 |
| 可逆 | 结果携带结构化 `inverse` |
| 语义无歧义 | trim 用 `edge + change + 正数帧`，绝不用有符号增量 |
| 失败不变更 | verify-before-commit，拒绝时项目文档字节不变 |

## 2. 命令信封

```json
{
  "schemaVersion": "coframe.edit-command/v1",
  "commandId": "cmd-0001",
  "projectId": "r002-demo",
  "expectedRevision": 3,
  "operationType": "splitClip",
  "params": { "itemId": "clip-abc", "frame": 45, "linked": true },
  "source": { "kind": "ai", "actor": "coframe-planner", "tool": "coframe-edit" },
  "idempotencyKey": "split-clip-abc-at-45",
  "issuedAt": "2026-12-09T14:00:00.000Z",
  "reason": "把开场镜头切成两段以插入转场"
}
```

### 2.1 字段约束

| 字段 | 类型 | 必填 | 约束 |
| --- | --- | --- | --- |
| `schemaVersion` | string | 是 | 必须精确等于 `coframe.edit-command/v1` |
| `commandId` | string | 是 | `^[A-Za-z0-9._:-]{1,128}$` |
| `projectId` | string | 是 | 同上，且必须是已存在工程 |
| `expectedRevision` | integer | 是 | `>= 0`，必须等于当前 revision |
| `operationType` | string | 是 | 六种之一，否则 `UNSUPPORTED_OPERATION` |
| `params` | object | 是 | 按 operationType 校验 |
| `source.kind` | enum | 是 | `human` / `ai` / `system` |
| `source.actor` | string | 是 | 非空，操作者标识 |
| `source.tool` | string | 否 | 产生命令的工具名 |
| `idempotencyKey` | string | 是 | 同上格式；同键同工作→重放，同键异工作→拒绝 |
| `issuedAt` | ISO-8601 | 否 | 出现时必须可解析 |
| `reason` | string | 否 | 人类可读意图，写入日志 |

## 3. 六种操作

### 3.1 `addClip` — 新增片段

```json
{
  "mediaId": "media-video-01",
  "startFrame": 0,
  "trackId": "track-v1",
  "durationInFrames": 180,
  "sourceInFrame": 15,
  "sourceOutFrame": 195
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `mediaId` | 是 | 必须存在于 workspace 媒体库 |
| `startFrame` | 是 | 整数 `>= 0`，时间线帧 |
| `trackId` | 否 | 省略时由上游按媒体类型新建/选择轨道 |
| `durationInFrames` | 否 | `> 0`；**显式给源窗口时省略，由源窗口推导** |
| `sourceInFrame` / `sourceOutFrame` | 成对 | 必须同时出现且 `out > in`；`in >= 0` |

语义要点：

- 视频素材会自动创建同 `linkedGroupId` 的音频 companion。
- 结果必须同时通过 `addClip:audio-companion-linked` 与 `addClip:audio-companion-aligned`。后者是本协议对上游静默行为的加固：上游用两次独立 `addItem` 分别落 video 与 audio，两次都会被重叠推挤，可能产生"共享 linkedGroupId 但 `from` 不同"的错位对。
- 与目标轨已有片段重叠时，上游会静默推挤。CoFrame 检出 `startFrame` 偏离即返回 `TIMELINE_RANGE_INVALID`，并提示"请选择空帧或其他轨道"。

### 3.2 `moveClip` — 移动片段

```json
{ "itemId": "clip-abc", "startFrame": 210, "trackId": "track-v2", "linked": true }
```

- `linked` 默认 `true`：对 linked 组内**每个成员**分别下发移动，保证组内 `startFrame` 与 `trackId` 一致。
- 期望状态校验：每个成员的 `startFrame` 精确等于请求值。

### 3.3 `splitClip` — 分割

```json
{ "itemId": "clip-abc", "frame": 45, "linked": true }
```

- `frame` 是**时间线绝对帧**，不是相对量。
- 校验项：`left-id-returned`、`left-clip-present`、`right-clip-present`、`left-start-preserved`、`right-start-at-frame`、`durations-add-up`、`media-identity-preserved`、`linked-group-split`、`linked-audio-split-at-frame`。
- 帧落在片段外 → `SPLIT_OUT_OF_RANGE`。

### 3.4 `trimClip` — 修剪

```json
{ "itemId": "clip-abc", "edge": "start", "change": "shrink", "frames": 10, "linked": true }
```

这是本协议最刻意的设计：**不使用有符号增量**。上游 `trimItemStart(id, trimAmount)` 是"正值缩短、负值延长"的有符号量，AI 侧极易把方向搞反且错误不可见。协议改成三正交字段：

| 字段 | 取值 |
| --- | --- |
| `edge` | `start` / `end` |
| `change` | `shrink` / `extend` |
| `frames` | 正整数 `> 0` |

由 `op-plans.mjs` 转成上游有符号量，并在转换后**用真实帧数复核**（`trimClip:not-clamped`）。上游 `clampTrimAmount` 会被源边界与相邻片段夹紧，一旦实际变化量 != 请求量即返回 `TRIM_CLAMPED`，不静默接受。

越界判定：

- `edge:'end' extend` 超出媒体源长度 → `SOURCE_RANGE_OUT_OF_BOUNDS`
- `edge:'start' extend` 使 `startFrame < 0` → `TIMELINE_RANGE_INVALID`

### 3.5 `removeClip` — 删除

```json
{ "itemId": "clip-abc", "linked": true }
```

或

```json
{ "itemIds": ["clip-a", "clip-b"], "linked": false }
```

- 二者至少一个；同时给出时合并去重。
- `linked` 默认 `true`：上游 `removeItems` 在 `linkedSelectionEnabled` 下自动扩展 linked 项，本协议把该扩展显式化并要求结果包含完整 `affected.linkedClipIds`。
- 校验项：`removeClip:no-dangling-transitions`（不留指向已删片段的转场）、`removeClip:no-new-overlap`。

### 3.6 `setVolume` — 设置音量

```json
{ "itemId": "clip-audio-01", "volumeDb": -6.5 }
```

- `volumeDb` 为有限数，范围 `[-60, 12]` dB，否则 `COMMAND_INVALID`。
- 逆操作记录原值，可直接恢复。

## 4. 结果信封 EditResult/v1

```json
{
  "schemaVersion": "coframe.edit-result/v1",
  "commandId": "cmd-0001",
  "projectId": "r002-demo",
  "operationType": "splitClip",
  "status": "applied",
  "code": "OK",
  "message": "",
  "revisionBefore": 3,
  "revisionAfter": 4,
  "idempotentReplay": false,
  "affected": { "clipIds": ["clip-abc", "clip-new"], "linkedClipIds": ["clip-audio-abc"] },
  "verification": { "passed": true, "checks": [ { "name": "splitClip:right-start-at-frame", "ok": true, "expected": 45, "actual": 45 } ] },
  "inverse": { "operations": [ ... ] },
  "durationMs": 412,
  "executedAt": "2026-12-09T14:00:00.412Z"
}
```

`status` 只允许三种：

| status | 含义 | CLI 退出码 |
| --- | --- | --- |
| `applied` | 真实执行并通过全部校验，已提交 | 0 |
| `idempotent_replay` | 同键同工作重放，未再次改动 | 0 |
| `rejected` | 任一步拒绝，**未提交** | 2 |

## 5. 错误码

| code | 触发条件 | 是否写盘 |
| --- | --- | --- |
| `COMMAND_INVALID` | 信封或参数格式非法 | 否 |
| `UNSUPPORTED_OPERATION` | operationType 不在六种内 | 否 |
| `PROJECT_NOT_FOUND` | 工程目录不存在 | 否 |
| `PROJECT_STATE_UNREADABLE` | project.json 无法解析 | 否 |
| `MEDIA_NOT_FOUND` | mediaId 不在媒体库 | 否 |
| `ITEM_NOT_FOUND` | itemId 不在时间线 | 否 |
| `TRACK_NOT_FOUND` | trackId 不存在 | 否 |
| `SOURCE_RANGE_OUT_OF_BOUNDS` | 源窗口越界或区间反转 | 否 |
| `TIMELINE_RANGE_INVALID` | 时间线帧非法、重叠推挤、start 变负 | 否 |
| `TRIM_CLAMPED` | 上游夹紧导致实际变化量 ≠ 请求量 | 否 |
| `SPLIT_OUT_OF_RANGE` | 分割帧在片段外 | 否 |
| `REVISION_CONFLICT` | `expectedRevision` ≠ 当前 revision | 否 |
| `DUPLICATE_COMMAND` | 同 `idempotencyKey` 但工作内容不同 | 否 |
| `APPLY_FAILED` | FreeCut 桥执行抛错 | 否 |
| `VERIFICATION_FAILED` | 后置状态校验不通过 | 否 |
| `WRITE_FAILED` | 原子写失败 | 已尽力回滚 |

关键性质：除 `WRITE_FAILED` 外的所有拒绝路径，`project.json` 的**字节内容保持不变**。集成测试对 9 条拒绝路径逐条断言这一点。

## 6. 幂等

索引位于 `edit-state.json` 的 `appliedCommands`：

| 场景 | 判定 | 返回 |
| --- | --- | --- |
| 新 `commandId` + 新 `idempotencyKey` | 正常执行 | `applied` |
| 同 `idempotencyKey`，且 payload 摘要一致 | 视为重放 | `idempotent_replay`，返回首次结果，不改时间线 |
| 同 `idempotencyKey`，payload 摘要不同 | 键复用冲突 | `DUPLICATE_COMMAND` |
| 同 `commandId` 但不同键 | 视为不同命令 | 按新命令处理 |

## 7. revision 与带外变更

侧车文件：`projects/{projectId}/coframe/edit-state.json`

```json
{
  "schemaVersion": "coframe.edit-state/v1",
  "projectId": "r002-demo",
  "revision": 4,
  "timelineStateHash": "sha256:...",
  "externalChangeCount": 1,
  "appliedCommands": [ { "commandId": "...", "idempotencyKey": "...", "payloadHash": "...", "revision": 4 } ],
  "updatedAt": "..."
}
```

- 读取时重算 `timelineStateHash`；与记录不一致 → 判定有人在 CoFrame 之外改过时间线 → `revision += 1`、`externalChangeCount += 1`，写 `external-change` 日志。
- 摘要只覆盖 `id/canvas/rate/tracks/clips/transitions/linkedGroups`，排除 `name`、`updatedAt`、`currentFrame`、`zoomLevel`。
- 因此"AI 下命令 → 人手动拖一下 → AI 再下命令"必然触发一次 `REVISION_CONFLICT`，AI 必须重读时间线后再提。

## 8. 操作日志

文件：`projects/{projectId}/coframe/oplog.jsonl`，append-only，每行一条：

| kind | 内容 |
| --- | --- |
| `applied` | commandId、operationType、revisionBefore/After、affected、inverse |
| `rejected` | commandId、code、message、revision |
| `external-change` | revision、新旧 hash、检测时间 |

日志只追加，不改写历史行；不记录媒体内容、不记录路径、不记录任何用户隐私数据。

## 9. 执行链路（必须按序）

```text
① validateCommand        参数与信封校验（纯函数，无 I/O）
② loadProjectDocument    工程存在性与可解析性
③ ensureMediaLinked      媒体存在性与工程引用登记
④ loadEditState          revision 与 hash（含带外变更检测）
⑤ 幂等索引检查            replay / duplicate
⑥ revision 比较          陈旧即 REVISION_CONFLICT
⑦ planCommand            语义命令 → 上游 wire ops + 期望状态 + inverse
⑧ bridge.apply           经 window.freecut.editProject 驱动真实动作层
⑨ 后置状态校验            逐项 checks，任一失败即拒绝
⑩ 原子提交               project.json（temp+rename）→ edit-state → oplog
```

⑦ 之后仍有任何失败，均不得写盘。

### 9.2 可信调用方上下文（R00.2.5-T02-R1）

`EditCommand/v1` 是调用方可控的 JSON。`source.kind`、`source.actor`、`force`、`overrideReason`、`lockedBy` 都是普通字段，**不能**单独作为人工授权的证明。R1 增加进程级可信上下文（`workbench/src/principal.mjs`）：

```text
channel = ai   （默认；workbench/bin/coframe-edit.mjs 使用 createAiPrincipal）
channel = owner（workbench/bin/coframe-owner-console.mjs 使用 owner key 签发授权）
```

- 默认 fail-closed：未传 principal 时按 `ai` 处理，因此“忘记传参”永远不会获得人工权限。
- owner key：`generateOwnerKey()` 生成的 `coframe.owner-key/v1` 文件，`writeOwnerKey()` 以 `0o600` 落盘，按约定放在仓库之外（例如 `%USERPROFILE%\.coframe\owner-key.json`）；`loadOwnerKey(file, { repoRoot })` 拒绝仓库内路径。
- 授权：`signOwnerCommand()` 生成 `coframe.owner-grant/v1`，HMAC-SHA256 覆盖命令摘要（`commandDigest` / `grantPayload`，排除 grant 自身）+ `nonce` + 120 s TTL；执行器在 plan 之前对每条命令调用 `authorizeCommand()`，AI 通道伪造 `source.kind="human"`、伪造 grant、过期或换内容重放都会被拒绝（`LOCK_REQUIRES_HUMAN` / `LOCK_OVERRIDE_REQUIRES_HUMAN` / `PRINCIPAL_INVALID`）。
- 审计：人工授权写入工程 sidecar `projects/<projectId>/coframe/owner-authorizations.jsonl`（`ownerAuditPath` / `ownerAuditRecord`，含 principal、keyId、命令摘要）。
- 未来 HTTP API：角色必须由服务端会话绑定，**禁止**从请求体读取 role/force/grant。

`trusted-authority.test.mjs`（8 项）与 `real-process-crash.test.mjs`（1 项）覆盖上述边界；人工真实验收仍以负责人书面确认为准。

### 9.3 恢复写操作授权（R00.2.5-T02-R2）

`recover` / `migrate` **不是**普通编辑命令，AI 通道不得调用：

```text
workbench/bin/coframe-edit.mjs     recover|migrate → RECOVERY_OWNER_INTERACTION_REQUIRED（在任何规划/加锁/写 journal 之前）
                                   migrate 未实现 → MIGRATE_NOT_SUPPORTED（不再映射为 recover）
workbench/bin/coframe-recover.mjs  严格只读诊断：journal / project.json / edit-state.json / 恢复计划 / 风险建议
                                   （永不写盘，不再输出可直接复制的授权字符串）
workbench/bin/coframe-owner-console.mjs recover
                                   唯一恢复写入口：校验 owner key → 重算恢复计划摘要 → 签发一次性授权 →
                                   executor.recover(projectId, { caller: "owner-console", authorization })
```

授权信封 `coframe.recovery-auth/v1`（`workbench/src/recovery-authorization.mjs`）至少含：

```json
{ "schemaVersion": "coframe.recovery-auth/v1", "action": "recover", "operator": "owner",
  "keyId": "…", "workspace": "…", "projectId": "…", "recoveryPlanDigest": "sha256:…",
  "issuedAt": "…", "expiresAt": "…", "nonce": "…", "signature": "hmac-sha256:…" }
```

- 签名覆盖上述除 `signature` 外的全部字段；恢复前**重新计算实际计划摘要**，与授权中的 `recoveryPlanDigest` 不一致即拒绝（`RECOVERY_PLAN_CHANGED`）。
- `workspace` / `projectId` / `action` 任一不符即拒绝；`expiresAt` 到期拒绝；`nonce` 单次消费（`recovery-grants.json`），重放拒绝。
- 错误 keyId / 错误 owner key / 缺失授权 → `OWNER_AUTHORIZATION_REQUIRED` / `RECOVERY_AUTHORIZATION_INVALID`。
- 审计追加写入工程 sidecar `recovery-audit.jsonl`：操作人、时间、projectId、workspace、keyId、授权摘要、计划摘要、
  恢复前/后状态、结果、失败原因；**成功与失败都写**，不删除历史 journal/oplog。
- 安全假设：owner key 在仓库外（`%USERPROFILE%\.coframe\owner-key.json`），但同账户进程在 OS 层仍可读取，
  记为 `LOCAL_TRUSTED_OPERATOR_ONLY`（见 `docs/coframe-v2/security/windows-owner-key-acl.md`）。

`recovery-authorization.test.mjs`（11 项）覆盖：AI recover/migrate 拒绝且不改工程、错误 key、过期、计划篡改、
错误 workspace/projectId、nonce 重放、正确授权恢复、审计追加、恢复后重开。

## 10. 明确不在本协议范围

- `setTransform`、`addEffect`、`removeTransition`（R00.2.5-T01 只新增 `addText` 与 `addTransition`，见 §11）；
- 质量预检与自动返修；
- 素材理解结果注入（CoDirector/CoEdit 语义层）；
- 对外公开 HTTP API（当前只有本地 CLI 与 Node 入口）；
- 锁定交互界面（锁定命令与持久化见 §12，界面按任务书留到 MVP-05）。

这些属于 R00.2.5 之后，需负责人另行授权。

## 11. R00.2.5-T01 增量（2026-12-11）

在 m01105 授权范围内，`operationType` 从 6 个扩展为 8 个：

```text
addClip, moveClip, splitClip, trimClip, removeClip, setVolume, addText, addTransition
```

`addText` 与 `addTransition` 的参数约束、放置语义、上游真实行为、逆操作边界和测试证据，统一见独立契约：

- `docs/coframe-v2/t01-edit-command-contract.md`

本协议的 §1–§9（信封、修订、幂等、事务、错误模型）继续完全适用，不因新增两个操作而改变。

## 12. R00.2.5-T02 增量（2026-12-11）：batchEdit 与锁定

`operationType` 再增加 3 个：`batchEdit`、`lockItems`、`unlockItems`。前 8 个单操作契约**保持不变**。

### 12.1 `batchEdit`

```json
{
  "commandId": "batch-01",
  "projectId": "project-abc",
  "expectedRevision": 11,
  "operationType": "batchEdit",
  "params": {
    "batchId": "ai-plan-2026-12-11-a",
    "operations": [
      { "opId": "c1", "operationType": "addClip", "params": { "mediaId": "...", "trackId": "video-1", "startFrame": 0 } },
      { "opId": "c2", "operationType": "trimClip", "params": { "itemId": "@c1.clipIds.0", "startFrame": 0, "endFrame": 60 } }
    ]
  },
  "source": "ai",
  "idempotencyKey": "batch-01"
}
```

- `batchId` 必填，字符串，是幂等窗口的键。三种情况严格区分：
  1. 同 `commandId` + 同内容 → 重放，返回既有结果（结果带 `replay.marker = "idempotent_replay"`，不再执行）；
  2. 同 `commandId` + 不同内容 → `DUPLICATE_COMMAND` / `IDEMPOTENCY_HISTORY_UNVERIFIABLE`（沿用私有 idempotency 账本，绝不静默重跑）；
  3. 不同 `commandId` + 已提交过的 `batchId` → `DUPLICATE_COMMAND`，message 指明原 `commandId`。
- `operations[].opId` 可选，缺省为 `op-<序号>`；一旦出现必须批内唯一，重复即 `BATCH_INVALID`。
- 上限 `BATCH_MAX_OPERATIONS = 200`，超出 `BATCH_TOO_LARGE`；空批次 `BATCH_INVALID`（`a batch needs at least one operation`）；
  嵌套 `batchEdit` 直接拒绝（`BATCH_INVALID`，`batches cannot be nested`），不设递归深度。
- 跨操作引用：`@<opId>.clipIds[.N]` 或 `@<opId>.linkedClipIds[.N]`（`BATCH_REF_PATTERN`），
  只能引用**同一批次内更早**的操作；规划阶段解析失败整批不执行。
- 可批处理的操作：8 种单操作（`BATCHABLE_OPERATIONS`）。`lockItems` / `unlockItems` **不得**放进批次，
  出现即 `LOCK_REQUIRES_HUMAN`——锁定只能由人类单独发命令，防止 AI 用批次夹带锁操作。

### 12.2 原子性与回滚

批次与单命令共用一次事务：

1. 一次 `validateCommand`（含每条子操作参数归一化）；
2. 一次 `loadEditState` + revision 比较（`expectedRevision`）；
3. 一次 `preflightConflicts`（锁定预检只看批次整体触达的范围）；
4. 逐条 `planCommand` + `bridge.apply`，全部在内存态上累积；
5. **全部成功后**才 `verify` + 原子提交（project.json → edit-state → oplog → journal）；
6. 任一条失败：不写盘，journal 追加 `rejected` 记录（含失败子操作的 `opId` 与错误码），
   revision 与 `project.json` 字节不变。

批次不会部分提交，也不会为了"看起来干净"删除仍有恢复价值的 journal 记录。
崩溃恢复沿用 `recover`：批次 journal 记录带 `batchId` 与子操作进度，恢复时按最后一个已提交步骤续跑或整体作废。

### 12.3 提交前冲突再核对

进入原子提交前，执行器会**再次**读取权威 `project.json` 计算 hash，与规划阶段记录的 hash 比较；
不一致即 `CONCURRENT_MODIFICATION`，整批拒绝。这只能缩小、不能消除人工编辑与 AI 批次的竞态窗口：
浏览器编辑器当前不持有项目锁，**互斥写入是 MVP-05 的硬前置要求**，不得声称已彻底解决并发。

### 12.4 `lockItems` / `unlockItems`

```json
{ "operationType": "lockItems",
  "params": { "items": [{ "itemId": "clip-abc" }, { "trackId": "video-1", "startFrame": 0, "endFrame": 90 }],
              "reason": "user approved opening" },
  "source": "human" }
```

- 锁定目标二选一：`{ itemId }`（片段锁，视频/字幕/音频统一按 item 处理）或 `{ trackId, startFrame, endFrame }`（时间范围锁）。
  单条命令最多 200 个目标，重复目标 `LOCK_SET_INVALID`。
- `source` 必须是 `human`：AI 创建锁定被拒（`LOCK_REQUIRES_HUMAN`）；
  任何 `force: true` 覆盖只有 `source=human` 且带 `overrideReason` 才允许，AI 覆盖被拒（`LOCK_OVERRIDE_REQUIRES_HUMAN`）。
- `unlockItems` 接受 `{ lockIds: [...] }` 或 `{ all: true }`（二者互斥）。
- 落盘位置：项目 sidecar `edit-state.json` 的 `locks`，结构 `{ "schemaVersion": "coframe.lock-set/v1", "entries": [...] }`。
  每条 entry 记录 `lockId`、目标（`itemId` 或 `trackId+startFrame+endFrame`）、锁定时片段快照
  （`trackId`、`from`、`durationInFrames`、`label`）、`lockedBy`、`source`、`createdAt`。
- 冲突：`LOCKED_RANGE_CONFLICT`，`details.conflicts[]` 列出 `lockId`、`reason`、触达范围；
  批次内任一子操作命中锁定 → **整批拒绝**。
- 间接影响：转场两侧镜头之一被锁定即拒（重叠窗口判定）；片段移动后与锁定区间重叠同样拒绝。
- 锁定不会因为批次失败、重启或重开工程而丢失；只有人类 `unlockItems` 才会移除。

### 12.5 未覆盖的边界（如实记录）

- `moveClip` 本身不校验片段重叠（上游与既有执行器行为，T02 未改变），锁定判定仍然生效。
- 时间范围锁不绑定片段身份：人工在编辑器里拖走片段后，锁定的是"那段坐标"，不是"那个片段"。
- 锁定交互界面、锁定高亮、自然语言"解锁第 2 镜"均未实现（按任务书留到 MVP-05）。
