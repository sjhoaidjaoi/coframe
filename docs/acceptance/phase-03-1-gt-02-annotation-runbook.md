# GT-02 非盲独立人工标注执行指南

使用已通过复验的 [R1 工作包和页面操作](phase-03-1-gt-01-annotation-guide.md)。现工作包为 16 个获准非盲自然视频，train 12 个，validation 4 个，合计 37.328 分钟。仲裁与封存以 [R1 最终修复报告中的 v2 命令](phase-03-1-gt-01-r1-final-report.md#命令与仲裁字段) 为准。

## 人员与页面交接

1. 由负责人实际指定四个互不重合的角色。A、B 各用独立浏览器配置和原 R1 工作包；浏览器草稿沿用原端口和工作包摘要。两人各自保管私有会话，标注期间只打开自身页面、说明和授权素材。
2. A 从 [本机标注页](http://127.0.0.1:8765/) 开始。每段完整观看，再检查全部疑似边界、确认记录状态和确定性。无切点时提交素材级无切点观察声明。全部 16 项完成后，将 JSONL、配对的 `*.completion.json` 和页面导出摘要私下交给负责人。
3. A 的会话关闭且提交由负责人收存后，Codex 按原工作包启动 B 的 `127.0.0.1:8766`。负责人可通过本机隔离的浏览器或操作系统用户管理两个角色，避免同桌互看和共享下载目录。
4. 所有正式提交由负责人收取，交给 Codex 做校验时分别放入 `.tools/phase-03-1-gt-02/nonblind-returns/ANNOTATOR_A/` 与 `ANNOTATOR_B/`。文件夹是交接位置，负责人继续通过本机账户和私下移交控制实际访问权限。

## 精确帧定位

页面选好素材后，在「定位到显示帧号」输入从 0 开始的序号并点击「精确跳转」。硬切选新镜头的第一帧。渐变按「第一张可见变化帧至变化结束后的第一张稳定帧」记录右开端点；若以最后包含帧标记 EOF，保留实际端点模式与源 PTS。可在 PowerShell 读取同一确切帧身份用于复核，其中 `$port` 取当前授权会话端口，`$assetId` 取工作包 ID。

```powershell
$asset = [uri]::EscapeDataString($assetId)
$frame = Invoke-RestMethod "http://127.0.0.1:$port/api/frame?asset_id=$asset&index=$frameIndex"
$frame.frame | Select-Object frame_index, pts, time_base_num, time_base_den, relative_time_us
```

## 收件、仲裁和可信回执

| 步骤 | Codex | 人工角色 |
| --- | --- | --- |
| 收件与比较 | 核对两份真实导出与摘要，运行 R1 `compare`，整理每个 `item_id` 的素材和精确帧跳转。校验拒绝时记录实际原因，交原标注员修正。 | A/B 对观察和声明负责；负责人核对实际人员与角色。 |
| 仲裁 | 根据仲裁员逐条明确提供的实际判断转填 v2 JSON，按原冻结帧索引补齐 PTS 和时间基。将转填结果交仲裁员核对；遇到矛盾或缺字段保留待定。 | 第三人看真实画面，按需填写接受、排除、修正、待定或补录。补录须亲自完成全片复核并提供证据与声明。 |
| 封存 | 在仲裁人员确认且无未决事项后运行 `arbitrate`。保留 A/B 原件，报出封存 manifest SHA-256。 | 负责人将初始摘要存到独立控制的验收记录。 |
| 核验 | 帮助检查 `verify-seal` 输入和实际回执绑定项。 | 独立负责人从保管的可信记录取摘要，亲自核对，提供本人声明，并生成或审核独立回执。 |

仲裁员可以按「比较项 ID，决定，素材帧号或渐变首末帧，观察理由」提供文字。漏项再提供「素材 ID、真实边界、全片复核确认、证据」。未收到真实声明的字段保持待定，负责人和仲裁员无需手工拼写整份 JSON。

## 非盲正式评分门禁

两份真实完整提交、全部裁决完成、v2 封存及独立可信摘要回执齐备后，才能组装非盲正式评分输入。输入只读取封存 manifest 中绑定的最终标签和完成声明，再校验预期外部摘要、回执身份与文件摘要一致。按 train 和 validation 分开，按同一源作品组汇总，train 结果仅代表训练数据上的表现。

复用精确一对一匹配，硬切主容差 ±100 ms，敏感性 ±50/250 ms。渐变主阈值 IoU 0.5，敏感性 0.25/0.75。保留硬切时间误差、渐变 IoU 和端点误差，按阈值分别报告 TP、FP、FN、Precision、Recall、F1。Candidate 与 Final 保留独立预测集合。困难负样本 FPPM 以人工完整标注的有效窗口为分母，重叠窗口先合并。不确定率写明模型及人工观察各自的分母。分来源组报告，按协议做来源组重抽样。[冻结评测协议](../algorithms/phase-03/shot-evaluation-protocol.md)

评分适配现已接入 R1 封存并通过定向回归。负责人从独立控制的记录提供 manifest SHA-256 和已核验回执文件的 SHA-256，两项摘要各自绑定文件。评分输入由 Codex 整理，操作者沿用原 R1 标注及导出格式。CLI 消费已有预测文件，支持规范 PTS 事件以及 CoShot v0.2.3 决策、B1–B4 Detection 原生数据封装。每种方法单独使用同一入口，预测须覆盖整个获准工作包，并包含源文件和冻结索引摘要。真实回执齐备后，可以使用以下命令。

```powershell
python -m coframe_evaluation.shot_dataset.gt_scoring --repo-root . `
  --seal $sealDirectory --manifest-sha256 $trustedManifestSha256 `
  --receipt $ownerReceipt --receipt-sha256 $trustedReceiptSha256 `
  --packet-a $originalPacketA --predictions $oneMethodPredictions `
  --output $newScoreFile
```

评分入口使用实际源 PTS 和时间基，从第一源帧归零。`LAST_INCLUDED_FRAME` 写入的右端点按封存及索引验证，最后一帧的排他 EOF 由其 PTS 加实际持续 tick 得到。当前适配输出算法不确定率，分母为对应阶段的决策总数。已解决的最终标签本身不保留不确定观察，人工观察的不确定率如需报告取自独立 A/B 提交，和算法输出分别归档。统计报告的正式生成仍以实际人工真值和有效回执为门禁。性能与资源数据由原冻结验收流程记录。
