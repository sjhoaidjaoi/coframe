# HEBTU-Campus-V1 — 河北师范大学校园实景高清标准素材库 V1

- 登记文件：`media_data/acceptance/HEBTU-Campus-V1/manifest.json`
- 画质报告：`media_data/acceptance/HEBTU-Campus-V1/quality-report.json`
- 使用说明：`media_data/acceptance/HEBTU-Campus-V1/README.md`
- 检测工具：`tools/media-quality-check.mjs`
- 建立日期：2026-12-11（R00.2.5-T02，任务 A）

## 1. 结论先行

| 项目 | 结论 |
| --- | --- |
| 素材库状态 | **DATASET_BLOCKED** |
| 已入库素材 | 0 段 |
| 合格（授权 + 画质 + 人工复核）素材 | 0 段 |
| 真实视频总时长 | 0 秒 |
| 候选来源登记 | 5 条（全部 `UNKNOWN` 授权、未下载） |
| 是否达到验收标准 | **否**（要求 ≥8 段、≥90 秒、全部授权明确） |
| 高清成片 E-01..E-05 | **BLOCKED**（无合法素材，未生成，禁止用旧低清素材冒充） |

原因有两条，都必须如实记录：

1. 仓库与 `media_data/` 内没有任何河北师范大学原始素材文件；负责人提供的 5 条候选均为
   商业素材库或第三方上传视频，授权状态未知且未购买、未下载。
2. 本机本次开发期间**没有可用外网**：`http://127.0.0.1:7688` HTTP 代理拒绝连接
   （`ECONNREFUSED`），访问 vjshi 页面直接失败。因此无法核实候选授权、无法下载、也无法搜索新的合法来源。

没有伪造任何下载成功、授权记录或素材参数。

## 2. 候选素材（真实链接，未获取）

| 编号 | 名称 | 来源 | 链接 | 页面标注 | 授权 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| HEBTU-C1 | 河北师范大学航拍 | vjshi.com | https://www.vjshi.com/watch/10662536.html | 4K / 60fps / 118Mbps / ~1.6GB | UNKNOWN，需购买 | 未下载 |
| HEBTU-C2 | 石家庄河北师大新校区 4K 航拍 | vjshi.com | https://www.vjshi.com/watch/8463882.html | 4K / 50Mbps / ~3.2GB | UNKNOWN，需购买 | 未下载 |
| HEBTU-C3 | 石家庄河北师大新校区 4K 航拍 | vjshi.com | https://www.vjshi.com/watch/8463913.html | 3840x2160 / 60fps / 50Mbps / ~2GB | UNKNOWN，需购买 | 未下载 |
| HEBTU-C4 | 120 周年校庆宣传片《百廿学府 青春师大》 | YouTube / 官网入口 | https://www.youtube.com/watch?v=hxUkWy0lTuY ; https://www.hebtu.edu.cn/a/xxgk/xxbz/index.html | 未知 | UNKNOWN | 仅可作人工参考（授权未定） |
| HEBTU-C5 | 2025 级新生报到现场 | YouTube | https://www.youtube.com/watch?v=vQntqwn4qRE | 未知 | UNKNOWN（且含人像，需隐私复核） | 未下载 |

补充说明（写清楚，避免误导）：

- vjshi 是**商业素材交易站**，页面公开可见不等于可以免费下载或二次剪辑；下载需购买或订阅。
- 宣传片是**已完成成片**（含调色、音乐、字幕、剪辑点），即使授权也不能当作"原始未经剪辑素材"使用；
  纳入测试集、抽帧、发布衍生成片或送第三方模型前必须单独确认授权。
- YouTube 上的第三方上传，上传者身份、素材归属、授权都没有核实；画面中出现的学生属于个人信息，
  复用前需要额外隐私审查。
- 以上 5 条全部 `includedInLibrary: false`；在取得书面授权并下载真实文件前，不得作为验收素材。

## 3. 还需要负责人做的事

1. **采购决策**：C1–C3 是否购买（需负责人批准费用），购买后把订单号与许可条款写入 manifest。
2. **官方授权**：向河北师范大学融媒体中心 / 宣传部申请原始素材，授权范围需覆盖：本地测试剪辑、
   二次剪辑、公开展示、竞赛使用；如不允许再分发，务必明确写"不得上传 GitHub"。
3. **自采素材**（最快且授权最干净）：按第 6 节清单实拍。
4. 提供任一合法素材后，执行第 5 节流程即可把状态推进到 `PASS`，随后才能补做 E-01..E-05 成片。

## 4. 素材清单字段（入库必填）

`asset_id`、`name`、`originalFileName`、`source`、`sourceUrl`、`author`、`school`、`campus`、
`scene`、`width`、`height`、`fps`、`durationSeconds`、`bitrateBps`、`videoCodec`、`audioCodec`、
`sizeBytes`、`sha256`、`copyright`、`licenseStatus`，以及六项授权布尔值：
`localTestingAllowed`、`derivativeEditingAllowed`、`publicDisplayAllowed`、
`competitionUseAllowed`、`redistributionAllowed`、`thirdPartyModelAllowed`；
外加 `qualityReview.result / reviewer / reviewedAt` 与 `includedInLibrary`。
未知项写 `UNKNOWN`，不得猜测。

## 5. 入库与复现流程

```powershell
cd C:\Users\wangiii\Desktop\coframe
# 1) 原始文件放入 originals/（文件只读，渲染不得覆盖）
# 2) 在 manifest.json 的 assets[] 补记录
# 3) 画质检测
$env:NODE_PATH="$PWD\node_modules"
node tools\media-quality-check.mjs --previews
# 4) 人工逐段观看，回填 qualityReview，修改 libraryState
# 5) 校验没有媒体文件被误加进 Git
git add -n media_data
```

`git add -n media_data` 只应列出 `manifest.json` / `quality-report.json` / `README.md`；
出现任何 `.mp4`、`.mov`、`.jpg` 都说明 `.gitignore` 规则被破坏，必须停止提交。

`.gitignore` 规则（第 37–50 行）：`media_data/*` 全忽略，再用 `!` 逐级放行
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
3. 不得用低清视频冒充高清，不得用插值放大 / 锐化 / AI 补帧把低清标记为原生高清。
4. 每次导出必须在验收记录中写明素材版本与各素材 SHA-256。
5. 新增素材必须经授权检查 + 画质检查 + 人工复核，三者缺一不可。
6. 原始素材只读，任何渲染输出写入 `renders/`，不得覆盖 `originals/`。
7. 未经负责人授权，不得外发素材、关键帧、音频或转写内容，不得送第三方模型。
8. 历史低清街景素材（`.tools/r00.2*`、`media_data_test/`）仅作回归与负向测试，不得作为产品展示。
9. HEBTU-Campus-V1 是校园基线，不是全部场景唯一测试集；后续仍需补充旅行、聚会、日常场景。
