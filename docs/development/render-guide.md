# Phase 02.3 本机渲染操作指南

在仓库根目录使用 PowerShell 5.1。以下配置只用于当前真实验收域，不适用于生产公网。

```powershell
$env:COFRAME_ENV_FILE = '.env'
$env:MEDIA_SCOPE_CODE = 'phase-02-1-real-acceptance-20261202'
$env:MEDIA_ROOT = '.tools/phase-02-1-real-acceptance-20261202-media'
$env:MEDIA_AUTHORIZATION_MANIFEST = '.tools/phase-02-1-acceptance-run/authorization-granted-20261202.json'
```

CLI 与 API 复用同一个 `RenderService`：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 validate --plan .tools/phase-02-3-acceptance/plans/case-a-single.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 render --plan .tools/phase-02-3-acceptance/plans/case-a-single.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 clip --plan <single-clip-plan.json>
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 list --limit 20
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 show <render-id>
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 mapping <render-id>
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 check
```

本机 API：

```text
GET /api/v1/renders?limit=1..100&offset=0..1000000
GET /api/v1/renders/{render_id}
GET /api/v1/renders/{render_id}/mapping
GET /api/v1/renders/{render_id}/content
```

实际验收启动方式：

```powershell
.venv\Scripts\python.exe -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 18723
```

Content 端点支持 HTTP Range。生产环境拒绝媒体 API；测试环境需显式设置 `RENDER_TEST_API_ENABLED=true`。API 不返回对象 Key、绝对路径、授权 manifest 内容或私人原始标签。

数据库检查：

```powershell
$env:COFRAME_ENV_FILE='.env'
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/render_edit.ps1 check
```
