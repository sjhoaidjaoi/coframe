# CoFrame Phase 03.1-GT-01-R1 人工标注与评测质量门禁修复报告

日期：2026-12-06（Asia/Shanghai）

最终状态：

```text
PHASE_03_1_GT_01_R1_STATUS=OWNER_REVIEW_REQUIRED
HUMAN_GROUND_TRUTH=NOT_RUN
BLIND_TEST_ACCESS=NOT_GRANTED
PHASE_03_1_STATUS=PARTIAL
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

本轮只处理 GT-01 审查确认的质量问题。`exact_matching.py` 的已验证匹配核心没有修改；
CoShot 算法、冻结配置、原始标签、盲测标签、历史 ZIP 和 Phase 03.1.2.4 性能实验均未修改或重跑。

## 1. 修复结论

GT-01 的实际缺陷已修复并由定向反例覆盖：

- 素材级标注状态不再由“每个素材至少一条 COMPLETE”推断。
- 正式提交必须有独立 `*.completion.json`，逐素材声明完整观看、疑似边界检查和完整观察。
- 无切点素材必须显式声明完整观察；零记录素材只在该声明成立时完成。
- 完成声明分别绑定工作包、标注 JSONL、素材 SHA-256 和逐帧索引 SHA-256。
- 任一工作包素材缺失、仍为 `IN_PROGRESS`、未观看、摘要不一致或 A/B 错配时，正式比较拒绝提交。
- `IN_PROGRESS` 草稿可保存、继续和显式导出，但不能进入正式比较、评分或真值封存。
- 记录完成状态和人工判断确定性已经分离，页面支持 `CERTAIN`、`PROBABLE`、`UNCERTAIN`。
- `COMPLETE + UNCERTAIN`、`COMPLETE + CERTAIN` 和 `IN_PROGRESS + PROBABLE` 均保留真实语义；
  `UNCERTAIN` 边界记录不得声明为 `CERTAIN`。
- 所有不确定记录或确定性为 `UNCERTAIN` 的素材都进入仲裁队列，不再被静默过滤。
- 双人比较后具备完整仲裁、最终标签生成、未决检查和只读摘要封存能力；封存后修改可被检测。
- Phase 03.1.2.4 渐变 IoU 已从帧序号改为原始显示 PTS 的精确微秒区间；
  FPPM 等时长分母使用精确 EOF，而不是固定帧率推算。
- Candidate 指标和最终确认边界指标已分离并写入明确 definition，不再复用同一预测集合。

## 2. 素材级完成与提交门禁

`AnnotationCompletionBundle` 和 `AssetCompletionDeclaration` 新增于
`evaluation/src/coframe_evaluation/shot_dataset/models.py`。正式提交同时验证：

1. 标注员、pilot、工作包 SHA-256 和标注文件 SHA-256；
2. 工作包素材集合与完成声明素材集合完全一致；
3. 每个素材的源 SHA-256、索引 SHA-256、时间基和源工作 ID；
4. 每个素材声明中的记录 ID 与 JSONL 中的实际记录完全一致；
5. 不确定记录 ID 与声明中的不确定集合完全一致；
6. 完整观看、全部疑似边界检查和完整观察均有人工确认；
7. 无切点声明与硬切、渐变记录不冲突；
8. 正式文件不含 `IN_PROGRESS`，素材级状态只允许 `COMPLETE` 或 `NEEDS_ARBITRATION`；
9. 全部工作包素材处理完成后才输出 `INDEPENDENT_INPUTS_VALIDATED` 比较。

历史 `SINGLE_ANNOTATOR_TWO_PASS` 的逐素材 `full_review_attested` 设计被保留，并复用于双人完成声明。

## 3. 草稿和确定性语义

`two_pass._comparison_row()` 不再改写 `annotation_status`。正式比较拒绝任何非 `COMPLETE` 记录；
独立 `compare_draft_passes()` 只返回 `DRAFT_NOT_GROUND_TRUTH` 工作结果。仲裁选择逻辑也拒绝草稿。

页面新增独立确定性选择，并从保存草稿、载入编辑和恢复状态中保持一致。服务端和模型拒绝
`boundary_type=UNCERTAIN` 但 `annotator_certainty=CERTAIN/PROBABLE` 的矛盾记录。
`COMPLETE` 不再自动生成 `CERTAIN`。

## 4. 仲裁与最终真值封存

新增 `arbitrate` 和 `verify-seal` 命令。仲裁必须：

- 绑定当前比较文件 SHA-256；
- 由明确 `arbitrator_id` 在 UTC 时间完成；
- 对每个匹配、单边差异和不确定项给出决定与证据；
- 不允许 `DEFER` 或 `MARK_UNCERTAIN` 进入最终封存；
- 生成无重复冲突、无草稿、无未决不确定项的最终 JSONL；
- 输出逐素材最终覆盖和只读 `seal-manifest.json`；
- 绑定 A/B 工作包、两份标注、两份完成声明、比较、仲裁和最终标签摘要。

验证会检测封存后文件内容、大小或文件集合变化。测试使用合成声明和合成仲裁决定，只验证工具闭环，
不代表真实人工标注或真实仲裁已经完成。

## 5. 评测一致性审计

冻结协议 `shot-eval-v1.0.0` 明确要求原始显示 PTS、微秒、左闭右开区间、
硬切 ±100 ms、渐变 IoU 0.5、一对一优先最大化匹配数。

| 入口 | 时间语义核查 | 本轮处理 |
| --- | --- | --- |
| `exact_matching.py` | 成本为精确有理数，最大基数后最小总成本 | 未修改 |
| B1/B2/B3 正式评分 | 硬切使用 `FrameIdentity.source_time` 和 `Fraction` | 已核查，无需改分 |
| B4 正式评分 | 硬切与困难负窗口使用精确源时间 | 已核查，无需改分 |
| 旧 CoShot 控制入口 | 硬切误差和假阳性分母使用 PTS/精确 EOF | 已核查，无需改分 |
| CoShot competition 入口 | final 使用 primary，candidate 使用全部 guesses | 口径已明确 |
| Phase 03.1.2.4 scoring | 原渐变 IoU 使用 `frame_index`，聚合时长使用固定 `512/15360` | 已修复 |
| Phase 03.1.2.4 natural AI 对照 | 原渐变区间使用帧索引且首匹配 | 已修复为 PTS、IoU 0.5、一对一 |

新的 Phase 03.1.2.4 语义为：

- 渐变预测区间 `[anchor.relative_time_us, selected.end_frame.relative_time_us)`；
- 真值区间 `[times_us[start_frame], times_us[end_frame])`；
- IoU 阈值边界 0.5 包含，相邻区间不因端点相接而产生交集；
- 冲突候选先最大化匹配数，再最大化总 IoU；
- 视频时长使用最后显示帧相对 PTS 加最后帧精确 `duration_pts × time_base`；
- Candidate 使用全部硬切和渐变候选，Final 使用 continuation 合并后的 primary 确认边界。

CFR、VFR、精确 EOF、多时间基、阈值边界、多候选冲突、不同帧间隔和 FPPM 分母均有定向测试。

## 6. 已有实验重评分

未执行算法推理。使用已有的
`.tools/phase-03-1-gt-01/algorithm-risk-replay-corrected-r3/assets` 决策文件重评分：

| 指标 | 原 corrected 结果 | R1 精确 PTS 结果 |
| --- | ---: | ---: |
| 硬切 F1 | 0.9091 | 0.9091 |
| 渐变区间 F1 | 0.8889 | 0.8889 |
| Candidate F1 | 0.9000 | 0.9000 |
| 总时长 | 52.4333333 s | 52.4333290 s |

重评分无新推理，决策文件未改变。受旧帧索引 IoU 影响的 AI 参考诊断也基于已有决策重放：
旧一致率 `0.9111` 修正为 `0.8889`，Collier 渐变匹配由旧逻辑的 1 个修正为 0 个。
该值仍只是 `AI_REVIEWED_REFERENCE` 诊断，不是人工准确率。

## 7. 本地服务安全

`viewer.py` 增加：

- 精确回环 `Host` 白名单和端口检查，拒绝 DNS rebinding 型 Host；
- `Origin` 与 `Sec-Fetch-Site` 跨来源拒绝；
- 单一、纯数字、限定长度的 `Content-Length`，拒绝 `Transfer-Encoding`；
- 4 MiB 标注体和 32 KiB 端点确认体上限；
- 15 秒连接/读取超时；
- 工作包外素材和帧路径访问拒绝；
- `nosniff`、CSP、Referrer、Frame 和 Cross-Origin 资源头；
- 退出时 `shutdown`、`server_close` 和线程回收；
- 页面草稿键继续按工作包、标注员和包指纹隔离。

普通 Windows 回环测试验证恶意 Host、跨来源 POST、越权素材、超限长度、语义非法记录和资源释放。
真实 Chromium 10 项导航回归全部通过。继续禁止开放公网。

依赖安全扫描边界：

- Python 历史 OSV/pip-audit 证据保留，本轮未伪称重新联网扫描。
- Android Gradle `debugRuntimeClasspath` 离线依赖图命令未能完成，状态 `BLOCKED`。
- FFmpeg 9.1 二进制、版本和 SHA-256 已核对；当前无可用 CVE 数据库扫描器，状态 `BLOCKED`。
- 因此 `SEC-DEPENDENCY-VULN-01` 继续保持 `OPEN`，不得标记为 PASS。

FFmpeg 本轮核对：

```text
ffmpeg  SHA-256 ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07
ffprobe SHA-256 DF0199F606FAA88E9AD192732A7C3987ACFB647663534C297772E17730611A08
```

## 8. 盲测补充计划

本轮没有读取现有 `blind_test` 媒体、标签或预测，没有运行盲测推理，没有改变冻结盲测集，
也没有删除或绕过 `pilot.py` 的非盲检查。

规划口径采用更严格的自然真实来源组：

1. 现有自然真实盲测来源组：5。
2. 最低目标：至少 12 个独立自然真实来源组。
3. 至少新增：7 个独立来源组，不能靠拆分同一作品或同一派生族凑数。
4. 每个候选先做合法来源、许可、拍摄/参与者授权和公开使用范围审查。
5. 对原文件做 SHA-256、已知派生关系和近似内容审查；感知相似只触发复核，不自动认定原创。
6. 按 `source_work_id`、原始来源组、哈希族和派生链隔离；任何新增项不得进入 train/validation。
7. 冻结新增来源清单、权利状态、分组、去重报告、数据泄漏检查和数据集版本。
8. 负责人批准新版本后，才允许生成盲测工作包、人工标签和一次性冻结推理。

## 9. 验证结果

本轮定向 JUnit：

- 63 个 Python 定向测试通过，0 failed，0 skipped，0 errors；
- JUnit：`docs/acceptance/evidence/phase-03-1-gt-01-r1/targeted-junit.xml`；
- Node 页面状态机 16/16 PASS；
- 真实 Chromium 页面回归 10/10 PASS；
- 本地回环 smoke PASS，源/索引摘要返回，冲突记录拒绝，`blind_test_read=false`；
- Ruff check、Ruff format、Mypy 9 个修改生产源文件通过；
- 缺陷登记 JSON 可解析，严重度计数与实际条目一致。

真实人工 Ground Truth、人工 A/B 仲裁、自然准确率和盲测指标仍未运行。

## 10. 未修改边界

- 未修改 `algorithms/src/coshot`、`coshot_explain*` 或冻结 CoShot 算法源码。
- 未修改冻结配置、原始标签、A/B PASS1/PASS2 历史证据或任何历史 ZIP。
- 未重跑 30 分钟性能实验。
- 未启动 Phase 03.2。
- 未执行 `git reset`、`git clean`、`git stash`、`git add .`、commit 或 push。
- 未访问盲测媒体、标签或预测。

本报告只申请负责人审查 R1 工具与门禁修复，不宣称 Phase 03.1 或最终产品已经通过。
