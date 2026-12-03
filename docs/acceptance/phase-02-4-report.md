# CoFrame Phase 02.4 异步媒体任务验收报告

| 门禁 | 状态 |
| --- | --- |
| Phase 02.3 负责人验收及独立归档 | PASS，提交 b12c217 |
| Phase 02.4 工程实现 | PASS，123 项 Python/MySQL、5 项 Android JVM、构建、Lint、四域复核与静态检查通过 |
| Phase 02.4 最终兼容性 | PASS_WITH_APPROVED_SCOPE，公开真实素材与受控衍生件适用已批准范围，1080p 异步横竖两种输出已实测 |
| 负责人 Phase 02.4 验收 | PASS，A/B、Worker、既有及最终六部成片通过，最终播放 28/28 项 |
| 真实手机兼容性 | 原生手机 MOV/HDR/无音轨/1080p 录像为 NOT_COVERED，安排在 Phase 12 |
| HDR 渲染 | 明确不支持 |
| Phase 02.4 与 Phase 02 整体验收 | PASS，2026-12-03，书面确认和范围批准已归档 |
| Phase 03 | 前置 PASS，READY_FOR_OWNER_AUTHORIZATION |

## 1. Phase 02.3 归档

`b12c217 Archive Phase 02.3 edit rendering engine and owner acceptance` 单独保存裁剪、渲染及负责人正式验收。C 的竖屏成片中横屏画面上下补边。两份 9 条记录的早期快照原样保留，随后首次编码性能实验新增第 10 条。归档 CLI 复核为 10 条记录（8 条成功、2 条历史失败），缺失、无效、未授权和孤立文件均为 0。归档 Python 与真实 MySQL 113 项通过。完整日志和独立一致性证据留在 `.tools/phase-02-3-acceptance/`。[Phase 02.3 归档报告](phase-02-3-report.md)

## 2. 架构、契约和状态

MySQL 8.0.46 迁移 `0005_phase024` 新增 `media_tasks`、`media_task_events`、`media_task_dependencies`。升级前创建私有非空 SQL 备份，升级和 `alembic check` 退出 0。迁移前后全库既有计数相同（13 条原件、35 条派生对象、8 个剪辑计划、10 条渲染、22 条映射、5 条 Worker 心跳）。第 5 节统计指定验收域。

`coframe.media-task/v1` 支持 MEDIA_IMPORT、THUMBNAIL_GENERATION、PROXY_GENERATION、EDIT_RENDER、MEDIA_VALIDATION。时间点提帧复用缩略图 Profile。独立 Worker 调用已有导入、探测、派生、裁剪和完整解码。CLI 保留原同步入口。

| 状态 | 下一步 |
| --- | --- |
| QUEUED、RETRY_WAIT | 可领取、可直接取消，前置失败时进入 FAILED |
| RUNNING | 处理、验证、开始取消，或按失败分类结束 |
| VALIDATING | 复核、成功持久化、开始取消，或按失败分类结束 |
| CANCELLING | 停止处理并清理，进入 CANCELLED |
| CANCELLED、SUCCEEDED、FAILED | 终态。相同幂等身份返回原记录 |

队列使用 READ COMMITTED 和 FOR UPDATE SKIP LOCKED。领取使用短事务，FFmpeg 在领取事务提交后执行。当前 Worker、递增尝试号和未过期租约共同约束最终发布。取消和成功按任务行锁决定，结果和成功事件同事务提交。文件发布前写本机日志，崩溃或提交失败后根据 DB 引用清理本次尝试的临时文件和确认的孤立链接。恢复从头执行当前任务。历史同步孤立文件走原一致性入口。

幂等覆盖域、契约、规范化参数、依赖、源摘要、授权引用、Profile 和引擎/工具链版本。前置任务只能引用已有同域记录且不可变，因此不会形成环。重复的前置折叠，失败或取消传播到等待后继。执行开始和发布复核前置及源授权。[ADR-011](../adr/011-phase-024-mysql-task-queue.md)

## 3. 资源与进度

每 Worker 同时执行 1 个任务，同一媒体根串行执行重型媒体操作。等待存储锁时继续续租、检查取消和任务时间上限。默认容量 100、每任务 2 个 FFmpeg 线程、最多 16 个不同源、任务时限 1800 秒。导入按源大小检查空间。派生和渲染按文件上限、配额、磁盘余量计算输出预算，引擎使用固定字节上限并在发布前验证。实际编码大小随内容变化。

