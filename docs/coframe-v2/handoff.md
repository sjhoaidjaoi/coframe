# R00.1-R1 跨 Agent 交接

> 当前跨 Agent 总入口已迁移到 [docs/agent/HANDOFF.md](../agent/HANDOFF.md)。
> 本文保留为 R00.1-R1 阶段交接和产品证据索引，不替代全局动态状态。

更新日期：2026-12-09

## 先读

1. [R00.1-R1 报告](acceptance/R00.1-R1-report.md)
2. [R00.1-R1 测试结果](acceptance/R00.1-R1-test-results.md)
3. [渲染 Profile 与色彩分析](acceptance/R00.1-R1-render-analysis.md)
4. [第三方与模型合规](acceptance/R00.1-R1-compliance-report.md)
5. [负责人人工清单](acceptance/R00.1-R1-manual-checklist.md)
6. [R1 状态 JSON](acceptance/R00.1-R1-status.json)
7. [统一缺陷登记](../acceptance/phase-03-1-2-4-deferred-issues.json)

## 当前状态

```text
R00_1_STATUS=OWNER_REVIEW_REQUIRED
R00_1_R1_ENGINEERING_RESULT=PASS_WITH_RECORDED_NONBLOCKING_DIAGNOSTICS
R00_1_OWNER_MANUAL_ACCEPTANCE=PENDING
R00_2_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
```

R00.1-R1 自动化门禁已收口，但不得自动标记正式 PASS，也不得进入 R00.2/R01。负责人仍需完成原生文件夹选择、鼠标手感、播放流畅度、主观画面/音频/同步和播放器兼容性验收。

## 固定基线

| 项目 | 值 |
| --- | --- |
| FreeCut 上游 | `https://github.com/walterlow/freecut.git` |
| commit | `5ceeeb388eef5423640b7db157706274bf1b8165` |
| 许可证 | MIT |
| 源码 | `.tools/freecut-upstream` |
| 本轮 commit/push/reset/clean | 全部未执行 |

`.tools/freecut-upstream` 和旧 CoFrame 主工作树都有保留的未提交修改。后续 Agent 必须继续保护，不得用强制覆盖解决分叉。

## 当前服务与路径

```text
开发页: http://127.0.0.1:5173
CoFrame 生产预览: http://127.0.0.1:4174
原验收工作区: C:\Users\wangiii\Desktop\coframe\.tools\r00.1\workspace
R1 成片: C:\Users\wangiii\Desktop\coframe\.tools\r00.1-r1\artifacts
R1 UI 导出: C:\Users\wangiii\Desktop\coframe\.tools\r00.1-r1\ui-e2e\ui-workbench-export.mp4
R1 日志: C:\Users\wangiii\Desktop\coframe\.tools\r00.1-r1\logs
机器证据: C:\Users\wangiii\Desktop\coframe\docs\coframe-v2\evidence
```

重启：

```powershell
cd C:\Users\wangiii\Desktop\coframe\.tools\freecut-upstream
npm run dev:coframe
```

```powershell
cd C:\Users\wangiii\Desktop\coframe\.tools\freecut-upstream
npm run preview:coframe
```

## 已关闭

- `RENDER_PROFILE_MISMATCH`：full-range 8-bit 4:2:0 契约已建模，最终 profile 为 `shorts-h264-high-v2`；官方 Chrome lifecycle PASS。
- 中文 locale 项目名测试：显式 locale 与 Unicode/保存恢复覆盖；全量 5,107/5,107 PASS。
- WorkspaceGate 前 `/projects` premature load 控制台异常：已修复并有真实 Chrome 证据。
- lifecycle 最终渲染 16 秒轮询误判：扩展为最多 120 秒，仍严格等待终态并验证媒体与哈希。
- 当前团队新增 changed-health 问题：dead-code、complexity、duplication 新引入均为 0。
- CoFrame 模式受限模型运行时/缓存/构建隔离：生产产物 0 个受限权重、0 次外部模型请求。

## 自动验证摘要

| 检查 | 结果 |
| --- | --- |
| FreeCut unit | 700 files / 5,107 PASS |
| 官方 Chrome 总命令 | render/layout、19/19 edits、lifecycle、media export PASS |
| Headless Node | 114/114 PASS |
| lint | 0 error / 443 既有 warning；新增 key 0 |
| CoFrame build | PASS，10.60s |
| 架构/依赖边界 | 8/8 PASS |
| 旧 pytest / Ruff | 59 PASS / PASS |
| Alembic | `0011_phase070 (head)` |
| R1 成片 | 3/3 完整解码 PASS |
| UI 真实操作 + 导出 | PASS |

## 非阻断 OPEN 诊断

- `R001-FREECUT-VIDEOSAMPLE-GC-WARN-01`：真实 UI 会话出现 2 条 MediaBunny `VideoSample` GC 警告；当前画面和导出成功，但需后续长时间资源验证。
- `R001-FREECUT-FONT-FALLBACK-01`：一次校园导出报告 `FONTS_NOT_APPLIED`，随后相同导出未复现；保留原始诊断。

这两项不构成当前 R00.1-R1 工程阻断，但不得删除或静默。

## 重跑入口

```powershell
cd C:\Users\wangiii\Desktop\coframe\.tools\freecut-upstream
npm run test:run
npm run headless:test:node
$env:PATH = 'C:\Users\wangiii\Desktop\coframe\.tools\ffmpeg\9.1\bin;' + $env:PATH
npm run headless:test:chrome
npm run lint
npm run build:coframe
```

```powershell
cd C:\Users\wangiii\Desktop\coframe
node scripts\r00_1\ui_workbench_e2e.mjs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\r00_1\validate_exports.ps1 -Artifacts .tools/r00.1-r1/artifacts -Output docs/coframe-v2/evidence/r001-r1-export-validation.json
node scripts\r00_1\compare_media_frames.mjs
node scripts\r00_1\verify_model_isolation.mjs
```

Chrome/Node/fallow/Alembic 需要本机回环或依赖代理时，如被 Windows 沙箱阻断，应记录 `BLOCKED_BY_SANDBOX` 后在授权环境重跑，不能把环境拒绝写成产品失败。

## 严禁

- 不 commit、push、reset、clean、stash 或改写历史，除非负责人另行书面授权；
- 不进入 R00.2/R01；
- 不覆盖原 R00.1 成片或历史报告；
- 不删除失败日志或把 `NOT_RUN` 写成 PASS；
- 不恢复 MusicGen/CLAP/LFM/Supertonic/MOSS 到 CoFrame 正式模式；
- 不用 headless 成功代替负责人鼠标、视觉和听觉验收。

## 负责人下一步

按 [R00.1-R1 人工清单](acceptance/R00.1-R1-manual-checklist.md) 操作并回传：

- 原生工作区选择；
- 真实播放、scrub、分割、修剪、Undo/Redo、字幕、转场、音量、保存和导出；
- 三份 R1 成片与一份 UI 成片完整观看；
- 对照帧和常用播放器/NLE 兼容性。

负责人只能选择 R00.1 `PASS`、`PASS_WITH_APPROVED_SCOPE`、退回修复或 `BLOCKED`。

