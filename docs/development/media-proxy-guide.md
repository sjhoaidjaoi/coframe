# Phase 02.2 本机代理视频

从仓库根目录在 PowerShell 5.1 执行。生产环境关闭本机媒体读取，测试环境的派生读取须显式启用。回环 API 读取已生成对象，生成只在同步 CLI 执行。

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-1-real-acceptance-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-1-real-acceptance-20261202-media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-1-acceptance-run/authorization-granted-20261202.json'
$mid = '01a23429-384e-7711-80d6-ef8e1fbf486a'
$py = '.venv/Scripts/python.exe'
& $py -m coframe_backend.media.derivative_cli proxy $mid
& $py -m coframe_backend.media.derivative_cli list $mid
& $py -m coframe_backend.media.derivative_cli check
& $py -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 18722
```

默认 Proxy 360 长边 640。Proxy 540 使用相同命令追加 --long-edge 960。libx264、veryfast、CRF 23、2 线程、yuv420p、faststart MP4。可调整 --quality 1—40、--threads 1—8。取首条受支持音轨编码为 AAC 48 kHz，保留单/双声道，无音轨保持静音轨缺省。其他声道布局拒绝。代理音频用于预览，音频分析保留原始信号。

相对时间以各端首个显示帧为零点。-copyts、passthrough、滤镜时间基及显式 MP4 track timescale 保留可表示的时间。逐帧比较相对 PTS，要求数量一致、最大误差 ≤1000 µs、视频时长差及音视频相对起止偏差 ≤50000 µs。原件仍是正式渲染时间依据。本阶段完整帧验证上限受 media_max_frame_samples 和工具输出上限约束。

已发布对象按 asset_id 和处理指纹分开，指纹包含源 SHA-256、完整 profile、引擎及锁定工具版本。新版本或参数对应新的输出。使用与导入相同的媒体根 advisory lock，原素材行锁覆盖生成及提交。先暂存并验证，再写数据库事务、以硬链接发布并提交。编码失败清理暂存，数据库提交结果不确定时保留已落盘文件供一致性检查。相同请求可收编校验一致的孤立输出，摘要冲突须人工检查。状态按请求、暂存、完整验证、发布顺序推进；失败由 CLI 返回，只有已发布结果进入派生表。查询和缓存命中重新校验原件、授权和派生文件。

授权通过当前清单、已持久化授权引用、scope、原件状态及 UTC 截止时间核对。负责人收到撤回即暂停服务，将原件置为 QUARANTINED 或撤销当前 manifest 的相应授权。manifest 内容变更后历史摘要失配，关联记录需要人工复核。负责人按既有保留期限登记 derivative_expires_at。到期或撤回先拒绝读取和生成，再按留存流程清理共享引用和派生物。已下载的本地副本仍由持有人管理。

对象位于 MEDIA_ROOT 下的 thumbnails/ 和 proxies/，API 不返回位置。可查询 GET /api/v1/media/{media_id}/derivatives、GET /api/v1/media/{media_id}/derivatives/{derivative_id}、GET /api/v1/media/{media_id}/derivatives/{derivative_id}/content。最后一个接口支持 HTTP Range。

