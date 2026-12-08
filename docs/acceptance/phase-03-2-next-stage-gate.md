# CoFrame Phase 03.2 -> Phase 03.3 门禁

日期：2026-12-06

> 历史门禁说明：负责人随后完成条件授权并通过入场修复。当前事实以 [Phase 03.3 状态](phase-03-3-status.json)和 [Phase 03.4 门禁](phase-03-4-next-stage-gate.md)为准；本文件保留 Phase 03.2 当时的门禁记录。

```text
PHASE_03_2_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_3_AUTHORIZATION=NOT_GRANTED
COKEY_ENGINEERING_GATES=PASS_WITH_RECORDED_LIMITATIONS
HUMAN_KEYFRAME_CONTENT_EVALUATION=DEFERRED_NOT_CLOSED
```

## 已满足的工程条件

- CoKey `v0.1` 自主实现并冻结源码与配置身份；
- 17 个独立公开来源、38,059 个显示帧实际运行；
- 4,965 个候选有界，单镜头峰值不超过 120；
- 537 个关键帧全部匹配源 frame index、PTS、流、时基和 duration；
- 448/451 个普通 shot 覆盖，剩余 3 个近黑区间显式 `NO_VALID_CANDIDATE`；
- 2 个 transition 和全部 10 个短区间保留标记并生成或覆盖；
- 硬预算、rank、区间和确定性检查通过；
- 中点、均匀、聚类和质量排序基线以及质量/多样性/固定预算消融已执行；
- 特定真实解码取消后无 FFmpeg 残留；
- 统一登记表已更新，延期没有标为 CLOSED。

## 未满足或延期

- 独立人工内容单元覆盖、冗余和技术质量：Phase 13；
- 相对最强聚类基线的 5 个百分点候选目标：未达到，Phase 13；
- 正式 QualityWindow/InvalidInterval：Phase 03.3；
- CoKey Worker/MySQL：Phase 03.6；
- 物理低端设备和长时稳定性：Phase 12。

当前统一登记表共 46 项，其中
`DEFERRED_NOT_CLOSED=23`，
`OPEN=1`。

## Phase 03.3 允许启动前的负责人条件

- 批准 Phase 03.2 的工程结果和已知限制；
- 单独授权 Phase 03.3；
- 接受当前关键帧为 `PROVISIONAL`，正式质量必须发布新版本；
- 不把 CoKey 自身覆盖指标或 AI 辅助目视检查写成人工准确率。

负责人批准前不得启动 Phase 03.3。
