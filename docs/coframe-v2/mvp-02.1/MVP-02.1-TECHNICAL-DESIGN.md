# MVP-02.1 技术设计

状态：ENGINEERING_IMPLEMENTED / REAL_MODEL_BLOCKED
日期：2026-12-13
分支：`feature/mvp-02.1-multimodal-understanding`
基线：`a8e216af4b72fd8d282f6927dbd05cf3bc600cfa`

## 1. 范围与边界

本轮只实现“单个视频素材 → 本地预处理 → 可选真实多模态语义 → 结构化结果 → 持久化 → 只读工作台展示”。

不做：自动成片、自然语言批量剪辑、多视频叙事、多人协同、时间线自动修改、Android、数据库迁移、FreeCut 上游修改、`main` 合并。

## 2. 架构

```text
CLI / HTTP viewer
        │
        ▼
understanding/service.mjs       编排、授权门禁、失败恢复
   │             │
   │             └──────────────► provider.mjs
   │                              OpenAI-compatible 适配器
   │                              （默认 disabled；无 Key 不构造）
   ▼
media-analyzer.mjs              本地 FFmpeg/FFprobe
   ├─ ffmpeg.mjs                哈希、探测、镜头、关键帧、音频、质量帧
   ├─ contracts.mjs             版本化契约、合并、校验
   └─ store.mjs                 不可变文档 + latest 指针 + job
        │
        ▼
projects/<projectId>/coframe/understanding/<assetId>/<sourceHash>/
```

设计原则：

1. 模型供应商不进入业务分支；业务只依赖 `createExternalProvider()` 返回的接口。
2. 所有模型结论必须绑定本地镜头、关键帧和 `evidenceReferences`；服务端重写时间范围，不信任模型时间戳。
3. 默认关闭外发；关闭时连 Provider 都不构造。
4. 本地分析先落盘，外部失败不删除本地结果，不触碰 `edit-state.json`。
5. 语义结果与编辑状态物理隔离，不写 `CoFrameTimeline/v1`、`EditCommand/v1`。

## 3. 数据契约

版本：`CoFrameClipUnderstanding/v1`；分析版本：`coframe.understanding/1.0.0`。

核心字段：

```json
{
  "schemaVersion": "CoFrameClipUnderstanding/v1",
  "analysisVersion": "coframe.understanding/1.0.0",
  "projectId": "p1",
  "assetId": "clip-1",
  "sourceHash": "835a7d50...95",
  "status": "local_only",
  "semanticStatus": "not_run",
  "media": {
    "durationMs": 3000,
    "width": 320,
    "height": 180,
    "frameRate": 24,
    "hasAudio": true,
    "videoCodec": "h264",
    "audioCodec": "aac",
    "rotation": 0,
    "fileName": "source.mp4",
    "fileBytes": 114796
  },
  "sceneSegments": [
    {
      "shotId": "shot-0001",
      "startMs": 0,
      "endMs": 3000,
      "keyframe": {
        "id": "kf-shot-0001",
        "relativePath": "keyframes/shot-0001.jpg",
        "timeMs": 1500,
        "width": 320,
        "height": 180,
        "bytes": 9636,
        "sha256": "3057e43a...ca6a"
      },
      "description": null,
      "scene": { "setting": "unknown", "environment": null, "confidence": 0 },
      "objects": [],
      "actions": [],
      "camera": {
        "shotSize": "unknown",
        "angle": "unknown",
        "movement": "unknown",
        "stability": "unknown",
        "confidence": 0
      },
      "creative": {
        "suitableForOpening": null,
        "containsKeyEvent": null,
        "suitableForEmotion": null,
        "suitableForTransition": null,
        "wasteFlags": [],
        "notes": null,
        "confidence": 0
      },
      "quality": {
        "score": 99,
        "brightness": 0.479,
        "contrast": 0.894,
        "sharpness": 1,
        "colorfulness": 0.784,
        "clippedHighlights": 0,
        "clippedShadows": 0,
        "flags": []
      },
      "semanticSource": "not_run",
      "confidence": 0,
      "evidence": ["ev-shot-shot-0001", "ev-keyframe-shot-0001", "ev-quality-shot-0001"]
    }
  ],
  "detectedObjects": [],
  "actionDescriptions": [],
  "cameraMovement": [],
  "audioSummary": {
    "hasAudio": true,
    "codec": "aac",
    "sampleRate": 44100,
    "channels": 1,
    "meanDbfs": -21.1,
    "maxDbfs": -17.8,
    "silenceRatio": 0,
    "asr": { "status": "not_run", "reason": "local_asr_not_part_of_mvp_02_1" }
  },
  "evidenceReferences": [
    {
      "id": "ev-shot-shot-0001",
      "type": "local_shot",
      "assetId": "clip-1",
      "startMs": 0,
      "endMs": 3000,
      "shotId": "shot-0001",
      "keyframeId": null,
      "source": "ffmpeg scene-change detection (threshold 0.32)",
      "description": "locally detected shot shot-0001"
    }
  ],
  "confidence": 0,
  "overallSummary": null,
  "provider": {
    "id": null,
    "modelId": null,
    "external": false,
    "requestId": null,
    "latencyMs": null,
    "usage": null,
    "error": null
  },
  "externalTransfer": {
    "enabled": false,
    "authorized": false,
    "dataTypes": [],
    "keyframeIds": [],
    "purpose": null,
    "bytes": 0,
    "occurredAt": null
  },
  "createdAt": "2026-12-13T06:21:36.689Z",
  "updatedAt": "2026-12-13T06:21:36.689Z"
}
```

