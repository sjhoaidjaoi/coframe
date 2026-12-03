# CoFrame Phase 02 整体正式验收

2026-12-03，Phase 02.4 与 Phase 02 整体正式通过。Phase 02.0–02.3 的独立历史提交依次为 `640ec13`、`a69792f`、`e219811` 和 `b12c217`。负责人已通过 Phase 02.4 A/B 验收以及六部成片实际播放，并书面批准原生设备验收范围调整。[负责人正式验收记录](phase-02-4-owner-signoff.md)

```text
PHASE_02_4_ENGINEERING=PASS
PHASE_02_4_COMPATIBILITY=PASS_WITH_APPROVED_SCOPE
OWNER_PHASE_02_4_FINAL_PLAYBACK=PASS
DECISION_ON_NATIVE_DEVICE_FORMAT_GAPS=APPROVED
PHASE_02_4=PASS
PHASE_02=PASS
PHASE_03_PREREQUISITES=PASS
PHASE_03=READY_FOR_OWNER_AUTHORIZATION
```

## 30 项最终验收矩阵

| 项 | 验收功能 | 状态与证据 |
| --- | --- | --- |
| 1 | 项目锁定工具链 | PASS，FFmpeg/FFprobe 9.1 版本、哈希、能力及 smoke |
| 2 | 原件导入 | PASS，Phase 02.1 负责人验收；新增异步授权导入合成端到端回归 |
| 3 | SHA-256 去重 | PASS，域内去重，原资料复用 |
| 4 | FFprobe 元数据 | PASS，实际 MP4、编码流、时基、尺寸与颜色信息 |
| 5 | 视频及音频完整解码 | PASS，原域 7 个授权原件及后续独立自采/公开样本和真实成片验证 |
| 6 | 原件保护 | PASS，四域 20/20 已入库来源对象的授权及 SHA-256 复核 |
| 7 | 缩略图 | PASS，Phase 02.2 负责人验收；异步回归通过 |
| 8 | 时间点画面提取 | PASS，真实时间点缩略图及相对 PTS |
| 9 | Proxy 360 | PASS，真实媒体生成与 Worker 缓存命中 |
| 10 | 旋转及宽高比 | PASS，真实横竖素材及 0/±90/180 度测试 |
| 11 | VFR 时间映射 | PASS，新增交付文件全量 PTS；低光代理 736 帧相对 PTS 最大差 0 µs |
| 12 | 音频标准化 | PASS，AAC、重采样和声道；合成脉冲同步误差 0 ms |
| 13 | 精确裁剪 | PASS，真实 A、D 及回归 |
| 14 | 多素材拼接 | PASS，负责人确认 B/G；Worker 再生成三设备测试 |
| 15 | 横竖屏成片 | PASS，负责人确认 C 横屏镜头上下补边 |
| 16 | 720p 和 1080p 输出 | PASS，历史 720p 成片和 Phase 02.3 横屏 1920×1080；本轮异步成片实测 1920×1080 和 1080×1920 |
| 17 | 来源映射 | PASS，逐片帧区间连续且保留源 PTS |
| 18 | MP4 与 HTTP Range | PASS，历史公开域成片及本轮两条 1080p 的首/中/尾 HTTP 206；Android Media3 成片真机为 NOT_RUN |
| 19 | MySQL 持久化 | PASS，增量迁移及旧记录保留 |
| 20 | 异步任务队列 | PASS，真实 MySQL 幂等、状态与依赖测试 |
| 21 | 独立 Worker | PASS，两个进程领取、回写与监控 |
| 22 | 任务进度 | PASS，实际 FFmpeg 输出时间与完整性校验事件 |
| 23 | 并发限制 | PASS，两任务活跃，同媒体根编码峰值 1 |
| 24 | 任务取消 | PASS，负责人 B 等待取消与 Windows 实际子进程取消 |
| 25 | 失败重试 | PASS，事务失败补偿、退避重试与永久错误 |
| 26 | 崩溃恢复 | PASS，强制终止专用 Worker、另一 Worker 第 2 次成功、旧租约隔离；进程启动到 Job Object 挂接窗口见延期项 |
| 27 | 文件一致性 | PASS，四域数据库与文件对账、失败硬链接补偿 |
| 28 | 安全域及授权 | PASS，提交、排队、运行及结果授权复核；项目级撤回传播与到期删除待 Phase 08 |
| 29 | 完整回归 | PASS，本轮 123 项 Python/真实 MySQL（含 4 项 Windows Worker 生命周期）、5 项 Android JVM，以及静态、工具链和文档检查。见 [最终回归](phase-02-4-report.md#10-2026-12-03-最终回归与归档) |
| 30 | 真实媒体兼容性 | PASS_WITH_APPROVED_SCOPE，1080p 横竖屏、179.477 秒长片、QuickTime MOV、PQ HDR 拒绝及无音轨链路通过；原生手机 MOV/HDR/无音轨/1080p 均为 NOT_COVERED |

## 素材与人工验收范围

- 团队自采原片覆盖真实 720p 级横竖屏、H.264/HEVC、旋转、VFR、音频和超过 3 分钟的长片链路。
- 合法公开真实来源的探测和解码包含 1080p 级不同内容、4K AV1 HDR 和公开无音轨内容。授权、素材归属和转换关系逐文件登记。
- 受控衍生件覆盖公开 1080p 竖屏与长片转码、QuickTime MOV 重封装、HEVC HDR 衍生件安全拒绝、公开无音轨转换及自采 HEVC 流复制去音轨。[公开素材与修正后的检测矩阵](phase-02-4-public-test-media.md)
- 负责人 A/B 手测与六部既有成片的播放均通过，合计六部成片 28/28 检查。新增 1080p 短片用于分辨率自动化验证，使用负责人已播放过的两个公开来源和同一渲染路径，负责人书面结论限于已签收的六个 ID。[负责人记录](phase-02-4-owner-signoff.md)

## 1080p 实际输出与四域终核

| 证据 | 渲染 ID | 实际输出 | 完整解码 |
| --- | --- | --- | --- |
| Phase 02.3 用例 E，历史输出原文件本轮复查 | `01a2353b-8bf2-7085-94ee-4784bb9e7124` | 1920×1080，120 帧，4 秒 | 视频、音频均退出 0 |
| 公共领域长片衍生源，异步横屏 | `8b7aa798-cf7c-5725-93c2-dd10f31cf3bc` | 1920×1080，150 帧，5 秒 | 视频、音频均退出 0 |
| 公共领域竖屏衍生源，异步竖屏 | `361fa63d-f551-5d3d-98f4-c125c5c44ff5` | 1080×1920，150 帧，5 秒 | 视频、音频均退出 0 |

三部为 H.264/AAC、30 fps、方形像素和 AAC 双声道 48 kHz。横屏比例 16:9，竖屏 9:16，旋转标记 0°。新增成片音视频时间戳从 0 起，帧间距固定，每部首/中/尾三个 HTTP Range 返回 206 且与文件字节相同。两条完整任务 ID 依次为 `01a2394b-e7d0-748b-9508-4b15e3e126b7`、`01a2394c-a87d-7fd4-a239-5b01c32cbad7`。请求画布、验证、任务事件与 Range 响应位于本机 `.tools/phase-02-final-archive/evidence/resolution-1080p-evidence.json`。

| 域 | 素材 | 任务 | 派生对象 | 渲染记录 | SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 原验收域 | 7 | 17 | 42 | 14 | 7/7 |
| 新增自采域 | 6 | 31 | 17 | 8 | 6/6 |
| 公开兼容域 | 6 | 32 | 12 | 11 | 6/6 |
| 自采去音轨辅助域 | 1 | 3 | 2 | 0 | 1/1 |
| 合计 | 20 | 83 | 73 | 33 | 20/20 |

任务为 77 成功、3 主动取消、3 预期 HDR 安全拒绝。渲染为 31 成功、2 条 Phase 02.3 历史失败，其原始错误和来源映射保留，未发布成片。公开域较历史基线新增 2 条成功任务和 2 条成片记录，其余域计数、历史 ID 和 SHA-256 保持。四域授权、无效对象、孤立文件、过期未恢复任务、暂存及 publication 日志均通过一致性检查，异常计数均为 0。见本机 `.tools/phase-02-final-archive/evidence/four-scope-consistency.json` 与 `original-integrity.json`。

## 遗留事项与归档

四项原生设备缺项为 `NOT_COVERED`。Android Media3 真机播放、Linux、Docker 和远程 CI 为 `NOT_RUN`。保留 Worker 心跳及日志、历史在线判断、Windows Job Object 挂接窗口、项目级授权撤回与到期删除以及 favicon 的已知边界。目标阶段和关闭标准见 [研发路线](../11-development-roadmap.md#phase-02-已批准延期的验收事项)与 [需求追踪](../14-requirements-traceability.md#phase-02-延期事项追踪)。

HDR 当前支持识别及安全拒绝，HDR 成片渲染和 tone mapping 仍不支持。Android 产品化剪辑、多轨和项目级权限属于后续阶段。

本机 `.tools/phase-02-final-archive/phase-02-final-archive-evidence.zip` 保存脱敏日志、负责人记录、分辨率证据、四域报告及完整性清单。历史公开补验证据 ZIP 原样保留。Phase 03 前置条件已满足，等待负责人单独授权启动多模态素材特征分析阶段。
