"""R1 coverage and label-isolation regressions."""

from __future__ import annotations

import os
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from coframe_evaluation.shot_baselines.b1_evaluation import Window
from coframe_evaluation.shot_baselines.b1_matching import Cut
from coframe_evaluation.shot_baselines.b4_evaluation import score_covered_predictions
from coframe_evaluation.shot_baselines.supplemental_scoring import AssetCoverage
from test_b4_evidence_fusion import _event, _identity

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = ROOT / ".tools/phase-03-1-1-5-acceptance/review-materials/runs/synthetic"
ASSET = "b4-test"


def _window(first: int, end: int, kind: str = "test") -> Window:
    return Window(kind, Fraction(first, 25), Fraction(end, 25))


def _score(coverage: AssetCoverage, *indexes: int):
    return score_covered_predictions(
        {ASSET: [_event("b1", index) for index in indexes]},
        {ASSET: coverage},
        {ASSET: [_identity(index) for index in range(100)]},
    )


def test_partial_coverage_preserves_known_recall_and_separates_complete_scores():
    coverage = AssetCoverage(
        cuts=[Cut("point-only", Fraction(8, 25)), Cut("complete", Fraction(14, 25))],
        complete=[_window(12, 20)],
        negative=[_window(25, 35), _window(30, 40)],
        unannotated=[_window(0, 12), _window(20, 25), _window(40, 100)],
        uncertain=[],
        source_group="test",
    )
    result = _score(coverage, 8, 9, 14, 19, 33, 85)
    row = result["assets"][0]["tolerances"]["100"]
    assert row["known_positive_recall"]["tp"] == 2
    assert row["fully_annotated_intervals"]["tp"] == 1
    assert row["fully_annotated_intervals"]["fp"] == 1
    assert row["fully_annotated_intervals"]["f1"] == 2 / 3
    assert row["ignored_predictions"] == {
        "b1-9-a": "UNANNOTATED_INTERVAL",
        "b1-85-a": "UNANNOTATED_INTERVAL",
    }
    negative = result["verified_negative_windows"]["all"]
    assert negative["false_positives"] == 1
    assert negative["coverage_seconds_exact"] == "3/5"
    assert negative["false_positives_per_minute"] == 100


def test_point_match_can_cross_boundary_but_cannot_enter_formal_interval_metrics():
    result = _score(
        AssetCoverage(
            [Cut("edge", Fraction(12, 25))],
            [_window(12, 25)],
            [],
            [_window(0, 12), _window(25, 100)],
            [],
            "test",
        ),
        10,
    )
    for tolerance, expected in (("50", 0), ("100", 1), ("250", 1)):
        row = result["tolerances"][tolerance]
        assert row["known_positive_recall"]["tp"] == expected
        assert row["fully_annotated_intervals"]["tp"] == 0
        assert row["fully_annotated_intervals"]["fn"] == 1


def test_zero_positive_asset_retains_negative_and_uncertain_dispositions():
    result = _score(
        AssetCoverage(
            [], [_window(0, 25)], [_window(0, 25)], [_window(26, 100)], [_window(25, 26)], "test"
        ),
        19,
        25,
        26,
    )
    row = result["tolerances"]["100"]
    assert result["assets"][0]["participated_in_scoring"]
    assert row["known_positive_recall"]["recall"] is None
    assert row["fully_annotated_intervals"]["fp"] == 1
    assert row["fully_annotated_intervals"]["f1"] is None
    assert row["prediction_disposition_counts"]["UNCERTAIN_INTERVAL"] == 1
    assert row["prediction_disposition_counts"]["UNANNOTATED_INTERVAL"] == 1


def test_unannotated_only_asset_retains_candidates_without_formal_metrics():
    result = _score(AssetCoverage([], [], [], [_window(0, 100)], [], "test"), 9)
    assert not result["assets"][0]["participated_in_scoring"]
    row = result["tolerances"]["100"]
    assert row["prediction_disposition_counts"]["UNANNOTATED_INTERVAL"] == 1
    assert row["fully_annotated_intervals"]["precision_recall_f1_status"] == (
        "NOT_APPLICABLE_NO_FULLY_ANNOTATED_INTERVAL"
    )
    assert row["fully_annotated_intervals"]["fp"] is None


