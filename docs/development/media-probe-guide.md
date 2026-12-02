# Phase 02.1 媒体探测与验证指南

## 1. 输入边界

- 只接受 manifest 中明确授权、`authorized_internal_use=true` 的本地文件；
- 不接受 URL、外部协议或客户端任意 FFprobe/FFmpeg 参数；
- 校验 MP4/MOV 文件签名，不依赖扩展名；
- 容器只接受带明确 `qt`、`isom`、`mp42`、`avc1` 或 `hvc1` brand 的 MP4/MOV；
- 普通视频只接受 H.264/HEVC；
- 音频只接受 AAC/MP3；
- 超过大小、时长、像素或流数量限制时拒绝。

## 2. 流选择

- 封面 `attached_pic` 与普通视频流分开记录；
- 选择第一个非 attached-pic 视频流；
- 其余视频流保留元数据，但不执行本阶段帧级 cadence 分析；
- 所有音频流保留并逐一完整解码；
- 无音轨视频合法，`audio=[]` 且带 `NO_AUDIO_STREAM` warning。

## 3. 分辨率与旋转

- `coded_width/height` 是编码像素尺寸；
- Display Matrix rotation 为 ±90° 时交换显示宽高；
- 非方形像素保存 SAR 与 DAR，不用显示宽高反推；
- 复杂非正交矩阵保留原始 side data，并在默认 `UNKNOWN` 风险下处理。

## 4. CFR/VFR

使用 FFprobe 实际 frame PTS，而不是只比较 avg/r frame rate：

- 完整帧序列在 time_base 容差内稳定：`CFR`；
- 仅开头有极小重复/预卷时间戳、后续稳定：`CFR_NOMINAL_WITH_STARTUP_ANOMALY`；
- 非开头帧间隔显著变化：`VFR`；
- 达到采样上限或证据不足：`UNKNOWN`。

达到 20,000 帧采样上限时绝不宣称完整 CFR。

## 5. HDR

- `smpte2084` 或 `arib-std-b67`：HDR；
- 明确 SDR transfer 且无 BT.2020 冲突：SDR；
- 关键字段缺失或冲突：UNKNOWN。

本轮只识别，不转 SDR。

## 6. 完整性级别

| 状态 | 含义 |
| --- | --- |
| `STRUCTURE_VALID` | 容器/元数据可读 |
| `STREAMS_DECODED` | 必要流可启动解码 |
| `FULLY_VALIDATED` | 所选视频和所有现有音频完整解码成功 |
| `FAILED` | 探测、解码、超时或输出异常 |

正式 Phase 02.1 导入只有 `FULLY_VALIDATED` 才可进入 READY。

## 7. Runner 限制

- 参数数组调用，`shell=False`；
- 固定 executable，拒绝客户端传入路径；
- stdout/stderr 有上限但仍持续排空，避免管道阻塞；
- 运行超时后终止进程树；
- 使用 `-protocol_whitelist file`；
- 单线程 CPU 解码基线；
- 错误内容替换受控路径，避免记录私人绝对路径。