事件包括等待、源验证、FFmpeg、输出验证、原子文件发布、MySQL 持久化和完成。真实 60 秒成片根据 FFmpeg 输出时间采到 3、7、9、13 一直到 92%，随后执行完整性检查，成功事务记录 100%。缓存复用及无法可靠推算的阶段仅报告实际阶段。重试按不同尝试记录，失败和取消不会留下成功任务结果。

## 4. 隔离故障验证

| 实验 | 结果 |
| --- | --- |
| G 运行中取消 | 真实 FFmpeg 已写出暂存文件。取消到 Worker 退出实测 1.109 秒，子进程退出，状态 CANCELLED，暂存清理 |
| H 强制终止 | 已挂接的 FFmpeg 随专用 Worker 退出。另一 Worker 观察租约过期并在第 2 次尝试成功，终止到恢复成功实测 8.312 秒 |
| I 临时失败 | 缩略图文件链接后注入事务提交失败，观察 RETRY_WAIT、2 秒退避、孤立文件清理及第 2 次成功 |
| J 永久失败 | 超范围缩略图时间点只尝试一次，错误码 THUMBNAIL_TIME_OUTSIDE_VIDEO |
| K 旧执行者 | 实际 MySQL 拒绝过期或不匹配的代数及 Worker ID，续租与发布共用持有条件 |
| L 授权 | 跨域请求拒绝，排队到期后不启动，执行中到期后停止子进程，结果查询和缓存复用拒绝失效授权 |
| 超时和重试上限 | 实际 FFmpeg 超时后退出。达到最大重试次数后进入 FAILED 并保留记录 |
| 原件保护 | 故障及删除补偿使用隔离合成样本，真实原件 7/7 SHA-256 不变 |

取消、崩溃和超时测试在真实 FFmpeg 的隔离测试命令中降低读取速率，以便观察进程。运行授权按当前清单、源状态及已登记截止时间检查。项目级撤回传播、到期批量删除及跨设备副本处置留待 Phase 08。Linux 和 Windows 进程启动与 Job Object 挂接之间的故障窗口未实测。

## 5. 真实素材与兼容性

验收域为 `phase-02-1-real-acceptance-20261202`。授权 manifest 的 9 个条目明确内研许可、拍摄者同意与参与者同意，按 SHA-256 去重后为 7 个原件。适用项目研发及赛事结束后 30 天或撤回时立即停止的保留策略。复核当天清单仍有效，7 条资产均无单独登记的 UTC 截止值。

| 用例 | 最终任务 ID | 结果 |
| --- | --- | --- |
| A 时间点缩略图 | 01a23693-1f0f-7ade-b530-8bf0ab3a656d | 新生成，详情 HTTP 200 |
| B Proxy 360 | 01a2368f-c825-7e94-ac00-c71b9d7b6a49 | 首轮 Worker 复用代理，最终轮重复提交命中任务 |
| C 三设备混合 | 01a23693-1f41-7966-86b6-dea3d810e82f | 新编码 13 秒、390 帧及 3 条来源映射 |
| D 并发其他素材 | 01a23693-1f57-70d9-8a05-21c4e050f528、01a23693-1f69-78b8-a5fe-2cf85f423a51 | 最终轮均首试成功 |
| E 幂等 | 与 A 共用 ID | HTTP 和 CLI 均返回同一任务与结果 |
| F 等待取消 | 01a23693-1ed6-7608-9f5d-65d4bc3fb535 | CANCELLED，尝试 0，无结果 |
| 成片完整验证 | 01a23693-648b-7f16-8a52-f6728182254a | 成功 |
| 长视频成片 | 01a23693-6d6e-73e7-b8f3-8db25cafcbf3 | 约 61.46 秒原件生成 60 秒、1800 帧 |

负责人 A/B 验收前的工程快照有 15 条任务（13 成功、2 等待取消、0 终态失败）。首轮存储锁竞争曾引发一次重试，保留该事件，最终轮在等待存储锁时续租和检查取消，D 项均首试成功。彼时派生记录为 35→38→41，渲染记录为 10→12→14，其中 12 成功、2 条 Phase 02.3 历史失败。渲染缺失、无效、未授权及孤立项、悬挂的过期任务均为 0。A/B 手测后另有 17 条任务及 42 个派生对象的快照，见第 8 节及最终报告。

