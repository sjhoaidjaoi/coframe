# CoFrame 已知问题与技术债务

更新日期：2026-12-09

## 1. 唯一机器登记

正式缺陷登记：

[`docs/acceptance/phase-03-1-2-4-deferred-issues.json`](../acceptance/phase-03-1-2-4-deferred-issues.json)

当前汇总（以 JSON 的 `issues` 数组为唯一事实，本表由脚本重算）：

```text
issues=142
P0=0
P1=71
P2=61
P3=10
CLOSED=87
OPEN=19
COVERED_BY_OTHER_EVIDENCE=1
NOT_RUN=6
DEFERRED_NOT_CLOSED=25
OPEN_PLANNED=3
RESOLVED_SCOPE_DETAIL=1
```

历史漂移说明：2026-12-09 复核发现 JSON 的 `issue_count` 字段曾为 132，而 `issues` 数组实际为 141、`severity_summary`/`status_summary` 合计也为 141。已修正为"数组长度即 `issue_count`"，并由脚本保证三者一致。任何文档提缺陷数量时以 JSON 为准。

本文件只提供导航和当前重点，不能替代 JSON 中的复现、证据、负责人授权和状态。

## 2. R00.1-R1 非阻断 OPEN

### R001-FREECUT-VIDEOSAMPLE-GC-WARN-01

- 严重程度：P2
- 现象：真实 Chrome UI 流程记录 2 条 MediaBunny `VideoSample` GC 警告。
- 当前影响：本次导入、编辑和导出成功；长时资源是否泄漏未证明。
- 下一步：长时播放/scrub/导出资源计数和样本生命周期定位。
- 当前状态：OPEN，不阻断本轮工程自动化，但必须保留。

### R001-FREECUT-FONT-FALLBACK-01

- 严重程度：P2
- 现象：一次校园导出报告 `FONTS_NOT_APPLIED`，随后相同导出未复现。
- 当前影响：存在字体就绪时序或回退风险。
- 下一步：固定字体 readiness、连续重复导出并记录首次帧之前的状态。
- 当前状态：OPEN。

### R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01

- 严重程度：P2
- 现象：导出时 `[ExportRenderWorker] Export worker failed ... WORKER_REQUIRES_MAIN_THREAD:audio-context`，随后导出由主线程完成。R00.1-R1 报告曾把它误分类为第二条 VideoSample GC 警告，本次已更正。
- 当前影响：成片完整可解码，非正确性缺陷；但含音频的工程无法真正走 worker 导出，主线程承担渲染成本。
- 下一步：显式化 fallback 原因码并写入导出元数据（最低要求），或在 worker 内实现不依赖 `AudioContext` 的混音（后续性能工作）。
- 当前状态：OPEN，计划阶段 R00.2。

## 3. 人工验收问题

### R00.2 授权范围人工验收

- 状态：PENDING_ACCEPTANCE
- 内容：命令工程在真实编辑器的可见性、继续手剪、撤销重做、保存刷新、两份成片主观质量、与剪映对照。
- 清单：`docs/coframe-v2/acceptance/R00.2-manual-checklist.md`
- 禁止：Agent 代填结论。

### R001-MANUAL-UI-CLOSURE-01

- 状态：NOT_RUN
- 内容：负责人原生工作区、鼠标手感、长时流畅度、主观视听、同步和播放器兼容性。
- 阻塞：必须有真实人工操作，不能用自动化替代。

### Phase 07.1 视觉质量

- 状态：PENDING_REVIEW
- 内容：负责人曾判断 Phase 07 像短片段拼贴；Phase 07.1 已生成新版，等待实际观看。
- 禁止：Agent 自行确认视觉通过。

## 4. 架构与治理冲突

- R00.2 授权范围与旧 Phase 08 的映射：`UNVERIFIED`（R00.1 已收口，映射问题未解决）。
- Phase 03 总体状态文件存在 OWNER_REVIEW_REQUIRED 与后续 PASS_WITH_APPROVED_SCOPE 的日期冲突，待负责人统一说明。

## 5. 长期高风险债务

- Project/成员正式权限和撤回体系尚未在 Phase 08 实现。
- FFmpeg GPLv3 正式分发、H.264/AAC 专利和 source offer 未批准。
- MusicGen CC BY-NC、CLAP/LFM/Supertonic/MOSS 许可证仍需正式发布决策；当前 CoFrame 模式已隔离。
- FreeCut 与旧 CoFrame 的权限桥和渲染一致性未实现（canonical timeline 与 EditCommand 已在 R00.2 建立，但旧 CoFrame 算法包尚未接入）。
- 自然独立多手机同事件数据、人工 Ground Truth 和真实用户研究不足。
- Android Media3 真机成片播放、多人协作和生产级渲染未完成。

## 6. 处理规则

- 侧车（`edit-state.json`/`oplog.jsonl`）与 `project.json` 双写窗口未实现 reconcile，进程中断可能造成两者不一致。
- 不得因问题暂时不影响当前任务而删除。
- 不得自行降低严重程度。
- 修复后必须有真实回归证据才能 CLOSED。
- 同一问题只更新唯一 JSON，不在本文件建立平行状态。

