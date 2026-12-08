from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot_competition.controls import ANCHOR, FLASHES, Recipe, generate
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.flash import FlashDetector
from coshot_explain.signals import observe


@pytest.mark.parametrize("case", FLASHES)
def test_flash_on_encoded_train_control(case: str, tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    tools = MediaToolchain.load(ROOT)
    row = generate(tmp_path, Recipe("train", case), tools)
    with closing(
        decode_asset(row.open(tmp_path, "train"), tools, DecodeSettings(128), DecodeTiming())
    ) as stream:
        observations = [observe(sample) for sample in stream]
    label, end = FLASHES[case]
    result = FlashDetector().evaluate(observations[ANCHOR - 4 : ANCHOR], observations[ANCHOR:])
    if label == "HARD_CUT":
        assert result is None
    else:
        assert end is not None
        assert result is not None and result.kind == label
        assert result.start_frame == observations[ANCHOR].frame
        assert result.end_frame == observations[end].frame
        assert result.supports["before"][-1].pts == observations[ANCHOR - 1].frame.pts
        assert result.supports["after"][0] == result.end_frame