回环 API 在 127.0.0.1:18724 实际运行。任务提交、列表、状态、事件、结果、取消和原媒体详情通过。三设备和 60 秒成片均通过 HTTP 206 读取 32 字节。CLI 实测提交、列表、详情、事件、Worker 状态和启动、取消、结果及一致性。最终媒体处理通过后，采集脚本在解析 Worker 日志时遇到非 JSON 行。领取指标从保留的日志重取，最终 CLI 复验独立执行。[本机命令](../development/media-task-guide.md)

现有唯一原件均为 MP4、720p 级和带音轨，覆盖 H.264/HEVC、横竖屏、旋转、CFR/VFR、明确 SDR 及色彩未知。合成覆盖 MOV、1080p、无音轨和 HDR 拒绝。合成脉冲的 0 ms 同步误差仅适用于该实验。

| 缺项 | 设备与设置 | 最小补采 | 验收 |
| --- | --- | --- | --- |
| 手机原生 MOV | 可直接生成 MOV 的手机或获准拍摄应用 | 1 段 10–20 秒 | FFprobe 识别 MOV，完整解码、派生、渲染 |
| 手机原生 1080p | 支持 1080p/FHD 的手机，基准样本关闭 HDR | 横、竖各 1 段 15–30 秒 | 编码尺寸、代理和原分辨率渲染 |
| 原生无音轨 | 使用确有不写入音轨模式的设备或获准应用 | 1 段 10–15 秒，FFprobe 0 音频流 | 完整解码、无音轨代理、渲染补静音 |
| 真实 HDR | 有此能力的手机启用 HDR 视频，保留色彩元数据 | 1 段 10–20 秒 | 识别颜色属性、明确拒绝 HDR 派生和渲染、原件哈希检验 |
| 更长及更多 VFR | 支持的手机选 FHD，再采不同设备或低光帧率样本 | 1 段 2–5 分钟及 1 段 20–40 秒实样 | PTS、渲染、队列、磁盘和可用性能计量 |

保留从手机直接导出的原件，在 `.tools/phase-02-4-acceptance/inbox-pending/` 私有存放。授权文本独立保管，核对拍摄者和参与者同意与期限后再读媒体。缺少设备可由自愿授权的持有人协助。真实来源去音轨副本如用于验证，登记为派生覆盖。

## 6. 性能与工程回归

Windows 10.0.26300.0、AMD Ryzen 9 8945HX、32 个逻辑处理器。以下是最终轮单机首次编码结果。

| 操作 | 提交 | 排队 | FFmpeg | 输出完整验证 | 总任务 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 三设备 13 秒 720p 成片 | 33 ms | 1041 ms | 4951 ms | 2182 ms | 14001 ms |
| H.264 1280×720 原件裁剪 60 秒 720p 成片 | 21 ms | 134 ms | 22153 ms | 8869 ms | 35788 ms |
| 新真实缩略图 | 22 ms | 870 ms | 见事件 | 见事件 | 2309 ms |
| 同缩略图结果重复请求 | 18 ms | 复用 | 0 次 | 复用 | 复用 |

6 次最终领取事务为 7–21 ms。0.2 秒采样内活跃任务峰值 2、同根 FFmpeg 编码峰值 1、暂存峰值 17,411,984 字节。CPU 利用率和峰值内存为 NOT_MEASURED。恢复、取消、首次编码及缓存分别保留证据。

2026-12-02 工程快照的完整 Pytest 及真实 MySQL 回归 123 项通过，0 失败、0 跳过，退出 0；1 条已有 Starlette 警告。原始日志位于 `.tools/phase-02-4-acceptance/python-final.txt`。该次隔离测试库执行 Alembic 降级和升级，另有 PowerShell 5.1、FFmpeg smoke、Android 离线构建、lint 和 5 项 JVM 历史证据。2026-12-03 实际重跑见第 10 节。

## 7. 负责人验收及变更

按照 [任务运行手册](../development/media-task-guide.md) 启动回环 API 和 Worker，核对任务事件、三设备成片与长成片，并用隔离夹具复验取消与恢复。提交脱敏证据包、书面验收结论及补采记录或正式范围决定。完整授权清单、私人画面和数据库备份留在本机。[Phase 02 整体验收矩阵](phase-02-final-report.md)

