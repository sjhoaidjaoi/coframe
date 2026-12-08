from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot_competition.controls import TRANSITIONS, Recipe, generate
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.signals import observe
from coshot_explain.transition import TransitionBoundary, TransitionDetector


@pytest.mark.parametrize("case", TRANSITIONS)
def test_transition_real_exclusive_end(case: str, tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    tools = MediaToolchain.load(ROOT)
    recipe = Recipe("train", case)
    row = generate(tmp_path, recipe, tools)
    frames = [
        observe(sample)
        for sample in decode_asset(
            row.open(tmp_path, "train"), tools, DecodeSettings(128), DecodeTiming()
        )
    ]
    answer = TransitionDetector().evaluate(
        frames[recipe.anchor - 4 : recipe.anchor], frames[recipe.anchor :], eof=True
    )
    label, end = TRANSITIONS[case]
    assert answer is not None and answer.kind == label
    boundary = TransitionBoundary.from_explanation(answer)
    assert boundary.start_pts == frames[recipe.anchor].frame.pts
    assert boundary.confidence is None
    if end is None:
        assert boundary.end_frame is None and boundary.end_pts is None
        assert boundary.uncertainty_reason == "EOF_INTERRUPTED"
        assert boundary.eof_interrupted is True
    else:
        assert boundary.end_frame == frames[end].frame and boundary.end_pts == frames[end].frame.pts
        assert boundary.eof_interrupted is False