每个语义声明都必须有：

- `assetId`（文档级绑定）；
- `startMs` / `endMs`，且 `0 <= startMs < endMs <= media.durationMs`；
- `shotId`（`sceneSegments` 与动作）；
- `evidence`（必须指向该镜头真实拥有的证据）；
- `confidence`（0–1；无法判断为 0 或 `unknown`）。

校验规则：

- 时间必须是整数毫秒；超出 `[0, durationMs]` 即拒绝。
- 证据 ID 必须存在；关键帧路径必须是相对路径，禁止 `..`、绝对路径、反斜杠逃逸。
- Provider 输出不得引用不存在的镜头；其 `startMs/endMs` 必须在镜头范围内，合并时以本地镜头边界为准重写。
- 缺少必需字段、非法枚举、非法 JSON、非对象响应一律拒绝。
- `partial` 与 `complete` 必须区分；没有语义结果时不得标记 `complete`。

## 4. Provider 设计

文件：`workbench/src/understanding/provider.mjs`。

接口：

- `loadProviderConfig({ projectRoot, env })`：只读配置；配置文件中出现密钥字段即拒绝；非 loopback 必须 HTTPS；默认 `enabled=false`。
- `createExternalProvider(config)`：只有显式 `enabled=true` 且存在 `COFRAME_MODEL_API_KEY` 时才构造；否则抛 `PROVIDER_NOT_CONFIGURED`。
- 请求：OpenAI-compatible `POST <baseUrl>/chat/completions`，`image_url` 使用关键帧 data URL，最多 12 张；不发送视频文件、音频、路径、项目名或用户身份。
- 超时：`AbortSignal.timeout(timeoutMs)`；调用方取消与超时区分。
- 重试：只对 429、5xx 和网络瞬时错误重试一次；401/403/400 不重试。
- 错误分类：`auth`、`rate_limit`、`server`、`timeout`、`cancelled`、`invalid_response`、`network`、`configuration`。
- 统计：`requestId`、耗时、状态、尝试次数、发送的关键帧数、外发数据类型；不记录密钥与完整响应体。
- 响应：必须是 JSON 对象，严格匹配语义字段；`providerOutput` 只允许引用本地镜头 ID；随后 `mergeSemanticResult` 绑定证据与时间。

凭据：

- 只从 `COFRAME_MODEL_API_KEY` 读取；
- 不写入配置、不写日志、不进入测试报告或 ZIP；
- 本轮没有任何真实密钥，真实外部调用未发生。

## 5. 本地分析流程

1. 校验输入路径在项目素材根/允许目录内；计算 SHA-256；空/损坏文件返回类型化错误。
2. FFprobe 读取时长、分辨率、帧率、音轨；不支持/缺失流时明确报错。
3. FFmpeg 场景检测生成镜头；每个镜头取中点关键帧；计算帧质量；分析音频与静音。
4. 生成 `CoFrameClipUnderstanding/v1`（本地 `status=partial`、`confidence=0`、语义 `unknown/null`）。
5. 写不可变结果目录与 `latest.json`；写 `job.json` 状态与进度。
6. 若外部模型被显式授权：构造 Provider，发送关键帧与最小提示；合并、校验后覆盖语义字段并再次保存。
7. 任一步取消：抛 `CANCELLED`，job 记录 cancelled，不删除已有本地结果。
8. 任一步失败：job 记录 failed 与 `errorCode`，不修改项目编辑状态。

## 6. 持久化

路径：

```text
projects/<projectId>/coframe/understanding/<assetId>/
  <sourceHash>/analysis.json
  <sourceHash>/keyframes/*.jpg
  latest.json
  job.json
```

