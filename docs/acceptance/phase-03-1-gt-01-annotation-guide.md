# CoFrame Phase 03.1-GT-01-R1 人工标注操作指南

本指南用于独立人工 Ground Truth 准备。GT-01-R1 修复了素材级完成门禁、草稿升级、确定性语义、VFR 区间评分和仲裁封存闭环。工具与合成反例已经验证，但没有生成也不得声称存在真实人工标签。

## 1. 已准备的会话

已为两位独立标注人员生成同一非盲测范围：

```text
docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session/
  ANNOTATOR_A-workpacket.json
  ANNOTATOR_B-workpacket.json
  scope.json
```

范围是 16 个已授权、非盲测、自然真实视频，共 2,239.661 秒（37.328 分钟）。包含 train 的 12 个自然真实视频和 validation 的 4 个自然真实视频。合成视频、动画、可视化以及 `blind_test` 均未加入本轮人工包。

两个工作包绑定相同的素材、源 SHA-256、逐帧索引 SHA-256、时基和冻结元数据。`ANNOTATOR_A` 与 `ANNOTATOR_B` 使用不同页面会话和浏览器草稿键，不能从页面看到对方观察。

## 2. 启动命令

在仓库根目录打开 PowerShell。

标注员 A：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& .venv/Scripts/python.exe -B -m coframe_evaluation.shot_dataset.gt_annotation `
  serve `
  --packet docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session/ANNOTATOR_A-workpacket.json `
  --host 127.0.0.1 `
  --port 8765
```

浏览器打开：

```text
http://127.0.0.1:8765/
```

标注员 B 应在 A 完成并封存自己的导出后，使用另一个页面/浏览器会话单独完成：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& .venv/Scripts/python.exe -B -m coframe_evaluation.shot_dataset.gt_annotation `
  serve `
  --packet docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session/ANNOTATOR_B-workpacket.json `
  --host 127.0.0.1 `
  --port 8766
```

不要同时向两位标注员展示同一份已完成导出或比较结果。工具只绑定 `127.0.0.1`，拒绝其它主机地址。

## 3. 页面操作

| 控件 | 用途 |
| --- | --- |
| 素材下拉框 | 只列出本工作包授权的 16 个非盲测自然视频 |
| 播放/暂停 | 用于连续观看整段视频 |
| 上一真实显示帧 / 下一真实显示帧 | 按 FFprobe 的真实显示帧顺序前后移动 |
| 从播放位置取样 | 将粗略播放位置解析为最近的真实显示帧和源 PTS |
| 输入显示帧号 + 精确跳转 | 直接跳到指定显示帧；显示帧号从 0 开始 |
| 记录起点帧 | 记录渐变或负样本窗口的第一显示帧 |
| 记录终点/硬切帧 | 硬切时选择新镜头第一帧；渐变时选择右开端点帧 |
| 类别 | 选择 `HARD_CUT`、`FADE_IN`、`FADE_OUT`、`DISSOLVE`、`WIPE`、`OTHER_GRADUAL`、负样本、`CONTINUOUS` 或 `UNCERTAIN` |
| 证据说明 | 必填；描述相邻帧变化、闪光、运动、遮挡或不确定原因 |
| 记录状态 | 单条标注完成后选择 `COMPLETE`；未确定的草稿可保持 `IN_PROGRESS` |
| 人工判断确定性 | 独立选择 `CERTAIN`、`PROBABLE` 或 `UNCERTAIN`；`COMPLETE` 不会自动变成确定 |
| 我已完整观看本素材至结尾 | 针对当前素材的人工声明，不是播放器进度或自动检测结果 |
| 我已检查全部疑似边界 | 必须逐项回看当前素材的疑似边界后才能勾选 |
| 本素材无切点；我明确声明已完整观察 | 没有任何硬切或渐变时的独立素材级完成声明 |
| 加入/保存标注 | 创建新记录，或保存对已载入记录的修改 |
| 本素材已记录标注 | 查看当前素材在当前草稿中的记录 |
| 载入修改 | 将选中记录重新载入表单，保留原稳定 ID 和创建时间 |
| 删除选中 | 删除一条误录记录，可撤销 |
| 撤销上一步 | 恢复最近一次新增、修改或删除，最多保留 20 步 |
| 校验并导出 JSONL | 由服务端校验帧身份、冲突、源摘要和索引摘要，然后下载 JSONL 与 `*.completion.json` |
| 下载导出摘要校验回执 | 下载标注文件 SHA-256、源 SHA-256 和逐帧索引 SHA-256 |

