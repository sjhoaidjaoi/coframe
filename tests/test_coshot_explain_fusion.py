from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("numpy")

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.controls import Recipe, generate
from coframe_evaluation.coshot_competition.experiment import base_config, run_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.coshot_controls import Recipe as LegacyRecipe
from coframe_evaluation.shot_dataset.coshot_controls import generate_control
from coframe_evaluation.shot_dataset.jsonio import read_jsonl, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain.fusion import FusionConfig


@pytest.fixture(scope="module")
def tools() -> MediaToolchain:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    return MediaToolchain.load(ROOT)


@pytest.mark.parametrize(
    "case,kind", [("flicker", "FLASH"), ("fade-out", "FADE_OUT"), ("motion-cut", "HARD_CUT")]
)
def test_competition_suppresses_only_repeated_evidence(
    case: str, kind: str, tools: MediaToolchain, tmp_path: Path
) -> None:
    row = generate(tmp_path, Recipe("train", case), tools)
    output = tmp_path / "results"
    audit = run_asset(row, tmp_path, output, tools, base_config(), FusionConfig(), "competition")
    assert audit["status"] == "PASS"
    events = read_jsonl(output / row.asset_id / "decisions.jsonl")
    assert [e["selected"]["kind"] for e in events if e["category"] != "UNCERTAIN"] == [kind]
    if case != "motion-cut":
        assert any(e["continuation_of"] for e in events if e["core_evidence"] is not None)


def test_truncated_media_does_not_publish_provisional_decisions(
    tools: MediaToolchain, tmp_path: Path
) -> None:
    original = tmp_path / "original"
    row = generate_control(original, LegacyRecipe("train", "short-shot"), tools)
    corrupted = tmp_path / "corrupt"
    corrupted.mkdir()
    blob = (original / row.file).read_bytes()
    media = corrupted / row.file
    media.write_bytes(blob[: len(blob) * 4 // 5])
    sha = sha256_file(media)
    relative = f"indexes/{row.asset_id}.jsonl"
    write_jsonl(
        corrupted / relative,
        ({**line, "source_sha256": sha} for line in read_jsonl(original / relative)),
    )
    changed = row.model_copy(
        update={
            "bytes": media.stat().st_size,
            "index": row.index.model_copy(
                update={"source_sha256": sha, "index_sha256": sha256_file(corrupted / relative)},
            ),
        }
    )
    out = tmp_path / "out"
    audit = run_asset(changed, corrupted, out, tools, base_config(), FusionConfig(), "legacy")
    assert audit["status"] == "DECODE_FAILED" and 0 < audit["processed"] < row.index.frame_count
    assert sorted(p.name for p in (out / row.asset_id).iterdir()) == ["audit.json"]


def test_compensation_preserves_persistent_new_state(tools: MediaToolchain, tmp_path: Path) -> None:
    root = ROOT / ".tools/phase-03-1-2-1/controls"
    if not (root / "train.json").is_file():
        pytest.skip("prior frozen training controls unavailable")
    row = next(row for row in load_split(root, "train") if row.asset_id.endswith("similar-cut"))
    audit = run_asset(row, root, tmp_path, tools, base_config(), FusionConfig(), "legacy")
    if audit["status"] == "DECODE_FAILED" and audit["failure"] == "PermissionError":
        pytest.skip("Prior control media is access-restricted in this environment")
    assert audit["scores"]["metrics"]["tp"] == 1
    events = read_jsonl(tmp_path / row.asset_id / "decisions.jsonl")
    cut = next(event for event in events if event["category"] == "HARD_CUT")
    assert cut["anchor"]["frame_index"] == 36
    assert cut["reason"] == "PERSISTENT_LOCAL_STATE_AFTER_COMPENSATION"
    assert cut["selected"]["evidence"]["persistent_tile_count"] >= 2
