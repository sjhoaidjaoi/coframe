from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot_competition.experiment import base_config, run_asset
from coframe_evaluation.coshot_phase03123.controls import HardRecipe, generate
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.fusion import FusionConfig


@pytest.fixture(scope="module")
def tools() -> MediaToolchain:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    return MediaToolchain.load(ROOT)


def _selected(case: str, tools: MediaToolchain, tmp_path: Path) -> list[dict[str, object]]:
    asset = generate(tmp_path / "data", HardRecipe(case), tools)
    output = tmp_path / "out"
    audit = run_asset(
        asset,
        tmp_path / "data",
        output,
        tools,
        base_config(),
        FusionConfig(),
        "competition",
    )
    assert audit["status"] == "PASS"
    return [
        row
        for row in read_jsonl(output / asset.asset_id / "decisions.jsonl")
        if row["continuation_of"] is None
    ]


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("fade-short", [("GRADUAL_TRANSITION", 40, 45)]),
        ("fade-motion", [("GRADUAL_TRANSITION", 40, 48)]),
        (
            "fade-to-cut",
            [("GRADUAL_TRANSITION", 40, 47), ("HARD_CUT", 50, None)],
        ),
        (
            "cut-to-fade",
            [("HARD_CUT", 40, None), ("GRADUAL_TRANSITION", 55, 62)],
        ),
        (
            "black-transition",
            [("GRADUAL_TRANSITION", 40, 46), ("GRADUAL_TRANSITION", 53, 59)],
        ),
    ],
)
def test_transition_composition_has_exact_endpoints(
    case: str,
    expected: list[tuple[str, int, int | None]],
    tools: MediaToolchain,
    tmp_path: Path,
) -> None:
    events = _selected(case, tools, tmp_path)
    observed = [
        (
            str(row["category"]),
            int(row["anchor"]["frame_index"]),
            (
                int(row["selected"]["end_frame"]["frame_index"])
                if row["selected"]["end_frame"]
                else None
            ),
        )
        for row in events
    ]
    assert observed == expected
    for row, (category, start, end) in zip(events, expected, strict=True):
        transition = row["transition"]
        if category == "HARD_CUT":
            assert transition is None
            continue
        assert transition is not None
        assert int(transition["start_frame"]["frame_index"]) == start
        assert (
            int(transition["end_frame"]["frame_index"]) if transition["end_frame"] else None
        ) == end


def test_occlusion_and_registration_do_not_hide_real_cut(
    tools: MediaToolchain, tmp_path: Path
) -> None:
    occluded = _selected("occlusion-cut", tools, tmp_path / "occluded")
    assert max(row["anchor"]["frame_index"] for row in occluded) == 52
    assert any(row["category"] == "HARD_CUT" for row in occluded)
    registered = _selected("registered-cut", tools, tmp_path / "registered")
    assert [row["category"] for row in registered] == ["HARD_CUT"]


def test_motion_flash_competition_preserves_non_edit_pulse(
    tools: MediaToolchain, tmp_path: Path
) -> None:
    events = _selected("pan-flash", tools, tmp_path)
    flashes = [row for row in events if row["selected"]["kind"] == "FLASH"]
    assert len(flashes) == 1
    assert flashes[0]["anchor"]["frame_index"] == 40
    assert flashes[0]["selected"]["end_frame"]["frame_index"] == 42
    assert all(row["category"] != "HARD_CUT" for row in events)


def test_incomplete_tail_has_eof_uncertainty_without_fake_endpoint(
    tools: MediaToolchain, tmp_path: Path
) -> None:
    events = _selected("tail-incomplete", tools, tmp_path)
    assert len(events) == 1
    event = events[0]
    assert event["category"] == "UNCERTAIN"
    assert event["reason"] == "EOF_INTERRUPTED"
    transition = event["transition"]
    assert transition["end_frame"] is None and transition["end_pts"] is None
    assert transition["eof_interrupted"] is True


@pytest.mark.parametrize(
    "case",
    ["texture-loss", "handheld", "multi-object", "near-duplicate", "small-fov"],
)
def test_hard_negatives_are_not_published_as_cuts(
    case: str, tools: MediaToolchain, tmp_path: Path
) -> None:
    events = _selected(case, tools, tmp_path)
    assert all(row["category"] != "HARD_CUT" for row in events)
    if case in {"handheld", "multi-object", "near-duplicate", "small-fov"}:
        assert events == []