~~~powershell
.venv/Scripts/python.exe scripts/export_phase024_evidence.py
~~~

新增任务契约、迁移 0005、队列与发布控制、Windows 子进程管理、任务 API/CLI、任务 MySQL 测试、两条 PowerShell/Python 证据入口、ADR-011、运行手册及本报告和整体验收矩阵。

更新现有配置、数据库模型、FastAPI 路由注册、脱敏日志、Worker、媒体访问、原导入/存储/FFmpeg 与派生/剪辑服务、媒体 MySQL 集成测试、README、AGENTS、数据库、数据契约、研发路线和测试策略。本机证据目录的 changed-files.txt 保存实际 36 个变更路径。

## 8. 2026-12-02 最终兼容性补验

上文统计保留为工程候选验收的历史快照。本轮按负责人确认的内部研发测试授权建立独立 manifest、文件根与 scope `phase-02-4-final-compatibility-20261202`。授权范围沿用既有留存和撤回要求。正式 Git 归档仍为 `b12c217`。

### 8.1 负责人 A/B 与原域基线

负责人 A 任务 `01a236bc-aca2-76aa-a346-bcaa956aa568` 首试成功、进度 100%，生成 `01a236bf-f13e-7085-ab4f-b435121ef327`。请求 2,375,000 µs，实际 2,365,911 µs，误差 −9,089 µs，216×384 JPEG 完整验证，负责人本机查看正常，任务处理约 1.414 秒。

B 任务 `01a236c4-57cd-7cad-84e7-411b63f4d6e6` 为 CANCELLED，尝试 0，Worker 和结果 ID 均为空。只存在 QUEUED、CANCELLED 两个事件，6.425 秒派生匹配 0。负责人确认重启后状态保持；本轮只读复核相同终态和派生查询。原域基线为 17 条任务、42 个派生对象、14 条渲染记录，三项一致性均通过。

### 8.2 六段输入格式

锁定 FFmpeg/FFprobe 9.1 实际检测。六个文件均为 `mp42`／`isommp41mp42`，HEVC、8 位 `yuv420p`、BT.709 和一条 AAC。帧时基均为 1/600，旋转标记为 0。全量帧 PTS 有非均匀间隔，六段视频与音频流均完整解码。表内名称是交付文件名，格式与规格来自探测。

| 交付文件 | 编码／显示分辨率 | 容器时长 | 全量帧数 | 视频帧间隔 |
| --- | --- | ---: | ---: | --- |
| 1080p-landscape-01.mp4 | 1280×720 | 20.566667 s | 616 | 约 33.33 / 66.67 ms |
| 1080p-long-01.mp4 | 960×544 | 180.766667 s | 5,419 | 约 33.33 / 66.67 ms |
| 1080p-portrait-01.mp4 | 720×1280 | 20.200000 s | 605 | 约 33.33 / 66.67 ms |
| hdr-01.mp4 | 1280×720 | 15.466667 s | 463 | 约 33.33 / 66.67 ms |
| low-light-01.mp4 | 720×1280 | 30.708333 s | 736 | 约 41.67 / 83.33 ms |
| native-mov-01.mov | 1280×720 | 17.033333 s | 509 | 约 33.33 / 66.67 ms |

`hdr-01.mp4` 的 BT.709、8 位输入按 SDR 处理。Ambient viewing environment 辅助信息不足以认定 HDR。名为 `native-mov-01.mov` 的输入按实际 MP4 容器登记。现有样本无法验收原生 1080p 横竖屏、长时 1080p、原生 MOV 或真实 HDR 安全拒绝。由于没有符合指定条件的 1080p SDR 源，本轮的无音轨 stream-copy 样本和有声／无声混合实样阻塞；原生无音轨仍为 NOT_COVERED。

真实 VFR 结论覆盖交付文件中的实际时间戳。设备内部生成这些时间戳的过程未获得独立采集证明。完整帧时间、间隔直方图、品牌、色彩和流解码记录见本机 `final-compatibility/format-detection.json`。

### 8.3 独立 Worker 实际处理链路

Worker 启动前首个 MEDIA_IMPORT 为 QUEUED，尝试号为 0。随后六个导入任务全部成功，DB 对应六份不同的 SHA-256。每份素材的重复请求返回同一个任务及素材 ID。六份素材结果 API 和媒体详情均通过。未列入当前 manifest 的入口返回 HTTP 403 和 `TASK_IMPORT_NOT_AUTHORIZED`。在新域查询旧域素材和任务各返回 404。

