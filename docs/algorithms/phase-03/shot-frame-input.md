# 镜头基线精确帧输入

Phase 03.1.1.1 的算法包接收只读、紧密排列的 BGR8 字节和类型化的 `FrameMetadata`。`ShotDetector` 定义输入迭代器、已解析参数和检测行的输出接口。当前唯一消费者统计帧数和像素摘要。

## 时间与 JSONL

| 字段 | 含义 |
| --- | --- |
| `asset_id`、`source_sha256`、`source_stream_index` | 绑定原件和 FFprobe 实际全局流索引 |
| `frame_index`、`pts`、`time_base_num`、`time_base_den` | 零起点显示序号和原始源时钟。精确时间为 `pts × time_base_num / time_base_den` |
| `first_pts`、`source_time_us`、`relative_time_us` | 首帧可为正、零或负。先在源时基内相减，再按 Phase 02 半值远离零规则换算微秒。全局对齐时间属于后续阶段 |
| `duration_pts`、`duration_source` | 冻结索引的正时长标为 `FROZEN_FRAME_INDEX`。缺失或无效值为空且标为 `UNKNOWN` |
| `image` | 源、显示和输入宽高、SAR、旋转、源像素格式、矩阵、范围、原色、传递特性及预处理版本 |

JSONL 使用 `coframe.shot-frame-sample/v1`，PTS、持续时间和微秒使用规范十进制字符串。时基分量和序号使用 JSON 整数。像素通过内存传给消费者。可落盘的逐帧审计行附带解码 PTS、时基、序号、FFmpeg Adler-32 和 BGR SHA-256。

预留的 `coframe.shot-detection/v1` 包含算法版本、配置哈希、稳定 ID、类别、未经校准的 `score`、证据和源帧身份。硬切起点是新镜头第一张显示帧。渐变包含末张纳入帧和右开端点，端点来源来自下一显示 PTS 或已知末帧持续时间。当前运行发布空的 `detections.jsonl`，运行状态为 `NOT_RUN`。

## 解码与完整性

1. 选择锁定清单中的开发划分。核对权利状态、可用性、文件根目录和大小，在启动媒体工具前读取完整 SHA-256。
2. 使用锁定 FFprobe 确认索引指定的视频流和 TimeBase，核对冻结帧索引摘要。文件协议限本机，输入格式限 MP4/MOV 系列和 Matroska/WebM。
3. 解码使用 `-copyts`、`-fps_mode passthrough` 和单一路 `-map`。同一条滤镜链记录源帧属性以及 BGR24 末端滤镜的显示序号、整数 PTS、时基与 Adler-32。
4. 顺序比较源侧带与像素侧带。每张原始 BGR 图像用 FFmpeg 相同初值计算 Adler-32。然后将显示序号及同次解码的 PTS 与冻结条目按有理数严格比较。CFR、VFR 和 B 帧走同一流程。
5. 到尾部检查冻结索引行数、末帧和哈希、像素及侧带 EOF、FFmpeg 退出码，再复验原件哈希和身份。前面已交给消费者的帧在整段通过前均为暂定数据。中途失败撤销该素材的逐帧文件。

stdout 每次只读一帧。stderr 独立读取，行段上限 8 KiB，侧带队列深度四条。解码期限到达时终止子进程。迭代器提前结束时使用 `close()` 或 `contextlib.closing` 释放子进程、管道和后台线程。CLI 的素材并发固定为一，默认 FFmpeg 解码和滤镜各配置一线程，rawvideo 输出一线程。

## 显示与色彩

`shot-bgr/v1` 支持直角纯旋转，按 SAR 计算显示宽高，BGR 采用方形像素。缩放同时受长边预算和旋转后的原始像素宽高限制，使用 FFmpeg `area+accurate_rnd+bitexact`，无 padding。默认长边 256。

支持经过明确标记的 8 位 SDR YUV 输入，采用相应 BT.601/BT.709 矩阵和源范围转至全范围 BGR，保留源原色与传递信息。受控合成视频可使用固定的 BT.601 回退并如实记录原标签。逐帧检测源属性变化，拒绝 HDR、宽色域、交错帧、复杂显示矩阵、非合成视频的未知色彩和其他超出已验证范围的输入。该转换不提供 HDR tone mapping 或跨原色、跨传递函数的统一色彩管理。

输出契约和时基沿用已有 [时间模型](../../development/media-time-model.md)。侧带字段来自 [FFmpeg showinfo](https://ffmpeg.org/ffmpeg-filters.html#showinfo)。