def _run_process(args: list[str], timeout: int = 120):
    environment = dict(os.environ)
    paths = [
        ROOT / ".tools/shot-baseline-venv/Lib/site-packages",
        ROOT / "contracts/src",
        ROOT / "algorithms/src",
        ROOT / "evaluation/src",
        ROOT / "scripts",
    ]
    environment["PYTHONPATH"] = os.pathsep.join(map(str, paths))
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_detection_and_b4_performance_process_with_all_labels_denied(tmp_path):
    program = """
import os
import sys
from pathlib import Path

attempts = []
def deny(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.fsdecode(args[0]).lower().replace("-", "_")
        if any(word in path for word in ("blind", "ground_truth", "development_labels",
                                        "development_reference", "scoring_coverage")):
            attempts.append(path)
            raise PermissionError("Test process cannot access references or blind inputs")

sys.addaudithook(deny)
from coframe_evaluation.shot_baselines import run_supplemental as run
from coframe_evaluation.shot_baselines.b4_predictions import (
    BASELINES, detections_by_asset, fuse_predictions, read_detections,
)
from coframe_evaluation.shot_baselines.inputs import InputError
from coframe_evaluation.shot_baselines.supplemental import SupplementalDataset
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from shot_baselines.b4_evidence_fusion import B4Parameters
import measure_b4_fusion as performance

repo = Path.cwd()
output = Path(sys.argv[1])
historical = Path(sys.argv[2])
data = SupplementalDataset(repo)
try:
    data.select("blind_test")
except InputError as exc:
    assert exc.code == "SUPPLEMENTAL_PARTITION_INVALID"
else:
    raise AssertionError("Blind partition accepted")
partition = "synthetic_validation"
tools = MediaToolchain.load(repo)
run.cv2.setNumThreads(1)
run.cv2.ocl.setUseOpenCL(False)
ids = data.select(partition)
assert len(ids) == 8
results = {}
for method in BASELINES:
    summary, rows = run._run_detector(data, tools, partition, method, output)
    assert summary["selected_assets"] == ids
    assert len(rows) == 8 and all(row["status"] == "DECODE_SUCCESS" for row in rows)
    assert "ground_truth_sha256" not in summary
    raw = output / f"{method}-detections.jsonl"
    assert sha256_file(raw) == sha256_file(historical / raw.name), method
    results[method] = detections_by_asset(read_detections(raw), ids)
outputs = fuse_predictions(results, ids, B4Parameters(3, 0, "fixed_priority", 0))
for asset_id, events in outputs.items():
    expected = set.intersection(*[
        {event.start.frame_index for event in results[method][asset_id]} for method in BASELINES
    ])
    assert {event.start.frame_index for event in events} == expected
assert sum(map(len, outputs.values())) == 8
performance.RUNS = {partition: output}
performance.EVIDENCE = output
assert performance.main() == 0
assert not attempts, attempts
assert not any(name.endswith(".supplemental_scoring") for name in sys.modules)
print("B1-B3: 8 assets each, byte-identical raw predictions")
print("B4: exact frame intersection, 8 candidates, performance run completed")
print("Ground Truth open attempts: 0. Blind partition denied before any open.")
"""
    result = _run_process(["-c", program, str(tmp_path), str(HISTORICAL)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Ground Truth open attempts: 0" in result.stdout
    print(result.stdout)


def test_scoring_process_fails_explicitly_when_reference_is_missing(tmp_path):
    result = _run_process(
        [
            str(ROOT / "scripts/score_phase03115_validation.py"),
            "--reference",
            str(tmp_path / "missing-ground-truth.jsonl"),
            "--output",
            str(tmp_path / "scores"),
        ]
    )
    assert result.returncode == 1
    assert "GROUND_TRUTH_MISSING: missing-ground-truth.jsonl" in result.stderr
    assert not (tmp_path / "scores").exists()
    print(result.stderr.strip())


def test_scoring_process_rejects_blind_reference_path(tmp_path):
    result = _run_process(
        [
            str(ROOT / "scripts/score_phase03115_validation.py"),
            "--reference",
            str(tmp_path / "blind_test" / "labels.jsonl"),
            "--output",
            str(tmp_path / "scores"),
        ]
    )
    assert result.returncode == 1
    assert "BLIND_REFERENCE_ACCESS_FORBIDDEN" in result.stderr
    assert not (tmp_path / "scores").exists()
    print(result.stderr.strip())
