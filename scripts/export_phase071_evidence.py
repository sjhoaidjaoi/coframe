"""Export Phase 07.1 outputs, review derivatives and local owner-review page."""

from __future__ import annotations

# ruff: noqa: E501, RUF001, S603
import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import StoryOptRun
from coframe_backend.db.session import create_session_factory
from coframe_backend.storyrender.service import StoryRenderService

REVIEW = PROJECT_ROOT / ".tools/phase-07-1/review"
OWNER = REVIEW / "owner-review"
OLD_REVIEW = PROJECT_ROOT / ".tools/phase-07/review"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def frame_rgb(ffmpeg: Path, path: Path, time_us: int) -> np.ndarray:
    probe = subprocess.run(
        [
            str(PROJECT_ROOT / ".tools/ffmpeg/9.1/bin/ffprobe.exe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])
    completed = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{time_us / 1_000_000:.6f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    pixels = np.frombuffer(completed.stdout, dtype=np.uint8)
    if pixels.size != width * height * 3:
        raise RuntimeError("FRAME_DECODE_FAILED")
    return pixels.reshape(height, width, 3)


def save_frame(ffmpeg: Path, source: Path, time_us: int, target: Path) -> None:
    image = cv2.cvtColor(frame_rgb(ffmpeg, source, time_us), cv2.COLOR_RGB2BGR)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(target), image, [cv2.IMWRITE_JPEG_QUALITY, 94]):
        raise RuntimeError("FRAME_WRITE_FAILED")


def contact_sheet(ffmpeg: Path, source: Path, duration_us: int, target: Path) -> list[int]:
    times = [round((index + 0.5) * duration_us / 10) for index in range(10)]
    thumb_w, thumb_h, label_h = 320, 180, 28
    sheet = np.zeros((2 * (thumb_h + label_h), 5 * thumb_w, 3), dtype=np.uint8)
    for index, time_us in enumerate(times):
        rgb = frame_rgb(ffmpeg, source, time_us)
        source_h, source_w = rgb.shape[:2]
        scale = min(thumb_w / source_w, thumb_h / source_h)
        resized = cv2.resize(
            cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
            (round(source_w * scale), round(source_h * scale)),
            interpolation=cv2.INTER_AREA,
        )
        tile = np.zeros((thumb_h, thumb_w, 3), dtype=np.uint8)
        y = (thumb_h - resized.shape[0]) // 2
        x = (thumb_w - resized.shape[1]) // 2
        tile[y : y + resized.shape[0], x : x + resized.shape[1]] = resized
        row, column = divmod(index, 5)
        sheet_y = row * (thumb_h + label_h)
        sheet_x = column * thumb_w
        sheet[sheet_y : sheet_y + thumb_h, sheet_x : sheet_x + thumb_w] = tile
        cv2.putText(
            sheet,
            f"{time_us / 1_000_000:06.2f}s",
            (sheet_x + 8, sheet_y + thumb_h + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (235, 235, 235),
            1,
            cv2.LINE_AA,
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(target), sheet, [cv2.IMWRITE_JPEG_QUALITY, 92]):
        raise RuntimeError("CONTACT_SHEET_WRITE_FAILED")
    return times


def waveform(ffmpeg: Path, source: Path, target: Path) -> None:
    subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-filter_complex",
            "showwavespic=s=1800x360:colors=0x2ca58d",
            "-frames:v",
            "1",
            str(target),
        ],
        check=True,
    )


def audio_stats(ffmpeg: Path, source: Path) -> dict[str, float]:
    completed = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-i",
            str(source),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "NUL",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result: dict[str, float] = {}
    for key in ("mean_volume", "max_volume"):
        match = re.search(rf"{key}:\s*(-?[0-9.]+) dB", completed.stderr)
        if match:
            result[key] = float(match.group(1))
    return result


def transition_times(plan: object) -> tuple[dict[str, object], dict[str, int]]:
    transition = next(
        (row for row in plan.transitions if row.kind != "HARD_CUT"),
        plan.transitions[0],
    )
    target = next(row for row in plan.clips if row.clip_id == transition.to_clip_id)
    boundary = target.output_start_us
    if transition.kind == "HARD_CUT":
        middle = boundary
        before = max(0, boundary - 120_000)
        after = min(plan.total_duration_us - 1, boundary + 120_000)
    else:
        middle = boundary + transition.overlap_us // 2
        before = max(0, boundary - 120_000)
        after = min(
            plan.total_duration_us - 1,
            boundary + transition.overlap_us + 120_000,
        )
    return (
        {
            "transition_id": transition.transition_id,
            "kind": transition.kind,
            "overlap_us": transition.overlap_us,
            "overlap_frames": transition.overlap_frames,
        },
        {"before_us": before, "middle_us": middle, "after_us": after},
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--market-run", type=UUID, required=True)
    parser.add_argument("--fast-run", type=UUID, required=True)
    parser.add_argument("--calm-run", type=UUID, required=True)
    parser.add_argument("--campus-run", type=UUID, required=True)
    parser.add_argument("--legacy-infeasible-run", type=UUID)
    args = parser.parse_args()
    REVIEW.mkdir(parents=True, exist_ok=True)
    OWNER.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    ffmpeg = settings.ffmpeg_path
    database = create_database_engine(settings)
    sessions = create_session_factory(database)
    experiments = {
        "market-travel": args.market_run,
        "market-fast": args.fast_run,
        "market-calm": args.calm_run,
        "campus": args.campus_run,
    }
    evidence: dict[str, object] = {
        "schema_version": "coframe.phase071-experiment-evidence/v1",
        "experiments": {},
        "classification": "SAME_SOURCE_PUBLIC_TRAVEL_WINDOWS_PLUS_PUBLIC_CAMPUS",
    }
    rows: dict[str, dict[str, object]] = {}
    try:
        auto = AutoEditService(settings, database)
        renders = StoryRenderService(settings, database)
        for name, run_id in experiments.items():
            run = auto.get(run_id)
            if run["status"] != "SUCCEEDED" or run.get("render_run_id") is None:
                raise RuntimeError(f"EXPERIMENT_NOT_SUCCESSFUL:{name}")
            detail = renders.detail(UUID(str(run["render_run_id"])))
            _status, source = renders.content(UUID(str(run["render_run_id"])))
            target = REVIEW / f"phase071-{name}.mp4"
            if source.resolve() != target.resolve():
                shutil.copy2(source, target)
            item = OWNER / name
            item.mkdir(parents=True, exist_ok=True)
            times = contact_sheet(
                ffmpeg,
                target,
                detail.plan.total_duration_us,
                item / "contact-sheet.jpg",
            )
            waveform(ffmpeg, target, item / "waveform.png")
            transition, points = transition_times(detail.plan)
            for point, time_us in points.items():
                save_frame(
                    ffmpeg,
                    target,
                    time_us,
                    item / "transition" / f"{point}.jpg",
                )
            subtitle_frame = None
            if detail.plan.subtitles:
                subtitle = detail.plan.subtitles[0]
                subtitle_time = (
                    subtitle.output_start_us + subtitle.output_end_us
                ) // 2
                save_frame(
                    ffmpeg,
                    target,
                    subtitle_time,
                    item / "subtitle.jpg",
                )
                subtitle_frame = {
                    "time_us": subtitle_time,
                    "text_omitted_from_index": True,
                }
            with sessions() as session:
                story_run = session.get(StoryOptRun, UUID(str(run["storyopt_run_id"])))
                if story_run is None:
                    raise RuntimeError(f"STORYOPT_RUN_MISSING:{name}")
                timeline = story_run.result_json.get("timeline")
            if not isinstance(timeline, dict):
                raise RuntimeError(f"TIMELINE_MISSING:{name}")
            durations = [
                row.output_end_us - row.output_start_us for row in detail.plan.clips
            ]
            quality = dict(detail.run.validation or {}).get("quality_review")
            record = {
                "name": name,
                "auto_edit_run_id": str(run_id),
                "render_run_id": str(run["render_run_id"]),
                "storyopt_run_id": str(run["storyopt_run_id"]),
                "prompt": run["prompt"],
                "video_path": str(target.resolve()),
                "file_size_bytes": target.stat().st_size,
                "sha256": sha256(target),
                "duration_us": detail.plan.total_duration_us,
                "frames": detail.run.validation["output_frame_count"],
                "width": detail.run.validation["output_width"],
                "height": detail.run.validation["output_height"],
                "fps": "30/1",
                "clip_count": len(detail.plan.clips),
                "minimum_clip_duration_us": min(durations),
                "median_clip_duration_us": round(float(np.median(durations))),
                "maximum_clip_duration_us": max(durations),
                "ultra_short_ratio": sum(row < 1_200_000 for row in durations)
                / len(durations),
                "transition_counts": dict(
                    Counter(row.kind for row in detail.plan.transitions)
                ),
                "filter_counts": dict(
                    Counter(row.filter_preset for row in detail.plan.clips)
                ),
                "motion_counts": dict(
                    Counter(row.motion_effect for row in detail.plan.clips)
                ),
                "text_overlays": [row.text for row in detail.plan.text_overlays],
                "music": [
                    row.track_id
                    for row in detail.plan.audio_tracks
                    if row.kind == "MUSIC"
                ],
                "subtitle_count": len(detail.plan.subtitles),
                "timeline": timeline,
                "render_plan": detail.plan.model_dump(mode="json"),
                "quality_review": quality,
                "audio_stats": audio_stats(ffmpeg, target),
                "contact_sheet_times_us": times,
                "selected_transition": transition,
                "selected_transition_points_us": points,
                "subtitle_frame": subtitle_frame,
                "external_review_authorized": True,
                "redistribution_authorized": True,
                "license_note": "Public CC0/Public Domain source derivatives plus project-owned music.",
            }
            rows[name] = record
        if args.legacy_infeasible_run is not None:
            legacy = auto.get(args.legacy_infeasible_run)
            evidence["legacy_same_material_attempt"] = {
                "run_id": str(args.legacy_infeasible_run),
                "status": legacy["status"],
                "error_code": legacy["error_code"],
                "reason": "The original 28s prompt cannot fit 1.5s minimum clips and dissolvable transition reserve without duplicate or frozen content.",
            }
        old = json.loads((OLD_REVIEW / "evidence.json").read_text(encoding="utf-8"))
        old_rows = {}
        for key in (
            "experiment-a-travel",
            "experiment-b-campus",
            "experiment-c-fast",
            "experiment-c-calm",
        ):
            row = old["experiments"][key]
            durations = [
                item["output_end_us"] - item["output_start_us"]
                for item in row["plan"]["clips"]
            ]
            old_rows[key] = {
                "video_path": str((OLD_REVIEW / f"{key}.mp4").resolve()),
                "sha256": row["sha256"],
                "duration_us": row["status"]["validation"]["output_duration_us"],
                "clip_count": len(durations),
                "minimum_clip_duration_us": min(durations),
                "median_clip_duration_us": round(float(np.median(durations))),
                "maximum_clip_duration_us": max(durations),
                "ultra_short_ratio": sum(item < 1_200_000 for item in durations)
                / len(durations),
                "transition_counts": dict(
                    Counter(item["kind"] for item in row["plan"]["transitions"])
                ),
                "external_review_authorized": False,
            }
        evidence["experiments"] = rows
        evidence["old_phase07_baseline"] = old_rows
        evidence["intent_comparison"] = {
            "same_input_assets": True,
            "fast_clip_count": rows["market-fast"]["clip_count"],
            "calm_clip_count": rows["market-calm"]["clip_count"],
            "fast_transition_counts": rows["market-fast"]["transition_counts"],
            "calm_transition_counts": rows["market-calm"]["transition_counts"],
            "fast_filter_counts": rows["market-fast"]["filter_counts"],
            "calm_filter_counts": rows["market-calm"]["filter_counts"],
            "different_output": rows["market-fast"]["sha256"]
            != rows["market-calm"]["sha256"],
        }
        evidence["limitations"] = [
            "Three travel assets are contiguous windows from one public source recording, not independent devices.",
            "Algorithmic quality checks are not subjective user satisfaction.",
            "Owner visual acceptance remains PENDING_REVIEW.",
        ]
        (REVIEW / "phase071-evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    finally:
        database.dispose()

    cards = []
    for name in ("market-travel", "market-fast", "market-calm", "campus"):
        row = rows[name]
        item = OWNER / name
        cards.append(
            "<section>"
            f"<h2>{html.escape(name)}</h2>"
            f"<p>{html.escape(str(row['prompt']))}</p>"
            f"<video controls preload='metadata' src='../phase071-{name}.mp4'></video>"
            f"<p>{row['duration_us']} µs · {row['clip_count']} clips · "
            f"median {row['median_clip_duration_us']} µs · "
            f"transitions {html.escape(json.dumps(row['transition_counts']))}</p>"
            f"<img src='{name}/contact-sheet.jpg'>"
            "<div class='row'>"
            f"<img src='{name}/transition/before_us.jpg'>"
            f"<img src='{name}/transition/middle_us.jpg'>"
            f"<img src='{name}/transition/after_us.jpg'>"
            "</div>"
            f"<img class='wave' src='{name}/waveform.png'>"
            + (
                f"<img src='{name}/subtitle.jpg'>"
                if row["subtitle_frame"]
                else ""
            )
            + f"<pre>{html.escape(json.dumps(row['quality_review'], ensure_ascii=False, indent=2))}</pre>"
            "</section>"
        )
    page = """<!doctype html><meta charset="utf-8"><title>Phase 07.1 Owner Review</title>
<style>body{font:15px system-ui;max-width:1500px;margin:28px auto;background:#edf2f1;color:#17282b}
section{background:white;padding:20px;margin:22px 0;border-radius:14px}video{width:100%;max-height:720px;background:#101719}
img{max-width:100%;border-radius:8px;margin:6px 0}.row{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.row img{height:300px;object-fit:contain;background:#101719}.wave{background:#101719}textarea{width:100%;height:100px}
.sources{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:12px}
pre{white-space:pre-wrap;max-height:420px;overflow:auto}</style>
<h1>同幕 CoFrame Phase 07.1 负责人审查</h1>
<p>原 Phase 07 四部 MP4 保持只读；以下为 Phase 07.1 新成片。所有视频支持播放、暂停、拖动、音量与全屏。</p>
<section><h2>旧版与新版说明</h2><p>旧版旅游 24 个片段、媒体镜头约 1.3 秒；新版市场旅行 10 个片段、
中位 3.2 秒，9 个实际叠化、暖色调色、项目自有 118 BPM 音乐、开场/章节/收尾标题和数字推拉。
旧素材完全相同要求的新版试运行因 28 秒硬约束与转场预留不足被判不可行，没有用重复画面凑时长。</p></section>
<section><h2>原始素材参考</h2><div class='sources'>
<video controls preload='metadata' src='../../input/hoian-market-arrival.mp4'></video>
<video controls preload='metadata' src='../../input/hoian-market-walk.mp4'></video>
<video controls preload='metadata' src='../../input/hoian-market-food.mp4'></video>
<video controls preload='metadata' src='../../input/apsan-campus.mp4'></video>
<video controls preload='metadata' src='../../input/umgc-commencement.mp4'></video>
</div></section>
<section><h2>Phase 07 旧版</h2><div class='sources'>
<video controls preload='metadata' src='../../../phase-07/review/experiment-a-travel.mp4'></video>
<video controls preload='metadata' src='../../../phase-07/review/experiment-b-campus.mp4'></video>
<video controls preload='metadata' src='../../../phase-07/review/experiment-c-fast.mp4'></video>
<video controls preload='metadata' src='../../../phase-07/review/experiment-c-calm.mp4'></video>
</div></section>
""" + "".join(cards) + """
<section><h2>负责人真实反馈（不得自动预填通过）</h2>
<label>结论 <select id="decision"><option value="">请选择</option><option>明显改善</option><option>部分改善</option><option>未改善</option></select></label>
<p><textarea id="feedback" placeholder="请填写真实观看反馈"></textarea></p>
<button onclick="saveFeedback()">保存到本浏览器</button><pre id="saved"></pre>
<script>
const key='coframe-phase071-owner-review';
function saveFeedback(){const v={decision:decision.value,feedback:feedback.value,savedAt:new Date().toISOString()};localStorage.setItem(key,JSON.stringify(v));document.getElementById('saved').textContent=JSON.stringify(v,null,2)}
const prior=localStorage.getItem(key);if(prior){const v=JSON.parse(prior);decision.value=v.decision||'';feedback.value=v.feedback||'';document.getElementById('saved').textContent=JSON.stringify(v,null,2)}
</script></section></body>"""
    (OWNER / "index.html").write_text(page, encoding="utf-8")
    print(
        json.dumps(
            {
                "owner_review": str(OWNER / "index.html"),
                "evidence": str(REVIEW / "phase071-evidence.json"),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