| 输入 | 实际 Worker 处理 | 兼容性结论 |
| --- | --- | --- |
| 1080p-landscape-01.mp4 | 导入、1.5/7.25 秒提帧、代理、1–6 秒横屏 MP4 | 720p 横屏处理通过，原生 1080p 未覆盖 |
| 1080p-long-01.mp4 | 导入、1.5/7.25/150 秒提帧、代理、1–6 秒裁剪、60 秒及 180.7 秒 MP4 | 2–5 分钟真实长片处理通过，长 1080p 未覆盖 |
| 1080p-portrait-01.mp4 | 导入、1.5/7.25 秒提帧、代理、1–6 秒竖屏 MP4 | 720p 竖屏处理通过，原生 1080p 未覆盖 |
| hdr-01.mp4 | 按实测 SDR 导入、提帧、代理、1–6 秒 MP4 | SDR 处理通过，真实 HDR 拒绝未覆盖 |
| low-light-01.mp4 | 导入、1.5/7.25 秒提帧、代理、1–6 秒竖屏 MP4 | 全量 PTS 非均匀间隔；VFR 提帧、代理和裁剪通过 |
| native-mov-01.mov | 按实测 MP4 导入、提帧、代理、1–6 秒 MP4 | MP4 容器识别和处理通过，原生 MOV 未覆盖 |
| 无音轨衍生及混合 | 缺合格的 1080p SDR 源 | BLOCKED；未生成本轮样本 |

11 个缩略图按源帧 PTS 对照所选帧。低光代理 736 帧全部保留，代理相对 PTS 最大误差 0 µs，时长差 0 µs，音频相对结束误差 19 µs。低光 1–6 秒裁剪覆盖源 1.000–1.083 秒的长间隔，映射开始和结束误差均为 0 µs。该裁剪及其余 7 个输出都通过独立完整解码、无嵌入旋转标记、AAC 保留和已请求帧数检查。每个成片首部、中部、尾部均实际取得 HTTP 206 及 32 字节，共 24 次。输出使用现有 FIT 策略，主观画面与听感在负责人最终本机播放时复核。

### 8.4 长片性能及资源

长片使用 HEVC/AAC 960×544 源，输出为 1280×720、30 fps、H.264/AAC。60 秒用例取源 10–70 秒，最长用例取 0–180.7 秒的有效范围。两段各有一条完整音轨，FFprobe 流时长差均为 0.000000 秒。

| 用例 | 提交 | 排队 | FFmpeg | 完整验证 | 总任务 | 实际输出字节 | 暂存采样峰值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 60 秒 | 24.20 ms | 119.7 ms | 18.677 s | 5.781 s | 31.226 s | 7,733,614 | 7,733,614 B |
| 180.7 秒 | 21.51 ms | 124.8 ms | 50.726 s | 15.974 s | 73.553 s | 24,354,463 | 24,354,463 B |

单 Worker 串行提交，FFmpeg 子进程同时运行的采样峰值为 1。暂存目录按约 250 ms 采样。CPU 与工作集用 Windows CIM 累计 CPU 计数和进程峰值工作集，范围仅含本轮 Worker 及其直接 FFmpeg/FFprobe 子进程；请求等待间隔 500 ms，实测中位间隔约 851–854 ms。60 秒／180.7 秒用例 Worker 的可见 CPU 累计下界分别为 0.8125／1.1094 秒，峰值工作集均为 110,354,432 B；FFmpeg 可见 CPU 下界为 40.9531／118.1719 秒，峰值工作集分别为 239,009,792／245,428,224 B。CPU 累计值可跨多个核与多个子进程，未采到的进程尾部不计入。

### 8.5 数据和文件独立复核

| 域 | 原件 | 任务 | 事件 | 派生 | 渲染 | 映射 | 依赖 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 原验收域 | 7 | 17（14 成功、3 取消） | 167 | 42 | 14（12 成功、2 历史失败） | 30 | 0 |
| 补采隔离域 | 6 | 31（31 成功） | 313 | 17 | 8（8 成功） | 8 | 0 |

