# 参考文献与来源清单

## 1. 赛事官方与正式通知

1. 第二十届全国大学生软件创新大赛，`AI + 影像——移动摄影记录生活，随身剪辑辅助创作`，赛事官网公开题面接口：<https://www.swcontest.com.cn/api/competition/questions/a47898232adb48edbb0fcd3b48171155/bank>。状态 `Published`，访问 2026-11-30，已核实。
2. 第二十届全国大学生软件创新大赛官网：<https://www.swcontest.com.cn/>。2026-11-30 首页浏览器呈现空白，关键题面通过其公开前端/API 获取；报名与完整规则待负责人复核。
3. 示范性软件学院联盟、全国大学生软件创新大赛组织委员会，《关于举办第二十届全国大学生软件创新大赛的参赛通知》，2026-10-30，官网通知接口 <https://www.swcontest.com.cn/api/competition/competition_notices/3ecbb4eb0077464fbdfba2bbbefb31a0>。已下载 10 页 PDF 并读取。
4. 正式通知附件1—8，官网公开 ZIP：<https://staticfile.eduplus.net/athena/richText/2951f216ba31472fa9a603d8d7273cf1.zip>。已下载、解压并读取。本地路径、SHA-256、页码索引见[官方资料索引](official/README.md)。
5. 西安交通大学软件学院，《关于举办第二十届全国大学生软件创新大赛参赛通知》，2026-11-07，<https://se.xjtu.edu.cn/info/1100/4080.htm>。用于交叉核对。
6. 西北工业大学教务部，《关于组织参加第二十届全国大学生软件创新大赛报名工作的通知》，<https://jiaowu.nwpu.edu.cn/info/1160/30698.htm>。用于交叉核对并定位官网正式通知。
7. 大连理工大学软件学院官方入口：<https://ss.dlut.edu.cn/info/1371/35562.htm>。访问时发生 TLS/传输中断，未作为唯一来源。

## 2. 学术论文

以下 DOI 元数据于 2026-11-30 通过 Crossref 查询核实。本文只核验书目信息，没有声称复现论文实验。

