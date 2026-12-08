"""Build a source-grouped, candidate-blind package for two-pass natural review."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import threading
from collections import Counter, defaultdict
from datetime import UTC, datetime
from fractions import Fraction
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import Request, urlopen

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    check_isolation,
)
from coframe_evaluation.shot_dataset.frames import (
    FRAME_INDEX_MANIFEST_VERSION,
    FRAME_INDEX_VERSION,
    FrameAsset,
    FrameIndexError,
    FrameIndexStore,
    parse_seconds_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.single_annotator import Assignment, PassPacket, issue_pass
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coframe_evaluation.shot_dataset.viewer import ViewerHandler

OLD = ROOT / ".tools/phase-03-1-2-1/public-final"
NEW = ROOT / ".tools/phase-03-1-2-2/public-new"
QUEUE = ROOT / ".tools/phase-03-1-2-2/public-review-queue.jsonl"
WORK = ROOT / ".tools/phase-03-1-2-3/review"
BLIND_TOKENS = frozenset({"blind", "blind_test", "blind-test", "holdout-label"})

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoFrame 03.1.2.3 candidate-blind review</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#12161c;color:#edf1f5}
header{padding:14px 22px;background:#1d232c;border-bottom:1px solid #333d49}
main{display:grid;grid-template-columns:minmax(0,1fr) 390px;gap:18px;padding:18px}
video{width:100%;max-height:50vh;background:#000}
img{max-width:100%;max-height:38vh;object-fit:contain;background:#000;border-radius:5px}
aside{background:#1d232c;border-radius:9px;padding:15px}
label{display:block;margin-top:10px;color:#b8c3cf;font-size:14px}
select,input,textarea,button{font:inherit;width:100%;box-sizing:border-box}
select,input,textarea{background:#10141a;color:#eef2f6;border:1px solid #46515e;border-radius:6px;padding:7px}
button{padding:8px;margin-top:8px;border:0;border-radius:6px;background:#2979ff;color:#fff;cursor:pointer}
button.secondary{background:#3c4855}button:disabled{opacity:.45;cursor:default}
.row{display:flex;gap:8px}.row>*{flex:1}
.meta{font-size:13px;color:#aab5c2;line-height:1.5}.mono{font-family:ui-monospace,Consolas,monospace}
#frameMeta{padding:9px;margin-top:8px;background:#10141a;border-radius:6px}
#status{min-height:2.4em;color:#8fe1a4;white-space:pre-wrap}
#warning{background:#3a2a13;color:#ffd28a;padding:8px;border-radius:6px}
@media(max-width:930px){main{grid-template-columns:1fr}}
</style>
</head>
<body>
<header><strong>CoFrame Phase 03.1.2.3</strong> · 候选盲审 · 原始素材 + 精确显示帧</header>
<main>
<section>
  <video id="video" controls preload="metadata"></video>
  <p id="warning">本页不展示算法的 397 条候选、类别或分数。请先完整观看素材，再用精确显示帧记录自己的判断。播放器时间只用于粗略定位，导出身份来自冻结帧索引。</p>
  <div class="row">
    <button onclick="step(-1)">上一显示帧</button>
    <button onclick="step(1)">下一显示帧</button>
    <button class="secondary" onclick="resolvePlayhead()">从播放位置取帧</button>
  </div>
  <img id="frameImage" alt="exact source frame">
  <div id="frameMeta" class="mono">等待精确帧</div>
</section>
<aside>
  <label>素材与来源组</label><select id="asset"></select>
  <div id="assetMeta" class="meta"></div>
  <label>显示帧号</label><input id="frameIndex" type="number" min="0" step="1">
  <button class="secondary" onclick="jumpFrame()">精确跳转</button>
  <label>类别</label>
  <select id="boundaryType">
    <option>HARD_CUT</option><option>FADE_IN</option><option>FADE_OUT</option>
    <option>DISSOLVE</option><option>WIPE</option><option>OTHER_GRADUAL</option>
    <option>CONTINUOUS</option><option>FLASH_NEGATIVE</option><option>MOTION_NEGATIVE</option>
    <option>OCCLUSION_NEGATIVE</option><option>EXPOSURE_NEGATIVE</option><option>UNCERTAIN</option>
  </select>
  <div class="row">
    <button class="secondary" onclick="mark('start')">记录起点</button>
    <button class="secondary" onclick="mark('end')">记录终点</button>
  </div>
  <div id="marks" class="meta mono">起点：未记录<br>终点：未记录</div>
  <label>确定性</label>
  <select id="certainty"><option>CERTAIN</option><option>PROBABLE</option><option>UNCERTAIN</option></select>
  <label>证据说明（必填）</label>
  <textarea id="notes" rows="3" placeholder="描述看到的画面、变化、运动、遮挡或不确定原因"></textarea>
  <button onclick="addRecord()">加入本轮记录</button>
  <button class="secondary" onclick="validateAndDownload()">校验并导出 JSONL</button>
  <label><input id="reviewed" type="checkbox" style="width:auto"> 我已完整观看当前素材</label>
  <button class="secondary" onclick="downloadProgress()">导出本轮覆盖进度 JSON</button>
  <p id="progress" class="meta"></p>
  <p id="status"></p>
</aside>
</main>
<script>
const session=null;
const $=id=>document.getElementById(id),video=$("video");
let assets={},assetId=null,currentFrame=null,startFrame=null,endFrame=null,records=[];
let draft={currentAsset:null,assets:{},records:[]};
const storageKey=`coframe:review:${session.session_id}:${session.pass_id}`;
function save(){
  if(!assetId)return;
  draft.currentAsset=assetId;
  draft.records=records;
  draft.assets[assetId]={frameIndex:currentFrame?.frame_index??0,startFrame,endFrame,
    type:$("boundaryType").value,certainty:$("certainty").value,notes:$("notes").value,
    reviewed:$("reviewed").checked};
  localStorage.setItem(storageKey,JSON.stringify(draft));
  const viewed=Object.entries(draft.assets).filter(([,v])=>v.reviewed).map(([k])=>k);
  $("progress").textContent=`已确认完整观看 ${viewed.length}/${Object.keys(assets).length} · 本轮记录 ${records.length}`;
}
function restore(){
  try{const saved=JSON.parse(localStorage.getItem(storageKey)||"null");if(saved)draft=saved;}
  catch{$("status").textContent="草稿无法读取，已保留原存储并暂停覆盖";return false;}
  records=Array.isArray(draft.records)?draft.records:[];return true;
}
function showAsset(){
  assetId=$("asset").value;const a=assets[assetId];
  const saved=draft.assets[assetId]||{};
  startFrame=saved.startFrame||null;endFrame=saved.endFrame||null;currentFrame=null;
  $("boundaryType").value=saved.type||"HARD_CUT";$("certainty").value=saved.certainty||"CERTAIN";
  $("notes").value=saved.notes||"";$("reviewed").checked=saved.reviewed===true;
  $("frameIndex").max=a.frame_count-1;$("frameIndex").value=saved.frameIndex||0;
  $("assetMeta").textContent=`${a.title} · ${a.split} · ${a.source_group} · ${a.frame_count} 显示帧 · PTS ${a.time_base_num}/${a.time_base_den}`;
  video.src="/media/"+encodeURIComponent(assetId);
  drawMarks();exactFrame(saved.frameIndex||0);save();
}
function drawMarks(){
  $("marks").innerHTML=`起点：${startFrame?`#${startFrame.frame_index} PTS ${startFrame.pts}`:"未记录"}<br>`+
    `终点：${endFrame?`#${endFrame.frame_index} PTS ${endFrame.pts}`:"未记录"}`;
}
async function exactFrame(index){
  if(index<0||index>=assets[assetId].frame_count)return;
  $("status").textContent="正在核对精确显示帧…";
  const response=await fetch(`/api/frame?asset_id=${encodeURIComponent(assetId)}&index=${index}`);
  const data=await response.json();
  if(!response.ok)throw new Error(data.error?.message||"精确帧失败");
  currentFrame=data.frame;
  $("frameImage").src=data.image_url+"?v="+data.image_sha256;
  $("frameIndex").value=currentFrame.frame_index;
  $("frameMeta").textContent=`frame_index=${currentFrame.frame_index} · PTS=${currentFrame.pts} · `+
    `time_base=${currentFrame.time_base_num}/${currentFrame.time_base_den} · `+
    `presentation=${currentFrame.presentation_time} · decoded_pts=${data.decoded_pts}`;
  video.currentTime=Number(data.relative_time_seconds);
  $("status").textContent="精确帧已核验";
  save();
}
async function step(delta){if(!currentFrame)return;await exactFrame(currentFrame.frame_index+delta);}
async function jumpFrame(){await exactFrame(Number($("frameIndex").value));}
async function resolvePlayhead(){
  const response=await fetch(`/api/frame-at?asset_id=${encodeURIComponent(assetId)}&relative_time_seconds=${video.currentTime.toFixed(6)}`);
  const data=await response.json();if(!response.ok){$("status").textContent=data.error?.message||"取帧失败";return;}
  currentFrame=data.frame;$("frameImage").src=data.image_url+"?v="+data.image_sha256;
  $("frameIndex").value=currentFrame.frame_index;$("frameMeta").textContent=
    `frame_index=${currentFrame.frame_index} · PTS=${currentFrame.pts} · presentation=${currentFrame.presentation_time}`;
  $("status").textContent="已从播放位置解析最近的真实显示帧";save();
}
function requireFrame(){if(!currentFrame){$("status").textContent="请先核验精确显示帧";return false;}return true;}
function mark(which){if(!requireFrame())return;if(which==="start")startFrame=currentFrame;else endFrame=currentFrame;drawMarks();save();}
function baseRecord(){
  const now=new Date().toISOString(),asset=assets[assetId],type=$("boundaryType").value;
  return {schema_version:"coframe.shot-annotation/v1",
    annotation_id:`ANNOTATOR_A-${session.pass_id}-${crypto.randomUUID()}`,
    asset_id:assetId,source_work_id:asset.source_work_id,
    annotation_version:"shot-annotation/v1.1",frame_identity_version:"coframe.frame-index/v1",
    annotator_id:"ANNOTATOR_A",annotation_role:"PRIMARY",annotation_status:"IN_PROGRESS",
    boundary_type:type,time_base_num:asset.time_base_num,time_base_den:asset.time_base_den,
    confidence:null,annotator_certainty:$("certainty").value,
    evidence_notes:$("notes").value.trim(),created_at_utc:now,updated_at_utc:now};
}
function addRecord(){
  if(!requireFrame()||!$("notes").value.trim()){$("status").textContent="证据说明不能为空";return;}
  const row=baseRecord(),type=row.boundary_type;
  const gradual=["FADE_IN","FADE_OUT","DISSOLVE","WIPE","OTHER_GRADUAL"].includes(type);
  if(type==="HARD_CUT"){
    row.frame_index=currentFrame.frame_index;row.pts=currentFrame.pts;
    row.presentation_time_us=currentFrame.presentation_time_us;row.presentation_time=currentFrame.presentation_time;
    row.boundary_pts=currentFrame.pts;
  }else if(gradual){
    if(!startFrame||!endFrame||endFrame.pts<=startFrame.pts){$("status").textContent="渐变必须记录非空起点和终点";return;}
    Object.assign(row,{start_frame_index:startFrame.frame_index,start_pts:startFrame.pts,
      start_time_us:startFrame.presentation_time_us,start_time:startFrame.presentation_time,
      end_frame_index:endFrame.frame_index,end_pts:endFrame.pts,end_time_us:endFrame.presentation_time_us,
      end_time:endFrame.presentation_time,end_boundary_mode:"BOUNDARY_FRAME"});
  }else if(startFrame&&endFrame&&endFrame.pts>startFrame.pts){
    Object.assign(row,{start_frame_index:startFrame.frame_index,start_pts:startFrame.pts,
      start_time_us:startFrame.presentation_time_us,start_time:startFrame.presentation_time,
      end_frame_index:endFrame.frame_index,end_pts:endFrame.pts,end_time_us:endFrame.presentation_time_us,
      end_time:endFrame.presentation_time,end_boundary_mode:"BOUNDARY_FRAME"});
  }
  records.push(row);save();$("status").textContent=`已加入第 ${records.length} 条记录`;;
}
async function validate(rows){
  const text=rows.map(row=>JSON.stringify(row)).join("\n")+"\n";
  const response=await fetch("/api/validate-annotation",{method:"POST",
    headers:{"Content-Type":"application/x-ndjson"},body:text});
  const result=await response.json();if(!response.ok||result.status!=="PASS")throw new Error(result.error?.message||"校验失败");
  return result;
}
function download(name,text,type){
  const blob=new Blob([text],{type}),link=document.createElement("a");
  link.href=URL.createObjectURL(blob);link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
async function validateAndDownload(){
  try{const result=await validate(records);
    download(`ANNOTATOR_A-${session.pass_id}-${Date.now()}.jsonl`,
      records.map(row=>JSON.stringify(row)).join("\n")+"\n","application/x-ndjson");
    $("status").textContent=`校验通过：${result.record_count} 条。请立即保存文件并交由封存命令。`;
  }catch(error){$("status").textContent="导出失败："+error.message;}
}
function downloadProgress(){
  const viewed=Object.entries(draft.assets).filter(([,v])=>v.reviewed).map(([k])=>k).sort();
  const payload={schema_version:"coframe.review-progress/v1",session_id:session.session_id,
    pass_id:session.pass_id,annotator_id:"ANNOTATOR_A",viewed_assets:viewed,
    all_assigned_assets_reviewed:viewed.length===Object.keys(assets).length,
    record_count:records.length,exported_at_utc:new Date().toISOString()};
  download(`ANNOTATOR_A-${session.pass_id}-progress.json`,JSON.stringify(payload,null,2)+"\n","application/json");
}
async function init(){
  assets=await fetch("/api/assets").then(r=>r.json());
  for(const [id,a] of Object.entries(assets)){
    const option=document.createElement("option");option.value=id;
    option.textContent=`${a.source_group} · ${a.title}`;$("asset").appendChild(option);
  }
  const ok=restore();if(!ok)return;
  if(draft.currentAsset&&Object.hasOwn(assets,draft.currentAsset))$("asset").value=draft.currentAsset;
  $("asset").onchange=showAsset;showAsset();
  for(const [id,event] of [["notes","input"],["boundaryType","change"],["certainty","change"],["reviewed","change"]])
    $(id).addEventListener(event,save);
}
init().catch(error=>{$("status").textContent="初始化失败："+error.message;});
</script>
</body>
</html>
"""


