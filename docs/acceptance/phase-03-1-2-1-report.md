# Phase 03.1.2.1 CoShot 阶段验收报告

2026-12-05（Asia/Shanghai）。整体 `PARTIAL`，待负责人验收。核心检测器和精确帧控制实验已交付。自然素材的完整单人两轮复核、自然验证计分和两项受限本地配置的前后哈希仍未验证。 [算法、数学模型与复跑命令](../algorithms/phase-03/coshot-03-1-2-1-implementation.md) · [下一阶段计划](../algorithms/phase-03/coshot-03-1-2-2-plan.md)

## 合成素材复现

在冻结清单、旧生成器源码、Phase 03.1.2.0 的独立重放证据和 Git 历史中核对配方。旧清单记录了 1.0 秒的第四路动态 `rgbtestsrc`，Git 历史没有该未跟踪文件的旧版本。锁定 FFmpeg 9.1 用记录参数重放得到 270 帧、9.0 秒、SHA-256 `a12e93288ede034bb37d0b7351a81321bfe5e4cba43065f14a787c203af4ebb3`。两次 `xfade` 的独立输出分别为 150 帧/5.0 秒和 240 帧/8.0 秒。滤镜内 `settb=AVTB`、从零开始的 PTS、`concat` 和输出 `-t 9.5` 保持一致。拼接输入已在 9.0 秒结束时，`-t` 无法提供剩余帧。

只把第四路时长改为 1.5 秒，独立生成的 285 帧、9.5 秒文件与冻结原件逐字节一致。两份文件的时基都是 `1/15360`，冻结原件最后一帧 PTS 为 `145408`，独立文件 SHA-256 为 `fbf69ce32fc81c6ad24bf3d14c0f8c2f27aa844616c79ae8e33521c6716731f4`。正确配方的末尾 15 帧解码指纹各不相同。270 帧与 285 帧版的公共帧范围内，解码指纹差异位于零基显示帧 261–269。第四路从拼接帧 240、PTS `122880` 开始，修正版配方记录该硬切。历史参考帧 255、冻结媒体、冻结清单、既有实验结果及 Phase 03.1.2.0 的正式状态均按原归档保留。

## 单人两轮标注

`SINGLE_ANNOTATOR_TWO_PASS` 使用一位 `ANNOTATOR_A`。先按独立任务包逐帧完成 PASS1，然后提交逐素材完整观看声明，连同原始 JSONL 一次性封存。PASS2 在 PASS1 封存之后发放，只含同一素材范围、源和索引哈希，不把 PASS1 观察带入任务包。两轮都校验行 ID、时间顺序和真实帧身份。两份封存都存在时才生成比较队列。复核逐项保存双方原始观察、保留或排除决定、理由及修订记录。未决定项、保留的不确定项和缺少完整覆盖的资料仍标为 `AI_ASSISTED_PROVISIONAL`。每次复核版本独立保存。历史标注和工具 schema 仍可使用。

入口为 `python -m coframe_evaluation.shot_dataset.single_annotator --root <session> ...`。`issue PASS1 <assignments.json>` 发放范围。完成观看后使用 `seal PASS1 <export.jsonl> <indexes> --viewed <asset IDs>`，换用空白工作表发放 PASS2，按同一方式封存。`compare` 输出差异和 SHA-256。`review <decisions.json>` 读取 `coframe.single-annotator-review/v1` 决定文件，要求 `ANNOTATOR_A` 逐项选择、排除或延期，并留下理由。两轮使用原 `shot-annotation/v1.1` 的帧记录。`inter_annotator_agreement` 为 `NOT_APPLICABLE`，测试中的审阅记录是明确的程序夹具。本阶段真实人员的两轮观看和复核状态为 `NOT_RUN`。

## 数据和来源隔离

三个训练来源与四个验证来源为独立原片。分别使用源作品标识、来源依赖组和文件 SHA-256 核对跨集碰撞。七部原件均由 Codex 获取，归档逐项保留作者、许可、下载 URL、取得 UTC 时间、字节数、校验值、视频流、精确显示索引与 PTS。六部符合来源页公开的 SHA-1，第七部巴黎原件归档实测 SHA-256 及取得回执。涉及人物的视频只用于本地画面边界分析，按来源许可署名。归档包括来源记录和索引，公开视频原件不随包分发。未访问盲测媒体或标签。

