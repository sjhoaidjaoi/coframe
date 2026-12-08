"""Train-only configuration freeze and exact PTS ablation runner."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from collections import Counter
from collections.abc import Generator
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

import cv2
import numpy as np

from coframe_evaluation.coshot.experiment import (
    _decode_provisional_colour,
    _source_digest,
    _working_set_peak,
    load_split,
)
from coframe_evaluation.shot_baselines.b1_matching import Cut, match_cuts
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import InputError
from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Split,
    check_isolation,
)
from coframe_evaluation.shot_dataset.jsonio import cache_file_lock, read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot import Config
from coshot_explain.fusion import Decision, EvidenceFusion, FusionConfig
from shot_baselines.contracts import FrameIdentity, FrameSample

PREDECESSOR = ROOT / "evaluation/configs/coshot/frozen.json"
GRID = ROOT / "evaluation/configs/coshot/competition-grid.json"
SETTINGS = DecodeSettings(128, 180, 1)
TOLERANCE = Fraction(55, 1000)
Mode = Literal["competition", "legacy", "public"]


def digest_sources() -> str:
    files = sorted((ROOT / "algorithms/src/coshot_explain").glob("*.py"))
    return hashlib.sha256(
        "\n".join(f"{path.name}:{sha256_file(path)}" for path in files).encode()
    ).hexdigest()


def base_config() -> Config:
    freeze = read_json(PREDECESSOR)
    if freeze["algorithm_source_sha256"] != _source_digest():
        raise ValueError("v0.1 source no longer matches its frozen configuration")
    config = Config.model_validate(freeze["config"])
    if config.sha256 != freeze["config_sha256"]:
        raise ValueError("v0.1 configuration does not match its freeze")
    return config


def rates(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


def score(
    row: IndexedAsset, frames: list[FrameIdentity], decisions: list[Decision], mode: Mode
) -> dict[str, Any]:
    entries = (
        (row.recipe or {}).get("refs", [])
        if mode == "competition"
        else [
            {"kind": "HARD_CUT", "start_frame": i, "end_frame": None}
            for i in row.expected_cut_indices
        ]
    )
    refs = {str(j): value for j, value in enumerate(entries)}
    guesses = {str(j): d for j, d in enumerate(decisions) if d.continuation_of is None}
    labels = {value["kind"] for value in refs.values()} | {"HARD_CUT"}
    if mode == "competition":
        labels |= {d.selected.kind for d in guesses.values()}
    matches = []
    counts = {}
    active_labels = labels - {"UNCERTAIN"}
    for kind in sorted(labels):
        accepted = [
            Cut(key, d.anchor.source_time) for key, d in guesses.items() if d.selected.kind == kind
        ]
        expected = [
            Cut(key, frames[val["start_frame"]].source_time)
            for key, val in refs.items()
            if val["kind"] == kind
        ]
        pairs = match_cuts(accepted, expected, TOLERANCE)
        counts[kind] = rates(len(pairs), len(accepted) - len(pairs), len(expected) - len(pairs))
        for p, r in pairs:
            packet, ref = guesses[p.key].selected, refs[r.key]
            expected_end = frames[ref["end_frame"]] if ref["end_frame"] is not None else None
            end_error = (
                float((packet.end_frame.source_time - expected_end.source_time) * 1000)
                if packet.end_frame and expected_end
                else None
            )
            matches.append(
                {
                    "kind": kind,
                    "start_ms_error": float((p.time - r.time) * 1000),
                    "end_ms_error": end_error,
                    "end_available": packet.end_frame is not None,
                    "predicted_frame": packet.start_frame.frame_index,
                    "reference_frame": ref["start_frame"],
                }
            )
    positives = [
        Cut(key, guess.anchor.source_time)
        for key, guess in guesses.items()
        if guess.selected.kind in active_labels
    ]
    truth = [
        Cut(key, frames[ref["start_frame"]].source_time)
        for key, ref in refs.items()
        if ref["kind"] in active_labels
    ]
    nearest = match_cuts(positives, truth, TOLERANCE)
    confusion = Counter(
        f"{refs[r.key]['kind']}->{guesses[p.key].selected.kind}"
        for p, r in nearest
        if refs[r.key]["kind"] != guesses[p.key].selected.kind
    )
    candidate_ref = truth
    candidate = match_cuts(
        [Cut(key, d.anchor.source_time) for key, d in guesses.items()], candidate_ref, TOLERANCE
    )
    duration = frames[-1].relative_time + Fraction(
        (frames[-1].duration_pts or 0) * frames[-1].time_base_num, frames[-1].time_base_den
    )
    micro = {
        k: sum(int(counts[label][k] or 0) for label in active_labels) for k in ("tp", "fp", "fn")
    }
    denominator = float(duration)
    return {
        "metrics": rates(**micro),
        "by_type": counts,
        "endpoint_matches": matches,
        "confusions": dict(confusion),
        "candidate_metrics": rates(
            len(candidate), len(guesses) - len(candidate), len(candidate_ref) - len(candidate)
        ),
        "duration_seconds": denominator,
        "false_alarms_per_min": micro["fp"] * 60 / denominator if denominator else None,
    }


def run_asset(
    row: IndexedAsset,
    root: Path,
    output: Path,
    tools: MediaToolchain,
    base: Config,
    config: FusionConfig,
    mode: Mode,
) -> dict[str, Any]:
    exact = row.reference_state == "EXACT_BY_CONSTRUCTION"
    if exact == (mode == "public") or (mode == "competition" and "refs" not in (row.recipe or {})):
        raise ValueError("Selected scoring mode does not match reference provenance")
    if exact and row.index.frame_count > 4096:
        raise ValueError("Control exceeds the bounded offline scoring budget")
    output.mkdir(parents=True, exist_ok=True)
    target = output / row.asset_id
    with (
        cache_file_lock(output / f".{row.asset_id}.lock"),
        TemporaryDirectory(dir=output) as scratch,
    ):
        if target.exists():
            raise FileExistsError(target.name)
        temp = Path(scratch) / "data"
        temp.mkdir()
        timing = DecodeTiming()
        processor = EvidenceFusion(base, config)
        answers = []
        counts: Counter[str] = Counter()
        start_cpu, start_wall = time.process_time(), time.perf_counter()
        error = None
        decoded: Generator[FrameSample, None, None]
        try:
            asset = row.open(root, row.split)
            decoded = (
                _decode_provisional_colour(asset, tools, SETTINGS, timing)
                if mode == "public"
                else decode_asset(asset, tools, SETTINGS, timing)
            )
            with (
                closing(decoded),
                (temp / "decisions.jsonl").open("x", encoding="utf-8", newline="\n") as stream,
            ):

                def emit(result: Decision) -> None:
                    counts[result.category] += 1
                    stream.write(result.model_dump_json() + "\n")
                    if mode != "public":
                        answers.append(result)

                processor.scan(decoded, emit)
            if processor.frames_processed != row.index.frame_count:
                raise InputError("INDEX_COUNT_MISMATCH", "DECODE_FAILED")
        except (InputError, OSError, ValueError) as exc:
            error = exc.code if isinstance(exc, InputError) else type(exc).__name__
        cpu, wall = time.process_time() - start_cpu, time.perf_counter() - start_wall
        metrics = None
        if error is None and mode != "public":
            frames = list(asset.index.records())
            metrics = score(row, frames, answers, mode)
        audit = {
            "schema_version": "coframe.coshot-competition-audit/v1",
            "asset_id": row.asset_id,
            "split": row.split,
            "reference_state": row.reference_state,
            "mode": mode,
            "status": "DECODE_FAILED" if error else "PASS",
            "failure": error,
            "source_sha256": row.index.source_sha256,
            "index_sha256": row.index.index_sha256,
            "processed": processor.frames_processed,
            "cache_peak_frames": processor.peak_cache,
            "motion_attempts": processor.motion_attempts,
            "counts": dict(counts) if not error else {},
            "uncertain_fraction": counts["UNCERTAIN"] / counts.total()
            if counts and not error
            else None,
            "python_cpu_seconds": cpu,
            "wall_seconds": wall,
            "python_lifetime_peak_rss_bytes": _working_set_peak(),
            "scores": metrics,
        }
        if error:
            temp = Path(scratch) / "failed"
            temp.mkdir()
        write_json(temp / "audit.json", audit)
        temp.rename(target)
        return audit


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r["scores"] for r in rows if r["scores"] is not None]
    stats: dict[str, Any] = {}
    for group in ("metrics", "candidate_metrics"):
        stats[group] = (
            rates(*(sum(s[group][key] for s in scored) for key in ("tp", "fp", "fn")))
            if scored
            else None
        )
    durations = sum(s["duration_seconds"] for s in scored)
    if durations:
        stats["false_alarms_per_min"] = stats["metrics"]["fp"] * 60 / durations
    return {**stats, "scored_assets": len(scored), "rows": rows}


def train(dataset: Path, output: Path, freeze: Path, tools: MediaToolchain) -> None:
    base = base_config()
    rows = load_split(dataset, "train")
    if (
        sum(row.recipe is not None and "refs" in row.recipe for row in rows) != len(rows)
        or not rows
    ):
        raise ValueError("Training selection requires exact competition controls only")
    results = []
    for i, trial in enumerate(read_json(GRID)["grid"]):
        config = FusionConfig.model_validate(trial)
        report = summary(
            [
                run_asset(r, dataset, output / f"trial-{i}", tools, base, config, "competition")
                for r in rows
            ]
        )
        if report["scored_assets"] != len(rows):
            raise ValueError("Control could not be scored")
        results.append({"trial": i, "config": config.model_dump(mode="json"), **report})

    def utility(trial: dict[str, Any]) -> tuple[float, float, int]:
        hard_fp = sum(r["scores"]["by_type"]["HARD_CUT"]["fp"] for r in trial["rows"])
        hard_tp = sum(r["scores"]["by_type"]["HARD_CUT"]["tp"] for r in trial["rows"])
        return float(trial["metrics"]["f1"]), hard_tp / max(1, hard_tp + hard_fp), -trial["trial"]

    best = max(results, key=utility)
    write_json(output / "search.json", {"trials": results}, overwrite=False)
    write_json(
        freeze,
        {
            "schema_version": "coframe.coshot-competition-freeze/v1",
            "trial": best["trial"],
            "source_sha256": digest_sources(),
            "base_sha256": sha256_file(PREDECESSOR),
            "config": best["config"],
            "config_sha256": FusionConfig.model_validate(best["config"]).sha256,
            "train_manifest_sha256": sha256_file(dataset / "train.json"),
            "search_sha256": sha256_file(output / "search.json"),
            "grid_sha256": sha256_file(GRID),
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "ffprobe_sha256": tools.ffprobe_sha256,
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "python": platform.python_version(),
        },
        overwrite=False,
    )
    print(json.dumps({"selected_trial": best["trial"], "metrics": best["metrics"]}))


def evaluate(
    dataset: Path,
    split: Split,
    output: Path,
    freeze: Path,
    tools: MediaToolchain,
    mode: Mode,
    ablate: bool,
    training: Path | None = None,
) -> None:
    frozen = read_json(freeze)
    config = FusionConfig.model_validate(frozen["config"])
    if (
        config.sha256 != frozen["config_sha256"]
        or digest_sources() != frozen["source_sha256"]
        or sha256_file(PREDECESSOR) != frozen["base_sha256"]
        or tools.ffmpeg_sha256 != frozen["ffmpeg_sha256"]
        or tools.ffprobe_sha256 != frozen["ffprobe_sha256"]
        or cv2.__version__ != frozen["opencv"]
        or np.__version__ != frozen["numpy"]
        or platform.python_version() != frozen["python"]
    ):
        raise ValueError("Runtime or source differs from the train freeze")
    rows = load_split(dataset, split)
    if mode == "competition":
        if (
            training is None
            or sha256_file(training / "train.json") != frozen["train_manifest_sha256"]
        ):
            raise ValueError("Evaluation requires the frozen train manifest")
        if split == "validation":
            check_isolation([*load_split(training, "train"), *rows])
        elif sha256_file(dataset / "train.json") != frozen["train_manifest_sha256"]:
            raise ValueError("Train evaluation dataset differs from the freeze")
    elif split == "validation":
        check_isolation([*load_split(dataset, "train"), *rows])
    variants: dict[str, dict[str, Any]] = {"full": {}}
    if ablate:
        variants.update(
            {
                "no-flash": {"flash": False},
                "no-occlusion": {"occlusion": False},
                "no-motion": {"motion_model": "none"},
                "no-transition": {"transition": False},
                "no-fusion": {"fusion": False},
                "affine": {"motion_model": "affine"},
                "homography": {"motion_model": "homography"},
                "short-window": {"lookahead_ms": 460},
                "long-window": {"lookahead_ms": 1050},
            }
        )
    base = base_config()
    result = {
        name: summary(
            [
                run_asset(
                    r, dataset, output / name, tools, base, config.model_copy(update=change), mode
                )
                for r in rows
            ]
        )
        for name, change in variants.items()
    }
    write_json(
        output / "results.json",
        {
            "schema_version": "coframe.coshot-competition-results/v1",
            "split": split,
            "mode": mode,
            "variants": result,
            "freeze_sha256": sha256_file(freeze),
            "split_sha256": sha256_file(dataset / f"{split}.json"),
        },
        overwrite=False,
    )
    print(json.dumps({key: v["metrics"] for key, v in result.items()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("search", "evaluate"))
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "validation"), default="train")
    parser.add_argument(
        "--mode", choices=("competition", "legacy", "public"), default="competition"
    )
    parser.add_argument("--training", type=Path)
    parser.add_argument("--ablate", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    tools = MediaToolchain.load(ROOT)
    if args.action == "search":
        if args.split != "train" or args.mode != "competition":
            parser.error("Search accepts train controls only")
        train(args.dataset, args.output, args.freeze, tools)
    else:
        evaluate(
            args.dataset,
            args.split,
            args.output,
            args.freeze,
            tools,
            args.mode,
            args.ablate,
            args.training,
        )