前后原域快照一致，两个域的任务、派生、成片一致性均为 true，无过期悬挂任务、孤立文件或残留暂存。六段交付文件、隔离收件副本与登记摘要全部一致。隔离域任务顺序由验收驱动控制，既有依赖行为由 MySQL 回归复核。

### 8.6 Windows 专项、缺陷和未覆盖项

负责人本轮已确认的专项原证据只有 cancel 通过及 1.156 秒。证据目录内未找到本轮负责人四项完整运行日志。原测试库还留有负责人 cancel 和 crash 的隔离合成夹具，整库保留。Codex 在开发 API/Worker 结束后，使用另一个仅回环监听的 MySQL 8.0.46 实例，并通过 `SELECT DATABASE(), @@datadir` 确认新实例及测试库名为 `coframe_test`，再运行既有迁移/测试。

Codex 独立专项 4 项通过，cancel 1.156 秒，crash 到另一 Worker 成功 8.641 秒，timeout 与 revoked 均通过。其余 119 项在专项命令中按选择条件排除。完整回归另跑。第一次全量运行出现 1 项运行环境失配，专用测试库连接环境变量覆盖了配置测试的临时 dotenv。保留失败日志，复跑改用独立 dotenv，业务代码和测试断言无需调整。

最终全量 Pytest 含真实 MySQL 集成为 123 通过、0 失败、0 跳过，1 条既有 Starlette 警告，115.08 秒，退出码 0。隔离实例迁移升级、退出时版本对照和 Alembic 无漂移检查通过。Android 离线构建、Lint 与 5 项 JVM 测试通过。Ruff lint/format、Mypy strict、PowerShell 5.1、FFmpeg 9.1 锁和 118 项文档需求检查通过。

本轮未观察到需要修改生产代码的媒体兼容性缺陷。保留已知非阻塞问题：Worker 心跳日志较密、历史心跳可显示 IDLE、favicon.ico 返回 404。Linux、Docker、远程 CI、Android 真机及本批负责人最终播放标记 NOT_RUN。

### 8.7 交付与剩余决定

本轮更新 `docs/acceptance/phase-02-4-report.md`、`docs/acceptance/phase-02-final-report.md`、`docs/11-development-roadmap.md`、`docs/development/media-task-guide.md`。独立 manifest、补验脚本、数据库测试临时实例、媒体及原始日志属于 Git 忽略的本机材料。报告回归检查完整命令和汇总见 `.tools/phase-02-4-acceptance/final-compatibility/`。

本机播放复核使用 `final-compatibility/OWNER-REVIEW.md`。该历史快照中的实际成片包括横屏 `e396c6b8-29e3-5253-91fd-a2046752e560`、竖屏 `efc0fad8-8893-551a-9e4b-79953a408f88`、180.7 秒 `e32e5863-567f-5f1e-b73d-77dac529f03f`。当时剩余决定涉及原生 1080p、原生 MOV、真实 HDR 和指定 1080p 来源的无音轨补验；本轮后续状态见第 9 节。

## 9. 2026-12-02 公开素材最终兼容性闭环

负责人批准停止继续手动补拍并由 Codex 自主获取合法公开素材后，本轮建立独立公开域 `phase-02-4-public-compatibility-20261202`。公开原件、公开衍生和自采衍生均分开管理；公开媒体不进入 Git 或证据 ZIP。

### 9.1 实际获得与检测

| 类别 | 实际检测结果 | 层级 |
| --- | --- | --- |
| 1080p 横屏 | 1920×1080、25.083 秒、H.264/AAC、完整解码 | Blender Sintel CC BY 3.0 流复制衍生 |
| 1080p 竖屏 | 1080×1920、20.000 秒、H.264/AAC、完整解码 | NASA 公共领域转码衍生 |
| 1080p 长片 | 1920×1080、179.477 秒、H.264/AAC、完整解码 | NASA 公共领域转码衍生 |
| QuickTime MOV | 1920×1080、20.083 秒、brand `qt  `、H.264/AAC | Sintel 重新封装衍生，不是原生摄像头 MOV |
| 真实 HDR | 10-bit BT.2020 PQ、Mastering Display、MaxCLL/MaxFALL、7.100 秒 | CC BY 4.0 真实 HDR 内容转 HEVC 衍生 |
| 公开无音轨 | 1920×1080、18.018 秒、0 音频流 | NASA 公共领域原生无音轨内容转码 |
| 自采去音轨 | 1280×720、20.567 秒、0 音频流、视频包复制 | 已授权自采 720p SDR 衍生 |

