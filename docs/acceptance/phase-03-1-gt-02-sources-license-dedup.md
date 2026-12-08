# GT-02 自然来源、许可与去重清单

2026-12-06 按补充授权核验 [GT-01-R1 原候选](phase-03-1-gt-01-r1-blind-candidates.md) 及替代来源。已冻结的 5 组沿用负责人汇总。7 组新候选可进入管理员复核，新增正式入集为 0。合成视频保留在独立控制集。

## 已下载版本与来源分组

每行各代表一个来源组。同一作品的重传、静音、缩放或裁剪沿用所在组。下面的分辨率是解码得到的方向，长度取媒体容器记录。实际供帧索引的 PTS、末帧持续时间、媒体和索引的完整 SHA-256，以及来源页修订、许可文本、发布者摘要和原件与转码关系均已登记。[验证记录](phase-03-1-gt-02-dataset-validation.json)

| 作品与作者 | 许可与实际版本 | 实测显示／帧数／长度 | 候选处理结果 |
| --- | --- | --- | --- |
| Fireworks，Atsme | CC BY-SA 3.0，VRT 2014062310008537，2014-06-16 横屏发布原件。现行竖裁属于同组，下载遇 429。[来源与版本历史](https://commons.wikimedia.org/wiki/File:Fireworks.webmhd.webm) | 1280×720／1,010／34.665 秒 | 提交复核，烟花与闪光内容覆盖待人工确认 |
| IISc Drive，L. Shyamal | CC0，自有作品发布原件，无音频流。[来源与许可](https://commons.wikimedia.org/wiki/File:IISc_drive_2024.webm) | 1280×720／2,567／85.566 秒 | 提交复核，校园素材 |
| Chapel of Memories，Tbryantku | CC BY-SA 4.0，自有作品官方 480p VP9 转码，跟随 Mississippi State 校园原件。[来源与许可](https://commons.wikimedia.org/wiki/File:Chapel_of_Memories.webm) | 854×480／1,146／38.245 秒 | 提交复核，校园素材 |
| Worsleys Track，Schwede66 | CC BY-SA 4.0，自有作品官方 480p VP9 转码，保留同场骑行分组。[来源与许可](https://commons.wikimedia.org/wiki/File:Worsleys_Track_248.webm) | 854×480／559／22.377 秒 | 提交复核，运动内容覆盖待人工确认 |
| 2 Weeks in Italy，DreamDuo Films | CC BY 3.0，Commons 许可复核与静音重传记录，对应官方 480p VP9，无音频流。[来源与版本历史](https://commons.wikimedia.org/wiki/File:2_Weeks_In_Italy_-_A_Cinematic_Travel_Film.webm) | 854×480／6,760／270.400 秒 | 提交复核，旅行剪辑作品，实际硬切／渐变待人工确认 |
| Boat trip，ErikaGuetti | CC0，自有作品发布原件。[来源与许可](https://commons.wikimedia.org/wiki/File:Boat_trip.webm) | 848×478／213／7.100 秒 | 提交复核，短旅行素材 |
| Water falls，Gvignesh493 | CC BY-SA 4.0，自有作品发布原件。[来源与许可](https://commons.wikimedia.org/wiki/File:Water_falls.webm) | 720×1280／268／8.946 秒 | 提交复核，发布原件为竖屏，拍摄端原生方向待证 |
| Moravia，Danny Rest | CC BY 3.0，版本已绑定官方 480p VP9；来源页署名配乐为 Audionautix 的 Second Nature，发行方提供署名许可。[作品及配乐署名](https://commons.wikimedia.org/wiki/File:MORAVIA_-_CZECH_REPUBLIC_-_4K_TRAVEL_VIDEO.webm) · [配乐许可](https://audionautix.com/faqs.php) | 854×480／1,748／60.287 秒 | `HOLD`，两项 pHash 疑似内容重叠待复核 |
| Rotunda and Lawn Foggy Sunrise，JuxtaposedJacob | CC0，自有作品方形延时发布原件，无音频流。[来源与许可](https://commons.wikimedia.org/wiki/File:Rotunda-And-Lawn-Foggy-Sunrise-Timelapse.webm) | 1080×1080／967／32.233 秒 | 备选，延时拍摄的使用范围待负责人确认 |

发布原件按照 Commons 对应版本的字节数和 SHA-1 核对，再计算本地 SHA-256。四个官方转码核查发布者转码目录、交付字节、文件本地 SHA-256、父版本发布时刻和父版本 SHA-1。转码目录未提供转码文件的独立发布摘要，保留交付 URL 和本地摘要。拟冻结的媒体必须是入账的实际文件，替换原件或媒体变更后重新核查。已保存 12 份 Commons 发布元数据、11 份来源页修订及 5 份 Creative Commons 法律文本。Rotunda 来源页修订请求返回 429，发布元数据可查。[隔离快照索引](../../.tools/phase-03-1-gt-02/candidate-quarantine/provenance/page-rights-snapshots.json)

## 未下载与排除原因

| 来源 | 结果 |
| --- | --- |
| LMU Campus Tour，Elsa Ban | 创作者当时自述未成年，未能确认涉及未成年人的画面和所附音乐权利，未下载。[作品页](https://commons.wikimedia.org/wiki/File:Loyola_Marymount_University_(LMU)_Campus_Tour!.webm) |
| Tec de Monterrey 学生活动，Daniel Ulacia 等 | 学生出镜授权及嵌入作品、音乐权利未充分佐证。首映、初稿和剪辑沿用一个来源组，未下载。[作品页](https://commons.wikimedia.org/wiki/File:Tec-de-monterrey-student-activities-in-wikimedia.webm) |
| Glacier National Park，NPS | 美国职务作品声明可追溯。Commons 更新版有附加音频，拟用地区及额外内容的权利证据不足，未下载。[NPS 原发布](https://www.nps.gov/media/video/view.htm?id=FF7EB6E0-155D-451F-67E65297CCD94069) · [Commons 版本](https://commons.wikimedia.org/wiki/File:%28GNP%29_A_Hope_For_Future_Generations.webm) |
| 五个未成功的 Wikimedia 版本 | Italy 和 Moravia 原件、Fireworks 竖裁返回 HTTP 429。Chapel 与 Worsleys 原件传输不完整且重试返回 429，残件隔离且未解码。 |
| ESO 备选发布项 | 元数据方向经公开页面筛查；直连遇证书链或撤销检查失败，未下载。 |

## 媒体安全与去重

- 对实际下载文件复核签名、长度与两次 SHA-256。使用项目锁定的 FFmpeg/FFprobe。在隔离目录内按固定参数、文件协议及 demuxer/视频格式白名单运行，Windows Job 限制 1,024 MiB、最多两进程，单命令最长 150 秒，限制线程及输出。FFmpeg 完整静态依赖核查仍为 `OPEN/BLOCKED`。
- 68 份可读比对参考包括原非盲 train 30、validation 11、真实补充验证 10、合成控制 8，以及 `public-sources.json` 与 `competition-public.json` 指定的历史调参 train 4、validation 5。Paris 早期配置记录的 SHA-1 与实际调参版本不同，本轮按当次 acquisition 记录的 URL、SHA-1 和 SHA-256 复核实际使用文件。核查范围限指定清单、已识别的派生关系和可验证字节。
- 对每份候选实际计算 SHA-256，并核对可归一化来源标识。对近重复按真实 PTS 约每 0.5 秒取帧，使用正向、镜像及中心裁剪的 pHash。连续 5 个对齐样本汉明距离均 ≤8 时标疑似，同时尝试两种 2 倍步幅。9 份候选对登记参考无精确重复，候选之间无近重复命中，Moravia 对训练 `pub-blender-tears-of-steel` 及补充验证 `pub-commons-hoian-market` 各有一项疑似命中，暂不进入本轮提交复核的 7 组。[去重明细](../../.tools/phase-03-1-gt-02/candidate-quarantine/dedup/results.json)
- 已有冻结盲测仍待单独授权的数据管理员做跨集合去重。资料仅回传结论与允许披露的计数。

## 覆盖与准入状态

9 份实际文件均为 WebM，7 横、1 竖、1 方。逐帧源 PTS 时间基均为 1/1000，实际帧间隔与固定帧率量化一致。VFR 与拍摄端原生竖屏保持缺证据。来源页可定位校园、旅行、烟花与运动素材，授权人工需完整观看后确认硬切、渐变、无切点、快速运动、闪光、曝光变化和遮挡，再核查来源组覆盖。候选资格、冻结和已有盲测跨集合去重仍以负责人和管理员的实际回执为准。
