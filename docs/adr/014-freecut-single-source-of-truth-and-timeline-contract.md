# ADR-014 FreeCut 作为唯一权威编辑状态与 CoFrameTimeline/v1 契约

## 状态

已采纳（2026-12-09），用于 R00.2 授权范围（R00.2.2 / R00.2.3 / R00.2.4）。
本 ADR 不涉及 R01、Phase 08，也不改变 Phase 00–14 旧路线的既有阶段结论。

## 背景

R00.1 已确认 FreeCut 是可运行、可真实编辑、可真实导出 MP4 的工作台底座，并获得负责人范围性验收（`R00.1_STATUS=PASS_WITH_APPROVED_SCOPE`）。

R00.2 要在此之上建立"AI 可结构化驱动剪辑"的能力。这带来一个必须先解决的前提问题：**编辑状态到底有几份真值？**

审计（`docs/coframe-v2/r002.1-fusion-matrix.md`）给出三个候选实现的事实：

| 候选 | 时间单位 | 时间线表达力 | 撤销模型 | revision |
| --- | --- | --- | --- | --- |
| FreeCut | 帧（`from`/`durationInFrames`） | 多轨、keyframe、复合序列、字幕轨、效果栈 | 快照栈 | 无 |
| MakeMyClip Editor | 浮点秒 | 单主视频层 + 有限 compositing（源码注释自述） | 逆操作栈 | `expectedRev` + CAS |
| OpenCut Classic | 帧 + `MediaTime`（120,000 ticks/s） | 中等 | 命令对象 `Command.undo` | 无（内存栈） |

如果允许"FreeCut 时间线 + CoFrame 自有时间线"并存，必然出现：

1. 两套可写真值，任何一方更新都会让另一方陈旧；
2. 两套时间单位（帧 vs 微秒）在非整数帧率下互相漂移；
3. 两套撤销栈，用户按一次 `Ctrl+Z` 无法预期撤销了哪一层；
4. 两套导出输入，成片结果不可归因。

同时，FreeCut 的 project.json 没有 revision 计数，而 R00.2 要求"陈旧命令必须被拒绝"。这个缺口不能靠"再建一个可写时间线"弥补。

## 决策

### 1. FreeCut 工作台是唯一权威可写编辑状态

- 所有编辑（人手 UI 操作与 CoFrame 结构化命令）都作用于 FreeCut 的 domain store，最终落盘在其 `project.json`。
- CoFrame 不维护任何第二套可写时间线，不新增可写 `timeline.json`。
- CoFrame 对时间线的读取一律走**只读投影**，投影结果不得回写。

### 2. CoFrameTimeline/v1 是只读投影契约

实现：`workbench/src/timeline-v1.mjs`，`TIMELINE_SCHEMA_VERSION = 'coframe.timeline/v1'`。

投影结构：

```text
project   { id, canvas{width,height}, rate{num,den} }
tracks[]  { id, kind, order, name, locked, muted, visible, solo }
clips[]   { id, trackId, kind, startFrame, durationFrames, startUs, durationUs,
            sourceInFrame, sourceOutFrame, mediaId, speed, linkedGroupId,
            volumeDb, transitionIds[] }
transitions[] { id, trackId, leftClipId, rightClipId, kind, durationFrames }
linkedGroups  { <linkedGroupId>: [clipId...] }
revision, extensions
```

约束：

- 投影是**纯函数**，输入 FreeCut 文档，输出结构化对象，无 I/O、无副作用。
- 不做任何"修正性"处理（不夹紧、不排序重排、不补默认值改变语义），保证"看到的就是真的"。
- 扩展字段放 `extensions`，避免污染 v1 必选字段。

### 3. 时间表示：微秒 canonical + 有理数帧率

实现：`workbench/src/time.mjs`。

- 对外 canonical 时间单位：**微秒**（`TIME_BASE = 1_000_000`），整数。
- 帧率：有理数 `{num, den}`，如 30000/1001、24000/1001，而不是浮点 29.97/23.976。
- 所有换算用整数乘除 + **单次** half-away-from-zero 舍入，不做浮点累加。
- 与 FreeCut 帧制互转时，`framesToUs` 用有理数精确乘法，`usToFrames` 用同一舍入规则。
- 参考 `120,000 ticks/second` 的换算用于与 OpenCut Classic `MediaTime` 对照验证，不作为内部存储单位。

非整数帧率验收（已实测，见 `workbench/tests/time.test.mjs`）：

