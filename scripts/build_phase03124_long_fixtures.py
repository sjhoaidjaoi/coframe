"""Build 720p30 CFR long-duration fixtures required by Phase 03.1.2.4."""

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
class LongFixture:
    minutes: int

    @property
    def asset_id(self) -> str:
        return f"perf03124-{self.minutes}min-720p30"


FIXTURES = (LongFixture(10), LongFixture(30))


def _build_one(root: Path, fixture: LongFixture, tools: MediaToolchain) -> IndexedAsset:
    target = root / f"{fixture.asset_id}.mp4"
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=root) as scratch:
        stage = Path(scratch)
        encoded = stage / target.name
        result = tools.run(
            [
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-f",
                "lavfi",
                "-i",
                (f"testsrc2=size=1280x720:rate=30:duration={fixture.minutes * 60}"),
                "-vf",
                ("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "35",
                "-threads",
                "1",
                "-bf",
                "0",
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
                str(encoded),
            ],
            timeout_seconds=1_800,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Long fixture encode failed: {result.stderr!r}")
        digest = sha256_file(encoded)
        summary, video, _ = index_media(stage, encoded, fixture.asset_id, digest, tools)
        expected_frames = fixture.minutes * 60 * 30
        if summary.frame_count != expected_frames:
            raise ValueError(
                f"{fixture.asset_id}: expected {expected_frames}, got {summary.frame_count}"
            )
        shutil.copyfile(encoded, target)
        (root / "indexes").mkdir(exist_ok=True)
        shutil.copyfile(
            stage / "indexes" / f"{fixture.asset_id}.jsonl",
            root / "indexes" / f"{fixture.asset_id}.jsonl",
        )
    return IndexedAsset(
        asset_id=fixture.asset_id,
        split="train",
        source_work_id=f"coframe.phase03124.performance:720p30:{fixture.minutes}min",
        source_dependency_group=f"performance-fixture:{fixture.minutes}min",
        file=target.name,
        bytes=target.stat().st_size,
        index=summary,
        reference_state="EXACT_BY_CONSTRUCTION",
        recipe={
            "version": "coframe.phase03124.long-fixture/v1",
            "width": 1280,
            "height": 720,
            "fps": 30,
            "minutes": fixture.minutes,
            "expected_frames": expected_frames,
            "vf": "testsrc2",
        },
        expected_cut_indices=(),
        video_stream=video,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.root.exists():
        raise FileExistsError(args.root)
    args.root.mkdir(parents=True)
    (args.root / "indexes").mkdir()
    tools = MediaToolchain.load(ROOT)
    rows = [_build_one(args.root, fixture, tools) for fixture in FIXTURES]
    write_split_catalogs(args.root, rows)
    print(
        {
            row.asset_id: {
                "frames": row.index.frame_count,
                "bytes": row.bytes,
            }
            for row in rows
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
