# Phase 02.4 公开测试素材与最终兼容性补验

2026-12-03 正式兼容性状态为 `PASS_WITH_APPROVED_SCOPE`。原生手机 1080p、MOV、HDR 和无音轨录像仍为 `NOT_COVERED`。负责人书面决定及实际播放结果见 [正式验收记录](phase-02-4-owner-signoff.md)。

## 1. 素材来源与许可

公开素材逐文件核验后下载到 Git 忽略目录
`.tools/phase-02-4-acceptance/public-test-media/`。完整 URL、作者、许可证、原始大小、SHA-256、修改与再分发条件及衍生关系保存在同目录的 `inventory.json` 和 `LICENSE-NOTICES.md`，并复制到本机脱敏证据目录。

| 来源 ID | 来源与许可证 | 实际用途 |
| --- | --- | --- |
| `PUB-SINTEL-TRAILER-1080P` | Blender Foundation，Sintel 官方 1080p trailer，CC BY 3.0 | 1080p 横屏与 MOV 容器衍生 |
| `PUB-NASA-OZONE-VERTICAL` | NASA Scientific Visualization Studio，Wikimedia Commons 公共领域 | 1080×1920 竖屏衍生 |
| `PUB-NASA-LONG` | NASA，Wikimedia Commons 公共领域 | 179.485 秒 1080p 长视频衍生 |
| `PUB-NASA-NO-AUDIO` | NASA Scientific Visualization Studio，Wikimedia Commons 公共领域 | 本身无音轨的公开衍生；同时另测自采 720p 去音轨件 |
| `PUB-COMMONS-HDR-PQ` | PantheraLeo1359531，CC BY 4.0 | 真实 PQ/BT.2020/10-bit HDR 识别与拒绝 |
| `PUB-BBB-1080P-10S` | Blender Foundation，CC BY 3.0 | 候选 1080p 无音轨 H.264；未纳入最终播放集 |

署名要求只影响使用这些素材继续制作或分享时的说明义务；本轮仅作本地内部兼容性测试，未将公开媒体自动加入项目源码、发布包或证据 ZIP。

## 2. 实际媒体矩阵

以下规格均由锁定的 FFprobe 9.1 和逐帧扫描得到，文件名只用于关联，不作为格式判断依据。

| 用例 | 实际文件 | 容器/brand | 显示尺寸 | 时长 | 视频/音频 | 色彩与位深 | 来源层级 |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| A 1080p 横屏 | `public-sintel-1080p-landscape-20s.mp4` | MP4/isom | 1920×1080 | 25.083 s | H.264/AAC | 8-bit；色彩标记缺失，按既有未知策略登记 | 公开原件流复制衍生 |
| B 1080p 竖屏 | `public-nasa-vertical-1080p-20s.mp4` | MP4/isom | 1080×1920 | 20.000 s | H.264/AAC | 8-bit SDR | 公共领域 VP8/Opus 转码衍生 |
| C 1080p 长片 | `public-nasa-long-1080p.mp4` | MP4/isom | 1920×1080 | 179.477 s | H.264/AAC | 8-bit BT.709 | 公共领域 AV1/Opus 转码衍生 |
| D QuickTime MOV | `public-sintel-container-only.mov` | MOV/`qt  ` | 1920×1080 | 20.083 s | H.264/AAC | 8-bit；色彩标记缺失 | 重新封装衍生，不等同原生摄像设备 MOV |
| E 真实 HDR 衍生 | `public-commons-hdr10-hevc10.mp4` | MP4/isom | 1920×1080 | 7.100 s | HEVC Main 10/AAC | BT.2020、PQ、10-bit、Mastering Display、MaxCLL 1000/MaxFALL 200 | 真实 4K HDR 公开原件转码衍生 |
| F 公开无音轨 | `public-nasa-noaudio-1080p.mp4` | MP4/isom | 1920×1080 | 18.018 s | H.264；0 音频流 | 8-bit SDR | 公共领域本身无音轨原件转码衍生 |
| G 自采去音轨 | `authorized-720p-derived-no-audio.mp4` | MP4/isom | 1280×720 | 20.567 s | HEVC；0 音频流 | 8-bit；沿用自采源登记 | 已授权 720p 自采件 stream copy 去音轨 |