```text
29.97  (30000/1001)：一小时累计误差 0 µs
23.976 (24000/1001)：一小时累计误差 0 µs
24 / 25 / 30 / 50 / 60      ：整帧往返恒等
量化：50_000µs @30fps → 66_667（第 2 帧，half away from zero）
      49_000µs @30fps → 33_333（第 1 帧）
与 OpenCut Classic 常量一致：5_005 / 5_000 / 4_800 / 4_004 ticks per frame
```

### 4. revision 与外部变更检测放在侧车，不改 Project 格式

FreeCut 文档格式属于上游，本 ADR 不修改。CoFrame 在其旁维护：

```text
projects/{projectId}/coframe/edit-state.json   # 单调 revision + timelineStateHash + 幂等索引
projects/{projectId}/coframe/oplog.jsonl       # append-only 操作日志
```

- `revision` 从 0 起单调递增，只在 CoFrame 命令成功提交时 +1。
- 每次读取时重算 `timelineStateHash`（sha256，仅含 `id/canvas/rate/tracks/clips/transitions/linkedGroups`）；与上次记录不一致即视为**带外变更**（有人手剪），自动 `revision+1`、`externalChangeCount+1` 并写 `external-change` 日志。
- 因此人手编辑会让携带旧 `expectedRevision` 的 AI 命令被确定性拒绝，而不是静默覆盖。
- 摘要刻意**排除** `name`、`updatedAt`、`sourceDocument` 与 UI 状态（`currentFrame`、`zoomLevel`），否则改名或滚动播放头都会误判为编辑。

### 5. 撤销一律走 FreeCut 快照栈

- 命令层记录的 `inverse` 只用于**结构化审计与回滚校验**，不注册为第二套撤销栈。
- 用户在 UI 里按 `Ctrl+Z`，撤销的是 FreeCut `timeline-command-store` 的快照。
- CoFrame 命令执行完必须能与随后的手动撤销共存：撤销后时间线 hash 变化 → revision 前进 → 下次命令需新 revision。

### 6. 提交前验证（verify-before-commit）

命令执行顺序固定为：

```text
命令解析 → 参数校验 → 项目/媒体访问检查 → revision 检查 → FreeCut 动作 → 后置状态校验 → 原子写
```

- 后置状态校验不通过 → **不写** project.json，项目文档字节保持不变。
- 校验通过 → 临时文件 + rename 原子写，随后更新 revision、追加 oplog。
- 该性质在集成测试中被逐条断言（9 条拒绝路径后文件字节不变）。

## 可选方案与否决理由

| 方案 | 否决理由 |
| --- | --- |
| CoFrame 自建可写时间线，导出时同步到 FreeCut | 双真值；同步失败即数据丢失；违反"唯一权威状态" |
| 直接改 FreeCut project.json 而不经动作层 | 绕过真实编辑逻辑与快照撤销，UI 不刷新，无法验证"真实作用" |
| 采用 MakeMyClip 的 CompositionDoc 作为 CoFrame 内部模型 | 表达力不足（单主视频层），且引入秒制浮点时间 |
| 采用 OpenCut Classic 的 `MediaTime` 作为内部单位 | 120,000 与 1,000,000 都能表示非整数帧率，但微秒与 FFmpeg/音频/API 更直接一致；且避免与上游 tick 语义混淆 |
| 用 revision 直接写进 project.json | 修改上游文档格式，破坏 FreeCut 兼容与升级路径 |

## 后果

正面：

- 只有一个可写真值，AI 与人手编辑天然落在同一条链路上；
- 非整数帧率零漂移，导出时长可解释；
- 陈旧命令被确定性拒绝，多写入者场景安全；
- 拒绝路径不产生半成品文档；
- FreeCut 仍可独立升级，CoFrame 侧车不侵入其格式。

代价与限制：

- 每次命令都需重算时间线 hash，工程规模增大后需评估成本（当前测试工程无感）；
- 侧车与 project.json 是两份文件，存在"写 project.json 成功、写侧车失败"的窗口，需在后续批次加入 reconcile（MakeMyClip 的 `reconcile` 是参考）；
- revision 语义是"CoFrame 视角的变更计数"，不等于上游版本号，不得对外宣称是 FreeCut 的 revision；
- 投影是只读快照，不提供增量订阅，命令层必须每次重新读取。

## 重新评估条件

出现下列任一情况时重开本 ADR：

1. FreeCut 上游引入自己的 revision / CAS 或事务机制；
2. 需要多端并发写同一 project（届时需服务端权威锁或 CRDT）；
3. 时间线规模导致 hash 计算成为命令延迟瓶颈；
4. 需要把 CoFrameTimeline/v1 作为对外公开 API 契约（届时需版本化与兼容策略）。