def _normal_path(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if any(part.casefold().replace("-", "_") in BLIND_TOKENS for part in resolved.parts):
        raise ValueError("Blind or holdout-label path is outside this phase")
    return resolved


def _all_rows() -> list[tuple[Path, IndexedAsset]]:
    rows: list[tuple[Path, IndexedAsset]] = []
    for root in (OLD, NEW):
        for split in ("train", "validation"):
            rows.extend((root, row) for row in load_split(root, split))
    if len(rows) != 9 or len({row.asset_id for _, row in rows}) != 9:
        raise ValueError("Expected the frozen nine natural sources")
    check_isolation(row for _, row in rows)
    return rows


def _candidate_summary(root: Path, rows: list[dict[str, Any]], totals: dict[str, int]) -> None:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        anchor = row.get("anchor")
        if not isinstance(anchor, dict):
            raise ValueError("Candidate has no frame anchor")
        grouped[str(anchor["asset_id"])].append(row)
    asset_rows = []
    for root_path, asset in _all_rows():
        del root_path
        subset = grouped.get(asset.asset_id, [])
        reasons = Counter(str(row["candidate"]["reason"]) for row in subset)
        priority = sorted(
            subset,
            key=lambda row: (
                row["category"] != "HARD_CUT",
                row["category"] != "UNCERTAIN",
                row["anchor"]["frame_index"],
            ),
        )
        duration = asset.index.last_pts - asset.index.first_pts
        seconds = float(Fraction(duration * asset.index.time_base_num, asset.index.time_base_den))
        asset_rows.append(
            {
                "asset_id": asset.asset_id,
                "source_work_id": asset.source_work_id,
                "source_group": asset.source_dependency_group,
                "split": asset.split,
                "reference_state": asset.reference_state,
                "frame_count": asset.index.frame_count,
                "candidates": len(subset),
                "categories": dict(Counter(str(row["category"]) for row in subset)),
                "reasons": dict(reasons),
                "candidates_per_minute": len(subset) * 60 / seconds if seconds else None,
                "priority_frames": [row["anchor"]["frame_index"] for row in priority[:30]],
            }
        )
    write_json(
        root / "candidate-analysis.json",
        {
            "schema_version": "coframe.phase03123-natural-candidates/v1",
            "historical_artifact_sha256": sha256_file(QUEUE),
            "reference_state": "AI_ASSISTED_PROVISIONAL",
            "candidate_count": len(rows),
            "categories": totals,
            "assets": sorted(asset_rows, key=lambda item: str(item["asset_id"])),
            "complete_reference_metrics": None,
            "reason": (
                "No complete SINGLE_ANNOTATOR_REVIEWED intervals. Precision, recall and F1 "
                "would be invalid; candidate counts and uncertain rate are diagnostics only."
            ),
            "collier_role": "DEVELOPMENT_FAILURE_CASE_NOT_INDEPENDENT_VALIDATION",
        },
        overwrite=False,
    )


def build(output: Path = WORK) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    rows = _all_rows()
    queue = read_jsonl(QUEUE)
    totals = dict(Counter(str(row["category"]) for row in queue))
    if totals != {"HARD_CUT": 42, "NON_EDIT_CHANGE": 276, "UNCERTAIN": 79}:
        raise ValueError(f"Natural candidate queue changed: {totals}")
    _candidate_summary(output, queue, totals)
    (output / "indexes").mkdir()
    manifest_entries: dict[str, object] = {}
    assignments = []
    catalog = []
    provenance = []
    for root, row in rows:
        source_document = read_json(root / "provenance.json")
        source_record = next(
            source for source in source_document["sources"] if source["asset_id"] == row.asset_id
        )
        index_path = root / "indexes" / f"{row.asset_id}.jsonl"
        if sha256_file(index_path) != row.index.index_sha256:
            raise ValueError(f"Frame index differs from catalog: {row.asset_id}")
        if sha256_file(root / row.file) != row.index.source_sha256:
            raise ValueError(f"Source media differs from catalog: {row.asset_id}")
        destination = output / "indexes" / index_path.name
        shutil.copyfile(index_path, destination)
        manifest_entries[row.asset_id] = row.index.model_dump(mode="json")
        assignments.append(
            {
                "asset_id": row.asset_id,
                "split": row.split,
                "source_work_id": row.source_work_id,
                "source_sha256": row.index.source_sha256,
                "index_sha256": row.index.index_sha256,
            }
        )
        catalog.append(
            {
                "asset_id": row.asset_id,
                "title": source_record["title"],
                "author": source_record["author"],
                "source_page": source_record["source_page"],
                "download_url": source_record["download_url"],
                "license": source_record["license"],
                "license_url": source_record["license_url"],
                "split": row.split,
                "source_work_id": row.source_work_id,
                "source_group": row.source_dependency_group,
                "source_sha256": row.index.source_sha256,
                "index_sha256": row.index.index_sha256,
                "frame_count": row.index.frame_count,
                "time_base_num": row.index.time_base_num,
                "time_base_den": row.index.time_base_den,
                "media_path": str((root / row.file).resolve()),
            }
        )
        provenance.append(source_record)
    write_json(
        output / "indexes/manifest.json",
        {
            "schema_version": FRAME_INDEX_MANIFEST_VERSION,
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "entries": manifest_entries,
        },
        overwrite=False,
    )
    write_json(output / "assignments.json", assignments, overwrite=False)
    write_json(output / "catalog.json", catalog, overwrite=False)
    write_json(
        output / "provenance.json",
        {
            "schema_version": "coframe.phase03123-natural-provenance/v1",
            "rights_scope": "LOCAL_IMAGE_ONLY_RESEARCH_NO_EXTERNAL_MODEL",
            "sources": provenance,
        },
        overwrite=False,
    )
    write_json(
        output / "split.json",
        {
            "schema_version": "coframe.phase03123-natural-splits/v1",
            "train": sorted(row.asset_id for _, row in rows if row.split == "train"),
            "validation": sorted(row.asset_id for _, row in rows if row.split == "validation"),
            "blind_test": [],
            "blind_test_access": "NOT_ACCESSED",
            "source_grouped": True,
        },
        overwrite=False,
    )
    packet = issue_pass(
        output,
        "PASS1",
        tuple(Assignment.model_validate(row) for row in assignments),
    )
    write_json(
        output / "review-status.json",
        {
            "schema_version": "coframe.phase03123-review-status/v1",
            "protocol": "SINGLE_ANNOTATOR_TWO_PASS",
            "pass1_packet": "ISSUED",
            "pass1_records": 0,
            "pass1_full_review_attested": [],
            "pass1_sealed": False,
            "pass2_packet": "NOT_ISSUED_UNTIL_PASS1_SEALED",
            "comparison": "NOT_RUN",
            "reference_state": "AI_ASSISTED_PROVISIONAL",
            "candidate_predictions_exposed_to_annotator": False,
            "inter_annotator_agreement": "NOT_APPLICABLE",
        },
        overwrite=False,
    )
    return {
        "status": "PASS1_READY",
        "assets": len(rows),
        "candidates": len(queue),
        "pass1_packet": packet.pass_id,
        "output": str(output),
    }


def _paths(review_root: Path) -> DatasetPaths:
    return DatasetPaths(
        repo_root=ROOT,
        dataset_root=review_root,
        raw=review_root,
        raw_public=review_root,
        raw_self=review_root,
        synthetic=review_root,
        metadata=review_root,
        annotations=review_root,
        contact_sheets=review_root,
        frame_indexes=review_root / "indexes",
        frame_previews=review_root / "previews",
        blind_labels=review_root / "blind-test-not-accessed",
        splits=review_root,
        evaluation=review_root,
        reports=review_root,
        manifest=review_root / "catalog.json",
        public_incoming=review_root,
    )


def _load_session(
    review_root: Path, pass_id: str
) -> tuple[PassPacket, dict[str, dict[str, object]]]:
    packet = PassPacket.model_validate(read_json(review_root / f"{pass_id}-packet.json"))
    catalog = {str(row["asset_id"]): row for row in read_json(review_root / "catalog.json")}
    if set(catalog) != {item.asset_id for item in packet.assignments}:
        raise ValueError("Review catalog and pass packet scopes differ")
    for item in packet.assignments:
        current = catalog[item.asset_id]
        index = review_root / "indexes" / f"{item.asset_id}.jsonl"
        if (
            current["source_work_id"] != item.source_work_id
            or current["source_sha256"] != item.source_sha256
            or current["index_sha256"] != item.index_sha256
            or sha256_file(index) != item.index_sha256
            or sha256_file(Path(str(current["media_path"]))) != item.source_sha256
        ):
            raise ValueError(f"Frozen review evidence changed: {item.asset_id}")
    return packet, catalog


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        review_root: Path,
        packet: PassPacket,
        catalog: dict[str, dict[str, object]],
    ) -> None:
        super().__init__(address, ReviewHandler)
        self.paths = _paths(review_root)
        self.pilot = None
        self.packet = packet
        self.assets = catalog
        self.toolchain = MediaToolchain.load(ROOT)
        self.frame_store = FrameIndexStore(
            self.paths,
            self.toolchain,
            {
                asset_id: FrameAsset(
                    asset_id,
                    str(row["source_sha256"]),
                    Path(str(row["media_path"])),
                )
                for asset_id, row in catalog.items()
            },
            index_root=review_root / "indexes",
            preview_root=review_root / "previews",
            frozen_index_hashes={item.asset_id: item.index_sha256 for item in packet.assignments},
        )