浏览器会用独立键自动保存当前标注员草稿。关闭后重新打开同一工作包可继续；页面不会读取另一标注员的浏览器草稿。草稿可以继续保存和导出，但导出文件中的素材级状态会保持 `IN_PROGRESS`，不能进入正式比较或真值封存。

服务只绑定本机回环地址，并拒绝非回环 `Host`、跨来源请求、不明确或超限的请求长度、工作包外的素材访问和语义不一致的记录。继续禁止开放公网或反向代理。

## 4. 判断规则

- 硬切使用新镜头第一显示帧，不能使用上一镜头末帧。
- 渐变使用左闭右开 `[start_pts,end_pts)`：从第一张可见变化帧到过渡结束后的第一张稳定帧。
- 淡入：从单色/空白逐渐显现；淡出：镜头逐渐变为单色/空白。
- 叠化：两个镜头在同一区间同时可见并混合；擦除：几何边界扫过画面。
- 快摇、手持抖动、短暂闪光、自动曝光和前景遮挡不是自动硬切。
- 如果遮挡后恢复相同构图和内容，记录遮挡负样本。
- 无法可靠判断时记录 `UNCERTAIN` 并写明证据，不得猜成确定边界。`UNCERTAIN` 记录或人工确定性为 `UNCERTAIN` 的素材必须进入仲裁。
- 无切点素材必须勾选“本素材无切点；我明确声明已完整观察”。也可以另加 `CONTINUOUS` 或负样本记录，但额外记录不能替代素材级声明。

## 5. 单轮完成流程

1. 先完整播放一遍素材，了解镜头结构。
2. 对每个疑似边界回到相邻帧逐帧检查。
3. 硬切记录新镜头第一帧；渐变记录起点和右开端点。
4. 对无切区间、闪光、运动、遮挡和曝光变化补充负样本。
5. 核对当前帧号、源 PTS、时间基和源/索引摘要显示。
6. 将已完成记录设为 `COMPLETE`，并独立选择真实的人工判断确定性。
7. 检查“本素材已记录标注”列表，必要时修改或删除。
8. 勾选完整观看、全部疑似边界已检查；若素材无切点，同时勾选显式无切点声明。
9. 点击“校验并导出 JSONL”。同时保存 JSONL、`*.completion.json` 和“导出摘要校验回执”。
10. 对全部工作包素材重复。只有所有素材都达到 `COMPLETE` 或 `NEEDS_ARBITRATION`、没有 `IN_PROGRESS`，且文件摘要与工作包/素材/索引一致时，提交才进入正式比较。

页面不会把 CoShot、B1–B4 或任何 AI 参考结果发送给标注员。服务端校验失败时不会下载 JSONL 或完成声明。

## 6. 两名标注员和仲裁

现有 `SINGLE_ANNOTATOR_TWO_PASS` 的 PASS1/PASS2 是同一个 `ANNOTATOR_A` 的两次独立观察，不是两名人员之间的独立一致率。GT-01 使用 `DUAL_ANNOTATOR_INDEPENDENT_ARBITRATION`，由 A/B 两份不同工作包完成，不能把单人双轮冒充双人真值。

1. A 在一个独立会话完成并导出。
2. 封存 A 的 JSONL 和回执后，B 才使用自己的会话完成同一范围。
3. B 在工作期间不能查看 A 的导出、比较结果或仲裁结果。
4. B 完成后同时封存 JSONL 和回执。
5. 运行比较命令，完成声明默认与同名 JSONL 并排查找：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& .venv/Scripts/python.exe -B -m coframe_evaluation.shot_dataset.gt_annotation compare `
  --packet-a docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session/ANNOTATOR_A-workpacket.json `
  --submission-a <ANNOTATOR_A>.jsonl `
  --packet-b docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session/ANNOTATOR_B-workpacket.json `
  --submission-b <ANNOTATOR_B>.jsonl `
  --output .tools/phase-03-1-gt-01/nonblind-comparison.json
```

