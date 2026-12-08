from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot_competition.controls import ANCHOR, MOTIONS, Recipe, generate
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.motion import MotionEstimator
from coshot_explain.signals import observe


@pytest.mark.parametrize("case", MOTIONS)
def test_compensation_common_area_and_cut_preservation(case: str, tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    tools = MediaToolchain.load(ROOT)
    row = generate(tmp_path, Recipe("train", case), tools)
    frames = [
        observe(sample)
        for sample in decode_asset(
            row.open(tmp_path, "train"), tools, DecodeSettings(128), DecodeTiming()
        )
    ]
    before, after = frames[ANCHOR - 1 : ANCHOR + 1]
    no_motion = MotionEstimator("none").evaluate(before, after)
    affine = MotionEstimator("affine").evaluate(before, after)
    both = MotionEstimator("homography").evaluate(before, after)
    assert not MotionEstimator.select(no_motion)
    if case == "motion-cut":
        assert MotionEstimator.select(both) is None
        assert MotionEstimator.select(affine) is None
    else:
        best = MotionEstimator.select(both)
        assert best is not None
        assert best.overlap >= 0.68 and best.quadrants >= 3
        assert best.compensated_residual < best.raw_residual
        if case == "projective":
            assert best.model == "homography"
        else:
            assert MotionEstimator.select(affine) is not None