class ReviewHandler(ViewerHandler):
    server: ReviewServer  # type: ignore[assignment]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            session = {
                "session_id": "natural-two-pass-v1",
                "pass_id": self.server.packet.pass_id,
            }
            body = HTML.replace("const session=null;", f"const session={json.dumps(session)};")
            self._send_bytes(body.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/assets":
            payload = {
                key: {
                    name: value
                    for name, value in row.items()
                    if name not in {"media_path", "source_sha256", "index_sha256"}
                }
                for key, row in self.server.assets.items()
            }
            self._send_json(payload)
            return
        if parsed.path in {"/api/frame", "/api/frame-at"}:
            query = parse_qs(parsed.query)
            asset_id = query.get("asset_id", [""])[0]
            try:
                if parsed.path == "/api/frame":
                    raw = query.get("index", [""])[0]
                    if not raw.isdigit():
                        raise FrameIndexError("INVALID_FRAME_INDEX", "index must be an integer")
                    preview = self.server.frame_store.preview(asset_id, int(raw))
                else:
                    microseconds = parse_seconds_to_us(query.get("relative_time_seconds", [""])[0])
                    preview = self.server.frame_store.preview_at(asset_id, microseconds)
                record = preview.record
                self._send_json(
                    {
                        "schema_version": "coframe.frame-navigation/v1",
                        "frame_identity_version": FRAME_INDEX_VERSION,
                        "frame": record.model_dump(mode="json"),
                        "relative_time_seconds": record.relative_time_us / 1_000_000,
                        "decoded_pts": preview.decoded_pts,
                        "image_sha256": preview.image_sha256,
                        "image_url": f"/frame/{asset_id}/{record.frame_index}.png",
                        "cache_hit": preview.cache_hit,
                    }
                )
            except FrameIndexError as exc:
                self._send_json(
                    {"error": {"code": exc.code, "message": exc.message}},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
            return
        frame_match = re.fullmatch(r"/frame/([A-Za-z0-9_.-]+)/(\d+)\.png", parsed.path)
        if frame_match:
            try:
                preview = self.server.frame_store.preview(
                    unquote(frame_match.group(1)), int(frame_match.group(2))
                )
            except FrameIndexError as exc:
                self._send_json(
                    {"error": {"code": exc.code, "message": exc.message}},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
                return
            self._send_bytes(
                preview.image_bytes, "image/png", cache_control="private, max-age=31536000"
            )
            return
        media_match = re.fullmatch(r"/media/([A-Za-z0-9_.-]+)", parsed.path)
        if media_match:
            row = self.server.assets.get(unquote(media_match.group(1)))
            if row is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_file(Path(str(row["media_path"])))
            return
        self.send_error(HTTPStatus.NOT_FOUND)


def serve(review_root: Path, pass_id: str, host: str, port: int) -> None:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("Candidate-blind review must bind to loopback")
    packet, catalog = _load_session(review_root, pass_id)
    server = ReviewServer((host, port), review_root, packet, catalog)
    display = html.escape(f"http://{host}:{server.server_port}/")
    print(f"CoShot candidate-blind review listening at {display}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def smoke(review_root: Path, pass_id: str) -> dict[str, object]:
    packet, catalog = _load_session(review_root, pass_id)
    server = ReviewServer(("127.0.0.1", 0), review_root, packet, catalog)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{base}/", timeout=10) as response:  # noqa: S310
            root = response.read()
        with urlopen(f"{base}/api/assets", timeout=10) as response:  # noqa: S310
            assets = json.loads(response.read())
        asset_id = sorted(assets)[0]
        with urlopen(  # noqa: S310
            f"{base}/api/frame?asset_id={asset_id}&index=0", timeout=30
        ) as response:
            frame = json.loads(response.read())
        with urlopen(  # noqa: S310
            frame["image_url"].replace("/frame", f"{base}/frame", 1), timeout=10
        ) as response:
            image = response.read(8)
        asset = assets[asset_id]
        now = datetime.now(UTC).isoformat()
        annotation = {
            "schema_version": "coframe.shot-annotation/v1",
            "annotation_id": "ANNOTATOR_A-PASS1-review-smoke",
            "asset_id": asset_id,
            "source_work_id": asset["source_work_id"],
            "annotation_version": "shot-annotation/v1.1",
            "frame_identity_version": "coframe.frame-index/v1",
            "annotator_id": "ANNOTATOR_A",
            "annotation_role": "PRIMARY",
            "annotation_status": "IN_PROGRESS",
            "boundary_type": "CONTINUOUS",
            "time_base_num": asset["time_base_num"],
            "time_base_den": asset["time_base_den"],
            "confidence": None,
            "evidence_notes": "Loopback smoke test only; not a human reference.",
            "created_at_utc": now,
            "updated_at_utc": now,
        }
        request = Request(  # noqa: S310
            f"{base}/api/validate-annotation",
            data=(json.dumps(annotation) + "\n").encode(),
            headers={"Content-Type": "application/x-ndjson"},
            method="POST",
        )
        with urlopen(request, timeout=10) as response:  # noqa: S310
            validation = json.loads(response.read())
        checks = {
            "root_html": b"candidate-blind review" in root,
            "candidate_blind_notice": "397 条候选".encode() in root,
            "asset_count": len(assets) == 9,
            "no_predictions_in_asset_api": all(
                not ({"category", "reason", "candidate", "score"} & value.keys())
                for value in assets.values()
            ),
            "exact_frame_zero": (
                int(frame["decoded_pts"]) == int(frame["frame"]["pts"])
                and int(frame["frame"]["frame_index"]) == 0
            ),
            "frame_png": image.startswith(b"\x89PNG\r\n\x1a\n"),
            "jsonl_validation": validation.get("status") == "PASS",
        }
        return {
            "schema_version": "coframe.phase03123-review-smoke/v1",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "assets": len(assets),
            "host": "127.0.0.1",
            "network_scope": "LOOPBACK_ONLY",
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=WORK)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("build")
    serve_parser = commands.add_parser("serve")
    serve_parser.add_argument("pass_id", choices=("PASS1", "PASS2"))
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if args.action == "build":
        print(json.dumps(build(args.root.resolve()), ensure_ascii=False, indent=2))
    else:
        serve(args.root.resolve(), args.pass_id, args.host, args.port)


if __name__ == "__main__":
    main()
