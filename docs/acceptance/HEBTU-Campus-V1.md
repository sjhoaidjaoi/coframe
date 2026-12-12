# HEBTU-Campus-V1 — 河北师范大学校园实景高清标准素材库 V1

- 登记文件：`media_data/acceptance/HEBTU-Campus-V1/manifest.json`
- 画质报告：`media_data/acceptance/HEBTU-Campus-V1/quality-report.json`
- 使用说明：`media_data/acceptance/HEBTU-Campus-V1/README.md`
- 检测工具：`tools/media-quality-check.mjs`
- 机器状态：`docs/coframe-v2/acceptance/R00.2.5-T02-status.json`
- 建立日期：2026-12-11（R00.2.5-T02，任务 A；2026-12-11 R1 按真实原件更正；2026-12-12 R2 登记负责人功能验收结论）
- 负责人人工验收：2026-12-12 观看 5 份 720p 功能验收成片并实际操作工作台，结论 `PASS_WITH_NOTES`（功能层面通过，画质仍不达标）

## 1. 结论先行

| 项目 | 结论 |
| --- | --- |
| 素材库状态 | **DATASET_BLOCKED** |
| `originals/` 真实原件 | **5 份**，总计 **389.26 s**（负责人提供） |
| 已入库素材 | **0 段**（要求 ≥8 段） |
| 自动候选判定 | `passCandidates=0`、`reviewRequired=0`、`failed=5` |
| 合格（授权 + 画质 + 人工复核）素材 | **0 段** |
| 高清成片 HEBTU-01..05 | **PASS_WITH_NOTES**（负责人 2026-12-12 观看 5 份 1280x720 功能验收件；非高清演示件，不构成素材库达标） |
| 授权 | 负责人提供；仅限本地功能测试，再分发与第三方模型用途 **UNKNOWN** |
| 是否达到验收标准 | **否**（0/5 达到 1920x1080，0/8 可入库） |

阻塞原因有两条，均写入 `quality-report.json`：

1. 5 份原件分辨率全部低于 1920x1080（4 份 1280x720、1 份 960x544），
   自动判定 5/5 `FAILED`，可入库素材 0/8。
2. 其中 3 份带第三方抖音转发水印，已从全部验收渲染中排除。

时长要求（≥90 s）在总量上已满足（389.26 s），但**不是由可入库素材满足**，不能据此声称素材库达标。

早期记录曾误报 `originals/` 为空、5 条商业候选均未下载。该记录已被磁盘上的 5 份真实文件推翻，本文件按 `quality-report.json` 与状态 JSON 更正；旧候选清单不再作为当前素材记录。

## 2. 实有素材（`originals/`）

| asset_id | 时长 | 分辨率 | 编码 / 帧率 | 水印 | 判定 |
| --- | --- | --- | --- | --- | --- |
| `2121391a596afa9ee1d69342a702cb40` | 64.2 s | 1280x720 | hevc / 30 fps | 无 | FAILED（低于 1920x1080） |
| `199b7549c6e902d3069eee3818cacbb8` | 46.226667 s | 1280x720 | hevc / 30 fps | 抖音转发水印（第三方） | FAILED（低于 1080p + 水印） |
| `4955d0b9bfa7141e0a98477e3b72aad0` | 24.633333 s | 1280x720 | hevc / 30 fps | 抖音转发水印（第三方） | FAILED（低于 1080p + 水印） |
| `55062ae5f966c4c1e618dac31105e504` | 81.633333 s | 1280x720 | hevc / 30 fps | 抖音转发水印（第三方，含“飞行与镜头”） | FAILED（低于 1080p + 水印） |
| `68d62135d8007614ff73b23046343648` | 172.566667 s | 960x544 | hevc / 30 fps | 无 | FAILED（低于 1920x1080） |

补充说明：

- `2121391a…` 是唯一用于验收渲染的干净航拍素材，也是 HEBTU-01..05 五份成片**唯一使用的源素材**。
- 3 份带抖音水印的原件仅作为“不合格证据”留在 `originals/`，未进入任何渲染。
- 所有自动判定都只是初筛；进入素材库仍需人工逐段观看并回填 `reviewedByHuman`。
- 检测命令与报告见第 5 节；原始文件的 SHA-256 记录在 `quality-report.json`。

## 3. 授权与负责人决策

| 用途 | 状态 | 说明 |
| --- | --- | --- |
| 本地功能测试剪辑 | **允许** | 仅限本机功能验收，不构成公开发布授权 |
| 公开展示 / 再分发 | **UNKNOWN** | 未取得书面授权，不得上传 GitHub 或对外发布 |
| 提交第三方模型 | **UNKNOWN** | 未取得书面授权，不得发送原件或关键帧 |
| 提交 Git（原件 / 关键帧） | **禁止** | 媒体文件全部由 `.gitignore` 排除，仓库只登记 3 个文本文件 |
| 外发原件、关键帧、音频、转写 | **禁止** | 任何外发都需负责人另行书面授权 |

负责人需要二选一，并留下书面结论：

1. **接受 720p 作为功能测试例外**：明确写入状态 JSON / manifest，限定“仅限本地功能验收、不得作为产品展示或高清素材”，并将 `DATASET_BLOCKED` 的解除条件记为“后续补 1080p”。
2. **补充 ≥8 段干净 1080p HEBTU 素材**：单段 ≥5 s、总计 ≥90 s、无第三方水印，授权范围覆盖本地测试、二次剪辑、公开展示与竞赛使用（按实际需要勾选）。