| 分组 | 作者与素材 | 许可 | 显示帧 |
| --- | --- | --- | ---: |
| 训练 | Rose Abrams，上海街道骑行 | CC BY 4.0 | 1,254 |
| 训练 | Foto: Jonn Leffmann / Wikipedia，Ystad 无人机慢动作 | CC BY 4.0 | 448 |
| 训练 | 美陆军 AFN Humphreys，Pfc. Sung Ho Kim，Collier 毕业典礼 | 美国公共领域 | 1,799 |
| 验证 | RuinDig / Yuki Uchida，东京滑板比赛 | CC BY 4.0 | 1,176 |
| 验证 | Grand Canyon NPS，大峡谷延时 | CC BY 2.0 | 431 |
| 验证 | Everwest / WikiPortraits，Sundance 媒体合辑 | CC BY 4.0 | 487 |
| 验证 | Chaosmop，巴黎旅行视频 | CC BY 4.0 | 235 |

许可依据和原件链接见 `source/evaluation/configs/coshot/public-sources.json` 与 `datasets/public-final/provenance.json`。Sundance 作品页附有人格权提示，允许的本地研究范围随来源入档。国家公园纪录片 *The Park is a Living Creature* 的原发布页要求逐件确认权属，未纳入。 [Sundance 作品页](https://commons.wikimedia.org/wiki/File:Compilation_footage_of_two_press_lines_at_a_film_festival.webm) · [NPS 使用说明](https://www.nps.gov/media/video/view.htm?id=64159CF3-155D-451F-67535B9016C8A22F)

合成数据为两个独立生成场景家族，每组 14 个控制件，未从对方原件剪辑或转码。包括普通、低对比、相似场景、闪光、持续曝光、遮挡、快运动、三帧短镜头、六帧 A→B→A、VFR、非零首 PTS、B 帧、片首片尾和溶解控制。精确参考包含硬切首新帧，以及用于识别渐变误报的构造场景。清单记录配方、输入 BGR 摘要、输出 90 帧的全部期望 PTS、时长、原件及索引摘要。双次生成的 28 个视频和索引均逐字节一致。

## 冻结训练和独立验证

八组预登记阈值仅在 14 个训练控制件上选择，按精确硬切 F1、较少 FP、网格顺序固定。选中第 2 号试验（零基），峰值阈值 2.8，状态阈值 4.6，变化覆盖 0.50，分割收益 0.7。配置摘要 `f1e415c52a648cd391f879ed30031d6bed54849e8a7ae470f5deb98d3cc9284d`。验证只使用已冻结的配置，验证复跑核对每个文件的检测和证据字节。下表为精确 PTS 的一对一硬切计分，100 ms 匹配在完整模型上结果相同。完整模型 24 个真阳性的 PTS、帧序号和微秒误差均为 0。

| 分组 / 变体 | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 合成训练，完整 | 12 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| 合成验证，完整 | 12 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| 合成验证，去除结构 | 10 | 0 | 2 | 1.000 | 0.833 | 0.909 |
| 合成验证，去除时间锚点 | 12 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| 合成验证，去除双侧验证 | 12 | 5 | 0 | 0.706 | 1.000 | 0.828 |

候选训练为 12 TP、15 FP、0 FN；候选验证为 12 TP、16 FP、0 FN，召回均为 1.000。候选误报分别为每分钟 21.23 和 22.64，最终硬切误报均为 0。训练 27 个候选中有 15 个未判为硬切（55.6%），验证为 28 个中 16 个（57.1%）。去除验证时间锚点后候选 FP 降为 4 个，说明当前新增锚点主要贡献待定诊断。样本只覆盖两组公式构造场景，精确分数限于这些控制件。

Windows 11（10.0.26300）、AMD Ryzen 9 8945HX（32 逻辑处理器）、Python 3.12.16、NumPy 2.5.5、OpenCV 5.1.0、FFmpeg 9.1。FFmpeg 解码和 OpenCV 均配置为单线程。每组 1,260 帧，Python 进程 CPU 用时训练 4.30 秒、验证 4.33 秒，端到端墙钟用时分别 5.29 和 5.41 秒，进程工作集峰值约 64.2 MiB 和 64.1 MiB。工作集为本进程生命周期高水位，FFmpeg 子进程内存和 CPU 单独计量尚未执行。逐素材另有解码、探测、摘要和缓存峰值记录。

## 自然素材与失败案例

- 七部原件严格 SDR 解码中，五部因色彩标签不全报告 `COLOUR_NORMALIZATION_UNPROVEN`。Sundance 和 Paris 两部完成严格输入核验。独立暂定色彩路线完成七部的精确解码和推理，保留路径及归一化差异。自然素材缺少完整覆盖，完整 F1、FP/min 和覆盖区间召回均未报告。
- Sundance 五处预先目视核查的硬切都精确命中。多报的帧 164 位于原先未覆核的时间段，事后查看 161–166 的相邻画面显示同一场地的可见切镜，仍待完整复核。Collier 片首帧 15 为黑场到全景的可见切换；片尾帧 1778–1784 附近逐渐转黑，逐帧 YAVG 从约 88 降到 16。两部仅有局部 `AI_ASSISTED_PROVISIONAL` 观察。 [Sundance 作品页](https://commons.wikimedia.org/wiki/File:Compilation_footage_of_two_press_lines_at_a_film_festival.webm) · [Collier 原发布页](https://www.dvidshub.net/video/1024846/collier-community-fitness-center-hosts-servicemember-graduation-ceremony)
- 东京滑板第 24 帧被探索模式判为硬切。相邻画面保持相同场地和构图，动作位置与姿态突然变化，暂列运动与剪辑竞争的失败候选。未使用未核实的区间做 FP 计分。 [东京滑板作品页](https://commons.wikimedia.org/wiki/File:Skateboarding-Street-World-Championship-Tokyo-Japan-2023-12-17_09322-09370.webm)
- 关闭结构时漏掉低对比和相似场景的帧 36。关闭双侧验证时，闪光帧 36/38、快速运动帧 1/5、溶解内帧 27 均成为硬切误报。完整流程对这些样本保留有区别的候选诊断。
- 物理截断 MP4 的测试在处理 39 帧后确认 `FFMPEG_NONZERO_EXIT`，仅发布故障审计，发布候选和硬切均为 0。另有重复帧身份、换源、缺前后文以及负首 PTS 的异常与边界测试。

## 回归、交付和验收状态

新旧生成器、标注协议、隔离、检测、PTS 和既有回归均有实际运行日志。Python 回归 344 项通过，33 项按无 MySQL 和盲测路径范围筛除，1 条 Starlette/httpx 弃用警告。Node 查看器回归通过。Ruff 格式和静态检查、mypy 109 个源码文件、文档追溯和 Git 空白检查均通过。本阶段无后端、数据库和 Android 源码变更。MySQL 8.x 专项与负责人手动验收为 `NOT_RUN`。

实际文件按 ZIP 的 `source/` 与 Git 审计的 `added` 列表交付。包括 `algorithms/src/coshot/`、`evaluation/configs/coshot/`、`evaluation/src/coframe_evaluation/coshot/`、CoShot 数据与单人标注工具、四个测试文件、数学模型、阶段报告、后续计划与打包脚本。既有文件变更限于合成生成器和 Python wheel 包登记。HEAD 与暂存区保持一致，已可读的受保护数据前后摘要完全相同。`.env` 与 `.env.test` 无读取授权，起止 SHA-256 未取得，Git 保护状态保留 `PARTIAL`。

```text
PHASE_03_1_2_1_STATUS=PARTIAL
SYNTHETIC_REPRODUCIBILITY=PASS
DATASET_PROVENANCE=PASS
SINGLE_ANNOTATOR_PROTOCOL=PASS
COSHOT_IMPLEMENTATION=PASS
TRAIN_EVALUATION=PASS
VALIDATION_EVALUATION=PARTIAL
PTS_IDENTITY=PASS
REGRESSION=PASS
GIT_PROTECTION=PARTIAL
EVIDENCE_PACKAGE=PASS
```

阶段 ZIP 包含训练、验证、消融、失败案例、精确索引、两次 Git 快照及逐文件 `SHA256SUMS.txt`。负责人的正式验收仍待签收。 [Phase 03.1.2.2 后续计划](../algorithms/phase-03/coshot-03-1-2-2-plan.md)