完整来源、许可证、原件和衍生件哈希、帧 PTS 与 HDR side data 见 [公开测试素材报告](phase-02-4-public-test-media.md)。

### 9.2 实际任务结果

公开域 6 个衍生素材全部通过真实异步导入和幂等重复请求。非 HDR 样本的缩略图、代理、横竖屏裁剪、MOV、无音轨、60 秒长片和完整 179.433 秒成片均通过。该历史快照为 30 条任务（27 成功、3 个预期 HDR 失败）、12 个派生对象和 9 个 720p 级成片。

| 验收点 | 实际结果 |
| --- | --- |
| 1080p 横屏/竖屏输入的方向与比例 | PASS，2026-12-02 输出 1280×720、720×1280；2026-12-03 另验真实 1080p 横竖屏输出 |
| MOV 导入、提帧、代理、裁剪、MP4 | PASS，容器实测为 `qt  ` |
| HDR 识别及拒绝 | PASS，缩略图/代理 `HDR_DERIVATIVE_UNSUPPORTED`，渲染验证 `HDR_INPUT_UNSUPPORTED` |
| 公开无音轨与自采去音轨 | PASS，导入、缩略图、代理、静音补轨均成功 |
| 有声+无声混剪 | PASS，前 5 秒源音频，5.000146–10.000 秒静音 |
| 60 秒/完整长片 | PASS，1800/5383 帧，音视频均为 60/179.433 秒 |
| HTTP Range | PASS，全部成片首/中/尾 HTTP 206 |

### 9.3 缺陷和修复

1. 修正异步任务入口错误拒绝 manifest `DERIVED` 条目的问题，并允许同名域内、来源链完整的衍生件进入 Worker。
2. 修正媒体源授权解析不接受 `DERIVED` 的问题，使衍生件可继续生成缩略图和代理。
3. 修正成功文件发布日志在 `temp` 残留到下次 Worker 启动的问题；数据库提交成功后立即清理，崩溃日志仍保留恢复。

新增 MySQL 集成用例实际导入一个不同内容的衍生文件并继续生成缩略图，覆盖修复。未登记 manifest 条目仍返回 HTTP 403 `TASK_IMPORT_NOT_AUTHORIZED`。

### 9.4 性能

