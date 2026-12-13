# MVP-02.1 测试与验收证据

日期：2026-12-13
环境：Windows，Node.js（`node --version` 未在本文件硬编码），FFmpeg 9.1 本地工具链，Chrome（Playwright 使用系统 Chrome）。
分支：`feature/mvp-02.1-multimodal-understanding`

## 1. 自动化测试

### 1.1 单视频理解定向套件

命令：

```powershell
node --test --test-isolation=none --test-reporter=tap workbench/tests/understanding-*.test.mjs
```

结果：

```text
tests 33
pass 33
fail 0
cancelled 0
skipped 0
duration_ms 8633.6333
```

日志：`.tools/mvp-02.1/logs/understanding-tests.log`

覆盖：

- 契约：本地文档、unknown 语义、证据缺失、Provider 时间越界、字段缺失、部分结果、路径逃逸；
- 本地：真实 MP4、无音轨/竖屏/不同帧率、多镜头、空/损坏文件、取消、源哈希变化、缺失素材；
- Provider：默认关闭、配置文件含密钥拒绝、非 loopback HTTPS、仅关键帧+提示、401、500 重试、重试耗尽、超时/取消、非法 JSON/缺字段；
- 服务：本地不外发、授权后完整结果、缺授权 fail-closed、Provider 失败保留本地、门禁关闭、损坏源；
- 存储/服务端：保存/重载、编辑状态不变、清单损坏、路径遍历、只读 API/405。

### 1.2 完整工作台回归

命令（与 `workbench/package.json` 的测试集合一致）：

```powershell
node --test --test-isolation=none --test-reporter=tap workbench/tests/*.test.mjs
```

结果：

```text
tests 345
pass 345
fail 0
cancelled 0
skipped 0
duration_ms 315273.5309
exit 0
```

日志：`.tools/mvp-02.1/logs/full-suite-final.log`

说明：

- 345 = 原有 312 + 新增 33；原有 R00.2.5 测试未删除、未跳过、未降低断言。
- 完整套件包含真实 Chrome 浏览器回归，必须脱离 DSH 文件沙箱运行；本轮在 danger-full-access 下执行。该提权只用于浏览器子进程，不改代码。
- `workbench/package.json` 新增 `test:understanding` 脚本；完整测试仍走原有入口。

## 2. 本地闭环真实运行

命令：

```powershell
node workbench/bin/coframe-understanding.mjs analyze --workspace .tools/mvp-02.1/local-smoke --project p1 --asset clip-1 --force --json
```

结果（节选）：

```text
status=local_only
semanticStatus=not_run
sourceHash=835a7d50ced1da991d67ec269e2828700e6187d31bc5083435c8af53c700da95
media=320x180 24fps 3.000s audio=true
shots=1
confidence=0
provider=null/local
externalTransfer.enabled=false
semantic.reason=external_not_requested
```

日志：`.tools/mvp-02.1/logs/local-smoke.log`
结果：`.tools/mvp-02.1/local-smoke/projects/p1/coframe/understanding/clip-1/`

## 3. 外发门禁真实拒绝

在 `COFRAME_EXTERNAL_MODEL_ENABLED` 与 `COFRAME_MODEL_API_KEY` 均未设置时，显式请求外部分析：

```powershell
node workbench/bin/coframe-understanding.mjs analyze --workspace .tools/mvp-02.1/local-smoke --project p1 --asset clip-1 --force --external --consent-purpose "unauthorized local verification" --json
```

结果：

```text
exit=1
[EXTERNAL_MODEL_DISABLED] external model calls are disabled; set COFRAME_EXTERNAL_MODEL_ENABLED=true only after owner approval
Local analysis was saved; semantic step did not complete.
```

日志：`.tools/mvp-02.1/logs/external-denied.log`

断言：默认禁止外发成立；失败没有删除本地结果，没有修改源视频或 `edit-state.json`。

## 4. Provider 配置状态

命令：

```powershell
node workbench/bin/coframe-understanding.mjs provider-status --workspace .tools/mvp-02.1/local-smoke --json
```

结果：

```json
{
  "provider": "openai-compatible",
  "modelId": null,
  "external": false,
  "enabled": false,
  "maxKeyframes": 6,
  "timeoutMs": 90000,
  "retries": 1,
  "allowedDataTypes": ["keyframes", "prompt"],
  "credentialSource": "COFRAME_MODEL_API_KEY",
  "hasApiKey": false
}
```

日志：`.tools/mvp-02.1/logs/provider-status.log`

## 5. 工作台人工视觉检查

- 启动：`node workbench/bin/coframe-understanding.mjs serve --workspace .tools/mvp-02.1/local-smoke --project p1 --port 4399 --freecut-url http://127.0.0.1:5173/`
- FreeCut：`npm --prefix .tools/freecut-upstream run dev -- --host 127.0.0.1 --port 5173`
- 浏览器：系统 Chrome，窗口 1600x1000。
- 证据：`.tools/mvp-02.1/understanding-ui-with-freecut.png`（SHA-256 在交付 `SHA256SUMS` 中）。
- 可见：左侧 FreeCut 首页，右侧素材信息、摘要、镜头、关键帧、质量、音频、证据；回退提示已隐藏。
- 未验证：FreeCut 内部时间线自动定位到镜头。当前没有该能力，页面只展示素材时间与镜头区间，不修改时间线。

## 6. 真实模型测试

```text
REAL_MODEL_TEST = NOT_RUN / BLOCKED
```

原因：

- 没有负责人批准的模型供应商、模型 ID、端点；
- 没有 CoFrame 专用 API Key；
- 没有授权外发测试素材；
- 仓库内 `LFM2.5-VL-450M-ONNX` 仍是 `POLICY_REVIEW_REQUIRED`。

因此没有“真实模型返回”的证据，也没有用 mock 冒充。负责人决策见 `MVP-02.1-MODEL-PROVIDER-ASSESSMENT.md`。

## 7. 未运行/未覆盖

| 项目 | 状态 | 原因 |
| --- | --- | --- |
| 真实多模态 API 调用 | NOT_RUN | 未授权、无模型/Key |
| 4K/VFR/超长视频 | NOT_RUN | 本轮无授权素材；现有算法未压测 |
| ASR 正式接入 | NOT_RUN | whisper 实验链路未版本化，本轮明确标记缺口 |
| FreeCut 时间线联动 | NOT_RUN | 需要修改 FreeCut 注入点，未获授权 |
| 项目级签名 consent 文件 | NOT_RUN | 本轮采用逐次 CLI 确认，未实现持久化授权 |
| 人工完整验收 | PENDING_MANUAL | 等待负责人 |

## 8. 结论

- 工程自动化：`PASS`（345/345，0 fail/skip）。
- 本地单视频闭环：`PASS`（合成 MP4）。
- 默认外发门禁：`PASS`（真实拒绝，exit 1，本地结果保留）。
- 真实多模态理解：`BLOCKED`（等待负责人）。
- 阶段总状态：`IN_PROGRESS`，不得标记 MVP-02.1 完成或 PASS。
