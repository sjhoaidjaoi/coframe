# Phase 02 前置环境调查与就绪评估

## 1. 当前状态

更新时间：2026-12-02。下文保留 Phase 02 准备阶段的历史门禁；当前结论以 Phase 02.2 验收报告为准。

| 门禁 | 状态 |
| --- | --- |
| Phase 01 正式验收 | PASS；项目负责人已书面确认 |
| Phase 02.0 媒体工具链 | PASS，独立审核已确认 |
| 授权真实媒体基础 | PASS；负责人于 2026-12-02 逐文件确认，7 个唯一素材正式导入 |
| 完整真实媒体兼容矩阵 | PARTIAL |
| Phase 02.1 媒体导入/探测引擎 | PASS；合成与真实素材端到端通过 |
| Phase 02.1 真实素材正式导入 | PASS；负责人正式验收 |
| Phase 02.2 缩略图/代理 | PASS_CANDIDATE；等待负责人实际验收 |
| Windows FFmpeg/FFprobe | PASS |
| Linux/Docker 媒体工具 | NOT_RUN |

Phase 02.0 只完成工具链、媒体目录、许可证边界、合成 smoke test 和真实素材只读验收。后续 Phase 02.1 已实现 runner、API、ORM 和导入/探测，Phase 02.2 已实现同步缩略图/代理；正式异步媒体 Worker、裁剪、拼接、导出和剪辑引擎仍未实现。

## 2. 已满足条件

- Windows 11 AMD64、Ryzen 9 8945HX、32 logical processors。
- Python 3.12.16 独立环境、41 包锁文件。
- Phase 01 真实 MySQL、API、Worker、Android 构建与手动通信验收已正式通过。
- 项目级 FFmpeg 9.1/FFprobe 9.1 位于 `.tools/ffmpeg/9.1`。
- 归档 SHA-256、FFmpeg SHA-256、FFprobe SHA-256 均已记录。
- `libx264`、AAC、H.264/HEVC 解码、MP4/MOV 和基础过滤器实际可用。
- 合成 H.264/AAC MP4、FFprobe JSON、缩略图、代理、裁剪、拼接、中文加空格路径和完整解码测试通过。
- 9 个真实物理 MP4 去重为 7 个唯一文件；A/B/C 三台物理手机由负责人确认。
- 5 个唯一 H.264、2 个唯一 HEVC 样本的横竖屏、旋转、PTS、CFR/VFR、色彩和真实解码已检查。
- 7 个视频流和 7 个现有 AAC 音轨均完整解码，退出码 0；分析前后哈希不变。
- 新增长视频为 61.463 秒、1843 帧、严格 CFR，但实际编码尺寸为 1280×720，不是 1080p。
- 开发媒体目录 `media_data/` 与测试媒体目录 `media_data_test/` 已分开，二者均被 Git 忽略。
- 磁盘剩余：C: 88.52 GiB、D: 66.20 GiB、E: 16.19 GiB。

## 3. 缺失依赖和素材

- 真实素材没有 MOV、确认 HDR、无音轨或明显不同编码分辨率。
- 1080p 说明与实际 1280×720 文件不一致，1080p 仍为 `NOT_COVERED`。
- 拍摄者授权和保留期限仍为 `UNKNOWN`；内部研发/测试授权、参与同意和三设备映射已确认。
- Linux、Docker、远程 CI 的真实媒体测试为 `NOT_RUN`。
- GPLv3 FFmpeg 的公开分发、source offer、H.264/AAC 专利和最终发行方案未解决。
- 媒体配额、备份和数据引用一致性只有设计，尚无业务实现。

## 4. 工具来源和安装

固定工具来自：

- FFmpeg 官方 Windows 下载入口：<https://ffmpeg.org/download.html>
- Gyan.dev 构建页：<https://www.gyan.dev/ffmpeg/builds/>
- 固定归档：`ffmpeg-9.1-essentials_build.zip`
- 发布者 SHA-256：`b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd`