负责人 2026-12-12 已就“功能验收”给出书面结论：**接受 720p 仅用于本地功能验收**（`PASS_WITH_NOTES`），
但**不**代表接受其作为正式产品高清演示素材；`DATASET_BLOCKED` 的解除条件仍为“后续补 ≥8 段干净 1080p 素材”。
HEBTU-01..05 因此记为 `PASS_WITH_NOTES`（功能层），**不得**升级为 `PASS`，也不得用于高清质量结论。

## 4. 素材清单字段（入库必填）

`asset_id`、`name`、`originalFileName`、`source`、`sourceUrl`、`author`、`school`、`campus`、
`scene`、`width`、`height`、`fps`、`durationSeconds`、`bitrateBps`、`videoCodec`、`audioCodec`、
`sizeBytes`、`sha256`、`copyright`、`licenseStatus`，以及六项授权布尔值：
`localTestingAllowed`、`derivativeEditingAllowed`、`publicDisplayAllowed`、
`competitionUseAllowed`、`redistributionAllowed`、`thirdPartyModelAllowed`；
外加 `qualityReview.result / reviewer / reviewedAt` 与 `includedInLibrary`。
未知项写 `UNKNOWN`，不得猜测。

## 5. 目录结构与复现流程

唯一允许的目录结构（不得在仓库其他位置散落原件或成片）：

```text
media_data/acceptance/HEBTU-Campus-V1/
├─ originals/            5 份负责人提供原件，只读；媒体文件禁止入库
├─ previews/             检测抽帧预览；媒体文件禁止入库
├─ proxies/              代理文件；媒体文件禁止入库
├─ references/           授权/参考材料；媒体文件禁止入库
├─ renders/              HEBTU-01..05 验收成片；媒体文件禁止入库
├─ manifest.json         允许入库
├─ quality-report.json   允许入库
└─ README.md             允许入库
```

```powershell
cd C:\Users\wangiii\Desktop\coframe
$env:NODE_PATH="$PWD\node_modules"

# 1) 画质检测（真实报告命令）
node tools/media-quality-check.mjs --library media_data/acceptance/HEBTU-Campus-V1 --previews --ffmpeg .tools/ffmpeg/9.1/bin/ffmpeg.exe --ffprobe .tools/ffmpeg/9.1/bin/ffprobe.exe

# 2) 人工逐段观看，回填 qualityReview，修改 libraryState

# 3) 校验没有媒体文件被误加进 Git
git add -n media_data
```

验收成片复现（真实 workbench 导出 UI，非 FFmpeg concat）：

```powershell
node scripts/r00_2/build_t02_r1_workspace.mjs --reset
node scripts/r00_2/render_t02_r1_acceptance.mjs
```

`git add -n media_data` 只应列出 `manifest.json` / `quality-report.json` / `README.md`；
出现任何 `.mp4`、`.mov`、`.jpg` 都说明 `.gitignore` 规则被破坏，必须停止提交。

`.gitignore` 的“Media and derived artifacts”段：`media_data/*` 全忽略，再用 `!` 逐级放行
`media_data/acceptance/HEBTU-Campus-V1/{manifest.json,quality-report.json,README.md}`；
`*.mp4` 等媒体后缀另有全局忽略。

## 6. 自采建议清单（授权最干净，推荐首选）

| 场景 | 建议时长 | 建议镜头 |
| --- | --- | --- |
| 校园正门 | 10 s | 固定远景 + 推近 |
| 时光塔 | 15 s | 仰拍环绕 + 高空航拍 |
| 中心广场 | 15 s | 全景横移 |
| 图书馆 | 12 s | 中景固定 + 书架特写 |
| 教学楼 | 12 s | 走廊行走 POV |
| 体育场 | 15 s | 全景摇摄 + 跑道跟拍 |
| 校园道路 | 10 s | 地面行走视角 |
| 校园湖景 | 12 s | 固定 + 水面倒影特写 |
| 校园绿化 | 10 s | 浅景深特写 |
| 校园生活 | 20 s | 中景抓拍（需入镜者同意） |
| 校园夕阳 | 12 s | 固定远景延时 |
| 校园全景航拍 | 20 s | 高空环绕（需合规空域） |

拍摄要求：原生 1080p30 起（优先 4K30/60），单段 ≥5 s、10–30 s 最佳，
同一时段同一色温，避免逆光、长焦数码变焦和剧烈运动模糊；不要预先加字幕、转场和背景音乐。

## 7. 长期验收规则（所有 Agent 必须遵守）

1. 校园场景的产品验收、算法对比、渲染演示**只使用 HEBTU-Campus-V1**。
2. 算法迭代前后必须使用同一版本素材；不得随意替换验收素材。
3. 不得用低清视频冒充高清，不得用插值放大 / 锐化 / AI 补帧把低清标记为原生高清；
   720p 功能测试例外必须由负责人书面确认并记录在状态 JSON，不能默认当作产品展示素材。
4. 每次导出必须在验收记录中写明素材版本与各素材 SHA-256。
5. 新增素材必须经授权检查 + 画质检查 + 人工复核，三者缺一不可。
6. 原始素材只读，任何渲染输出写入 `renders/`，不得覆盖 `originals/`。
7. 未经负责人授权，不得外发素材、关键帧、音频或转写内容，不得送第三方模型。
8. 历史低清街景素材（`.tools/r00.2*`、`media_data_test/`）仅作回归与负向测试，不得作为产品展示。
9. HEBTU-Campus-V1 是校园基线，不是全部场景唯一测试集；后续仍需补充旅行、聚会、日常场景。
