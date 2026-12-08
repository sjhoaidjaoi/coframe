# 同幕 CoFrame Phase 03.3 工程验收报告

日期：2026-12-06  
历史工程结果：`OWNER_REVIEW_REQUIRED`  
入场修复后当前状态：`PASS_WITH_APPROVED_SCOPE`  
Phase 03.4：`APPROVED`

> 本文件保留 Phase 03.3 原始工程运行与 R4 归档记录。负责人发现的最终区间关键帧、覆盖、运动时间契约和边界传播问题及修复后的新结果见 [Phase 03.3 入场修复报告](phase-03-3-entry-repair-report.md)；本文件中的旧 8 张风险关键帧、56 个风险和 536 张公开结果为历史 R4 事实，不得覆盖或静默改写。

## 1. 范围与结论

本阶段按负责人条件授权，先完成 CoKey 入场定向修复，再实现自主 CoQuality 多维技术画质与疑似无效片段算法，并回接新版本关键帧。

工程结论为 `PASS_WITH_RECORDED_LIMITATIONS`：

- CoKey `v0.1.1` 修复有效候选预算分配和输入身份校验；
- CoQuality `v0.1` 实现清晰度、曝光、稳健光流稳定性、冻结/重复、疑似遮挡、黑屏/异常画面和过渡风险；
- 输出版本化 `QualityWindow`、`InvalidInterval` 和 `UncertaintyInterval`；
- 生成新版本 `coframe.cokey/v0.1.1` 关键帧，引用 `coframe.coquality/v0.1`，不覆盖 Phase 03.2 R3 或原 `v0.1`；
- 17 个独立授权公开来源、38,059 帧、2,936 个质量窗口全部实际运行；
- 540 个旧代理关键帧与新口径形成 536 个正式质量关键帧，536 个全部引用质量窗口，严重风险关键帧为 0。

本结论不代表自然视频人工质量准确率、主观审美、设备最低配置或 Worker/MySQL 产品集成已经完成。

## 2. 入口修复

### 2.1 CoKey 有效预算

`v0.1.1` 在预算分配前计算有效候选集合：

- `NO_VALID_CANDIDATE` 区间需求为 0，不占用全局预算；
- `_allocate` 只为有效需求分配；
- 预算 0 与预算耗尽的具名原因保持区分；
- 无有效候选、多个无效镜头、长无效+短有效和部分有效场景有定向回归。

### 2.2 输入身份

新增失败关闭检查：

- 重复 `interval_id`；
- 检测器版本或检测配置摘要不一致；
- 流中首 PTS、时基或源身份变化；
- 帧序号不连续、PTS 不回退、相对时间异常；
- 镜头 PTS/微秒端点不一致；
- EOF 显示帧数或末帧 duration 与可信索引矛盾；
- 候选所属素材/流/镜头身份不一致。

### 2.3 数学文档

原设计中的选择目标改为实际实现：内容覆盖增益、质量、首次时间项、多样性阈值后收益与总权重归一化；预算排序和冻结/失效条件已与新补丁源码一致。详见 [CoQuality 设计](../algorithms/phase-03/coquality-algorithm-design.md)。

## 3. CoQuality 算法

正式冻结身份：

```text
ALGORITHM=coframe.coquality/v0.1
SOURCE_SHA256=1a66797e397b6103412edb1057d5afbb1c8bb4e5dd6af32e4603e32f71a6acb8
CONFIG_SHA256=1651b69389d53dab5de846bc3c667450afd09eb9182e92dc47b92031b6cd0d68
```

核心特征包括：

- 256 长边多尺度 Laplacian/梯度清晰度，以纹理证据门控低纹理 `UNKNOWN`；
- 亮度分位、动态范围、暗/亮/裁剪比例与时间变化融合曝光证据；
- 128 长边、最多 300 点的前后向稀疏 LK 与 RANSAC 仿射全局运动；
- 全局平移/旋转/缩放二阶变化区分平滑运镜和高频抖动；
- 连续帧差、平坦区域、遮挡起始、镜头/渐变和时间滑窗；
- 分量可用性参与融合，缺失值不填虚假正常分；
- 进入/退出阈值、连续退出、最短持续时间、孤立抑制和相邻合并；
- 风险只发布 `SUSPECTED`，绝不自动删除。

## 4. 受控退化实验

证据：`controlled-final-r8/controlled-results.json`  
范围：人工生成退化，不等同自然视频标签或独立人工 Ground Truth。

