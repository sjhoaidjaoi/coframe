"""Loopback-only lightweight annotation helper."""

from __future__ import annotations

import hashlib
import html
import json
import mimetypes
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import Request, urlopen

from coframe_evaluation.shot_dataset.endpoint_review import EndpointSelection, verify_endpoints
from coframe_evaluation.shot_dataset.frames import (
    FRAME_INDEX_VERSION,
    FrameAsset,
    FrameIndexError,
    FrameIndexRecord,
    FrameIndexStore,
    format_media_time_us,
    media_ticks_to_us,
    parse_seconds_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl
from coframe_evaluation.shot_dataset.media import resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    AnnotationRecord,
    AnnotationWorkpacket,
    DatasetManifest,
    ProbeRecord,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file


def _assets(paths: DatasetPaths, asset_ids: set[str] | None = None) -> dict[str, dict[str, object]]:
    packet = AnnotationWorkpacket.model_validate(read_json(paths.annotations / "workpacket.json"))
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    probes = {
        row.asset_id: row
        for row in (
            ProbeRecord.model_validate(raw)
            for raw in read_jsonl(paths.metadata / "probe_results.jsonl")
        )
    }
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    result: dict[str, dict[str, object]] = {}
    for item in packet.items:
        if asset_ids is not None and item.asset_id not in asset_ids:
            continue
        asset = by_id[item.asset_id]
        probe = probes[item.asset_id]
        result[item.asset_id] = {
            "asset_id": item.asset_id,
            "source_work_id": item.source_work_id,
            "title": asset.title,
            "duration_us": probe.duration_us,
            "time_base_num": probe.time_base.num,
            "time_base_den": probe.time_base.den,
            "first_pts": probe.timing.first_pts,
            "first_pts_seconds": probe.timing.first_frame_pts_seconds,
            "frame_rate": probe.frame_rate,
            "frame_count": probe.timing.frame_count,
            "cadence": probe.timing.cadence,
            "source_sha256": asset.sha256,
            "media_path": resolve_asset_path(paths.repo_root, asset),
            "contact_sheet": paths.contact_sheets / f"{item.asset_id}.jpg",
        }
    return result


def _assert_annotation_frame(
    annotation: AnnotationRecord,
    records: list[FrameIndexRecord],
    prefix: str,
) -> None:
    if prefix == "boundary":
        frame_index = annotation.frame_index
        pts = annotation.pts
        time_us = annotation.presentation_time_us
        display_time = annotation.presentation_time
    else:
        frame_index = getattr(annotation, f"{prefix}_frame_index")
        pts = getattr(annotation, f"{prefix}_pts")
        time_us = getattr(annotation, f"{prefix}_time_us")
        display_time = getattr(annotation, f"{prefix}_time")
    if frame_index is None or pts is None or time_us is None or display_time is None:
        raise ValueError(f"{prefix} frame identity is incomplete")
    if frame_index < 0 or frame_index >= len(records):
        raise ValueError(f"{prefix} frame_index is outside the asset frame index")
    record = records[frame_index]
    if prefix == "end" and annotation.end_boundary_mode == "LAST_INCLUDED_FRAME":
        end_pts = annotation.end_pts
        if end_pts is None or record.pts >= end_pts:
            raise ValueError("end frame is not the last displayed frame before the interval end")
        if frame_index + 1 < len(records) and records[frame_index + 1].pts < end_pts:
            raise ValueError("end frame is not the last displayed frame before the interval end")
        if (
            record.time_base_num != annotation.time_base_num
            or record.time_base_den != annotation.time_base_den
        ):
            raise ValueError("end frame time base does not match the annotation")
        end_us = media_ticks_to_us(
            end_pts, TimeBase(num=record.time_base_num, den=record.time_base_den)
        )
        if time_us != end_us or display_time != format_media_time_us(end_us):
            raise ValueError("exclusive end PTS does not match the annotation time")
        return
    if (
        record.pts != pts
        or record.presentation_time_us != time_us
        or record.presentation_time != display_time
        or record.time_base_num != annotation.time_base_num
        or record.time_base_den != annotation.time_base_den
    ):
        raise ValueError(f"{prefix} frame identity does not match the source frame index")


def validate_annotation_frames(
    annotation: AnnotationRecord, records: list[FrameIndexRecord]
) -> None:
    if annotation.boundary_type == "HARD_CUT":
        _assert_annotation_frame(annotation, records, "boundary")
    elif annotation.start_pts is not None:
        _assert_annotation_frame(annotation, records, "start")
        _assert_annotation_frame(annotation, records, "end")


GRADUAL_TYPES = frozenset({"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"})


def annotation_conflicts(records: list[AnnotationRecord]) -> list[dict[str, object]]:
    """Find duplicate observations that cannot coexist in one independent pass."""
    conflicts: list[dict[str, object]] = []
    seen_ids: dict[str, str] = {}
    for row in records:
        if row.annotation_id in seen_ids:
            conflicts.append(
                {
                    "kind": "DUPLICATE_ANNOTATION_ID",
                    "asset_id": row.asset_id,
                    "annotation_ids": [row.annotation_id],
                }
            )
        seen_ids[row.annotation_id] = row.asset_id
    by_asset: dict[str, list[AnnotationRecord]] = {}
    for row in records:
        by_asset.setdefault(row.asset_id, []).append(row)
    for asset_id, rows in by_asset.items():
        hard_cuts: dict[int, AnnotationRecord] = {}
        gradual: list[AnnotationRecord] = []
        for row in rows:
            if row.boundary_type == "HARD_CUT" and row.boundary_pts is not None:
                prior = hard_cuts.get(row.boundary_pts)
                if prior is not None:
                    conflicts.append(
                        {
                            "kind": "DUPLICATE_HARD_CUT",
                            "asset_id": asset_id,
                            "boundary_pts": row.boundary_pts,
                            "annotation_ids": [prior.annotation_id, row.annotation_id],
                        }
                    )
                hard_cuts[row.boundary_pts] = row
            elif row.boundary_type in GRADUAL_TYPES:
                gradual.append(row)
        for index, left in enumerate(gradual):
            assert left.start_pts is not None and left.end_pts is not None
            for right in gradual[index + 1 :]:
                assert right.start_pts is not None and right.end_pts is not None
                if max(left.start_pts, right.start_pts) < min(left.end_pts, right.end_pts):
                    conflicts.append(
                        {
                            "kind": "OVERLAPPING_GRADUAL_INTERVALS",
                            "asset_id": asset_id,
                            "intervals": [
                                [left.start_pts, left.end_pts],
                                [right.start_pts, right.end_pts],
                            ],
                            "annotation_ids": [left.annotation_id, right.annotation_id],
                        }
                    )
        for cut in hard_cuts.values():
            assert cut.boundary_pts is not None
            for interval in gradual:
                assert interval.start_pts is not None and interval.end_pts is not None
                if interval.start_pts <= cut.boundary_pts < interval.end_pts:
                    conflicts.append(
                        {
                            "kind": "HARD_CUT_INSIDE_GRADUAL_INTERVAL",
                            "asset_id": asset_id,
                            "boundary_pts": cut.boundary_pts,
                            "interval": [interval.start_pts, interval.end_pts],
                            "annotation_ids": [cut.annotation_id, interval.annotation_id],
                        }
                    )
    return conflicts


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoFrame Phase 03.1 GT annotation helper</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#15181d;color:#e9edf2}
header{padding:16px 24px;background:#1f242c;border-bottom:1px solid #343b45}
main{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:20px;padding:20px}
video{width:100%;max-height:54vh;background:#000}
aside{background:#1f242c;padding:16px;border-radius:10px}
label{display:block;margin:10px 0 4px;color:#b8c1ce}
[hidden]{display:none!important}
select,input,textarea,button{font:inherit;width:100%;box-sizing:border-box}
select,input,textarea{background:#12151a;color:#e9edf2;border:1px solid #46505d;padding:7px;border-radius:6px}
button{margin-top:8px;padding:8px;background:#2979ff;color:white;border:0;border-radius:6px;cursor:pointer}
button.secondary{background:#3b4552}.row{display:flex;gap:8px}.row>*{flex:1}
#notice{padding:8px;background:#173b2a;color:#a8edc0;border-radius:6px;margin:8px 0}
#status{min-height:2em;color:#8dd39c;white-space:pre-wrap}
#exactMeta{padding:10px;background:#101318;border-radius:6px;line-height:1.6}
#exactFrame{width:100%;max-height:44vh;object-fit:contain;background:#000}
img{max-width:100%;border-radius:6px}.meta{font-size:13px;color:#aab3c0}
.mono{font-family:ui-monospace,Consolas,monospace}
@media(max-width:900px){main{grid-template-columns:1fr}}
</style>
</head>
<body>
<header><strong>CoFrame Phase 03.1 GT-01</strong> · 真实 PTS 逐帧人工标注辅助页（本地回环）</header>
<main>
<section>
  <video id="video" controls preload="metadata"></video>
  <div id="notice">视频元素仅用于粗略播放和定位。逐帧按钮、边界取样与导出身份均来自服务端 FFprobe 帧索引和 FFmpeg 精确帧预览，不使用平均 FPS。</div>
  <div class="row">
    <button onclick="step(-1)">上一真实显示帧</button>
    <button onclick="step(1)">下一真实显示帧</button>
    <button class="secondary" onclick="sampleAtPlayhead()">从播放位置取样</button>
    <button class="secondary" onclick="setStart()">记录起点帧</button>
    <button class="secondary" onclick="setEnd()" id="markEnd">记录终点/硬切帧</button>
  </div>
  <div class="row">
    <input id="frameJumpAny" type="number" min="0" step="1" placeholder="输入显示帧号">
    <button class="secondary" onclick="jumpToAnyFrame()">精确跳转</button>
  </div>
  <img id="exactFrame" alt="exact decoded source frame">
  <div id="exactMeta" class="mono">尚未解析精确帧</div>
  <img id="contact" alt="contact sheet">
</section>
<aside>
  <label>素材</label><select id="asset"></select>
  <div class="meta" id="assetMeta"></div>
  <label>标注员（匿名 ID）</label><input id="annotator" value="ANNOTATOR_A">
  <label id="boundaryTypeLabel">类别</label>
  <select id="boundaryType">
    <option>HARD_CUT</option><option>FADE_IN</option><option>FADE_OUT</option>
    <option>DISSOLVE</option><option>WIPE</option><option>OTHER_GRADUAL</option>
    <option>CONTINUOUS</option><option>FLASH_NEGATIVE</option><option>MOTION_NEGATIVE</option>
    <option>OCCLUSION_NEGATIVE</option><option>EXPOSURE_NEGATIVE</option><option>UNCERTAIN</option>
  </select>
  <label>播放器相对时间（仅用于粗略定位）</label><input id="currentTime" readonly>
  <label>精确 frame_index / PTS</label><input id="frameIdentity" readonly>
  <label>已记录起点帧</label><input id="startPts" readonly>
  <label id="endPtsLabel">已记录终点/硬切帧</label><input id="endPts" readonly>
  <label>证据说明</label><textarea id="notes" rows="3" placeholder="描述画面、闪光、运动、遮挡或不确定原因"></textarea>
  <label>记录状态</label>
  <select id="annotationStatus"><option>IN_PROGRESS</option><option>COMPLETE</option></select>
  <label>人工判断确定性（与记录状态独立）</label>
  <select id="annotatorCertainty">
    <option>UNCERTAIN</option><option>PROBABLE</option><option>CERTAIN</option>
  </select>
  <button id="addAnnotation" onclick="addRecord()">加入待导出标注</button>
  <button id="exportAnnotation" class="secondary" onclick="exportJsonl()">校验并导出 JSONL</button>
  <label>本素材已记录标注</label>
  <select id="recordList" size="5"></select>
  <div class="row">
    <button class="secondary" onclick="loadSelectedRecord()">载入修改</button>
    <button class="secondary" onclick="deleteSelectedRecord()">删除选中</button>
    <button class="secondary" onclick="undoLastRecordChange()">撤销上一步</button>
  </div>
  <div id="endpointControls" hidden>
    <label for="frameJump">定位到显示帧号（从 0 开始）</label>
    <input id="frameJump" type="number" min="0" step="1">
    <button class="secondary" onclick="jumpToEndpointFrame()">精确跳转</button>
    <label for="endpointMode">结束模式</label>
    <select id="endpointMode">
      <option value="">请选择</option>
      <option value="BOUNDARY_FRAME">BOUNDARY_FRAME · 选中帧排除</option>
      <option value="LAST_INCLUDED_FRAME">LAST_INCLUDED_FRAME · 选中帧纳入</option>
    </select>
    <button id="previewEndpoints" onclick="checkEndpoints()">核对端点</button>
    <pre id="endpointPreview" aria-live="polite" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>
    <label><input id="confirmEndpoints" type="checkbox" style="width:auto" disabled>
      我已独立复看本轮素材，并确认上方端点和区间</label>
    <button id="downloadEndpoints" onclick="checkEndpoints(true)" disabled>下载端点确认 JSON</button>
    <p id="endpointStatus" role="status"></p>
  </div>
  <div id="pilotControls" hidden>
    <p id="pilotPass" class="meta" hidden></p>
    <label id="pilotReviewedLabel"><input id="pilotReviewed" type="checkbox" style="width:auto"> 我已完整观看本素材至结尾</label>
    <label id="pilotBoundariesLabel"><input id="pilotBoundariesChecked" type="checkbox" style="width:auto"> 我已检查全部疑似边界</label>
    <label id="pilotNoBoundaryLabel"><input id="pilotNoBoundary" type="checkbox" style="width:auto"> 本素材无切点；我明确声明已完整观察</label>
    <p id="assetCompletionStatus" class="meta" aria-live="polite"></p>
    <p id="pilotProgress" class="meta" aria-live="polite"></p>
    <p id="pilotStorage" class="meta" role="status"></p>
    <p id="pilotExport" class="meta" role="status"></p>
  </div>
  <button id="downloadReceipt" class="secondary" hidden onclick="downloadValidationReceipt()">下载导出摘要校验回执</button>
  <p id="status"></p>
  <p class="meta" id="annotationHelp">导出记录状态为 IN_PROGRESS，完成后须经双人标注和仲裁流程。真实 Ground Truth 不会由播放器或算法自动生成。</p>
</aside>
</main>
<script>
let assets={}, selectedFrame=null, requestedIndex=null, frameRequestToken=0;
let pendingStart=null, pendingEnd=null, records=[];
let editingIndex=null, undoStack=[], lastExportReceipt=null;
let activeFrameRequest=null, autoResolveTimer=null, programmaticSeek=null;
const pilot=null;
const endpointReview=pilot?.endpoint_review;
let endpointCheckToken=0, endpointPreviewed=false;
let pilotDraft={assetId:null,records:[],assets:{}}, canSaveDraft=true;
const AUTO_RESOLVE_DELAY_MS=120, PROGRAMMATIC_SEEK_TOLERANCE_SECONDS=0.000001;
const $=id=>document.getElementById(id), video=$("video");
function currentAsset(){return assets[$("asset").value]}
const CUT_TYPES=new Set(["HARD_CUT","FADE_IN","FADE_OUT","DISSOLVE","WIPE","OTHER_GRADUAL"]);
function assetCompletionState(id,stored=null){
  const state=stored||pilotDraft.assets[id]||{};
  const rows=records.filter(row=>row.asset_id===id);
  const uncertain=rows.filter(row=>row.boundary_type==="UNCERTAIN"||row.annotator_certainty==="UNCERTAIN");
  const hasCut=rows.some(row=>CUT_TYPES.has(row.boundary_type));
  const reviewed=state.reviewed===true, boundariesChecked=state.boundariesChecked===true;
  const noBoundary=state.noBoundaryDeclared===true&&!hasCut;
  const declarationsComplete=reviewed&&boundariesChecked&&(hasCut||noBoundary);
  let status="IN_PROGRESS";
  if(uncertain.length&&declarationsComplete)status="NEEDS_ARBITRATION";
  else if(declarationsComplete&&rows.every(row=>row.annotation_status==="COMPLETE"))status="COMPLETE";
  return {status,rows,uncertain,hasCut,reviewed,boundariesChecked,noBoundary,
    completeObservationDeclared:reviewed&&(hasCut||noBoundary)};
}
function saveDraft(){
  if(!pilot)return;
  const id=currentAsset()?.asset_id;
  if(!id)return;
  pilotDraft.records=records;
  pilotDraft.assetId=id;
  const previous=pilotDraft.assets[id]||{};
  pilotDraft.assets[id]={frameIndex:selectedFrame?.frame_index??previous.frameIndex??0,
    start:pendingStart,end:pendingEnd,type:$("boundaryType").value,notes:$("notes").value,
    annotationStatus:$("annotationStatus").value,certainty:$("annotatorCertainty").value,
    reviewed:$("pilotReviewed").checked,boundariesChecked:$("pilotBoundariesChecked").checked,
    noBoundaryDeclared:$("pilotNoBoundary").checked};
  pilotDraft.undoStack=undoStack.slice(-20);
  pilotDraft.lastExportReceipt=lastExportReceipt;
  if(endpointReview)pilotDraft.assets[id].endpointMode=$("endpointMode").value;
  const completion=assetCompletionState(id,pilotDraft.assets[id]);
  $("assetCompletionStatus").textContent=`素材级状态 ${completion.status} · `+
    `完整观看 ${completion.reviewed?"已声明":"未声明"} · `+
    `疑似边界 ${completion.boundariesChecked?"已检查":"未检查"} · `+
    `不确定项 ${completion.uncertain.length}`;
  const reviewed=Object.keys(assets).filter(key=>pilotDraft.assets[key]?.reviewed).length;
  $("pilotProgress").textContent=`已复看 ${reviewed}/${Object.keys(assets).length} 段 · 当前素材已加入 ${records.filter(row=>row.asset_id===id).length} 条 · 全部 ${records.length} 条`;
  if(!canSaveDraft)return;
  try{
    localStorage.setItem(pilot.storage_key,JSON.stringify(pilotDraft));
    $("pilotStorage").textContent="草稿已保存到此浏览器";
  }catch{
    $("pilotStorage").textContent="草稿保存失败，请立即导出并检查浏览器存储";
  }
}
function initPilot(select){
  $("pilotControls").hidden=false;
  if(pilot.pass_id){
    $("pilotPass").hidden=false;
    $("pilotPass").textContent=`同一标注员独立观察 · ${pilot.pass_id}`;
  }else{
    $("pilotPass").hidden=false;
    $("pilotPass").textContent=`独立人工标注 · ${pilot.annotator_id}`;
  }
  $("annotator").value=pilot.annotator_id;
  $("annotator").readOnly=true;
  if(endpointReview){
    for(const id of ["boundaryTypeLabel","boundaryType","addAnnotation","exportAnnotation",
      "annotationHelp","pilotReviewedLabel","pilotBoundariesLabel","pilotNoBoundaryLabel",
      "assetCompletionStatus","pilotProgress","pilotExport"])$(id).hidden=true;
    $("endpointControls").hidden=false;
    $("markEnd").textContent=$("endPtsLabel").textContent="记录结束帧";
    $("notes").placeholder="记录本轮独立观察到的起点变化、终点及纳入理由";
    $("endpointMode").addEventListener("change",()=>{resetEndpointCheck();saveDraft()});
    $("confirmEndpoints").addEventListener("change",updateEndpointDownload);
    $("notes").addEventListener("input",updateEndpointDownload);
  }
  try{
    const saved=JSON.parse(localStorage.getItem(pilot.storage_key)||"null");
    if(saved!==null){
      if(!Array.isArray(saved.records)||!saved.assets||typeof saved.assets!=="object")throw new Error("invalid draft");
      pilotDraft=saved;records=pilotDraft.records;
      undoStack=Array.isArray(saved.undoStack)?saved.undoStack.slice(-20):[];
      lastExportReceipt=saved.lastExportReceipt||null;
      if(lastExportReceipt){
        $("downloadReceipt").hidden=false;
      }
      if(Object.hasOwn(assets,saved.assetId))select.value=saved.assetId;
    }
  }catch{
    canSaveDraft=false;
    $("pilotStorage").textContent="旧草稿无法读取，已暂停自动保存以保留原草稿";
  }
  for(const [id,event] of [["notes","input"],["boundaryType","change"],
    ["annotatorCertainty","change"],["pilotReviewed","change"],
    ["pilotBoundariesChecked","change"],["pilotNoBoundary","change"]]){
    $(id).addEventListener(event,saveDraft);
  }
  window.addEventListener("storage",event=>{
    if(event.key!==pilot.storage_key)return;
    canSaveDraft=false;
    $("pilotStorage").textContent="另一标签页更新了同一草稿。本页暂停自动保存，请确认后刷新";
  });
  document.addEventListener("keydown",event=>{
    if(event.defaultPrevented||event.isComposing||event.ctrlKey||event.altKey||event.metaKey||event.shiftKey||
        event.target.closest("input,textarea,select,[contenteditable]"))return;
    const actions={ArrowLeft:()=>step(-1),ArrowRight:()=>step(1),"[":setStart,"]":setEnd};
    if(Object.hasOwn(actions,event.key)){
      event.preventDefault();actions[event.key]();
    }else if(/^[123]$/.test(event.key)&&select.options[Number(event.key)-1]){
      event.preventDefault();select.selectedIndex=Number(event.key)-1;switchAsset();
    }
  });
}
async function jsonResponse(response){
  const payload=await response.json();
  if(!response.ok) throw new Error(payload.error?.message||payload.message||response.statusText);
  return payload;
}
function cancelScheduledAutoResolve(){
  if(autoResolveTimer!==null)clearTimeout(autoResolveTimer);
  autoResolveTimer=null;
}
function cancelActiveFrameRequest(){
  if(activeFrameRequest)activeFrameRequest.controller.abort();
  activeFrameRequest=null;
  frameRequestToken++;
}
function isCurrentRequest(request){
  return activeFrameRequest===request&&request.token===frameRequestToken&&request.assetId===currentAsset()?.asset_id;
}
function beginFrameRequest(kind,assetId,expectedIndex=null){
  if(activeFrameRequest)activeFrameRequest.controller.abort();
  const request={token:++frameRequestToken,assetId,kind,expectedIndex,controller:new AbortController()};
  activeFrameRequest=request;
  return request;
}
async function loadAssets(){
  assets=await fetch("/api/assets").then(r=>r.json());
  const select=$("asset");
  for(const [id,a] of Object.entries(assets)){
    const option=document.createElement("option"); option.value=id;
    option.textContent=a.asset_id+" · "+a.title; select.appendChild(option);
  }
  if(pilot)initPilot(select);
  select.onchange=switchAsset; switchAsset();
}
function resetSelection(){
  selectedFrame=null;requestedIndex=null;pendingStart=null;pendingEnd=null;
  $("exactFrame").removeAttribute("src");$("exactMeta").textContent="正在建立真实帧索引...";
  $("frameIdentity").value="";$("startPts").value="";$("endPts").value="";
}
function switchAsset(){
  const a=currentAsset(); if(!a)return;
  cancelScheduledAutoResolve();cancelActiveFrameRequest();programmaticSeek=null;
  editingIndex=null;
  resetSelection();
  const saved=pilot?pilotDraft.assets[a.asset_id]:null;
  if(pilot){
    pendingStart=saved?.start?.asset_id===a.asset_id?saved.start:null;
    pendingEnd=saved?.end?.asset_id===a.asset_id?saved.end:null;
    $("startPts").value=pendingStart?frameSummary(pendingStart):"";
    $("endPts").value=pendingEnd?frameSummary(pendingEnd):"";
    $("notes").value=saved?.notes??"";
    $("boundaryType").value=saved?.type??"HARD_CUT";
    $("annotationStatus").value=saved?.annotationStatus??"IN_PROGRESS";
    $("annotatorCertainty").value=saved?.certainty||"PROBABLE";
    $("pilotReviewed").checked=saved?.reviewed===true;
    $("pilotBoundariesChecked").checked=saved?.boundariesChecked===true;
    $("pilotNoBoundary").checked=saved?.noBoundaryDeclared===true;
    if(endpointReview){
      $("endpointMode").value=saved?.endpointMode??"";
      $("frameJump").max=a.frame_count-1;
      resetEndpointCheck();
    }
    saveDraft();
  }
  $("frameJumpAny").max=a.frame_count-1;
  renderRecordList();
  video.src="/media/"+encodeURIComponent(a.asset_id);
  if(endpointReview)$("contact").hidden=true;
  else $("contact").src="/contact/"+encodeURIComponent(a.asset_id);
  $("assetMeta").textContent=`${a.cadence} · ${a.frame_rate} 标称 · PTS ${a.time_base_num}/${a.time_base_den} · ${a.frame_count} 显示帧 · first PTS ${a.first_pts} · source ${a.source_sha256.slice(0,12)}…${a.frame_index_sha256?" · index "+a.frame_index_sha256.slice(0,12)+"…":""}`;
  const assetId=a.asset_id;
  video.onloadedmetadata=()=>{
    if(currentAsset()?.asset_id!==assetId)return;
    if(endpointReview)return;
    if(Number.isInteger(saved?.frameIndex))goToFrame(saved.frameIndex);
    else resolveAt(0,{kind:"auto"});
  };
  if(endpointReview)goToFrame(saved?.frameIndex??0);
}
function updateTime(){$("currentTime").value=video.currentTime.toFixed(6)}
video.addEventListener("timeupdate",updateTime);
function autoResolveAllowed(){
  return activeFrameRequest===null||activeFrameRequest.kind==="auto";
}
function scheduleAutoResolve(){
  if(!autoResolveAllowed())return;
  cancelScheduledAutoResolve();
  autoResolveTimer=setTimeout(()=>{
    autoResolveTimer=null;
    if(autoResolveAllowed())resolveAt(video.currentTime,{kind:"auto"});
  },AUTO_RESOLVE_DELAY_MS);
}
video.addEventListener("pause",scheduleAutoResolve);
video.addEventListener("seeked",()=>{
  const target=programmaticSeek;
  if(target&&target.assetId===currentAsset()?.asset_id&&
      Math.abs(video.currentTime-target.seconds)<=PROGRAMMATIC_SEEK_TOLERANCE_SECONDS){
    programmaticSeek=null;
    return;
  }
  programmaticSeek=null;
  scheduleAutoResolve();
});
function showFrame(data){
  selectedFrame=data.frame;requestedIndex=selectedFrame.frame_index;
  $("exactFrame").src=data.image_url+"?v="+data.image_sha256;
  $("frameIdentity").value=`#${selectedFrame.frame_index} · PTS ${selectedFrame.pts} · ${selectedFrame.presentation_time}`;
  $("exactMeta").textContent=`frame_index=${selectedFrame.frame_index} · pts=${selectedFrame.pts} · time_base=${selectedFrame.time_base_num}/${selectedFrame.time_base_den} · presentation=${selectedFrame.presentation_time} · relative_us=${selectedFrame.relative_time_us} · decoded_pts=${data.decoded_pts} · preview=${data.image_sha256.slice(0,16)}…`;
  const targetSeconds=Number(data.relative_time_seconds);
  if(Math.abs(video.currentTime-targetSeconds)<=PROGRAMMATIC_SEEK_TOLERANCE_SECONDS){
    programmaticSeek=null;
  }else{
    programmaticSeek={assetId:currentAsset()?.asset_id,seconds:targetSeconds};
  }
  video.currentTime=targetSeconds;updateTime();
  saveDraft();
}
async function fetchFrame(url,{kind,assetId,expectedIndex=null}){
  const request=beginFrameRequest(kind,assetId,expectedIndex);
  $("status").textContent=kind==="auto"?"正在解析播放位置...":"正在解码精确帧...";
  try{
    const data=await jsonResponse(await fetch(url,{signal:request.controller.signal}));
    if(!isCurrentRequest(request))return null;
    if(expectedIndex!==null&&data.frame.frame_index!==expectedIndex){
      throw new Error(`服务端返回帧 ${data.frame.frame_index}，与目标 ${expectedIndex} 不一致`);
    }
    showFrame(data);$("status").textContent="精确帧已由服务端 PTS 索引确认";return data;
  }catch(error){
    if(isCurrentRequest(request)&&error.name!=="AbortError"){
      $("status").textContent="精确定位失败："+error.message;
    }
    return null;
  }finally{
    if(activeFrameRequest===request)activeFrameRequest=null;
  }
}
async function resolveAt(relativeSeconds,{kind="auto"}={}){
  const a=currentAsset();if(!a)return null;
  if(kind==="auto"&&!autoResolveAllowed())return null;
  return fetchFrame(`/api/frame-at?asset_id=${encodeURIComponent(a.asset_id)}&relative_time_seconds=${encodeURIComponent(Number(relativeSeconds).toFixed(6))}`,{kind,assetId:a.asset_id});
}
async function goToFrame(index,{kind="navigation"}={}){
  const a=currentAsset();if(!a)return null;
  cancelScheduledAutoResolve();
  const clamped=Math.max(0,Math.min(Number(index),a.frame_count-1));
  requestedIndex=clamped;
  return fetchFrame(`/api/frame?asset_id=${encodeURIComponent(a.asset_id)}&index=${clamped}`,{kind,assetId:a.asset_id,expectedIndex:clamped});
}
function sampleAtPlayhead(){
  cancelScheduledAutoResolve();video.pause();
  return resolveAt(video.currentTime,{kind:"explicit"});
}
function step(direction){
  cancelScheduledAutoResolve();video.pause();
  const base=requestedIndex===null?0:requestedIndex;
  return goToFrame(base+Number(direction));
}
function requireFrame(){if(!selectedFrame||(pilot&&activeFrameRequest)){$("status").textContent="请等待精确显示帧确认";return null}return selectedFrame}
function frameSummary(frame){return `#${frame.frame_index} PTS ${frame.pts} ${frame.presentation_time}`}
function frameFromRecord(row,prefix){
  const index=row[prefix+"_frame_index"],pts=row[prefix+"_pts"],time=row[prefix+"_time"];
  if(!Number.isInteger(index)||!Number.isInteger(pts)||typeof time!=="string")return null;
  return {frame_index:index,pts,presentation_time:time,presentation_time_us:row[prefix+"_time_us"]};
}
function rowLabel(row,index){
  const point=row.boundary_type==="HARD_CUT"?"#"+row.frame_index:"#"+row.start_frame_index+"–#"+row.end_frame_index;
  return `${index+1}. ${row.boundary_type} ${point} · ${row.annotation_status}`;
}
function renderRecordList(){
  const select=$("recordList"),asset=currentAsset(),previous=select.value;
  while(select.children.length)select.removeChild(select.children[0]);
  const rows=asset?records.filter(row=>row.asset_id===asset.asset_id):[];
  rows.forEach(row=>{
    const absoluteIndex=records.indexOf(row);
    const option=document.createElement("option");option.value=absoluteIndex;
    option.textContent=rowLabel(row,rows.indexOf(row));select.appendChild(option);
  });
  if(Number.isInteger(editingIndex))select.value=editingIndex;
  else if(previous&&Object.hasOwn(select.options||{},previous))select.value=previous;
}
function recordSnapshot(){
  return JSON.stringify({records,pendingStart,pendingEnd,editingIndex});
}
function pushUndoSnapshot(){
  undoStack.push(recordSnapshot());
  if(undoStack.length>20)undoStack.shift();
}
function restoreRecordState(serialized){
  const state=JSON.parse(serialized);
  records=state.records;pendingStart=state.pendingStart;pendingEnd=state.pendingEnd;
  editingIndex=state.editingIndex??null;
  $("startPts").value=pendingStart?frameSummary(pendingStart):"";
  $("endPts").value=pendingEnd?frameSummary(pendingEnd):"";
  renderRecordList();saveDraft();
}
function loadSelectedRecord(){
  const index=Number($("recordList").value);
  if(!Number.isInteger(index)||!records[index]){$("status").textContent="请选择本素材中的标注";return}
  const row=records[index];editingIndex=index;
  $("boundaryType").value=row.boundary_type;
  $("annotationStatus").value=row.annotation_status;
  $("annotatorCertainty").value=row.annotator_certainty;
  $("notes").value=row.evidence_notes;
  pendingStart=frameFromRecord(row,"start");
  pendingEnd=row.boundary_type==="HARD_CUT"?frameFromRecord(row,"end")||{
    frame_index:row.frame_index,pts:row.boundary_pts,
    presentation_time:row.presentation_time,presentation_time_us:row.presentation_time_us
  }:frameFromRecord(row,"end");
  $("startPts").value=pendingStart?frameSummary(pendingStart):"";
  $("endPts").value=pendingEnd?frameSummary(pendingEnd):"";
  $("addAnnotation").textContent="保存当前标注修改";
  $("status").textContent="已载入标注，请修改后保存；原记录 ID 和创建时间会保留";
  saveDraft();
}
function deleteSelectedRecord(){
  const index=Number($("recordList").value);
  if(!Number.isInteger(index)||!records[index]){$("status").textContent="请选择本素材中的标注";return}
  pushUndoSnapshot();records.splice(index,1);editingIndex=null;
  $("addAnnotation").textContent="加入待导出标注";
  renderRecordList();saveDraft();$("status").textContent="已删除选中标注，可撤销";
}
function undoLastRecordChange(){
  if(!undoStack.length){$("status").textContent="没有可撤销的记录修改";return}
  restoreRecordState(undoStack.pop());
  $("status").textContent="已撤销上一步记录修改";
}
function setStart(){const frame=requireFrame();if(!frame)return;pendingStart=frame;$("startPts").value=frameSummary(frame);if(endpointReview)resetEndpointCheck();saveDraft()}
function setEnd(){const frame=requireFrame();if(!frame)return;pendingEnd=frame;$("endPts").value=frameSummary(frame);if(endpointReview)resetEndpointCheck();saveDraft()}
function jumpToEndpointFrame(){
  const input=$("frameJump");
  if(!input.value||!input.reportValidity())return;
  video.pause();goToFrame(input.valueAsNumber);
}
function jumpToAnyFrame(){
  const input=$("frameJumpAny");
  if(!input.value||!input.reportValidity())return;
  video.pause();goToFrame(input.valueAsNumber);
}
function updateEndpointDownload(){
  $("downloadEndpoints").disabled=!endpointPreviewed||!$("confirmEndpoints").checked||!$("notes").value.trim();
}
function resetEndpointCheck(){
  endpointCheckToken++;endpointPreviewed=false;
  $("endpointPreview").textContent=$("endpointStatus").textContent="";
  $("confirmEndpoints").checked=false;$("confirmEndpoints").disabled=true;
  updateEndpointDownload();
}
async function checkEndpoints(confirmed=false){
  if(confirmed&&$("downloadEndpoints").disabled)return;
  if(!confirmed)resetEndpointCheck();
  const mode=$("endpointMode").value;
  if(!pendingStart||!pendingEnd||!mode){
    $("endpointStatus").textContent="请记录起点、结束帧并选择结束模式";
    return;
  }
  const token=++endpointCheckToken;
  const evidence=$("notes").value;
  $("endpointStatus").textContent="正在核对冻结帧索引…";
  if(confirmed)$("downloadEndpoints").disabled=true;
  try{
    const response=await fetch("/api/endpoint-review",{method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({
        start_frame_index:pendingStart.frame_index,end_frame_index:pendingEnd.frame_index,
        end_boundary_mode:mode,owner_confirmed:confirmed,evidence_notes:confirmed?evidence:""
      })});
    const result=await jsonResponse(response);
    if(token!==endpointCheckToken)return;
    const {start_frame:start,selected_end_frame:end,exclusive_end:exclusive}=result;
    $("endpointPreview").textContent=[
      result.pass_id+" · "+result.asset_id,
      "原始记录 "+result.origin_annotation_id,
      "时间基 "+result.time_base_num+"/"+result.time_base_den,
      "起点 "+frameSummary(start)+" · "+start.presentation_time_us+" µs",
      "选中结束帧 "+frameSummary(end)+" · "+end.presentation_time_us+" µs",
      "模式 "+result.end_boundary_mode,
      "右开端点 PTS "+exclusive.pts+" · "+exclusive.presentation_time+" · "+exclusive.presentation_time_us+" µs",
      "纳入最后显示帧："+(result.final_display_frame_included?"是":"否")
    ].join("\n");
    endpointPreviewed=true;$("confirmEndpoints").disabled=false;
    if(confirmed){
      if(!$("confirmEndpoints").checked||$("notes").value!==evidence){
        $("endpointStatus").textContent="确认信息已变化，请重新确认";return;
      }
      const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)+"\n"],{type:"application/json"}));
      const link=document.createElement("a");link.href=url;
      link.download=result.pilot_id+"-confirmation-"+crypto.randomUUID().slice(0,8)+".json";
      link.click();URL.revokeObjectURL(url);
    }
    $("endpointStatus").textContent=confirmed?"端点确认 JSON 已下载":"帧身份已核对，请人工确认画面证据";
  }catch(error){
    if(token===endpointCheckToken)$("endpointStatus").textContent="端点核对失败："+error.message;
  }finally{
    if(token===endpointCheckToken)updateEndpointDownload();
  }
}
function setPointFields(row,prefix,frame){
  row[prefix+"_pts"]=frame.pts;
  row[prefix+"_frame_index"]=frame.frame_index;
  row[prefix+"_time_us"]=frame.presentation_time_us;
  row[prefix+"_time"]=frame.presentation_time;
}
function addRecord(){
  const a=currentAsset(),type=$("boundaryType").value,notes=$("notes").value.trim();
  if(!notes){alert("请填写证据说明");return}
  const label=pilot?.pass_id?`${pilot.annotator_id}-${pilot.pass_id}`:pilot?.annotator_id;
  const existing=Number.isInteger(editingIndex)?records[editingIndex]:null;
  const now=new Date().toISOString();
  const row={schema_version:"coframe.shot-annotation/v1",annotation_id:existing?.annotation_id||(pilot?`${label}-${crypto.randomUUID()}`:"manual-"+Date.now()),
    asset_id:a.asset_id,source_work_id:a.source_work_id,annotation_version:"shot-annotation/v1.1",
    frame_identity_version:"coframe.frame-index/v1",annotator_id:pilot?.annotator_id||$("annotator").value||"ANNOTATOR_A",
    annotation_role:pilot?.annotation_role||"PRIMARY",annotation_status:$("annotationStatus").value,boundary_type:type,
    frame_index:null,pts:null,presentation_time_us:null,presentation_time:null,
    boundary_pts:null,start_frame_index:null,start_pts:null,start_time_us:null,start_time:null,
    end_frame_index:null,end_pts:null,end_time_us:null,end_time:null,end_boundary_mode:null,
    time_base_num:a.time_base_num,time_base_den:a.time_base_den,confidence:null,
    annotator_certainty:$("annotatorCertainty").value,
    evidence_notes:notes,created_at_utc:existing?.created_at_utc||now,updated_at_utc:now};
  const gradual=["FADE_IN","FADE_OUT","DISSOLVE","WIPE","OTHER_GRADUAL"].includes(type);
  if(type==="HARD_CUT"){
    const frame=pendingEnd||(pilot?requireFrame():selectedFrame);if(!frame){alert("请先解析硬切后的第一显示帧");return}
    row.frame_index=frame.frame_index;row.pts=frame.pts;row.boundary_pts=frame.pts;
    row.presentation_time_us=frame.presentation_time_us;row.presentation_time=frame.presentation_time;
  }else if(gradual){
    if(!pendingStart||!pendingEnd||pendingStart.frame_index>=pendingEnd.frame_index){alert("请记录按顺序排列的两个精确端点");return}
    setPointFields(row,"start",pendingStart);setPointFields(row,"end",pendingEnd);
    row.end_boundary_mode="BOUNDARY_FRAME";
  }else if(pendingStart&&pendingEnd&&pendingStart.frame_index<pendingEnd.frame_index){
    setPointFields(row,"start",pendingStart);setPointFields(row,"end",pendingEnd);
    row.end_boundary_mode="BOUNDARY_FRAME";
  }
  if(CUT_TYPES.has(type))$("pilotNoBoundary").checked=false;
  pushUndoSnapshot();
  if(existing)records[editingIndex]=row;else records.push(row);
  editingIndex=null;pendingStart=null;pendingEnd=null;$("startPts").value="";$("endPts").value="";$("notes").value="";
  $("addAnnotation").textContent="加入待导出标注";
  renderRecordList();saveDraft();
  $("status").textContent=`已保存 ${records.length} 条；导出前将由服务端校验帧身份、冲突和摘要。`;
}
function buildCompletionBundle(validation){
  const digestByAsset=new Map((validation.asset_digests||[]).map(item=>[item.asset_id,item]));
  const now=new Date().toISOString();
  const declarations=Object.values(assets).map(asset=>{
    const state=assetCompletionState(asset.asset_id);
    const digest=digestByAsset.get(asset.asset_id);
    if(!digest)throw new Error("服务端未返回素材摘要："+asset.asset_id);
    return {
      asset_id:asset.asset_id,
      status:state.status,
      fully_viewed_confirmed:state.reviewed,
      all_suspected_boundaries_checked:state.boundariesChecked,
      complete_observation_declared:state.completeObservationDeclared,
      no_boundary_observed:state.noBoundary,
      annotation_ids:state.rows.map(row=>row.annotation_id).sort(),
      uncertain_annotation_ids:state.uncertain.map(row=>row.annotation_id).sort(),
      source_work_id:asset.source_work_id,
      source_sha256:digest.source_sha256,
      frame_index_sha256:digest.frame_index_sha256,
      human_attestation:state.status==="IN_PROGRESS"?null:
        "我已在本地完整观看并独立检查该素材，完成声明与当前记录一致。",
      declared_at_utc:state.status==="IN_PROGRESS"?null:now
    };
  });
  const statuses=declarations.map(item=>item.status);
  let status="IN_PROGRESS";
  if(statuses.every(value=>value==="COMPLETE"))status="COMPLETE";
  else if(statuses.every(value=>value!=="IN_PROGRESS")&&statuses.includes("NEEDS_ARBITRATION"))
    status="COMPLETE_WITH_ARBITRATION_REQUIRED";
  return {
    schema_version:"coframe.shot-annotation-completion/v1",
    annotator_id:pilot.annotator_id,
    pilot_id:pilot.pilot_id,
    packet_sha256:pilot.workpacket_sha256,
    annotation_sha256:validation.annotation_sha256,
    status,
    created_at_utc:now,
    assets:declarations.sort((left,right)=>left.asset_id.localeCompare(right.asset_id))
  };
}
async function exportJsonl(){
  const feedback=$(pilot?"pilotExport":"status");
  const count=records.length;
  const text=records.length?records.map(r=>JSON.stringify(r)).join("\n")+"\n":"\n";
  try{
    const response=await fetch("/api/validate-annotation",{method:"POST",headers:{"Content-Type":"application/x-ndjson"},body:text});
    const validation=await jsonResponse(response);
    if(validation.status!=="PASS"||(pilot&&(!validation.frame_identity_verified||validation.record_count!==count)))throw new Error("服务端标注校验未通过");
    const completionBundle=pilot?buildCompletionBundle(validation):null;
    const filename=(pilot?.pass_id?`${pilot.annotator_id}-${pilot.pass_id}`:pilot?.annotator_id||$("annotator").value||"annotator")+
      `-${new Date().toISOString().replace(/[:.]/g,"-")}-${crypto.randomUUID().slice(0,8)}.jsonl`;
    const completionFilename=filename.replace(/\.jsonl$/, ".completion.json");
    lastExportReceipt={schema_version:"coframe.shot-annotation-export-receipt/v2",
      export_filename:filename,completion_filename:completionBundle?completionFilename:null,
      completion_status:completionBundle?.status??null,...validation};
    const blob=new Blob([text],{type:"application/x-ndjson"});const url=URL.createObjectURL(blob);
    const a=document.createElement("a");a.href=url;
    a.download=filename;
    a.click();URL.revokeObjectURL(url);
    if(completionBundle){
      const completionBlob=new Blob([JSON.stringify(completionBundle,null,2)+"\n"],
        {type:"application/json"});
      const completionUrl=URL.createObjectURL(completionBlob);
      const completionLink=document.createElement("a");
      completionLink.href=completionUrl;completionLink.download=completionFilename;
      completionLink.click();URL.revokeObjectURL(completionUrl);
    }
    $("downloadReceipt").hidden=false;
    saveDraft();
    feedback.textContent=`校验通过：${validation.record_count} 条；JSONL 与素材级声明已导出；`+
      `声明状态 ${completionBundle?.status??"NOT_APPLICABLE"}；标注 SHA-256 `+
      `${validation.annotation_sha256.slice(0,16)}…`;
  }catch(error){feedback.textContent="导出校验失败："+error.message;}
}
function downloadValidationReceipt(){
  if(!lastExportReceipt){$("status").textContent="没有可下载的导出摘要";return}
  const blob=new Blob([JSON.stringify(lastExportReceipt,null,2)+"\n"],{type:"application/json"});
  const url=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=url;a.download=lastExportReceipt.export_filename+".receipt.json";a.click();URL.revokeObjectURL(url);
}
loadAssets().catch(error=>{$("status").textContent="加载失败："+error;});
</script>
</body>
</html>
"""


class ViewerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_timeout_seconds = 15

    def __init__(
        self,
        server_address: tuple[str, int],
        paths: DatasetPaths,
        *,
        asset_ids: set[str] | None = None,
        pilot: PilotWorkpacket | None = None,
        pilot_sha256: str | None = None,
    ) -> None:
        if pilot is not None:
            if pilot_sha256 is None:
                raise ValueError("Pilot viewer requires the exact work-packet SHA-256")
            if asset_ids is not None:
                raise ValueError("Pilot packets already define the asset scope")
            asset_ids = pilot.verify_assignment(paths)
        super().__init__(server_address, ViewerHandler)
        self.paths = paths
        self.pilot = pilot
        self.pilot_sha256 = pilot_sha256
        self.assets = _assets(paths, asset_ids)
        if pilot is not None:
            by_asset = {item.asset_id: item for item in pilot.assets}
            for asset_id, item in self.assets.items():
                packet_asset = by_asset.get(asset_id)
                if packet_asset is not None:
                    item["frame_index_sha256"] = packet_asset.index_sha256
        self.toolchain = MediaToolchain.load(paths.repo_root)
        index_hashes = (
            {
                item.asset_id: item.index_sha256
                for item in pilot.assets
                if item.index_sha256 is not None
            }
            if pilot is not None
            else {}
        )
        preview_root = None
        if pilot is not None and pilot.endpoint_review is not None:
            index_hashes = {pilot.assets[0].asset_id: pilot.endpoint_review.frame_index_sha256}
            preview_root = (
                paths.repo_root
                / ".tools/phase-03-1-0-single-annotator/endpoint-review/preview-cache"
            )
        self.frame_store = FrameIndexStore(
            paths,
            self.toolchain,
            {
                asset_id: FrameAsset(
                    asset_id=asset_id,
                    source_sha256=str(item["source_sha256"]),
                    media_path=Path(str(item["media_path"])),
                )
                for asset_id, item in self.assets.items()
            },
            frozen_index_hashes=index_hashes or None,
            preview_root=preview_root,
        )


class ViewerHandler(BaseHTTPRequestHandler):
    server: ViewerServer
    timeout = ViewerServer.request_timeout_seconds

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(self.server.request_timeout_seconds)

    def handle(self) -> None:
        try:
            super().handle()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Switching sources can cancel an in-flight browser Range response.
            return
        except TimeoutError:
            return

    def log_message(self, format_string: str, *args: object) -> None:
        del format_string, args

    def _trusted_local_request(self) -> bool:
        raw_host = self.headers.get("Host", "")
        try:
            parsed_host = urlparse(f"//{raw_host}")
            hostname = parsed_host.hostname
            host_port = parsed_host.port
        except ValueError:
            hostname, host_port = None, None
        if hostname not in {"127.0.0.1", "::1", "localhost"} or (
            host_port is not None and host_port != self.server.server_port
        ):
            self.send_error(HTTPStatus.FORBIDDEN, "Untrusted Host header")
            return False
        origin = self.headers.get("Origin")
        if origin is not None:
            parsed_origin = urlparse(origin)
            try:
                origin_port = parsed_origin.port
            except ValueError:
                origin_port = None
            effective_port = origin_port
            if effective_port is None and parsed_origin.scheme == "http":
                effective_port = 80
            if (
                parsed_origin.scheme != "http"
                or parsed_origin.hostname not in {"127.0.0.1", "::1", "localhost"}
                or effective_port != self.server.server_port
            ):
                self.send_error(HTTPStatus.FORBIDDEN, "Cross-origin request denied")
                return False
        if self.headers.get("Sec-Fetch-Site", "").lower() in {"cross-site", "same-site"}:
            self.send_error(HTTPStatus.FORBIDDEN, "Cross-site request denied")
            return False
        return True

    def _content_length(self, maximum: int) -> int | None:
        if self.headers.get("Transfer-Encoding") is not None:
            self._send_json(
                {
                    "error": {
                        "code": "INVALID_LENGTH",
                        "message": "Transfer-Encoding is not accepted",
                    }
                },
                status=HTTPStatus.LENGTH_REQUIRED,
            )
            return None
        values = self.headers.get_all("Content-Length", [])
        if len(values) != 1 or not values[0].isdigit() or len(values[0]) > 20:
            self._send_json(
                {"error": {"code": "INVALID_LENGTH", "message": "One Content-Length is required"}},
                status=HTTPStatus.LENGTH_REQUIRED,
            )
            return None
        content_length = int(values[0])
        if content_length <= 0 or content_length > maximum:
            self._send_json(
                {
                    "error": {
                        "code": "INVALID_LENGTH",
                        "message": f"Request body must be between 1 byte and {maximum} bytes",
                    }
                },
                status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
            return None
        return content_length

    def do_GET(self) -> None:
        if not self._trusted_local_request():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/":
            content = HTML
            pilot = self.server.pilot
            if pilot is not None:
                fingerprint = hashlib.sha256(
                    pilot.model_dump_json(exclude_none=True).encode("utf-8")
                ).hexdigest()
                client = {
                    "pilot_id": pilot.pilot_id,
                    "annotator_id": pilot.annotator_id,
                    "annotation_role": pilot.annotation_role,
                    "pass_id": pilot.pass_id,
                    "workpacket_sha256": self.server.pilot_sha256,
                    "endpoint_review": pilot.endpoint_review is not None,
                    "storage_key": f"coframe:pilot:{pilot.pilot_id}:{pilot.annotator_id}:{fingerprint}",
                }
                content = HTML.replace("const pilot=null;", f"const pilot={json.dumps(client)};")
            self._send_bytes(content.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/assets":
            payload = {
                key: {
                    name: value
                    for name, value in item.items()
                    if name not in {"media_path", "contact_sheet"}
                }
                for key, item in self.server.assets.items()
            }
            self._send_bytes(
                json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if parsed.path in {"/api/frame", "/api/frame-at"}:
            query = parse_qs(parsed.query)
            asset_id = query.get("asset_id", [""])[0]
            if asset_id not in self.server.assets:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            try:
                if parsed.path == "/api/frame":
                    raw_index = query.get("index", [""])[0]
                    if not raw_index.isdigit():
                        raise FrameIndexError(
                            "INVALID_FRAME_INDEX", "index must be a nonnegative integer"
                        )
                    preview = self.server.frame_store.preview(asset_id, int(raw_index))
                else:
                    relative_time_us = parse_seconds_to_us(
                        query.get("relative_time_seconds", [""])[0]
                    )
                    preview = self.server.frame_store.preview_at(asset_id, relative_time_us)
                record = preview.record
                frame_payload: dict[str, object] = {
                    "schema_version": "coframe.frame-navigation/v1",
                    "frame_identity_version": FRAME_INDEX_VERSION,
                    "frame": record.model_dump(mode="json"),
                    "relative_time_seconds": record.relative_time_us / 1_000_000,
                    "decoded_pts": preview.decoded_pts,
                    "image_sha256": preview.image_sha256,
                    "image_url": f"/frame/{asset_id}/{record.frame_index}.png",
                    "cache_hit": preview.cache_hit,
                    "render_duration_seconds": preview.render_duration_seconds,
                }
                self._send_json(frame_payload)
            except FrameIndexError as exc:
                self._send_json(
                    {"error": {"code": exc.code, "message": exc.message}},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
            return
        frame_match = re.fullmatch(
            r"/frame/([A-Za-z0-9_.-]+)/(\d+)\.png",
            parsed.path,
        )
        if frame_match:
            asset_id = unquote(frame_match.group(1))
            frame_index = int(frame_match.group(2))
            try:
                preview = self.server.frame_store.preview(asset_id, frame_index)
            except FrameIndexError as exc:
                self._send_json(
                    {"error": {"code": exc.code, "message": exc.message}},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
                return
            self._send_bytes(
                preview.image_bytes,
                "image/png",
                cache_control="private, max-age=31536000, immutable",
            )
            return
        media_match = re.fullmatch(r"/media/([A-Za-z0-9_.-]+)", parsed.path)
        if media_match:
            asset_id = unquote(media_match.group(1))
            item = self.server.assets.get(asset_id)
            if item is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_file(Path(str(item["media_path"])))
            return
        contact_match = re.fullmatch(r"/contact/([A-Za-z0-9_.-]+)", parsed.path)
        if contact_match:
            asset_id = unquote(contact_match.group(1))
            item = self.server.assets.get(asset_id)
            if item is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_file(Path(str(item["contact_sheet"])))
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if not self._trusted_local_request():
            return
        parsed = urlparse(self.path)
        pilot = self.server.pilot
        if pilot is not None and pilot.endpoint_review is not None:
            if parsed.path == "/api/endpoint-review":
                self._review_endpoints(pilot)
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
            return
        if parsed.path != "/api/validate-annotation":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = self.headers.get_content_type()
        if content_type != "application/x-ndjson":
            self._send_json(
                {
                    "error": {
                        "code": "UNSUPPORTED_CONTENT_TYPE",
                        "message": "Use application/x-ndjson",
                    }
                },
                status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return
        content_length = self._content_length(4 * 1024 * 1024)
        if content_length is None:
            return
        raw_body = self.rfile.read(content_length)
        try:
            rows = [
                json.loads(line) for line in raw_body.decode("utf-8").splitlines() if line.strip()
            ]
            receipt = self._validate_annotation_rows(rows)
        except FrameIndexError as exc:
            self._send_json(
                {"error": {"code": exc.code, "message": exc.message}},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            self._send_json(
                {"error": {"code": "ANNOTATION_INVALID", "message": str(exc)}},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        self._send_json(
            {
                "schema_version": "coframe.shot-annotation-validation/v1",
                "status": "PASS",
                "record_count": len(rows),
                "frame_identity_verified": True,
                "annotation_sha256": hashlib.sha256(raw_body).hexdigest(),
                **receipt,
            }
        )

    def _review_endpoints(self, pilot: PilotWorkpacket) -> None:
        if self.headers.get_content_type() != "application/json":
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        content_length = self._content_length(32 * 1024)
        if content_length is None:
            return
        try:
            selection = EndpointSelection.model_validate_json(self.rfile.read(content_length))
            pilot.verify_frozen_files(self.server.paths)
            frames = self.server.frame_store.frame_records(pilot.assets[0].asset_id)
            result = verify_endpoints(pilot, selection, frames)
        except FrameIndexError as exc:
            self._send_json(
                {"error": {"code": exc.code, "message": exc.message}},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        except ValueError as exc:
            self._send_json(
                {"error": {"code": "ENDPOINT_REVIEW_INVALID", "message": str(exc)}},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        self._send_json(result)

    def do_HEAD(self) -> None:
        self.do_GET()

    def _send_json(
        self,
        payload: object,
        *,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        *,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self._send_security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _validate_annotation_rows(self, rows: list[object]) -> dict[str, object]:
        if not rows and self.server.pilot is None:
            raise ValueError("At least one annotation row is required")
        pilot = self.server.pilot
        seen_ids: set[str] = set()
        parsed: list[AnnotationRecord] = []
        if pilot is not None:
            pilot.verify_frozen_files(self.server.paths)
        for ordinal, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict):
                raise ValueError(f"row {ordinal} is not an object")
            annotation = AnnotationRecord.model_validate(raw)
            if not annotation.annotation_version.startswith("shot-annotation/v1.1"):
                raise ValueError(f"row {ordinal} does not use shot-annotation/v1.1")
            if pilot is not None:
                pilot.validate_row(annotation, seen_ids)
            records = self.server.frame_store.frame_records(annotation.asset_id)
            validate_annotation_frames(annotation, records)
            parsed.append(annotation)
        conflicts = annotation_conflicts(parsed)
        if conflicts:
            kinds = sorted({str(item["kind"]) for item in conflicts})
            raise ValueError(f"Annotation conflict detected: {', '.join(kinds)}")
        asset_digests = []
        for asset_id in sorted(self.server.assets):
            asset = self.server.frame_store.assets[asset_id]
            index_path = self.server.paths.frame_indexes / f"{asset_id}.jsonl"
            asset_digests.append(
                {
                    "asset_id": asset_id,
                    "source_sha256": asset.source_sha256,
                    "frame_index_sha256": sha256_file(index_path),
                }
            )
        return {
            "record_count": len(parsed),
            "asset_digests": asset_digests,
        }

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
            "'unsafe-inline'; img-src 'self' blob:; media-src 'self'; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        size = path.stat().st_size
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        range_header = self.headers.get("Range")
        start = 0
        end = size - 1
        status = HTTPStatus.OK
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
            if match is None:
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            if match.group(1):
                start = int(match.group(1))
            if match.group(2):
                end = min(int(match.group(2)), end)
            if start > end or start >= size:
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            status = HTTPStatus.PARTIAL_CONTENT
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self._send_security_headers()
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def serve(
    paths: DatasetPaths,
    *,
    host: str,
    port: int,
    pilot: PilotWorkpacket | None = None,
    pilot_sha256: str | None = None,
) -> None:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("Annotation viewer must bind to a loopback address")
    if pilot is not None and pilot_sha256 is None:
        raise ValueError("Pilot viewer requires the exact work-packet SHA-256")
    server = ViewerServer((host, port), paths, pilot=pilot, pilot_sha256=pilot_sha256)
    display = html.escape(f"http://{host}:{server.server_port}/")
    print(f"Annotation helper listening at {display}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def smoke_test(paths: DatasetPaths) -> dict[str, object]:
    server = ViewerServer(("127.0.0.1", 0), paths)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        root = urlopen(f"{base}/", timeout=10)  # noqa: S310
        root_body = root.read(512)
        assets_response = urlopen(f"{base}/api/assets", timeout=10)  # noqa: S310
        assets_body = assets_response.read()
        assets = json.loads(assets_body)
        first_asset = next(iter(assets))
        media_request = Request(  # noqa: S310
            f"{base}/media/{first_asset}",
            headers={"Range": "bytes=0-127"},
        )
        media = urlopen(media_request, timeout=10)  # noqa: S310
        media_body = media.read()
        contact = urlopen(f"{base}/contact/{first_asset}", timeout=10)  # noqa: S310
        contact_body = contact.read(64)
        frame_zero_response = urlopen(  # noqa: S310
            f"{base}/api/frame?asset_id={first_asset}&index=0",
            timeout=30,
        )
        frame_zero = json.loads(frame_zero_response.read())
        frame_one_response = urlopen(  # noqa: S310
            f"{base}/api/frame?asset_id={first_asset}&index=1",
            timeout=30,
        )
        frame_one = json.loads(frame_one_response.read())
        preview = urlopen(f"{base}{frame_zero['image_url']}", timeout=10)  # noqa: S310
        preview_body = preview.read(8)
        frame = frame_zero["frame"]
        annotation_row = {
            "schema_version": "coframe.shot-annotation/v1",
            "annotation_id": "smoke-frame-identity",
            "asset_id": first_asset,
            "source_work_id": assets[first_asset]["source_work_id"],
            "annotation_version": "shot-annotation/v1.1",
            "frame_identity_version": FRAME_INDEX_VERSION,
            "annotator_id": "ANNOTATOR_A",
            "annotation_role": "PRIMARY",
            "annotation_status": "IN_PROGRESS",
            "boundary_type": "HARD_CUT",
            "frame_index": frame["frame_index"],
            "pts": frame["pts"],
            "presentation_time_us": frame["presentation_time_us"],
            "presentation_time": frame["presentation_time"],
            "boundary_pts": frame["pts"],
            "start_frame_index": None,
            "start_pts": None,
            "start_time_us": None,
            "start_time": None,
            "end_frame_index": None,
            "end_pts": None,
            "end_time_us": None,
            "end_time": None,
            "end_boundary_mode": None,
            "time_base_num": frame["time_base_num"],
            "time_base_den": frame["time_base_den"],
            "confidence": None,
            "annotator_certainty": "CERTAIN",
            "evidence_notes": "Loopback frame-identity smoke test.",
            "created_at_utc": "2026-12-03T00:00:00Z",
            "updated_at_utc": "2026-12-03T00:00:00Z",
        }
        validation_request = Request(  # noqa: S310
            f"{base}/api/validate-annotation",
            data=(json.dumps(annotation_row) + "\n").encode("utf-8"),
            headers={"Content-Type": "application/x-ndjson"},
            method="POST",
        )
        validation = json.loads(urlopen(validation_request, timeout=10).read())  # noqa: S310
        checks = {
            "root_html": root.status == 200 and b"annotation helper" in root_body,
            "asset_api": assets_response.status == 200 and len(assets) == 27,
            "media_range": (media.status == HTTPStatus.PARTIAL_CONTENT and len(media_body) == 128),
            "contact_sheet": contact.status == 200 and bool(contact_body),
            "frame_zero_pts": frame_zero["decoded_pts"] == frame["pts"],
            "frame_one_pts": frame_one["decoded_pts"] == frame_one["frame"]["pts"],
            "distinct_adjacent_pts": frame["pts"] != frame_one["frame"]["pts"],
            "frame_png": preview_body.startswith(b"\x89PNG\r\n\x1a\n"),
            "jsonl_frame_validation": validation.get("status") == "PASS",
        }
        return {
            "schema_version": "coframe.shot-viewer-smoke/v1",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "asset_count": len(assets),
            "host": "127.0.0.1",
            "network_scope": "LOOPBACK_ONLY",
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
