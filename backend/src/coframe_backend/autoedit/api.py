"""Loopback-only end-to-end automatic edit API."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse
from starlette.concurrency import run_in_threadpool

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import Settings
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_service import TaskService
from coframe_backend.storyrender.service import StoryRenderService
from coframe_contracts.auto_edit import (
    AutoEditRunDetail,
    AutoEditRunStatus,
    AutoEditTaskInput,
)
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/auto-edit", tags=["automatic edit"])


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def auto_edit_ui(request: Request) -> HTMLResponse:
    _settings(request)
    return HTMLResponse(
        """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoFrame Phase 07 自动成片</title>
<style>
body{font:15px system-ui,sans-serif;margin:0;background:#eef2f1;color:#14272b}
main{max-width:940px;margin:32px auto;padding:0 20px}h1{font-size:26px}
.card{background:#fff;border-radius:14px;padding:20px;margin:16px 0;box-shadow:0 6px 22px #173b3f18}
label{display:block;font-weight:650;margin:14px 0 6px}textarea{width:100%;height:96px;padding:10px;box-sizing:border-box}
.assets{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px}
.asset{border:1px solid #c9d5d3;border-radius:9px;padding:9px;word-break:break-all}
button{border:0;border-radius:9px;padding:11px 18px;background:#0b6b67;color:#fff;font-weight:700;cursor:pointer}
button:disabled{opacity:.45;cursor:wait}.progress{height:13px;background:#d9e1df;border-radius:20px;overflow:hidden}
.bar{height:100%;width:0;background:#17a394;transition:width .3s}.muted{color:#58706f}
video{width:100%;max-height:520px;background:#071113;border-radius:10px}pre{white-space:pre-wrap;max-height:360px;overflow:auto}
</style></head><body><main>
<h1>同幕 CoFrame · Phase 07 自动成片</h1>
<p class="muted">本页真实调用本机 FastAPI、MySQL Worker、StoryOpt 和 FFmpeg；不包含静态进度或预置成片。</p>
<section class="card"><h2>1. 素材与创作要求</h2>
<label>视频素材</label><div id="assets" class="assets">正在读取素材…</div>
<label>创作要求</label><textarea id="prompt">制作约28秒轻快旅行回顾，横屏，保留原声，暖色，使用柔和叠化，突出朋友和风景</textarea>
<label>背景音乐</label><select id="music"><option value="">无音乐</option><option value="music-light">轻快背景音乐</option><option value="music-calm">舒缓背景音乐</option></select>
<p><button id="start">开始自动剪辑</button></p></section>
<section class="card"><h2>2. 真实任务进度</h2><div class="progress"><div id="bar" class="bar"></div></div>
<p id="status" class="muted">尚未提交任务。</p><pre id="error"></pre></section>
<section id="result" class="card" hidden><h2>3. 实际成片</h2><video id="video" controls preload="metadata"></video>
<p><a id="download" download>下载 MP4</a></p><h3>时间线与执行摘要</h3><pre id="timeline"></pre></section>
</main><script>
let taskId=null;
const $=id=>document.getElementById(id);
async function json(url,opt){const r=await fetch(url,opt);const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.message||d.error_code||d.detail||('HTTP '+r.status));return d}
async function loadAssets(){
 const d=await json('/api/v1/media?limit=100');
 const root=$('assets'); root.innerHTML='';
 for(const a of d.items.filter(x=>x.status==='READY')){
  const l=document.createElement('label'); l.className='asset';
  l.innerHTML=`<input type="checkbox" value="${a.id}"> ${a.id}<br><span class="muted">${a.source_class} · ${a.container_format}</span>`;
  root.appendChild(l);
 }
 if(!d.items.length) root.textContent='没有可用素材。';
}
async function poll(){
 if(!taskId)return;
 try{
  const t=await json('/api/v1/media-tasks/'+taskId);
  $('bar').style.width=(t.progress??0)+'%';
  $('status').textContent=`${t.state} · ${t.stage} · 尝试 ${t.attempt}`;
  if(t.state==='SUCCEEDED'){
   const r=await json('/api/v1/auto-edit/runs/'+t.result_id);
   if(r.status==='SUCCEEDED'){
    $('bar').style.width='100%'; $('status').textContent='自动成片已完成并通过完整音视频解码校验。';
    const base='/api/v1/auto-edit/runs/'+r.run_id;
    $('video').src=base+'/content'; $('download').href=base+'/content'; $('result').hidden=false;
    const timeline=await json('/api/v1/storyopt/runs/'+r.storyopt_run_id+'/timeline');
    $('timeline').textContent=JSON.stringify({render:r,timeline},null,2); return;
   }
  }
  if(['FAILED','CANCELLED'].includes(t.state)){
   $('status').textContent='任务失败：'+(t.error_code||t.state); $('error').textContent=t.error_message||''; $('start').disabled=false; return;
  }
  setTimeout(poll,1200);
 }catch(e){$('status').textContent='轮询失败';$('error').textContent=String(e);}
}
$('start').onclick=async()=>{
 const ids=[...document.querySelectorAll('#assets input:checked')].map(x=>x.value);
 if(!ids.length){alert('请至少选择一个素材');return}
 $('start').disabled=true;$('error').textContent='';$('result').hidden=true;
 const music=$('music').value;
 try{
  const t=await json('/api/v1/auto-edit/tasks',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({task_type:'AUTO_EDIT',asset_ids:ids,prompt:$('prompt').value,requested_music_ids:music?[music]:[]})});
  taskId=t.task_id;$('status').textContent='任务已进入 MySQL 队列：'+taskId;poll();
 }catch(e){$('start').disabled=false;$('status').textContent='提交失败';$('error').textContent=String(e)}
};
loadAssets().catch(e=>{$('assets').textContent='素材读取失败';$('error').textContent=String(e)});
</script></body></html>"""
    )


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    if (
        not settings.auto_edit_enabled
        or not settings.auto_edit_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="AUTO_EDIT_API_DISABLED",
            message="Automatic edit API is disabled",
            status_code=403,
        )
    if request.url.hostname not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="AUTO_EDIT_API_LOCAL_ONLY",
            message="Automatic edit API requires loopback",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="AUTO_EDIT_API_ORIGIN_DENIED",
            message="Cross-origin automatic edit request denied",
            status_code=403,
        )
    return settings


def _service(request: Request) -> AutoEditService:
    settings = _settings(request)
    return AutoEditService(settings, _local_engine(request))


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_auto_edit(
    request: Request,
    body: AutoEditTaskInput,
) -> TaskStatus:
    settings = _settings(request)
    submission = TaskSubmission(
        media_scope=settings.resolved_media_scope_code,
        input=body,
        max_retries=1,
    )
    service = TaskService(settings, _local_engine(request))
    return await run_in_threadpool(service.submit, submission)


@router.get("/runs/{run_id}", response_model=AutoEditRunStatus)
def auto_edit_status(request: Request, run_id: UUID) -> AutoEditRunStatus:
    return AutoEditService(
        _settings(request),
        _local_engine(request),
    ).get(run_id)  # type: ignore[return-value]


@router.get("/runs/{run_id}/detail", response_model=AutoEditRunDetail)
def auto_edit_detail(request: Request, run_id: UUID) -> AutoEditRunDetail:
    return _service(request).detail(run_id)


@router.post("/runs/{run_id}/cancel", response_model=AutoEditRunStatus)
def auto_edit_cancel(request: Request, run_id: UUID) -> AutoEditRunStatus:
    return AutoEditService(
        _settings(request),
        _local_engine(request),
    ).cancel(run_id)  # type: ignore[return-value]


@router.post("/runs/{run_id}/retry", response_model=AutoEditRunStatus)
def auto_edit_retry(request: Request, run_id: UUID) -> AutoEditRunStatus:
    return AutoEditService(
        _settings(request),
        _local_engine(request),
    ).retry(run_id)  # type: ignore[return-value]


@router.get("/runs/{run_id}/content")
def auto_edit_content(request: Request, run_id: UUID) -> FileResponse:
    auto = _service(request).get(run_id)
    render_id = auto.get("render_run_id")
    if render_id is None:
        raise MediaError(
            code="AUTO_EDIT_OUTPUT_NOT_READY",
            message="Automatic edit MP4 is not available",
            status_code=409,
        )
    _status, path = StoryRenderService(
        _settings(request),
        _local_engine(request),
    ).content(UUID(str(render_id)))
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"coframe-auto-{run_id}.mp4",
    )