以历史整段 179.433 秒首次渲染实测，任务总耗时 118.544 秒，FFmpeg 69.928 秒，完整验证 21.867 秒，输出 44,347,313 字节。已复算 174.790 秒采样窗口的 Worker 进程树 CPU 累计下界为 206.578 CPU 秒，平均活跃核心下界 1.182，峰值工作集 373,157,888 字节。临时文件采样峰值 44,347,313 字节。单任务专属 CPU 平均活跃核心数不可确认。[公开素材报告](phase-02-4-public-test-media.md#6-性能)

### 9.5 一致性

原验收域保持 7 素材、17 任务、42 派生、14 成片；新增自采域保持 6 素材、31 任务、17 派生、8 成片。两域在复验前后逐项相同。公开域和自采去音轨辅助域无过期任务、孤立派生、孤立成片或成功任务暂存残留。所有原件哈希复验不变。

### 9.6 最终状态

2026-12-02 的公开补验结论为 `PASS_CANDIDATE`。2026-12-03 已归档负责人六部成片的书面通过和范围批准，以及实际 1080p 输出和最终四域一致性结果。最新正式状态见报告首表和 [整体报告](phase-02-final-report.md)。

最终播放命令、精确 URL、检查时间点和清单见 [负责人最终播放复核](phase-02-4-final-owner-review.md)。

脱敏证据包为本机
`.tools/phase-02-4-acceptance/public-final-compatibility/phase-02-4-public-final-evidence.zip`。证据包只含 JSON、许可说明、测试摘要和播放清单，不含原始/衍生媒体、缩略图、数据库备份、私人授权清单、绝对媒体路径或密钥。

### 9.7 本轮代码与文档变更

代码与测试：

- `backend/src/coframe_backend/media/task_service.py`：允许来源链完整的 manifest `DERIVED` 条目进入异步导入，并在成功提交后结束发布日志；
- `backend/src/coframe_backend/media/access.py`：允许当前 manifest 中存在且可授权的衍生素材继续派生和渲染；
- `backend/src/coframe_backend/media/task_artifacts.py`：新增成功任务发布日志清理入口；
- `backend/tests/test_media_mysql_integration.py`：新增衍生件导入、衍生缩略图、直接成功任务暂存清理及原授权拒绝边界回归。

文档与证据工具：

- `docs/acceptance/phase-02-4-public-test-media.md`；
- `docs/acceptance/phase-02-4-final-owner-review.md`；
- `docs/acceptance/phase-02-4-report.md`；
- `docs/acceptance/phase-02-final-report.md`；
- `docs/11-development-roadmap.md`、`docs/12-testing-strategy.md`、`docs/14-requirements-traceability.md`；
- `docs/09-privacy-and-licensing.md`、`docs/development/media-test-materials.md`、`docs/development/media-task-guide.md`；
- `README.md`、`AGENTS.md`；
- `scripts/export_phase024_public_evidence.py`。

本机公开素材采集、探测、异步任务执行、性能采样和负责人 URL 校验脚本位于 Git 忽略的
`.tools/phase-02-4-acceptance/public-test-media/`。

## 10. 2026-12-03 最终回归与归档

开发数据库 `coframe_dev` 回环只读预检确认为 MySQL 8.0.46、迁移 `0005_phase024`。完整回归使用单独临时 MySQL 实例、单独端口、独立数据目录与 dotenv，首次连接确认空的 `coframe_test` 后才运行迁移和测试。测试库及开发库原数据保持。回归启动前未发现负责人播放 API 或 Worker 在运行。

| 检查 | 命令或入口 | 本轮结果 |
| --- | --- | --- |
| Ruff lint / format | `python -m ruff check .`、`python -m ruff format --check .` | 通过，退出 0 |
| Mypy strict | `python -m mypy --strict` | 通过，退出 0 |
| Python / MySQL | 独立 dotenv 下 `python -m pytest -vv -s` | 123 通过、0 失败、0 跳过，含 4 项 Windows Worker 生命周期；1 条已有 Starlette 警告，156.56 秒，退出 0 |
| 迁移和漂移 | `python -m alembic -c backend/alembic.ini upgrade head`、`current --verbose`、`check` | 当前 `0005_phase024`、无漂移，均退出 0 |
| Android | Gradle 9.6.0 `--offline --no-daemon --no-build-cache --console=plain clean assembleDebug lintDebug testDebugUnitTest` | 实际执行，5 项 JVM 通过、0 失败、0 跳过；lint 0 error、1 条既有警告，退出 0 |
| FFmpeg/FFprobe | `scripts/check_ffmpeg.ps1`、`scripts/test_ffmpeg_smoke.ps1` | 9.1 锁校验与 smoke 通过，退出 0 |
| PowerShell 5.1 | `scripts/tests/test_powershell51.ps1` | 通过，退出 0 |
| 文档、需求及 Git | `scripts/check_docs.ps1`、`git diff --check`、`git diff --cached --check`、暂存及忽略规则核对 | 118 项追踪与 Markdown 本地链接通过，暂存范围及敏感信息核查通过 |
| 实际 1080p 输出及四域核对 | 回环 API 与独立 Worker、FFprobe/FFmpeg，四域各自 `task_cli check`、`derivative_cli check`、`render_cli check`、`media.cli check-consistency` | 两种 1080p 输出均完整解码，首中尾 Range 均 206；四域 16 个 CLI 检查退出 0，20/20 个授权入库源对象 SHA-256 一致 |

离线 Gradle Wrapper 首次缺少该分发的缓存记录，改用已有锁定版本的本机 Gradle；使用已缓存的依赖并关闭构建缓存完成实际重跑。四域核对第一次把本应保留的 Phase 02.3 失败来源映射当作异常，现已对照原始记录校验其映射完整且未发布对象，初次日志保留。

本轮业务代码沿用已验收的 Phase 02.4 工作树。最终本机脱敏 ZIP、原始私有日志及经校验的证据清单位于 `.tools/phase-02-final-archive/`。历史公开补验 ZIP 保持原样，外部 SHA-256、25 个成员的 CRC、24 个内部摘要、清单及敏感信息扫描通过。见 [负责人签收](phase-02-4-owner-signoff.md)和 [整体关闭矩阵](phase-02-final-report.md)。
