# CoFrame 2.0 融合架构预审

更新日期：2026-12-09

## 1. 结论

建议采用“FreeCut 工作台 + 统一编辑命令/时间线边界 + 旧 CoFrame 智能媒体后端”的组合，而不是整仓合并三个编辑器。

```text
Android / Web / Desktop
          |
          v
CoFrame Product API + Project Authorization
          |
          +---- FreeCut Workbench Adapter
          |       media library, multi-track UI, preview, export
          |
          +---- CoFrame Edit Command Service
          |       typed ops, expected revision, inverse, audit
          |
          +---- Existing FastAPI + MySQL + Worker
                  authorization, analysis, AI adapters, render jobs
```

## 2. 已核对的开源能力

### 2.1 FreeCut

- 浏览器端多轨时间线、预览、关键帧、效果、蒙版、转场、音频、代理和 MP4/WebM/MOV/MKV 导出。
- Zustand 状态与命令历史；`headless/edit.mjs` 可驱动真实时间线动作层。
- 19 种结构化编辑操作已实际通过：`addClip`、`split`、`trimStart/End`、`removeItems`、`addTransition`、`addKeyframe`、`addEffect`、`setTransform` 等。
- 项目以普通文件保存到用户选择的 workspace；媒体默认留在本地。
- Agent 接口目前不是正式产品 API，headless 工具仍是工程接口，需要版本化封装。

### 2.2 OpenCut / OpenCut Classic

- 新 OpenCut 当前是 Rust/桌面/插件优先的重写，网页 `editor` 路由仍是 “Coming soon”；Editor API、MCP 和 headless 都只是规划。
- Classic 有成熟动作层、`Command`/`BatchCommand`、撤销/重做、时间线快照、OPFS/local storage、迁移和 Rust `MediaTime`。
- Classic 已归档，不应直接成为 CoFrame 长期第二底座。
- 适合借鉴低门槛操作、命令批次、选择恢复和整数 tick 时间模型。

### 2.3 MakeMyClip Editor

- MIT 代码，Node 24、MCP server、CLI、浏览器 UI。
- `CompositionDoc` 是唯一源；`CompositionOp` 是结构化操作；`applyOpsTracked` 同时生成逆操作。
- `composition.json` 与 `composition-ops.json` 分离，带 revision、写锁、CAS、undo/redo 和 crash reconcile。
- 提供 silence、transcript、captions、J/L-cut、reframe、loudness、FCPXML/XMEML 等高层 verb。
- FFmpeg 作为子进程执行；打包的 `ffmpeg-static` 是独立 GPL 许可。

## 3. 推荐方案

### 3.1 正式时间线

定义版本化 `CoFrameTimeline/v1` 作为产品边界，要求：

- 稳定 Project、Track、Clip、Transition、Effect、Layer ID；
- 有符号 64 位微秒或统一整数 tick 作为 canonical 时间；
- 源媒体保留有理数帧率、time base、source range；
- 非破坏式 source reference，不保存临时 blob URL；
- 轨道语义、z-order、linked group、授权引用和 schema 版本明确；
- FreeCut、Android Media3 和 FFmpeg 只能通过适配器消费同一模型。

R00.1 不立即改旧 `StoryTimeline/v3`，也不宣称新 canonical schema 已实现。R00.2 应先写 ADR 和双向兼容夹具，再做迁移。

### 3.2 统一编辑命令

推荐吸收 MakeMyClip 的“verb → op → revision/inverse”模式，而不是让 LLM 直接改 Zustand store：

```text
User / CoDirector
  -> EditIntent/v1
  -> EditCommand/v1
  -> validate authorization + schema + expectedRevision
  -> apply atomically
  -> persist op log + inverse + provenance
  -> return resulting revision and validation report
```

最低命令族：

- `add_media`、`remove_media`、`move`、`trim`、`split`、`ripple_delete`
- `add_track`、`set_transform`、`set_volume`、`add_effect`、`add_transition`
- `add_text`、`caption_speech`、`set_duration`
- `undo`、`redo`
- AI 高层 verb 只做 planner，最终必须降为上述原子命令。

每个命令至少记录：操作 ID、项目 ID、目标时间线、expected revision、操作者、来源（人工/AI/系统）、模型版本、前向操作、逆操作和生成时间。

### 3.3 撤销与并发

- FreeCut 负责工作台的即时命令历史和 UI 选择恢复。
- 服务端持久 op log 负责跨会话、AI 与人工共同编辑的审计和恢复。
- 使用 revision compare-and-swap、项目级写隔离和幂等键。
- R00.2 需要先证明 UI history 与持久 op log 在 split/trim/remove/linked audio 上不会双写或漂移。

### 3.4 媒体与隐私

三种后续模式必须显式区分：

1. `LOCAL_ONLY`：浏览器本地 workspace，分析也在本地。
2. `LOCAL_AGENT`：浏览器只把授权窗口或派生特征交给本机 CoFrame Worker，原始素材不出设备。
3. `AUTHORIZED_REMOTE`：只在用户明确授权后向可替换模型服务发送最小必要数据。

FreeCut 的 File System Access handle 不能直接跨进程使用。后续需要设计本地 Agent/浏览器桥，由用户授权目录并向 Worker 提供最小读取许可、哈希和撤回状态。不得将任意本地路径暴露给 HTTP 请求，也不得默认上传全部素材。

### 3.5 AI 后端

- 保留现有 Python FastAPI、MySQL 和独立 Worker，避免重建任务系统。
- CoAlign、EventGraph、StoryOpt、CoQuality、CoAudio、CoSense 继续由 Python 包或服务提供。
- FreeCut 现有本地 ASR、场景检测、语义检索和 TTS 可作为隐私友好的快速路径。
- 禁止商业发布的非商用模型（当前 MusicGen）必须隔离。
- Python 决策输出统一映射为 `EditCommand/v1`，不能直接修改浏览器内部 store。

### 3.6 Android

- Media3 继续作为播放和预览基础。
- Android 不导入 FreeCut TypeScript 或旧 Python 模块，只调用版本化 API、共享契约和对象流。
- Android 本地草稿可保留非关键缓存，正式项目时间线和权限以服务端/统一文档为准。

## 4. 不推荐方案

- 同时把 FreeCut、MakeMyClip 和旧 CoFrame UI 都作为正式编辑器。
- 把 MakeMyClip 的秒浮点 CompositionDoc 直接扩展成跨设备主格式。
- 让 LLM 直接操作 DOM、Zustand 内部对象或 FFmpeg 字符串。
- 为了省事把原始媒体全部上传云端。
- 直接把 OpenCut Classic 最新代码替换 FreeCut；Classic 已归档且同样需要大范围重构。

## 5. R00.2 前必须决定

1. canonical timeline 使用微秒还是整数 tick；是否兼容旧微秒契约和 Media3。
2. 统一命令是复用 MakeMyClip 代码、重写其模型，还是只借鉴协议。
3. FreeCut workspace 与旧 Project/MySQL 的权威关系和撤回传播。
4. 本地浏览器 AI 与本机 Python Worker 的选择规则。
5. 是否有统一的授权服务作为所有素材访问的唯一闸门。
