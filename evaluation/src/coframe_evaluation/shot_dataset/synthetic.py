"""Deterministic generation of synthetic videos with exact known boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.models import (
    BoundaryType,
    DatasetAsset,
    DatasetManifest,
    SyntheticEvent,
    SyntheticManifest,
    SyntheticRecord,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

GENERATOR_VERSION = "coframe-synthetic-shot-generator/v2"
FRAME_RATE = 30
VIDEO_TIMESCALE = 15360


@dataclass(frozen=True, slots=True)
class EventSpec:
    boundary_type: BoundaryType
    boundary_seconds: float | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class SyntheticSpec:
    synthetic_id: str
    synthetic_category: str
    scene_config: str
    random_seed: int
    duration_seconds: float
    width: int
    height: int
    inputs: tuple[str, ...]
    filter_complex: str
    events: tuple[EventSpec, ...]


def _scene_pattern(index: int, width: int, height: int, duration: float) -> str:
    patterns = [
        f"testsrc2=size={width}x{height}:rate={FRAME_RATE}:duration={duration}",
        f"smptebars=size={width}x{height}:rate={FRAME_RATE}:duration={duration}",
        (
            f"color=c=0x1b4f72:s={width}x{height}:r={FRAME_RATE}:d={duration},"
            f"drawbox=x=40:y=80:w=180:h=160:color=0xf7dc6f:t=fill,"
            f"drawbox=x={width - 220}:y={height - 180}:w=140:h=120:"
            "color=0xec7063:t=fill"
        ),
        (f"rgbtestsrc=size={width}x{height}:rate={FRAME_RATE}:duration={duration},hue=h='18*t'"),
    ]
    return patterns[index % len(patterns)]


def _hard_cut_spec(
    synthetic_id: str,
    *,
    cuts: tuple[float, ...],
    duration: float,
    width: int = 640,
    height: int = 360,
    category: str = "multiple_hard_cut",
) -> SyntheticSpec:
    boundaries = (0.0, *cuts, duration)
    segments = [boundaries[index + 1] - boundaries[index] for index in range(len(boundaries) - 1)]
    inputs = tuple(
        _scene_pattern(index, width, height, round(segment, 6))
        for index, segment in enumerate(segments)
    )
    normalized = ";".join(
        f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v{index}]"
        for index in range(len(inputs))
    )
    labels = "".join(f"[v{index}]" for index in range(len(inputs)))
    graph = f"{normalized};{labels}concat=n={len(inputs)}:v=1:a=0,format=yuv420p[vout]"
    events = tuple(EventSpec("HARD_CUT", boundary_seconds=cut) for cut in cuts)
    return SyntheticSpec(
        synthetic_id=synthetic_id,
        synthetic_category=category,
        scene_config="sequential deterministic lavfi scenes",
        random_seed=3100 + len(cuts) * 101,
        duration_seconds=duration,
        width=width,
        height=height,
        inputs=inputs,
        filter_complex=graph,
        events=events,
    )


def _xfade_spec(
    synthetic_id: str,
    *,
    transition: str,
    offset: float,
    duration: float,
    output_duration: float,
    category: str,
    width: int = 640,
    height: int = 360,
) -> SyntheticSpec:
    first = _scene_pattern(0, width, height, round(offset + duration + 0.5, 6))
    second = _scene_pattern(1, width, height, round(output_duration - offset + 0.5, 6))
    graph = (
        "[0:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v0];"
        "[1:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v1];"
        f"[v0][v1]xfade=transition={transition}:duration={duration}:"
        f"offset={offset},format=yuv420p[vout]"
    )
    return SyntheticSpec(
        synthetic_id=synthetic_id,
        synthetic_category=category,
        scene_config=f"two deterministic scenes with {transition}",
        random_seed=4100 + round(offset * 100) + round(duration * 10),
        duration_seconds=output_duration,
        width=width,
        height=height,
        inputs=(first, second),
        filter_complex=graph,
        events=(
            EventSpec(
                boundary_type=(
                    "DISSOLVE"
                    if transition == "dissolve"
                    else "WIPE"
                    if "wipe" in transition
                    else "OTHER_GRADUAL"
                ),
                start_seconds=offset,
                end_seconds=offset + duration,
            ),
        ),
    )


def _single_filter_spec(
    synthetic_id: str,
    *,
    category: str,
    scene_config: str,
    duration: float,
    source: str,
    video_filter: str,
    events: tuple[EventSpec, ...],
    seed: int,
    width: int = 640,
    height: int = 360,
) -> SyntheticSpec:
    del width, height
    graph = f"[0:v]{video_filter},format=yuv420p[vout]"
    return SyntheticSpec(
        synthetic_id=synthetic_id,
        synthetic_category=category,
        scene_config=scene_config,
        random_seed=seed,
        duration_seconds=duration,
        width=640,
        height=360,
        inputs=(source,),
        filter_complex=graph,
        events=events,
    )


def synthetic_specs() -> list[SyntheticSpec]:
    specs = [
        _hard_cut_spec(
            "syn-hard-cut-two",
            cuts=(3.0,),
            duration=6.0,
            category="two_scene_hard_cut",
        ),
        _hard_cut_spec(
            "syn-hard-cut-four",
            cuts=(2.5, 5.0, 7.5),
            duration=10.0,
            category="multi_scene_hard_cut",
        ),
        _hard_cut_spec(
            "syn-hard-cut-rapid",
            cuts=(1.0, 2.5, 3.8, 5.0),
            duration=6.0,
            category="rapid_hard_cut",
        ),
        _single_filter_spec(
            "syn-fade-in",
            category="fade_in",
            scene_config="testsrc2 with one-second fade from black",
            duration=4.0,
            source=_scene_pattern(0, 640, 360, 4.0),
            video_filter="fade=t=in:st=0:d=1",
            events=(EventSpec("FADE_IN", start_seconds=0.0, end_seconds=1.0),),
            seed=5101,
        ),
        _single_filter_spec(
            "syn-fade-out",
            category="fade_out",
            scene_config="smptebars with one-second fade to black",
            duration=4.0,
            source=_scene_pattern(1, 640, 360, 4.0),
            video_filter="fade=t=out:st=3:d=1",
            events=(EventSpec("FADE_OUT", start_seconds=3.0, end_seconds=4.0),),
            seed=5102,
        ),
        _single_filter_spec(
            "syn-fade-in-out",
            category="fade_in_and_out",
            scene_config="one-second fade in and one-second fade out",
            duration=6.0,
            source=_scene_pattern(3, 640, 360, 6.0),
            video_filter="fade=t=in:st=0:d=1,fade=t=out:st=5:d=1",
            events=(
                EventSpec("FADE_IN", start_seconds=0.0, end_seconds=1.0),
                EventSpec("FADE_OUT", start_seconds=5.0, end_seconds=6.0),
            ),
            seed=5103,
        ),
        _xfade_spec(
            "syn-dissolve-1s",
            transition="dissolve",
            offset=2.5,
            duration=1.0,
            output_duration=6.0,
            category="cross_dissolve",
        ),
        _xfade_spec(
            "syn-dissolve-2s",
            transition="dissolve",
            offset=2.0,
            duration=2.0,
            output_duration=7.0,
            category="long_cross_dissolve",
        ),
        _xfade_spec(
            "syn-dissolve-04s",
            transition="dissolve",
            offset=2.3,
            duration=0.4,
            output_duration=5.0,
            category="short_cross_dissolve",
        ),
        _xfade_spec(
            "syn-wipe-left",
            transition="wipeleft",
            offset=2.5,
            duration=1.0,
            output_duration=6.0,
            category="wipe",
        ),
        _xfade_spec(
            "syn-circle-open",
            transition="circleopen",
            offset=2.5,
            duration=1.2,
            output_duration=6.0,
            category="other_gradual",
        ),
        _single_filter_spec(
            "syn-flash-single",
            category="single_flash_negative",
            scene_config="one continuous scene with a 100 ms white flash",
            duration=6.0,
            source=_scene_pattern(0, 640, 360, 6.0),
            video_filter=(
                "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='between(t,3.0,3.1)'"
            ),
            events=(EventSpec("FLASH_NEGATIVE", start_seconds=3.0, end_seconds=3.1),),
            seed=5104,
        ),
        _single_filter_spec(
            "syn-flash-burst",
            category="flash_burst_negative",
            scene_config="three short flashes in one continuous scene",
            duration=6.0,
            source=_scene_pattern(3, 640, 360, 6.0),
            video_filter=(
                "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:"
                "enable='between(t,2.0,2.07)+between(t,3.0,3.08)+between(t,4.0,4.05)'"
            ),
            events=(EventSpec("FLASH_NEGATIVE", start_seconds=2.0, end_seconds=4.05),),
            seed=5105,
        ),
        _single_filter_spec(
            "syn-exposure-ramp",
            category="continuous_exposure_change",
            scene_config="sinusoidal brightness ramp without an editorial cut",
            duration=6.0,
            source=_scene_pattern(0, 640, 360, 6.0),
            video_filter="eq=brightness='0.22*sin(2*PI*t/5)':eval=frame",
            events=(EventSpec("EXPOSURE_NEGATIVE", start_seconds=0.0, end_seconds=6.0),),
            seed=5106,
        ),
        _single_filter_spec(
            "syn-camera-pan",
            category="camera_pan_negative",
            scene_config="slow crop pan across a larger synthetic scene",
            duration=6.0,
            source=f"testsrc2=size=960x540:rate={FRAME_RATE}:duration=6",
            video_filter="crop=640:360:x='(in_w-out_w)*t/6':y='(in_h-out_h)/2'",
            events=(EventSpec("MOTION_NEGATIVE", start_seconds=0.0, end_seconds=6.0),),
            seed=5107,
        ),
        _single_filter_spec(
            "syn-fast-motion",
            category="fast_camera_motion_negative",
            scene_config="repeated fast horizontal crop movement",
            duration=5.0,
            source=f"testsrc2=size=960x540:rate={FRAME_RATE}:duration=5",
            video_filter=(
                "crop=640:360:x='(in_w-out_w)*(0.5+0.5*sin(2*PI*1.2*t))':y='(in_h-out_h)/2'"
            ),
            events=(EventSpec("MOTION_NEGATIVE", start_seconds=0.0, end_seconds=5.0),),
            seed=5108,
        ),
        _single_filter_spec(
            "syn-handheld-shake",
            category="handheld_shake_negative",
            scene_config="bounded high-frequency crop offsets",
            duration=6.0,
            source=f"testsrc2=size=720x420:rate={FRAME_RATE}:duration=6",
            video_filter=(
                "crop=640:360:x='(in_w-out_w)/2+20*sin(14*t)':y='(in_h-out_h)/2+12*sin(19*t)'"
            ),
            events=(EventSpec("MOTION_NEGATIVE", start_seconds=0.0, end_seconds=6.0),),
            seed=5109,
        ),
        _single_filter_spec(
            "syn-occlusion-pass",
            category="foreground_occlusion_negative",
            scene_config="large dark box crosses a continuous scene",
            duration=6.0,
            source=_scene_pattern(2, 640, 360, 6.0),
            video_filter=(
                "drawbox=x=220:y=0:w=180:h=ih:color=black:t=fill:enable='between(t,2.0,4.2)'"
            ),
            events=(EventSpec("OCCLUSION_NEGATIVE", start_seconds=2.0, end_seconds=4.2),),
            seed=5110,
        ),
        _single_filter_spec(
            "syn-low-light",
            category="low_light_negative",
            scene_config="dark textured scene with deterministic temporal noise",
            duration=6.0,
            source=_scene_pattern(3, 640, 360, 6.0),
            video_filter=("eq=brightness=-0.28:contrast=1.15,noise=alls=10:allf=t+u:all_seed=5111"),
            events=(EventSpec("EXPOSURE_NEGATIVE", start_seconds=0.0, end_seconds=6.0),),
            seed=5111,
        ),
        _single_filter_spec(
            "syn-continuous-static",
            category="continuous_no_cut",
            scene_config="fixed synthetic pattern with no editorial boundary",
            duration=5.0,
            source=(
                "color=c=0x283747:s=640x360:r=30:d=5,"
                "drawbox=x=230:y=110:w=180:h=140:color=0xf4d03f:t=fill"
            ),
            video_filter="null",
            events=(EventSpec("CONTINUOUS", start_seconds=0.0, end_seconds=5.0),),
            seed=5112,
        ),
        _single_filter_spec(
            "syn-continuous-motion",
            category="continuous_motion_no_cut",
            scene_config="continuous motion in one synthetic scene",
            duration=7.0,
            source=f"testsrc2=size=760x428:rate={FRAME_RATE}:duration=7",
            video_filter=(
                "crop=640:360:x='(in_w-out_w)*(0.5+0.45*sin(t))':"
                "y='(in_h-out_h)*(0.5+0.35*cos(0.8*t))'"
            ),
            events=(EventSpec("MOTION_NEGATIVE", start_seconds=0.0, end_seconds=7.0),),
            seed=5113,
        ),
        _hard_cut_spec(
            "syn-hard-cut-portrait",
            cuts=(2.5,),
            duration=6.0,
            width=360,
            height=640,
            category="portrait_hard_cut",
        ),
        _hard_cut_spec(
            "syn-hard-cut-wide",
            cuts=(2.5, 5.0),
            duration=7.0,
            width=960,
            height=540,
            category="wide_hard_cut",
        ),
        _xfade_spec(
            "syn-dissolve-moving",
            transition="dissolve",
            offset=2.5,
            duration=1.5,
            output_duration=7.0,
            category="dissolve_with_motion",
            width=960,
            height=540,
        ),
    ]
    mixed_spec = SyntheticSpec(
        synthetic_id="syn-mixed-transitions",
        synthetic_category="mixed_hard_and_gradual",
        scene_config="dissolve and wipe followed by a hard concat at 8.0 seconds",
        random_seed=6200,
        duration_seconds=9.5,
        width=640,
        height=360,
        inputs=(
            _scene_pattern(0, 640, 360, 3.5),
            _scene_pattern(1, 640, 360, 3.5),
            _scene_pattern(2, 640, 360, 3.5),
            _scene_pattern(3, 640, 360, 1.5),
        ),
        filter_complex=(
            "[0:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v0];"
            "[1:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v1];"
            "[2:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v2];"
            "[3:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v3];"
            "[v0][v1]xfade=transition=fade:duration=1:offset=1.5[x1];"
            "[x1][v2]xfade=transition=wipeleft:duration=1:offset=4.5[x2];"
            "[x2][v3]concat=n=2:v=1:a=0,format=yuv420p[vout]"
        ),
        events=(
            EventSpec("DISSOLVE", start_seconds=1.5, end_seconds=2.5),
            EventSpec("WIPE", start_seconds=4.5, end_seconds=5.5),
            EventSpec("HARD_CUT", boundary_seconds=8.0),
        ),
    )
    specs.append(mixed_spec)
    return specs


def _seconds_to_pts(seconds: float, time_base: TimeBase) -> int:
    return round(Fraction(str(seconds)) * time_base.den / time_base.num)


def _ffmpeg_arguments(spec: SyntheticSpec, output_path: Path) -> list[str]:
    arguments: list[str] = ["-hide_banner", "-nostdin", "-v", "error", "-n"]
    for source in spec.inputs:
        arguments.extend(["-f", "lavfi", "-i", source])
    arguments.extend(
        [
            "-filter_complex",
            spec.filter_complex,
            "-map",
            "[vout]",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "1",
            "-r",
            str(FRAME_RATE),
            "-fps_mode",
            "cfr",
            "-video_track_timescale",
            str(VIDEO_TIMESCALE),
            "-movflags",
            "+faststart",
            "-t",
            f"{spec.duration_seconds:.6f}",
            str(output_path),
        ]
    )
    return arguments


def _normalize_arguments(arguments: list[str], repo_root: Path) -> list[str]:
    normalized = []
    for item in arguments:
        normalized.append(item.replace(str(repo_root), "<repo-root>"))
    return normalized


def _events_for_record(
    spec: SyntheticSpec,
    time_base: TimeBase,
) -> list[SyntheticEvent]:
    events: list[SyntheticEvent] = []
    for event in spec.events:
        if event.boundary_type == "HARD_CUT":
            boundary_seconds = event.boundary_seconds
            if boundary_seconds is None:
                raise ValueError("Hard-cut generator event has no boundary time")
            events.append(
                SyntheticEvent(
                    boundary_type=event.boundary_type,
                    boundary_pts=_seconds_to_pts(boundary_seconds, time_base),
                )
            )
        else:
            events.append(
                SyntheticEvent(
                    boundary_type=event.boundary_type,
                    start_pts=(
                        None
                        if event.start_seconds is None
                        else _seconds_to_pts(event.start_seconds, time_base)
                    ),
                    end_pts=(
                        None
                        if event.end_seconds is None
                        else _seconds_to_pts(event.end_seconds, time_base)
                    ),
                )
            )
    return events


def _verify_events(
    spec: SyntheticSpec,
    events: list[SyntheticEvent],
    frame_pts: list[int],
    time_base: TimeBase,
) -> tuple[Literal["PASS", "FAIL"], list[str]]:
    details: list[str] = []
    status: Literal["PASS", "FAIL"] = "PASS"
    if len(frame_pts) != round(spec.duration_seconds * FRAME_RATE):
        status = "FAIL"
        details.append(
            f"expected {round(spec.duration_seconds * FRAME_RATE)} frames, got {len(frame_pts)}"
        )
    if time_base != TimeBase(num=1, den=VIDEO_TIMESCALE) or any(
        pts != index * (VIDEO_TIMESCALE // FRAME_RATE) for index, pts in enumerate(frame_pts)
    ):
        status = "FAIL"
        details.append("display PTS do not match the exact zero-based CFR grid")
    frame_set = set(frame_pts)
    for event in events:
        if event.boundary_type == "HARD_CUT":
            if event.boundary_pts not in frame_set:
                status = "FAIL"
                details.append(f"hard-cut PTS {event.boundary_pts} is not a displayed frame")
            else:
                details.append(f"hard-cut PTS {event.boundary_pts} confirmed")
        elif event.start_pts is not None and event.end_pts is not None:
            duration_pts = _seconds_to_pts(spec.duration_seconds, time_base)
            if not (0 <= event.start_pts < event.end_pts <= duration_pts):
                status = "FAIL"
                details.append(f"{event.boundary_type} interval is outside output PTS coverage")
            elif event.start_pts not in frame_set:
                status = "FAIL"
                details.append(f"{event.boundary_type} start is not a displayed frame")
            else:
                details.append(
                    f"{event.boundary_type} [{event.start_pts},{event.end_pts}) confirmed"
                )
    return status, details


def verify_synthetic_output(
    spec: SyntheticSpec,
    output_path: Path,
    toolchain: MediaToolchain,
) -> tuple[TimeBase, list[SyntheticEvent], list[str]]:
    base = toolchain.probe_json(output_path, ["-show_streams"], timeout_seconds=60)
    frames = toolchain.probe_json(
        output_path, ["-select_streams", "v:0", "-show_entries", "frame=pts"], timeout_seconds=60
    )
    streams = base.get("streams")
    if not isinstance(streams, list) or len(streams) != 1 or not isinstance(streams[0], dict):
        raise RuntimeError(f"Expected one synthetic video stream: {spec.synthetic_id}")
    video = streams[0]
    numerator, denominator = str(video["time_base"]).split("/", 1)
    time_base = TimeBase(num=int(numerator), den=int(denominator))
    if (
        video.get("codec_type") != "video"
        or (video.get("width"), video.get("height")) != (spec.width, spec.height)
        or int(video["duration_ts"]) != _seconds_to_pts(spec.duration_seconds, time_base)
    ):
        raise RuntimeError(f"Unexpected synthetic stream geometry or duration: {spec.synthetic_id}")
    frame_rows = frames.get("frames")
    if not isinstance(frame_rows, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("pts"), int) for row in frame_rows
    ):
        raise RuntimeError(f"Missing synthetic frame PTS: {spec.synthetic_id}")
    frame_pts = [int(row["pts"]) for row in frame_rows]
    events = _events_for_record(spec, time_base)
    status, details = _verify_events(spec, events, frame_pts, time_base)
    if status != "PASS":
        raise RuntimeError(
            f"Synthetic boundary verification failed: {spec.synthetic_id}: {'; '.join(details)}"
        )
    return time_base, events, details


def generate_synthetic(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
) -> SyntheticManifest:
    recipe_path = paths.metadata / "synthetic_manifest.json"
    if recipe_path.exists():
        previous = SyntheticManifest.model_validate(read_json(recipe_path))
        if previous.generator_script_version != GENERATOR_VERSION:
            raise RuntimeError("Historical synthetic manifest requires an independent output root")
    paths.ensure()
    dataset_manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    records: list[SyntheticRecord] = []
    for spec in synthetic_specs():
        output_path = paths.synthetic / f"{spec.synthetic_id}.mp4"
        arguments = _ffmpeg_arguments(spec, output_path)
        if output_path.exists():
            time_base, events, details = verify_synthetic_output(spec, output_path, toolchain)
        else:
            with TemporaryDirectory(dir=paths.synthetic) as temporary:
                staged = Path(temporary) / output_path.name
                completed = toolchain.run(_ffmpeg_arguments(spec, staged), timeout_seconds=300)
                if completed.returncode != 0:
                    stderr = str(completed.stderr).strip()[-1200:]
                    raise RuntimeError(
                        f"Synthetic generation failed: {spec.synthetic_id}: {stderr}"
                    )
                time_base, events, details = verify_synthetic_output(spec, staged, toolchain)
                output_path.hardlink_to(staged)
        digest = sha256_file(output_path)
        record = SyntheticRecord(
            synthetic_id=spec.synthetic_id,
            source_work_id=f"synthetic-group:{spec.random_seed}",
            generator_script_version=GENERATOR_VERSION,
            random_seed=spec.random_seed,
            scene_config=spec.scene_config,
            synthetic_category=spec.synthetic_category,
            relative_path=output_path.name,
            output_sha256=digest,
            file_size=output_path.stat().st_size,
            time_base=time_base,
            frame_rate=TimeBase(num=FRAME_RATE, den=1),
            duration_pts=_seconds_to_pts(spec.duration_seconds, time_base),
            input_content=list(spec.inputs),
            ffmpeg_arguments=_normalize_arguments(arguments, paths.repo_root),
            events=events,
            boundary_verification="PASS",
            verification_details=details,
        )
        records.append(record)

    manifest = SyntheticManifest(
        schema_version="coframe.shot-synthetic-manifest/v1",
        generated_at_utc=datetime.now(UTC),
        generator_script_version=GENERATOR_VERSION,
        records=records,
    )

    existing = {asset.asset_id: asset for asset in dataset_manifest.assets}
    for record in records:
        if record.synthetic_id in existing:
            current = existing[record.synthetic_id]
            if (
                current.sample_class != "SYNTHETIC"
                or current.sha256 != record.output_sha256
                or current.file_size != record.file_size
            ):
                raise RuntimeError(
                    "Existing manifest asset conflicts with synthetic record: "
                    f"{record.synthetic_id}"
                )
            continue
        dataset_manifest.assets.append(
            DatasetAsset(
                asset_id=record.synthetic_id,
                source_work_id=record.source_work_id,
                title=record.synthetic_category,
                author="CoFrame generated control source",
                source_page_url=f"generator://{GENERATOR_VERSION}",
                download_url=None,
                license="TEAM_GENERATED_CONTROLLED_DATA",
                license_url=f"generator://{GENERATOR_VERSION}",
                attribution="CoFrame team-generated synthetic control sample",
                acquisition_time_utc=datetime.now(UTC),
                original_filename=f"{record.synthetic_id}.mp4",
                relative_path=record.relative_path,
                file_size=record.file_size,
                sha256=record.output_sha256,
                download_status="EXISTING",
                rights_status="ACCEPTED",
                sample_class="SYNTHETIC",
                original_status="EXTERNAL_ORIGINAL",
                source_selector="DATASET_SYNTHETIC",
                content_tags=[record.synthetic_category],
                rights_notes=[
                    "Generated solely from FFmpeg lavfi and team-authored filters.",
                ],
            )
        )
    dataset_manifest.assets.sort(key=lambda item: (item.sample_class, item.asset_id))
    write_json(paths.manifest, dataset_manifest.model_dump(mode="json"))
    write_json(recipe_path, manifest.model_dump(mode="json"))
    return manifest