锁定 FFprobe 实测已授权自采原件为 HEVC/AAC，辅助域衍生件为 HEVC、0 音频流，manifest 来源关系匹配，按顺序核对为 616/616 个视频包 SHA-256 一致。历史生成方式记录为视频 stream copy 去音轨，对应 `-map 0:v:0 -an -c:v copy`；这次归档未发现该文件历史执行的完整命令行。现有媒体按原样保留。

公开原件 SHA-256：

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `sintel-trailer-1080p.mp4` | 14,621,544 B | `34bbd52a4b89fdf63c8ace50b268da26653a59508288100cd3c23de276db7931` |
| `nasa-ozone-vertical.webm` | 6,281,409 B | `65bfcdb6225875df240ba3ed60b5b0b2af47858823df4e3473f50d008e4befdb` |
| `nasa-bole-long.webm` | 38,097,215 B | `05bd7ed9e29f4a5a6b4ff7ddef56d3b80d6d8db6a136ebd9b6505078a8d2bb99` |
| `nasa-penguin-egg-1080p.webm` | 1,606,548 B | `b3fd1221412708008e6726b88273f65c8cca6701c64714c716ccd6fcd8ff03b8` |
| `commons-luftwaffe-hdr.webm` | 81,669,781 B | `6103b3025748b87ecb27d4abaed363f41a25ca1a4f067dcb655ec54a58064646` |
| `bbb-1080p-h264-10s.mp4` | 10,484,984 B | `1bb2a62abfcb5c4bf2e9216b63ba715b358f22c9fa8e68ca7149c4788b906826` |

全部公开原件、公开衍生件和自采去音轨件均通过完整解码。逐帧时间戳、帧间隔、完整流解码、HDR side data 与所有输出 SHA-256 位于本机
`.tools/phase-02-4-acceptance/public-final-compatibility/media-detection.json`。

## 3. 异步媒体链路

公开兼容性独立 scope 为 `phase-02-4-public-compatibility-20261202`。6 个公开衍生件通过异步导入、幂等和素材详情。5 个非 HDR 衍生件通过派生及渲染链路，HDR 衍生件的派生与渲染请求按策略拒绝。

| 能力 | 公开授权覆盖 | 结果 |
| --- | --- | --- |
| 异步导入与 SHA-256 去重 | 6/6 | PASS |
| 1080p 横屏来源 | 1920×1080 H.264/AAC，Sintel 色彩标记缺失 | PASS；2026-12-02 历史成片为 1280×720 |
| 1080p 竖屏 | 1080×1920 H.264/AAC | PASS；输出保持 720×1280 竖屏 |
| 1080p 长视频 | 179.477 秒输入、179.433 秒成片 | PASS |
| MOV 容器 | `qt  ` brand，H.264/AAC | PASS；原生设备 MOV 仍为未覆盖 |
| 真实 HDR | PQ/BT.2020/10-bit | 识别与安全拒绝 PASS；未做色彩映射成片 |
| 无音轨 | 公开无音轨与自采去音轨 | 导入、提帧、代理、静音补轨与混剪 PASS |
| 横竖屏比例 | FIT 策略 | PASS；无拉伸，目标画布尺寸和方向正确 |
| 时间戳 | 映射开始/结束误差和全局时长 | 成片校验通过；见第 5 节 |
| HTTP Range | 每段成片首/中/尾 | 所有请求 HTTP 206，返回 32 字节 |

