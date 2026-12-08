# CoFrame GT-01-R1 定向修复与人工标注准备

日期为 2026-12-06（Asia/Shanghai）。本轮的回归使用合成标注、真实授权非盲源帧索引和临时封存目录。实际人工真值、正式封存和最终指标均为 `NOT_RUN`。

```text
PHASE_03_1_STATUS=PARTIAL
BLIND_TEST_ACCESS=NOT_GRANTED
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

## 仲裁与封存

- 仲裁使用负责人保管的 A/B 工作包、JSONL 和完成声明重算整个比较报告，逐项核对原候选、匹配关系、条数、队列及输入摘要。比较文件只接受来自这六份输入的结果，并拒绝重复 JSON 键。仲裁运行期间不根据比较文件中的路径打开任何文件。
- 第三位仲裁员使用 `CORRECT` 按源帧补写硬切或渐变，可改变类别并确认不确定观察。渐变按源 PTS 生成左闭右开区间。全片复核和逐条证据齐备时，允许以 `missed_boundaries` 补录双方遗漏的边界，包含 A/B 都提交无切点声明的素材。帧序号、PTS、时间基、类别、区间及最终标签冲突均有校验。
- `REJECT_BOTH` 记录带证据的明确排除。两条独立不确定观察若经复核指向同一边界，可对一项使用 `CORRECT`，对另一项明确排除重复，证据中引用相关比较项。缺少决定、`PENDING` 和 `MARK_UNCERTAIN` 都阻止封存。
- 算法从已复验的最终记录计算逐素材标签条数和无边界状态。仲裁结果保留原比较绑定、修正、补录、全片复核与声明。A/B 导出的记录和完成声明作为独立输入保存。
- `arbitrate` 输出三个负载摘要与 `seal-manifest.json` 摘要。负责人从独立保管渠道取得可信清单摘要，再用 `verify-seal` 核对，成功后由命令生成独立回执。角色 ID 比较不区分大小写，回执要求负责人身份与三位标注或仲裁人员不同。自然人身份由负责人按人员分配记录核验，命令核对 ID 并记录声明。

## 16 个已授权非盲素材的人工流程

1. A/B 各用原 R1 工作包与独立浏览器会话完整观看，分别导出原格式 JSONL 及 `*.completion.json`，交负责人保管。两位标注员各自只接触本人的草稿和提交。
2. 负责人使用 `compare` 生成比较文件。第三人待两份提交固定后用本机帧导航逐帧看真实画面和源帧元数据。为每个 `item_id` 提交一个决定和画面证据，记录独立性声明和 UTC 时间。需补录时，保存该素材的完整观看和全部疑似边界复核声明。
3. 正式人工仲裁时给 `arbitrate` 同一组可信原始路径。如果文件搬家，先重新运行 `compare` 再绑定新比较摘要。提交的完成声明与工作包摘要绑定，工作包原字节需保留。
4. 封存后由负责人从独立渠道保管生成时的清单 SHA-256，例如权限独立的验收记录。负责人从该渠道取值运行 `verify-seal`，回执输出到封存目录之外。回执记录预期与实际清单摘要、负载摘要、负责人声明和 UTC 校验时间。

### 命令与仲裁字段

以下为 PowerShell 命令形式。文件名为示例，`$trustedSha` 取自独立保管记录。

```powershell
$python = '.venv/Scripts/python.exe'
$module = 'coframe_evaluation.shot_dataset.gt_annotation'
$inputs = @('--packet-a', 'A-workpacket.json', '--submission-a', 'A.jsonl',
            '--completion-a', 'A.completion.json', '--packet-b', 'B-workpacket.json',
            '--submission-b', 'B.jsonl', '--completion-b', 'B.completion.json')
& $python -m $module compare @inputs --output comparison.json
& $python -m $module arbitrate @inputs --comparison comparison.json --decisions review-v2.json --output sealed
& $python -m $module verify-seal --seal sealed --expected-manifest-sha256 $trustedSha `
  --owner-id $ownerId --owner-attestation $ownerAttestation --receipt owner-verification.json
```

`review-v2.json` 顶层包括 `schema_version="coframe.phase031-gt-arbitration/v2"`、`comparison_sha256`、`arbitrator_id`、`reviewed_at_utc`、`independence_confirmed=true`、`human_attestation`、`decisions`。每个决定包含 `item_id`、`decision` 和 `evidence_notes`。可选 `full_asset_reviews` 与 `missed_boundaries` 默认是空列表。

