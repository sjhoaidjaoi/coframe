from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot_competition.controls import ANCHOR, OCCLUSIONS, Recipe, generate
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.occlusion import OcclusionDetector
from coshot_explain.signals import observe


@pytest.mark.parametrize("case", OCCLUSIONS)
def test_occlusion_masks_and_returns(case: str, tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    tools = MediaToolchain.load(ROOT)
    row = generate(tmp_path, Recipe("train", case), tools)
    observations = [
        observe(sample)
        for sample in decode_asset(
            row.open(tmp_path, "train"), tools, DecodeSettings(128), DecodeTiming()
        )
    ]
    answer = OcclusionDetector().evaluate(observations[ANCHOR - 4 : ANCHOR], observations[ANCHOR:])
    if case in ("tiny-foreground", "occlusion-cut"):
        assert answer is None
    elif case == "blocked-no-return":
        assert answer is not None and answer.kind == "UNCERTAIN" and answer.end_frame is None
    else:
        assert answer is not None and answer.kind == "OCCLUSION"
        assert answer.start_frame == observations[30].frame
        assert answer.end_frame == observations[42].frame
        assert float(answer.evidence["minimum_visible_fraction"]) > 0.22