2026-12-02 历史快照为 30 条任务（27 成功、3 个预期 HDR 拒绝）、12 个派生对象和 9 部 720p 级成片。2026-12-03 新增两条异步 1080p 输出通过，公开域现为 32 条任务（29 成功）、12 个派生对象、11 部成片。见 [1080p 输出与四域终核](phase-02-final-report.md#1080p-实际输出与四域终核)。

## 4. HDR 和错误边界

锁定 FFprobe 对公开原件与受控衍生件分别复核如下。

| 层级 | 文件及尺寸 | 视频与色彩信号 | Mastering Display | MaxCLL / MaxFALL |
| --- | --- | --- | --- | --- |
| 公开 HDR 原件 | `commons-luftwaffe-hdr.webm`，3840×2160 | AV1 Main，`yuv420p10le` 10-bit，BT.2020 / BT.2020 non-constant，PQ `smpte2084` | 有，亮度约 0.005–1000 cd/m²，色度坐标见 FFprobe 记录 | 1000 / 200 cd/m² |
| 受控测试衍生件 | `public-commons-hdr10-hevc10.mp4`，1920×1080 | HEVC Main 10，`yuv420p10le` 10-bit，BT.2020 / BT.2020 non-constant，PQ `smpte2084` | 有，亮度 0.005–1000 cd/m²，色度坐标见 FFprobe 记录 | 1000 / 200 cd/m² |

HEVC 文件由该 4K AV1 原件转码得到。下表三个异步请求均使用 1920×1080 HEVC 衍生件。4K 原件覆盖 FFprobe 与完整解码。4K HDR 的项目异步处理为 `NOT_RUN`。

| 请求 | 顶层任务结果 | 稳定原因码 | 结果 ID |
| --- | --- | --- | --- |
| HDR 缩略图 | FAILED | `HDR_DERIVATIVE_UNSUPPORTED` | 无 |
| HDR 代理 | FAILED | `HDR_DERIVATIVE_UNSUPPORTED` | 无 |
| HDR MP4 渲染 | FAILED | `EDIT_PLAN_VALIDATION_FAILED`，验证问题 `HDR_INPUT_UNSUPPORTED` | 无 |

失败任务均为终态，未留下孤立派生文件、成片或暂存文件。当前阶段仍不实现 HDR 色调映射。

## 5. 长片、音频与时间轴

| 用例 | 输出 | 时长/帧数 | 音视频验证 |
| --- | --- | ---: | --- |
| 60 秒长片 | 1280×720 H.264/AAC | 60.000 s / 1,800 帧 | 视频与音频完整解码；音频样本数 2,880,000/2,880,000 |
| 完整有效时长 | 1280×720 H.264/AAC | 179.433 s / 5,383 帧 | 视频与音频完整解码；音频样本数 8,612,800/8,612,800 |
| 无音轨单段 | 1280×720 H.264/AAC | 6.000 s / 180 帧 | 输入 0 音频流；输出补 1 条 AAC 静音轨 |
| 有声+无声混剪 | 1280×720 H.264/AAC | 10.000 s / 300 帧 | 前 5 秒保留源音频，后 5 秒完整静音 |

混剪映射为 `SOURCE_ORIGINAL` 0–5 秒、`SILENCE_MISSING` 5–10 秒。实测静音从 5.000146 秒持续到 10.000 秒。单段无音轨和混剪的开始边界最大误差为 32.367 ms，结束边界最大误差为 7 ms，均在输出 CFR 帧粒度内。

## 6. 性能

完整有效时长使用新的独立渲染任务重新执行，不复用缓存。源视频流有效期 179.466667 秒，目标终点取 179.433 秒以保留最后一个输出帧边界。Windows 本机单 Worker、2 个 FFmpeg 线程、输入 1920×1080、输出 1280×720/30 fps：

| 指标 | 实测 |
| --- | ---: |
| 提交到开始 | 114.3 ms |
| 任务总耗时 | 118.544 s |
| 渲染器总耗时 | 118.380 s |
| FFmpeg 编码 | 69.928 s |
| 成片完整核验 | 21.867 s |
| 初始计划/源验证 | 13.325 s |
| 授权复核 | 13.085 s |
| 输出大小 | 44,347,313 B |
| 临时文件采样峰值 | 44,347,313 B |
| Worker 进程树 CPU 下界 | 206.578 CPU 秒 |
| 平均活跃核心下界 | 1.182 核 |
| Worker 进程树峰值工作集 | 373,157,888 B |

已从 171 条 `Win32_Process` 快照复算。采样窗口为 174.790 秒，目标间隔 500 ms；206.578 CPU 秒除以该窗口得到 1.182 个平均活跃核心下界。118.544 秒是单条任务的耗时，单任务专属 CPU 平均活跃核心数记为不可确认。进程范围为专用 Worker 和采样到的子进程树，退出前最后一段 CPU 增量可能缺失，峰值工作集是同一快照内该进程树工作集总和。

## 7. 四域一致性历史快照（2026-12-02）

| 域 | 素材 | 任务 | 派生 | 成片 |
| --- | ---: | ---: | ---: | ---: |
| 原验收域 | 7 | 17（14 成功、3 取消） | 42 | 14（12 成功、2 历史失败） |
| 新增自采域 | 6 | 31（31 成功） | 17 | 8（8 成功） |
| 公开兼容域 | 6 个公开衍生 | 30（27 成功、3 预期失败） | 12 | 9（9 成功） |
| 自采去音轨辅助域 | 1 个自采衍生 | 3（3 成功） | 2 | 0 |

原验收域和新增自采域的数据库、任务 ID、原件哈希、授权引用及对象计数在补验前后完全相同。所有主域和辅助域均为：

- 过期未恢复任务：0；
- 孤立派生文件：0；
- 孤立成片：0；
- 成功任务暂存残留：0；
- 原始文件 SHA-256：未变化。

2026-12-03 四域复检保留原、新增自采和自采去音轨辅助域的基线。公开域因两条 1080p 任务增加 2 条任务和 2 条渲染。原域 15 条任务为 A/B 手动验收前历史快照，17 条是 A/B 验收后快照。见 [Phase 02 最终报告](phase-02-final-report.md)。

## 8. 本轮发现的缺陷

1. 异步任务服务拒绝 manifest 中合法的 `DERIVED` 条目，导致公开素材转换件和自采去音轨件无法经 Worker 导入。已允许通过统一 manifest 授权、来源链和 SHA-256 校验的衍生件导入。
2. 媒体源授权解析只接受 `AUTHORIZED_REAL`，导致已导入的衍生件无法继续提帧或生成代理。已将具有当前 manifest 引用的 `DERIVED` 条目纳入同样的授权复核。
3. 成功的文件发布尝试会留下 `publication.json`，直到后续 Worker 启动才回收。现改为数据库提交成功后立即删除该次成功日志；崩溃或未提交日志继续保留给恢复流程。

新增 MySQL 集成回归实际导入一个不同内容的衍生件，再对衍生素材生成缩略图，覆盖上述前两项；全部 123 项 Python 测试通过。

## 9. 未覆盖边界

- 原生手机摄像头直接输出 MOV：`NOT_COVERED`。本轮验证的是真实 QuickTime 容器和处理链路，不是手机原生 MOV。
- 原生手机 HDR 录像：`NOT_COVERED`。本轮验证的是真实公开 HDR 内容和安全拒绝，不是手机相机 HDR 管线。
- 原生手机无音轨录像：`NOT_COVERED`。公开原件自带无音轨特征，自采 720p 样本由有声原件去音轨得到。
- 原生 1080p 手机输入：`NOT_COVERED`。本轮验证了实际 1080p 公开内容、1080p 横竖屏处理与长片渲染。
- 真正不同物理分辨率的团队自采原片仍只有 720p 级；不得把公开素材计入团队自采设备覆盖。
- Android Media3 真机成片播放仍为 `NOT_RUN`。

负责人已批准上述原生设备缺项延期，见 [关闭标准及责任阶段](../11-development-roadmap.md#phase-02-已批准延期的验收事项)。

## 10. 证据索引

本机证据目录：

```text
.tools/phase-02-4-acceptance/public-final-compatibility/
```

关键文件：

- `media-detection.json`：公开原件和衍生件逐流、逐帧及完整解码结果；
- `task-results.json`、`task-events.json`：真实任务和事件记录；
- `render-output-probes.json`：9 个成功成片任务（含长片性能复验）及独立 FFprobe 结果；
- `http-ranges.json`：Range 请求结果；
- `mixed-audio-silence.json`：混剪静音区间；
- `hdr-rejections.json`：HDR 拒绝结果；
- `performance.json`、`process-samples.ndjson`：性能与系统进程采样；
- `scope-consistency.json`：域级计数、哈希和一致性；
- `owner-url-check.json`：负责人播放 URL 的 HTTP 200/206 实测；
- `OWNER-REVIEW-FINAL.md`：最终负责人播放清单。
- `FAILURES.md`：本轮真实失败尝试及修复记录；
- `phase-02-4-public-final-evidence.zip`：不含媒体本体、私人清单、数据库备份或密钥的脱敏证据包。
