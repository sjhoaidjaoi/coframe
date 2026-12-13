# MVP-02.1-R1 外发安全审计

日期：2026-12-13（Asia/Shanghai）
分支：`fix/mvp-02.1-provider-safety-r1`
审计对象：`workbench/src/understanding/{provider,service,store,cli,contracts,errors}.mjs`
结论：**未执行任何真实外部模型请求**；`REAL_MODEL_TEST=NOT_RUN`；默认外发关闭。

## 1. 审计边界

- 本文只审计“本地关键帧 + Prompt 发往 OpenAI-compatible 多模态端点”的单视频路径。
- 不包含 Phase 03.6 后端模型、音频外发、ASR 外发、用户视频原片外发。
- 所有验证使用 Mock Fetch 或本地测试服务；测试环境未设置 `COFRAME_MODEL_API_KEY`，未读取真实 Key。

## 2. 授权门槛

| 门槛 | 实现 | 失败结果 |
| --- | --- | --- |
| 全局开关 | `COFRAME_EXTERNAL_MODEL_ENABLED=true` 才可加载 Provider | `EXTERNAL_MODEL_DISABLED` |
| API Key | 只从 `COFRAME_MODEL_API_KEY` 读取，不写配置/日志 | `EXTERNAL_MODEL_NOT_CONFIGURED` |
| 逐次 consent | `authorized=true`、`purpose`、`dataTypes` 齐全 | `EXTERNAL_CONSENT_REQUIRED` |
| 字段最小集 | 必须同时含 `keyframes` 与 `prompt` | `EXTERNAL_CONSENT_REQUIRED` |
| 配置允许范围 | `allowedDataTypes` 必须覆盖两者 | `EXTERNAL_CONSENT_REQUIRED` |
| 实际请求一致 | Provider 构造请求后再次比较字段集合 | `EXTERNAL_CONSENT_REQUIRED` |

规范化后的 consent 只保留 `authorized/purpose/dataTypes/confirmedBy/confirmedAt`；
`dataTypes` 固定为 `['keyframes','prompt']`，不接受“授权 prompt、实发 keyframes”或反向扩大。

## 3. 实际请求字段

Provider 只构造一个 OpenAI-compatible `POST {baseUrl}/chat/completions`：

```json
{
  "model": "<configured>",
  "temperature": 0,
  "max_tokens": 4096,
  "response_format": { "type": "json_object" },
  "messages": [{
    "role": "user",
    "content": [
      { "type": "text", "text": "<prompt with only sent shots>" },
      { "type": "image_url", "image_url": { "url": "data:image/jpeg;base64,...", "detail": "low" } }
    ]
  }]
}
```

- 不发送源视频、音频、文件名、绝对路径、项目路径、用户身份或位置。
- `buildPrompt()` 只列实际发送的 `shotId/startMs/endMs/localQuality`；不列未发送镜头。
- 图像只来自 `resolveVerifiedKeyframe()` 验证过的 JPEG；发送前再次校验大小、哈希、JPEG 魔数。
- 端点限制：HTTPS（loopback 可 HTTP）、无凭据、无 query/fragment、`redirect:'error'`。

## 4. 外发状态机

```text
NOT_STARTED
  └─ 配置/授权通过 -> PREPARED
       ├─ 关键帧读取/校验失败 -> FAILED_BEFORE_DISPATCH
       └─ fetch 已调用 -> REQUEST_DISPATCHED
            ├─ 响应成功并验证 -> RESPONSE_RECEIVED
            ├─ 超时/取消/网络错误 -> OUTCOME_UNKNOWN
            └─ HTTP 错误/非法响应 -> OUTCOME_UNKNOWN（已派发）
```

| 状态 | 含义 | `occurredAt` | 证据 |
| --- | --- | --- | --- |
| `NOT_STARTED` | 未进入外发准备（含授权失败） | `null` | E02 |
| `PREPARED` | 配置/授权通过，尚未调用 fetch | `null` | 中间态 |
| `REQUEST_DISPATCHED` | `fetchImpl()` 已调用，响应未定 | 允许记录 | 派发回调 |
| `RESPONSE_RECEIVED` | 响应成功且通过契约验证 | 记录 | E04 |
| `FAILED_BEFORE_DISPATCH` | 读取/校验失败，fetch 未调用 | `null` | E01 |
| `OUTCOME_UNKNOWN` | 已派发但无确定结果（超时/取消/网络） | 记录 | E03/E05 |

实现要点：

- `service.mjs:130` 初始 `state='NOT_STARTED'`；授权通过后 `PREPARED`；`onDispatch` 才 `REQUEST_DISPATCHED`。
- `provider.mjs:433` 在 `fetchImpl()` 调用之后才触发 `onDispatch`；同步抛错不会误报已派发。
- `service.mjs:192-196` 只有成功分支设置 `RESPONSE_RECEIVED`；异常分支按 `dispatched` 映射
  `OUTCOME_UNKNOWN`/`FAILED_BEFORE_DISPATCH`/`NOT_STARTED`。
- `semanticFailure()` 在未派发时 `occurredAt=null`；不删除既有审计。
- 401/403 不重试；取消不重试；超时不重试；429/5xx 才按预算重试，且重试仍受同一 consent 约束。

## 5. 关键帧外发前的双重校验

1. 缓存层：`loadLatestUnderstanding()` 重新 `validateUnderstanding()`。
2. 路径层：`resolveKeyframeFile()` 词法包含 + `realpath` 包含 + 非符号链接/Junction + 普通文件。
3. 读取层：`readVerifiedKeyframe()` 实际大小、文档大小、实际 SHA-256、读取后长度。
4. 发送层：`imageData()` 再查 `Buffer`、`maxImageBytes`、`expectedBytes`、SHA-256、JPEG 魔数。

任一层失败都在 `fetch` 之前终止；A01–A07 证明外部 JPEG 不会被读取或发送，Mock Fetch 次数为 0。

## 6. 日志与错误脱敏

- Key 不写入配置、文档、错误对象或日志；`redact()` 对错误消息中的 Key 做替换，并截断 800 字符。
- 错误对象只保留错误码、HTTP 状态、请求 ID 和必要上下文；不记录完整请求体。
- CLI 只显示 provider 状态与 `hasApiKey` 布尔值，不显示 Key。
- B07 验证 Key 不出现在 Provider 错误文本中。

## 7. 证据与限制

- 定向：B01–B09（9 项）、E01–E05（5 项）全部 PASS；A07 验证 Fetch 0 次。
- 全量：382/382 PASS，0 skip，exit 0；日志
  `docs/coframe-v2/evidence/MVP-02.1-R1/logs/full-suite-npm-test-20261213-170705.log`。
- 未执行真实外部请求；未设置真实 Key；未使用真实视频/音频/用户关键帧。
- 保留：consent 为逐次 CLI 确认，未做持久化签名文件；`OUTCOME_UNKNOWN` 不能证明供应商未收到请求，
  只能证明本地没有获得确定响应；父目录并发替换仍有理论 TOCTOU 窗口（P3）。
