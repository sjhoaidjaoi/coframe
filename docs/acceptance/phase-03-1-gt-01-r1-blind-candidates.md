# GT-01-R1 自然盲测来源候选

日期为 2026-12-06。按至少 12 个独立自然真实来源组准备。已有 5 组为负责人提供的汇总口径，本轮新增 7 个候选组，获准入集数量为 0。本轮只核对公开来源页和许可记录，候选文件下载、逐帧复核、媒体摘要、跨集合去重和 VFR 检验均为 `NOT_RUN`。

## 七个候选组

| 候选来源组 | 原作品与许可证明 | 派生关系和入组前核实 | 拟覆盖 |
| --- | --- | --- | --- |
| `cand-lmu-elsaban-2017` | Elsa Ban，Loyola Marymount University Campus Tour，2017，YouTube `7VG3YVIeAPg`。Commons 记录 CC BY 3.0 和历史 YouTube 许可复核。[来源页](https://commons.wikimedia.org/wiki/File:Loyola_Marymount_University_(LMU)_Campus_Tour!.webm) | Commons WebM 与 YouTube 原发布均归本组。核对内嵌音乐、校园人物和署名范围。 | 校园导览，横屏，有切点候选 |
| `cand-tec-ulacia-2015` | Daniel Ulacia 等，Tec de Monterrey 学生活动，2015，Commons 记录 CC BY-SA 4.0、作者名单和两次发布。[来源页](https://commons.wikimedia.org/wiki/File:Tec-de-monterrey-student-activities-in-wikimedia.webm) | 首映版、修订版、字幕、Commons 转码同组。相关首映录像如果含同段画面也归同组。核对片内借用内容与人物使用范围。 | 校园活动，横屏，硬切与渐变复核候选 |
| `cand-dreamduo-italy-2020` | DreamDuo Films，Two Weeks In Italy，2020。Commons 记录复核者 RP88 于 2021-08-10 确认 CC BY 3.0。[来源及修订记录](https://commons.wikimedia.org/wiki/File:2_Weeks_In_Italy_-_A_Cinematic_Travel_Film.webm) | 现存 Commons 版本为静音衍生件，原 YouTube 视频及旧上传归同组。保留静音变更历史，使用前核对画面授权及音轨状态。 | 旅行街景与山景，横屏，硬切、渐变和运动候选 |
| `cand-dannyrest-moravia-2018` | Danny Rest，Moravia，2018，YouTube `8_PkTScttgM`。Commons 记录 2020-12-22 复核 CC BY 3.0。[来源与许可记录](https://commons.wikimedia.org/w/index.php?title=File:MORAVIA_-_CZECH_REPUBLIC_-_4K_TRAVEL_VIDEO.webm&oldid=1206897759) | 发布原版、Commons 1080p 版及同拍摄段的其它版归同组。片页列出 Audionautix 配乐，入集前单独核实音轨许可或登记合规静音衍生件。 | 旅行，横屏，有切点候选 |
| `cand-nps-glacier-future-2015` | 美国国家公园管理局，Glacier National Park 的 A Hope for Future Generations，2015。Commons 标注美国联邦职务作品、公有领域标识，并指向 NPS 原始作品。[NPS 作品](https://www.nps.gov/media/video/view.htm?id=FF7EB6E0-155D-451F-67E65297CCD94069) · [Commons 权利记录](https://commons.wikimedia.org/wiki/File:(GNP)_A_Hope_For_Future_Generations.webm) | NPS 原作品、Commons 有声替换版和平台转码同组。学术使用前核对地区适用性、受访人物与片内第三方内容。 | 旅行与自然场景，横屏，多镜头、渐变候选 |
| `cand-atsme-fireworks-2014` | Atsme，独立拍摄美国烟花。Commons 公示 CC BY-SA 3.0，并记载 VRT 授权票据 `2014062310008537`。[来源、许可及版本历史](https://commons.wikimedia.org/wiki/File:Fireworks.webmhd.webm) | 1280×720 原发布与 410×720 竖裁版同组，后者标注为自然素材衍生件。优先核对原件 PTS。冻结样本属性按实际版本登记。 | 闪光与曝光负例，竖屏衍生候选，无切点候选 |
| `cand-schwede-worsleys-2014` | Schwede66，Worsleys Track 248，2014。Commons 自有作品声明及 CC BY-SA 4.0。[来源页](https://commons.wikimedia.org/wiki/File:Worsleys_Track_248.webm) | 同一骑行、同机连拍、剪辑和转码同组，入集前核对与相关试拍的重叠及可识别人物使用范围。 | 户外运动、横屏、快速运动和无切点候选 |

上述场景、切点类型和无切点属性均为挑选方向。正式名单应同时保留有切点自然视频和无切点难负样本。优先核实 LMU、Tec、Italy 和 Glacier 提供多镜头素材。若渐变、原生竖屏或 VFR 覆盖不足，由负责人新增或替换为已获许可的手机原件，例如独立校园活动录像。竖裁版只能贡献派生竖屏，容器名和帧率字段只作为线索。

## 授权后的验收顺序

1. 数据管理员固定每组的作品 ID、作者、拍摄事件、发布 ID、来源页永久版本、原始下载 URL、许可文本与适用范围。保存许可页快照和摘要。对涉及第三方音乐、片段、参与者和识别性信息的素材另核授权。版本、裁剪、转码、静音、字幕及原始片段用有向派生关系登记。共享底层拍摄段的作品按同一组处理。许可无法证明时移除相应候选，补齐独立组后再计数。
2. 对获准的新来源在隔离区计算原文件 SHA-256、大小和规范化源 ID。对照各 split 以及曾用于调参、评分、人工分析或预测复盘的素材保管清单。由有授权的保管人对冻结 blind 比较，只返回去重结论和必要的组级冲突；开发人员继续只接收获准公开的汇总。
3. 在同一隔离区按显示方向解码，以源 PTS 每 0.5 秒取帧并计算 64 位感知哈希。对整画面及中心裁剪版本做时间序列对齐，处理起点偏移、缩放、裁剪、镜像和轻微变速。连续至少 5 个采样帧汉明距离不大于 8 的匹配进入人工复核，短于 2.5 秒的共同片段改用逐帧复核。阈值用于召回候选，由授权人员核实共享源帧，记录命中区间、处理决定和理由。对片头、片尾、Logo 和静态画面单独复核。任何匹配疑点未解除前保持隔离。
4. 用锁定工具记录逐帧 PTS、源时间基、显示方向、像素大小和呈现间隔。先排除有理数时间基舍入造成的间隔交替，再判定 VFR。记录原始文件及所有派生件哈希和源索引摘要。由授权标注人员核实真实硬切、渐变、闪光和无切点覆盖，先冻结媒体分组及协议，再独立标注和仲裁，最后按负责人授权运行冻结算法。

`BLIND_TEST_ACCESS=NOT_GRANTED`
