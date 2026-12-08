"""GT-02 integration tests using artificial labels on authorized non-blind sources."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from coframe_evaluation.coshot_phase03124.config import load_final_engineering_identity
from coframe_evaluation.shot_dataset.frames import media_ticks_to_us
from coframe_evaluation.shot_dataset.gt_annotation import (
    compare_independent_submissions,
    finalize_independent_arbitration,
    prepare_nonblind_session,
    verify_arbitration_seal,
)
from coframe_evaluation.shot_dataset.gt_scoring import main, score_verified_assets
from coframe_evaluation.shot_dataset.gt_scoring_inputs import (
    Event,
    ScoringAsset,
    load_scoring_inputs,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord, TimeBase
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity
from test_phase031_gt01_r1 import _row, _write_submission

ROOT = Path(__file__).resolve().parents[1]
TRAIN = "pub-commons-hdr-pq"
VALIDATION = "pub-commons-alabama-campus"
CONFIG = "a" * 64
FROZEN_IDENTITY = load_final_engineering_identity()


@pytest.fixture(scope="module")
def sealed_fixture(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    paths = DatasetPaths.from_repo(ROOT)
    if not all((paths.frame_indexes / f"{name}.jsonl").is_file() for name in (TRAIN, VALIDATION)):
        pytest.skip("Authorized public non-blind frame indexes are unavailable")
    root = tmp_path_factory.mktemp("gt02")
    packets = root / "packets"
    scope = prepare_nonblind_session(paths, packets, asset_ids={TRAIN, VALIDATION})
    frames = {
        name: read_jsonl(paths.frame_indexes / f"{name}.jsonl") for name in (TRAIN, VALIDATION)
    }
    train = frames[TRAIN]
    start, end = train[0], train[4]
    rows_a, rows_b = root / "A.jsonl", root / "B.jsonl"
    packet_paths = [packets / f"ANNOTATOR_{slot}-workpacket.json" for slot in "AB"]
    for submission, packet_path in zip((rows_a, rows_b), packet_paths, strict=True):
        packet = PilotWorkpacket.model_validate(read_json(packet_path))
        hard = _row(packet, TRAIN, train[100])
        negative = AnnotationRecord.model_validate(
            {
                **_row(packet, TRAIN, start, boundary_type="MOTION_NEGATIVE").model_dump(),
                "annotation_id": f"{packet.annotator_id}-artificial-window",
                "start_pts": start["pts"],
                "start_frame_index": start["frame_index"],
                "start_time_us": start["presentation_time_us"],
                "start_time": start["presentation_time"],
                "end_pts": end["pts"],
                "end_frame_index": end["frame_index"],
                "end_time_us": end["presentation_time_us"],
                "end_time": end["presentation_time"],
                "end_boundary_mode": "BOUNDARY_FRAME",
            }
        )
        _write_submission(packet_path, submission, {}, rows=[hard, negative])
    comparison = root / "comparison.json"
    compare_independent_submissions(
        paths,
        packet_a=packet_paths[0],
        packet_b=packet_paths[1],
        submission_a=rows_a,
        submission_b=rows_b,
        output=comparison,
    )
    last, prior = train[-1], train[-2]
    decisions = root / "decisions.json"
    write_json(
        decisions,
        {
            "schema_version": "coframe.phase031-gt-arbitration/v2",
            "comparison_sha256": sha256_file(comparison),
            "arbitrator_id": "TEST_ARBITRATOR",
            "reviewed_at_utc": datetime.now(UTC).isoformat(),
            "independence_confirmed": True,
            "human_attestation": "Artificial test fixture, never use as human truth.",
            "decisions": [
                {
                    "item_id": item["item_id"],
                    "decision": "CONFIRM_MATCH",
                    "evidence_notes": "Synthetic observation for the software test.",
                }
                for item in read_json(comparison)["review_items"]
            ],
            "full_asset_reviews": [
                {
                    "asset_id": TRAIN,
                    "fully_viewed_confirmed": True,
                    "all_suspected_boundaries_checked": True,
                    "human_attestation": "Artificial full-review fixture.",
                }
            ],
            "missed_boundaries": [
                {
                    "asset_id": TRAIN,
                    "boundary": {
                        "boundary_type": "FADE_OUT",
                        "time_base_num": last["time_base_num"],
                        "time_base_den": last["time_base_den"],
                        "start": {"frame_index": prior["frame_index"], "pts": prior["pts"]},
                        "end": {"frame_index": last["frame_index"], "pts": last["pts"]},
                        "end_boundary_mode": "LAST_INCLUDED_FRAME",
                    },
                    "evidence_notes": "Artificial EOF label solely for integration testing.",
                }
            ],
        },
    )
    seal = root / "seal"
    finalized = finalize_independent_arbitration(
        paths,
        comparison_path=comparison,
        decisions_path=decisions,
        output=seal,
        packet_a=packet_paths[0],
        packet_b=packet_paths[1],
        submission_a=rows_a,
        submission_b=rows_b,
    )
    digest = str(finalized["seal_manifest_sha256"])
    receipt = root / "receipt.json"
    verify_arbitration_seal(
        paths,
        seal,
        expected_manifest_sha256=digest,
        owner_id="TEST_OWNER",
        owner_attestation="Artificial owner receipt only for the regression test.",
        receipt_path=receipt,
    )
    return {
        "paths": paths,
        "packet_a": packet_paths[0],
        "scope": scope,
        "seal": seal,
        "manifest_sha256": digest,
        "receipt": receipt,
        "receipt_sha256": sha256_file(receipt),
        "frames": frames,
        "dataset_version": read_json(packets / "scope.json")["dataset_version"],
    }


def _bundle(fixture: dict[str, Any], method: str = "CoShot") -> dict[str, Any]:
    frames = fixture["frames"]
    train, validation = frames[TRAIN], frames[VALIDATION]
    eof = train[-1]["pts"] + train[-1]["duration_pts"]
    rows = []
    packet = PilotWorkpacket.model_validate(read_json(fixture["packet_a"]))
    for item in packet.assets:
        if item.asset_id == TRAIN:
            gradual = {
                "event_id": "fade",
                "kind": "FADE_OUT",
                "start_pts": train[-2]["pts"],
                "end_pts": eof,
            }
            extra = {"event_id": "extra", "kind": "HARD_CUT", "start_pts": train[1]["pts"]}
            final = [gradual, extra]
            candidates = [
                *final,
                {"event_id": "tp", "kind": "HARD_CUT", "start_pts": train[100]["pts"]},
                {"event_id": "unsure", "kind": "UNCERTAIN", "start_pts": train[7]["pts"]},
            ]
        else:
            final = candidates = [
                {"event_id": "false", "kind": "HARD_CUT", "start_pts": validation[5]["pts"]}
            ]
        rows.append(
            {
                "asset_id": item.asset_id,
                "source_work_id": item.source_work_id,
                "source_sha256": item.source_sha256,
                "frame_index_sha256": item.index_sha256,
                "split": item.split,
                "candidates": candidates,
                "final": final,
            }
        )
    coshot = method == "CoShot"
    return {
        "schema_version": "coframe.phase031-gt-predictions/v1",
        "method": method,
        "algorithm_version": (
            "coframe.coshot/v0.2.3" if coshot else "synthetic-software-regression"
        ),
        "config_sha256": (FROZEN_IDENTITY["fusion_config_sha256"] if coshot else CONFIG),
        **(
            {
                "base_config_sha256": FROZEN_IDENTITY["base_config_sha256"],
                "algorithm_source_sha256": FROZEN_IDENTITY["source_sha256"],
            }
            if coshot
            else {}
        ),
        "dataset_version": fixture["dataset_version"],
        "assets": rows,
    }


def _inputs(fixture: dict[str, Any], tmp_path: Path, **changes: Any) -> dict[str, Any]:
    predictions = tmp_path / "predictions.json"
    write_json(predictions, _bundle(fixture))
    return {
        **{
            key: fixture[key]
            for key in ("paths", "seal", "manifest_sha256", "receipt", "receipt_sha256", "packet_a")
        },
        "predictions": predictions,
        **changes,
    }


def test_cli_scores_verified_synthetic_seal_vfr_eof_and_no_cut_by_split(
    sealed_fixture: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _inputs(sealed_fixture, tmp_path)
    output = tmp_path / "scores.json"
    args = ["gt-scoring", "--repo-root", str(ROOT), "--output", str(output)]
    for key, value in inputs.items():
        if key != "paths":
            args.extend(("--" + key.replace("_", "-"), str(value)))
    monkeypatch.setattr(sys, "argv", args)
    assert main() == 0
    result = read_json(output)
    train, val = (result["splits"][key] for key in ("train", "validation"))
    assert train["asset_count"] == val["asset_count"] == 1
    assert len(train["candidate"]["by_source_group"]) == 1
    assert train["candidate"]["micro"]["hard_cut"]["100"]["tp"] == 1
    assert train["final"]["micro"]["hard_cut"]["100"]["fn"] == 1
    assert train["candidate"]["micro"]["uncertain_rate"] == 0.25
    fade = train["assets"][0]["final"]["gradual"]["0.5"]["matches"][0]
    assert fade["iou"] == 1 and fade["end_error_us"] == 0
    assert fade["reference"]["end_us"] == train["assets"][0]["duration_us"]
    frames = sealed_fixture["frames"][TRAIN]
    base = TimeBase(num=frames[0]["time_base_num"], den=frames[0]["time_base_den"])
    assert frames[1]["pts"] - frames[0]["pts"] != frames[2]["pts"] - frames[1]["pts"]
    negative_us = media_ticks_to_us(frames[4]["pts"] - frames[0]["pts"], base)
    negative = train["final"]["micro"]["difficult_negative"]["overall"]
    assert negative["duration_us"] == negative_us
    assert negative["fp"] == 1 and negative["fppm"] == 60_000_000 / negative_us
    assert val["final"]["micro"]["hard_cut"]["100"]["fp"] == 1
    assert val["final"]["micro"]["hard_cut"]["100"]["precision"] is None
    assert val["final"]["micro"]["no_boundary_false_positives"] == 1
    assert val["final"]["micro"]["difficult_negative"]["overall"]["fppm"] is None


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("draft", "manifest"),
        ("missing-receipt", "receipt"),
        ("tampered-receipt", "digest mismatch"),
        ("tampered-labels", "Ground Truth changed"),
        ("tampered-manifest", "trusted external SHA-256"),
        ("wrong-source", "source identity"),
        ("blind", "validation"),
        ("asset-omitted", "scope differs"),
    ],
)
def test_fail_closed(
    sealed_fixture: dict[str, Any], tmp_path: Path, case: str, message: str
) -> None:
    args = _inputs(sealed_fixture, tmp_path)
    if case == "draft":
        args["seal"] = tmp_path / "incomplete"
        args["seal"].mkdir()
        write_jsonl(args["seal"] / "final-labels.jsonl", [])
    elif case == "missing-receipt":
        args["receipt"] = tmp_path / "missing-receipt.json"
    elif case == "tampered-receipt":
        args["receipt"] = tmp_path / "modified-receipt.json"
        write_json(args["receipt"], {**read_json(sealed_fixture["receipt"]), "owner_id": "OTHER"})
    elif case in {"tampered-labels", "tampered-manifest"}:
        args["seal"] = shutil.copytree(sealed_fixture["seal"], tmp_path / "modified-seal")
        file = args["seal"] / (
            "final-labels.jsonl" if case == "tampered-labels" else "seal-manifest.json"
        )
        os.chmod(file, 0o600)
        with file.open("ab") as stream:
            stream.write(b" ")
    else:
        predictions = read_json(args["predictions"])
        if case == "wrong-source":
            predictions["assets"][0]["source_sha256"] = "b" * 64
        elif case == "blind":
            predictions["assets"][0]["split"] = "blind_test"
        else:
            predictions["assets"].pop()
        write_json(args["predictions"], predictions)
    with pytest.raises(ValueError, match=message):
        load_scoring_inputs(**args)


def test_valid_controlled_receipt_cannot_bypass_label_source_check(
    sealed_fixture: dict[str, Any],
    tmp_path: Path,
) -> None:
    args = _inputs(sealed_fixture, tmp_path)
    args["seal"] = shutil.copytree(sealed_fixture["seal"], tmp_path / "wrong-label")
    label_path = args["seal"] / "final-labels.jsonl"
    raw_manifest = args["seal"] / "seal-manifest.json"
    for file in (label_path, raw_manifest):
        os.chmod(file, 0o600)
    rows = read_jsonl(label_path)
    rows[0]["source_work_id"] = "fixture-wrong-media"
    write_jsonl(label_path, rows)
    manifest = read_json(raw_manifest)
    manifest["files"][label_path.name] = {
        "sha256": sha256_file(label_path),
        "size_bytes": label_path.stat().st_size,
    }
    write_json(raw_manifest, manifest)
    args["manifest_sha256"] = sha256_file(raw_manifest)
    args["receipt"] = tmp_path / "new-receipt.json"
    verify_arbitration_seal(
        sealed_fixture["paths"],
        args["seal"],
        expected_manifest_sha256=args["manifest_sha256"],
        owner_id="TEST_OWNER",
        owner_attestation="Controlled test only.",
        receipt_path=args["receipt"],
    )
    args["receipt_sha256"] = sha256_file(args["receipt"])
    with pytest.raises(ValueError, match="source identity"):
        load_scoring_inputs(**args)


def _identity(frames: list[dict[str, Any]], index: int) -> dict[str, Any]:
    frame = frames[index]
    return {
        "asset_id": frame["asset_id"],
        "source_sha256": frame["source_sha256"],
        "source_stream_index": frame["stream_index"],
        "frame_index": frame["frame_index"],
        "pts": str(frame["pts"]),
        "time_base_num": frame["time_base_num"],
        "time_base_den": frame["time_base_den"],
        "first_pts": str(frames[0]["pts"]),
        "source_time_us": str(frame["presentation_time_us"]),
        "relative_time_us": str(frame["relative_time_us"]),
    }


def _coshot_decision(payload: dict[str, Any], anchor: dict[str, Any]) -> dict[str, Any]:
    try:
        selected_start = FrameIdentity.model_validate(anchor)
    except ValueError:
        decision_id = "invalid-frame-identity"
    else:
        decision_id = hashlib.sha256(
            (
                f"{payload['algorithm_version']}:{payload['config_sha256']}:"
                f"{selected_start.model_dump_json()}"
            ).encode()
        ).hexdigest()
    return {
        "schema_version": "coframe.coshot-fusion-decision/v1",
        "algorithm_version": payload["algorithm_version"],
        "decision_id": decision_id,
        "anchor": anchor,
        "category": "HARD_CUT",
        "selected": {
            "kind": "HARD_CUT",
            "start_frame": anchor,
            "end_frame": None,
        },
        "continuation_of": None,
    }


@pytest.mark.parametrize("method", ["B1", "B2", "B3", "B4", "CoShot"])
def test_native_detector_inputs_use_one_scoring_protocol(
    sealed_fixture: dict[str, Any], tmp_path: Path, method: str
) -> None:
    args = _inputs(sealed_fixture, tmp_path)
    payload = _bundle(sealed_fixture, method)
    payload["schema_version"] = "coframe.phase031-gt-native-predictions/v1"
    for asset in payload["assets"]:
        frames = sealed_fixture["frames"][asset["asset_id"]]
        idx = 100 if asset["asset_id"] == TRAIN else 5
        anchor = _identity(frames, idx)
        del asset["candidates"], asset["final"]
        if method == "CoShot":
            asset["decisions"] = [_coshot_decision(payload, anchor)]
        else:
            native = {
                "schema_version": "coframe.shot-detection/v1",
                "detection_id": "native-cut",
                "algorithm_version": payload["algorithm_version"],
                "config_sha256": CONFIG,
                "kind": "HARD_CUT",
                "start": anchor,
                "score": 1.0,
                "evidence": {},
            }
            asset["candidate_detections"] = [native]
            asset["final_detections"] = [native]
    args["predictions"].write_text(json.dumps(payload), encoding="utf-8")
    run, _, assets = load_scoring_inputs(**args)
    assert run.method == method
    metrics = score_verified_assets(assets)
    assert metrics["train"]["final"]["micro"]["hard_cut"]["100"]["tp"] == 1
    assert metrics["validation"]["final"]["micro"]["hard_cut"]["100"]["fp"] == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source_stream_index", 99),
        ("frame_index", 101),
        ("pts", "100101"),
        ("time_base_den", 30001),
        ("relative_time_us", "3336667"),
    ],
)
def test_native_coshot_frame_identity_is_bound_to_frozen_index(
    sealed_fixture: dict[str, Any],
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    args = _inputs(sealed_fixture, tmp_path)
    payload = _bundle(sealed_fixture, "CoShot")
    payload["schema_version"] = "coframe.phase031-gt-native-predictions/v1"
    for asset in payload["assets"]:
        frames = sealed_fixture["frames"][asset["asset_id"]]
        idx = 100 if asset["asset_id"] == TRAIN else 5
        anchor = _identity(frames, idx)
        if field == "pts":
            pts = int(anchor["pts"]) + 1
            anchor["pts"] = str(pts)
            anchor["source_time_us"] = str(
                round(pts * anchor["time_base_num"] * 1_000_000 / anchor["time_base_den"])
            )
            anchor["relative_time_us"] = str(
                round(
                    (pts - int(anchor["first_pts"]))
                    * anchor["time_base_num"]
                    * 1_000_000
                    / anchor["time_base_den"]
                )
            )
        elif field == "time_base_den":
            anchor["time_base_den"] = value
            base_den = int(str(value))
            pts = int(anchor["pts"])
            anchor["source_time_us"] = str(
                round(pts * anchor["time_base_num"] * 1_000_000 / base_den)
            )
            anchor["relative_time_us"] = str(
                round(
                    (pts - int(anchor["first_pts"]))
                    * anchor["time_base_num"]
                    * 1_000_000
                    / base_den
                )
            )
        else:
            anchor[field] = value
        del asset["candidates"], asset["final"]
        asset["decisions"] = [_coshot_decision(payload, anchor)]
    args["predictions"].write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(
        ValueError,
        match=r"(?i)source and relative times|frozen frame index|different source",
    ):
        load_scoring_inputs(**args)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("config_sha256", "b" * 64, "frozen v0.2.3"),
        ("base_config_sha256", "b" * 64, "frozen v0.2.3"),
        ("algorithm_source_sha256", "b" * 64, "frozen v0.2.3"),
        ("algorithm_version", "coframe.coshot/v0.2.2", "frozen v0.2.3"),
    ],
)
def test_native_coshot_run_identity_is_bound_to_frozen_configuration(
    sealed_fixture: dict[str, Any],
    tmp_path: Path,
    field: str,
    value: str,
    message: str,
) -> None:
    args = _inputs(sealed_fixture, tmp_path)
    payload = _bundle(sealed_fixture, "CoShot")
    payload["schema_version"] = "coframe.phase031-gt-native-predictions/v1"
    payload[field] = value
    for asset in payload["assets"]:
        frames = sealed_fixture["frames"][asset["asset_id"]]
        idx = 100 if asset["asset_id"] == TRAIN else 5
        anchor = _identity(frames, idx)
        del asset["candidates"], asset["final"]
        asset["decisions"] = [_coshot_decision(payload, anchor)]
    args["predictions"].write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_scoring_inputs(**args)


def _event(key: str, kind: str, start_us: int, end_us: int | None = None) -> Event:
    return Event(key, kind, start_us, end_us, start_us, end_us)


def test_no_boundary_false_alarm_and_macro_handling_follow_frozen_protocol() -> None:
    duration = 10_000_000
    false_a = _event("fp-a", "HARD_CUT", 1_000_000)
    false_b = _event("fp-b", "HARD_CUT", 3_000_000)
    true = _event("tp", "HARD_CUT", 2_000_000)
    assets = [
        ScoringAsset(
            "no-boundary-a",
            "validation",
            "group-a",
            "PUBLIC_REAL",
            "a" * 64,
            "b" * 64,
            TimeBase(num=1, den=1000),
            duration,
            True,
            [],
            [false_a],
            [false_a],
        ),
        ScoringAsset(
            "positive-b",
            "validation",
            "group-b",
            "PUBLIC_REAL",
            "c" * 64,
            "d" * 64,
            TimeBase(num=1, den=1000),
            duration,
            False,
            [true],
            [true],
            [true],
        ),
        ScoringAsset(
            "no-boundary-c",
            "validation",
            "group-c",
            "PUBLIC_REAL",
            "e" * 64,
            "f" * 64,
            TimeBase(num=1, den=1000),
            duration,
            True,
            [],
            [false_b],
            [false_b],
        ),
    ]
    split_report = score_verified_assets(assets)["validation"]
    validation = split_report["final"]
    assert validation["micro"]["no_boundary_false_positives"] == 2
    by_asset = {row["asset_id"]: row for row in split_report["assets"]}
    no_boundary = by_asset["no-boundary-a"]["final"]["hard_cut"]["100"]
    assert no_boundary["status"] == "NOT_APPLICABLE"
    assert no_boundary["precision"] is None
    assert no_boundary["f1"] is None
    statistics = validation["group_statistics"]["hard_cut"]
    assert statistics["macro"] == {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    assert statistics["positive_groups"] == 1
    assert statistics["interval_status"] == "INSUFFICIENT_POSITIVE_GROUPS"
