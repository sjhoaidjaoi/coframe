# HEBTU-Campus-V1（河北师范大学校园实景高清标准素材库 V1）

本目录是 CoFrame 校园场景的**唯一固定人工验收 / 算法对比 / 渲染 / 演示素材库**。
当前状态：**DATASET_BLOCKED** —— 负责人已提供 5 份真实校园原件（共 389.26 s），但全部低于 1920×1080
（4 份 1280×720、1 份 960×544），其中 3 份带第三方抖音水印，因此 0/8 段正式入库；授权仅限本地功能测试。
五份 720p 本地验收成片已生成于 `renders/`，状态 `PENDING_MANUAL`，不作为产品级展示素材。
权威说明与授权结论见 [docs/acceptance/HEBTU-Campus-V1.md](../../../docs/acceptance/HEBTU-Campus-V1.md)。

## 目录约定

| 目录 | 内容 | 是否入库 |
| --- | --- | --- |
| `originals/` | 真实原始高清素材（只读，任何渲染不得覆盖） | 否（`.gitignore` 忽略；除非取得再分发许可） |
| `proxies/` | 预览用代理视频，必须可回溯到 originals | 否 |
| `references/` | 合法可用的参考成片（人工对比用） | 否 |
| `renders/` | 各阶段真实导出的验收成片 | 否 |
| `previews/` | 关键帧、缩略图 | 否（人像/隐私未复核前不得公开） |
| `manifest.json` | 素材与候选登记、授权矩阵、拍摄清单 | 是 |
| `quality-report.json` | 画质检测结果（脚本生成） | 是 |
| `README.md` | 本文件 | 是 |

`.gitignore` 只放行上面三个文件；`originals/`、`renders/`、`previews/` 内的任何视频/图片都不会被提交，
`git add -n media_data` 只会命中这三个文件。

## 新素材入库流程（缺一不可）

1. 把原始文件放进 `originals/`，文件名即 `asset_id`（小写、连字符、不含个人信息）。
2. 在 `manifest.json` 的 `assets[]` 里补一条记录，字段见 `docs/acceptance/HEBTU-Campus-V1.md` 第 4 节；
   `licenseStatus`、`copyright`、二次剪辑/公开展示/竞赛/再分发/第三方模型六项授权必须逐项写明，
   拿不到就写 `UNKNOWN` 并保持 `includedInLibrary: false`。
3. 跑画质检测（见下），把 `quality-report.json` 一起更新。
4. **人工逐段观看**，在 `manifest.json` 里把该素材的 `qualityReview.result` 改为 `PASS` 并写明复核人；
   脚本的 `PASS_CANDIDATE` 不等于入库。
5. `libraryState` 从 `DATASET_BLOCKED` 改为 `PASS` 的前提：≥8 段、总时长 ≥90 秒、全部人工复核通过、
   全部授权项明确。

## 画质检测

```powershell
cd C:\Users\wangiii\Desktop\coframe
$env:NODE_PATH="$PWD\node_modules"
node tools\media-quality-check.mjs                 # 写入 quality-report.json
node tools\media-quality-check.mjs --previews      # 额外抽 4 张关键帧到 previews/
node tools\media-quality-check.mjs --strict        # 素材不足或存在 FAILED 时退出码 1
```

脚本使用仓库自带 FFmpeg（`.tools/ffmpeg/9.1/bin`），做法：`ffprobe` 全字段探测 → 全片解码查错误
→ `blackdetect` / `freezedetect` / `blurdetect` 量测 → SHA-256 → 可选关键帧。判定分三档：

- `FAILED`：分辨率 / 帧率 / 时长 / 解码硬性不达标。
- `REVIEW_REQUIRED`：存在黑帧、冻结帧或模糊指标异常，必须人眼复核。
- `PASS_CANDIDATE`：自动指标全部正常，仍需人工观看。

模糊度只取 `blurdetect` 中位数做筛子，不作质量结论——运动镜头、夜景、浅景深都会拉高分数，
最终以关键帧和人工观看为准。

## 已收到的原件（2026-12-11，负责人提供）

| asset_id | 时长 | 分辨率 | 编码 | 水印 | 自动结论 |
| --- | --- | --- | --- | --- | --- |
| `2121391a…` | 64.2 s | 1280×720 | HEVC 30fps | 无 | FAILED（<1080p） |
| `199b7549…` | 46.23 s | 1280×720 | HEVC 30fps | 抖音转发层 | FAILED（<1080p + 水印） |
| `4955d0b9…` | 24.63 s | 1280×720 | HEVC 30fps | 抖音转发层 | FAILED（<1080p + 水印） |
| `55062ae5…` | 81.63 s | 1280×720 | HEVC 30fps | 抖音转发层（飞行与镜头） | FAILED（<1080p + 水印） |
| `68d62135…` | 172.57 s | 960×544 | HEVC 30fps | 无 | FAILED（<1080p） |

完整 SHA-256、场景判读和逐项授权见 `manifest.json` 的 `originals[]` 与 `quality-report.json`。
只有无 watermark 的两份（`2121391a…`、`68d62135…`）被用于本地验收渲染，且仍受 720p/544p 限制。

## 历史候选来源（未下载、未授权、不得使用）

`manifest.json` 的 `candidates[]` 是上一轮素材阻塞时登记的历史线索（vjshi 商业库 3 条、YouTube 宣传片、
新生报到视频），全部 `UNKNOWN` 授权、未下载。要变成真实素材，必须：
购买/获得书面授权 → 下载原始文件 → 记录订单或许可链接 → 走上面的入库流程。
公开页面存在不等于获得剪辑、再分发或第三方模型使用权。

## 自拍采集建议

见 `docs/acceptance/HEBTU-Campus-V1.md` 第 6 节：12 类景别 + 10 类镜头运动，手机 1080p30 起拍，
同一时段同一色调，避免逆光和长焦数码变焦。