完整信息见[FFmpeg 安装与验证](ffmpeg-setup.md)和[工具锁](../../infra/toolchains/ffmpeg.lock.json)。

## 5. 真实素材当前覆盖和缺口

已覆盖：

- 3 个匿名设备目录；
- H.264、HEVC；
- MP4；
- 3 个横屏、3 个竖屏；
- -90° Display Matrix 旋转；
- 严格 CFR、VFR 和“仅开头时间戳异常”的名义 CFR；
- 3 个明确 BT.709/8-bit SDR；
- AAC 48kHz/44.1kHz、单/双声道；
- 7 个唯一文件完整视频及音频解码；
- 1 个 61.463 秒真实长视频。

仍缺少：

- MOV 容器；
- 确认 HDR（PQ/HLG）或设备不支持 HDR 的书面结论；
- 无音轨；
- 实际 1920×1080 素材；
- 明显不同的编码分辨率；
- 拍摄者授权、保留期限以及 C/extra 的原始状态。

真实素材不得提交 Git。完整证据见[真实媒体验收](../acceptance/phase-02-0-real-media-report.md)和[真实媒体测试素材](media-test-materials.md)。

## 6. Phase 02 预期边界

Phase 02.1 获批后只允许实现：

- 安全参数数组式 FFmpeg/FFprobe runner；
- 真实格式探测、超时、输出大小和协议限制；
- 媒体对象、缩略图、代理和基础裁剪/拼接；
- H.264/AAC MP4 输出及 FFprobe/解码完整性检查；
- Worker 媒体任务租约、幂等、取消和失败恢复；
- 项目级本地存储适配和一致性检查。

不在 Phase 02 实现 CoAlign、EventGraph、StoryOpt、DeltaEdit、正式拍摄 UI、多人上传/授权业务或完整剪辑器。

## 7. 主要技术风险

| 风险 | 当前应对 |
| --- | --- |
| 真实手机兼容性未知 | 获取授权素材后做设备/编码矩阵 |
| GPLv3 公开分发 | 保持内部使用；发行前完成源码和许可方案 |
| H.264/AAC 专利 | 单独审查，不宣称已解决 |
| Linux/Docker 差异 | 固定版本/哈希并重跑同一 smoke |
| VFR/HDR/旋转 | 使用 PTS、显示矩阵和真实样例验证 |
| CPU 转码耗时 | 代理、并发限制、进度和检查点 |
| 截断文件被 FFprobe 误认 | 增加全量或抽样解码完整性检查 |
| 原素材/派生对象混用 | 原始只读、哈希、暂存和独立目录 |
| 参数/协议注入 | 参数数组、白名单、禁网络协议 |

## 8. 建议开发顺序

1. 负责人验收 Phase 02.0 和工具锁。
2. 明确逐文件拍摄者授权；授权不明确文件在读取前排除。
3. 完成剩余真实媒体兼容矩阵和资源基线。
4. 实现严格 FFmpeg/FFprobe 进程适配器。
5. 实现媒体存储暂存/校验/原子提交。
6. 实现探测、缩略图、代理。
7. 实现单片段裁剪和统一规格拼接。
8. 实现输出校验、取消、重试和崩溃恢复。
9. 通过真实样本和 API/Worker 集成后再申请 Phase 02.1 验收。

## 9. Phase 02.1 启动门禁

- Phase 02.0 由项目负责人正式验收。
- 项目负责人明确授权 Phase 02.1。
- 授权基础已满足；MOV/HDR/无音轨/1080p 等完整矩阵项按 ADR-007 后移。
- 明确媒体配额、保留、备份和测试数据清理政策。
- 发行方式确认当前 GPLv3 工具仅内部使用，或完成公开发行合规方案。

当前结论：

```text
PHASE_01_STATUS=PASS
TOOLCHAIN_STATUS=PASS
PHASE_02_1_ENGINEERING_STATUS=PASS
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=BLOCKED
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_0_STATUS=PASS
PHASE_02_1_STATUS=BLOCKED
REMOTE_CI_STATUS=NOT_RUN
```
