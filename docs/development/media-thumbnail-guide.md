# Phase 02.2 JPEG 缩略图

在仓库根目录设置 [代理指南](media-proxy-guide.md) 的验收域、存储根与授权清单。同步 CLI 对已校验原件按显示顺序读取 PTS，支持 H.264、HEVC、MP4、MOV。默认封面取视频时长的 10%，最多 3 秒。显示区间左闭右开，请求时间以首个显示帧为零点，选取已开始显示的最后一帧。输出记录 request_us、actual_us、error_us、frame_pts、first_pts 及 source_time_base。容器的起始时间与视频轨的 start_pts 可在原媒体详情查询。

```powershell
$mid = '01a23429-384e-7711-80d6-ef8e1fbf486a'
$py = '.venv/Scripts/python.exe'
& $py -m coframe_backend.media.derivative_cli thumbnail $mid
& $py -m coframe_backend.media.derivative_cli thumbnail $mid --time-us 0 8149000 14668200
```

默认 JPEG 长边最多 480，质量 qscale 3，可用 --long-edge、--quality、--max-pixels 指定。qscale 取 1—31，数字越小质量越高。每次最多 100 个请求时刻，每项独立提交，后续失败时可幂等重试。FFmpeg 自动旋转一次，按 SAR 计算显示比例，输出方形像素。每张均重新探测尺寸并完整解码，SHA-256 和实际大小存入 MySQL。

涉及的错误包括 THUMBNAIL_TIME_OUTSIDE_VIDEO、FRAME_TIMELINE_LIMIT、FRAME_PTS_AMBIGUOUS、UNSUPPORTED_DISPLAY_TRANSFORM、DISPLAY_ASPECT_UNREPRESENTABLE、DERIVATIVE_TIMEOUT、DERIVATIVE_INTEGRITY_FAILED。时间轴缺失或歧义会拒绝生成。该规则是固定的画面提取规则。