1. N. J. Bryan, P. Smaragdis, G. J. Mysore, “Clustering and synchronizing multi-camera video via landmark cross-correlation,” *2012 IEEE International Conference on Acoustics, Speech and Signal Processing (ICASSP)*, 2012. DOI: [10.1109/ICASSP.2012.6288396](https://doi.org/10.1109/icassp.2012.6288396).
2. A. Wang, “An Industrial-Strength Audio Search Algorithm,” *Proceedings of the 4th International Conference on Music Information Retrieval (ISMIR)*, 2003. ISMIR archive: <https://ismir.net/conferences/ismir2003/>；论文镜像：<https://www.ee.columbia.edu/~dpwe/papers/Wang03-shazam.pdf>.
3. A. Sharghi, J. S. Laurel, B. Gong, “Query-Focused Video Summarization: Dataset, Evaluation, and a Memory Network Based Approach,” *CVPR 2017*. DOI: [10.1109/CVPR.2017.229](https://doi.org/10.1109/cvpr.2017.229).
4. A. Sharghi, B. Gong, M. Shah, “Query-Focused Extractive Video Summarization,” *ECCV 2016*, LNCS. DOI: [10.1007/978-3-319-46484-8_1](https://doi.org/10.1007/978-3-319-46484-8_1).
5. G. Wu, J. Lin, C. T. Silva, “IntentVizor: Towards Generic Query Guided Interactive Video Summarization,” *CVPR 2022*. DOI: [10.1109/CVPR52688.2022.01025](https://doi.org/10.1109/cvpr52688.2022.01025).
6. M. Gygli, H. Grabner, L. Van Gool, “Video Summarization by Learning Submodular Mixtures of Objectives,” *CVPR 2015*. DOI: [10.1109/CVPR.2015.7298928](https://doi.org/10.1109/cvpr.2015.7298928).
7. B. Mirzasoleiman, S. Jegelka, A. Krause, “Streaming Non-Monotone Submodular Maximization: Personalized Video Summarization on the Fly,” *AAAI 2018*. DOI: [10.1609/aaai.v32i1.11529](https://doi.org/10.1609/aaai.v32i1.11529).
8. S. Xiao, Z. Zhao, Z. Zhang, Z. Guan, D. Cai, “Query-Biased Self-Attentive Network for Query-Focused Video Summarization,” *IEEE Transactions on Image Processing*, 2020. DOI: [10.1109/TIP.2020.2985868](https://doi.org/10.1109/tip.2020.2985868).
9. E. Stoll, S. Breide, S. Göring, A. Raake, “Automatic Camera Selection, Shot Size, and Video Editing in Theater Multi-Camera Recordings,” *IEEE Access*, 2023. DOI: [10.1109/ACCESS.2023.3311256](https://doi.org/10.1109/access.2023.3311256).

## 3. 软件、标准与官方文档

1. FFmpeg, “FFmpeg License and Legal Considerations,” <https://ffmpeg.org/legal.html>。已核实基础为 LGPL 2.1+，启用 GPL 组件时变为 GPL；实际分发义务取决于构建。
2. FFmpeg Project, <https://github.com/FFmpeg/FFmpeg>。GitHub API 2026-11-30 核实：活跃，未归档，许可证字段 `NOASSERTION`；因此不能仅凭 GitHub 元数据确定许可证。
3. Breakthrough/PySceneDetect, <https://github.com/Breakthrough/PySceneDetect>，GitHub API 元数据为 BSD-3-Clause，最近推送 2026-11-30。
4. OpenCV, <https://github.com/opencv/opencv>，GitHub API 元数据为 Apache-2.0，最近推送 2026-11-30。
5. Google OR-Tools, <https://github.com/google/or-tools>，GitHub API 元数据为 Apache-2.0，最近推送 2026-11-30；官方文档 <https://developers.google.com/optimization/cp/cp_solver>。
6. NetworkX, <https://github.com/networkx/networkx>，PyPI 元数据为 BSD-3-Clause；PyPI 版本 3.7，要求 Python >=3.12。
7. Academy Software Foundation, OpenTimelineIO, <https://github.com/AcademySoftwareFoundation/OpenTimelineIO>，GitHub API 元数据为 Apache-2.0。
8. Zulko/MoviePy, <https://github.com/Zulko/moviepy>，GitHub API 元数据为 MIT。
9. soCzech/TransNetV2, <https://github.com/soCzech/TransNetV2>，GitHub API 元数据为 MIT；最近推送 2023-12-04，模型权重需另行审查。
10. k2-fsa/sherpa-onnx, <https://github.com/k2-fsa/sherpa-onnx>，GitHub API 元数据为 Apache-2.0，最近推送 2026-11-30；模型权重另行审查。
11. m-bain/WhisperX, <https://github.com/m-bain/whisperX>，GitHub API 元数据为 BSD-2-Clause；模型权重另行审查。
12. Android Developers, “Android Gradle plugin 9.5 release notes/compatibility,” <https://developer.android.com/build/releases/gradle-plugin>。已核实 Gradle 9.6.0、SDK Build Tools 36.0.0、JDK 17、最大 API 37（页面查询时）。
13. Android Developers, “Migrate to built-in Kotlin,” <https://developer.android.com/build/migrate-to-built-in-kotlin>。
14. Gradle, “Compatibility Matrix,” <https://docs.gradle.org/9.6.0/userguide/compatibility.html>。已核实 Gradle 运行需要 JVM 17—26，支持 Java 21 运行 Gradle。
15. Google Maven metadata：<https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/maven-metadata.xml>、<https://dl.google.com/dl/android/maven2/androidx/compose/compose-bom/maven-metadata.xml>、<https://dl.google.com/dl/android/maven2/androidx/camera/camera-core/maven-metadata.xml>、<https://dl.google.com/dl/android/maven2/androidx/media3/media3-transformer/maven-metadata.xml>。V1.1 已再次查询。
16. MySQL 8.4 Reference Manual：<https://dev.mysql.com/doc/refman/8.4/en/>。官方 release 页面在访问时出现 Technical Difficulties，精确 8.4 patch 支持状态记为 `NOT_VERIFIED`；Phase 01 先连接现有 MySQL 8.x 服务。
17. `uuid6` PyPI metadata：<https://pypi.org/project/uuid6/>。候选 2025.0.1，`requires_python >=3.9`，PyPI 分类 MIT；Phase 01 审原文并测试 UUIDv7。

## 4. Python 包元数据

以下版本/兼容信息查询自 PyPI JSON 元数据，访问日期 2026-11-30：

| 包 | 查询版本 | `requires_python` | 许可证字段 |
| --- | --- | --- | --- |
| FastAPI | 0.165.0 | >=3.11 | MIT |
| SQLAlchemy | 2.1.9 | >=3.11 | MIT |
| Alembic | 1.20.1 | >=3.10 | MIT |
| Pydantic | 2.14.4 | >=3.10 | MIT |
| NumPy | 2.5.5 | >=3.12 | BSD-3-Clause and others |
| SciPy | 1.18.1 | >=3.12 | BSD-3-Clause and bundled components |
| opencv-python | 5.1.0.95 | >=3.6 | Apache-2.0 |
| NetworkX | 3.7 | >=3.12, !=3.14.1 | BSD-3-Clause |
| OR-Tools | 9.15.6755 | >=3.9 | 包 metadata 未给单一 SPDX；仓库为 Apache-2.0，需完整审查 |
| pytest | 9.2.0 | >=3.10 | MIT |
| Uvicorn | 0.55.0 | >=3.11 | BSD-3-Clause |
| uuid6 | 2025.0.1 | >=3.9 | MIT（classifier） |

元数据兼容不等于组合测试通过。Phase 01 必须锁定传递依赖。

## 5. 产品公开页面

仅用于功能类别比较，不把页面未列出的能力判断为产品不存在：

1. CapCut：<https://www.capcut.com/>
2. GoPro Quik：<https://gopro.com/en/us/quik>
3. Apple Final Cut Pro：<https://www.apple.com/final-cut-pro/>
4. Adobe Premiere Pro multicamera editing：<https://helpx.adobe.com/premiere-pro/using/multicamera-editing.html>
5. Blackmagic DaVinci Resolve：<https://www.blackmagicdesign.com/products/davinciresolve/>
6. Google Photos Memories support：<https://support.google.com/photos/answer/6128839>
7. Descript：<https://www.descript.com/>

## 6. 未核实资料

- 第二十届完整竞赛报名须知/附件；
- 官方作品提交清单和格式限制；
- AI 辅助编程、原创/知识产权、开源及匿名评审完整条款；
- OPPO 能力清单是否为单独附件强制要求；
- 官方数值评分权重；
- FFmpeg 最终分发构建与 H.264/AAC 许可结论；
- 各候选模型权重和训练数据许可证；
- MySQL 8.4 当前精确 patch 支持状态（访问时官网异常）。