正式比较会拒绝任何 `IN_PROGRESS` 记录、缺失完成声明、未完整观看、未检查疑似边界、未显式声明无切点、摘要不一致或工作包覆盖不完整的提交。它使用冻结的 ±100 ms 硬切匹配和精确 PTS 区间 IoU 0.5 渐变匹配，一对一配对先最大化匹配数，再最小化硬切总误差或最大化渐变总 IoU。草稿比较如用于工作辅助必须显示 `DRAFT_NOT_GROUND_TRUTH`，不得进入评分。

第三名技术人员对全部差异和所有 `UNCERTAIN` 项查看证据帧，创建仲裁文件：

```json
{
  "schema_version": "coframe.phase031-gt-arbitration/v1",
  "comparison_sha256": "<比较文件 SHA-256>",
  "arbitrator_id": "ARBITRATOR_C",
  "reviewed_at_utc": "<UTC>",
  "decisions": [
    {
      "item_id": "<比较项 ID>",
      "decision": "CONFIRM_MATCH",
      "evidence_notes": "<证据和理由>"
    }
  ]
}
```

可用决定为 `CONFIRM_MATCH`、`KEEP_BOTH_DISTINCT`、`ACCEPT_A`、`ACCEPT_B`、`REJECT_BOTH` 和 `MARK_UNCERTAIN`。`MARK_UNCERTAIN` 或任何未决项会阻止最终封存。封存命令：

```powershell
& .venv/Scripts/python.exe -B -m coframe_evaluation.shot_dataset.gt_annotation `
  arbitrate `
  --comparison <comparison.json> `
  --decisions <arbitration.json> `
  --output <new-sealed-directory>

& .venv/Scripts/python.exe -B -m coframe_evaluation.shot_dataset.gt_annotation `
  verify-seal `
  --seal <sealed-directory>
```

封存目录包含仲裁记录、最终 JSONL、逐素材最终完成状态和摘要清单。清单绑定两份工作包、两份原始标注、两份完成声明、比较结果、仲裁结果和最终标签；文件设为只读，校验会检测封存后内容变化。

## 7. 人工工作量

实际数据：

- 本轮双人非盲自然真实视频：16 个、37.328 分钟/人。
- 两人仅连续观看的原始下限：74.656 人分钟。
- 按暂停、逐帧核对和证据录入 1.5–2.5 倍估算：约 112–187 人分钟，不含仲裁。
- 若把非盲动画/可视化也纳入 21 个非合成工作项：51.671 分钟/人，两人原始下限 103.342 分钟。

仲裁工作量只能在两位标注员完成后按实际差异数量估算。

## 8. Codex 可自动完成和必须人工完成

Codex/脚本已经或可以自动完成：

- 素材授权过滤、来源组检查、帧索引、PTS/时基准备；
- 工作包生成、源和索引 SHA-256；
- 页面启动、帧导航、标注 JSON 校验、冲突检测；
- 两名标注员的差异匹配、统计和空白仲裁表；
- 评测指标计算和报告生成。

必须由真实人员完成：

- 观看视频并判断镜头边界；
- 记录人工证据和主观确定度；
- 独立标注及第三人的争议仲裁；
- 签署“完整观看”声明。

不得由 Codex 代填人工标签、伪造标注员、时间或仲裁结论。

## 9. 盲测补充准备与授权边界

当前 blind_test 有 11 个资产、10 个来源组，其中自然真实视频为 6 个资产、5 个来源组。原冻结条件要求至少 12 个分组盲测源，因此当前数据未满足门禁。新增盲测集以及读取 blind_test 标签/媒体必须由负责人另行批准；本工具不会打开该目录。

GT-01-R1 只规划至少 7 个新的自然真实独立来源组，使自然真实盲测达到至少 12 组。任何候选在获批前必须依次完成：合法来源与许可审查；原创/派生关系及重复 SHA-256 检查；按 `source_work`、来源组和已知派生族隔离；确认不进入 train/validation；冻结来源清单和授权 manifest；由负责人批准新数据集版本；最后才生成盲测媒体、标签工作包和推理命令。当前没有读取盲测媒体、标签或预测，也没有删除或绕过 `pilot.py` 的非盲检查。

```text
TOOL_STATUS=READY_FOR_HUMAN_ANNOTATION
HUMAN_GROUND_TRUTH=NOT_RUN
BLIND_TEST_ACCESS=NOT_GRANTED
PHASE_03_1_GT_01_R1_STATUS=OWNER_REVIEW_REQUIRED
```
