# 本机媒体任务运行手册

在仓库根目录使用 PowerShell 5.1。数据库备份、迁移和一键验收记录见 [Phase 02.4 报告](../acceptance/phase-02-4-report.md)。以下配置复用在项目中已获授权的真实素材。其他素材先经负责人核对拍摄者授权、参与者同意及保留期限。

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-1-real-acceptance-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-1-real-acceptance-20261202-media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-1-acceptance-run/authorization-granted-20261202.json'
$env:MEDIA_TASK_API_ENABLED = '1'
$env:MEDIA_TASK_WORKER_ENABLED = '1'
$env:WORKER_POLL_INTERVAL = '0.2'
$py = '.venv/Scripts/python.exe'
```

把相同的配置粘贴到两个 PowerShell 窗口。后端和 Worker 各运行一条命令。

```powershell
& $py -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 18724 --no-proxy-headers
& $py -m coframe_backend.worker.main
```

`MEDIA_TASK_API_ENABLED` 与 `MEDIA_TASK_WORKER_ENABLED` 默认关闭；生产环境关闭任务入口。开发期仅使用回环地址。若要导入，另在 API、CLI 与 Worker 三端统一设置 `MEDIA_TASK_INBOX`，指向负责人配置的本机可信收件目录。导入契约接收 manifest 条目 ID 和预期 SHA-256。媒体路径由本机清单和收件目录解析。

## 提交和追踪

```powershell
$base = 'http://127.0.0.1:18724/api/v1/media-tasks'
$body = @{
    media_scope = $env:MEDIA_SCOPE_CODE
    input = @{
        task_type = 'THUMBNAIL_GENERATION'
        asset_id = '01a23429-384e-7711-80d6-ef8e1fbf486a'
        profile = @{ kind = 'thumbnail'; long_edge = 364; quality = 4; threads = 2; time_us = 860000 }
    }
} | ConvertTo-Json -Depth 8
$task = Invoke-RestMethod -Method Post -ContentType 'application/json' -Uri $base -Body $body
$id = $task.task_id
Invoke-RestMethod -Uri "$base/$id"
Invoke-RestMethod -Uri "$base/$id/events"
Invoke-RestMethod -Uri "$base/$id/result"
Invoke-RestMethod -Method Post -Uri "$base/$id/cancel"
```

`/result` 在任务成功后返回关联 ID，并核对当前授权与结果完整性。成片继续通过 `/api/v1/renders/{result_id}/content` 播放及 Range 读取。缩略图和代理通过 `/api/v1/media/{asset_id}/derivatives/{result_id}` 查询。前置任务可用 `dependencies` 指定已有同域任务 ID。导入完成后可用返回的素材 ID 提交验证任务，再让缩略图及代理依赖验证结果。剪辑渲染使用经授权的原件。

```powershell
$body | Set-Content -Encoding UTF8 .tools/phase-02-4-acceptance/owner-request.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/media_tasks.ps1 submit .tools/phase-02-4-acceptance/owner-request.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/media_tasks.ps1 show $id
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/media_tasks.ps1 events $id
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/media_tasks.ps1 workers
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/media_tasks.ps1 check
```

请求按域、版本、输入、依赖、源指纹、授权、Profile 和引擎/工具链身份去重。重复请求返回原任务和终态。参数调整形成新身份，服务仍可复用合法媒体缓存。默认队列容量 100 个等待及活跃任务，每 Worker 同时执行 1 个，同一媒体根串行占用 FFmpeg 重处理槽，任务最多使用 2 个线程、16 个不同源和 1800 秒。媒体大小、磁盘空余和存储配额共同限定暂存及输出字节。检查失败、输入不合法和授权拒绝直接结束；可恢复错误默认最多重试 2 次，按尝试号执行有界退避。

## 取消和故障验收

等待取消可在启动 Worker 前提交不同参数的任务，再调用 `cancel`。检查 `CANCELLED`、`attempt=0`、无结果。运行中取消、超时和故障恢复使用隔离的合成夹具。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_backend_tests.ps1 -Integration -vv -s -k lifetime
```

该用例启动专用 Worker 和真实 FFmpeg，识别本次进程，等待编码实际写入暂存后取消或强制终止 Worker，再通过真实 MySQL 观察退避及另一 Worker 回收。公开材料使用脱敏证据包，保留真实画面的接触表和授权清单仅存本机。

最终兼容性补验使用独立媒体域与 18725 回环端口。两批授权清单、可信收件目录和媒体根分别保管。补采输入以容器品牌、编码尺寸、逐帧 PTS 和颜色信号判定，文件名只用于关联。可播放成片 ID、PowerShell 启动配置和未覆盖项记录在 [最终兼容性报告](../acceptance/phase-02-4-report.md)。

公开兼容性使用 `phase-02-4-public-compatibility-20261202`、18726 回环端口和独立 manifest/inbox/media root。manifest 中来源链完整且当前内部使用有效的 `DERIVED` 条目可以异步导入；未登记条目仍返回 HTTP 403 `TASK_IMPORT_NOT_AUTHORIZED`。成功任务发布日志在数据库提交后清理，崩溃或未提交日志由 Worker 恢复流程处理。实际公开来源、许可证、HDR 错误码和最终负责人播放命令见 [公开测试素材报告](../acceptance/phase-02-4-public-test-media.md)及 [最终播放复核](../acceptance/phase-02-4-final-owner-review.md)。

正式归档时按四个已授权 scope 分别设置媒体根、manifest 和可信收件目录，执行 `task_cli check`、`derivative_cli check`、`render_cli check` 及 `media.cli check-consistency`。先核对开发库与隔离测试库，使用独立 dotenv 设置测试实例数据库及端口。核对成片清单时，保留失败尝试的来源映射，另行确认该记录没有发布产物。

验证 1080p 输出时，在 `EDIT_RENDER` 计划中使用 `LANDSCAPE_1080`（1920×1080）或 `PORTRAIT_1080`（1080×1920），收集任务事件、FFprobe 实际输出、完整音视频解码及回环 Range 响应。正式负责人签收及分辨率测试记录见 [整体报告](../acceptance/phase-02-final-report.md)。
