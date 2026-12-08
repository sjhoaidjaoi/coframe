"""Verify product media filename handling and internal object naming."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)

    from coframe_backend.config import get_settings
    from coframe_backend.media.manifest import resolve_manifest_path
    from coframe_backend.media.probe import MediaProbe
    from coframe_backend.media.runner import MediaToolRunner
    from coframe_backend.media.storage import MediaStorage, safe_display_name, sha256_file

    fixtures = args.output / "素材 路径"
    fixtures.mkdir()
    source = fixtures / "CAM_01 中文 空格_长片 示例.mp4"
    completed = subprocess.run(  # noqa: S603 - locked local FFmpeg, argument array
        [
            str(ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Could not generate filename compatibility fixture: {completed.stderr}")

    names = [
        source.name,
        "Clip With Spaces.MP4",
        "clip_with_underscores.mp4",
        "Clip-With-UPPER.MP4",
    ]
    files = []
    for name in names:
        path = fixtures / name
        if path != source:
            shutil.copyfile(source, path)
        files.append(path)

    settings = get_settings().model_copy(update={"media_test_root": args.output / "media"})
    runner = MediaToolRunner(settings)
    probe = MediaProbe(runner, settings)
    probes = []
    for path in files:
        result = probe.probe(
            path,
            sha256=sha256_file(path),
            size_bytes=path.stat().st_size,
        )
        probes.append(
            {
                "filename": path.name,
                "probe_status": "PASS",
                "video_codec": result.video_streams[0].codec_name,
                "duration_us": result.file.duration_us,
                "display_name": safe_display_name(path.name),
            }
        )

    accepted_paths = []
    rejected_paths = []
    for relative in [*names, "中文 空格/Clip With Spaces.MP4"]:
        resolved = resolve_manifest_path(fixtures, relative)
        accepted_paths.append({"relative": relative, "resolved": str(resolved)})
    for relative in ["../escape.mp4", str(source.resolve()), f"bad{chr(0)}name.mp4"]:
        try:
            resolve_manifest_path(fixtures, relative)
        except ValueError:
            rejected_paths.append(relative)
        else:
            raise AssertionError(f"Unsafe manifest path was accepted: {relative!r}")

    storage = MediaStorage(settings)
    staged = storage.stage(source)
    stored = storage.commit(staged, "mp4")
    report = {
        "schema_version": "coframe.phase03124-filename-path-diagnostic/v1",
        "status": "PASS",
        "product_manifest_paths": {
            "accepted": accepted_paths,
            "rejected": rejected_paths,
        },
        "actual_product_probe": probes,
        "internal_storage_identity": {
            "source_basename": source.name,
            "object_key": stored.object_key,
            "object_key_contains_source_basename": source.name in stored.object_key,
            "sha256": stored.sha256,
        },
        "offline_coshot_catalog": {
            "status": "LIMITED",
            "constraint": "IndexedAsset.file requires lowercase ASCII letters, digits and hyphens.",
            "does_not_define_product_upload_filename_rules": True,
        },
    }
    (args.output / "filename-path-diagnostic.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(args.output), "files": len(files)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