| 场景 | 目标区间 F1 | 目标区间平均 IoU | 结果 |
| --- | ---: | ---: | --- |
| 模糊 | 1.000 | 0.925 | `BLUR_SUSPECTED` |
| 欠曝/近黑 | 1.000 | 0.925 | `BLACK_SCREEN` / `UNDER_EXPOSED` |
| 过曝 | 1.000 | 0.925 | `OVER_EXPOSED` |
| 人工抖动 | 1.000 | 0.925 | `MOTION_UNSTABLE` |
| 冻结 | 1.000 | 0.945 | `FREEZE_SUSPECTED` |
| 黑屏 | 1.000 | 0.925 | 多风险证据 |
| 模拟遮挡 | 1.000 | 0.925 | `OCCLUSION_SUSPECTED` |
| 单帧闪光 | 不适用 | 不适用 | 0 个无效区间 |
| 正常夜景 | 不适用 | 不适用 | 0 个无效区间 |
| 平滑摇镜 | 不适用 | 不适用 | 0 个无效区间 |
| 普通静态 | 不适用 | 不适用 | 0 个无效区间 |
| 低纹理正常 | 不适用 | 不适用 | 0 个无效区间且清晰度为 `UNKNOWN` |

指标单调性：

- 高斯模糊 `sigma=0,1,2,3.5,5,7` 的平均清晰度为 `1.000,0.994,0.605,0.351,0.253,0.107`，非递增；
- 暗化倍率 `0.02,0.05,0.10,0.25,0.50,1.00` 的平均曝光分为 `0.009,0.161,0.647,0.737,0.821,0.969`，向正常亮度非递减。

基线/消融：

- 固定逐窗口融合在模糊、过曝、冻结和抖动场景的目标 F1 为 0；CoQuality 为 1；
- 单一清晰度/曝光阈值只在各自单指标场景有效，不能替代多维与风险区间；
- 去除运动证据后抖动 F1 从 1 降为 0；
- 无滞回基线与正式算法在当前短控制片段上 F1 相同，未观察到额外增益；
- `NEUTRAL_0_5` 缺失分量填充只作为显式消融，不作为正式运行。

## 5. 真实视频工程测试

证据：`run-natural-final-r3/natural-results.json`

| 素材 | 帧 | 窗口 | 风险区间 | 旧关键帧 | 新关键帧 | 选择重叠 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `pub-commons-bangkok-night-market` | 3370 | 281 | 0 | 66 | 66 | 0.650 |
| `pub-commons-beach-volleyball` | 1082 | 136 | 0 | 2 | 2 | 0.333 |
| `pub-commons-fish-market` | 1712 | 123 | 0 | 21 | 21 | 0.556 |
| `pub-commons-golf-swing` | 414 | 28 | 0 | 2 | 2 | 1.000 |
| `pub-commons-hoian-market` | 9445 | 640 | 17 | 26 | 26 | 0.405 |
| `pub-commons-maasai-market` | 959 | 64 | 3 | 2 | 2 | 0.333 |
| `pub-commons-taipei-night-market` | 4635 | 418 | 4 | 151 | 151 | 0.687 |
| `pub-commons-tirana-traffic` | 321 | 25 | 0 | 2 | 2 | 1.000 |
| `pub-usarmy-apsan-campus` | 1799 | 127 | 4 | 20 | 20 | 0.739 |
| `pub-usnavy-umgc-commencement` | 1799 | 126 | 6 | 21 | 20 | 0.519 |
| `fireworks-original` | 1010 | 70 | 7 | 7 | 7 | 0.556 |
| `iisc` | 2567 | 172 | 1 | 2 | 2 | 1.000 |
| `chapel-official-derivative` | 1146 | 83 | 0 | 12 | 9 | 0.400 |
| `worsleys-official-derivative` | 559 | 43 | 0 | 2 | 2 | 1.000 |
| `italy-official-derivative` | 6760 | 567 | 14 | 200 | 200 | 0.667 |
| `boat-trip` | 213 | 15 | 0 | 2 | 2 | 1.000 |
| `india-waterfall` | 268 | 18 | 0 | 2 | 2 | 1.000 |

风险区间共 56 个：

| 类型 | 数量 |
| --- | ---: |
| `MOTION_UNSTABLE` | 28 |
| `BLACK_SCREEN` | 7 |
| `LOW_INFORMATION` | 6 |
| `OCCLUSION_SUSPECTED` | 6 |
| `UNDER_EXPOSED` | 5 |
| `OVER_EXPOSED` | 4 |

另有 446 个 `UncertaintyInterval`，来自低纹理、光流不足、上游边界歧义或静态/冻结歧义；`UNKNOWN` 综合质量窗口为 0。17 个素材的总体质量状态均为 `PARTIAL`，没有把局部不确定性提升为正常。