- `CORRECT` 还需 `correction` 对象，字段为 `boundary_type`、`time_base_num`、`time_base_den`、`start={frame_index,pts}`。硬切的 `start` 是第一张新镜头画面。渐变另需 `end={frame_index,pts}`。默认 `BOUNDARY_FRAME` 使用结束帧的 PTS 作排他端点。可用 `end_boundary_mode="LAST_INCLUDED_FRAME"` 指定末个包含帧，工具用下一帧 PTS 或有精确帧时长证明的 EOF 计算排他端点。
- `missed_boundaries` 每项包括 `asset_id`、同结构 `boundary` 和 `evidence_notes`。对应 `full_asset_reviews` 项包括 `asset_id`、`fully_viewed_confirmed=true`、`all_suspected_boundaries_checked=true` 和 `human_attestation`。
- 修正和补录证据在 2,000 字符内写明观察位置及画面依据。选用 A/B、排除或待定记录的证据上限为 4,000 字符。

R1 的 A/B 工作包、提交、完成声明、浏览器草稿和比较格式兼容现有文件。仲裁决定升级到 v2。曾保存 v1 决定的仲裁员可执行以下命令，保留原决定、时间、证据和比较摘要，另写入本人声明。

```powershell
& $python -m $module upgrade-review --input review-v1.json --output review-v2.json `
  --human-attestation $arbitratorAttestation
```

### 文件保护与验证范围

| 机制 | 校验范围 |
| --- | --- |
| 本地 `chmod` 只读属性 | 降低误写概率。有足够权限的用户仍可改权限、删除或替换文件。 |
| 仅用目录内 manifest | 检测负载缺失、多余文件、大小或摘要失配，结果标为 `LOCAL_MANIFEST_CONSISTENCY`。 |
| 可信外部 manifest SHA-256 | 校验同一初始清单，检测连同标签和内部清单一起替换的情况。可信值须独立保存。 |
| 真正不可变的保管 | 需要独立控制的保留锁、WORM 或等效存储策略，本轮未配置。 |

## 定向检查和交付

| 检查 | 命令与结果 |
| --- | --- |
| Python 受影响用例 | `python -m pytest -q tests/test_phase031_gt01_r1.py tests/test_gt_annotation.py tests/test_viewer_race.py --basetemp=<新目录> --junitxml=<目标>`。36 通过，退出码 0。含 100/104→102、渐变端点与类型、双不确定、双漏标、错误 PTS/时间基、反向区间、冲突、篡改后重绑定、删项、伪造项、外部摘要、独立身份、未决和 R1 工作包及提交兼容。 |
| Node 草稿与导航 | `node --test tests/viewer_race.test.mjs`，内部 16/16，退出码 0。 |
| 格式与静态检查 | 两份 Python 文件执行 Ruff format/check、Mypy `--follow-imports=silent`、`py_compile`，退出码均为 0。 |
| Android 安全修复回归 | Guava 33.7.2-android 的 debug 构建、单元测试 5/5 和 lint 通过，合并 Gradle 命令退出 0。debug 与 release 运行时 OSV 离线复扫均退出 0。 |

首次 pytest 指向已存在的旧临时目录，Windows 返回 `WinError 5`，2 通过、33 个测试初始化错误。改用新的目录后，1 个测试夹具把“缺一项”错写成无效枚举，34 通过、1 失败。修正夹具后通过，随后加入迁移覆盖并重跑。原始错误 JUnit 保存在本机历史诊断目录。本轮浏览器状态机与回环 HTTP 已回归，真实 Chromium 导航、历史性能套件、真实人工仲裁与最终分数未重跑。冻结 CoShot 源码与配置未纳入变更。

- [代码与测试补丁](evidence/phase-03-1-gt-01-r1-final/source-tests.patch)和[最终 JUnit](evidence/phase-03-1-gt-01-r1-final/targeted-junit.xml)
- [统一缺陷登记](phase-03-1-2-4-deferred-issues.json)
- [七组自然来源候选](phase-03-1-gt-01-r1-blind-candidates.md)
- [Android 与 FFmpeg 安全核查](phase-03-1-gt-01-r1-final-security.md)

代码补丁包含仲裁及测试文件，以及 Android 安全核查发现的 Guava 修复版约束。补丁经 Git 反向适用检查成功。JUnit 移除了设备主机名，保留测试结果及执行时间。后续人工验收可在同一范围追加真实提交、仲裁、独立回执和实际结果。
