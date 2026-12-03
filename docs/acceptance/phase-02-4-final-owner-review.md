# Phase 02.4 最终负责人播放复核

2026-12-03 已收到并归档负责人书面结果。六部成片全部通过，28/28 项检查通过，原生设备缺口范围决定为 `APPROVED`。[正式签收](phase-02-4-owner-signoff.md)

本轮只要求播放 6 个成片：新增自采域 3 个，公开兼容域 3 个。此前原验收域 A/B 任务和两部成片已经由负责人验收，不重复。

## 1. 启动两个回环 API

使用 PowerShell 5.1，在仓库根目录分别打开两个窗口。播放不需要启动 Worker。

### 新增自采域，端口 18725

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-4-final-compatibility-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-4-acceptance/final-compatibility-private/media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-4-acceptance/final-compatibility-private/authorization.json'
$env:MEDIA_TASK_INBOX = '.tools/phase-02-4-acceptance/final-compatibility-private/inbox'
$env:MEDIA_TASK_API_ENABLED = '0'
$env:MEDIA_TASK_WORKER_ENABLED = '0'
.\.venv\Scripts\python.exe -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 18725 --no-proxy-headers
```

### 公开兼容域，端口 18726

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-4-public-compatibility-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-4-acceptance/public-test-media/media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-4-acceptance/public-test-media/manifest.json'
$env:MEDIA_TASK_INBOX = '.tools/phase-02-4-acceptance/public-test-media'
$env:MEDIA_TASK_API_ENABLED = '0'
$env:MEDIA_TASK_WORKER_ENABLED = '0'
.\.venv\Scripts\python.exe -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 18726 --no-proxy-headers
```

## 2. 六个实际成片

以下 ID、文件大小和播放 URL 已通过真实 HTTP 详情 200 与 Range 206 复核。

| 域 | 用例 | 渲染 ID | 时长 | 播放 URL |
| --- | --- | --- | ---: | --- |
| 自采 | 横屏裁剪+成片 | `e396c6b8-29e3-5253-91fd-a2046752e560` | 5.0 s | `http://127.0.0.1:18725/api/v1/renders/e396c6b8-29e3-5253-91fd-a2046752e560/content` |
| 自采 | 竖屏裁剪+成片 | `efc0fad8-8893-551a-9e4b-79953a408f88` | 5.0 s | `http://127.0.0.1:18725/api/v1/renders/efc0fad8-8893-551a-9e4b-79953a408f88/content` |
| 自采 | 长片完整有效时长 | `e32e5863-567f-5f1e-b73d-77dac529f03f` | 180.7 s | `http://127.0.0.1:18725/api/v1/renders/e32e5863-567f-5f1e-b73d-77dac529f03f/content` |
| 公开 | 1080×1920 输入竖屏成片 | `efc9b2a4-e813-5816-abff-ce66a97545fd` | 8.0 s | `http://127.0.0.1:18726/api/v1/renders/efc9b2a4-e813-5816-abff-ce66a97545fd/content` |
| 公开 | 1080p 长片 60 秒成片 | `19d2f84a-0dfc-5b5e-afa1-0bf42ee98e55` | 60.0 s | `http://127.0.0.1:18726/api/v1/renders/19d2f84a-0dfc-5b5e-afa1-0bf42ee98e55/content` |
| 公开 | 有声+无音轨混剪 | `8aee5448-260f-5851-b34e-c5f7ca33aca6` | 10.0 s | `http://127.0.0.1:18726/api/v1/renders/8aee5448-260f-5851-b34e-c5f7ca33aca6/content` |

PowerShell 5.1 可用系统默认播放器打开：

```powershell
Start-Process 'http://127.0.0.1:18725/api/v1/renders/e396c6b8-29e3-5253-91fd-a2046752e560/content'
Start-Process 'http://127.0.0.1:18725/api/v1/renders/efc0fad8-8893-551a-9e4b-79953a408f88/content'
Start-Process 'http://127.0.0.1:18725/api/v1/renders/e32e5863-567f-5f1e-b73d-77dac529f03f/content'
Start-Process 'http://127.0.0.1:18726/api/v1/renders/efc9b2a4-e813-5816-abff-ce66a97545fd/content'
Start-Process 'http://127.0.0.1:18726/api/v1/renders/19d2f84a-0dfc-5b5e-afa1-0bf42ee98e55/content'
Start-Process 'http://127.0.0.1:18726/api/v1/renders/8aee5448-260f-5851-b34e-c5f7ca33aca6/content'
```

也可将 URL 直接粘贴到支持 HTTP Range 的播放器。

## 3. 检查清单

### 自采横屏 `e396c6b8…`

- 在 0.5、2.5、4.5 秒查看：画面为 1280×720 横屏，无旋转、拉伸或黑屏。
- 全程有连续 AAC 音频，无明显错位或爆音。
- 播放到结尾无提前中断。

### 自采竖屏 `efc0fad8…`

- 在 0.5、2.5、4.5 秒查看：画面为 720×1280 竖屏，无旋转、拉伸或黑屏。
- 全程有连续 AAC 音频，无明显错位或爆音。

### 自采长片 `e32e5863…`

- 在 2、90、178 秒查看：画面为 1280×720 横屏，音画连续。
- 播放器总时长应约为 180.7 秒。

### 公开竖屏 `efc9b2a4…`

- 在 0.5、4、7.5 秒查看：画面为 720×1280 竖屏，文字/图形方向正确。
- 全程有 AAC 音频，无拉伸或黑屏。

### 公开长片 60 秒 `19d2f84a…`

- 在 1、30、59 秒查看：画面为 1280×720 横屏，全程有 AAC 音频。
- 播放器总时长应约为 60.0 秒。

### 公开混剪 `8aee5448…`

- 在 1 和 3 秒查看：画面正常，应保留第一段源音频。
- 从约 5.0 秒起应进入第二段无音轨内容；5.5 和 9.5 秒应为静音。
- 单条 AAC 音轨应持续 10 秒，不因缺音轨而缩短总时长。

## 4. 通过记录

以下为归档的负责人结果：

```text
OWNER_PHASE_02_4_FINAL_PLAYBACK=PASS
FAILED_RENDER_IDS=NONE
OBSERVED_VISUAL_ISSUES=NONE
OBSERVED_AUDIO_ISSUES=NONE
DECISION_ON_NATIVE_DEVICE_FORMAT_GAPS=APPROVED
```

以上六个播放 URL 对应负责人实际检查的版本。2026-12-03 公开域两部 1080p 短片为同源内容的独立工程验证，结果见 [整体验收报告](phase-02-final-report.md#1080p-实际输出与四域终核)。书面确认的证据来源和精度见正式签收。