没有自然冻结区间。此前的静态图式长镜头曾产生冻结误报，修复后这些窗口保留为 `INTENTIONAL_DARK_OR_STATIC_UNVERIFIED` 不确定性。`chapel-official-derivative` 的无效区间从最初实验的 18.886 秒降为 0；高尔夫静止画面从 10.309 秒降为 0。

夜市、低纹理、平滑摇镜和普通静态控制样本没有产生大面积无效判断。Hoian 等素材的 28 个运动风险仍需独立人工复核；AI 辅助目视检查只用于工程排查，不是人工真值。

资源观察：

- 17 源质量解码与分析累计 178.277 秒，CoKey 单独解码与特征累计 155.358 秒；
- 当前进程工作集由 64,995,328 B 到 94,752,768 B；
- 受控集 13 场景耗时 14.232 秒，工作集 59,228,160 B → 74,579,968 B；
- 未保留全分辨率整段视频。

## 6. CoKey 正式质量接入

旧 `v0.1.1` 代理结果为 540 个关键帧，新正式质量结果为 536 个。全部 536 个新关键帧：

- 使用 `coframe.cokey/v0.1.1`；
- 引用一个有效的 CoQuality 窗口与配置摘要；
- 匹配冻结源 frame index、PTS、流、时基、源/相对微秒；
- 不带黑屏、模糊、运动、冻结、遮挡、过曝或欠曝严重风险；
- 仍保留 CoShot 不确定性。

关键帧数量不是质量证明：选择重叠低说明正式技术质量会改变代表帧，但不能说明新帧具有更高审美或人工代表性。

## 7. 独立验证与测试

命令与结果：

```text
.\.venv\Scripts\python.exe -B -m pytest ... 49 passed
.\.venv\Scripts\python.exe -B -m ruff check ... All checks passed
.\.venv\Scripts\python.exe -B -m ruff format --check ... 22 files already formatted
.\.venv\Scripts\python.exe -B -m mypy contracts/src/coframe_contracts algorithms/src/cokey algorithms/src/coquality evaluation/src/coframe_evaluation/cokey evaluation/src/coframe_evaluation/coquality
Success: no issues found in 22 source files
.\.venv\Scripts\python.exe -B scripts/verify_phase033_coquality.py ...
status=PASS
```

独立验证确认：

- 2,936 个窗口逐镜头连续、半开、无缝隙覆盖全部 38,059 帧；
- 56 个风险区间均有同镜头支撑窗口；
- 536 个关键帧全部匹配冻结源索引并回指质量窗口；
- Phase 03.2 R3 归档 SHA-256 未改变；
- blind test 未访问，外部模型未调用。

原始 JUnit：`phase033.junit.xml`；脱敏公共 JUnit：`phase033-public.junit.xml`。

## 8. 失败迭代与修复记录

所有失败/中间运行保留在 `.tools/phase-03-3-coquality/`：

- `controlled-r1` 至 `controlled-final-r7` 记录冻结规则、风险阈值、单帧分支和受控时长迭代；
- `run-natural` 至 `run-natural-final-r2` 保留真实运行中间结果；
- 初始冻结规则把静态图式长镜头和正常观众镜头误判为冻结，增加了重复比例、最短 1.8 秒、前后运动上下文和镜头覆盖率约束；
- 单帧输入曾因冻结分量同时带 `UNKNOWN` 与归一化值而失败，修复为归一化值 `null`；
- 最终结果只采用 `controlled-final-r8` 与 `run-natural-final-r3` 的冻结源码。

## 9. 未验证与风险

- 无独立人工自然视频质量、遮挡、冻结、运动或曝光标签；自然准确率 `NOT_CLAIMED`；
- Hoian、Maasai 等运动风险需要人工复核，不能据此自动删除；
- 静态画面与冻结在缺少时码/相机状态时存在本质歧义，正式输出偏保守；
- 物理低端 CPU/内存、长时浸泡和 Windows 最低提交预算未在本阶段认证；
- CoQuality 尚未进入 Worker、MySQL 特征库、撤回传播或 Android 产品页面；
- FFmpeg 完整依赖与发行许可审计继续保持 `OPEN/BLOCKED`。

统一登记表仍需追加自然人工质量、自然运动复核、冻结歧义、设备和 Worker 缺口，不得把延期项写成 `CLOSED`。

## 10. 交付与门禁

```text
PHASE_03_2_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_3_AUTHORIZATION=APPROVED
PHASE_03_3_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_4_AUTHORIZATION=NOT_GRANTED
```

公共 ZIP 排除原始媒体和联系表；本地审查 ZIP 只包含工程联系表，不含原始视频。最终 SHA-256 见 [状态 JSON](phase-03-3-status.json)与 [下一阶段门禁](phase-03-4-next-stage-gate.md)。
