# 同幕 CoFrame Phase 03.3 必要入场修复报告

日期：2026-12-06  
补丁版本：`coframe.coquality/v0.1.1`  
状态：`PASS_WITH_APPROVED_SCOPE`

## 1. 结论

负责人条件授权列出的五项必要入场修复均已实现并实际回归。旧 CoQuality `v0.1`、CoKey 入场修复件、Phase 03.2 R3 和 Phase 03.3 R4 归档保持原字节不变；修复形成新源码摘要、配置和运行产物。

```text
PHASE_03_3_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_4_AUTHORIZATION=APPROVED
```

结论不改变自然视频质量准确率的状态：独立人工 Ground Truth 仍为 Phase 13 延期项，AI 辅助画面检查不被声明为人工真值。

## 2. 最终区间与关键帧

修复前正式关键帧只读取覆盖时间窗的 `risk_flags`，没有连接最终合并后的 `InvalidInterval`。旧 R3 结果中实际有 8 张关键帧落入最终风险区间：

- `fireworks-original` frame 977：`BLACK_SCREEN`；
- `pub-commons-hoian-market` frames 42、63、221、380、705、852：`MOTION_UNSTABLE`；
- `pub-commons-taipei-night-market` frame 822：`MOTION_UNSTABLE`。

`coframe.coquality/v0.1.1` 在 `FormalQualityReference` 中新增：

- `final_risk_reasons`；
- `invalid_interval_ids`；
- `risk_scope=FINAL_INTERVAL|NONE`；
- `selection_status=RELIABLE_AVAILABLE|RETAINED_WITH_RISK|EVIDENCE_INSUFFICIENT`；
- `selection_quality_score`；
- 局部质量不确定区间身份。

当前硬排除集合仅为可靠黑屏 `BLACK_SCREEN`。运动、模糊、曝光、冻结和遮挡等尚未获得独立人工确认，采用固定 `0.72` 选择权重降权并保留；不自动删除原素材或困难镜头。

修复后 17 源正式结果：

| 口径 | 关键帧数 |
| --- | ---: |
| 单窗口 `risk_flags` | 92 |
| 最终区间风险 | 67 |
| 严重/硬黑屏最终风险 | 0 |
| 可靠可用 | 473 |
| 带风险保留 | 67 |

两种口径不是重复计数：单窗口风险可能被最短时长/滞回机制抑制，未进入最终区间；最终区间也会包含单窗口未越过入口阈值、但被已开启风险区间连续支撑的窗口。

## 3. 覆盖和未覆盖原因

修复后普通镜头 451 个、过渡区间 2 个，总区间 453 个。

| 结果 | 覆盖 | 未覆盖 | 普通镜头 | 过渡区间 |
| --- | ---: | ---: | ---: | ---: |
| provisional `v0.1.1` | 450 | 3 | 448/451 | 2/2 |
| formal quality `v0.1.1` | 449 | 4 | 447/451 | 2/2 |

4 个未覆盖区间全部明确记录为 `NO_VALID_CANDIDATE`，没有 `GLOBAL_BUDGET_EXHAUSTED` 或静默丢弃。540 个 provisional 与 540 个正式关键帧中，453 帧身份不变，87 帧被替换或移除，87 帧新增；重叠不构成审美或人工代表质量证明。

逐源覆盖矩阵、普通/过渡数量、未覆盖原因和选择状态见：

- `.tools/phase-03-3-coquality/run-natural-entryrepair-r1/coverage-change.json`；
- `.tools/phase-03-3-coquality/run-natural-entryrepair-r1/natural-results.json`。

## 4. Hoian 169.67 秒定向核查

从 CC0 来源 `pub-commons-hoian-market` 抽取代表时间点，生成联系表：

- [140–160 秒接触表](evidence/phase-03-3-entry-repair/hoian-140-160-contact.jpg)；
- [155–170 秒接触表](evidence/phase-03-3-entry-repair/hoian-155-170-contact.jpg)；
- [166–286 秒稀疏接触表](evidence/phase-03-3-entry-repair/hoian-166-286-contact.jpg)。

画面在约 144 秒后转为全黑，169.67 秒确为黑屏，黑屏持续到素材尾部。CoQuality 的最终 `BLACK_SCREEN` 区间约 `[145.166 s, 314.833 s)` 与画面证据一致，不是 169.67 秒单点误报。

该素材另有约 136.666 秒至 314.833 秒的上游边界不确定性。修复后 `UPSTREAM_UNCERTAIN_NEAR_BOUNDARY` 与 `BOUNDARY_GUARD_APPLIED` 只出现在镜头首尾局部窗口，不再复制到整段长镜头内部。Hoian 的黑屏本身保留为真实技术风险。

上述检查为 `AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH`。

## 5. 运动时间契约

`_motion_jitter` 已修正为：

1. 三帧必须连续且三帧光流均有效；失败帧之后的成功帧不能跨越失败帧配对；
2. 每帧平移只按它真实对应的前一帧间隔计算速度；
3. 两个相邻边速度差除以两个真实间隔均值；
4. 旋转按对应角速度差进入 0.20 低权重项；
5. 缩放保持诊断字段，未被文档误称为当前抖动主项；
6. 控制恒速 VFR 的抖动为零，有效—失败—有效链返回无证据而不是桥接。

新增反例回归：

- `test_motion_jitter_uses_each_actual_vfr_interval`；
- `test_motion_jitter_does_not_bridge_optical_flow_failures`。

真实运行因此新增 99 个 `MOTION_UNSTABLE` 疑似区间，比旧实现的 28 个多。该差异说明旧公式漏掉真实二阶变化，不能据此声称新结果自然准确；所有运动区间仍需 Phase 13 独立人工复核，且只用于降权标记。

## 6. 冻结身份与归档保护

```text
COQUALITY=coframe.coquality/v0.1.1
COQUALITY_SOURCE_SHA256=1f694adda89c663ee0058a417fbe30687639a4193c08e04730e4772f6ad45445
COQUALITY_CONFIG_SHA256=1651b69389d53dab5de846bc3c667450afd09eb9182e92dc47b92031b6cd0d68
COKEY_SOURCE_SHA256=9239ef64d95cee9b1f6d906dbe1b6baf03af0aa7dca0102ab5e1ec6ce9f55035
```

配置：

- `evaluation/configs/coquality/frozen-v0.1.1.json`；
- `evaluation/configs/cokey/frozen-v0.1.1-quality-link.json`。

Phase 03.3 R4 公共归档 SHA-256 仍为 `7e7861f511d55181ffe201f364b6dc56cbb7e742aac39979d6b87c0846da718e`；Phase 03.2 R3 仍为 `60d72233722e374c94ce906c894f4a555368784507a7d3df50ce72f2b4cd8240`。

## 7. 测试和验证

受影响定向测试：42 passed，0 skipped。包括 CoQuality、CoKey 与真实解码取消回归。

独立验证：

```text
status=PASS
assets=17
frames=38059
windows=2936
invalid_intervals=127
formal_keyframes=540
phase03_2_r3_archive_unchanged=true
```

验证文件：`.tools/phase-03-3-coquality/verification-entryrepair-r1.json`。

未验证：自然运动、遮挡、模糊和曝光的人工准确率；物理低端设备；Worker/MySQL/Android 集成；FFmpeg 完整发行许可审计仍为 `OPEN/BLOCKED`。
