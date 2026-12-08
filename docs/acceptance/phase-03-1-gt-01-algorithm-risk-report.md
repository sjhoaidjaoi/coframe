# CoFrame Phase 03.1-GT-01 困难场景与算法门禁报告

本轮使用冻结 CoShot `coframe.coshot/v0.2.3` 和既有授权独立验证控制件重放，未读取 `blind_test`、未修改算法或阈值。原始结果保存在 `.tools/phase-03-1-gt-01/algorithm-risk-replay/results.json`；按冻结硬切/渐变匹配协议重新评分的同决策结果保存在 `.tools/phase-03-1-gt-01/algorithm-risk-replay-corrected-r3/results.json`。

## 重放范围

| 项目 | 值 |
| --- | --- |
| 数据 | `.tools/phase-03-1-2-4/independent-controls-r3` validation |
| 素材 | 14 |
| 算法 | `coframe.coshot/v0.2.3` |
| base config SHA-256 | `335a2c6bc2266b9af33d6583e8a0a2a66281ba91c2bfff40c030fcdaf923c68d` |
| fusion config SHA-256 | `6c497fe3fb1a6cfe67044a7dfbd6ad622d0f9447707c52a292e26e3d3aeede69` |
| 硬切，100 ms 精确一对一 | TP 5、FP 0、FN 1、P 1.000、R 0.833、F1 0.909 |
| 渐变区间，IoU 0.5 精确一对一 | TP 4、FP 0、FN 1、P 1.000、R 0.800、F1 0.889；类型准确率 1.000 |
| 编辑汇总（硬切+渐变，非冻结总门槛） | TP 9、FP 0、FN 2、P 1.000、R 0.818、F1 0.900 |
| uncertain rate（primary decisions） | 0.278 |

这些是控制件结果，不是自然视频独立人工指标。

## 评测协议修正

回查发现旧算法风险汇总路径把渐变也作为“起点点事件”按 55 ms 匹配，且早期标注比较采用贪心配对；两者都不符合冻结协议。已修复为：

- 硬切 ±100 ms 一对一，先最大化匹配数，再最小化总绝对误差；
- 渐变 IoU ≥ 0.5 一对一，先最大化匹配数，再最大化总 IoU；
- 稳定 ID 作为最终确定性规则。

修正前后 14 个 `decisions.jsonl` 的 SHA-256 清单均为
`7dd9ff821df12bf7a5c706571074e073ea76e88d592828b58d5857d17a3543ad`，算法输出未改变。
旧汇总中的 `TP 10/FP 3/FN 2/F1 0.800` 和
`TP 11/FP 7/FN 1/F1 0.733` 只保留为历史记录，不得再作为冻结硬切或渐变区间指标。
对应缺陷为 `EVAL-MATCHING-01`，已有反例回归和原始结果证据。

## ALG-DISSOLVE-MOTION-01

**实际样例**：`syn03124-validation-dissolve-motion`，112 个显示帧、3.733 秒。

**实际结果**：

- 参考：`DISSOLVE [48,56)` 的受控运动叠化。
- 输出：1 条 `UNCERTAIN`，理由 `INSUFFICIENT_EXPLANATION`。
- `DISSOLVE recall=0`、`F1=0`，该例发生 1 个 FN。
- 候选锚点位于 frame 51 / PTS 26112；没有生成有效 `TransitionDetection`。

**失败原因**：现有候选能发现持续变化，但运动/竞争解释没有形成可验证的 DISSOLVE 区间。该结果不能证明“所有运动叠化都失败”，也不能解释为自然视频错误率。

**影响**：如果把叠化误作同一镜头，后续代表帧可能跨越两个镜头，StoryOpt 会获得错误的连续镜头长度和冗余关系，DeltaEdit 也可能无法围绕真实转场设置边界。

**是否属于原门禁要求**：属于困难渐变案例核查和负责人抽查范围。全局受控渐变 F1 `0.889` 高于冻结 `0.6` 门槛，但单个运动叠化仍漏检；自然视频完整指标仍为 `NOT_APPLICABLE`。

**可行修复方案**：

- 在现有候选上单独记录运动模型可靠性，不把 motion failure 当成“无切”；
- 评估局部运动配准后的稳定帧状态与多尺度渐变模板；
- 以受控运动叠化为开发回归，另建未参与调参的独立验证件；
- 不降低 `UNCERTAIN` 或提升单一阈值来追求该例通过。

## ALG-LOW-CONTRAST-01

**实际样例**：`syn03124-validation-hard-low-contrast`，112 个显示帧。

**实际结果**：

- 参考：frame 48 的硬切。
- 输出：`UNCERTAIN`，`STATE_NOT_SEPARATED`。
- `neighbor_score=2.813891`，刚高于 `peak_threshold=2.8`。
- `state_separation=2.803042`，低于 `state_threshold=3.0`。
- `hard_cut_margin=-0.065653`。

**失败原因**：局部峰值刚过候选线，但左右状态分离不足，系统按冻结不确定性策略拒绝确认。

**影响**：可能把低对比度硬切保留在同一镜头中，关键帧数量不足或跨切点选取；误合并也会影响后续事件图片段边界。

**是否属于原门禁要求**：属于硬切困难案例。受控硬切总 F1 `0.909` 高于冻结 `0.8` 门槛，但本例仍是漏检，且自然视频盲测未完成。

**可行修复方案**：在开发集中评估结构、颜色和视觉边界组合证据；保持状态分离门禁不降低；新建独立低对比验证集，禁止针对 blind_test 调参。

## ALG-WIPE-EDGE-01

**实际样例**：`syn03124-validation-wipe`，112 个显示帧。

**实际结果**：

- 参考：`WIPE [48,56)`。
- 分类正确，区间 IoU `0.875`。
- start error `0 ms`，end error `-33.333 ms`。
- WIPE Precision/Recall/F1 均为 `1.0`；端点误差单独保留。

**失败原因**：当前擦除终点会落在最后一个参与过渡的显示帧，而协议要求到过渡结束后的首个稳定帧。对 30 FPS 素材，一个显示帧对应 33.333 ms。

**影响**：单帧端点提前通常不影响镜头覆盖，但精细剪辑和后续转场对齐可能差一帧。

**是否属于原门禁要求**：属于渐变端点误差记录。区间 IoU 已显著高于 `0.5`，该例通过当前门槛，但端点并非完整准确。

**可行修复方案**：在独立的 wipe 边界控制集中比较 `LAST_INCLUDED_FRAME` 与 `BOUNDARY_FRAME` 的冻结语义，新增右开端点回归；不得用整体 F1 掩盖端点误差。

## 后续版本和重新冻结要求

如果负责人后续授权算法修改，建议使用新版本 `coframe.coshot/v0.2.4`：

1. 开发集：现有 hard/motion/wipe 控制件加新独立开发样例。
2. 验证集：本轮 validation 不用于新阈值搜索；另建未参与开发的独立控制集。
3. blind：保持未访问，直到协议、版本和阈值重新冻结并经单独授权。
4. 回归：三个已知样例、旧困难集、真实公开已知切点、PTS/VFR、闪光/曝光/遮挡和 30 分钟性能。
5. 重新冻结：记录新源码/配置哈希、开发/验证集身份、失败用例和完整指标。

本轮没有实施这些修改。
