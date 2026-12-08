"""Build real encoded low/medium/4K and long-duration CPU measurement fixtures."""

from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    index_media,
    write_split_catalogs,
)
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file


@dataclass(frozen=True, slots=True)
class Fixture:
    case: str
    width: int
    height: int
    fps: int
    seconds: int
    vfr: bool = False

    @property
    def asset_id(self) -> str:
        return f"perf03123-{self.case}"


FIXTURES = (
    Fixture("720p-cfr", 1280, 720, 30, 8),
    Fixture("1080p-cfr", 1920, 1080, 30, 6),
    Fixture("4k-cfr", 3840, 2160, 30, 3),
    Fixture("720p-vfr", 1280, 720, 30, 8, vfr=True),
    Fixture("10min-720p", 1280, 720, 10, 600),
    Fixture("30min-720p", 1280, 720, 6, 1800),
)


def _encode(source: Path, target: Path, fixture: Fixture, tools: MediaToolchain) -> None:
    filters = [
        "scale=out_color_matrix=bt709:out_range=tv",
        "format=yuv420p",
    ]
    if fixture.vfr:
        filters.insert(0, "settb=1/15360,setpts=N*512+min(N\\,10)*512")
    args = [
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-threads",
        "1",
        "-i",
        str(source),
        "-vf",
        ",".join(filters),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "30",
        "-threads",
        "1",
        "-bf",
        "0" if fixture.vfr else "2",
        "-video_track_timescale",
        "15360",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-movflags",
        "+faststart",
    ]
    if fixture.vfr:
        args.extend(["-fps_mode", "passthrough", "-enc_time_base", "1:15360"])
    args.append(str(target))
    result = tools.run(args, timeout_seconds=900)
    if result.returncode != 0:
        raise RuntimeError(f"Fixture encoding failed: {fixture.case}: {result.stderr!r}")


def build(root: Path) -> None:
    if root.exists():
        raise FileExistsError(root)
    root.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    assets = []
    for fixture in FIXTURES:
        with TemporaryDirectory(dir=root) as scratch:
            staging = Path(scratch)
            source = staging / "source.mp4"
            target = staging / f"{fixture.asset_id}.mp4"
            source_args = [
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-f",
                "lavfi",
                "-i",
                (
                    f"testsrc2=size={fixture.width}x{fixture.height}:"
                    f"rate={fixture.fps}:duration={fixture.seconds}"
                ),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "30",
                "-threads",
                "1",
                "-pix_fmt",
                "yuv420p",
                str(source),
            ]
            encoded = tools.run(source_args, timeout_seconds=900)
            if encoded.returncode != 0:
                raise RuntimeError(f"Base fixture failed: {fixture.case}")
            _encode(source, target, fixture, tools)
            summary, video, _ = index_media(
                staging,
                target,
                fixture.asset_id,
                sha256_file(target),
                tools,
            )
            final = root / target.name
            shutil.copyfile(target, final)
            index = root / "indexes" / f"{fixture.asset_id}.jsonl"
            index.parent.mkdir(exist_ok=True)
            shutil.copyfile(staging / "indexes" / index.name, index)
            assets.append(
                IndexedAsset(
                    asset_id=fixture.asset_id,
                    split="train",
                    source_work_id=f"coframe.phase03123.performance:{fixture.case}",
                    source_dependency_group=f"performance-fixture:{fixture.case}",
                    file=final.name,
                    bytes=final.stat().st_size,
                    index=summary,
                    reference_state="EXACT_BY_CONSTRUCTION",
                    recipe={
                        "version": "coframe.phase03123.performance-fixture/v1",
                        "case": fixture.case,
                        "width": fixture.width,
                        "height": fixture.height,
                        "fps": fixture.fps,
                        "duration_seconds": fixture.seconds,
                        "vfr": fixture.vfr,
                    },
                    expected_cut_indices=(),
                    video_stream=video,
                )
            )
    write_split_catalogs(root, assets)
    print(f"performance fixtures: {len(assets)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    build(args.root)
