from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.coshot.experiment import run_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.coshot_controls import (
    HEIGHT,
    WIDTH,
    Recipe,
    _pixels,
    generate_control,
)
from coframe_evaluation.shot_dataset.jsonio import read_jsonl, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot import Config, CoShot
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

IMAGE = ImageInfo(
    source_width=WIDTH,
    source_height=HEIGHT,
    display_width=WIDTH,
    display_height=HEIGHT,
    width=WIDTH,
    height=HEIGHT,
    sar_num=1,
    sar_den=1,
    rotation_degrees=0,
    source_pixel_format="bgr24",
    source_colour_space="bt709",
    source_colour_range="pc",
    source_colour_transfer="bt709",
    source_colour_primaries="bt709",
    normalization="test-bgr",
)


def _samples(case: str, offset: int = 0) -> Iterator[FrameSample]:
    recipe = Recipe("train", case)
    sampled = recipe.frames()
    first = recipe.expected_pts[0] + offset
    base = TimeBase(1, 15360)
    for index, ticks in enumerate(recipe.expected_pts):
        pts = ticks + offset
        identity = FrameIdentity(
            asset_id=recipe.asset_id,
            source_sha256="a" * 64,
            source_stream_index=0,
            frame_index=index,
            pts=pts,
            time_base_num=1,
            time_base_den=15360,
            first_pts=first,
            source_time_us=ticks_to_us(pts, base),
            relative_time_us=ticks_to_us(pts - first, base),
        )
        yield FrameSample(
            FrameMetadata(identity=identity, image=IMAGE), _pixels(recipe, sampled, index).tobytes()
        )


@pytest.mark.parametrize(
    ("case", "expected"), [("normal-cut", [36]), ("low-contrast", [36]), ("aba", [36, 42])]
)
def test_detector_has_exact_cuts_and_stable_evidence(case: str, expected: list[int]) -> None:
    config = Config(peak_threshold=2.8, state_threshold=3.2)
    first = list(CoShot(config).analyze(_samples(case)))
    second = list(CoShot(config).analyze(_samples(case)))
    assert first == second
    assert [event.start.frame_index for _, event in first if event] == expected
    assert all(
        event.evidence["evidence_id"] == evidence.evidence_id for evidence, event in first if event
    )


@pytest.mark.parametrize(("case", "offset"), [("vfr", -7557), ("offset-pts", 0)])
def test_preserves_original_rational_identity(case: str, offset: int) -> None:
    config = Config(peak_threshold=2.8, state_threshold=3.2)
    source = list(_samples(case, offset))
    detections = [event for _, event in CoShot(config).analyze(iter(source)) if event]
    assert detections[0].start == source[36].metadata.identity
    if case == "vfr":
        assert source[2].metadata.identity.pts - source[1].metadata.identity.pts != (
            source[50].metadata.identity.pts - source[49].metadata.identity.pts
        )


def test_invalid_order_mixed_source_and_eof_uncertainty() -> None:
    source = list(_samples("normal-cut"))
    detector = CoShot(Config())
    with pytest.raises(ValueError, match="contiguous"):
        list(detector.analyze([source[0], source[1], source[1]]))
    with pytest.raises(ValueError, match="contiguous"):
        list(detector.analyze(source[1:]))
    changed = source[1].metadata.identity.model_copy(update={"source_sha256": "b" * 64})
    wrong = FrameSample(FrameMetadata(identity=changed, image=IMAGE), source[1].pixels)
    with pytest.raises(ValueError, match="unchanged source"):
        list(detector.analyze([source[0], wrong]))
    assert list(detector.analyze([])) == []
    assert list(detector.analyze(source[:1])) == []
    proposals = list(detector.analyze(source[:37]))
    assert proposals[-1][0].decision == "INSUFFICIENT_CONTEXT"
    assert proposals[-1][1] is None


def test_flash_abstention_and_bounded_cache() -> None:
    detector = CoShot(Config(cache_frames=32, peak_threshold=2.8, state_threshold=3.2))
    proposals = list(detector.analyze(_samples("flash")))
    assert detector.frames_seen == 90
    assert detector.peak_cached_frames == 32
    assert proposals
    assert all(event is None for _, event in proposals)


def test_truncated_mp4_fails_midstream_and_publishes_only_audit(tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").exists():
        pytest.skip("locked Windows FFmpeg is unavailable")
    tools = MediaToolchain.load(ROOT)
    control = tmp_path / "control"
    asset = generate_control(control, Recipe("train", "short-shot"), tools)
    case = tmp_path / "truncated"
    case.mkdir()
    broken = case / asset.file
    payload = (control / asset.file).read_bytes()
    broken.write_bytes(payload[: len(payload) * 4 // 5])
    sha = sha256_file(broken)
    relative = f"indexes/{asset.asset_id}.jsonl"
    write_jsonl(
        case / relative, ({**row, "source_sha256": sha} for row in read_jsonl(control / relative))
    )
    truncated = asset.model_copy(
        update={
            "bytes": broken.stat().st_size,
            "index": asset.index.model_copy(
                update={"source_sha256": sha, "index_sha256": sha256_file(case / relative)}
            ),
        }
    )
    out = tmp_path / "out"
    audit = run_asset(truncated, case, out, Config(), tools)
    assert 0 < audit["frames_processed"] < asset.index.frame_count
    assert audit["status"] == "DECODE_FAILED"
    assert audit["published_hard_cuts"] == audit["published_candidates"] == 0
    assert [path.name for path in (out / asset.asset_id).iterdir()] == ["audit.json"]