- 以 `sourceHash` 作为不可变版本目录；重新分析产生新目录。
- `latest.json` 只存当前指针；读取时校验 `sourceHash` 与源文件一致，不一致返回 `STALE_ANALYSIS`，不自动删除旧结果。
- 所有写入使用同目录临时文件 + fsync + rename；不写 `edit-state.json`。
- 重新打开项目通过 `latest.json` 读取；源文件变化后旧结果失效，可重新分析。

## 7. 工作台

入口：`coframe-understanding serve --workspace <ws> --port 4399`。

页面：`understanding.html`，左侧 iframe 复用 FreeCut（默认 `http://127.0.0.1:5173/`），右侧只读面板。

展示：

- 素材名、时长、分辨率、帧率、音轨；
- 分析状态、模型、是否外发、置信度；
- 镜头列表与起止时间；
- 每镜头关键帧；
- 场景/环境、人物与对象、动作、镜头景别/视角/运动/稳定性；
- 创作价值建议（模型给出时）与证据时间范围；
- 音频摘要与 ASR 状态。

限制：

- 无任何写接口；不修改时间线、不触发 `EditCommand`。
- 不替换 FreeCut 首页，不隐藏其原有编辑入口。
- 如果 FreeCut 未启动，显示明确的“编辑器未启动”回退提示，而不是伪造时间线。

## 8. 数据安全门禁

```text
EXTERNAL_MODEL_ENABLED = FALSE   # 默认
```

外发需要同时满足：

1. 环境变量 `COFRAME_EXTERNAL_MODEL_ENABLED=true`，且 Provider 配置文件显式启用；
2. 环境变量存在 CoFrame 专用 Key；
3. 运行时显式传入 `--external` 与 `--consent-purpose`（不接受默认值）；
4. `--consent-data` 只允许 `keyframes`、`prompt`；请求前再次拒绝原始 MP4/音频路径；
5. 仅发送关键帧与文本提示，不发送原始 MP4、音频或路径。

当前没有持久化的 `consent.json`：授权是“每次运行显式确认”，不是项目级长期授权。每次结果中的 `externalTransfer` 会记录素材 ID、目的、数据类型、关键帧 ID、字节数和发生时间；Provider 对象记录供应商/模型/请求 ID。若负责人要求长期项目授权，应在后续阶段增加带签名的 consent 文件，本轮不伪造该能力。

审计：`transfer-audit.jsonl` 记录 `requestId`、`assetId`、`sourceHash`、`provider`、`modelId`、`dataTypes`、`purpose`、`startedAt`、`outcome`；不记录 Key 与图像内容。

取消：`--cancel-file` 或 `AbortSignal` 可中止请求；失败/取消保留本地结果与项目完整性。

## 9. 测试设计

| 层 | 覆盖 |
| --- | --- |
| 契约 | 正常文档、未知语义、证据缺失、时间越界、字段缺失、部分结果 |
| 本地 | 真实 MP4、无音轨、竖屏、不同帧率、多切点、空/损坏、取消、哈希变化 |
| Provider | 默认关闭、配置含密钥拒绝、HTTPS、超时、取消、401、500 重试、重试耗尽、非法 JSON、缺字段 |
| 服务 | 本地不外发、授权后成功、缺授权 fail-closed、供应商失败保留本地、门禁关闭、损坏源 |
| 持久化 | 保存/重载、编辑状态不变、清单损坏、路径遍历 |
| 服务端/UI | 只读 API、关键帧、405、静态页面 |

真实模型测试：**BLOCKED**。没有负责人批准的供应商/模型/端点/授权素材，因此没有真实 API 响应证据；不得用 mock 结果替代。

## 10. 已知风险

1. 镜头阈值与质量分数是启发式，不能宣称广播级。
2. 单帧质量不代表整段，后续需多帧采样与黑场/冻结检测。
3. 本地无 ASR 正式接入，`asr.status=not_run`。
4. 没有长视频/4K/VFR 压测；大文件 CPU 时间可能很长。
5. FreeCut 只作为 iframe 首页展示，未实现时间线联动；这需要负责人决定是否允许改 FreeCut 注入点。
6. 本地 HTTP 仅 loopback，无鉴权；不得绑定公网。
7. 真实外发涉及供应商条款、数据跨境与素材授权，未批准前 D 阶段不得推进。

## 11. 阶段映射

| 阶段 | 状态 |
| --- | --- |
| A 盘点 | DONE |
| B 契约与 Provider | DONE |
| C 本地闭环 | DONE |
| D 真实模型 | BLOCKED（等待负责人决策） |
| E 持久化 | DONE |
| F 工作台 | DONE（只读展示，无时间线联动） |
| G 回归/验收 | 工程回归完成；真实模型与人工验收未完成 |
