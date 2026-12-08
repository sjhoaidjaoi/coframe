from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import ValidationError

from coframe_evaluation.shot_dataset.gt_annotation import (
    compare_independent_submissions,
    finalize_independent_arbitration,
    main,
    prepare_nonblind_session,
    verify_arbitration_seal,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord, AnnotationStatus, BoundaryType
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from coframe_evaluation.shot_dataset.viewer import ViewerServer

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ("pub-nasa-artemis-ii-rollout", "pub-commons-hdr-pq")


@pytest.fixture(scope="module")
def gt_fixture(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    paths = DatasetPaths.from_repo(ROOT)
    if not paths.manifest.is_file() or not paths.frame_indexes.is_dir():
        pytest.skip("local CoShot dataset is unavailable")
    unknown = [
        asset_id for asset_id in ASSETS if not (paths.frame_indexes / f"{asset_id}.jsonl").is_file()
    ]
    if unknown:
        pytest.skip("required public non-blind fixtures are unavailable")
    session = tmp_path_factory.mktemp("gt01-r1") / "session"
    prepare_nonblind_session(paths, session, asset_ids=set(ASSETS))
    return {
        "paths": paths,
        "session": session,
        "packet_a": session / "ANNOTATOR_A-workpacket.json",
        "packet_b": session / "ANNOTATOR_B-workpacket.json",
        "frames": {
            asset_id: read_jsonl(paths.frame_indexes / f"{asset_id}.jsonl")[1]
            for asset_id in ASSETS
        },
    }


def _copy_session(gt_fixture: dict[str, Any], tmp_path: Path) -> dict[str, Path]:
    target = tmp_path / "session"
    target.mkdir()
    for name in ("ANNOTATOR_A-workpacket.json", "ANNOTATOR_B-workpacket.json", "scope.json"):
        (target / name).write_bytes((gt_fixture["session"] / name).read_bytes())
    return {
        "a": target / "ANNOTATOR_A-workpacket.json",
        "b": target / "ANNOTATOR_B-workpacket.json",
    }


def _row(
    packet: PilotWorkpacket,
    asset_id: str,
    frame: dict[str, Any],
    *,
    status: AnnotationStatus = "COMPLETE",
    certainty: Literal["CERTAIN", "PROBABLE", "UNCERTAIN"] = "CERTAIN",
    boundary_type: BoundaryType = "HARD_CUT",
) -> AnnotationRecord:
    now = datetime.now(UTC)
    item = next(asset for asset in packet.assets if asset.asset_id == asset_id)
    return AnnotationRecord(
        annotation_id=f"{packet.annotator_id}-{asset_id}-{status.lower()}-cut",
        asset_id=asset_id,
        source_work_id=item.source_work_id,
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        annotator_id=packet.annotator_id,
        annotation_role=packet.annotation_role,
        annotation_status=status,
        boundary_type=boundary_type,
        frame_index=frame["frame_index"],
        pts=frame["pts"],
        presentation_time_us=frame["presentation_time_us"],
        presentation_time=frame["presentation_time"],
        boundary_pts=frame["pts"] if boundary_type == "HARD_CUT" else None,
        time_base_num=item.time_base_num,
        time_base_den=item.time_base_den,
        confidence=None,
        annotator_certainty=certainty,
        evidence_notes="Synthetic reverse-case record; not human Ground Truth.",
        created_at_utc=now,
        updated_at_utc=now,
    )


def _write_submission(
    packet_path: Path,
    submission_path: Path,
    gt_fixture: dict[str, Any],
    *,
    rows: list[AnnotationRecord] | None = None,
    declaration: bool = True,
    omitted_assets: set[str] | None = None,
    unwatched_assets: set[str] | None = None,
    packet_sha_override: str | None = None,
) -> Path:
    packet = PilotWorkpacket.model_validate(read_json(packet_path))
    if rows is None:
        rows = [_row(packet, asset_id, gt_fixture["frames"][asset_id]) for asset_id in ASSETS]
    write_jsonl(submission_path, [row.model_dump(mode="json") for row in rows])
    completion_path = submission_path.with_name(
        submission_path.name.removesuffix(".jsonl") + ".completion.json"
    )
    if not declaration:
        return completion_path
    now = datetime.now(UTC)
    by_asset = {
        item.asset_id: [row for row in rows if row.asset_id == item.asset_id]
        for item in packet.assets
    }
    declarations = []
    for item in packet.assets:
        if omitted_assets and item.asset_id in omitted_assets:
            continue
        asset_rows = by_asset[item.asset_id]
        uncertain = [
            row.annotation_id
            for row in asset_rows
            if row.boundary_type == "UNCERTAIN" or row.annotator_certainty == "UNCERTAIN"
        ]
        if any(row.annotation_status != "COMPLETE" for row in asset_rows):
            status = "IN_PROGRESS"
        elif uncertain:
            status = "NEEDS_ARBITRATION"
        else:
            status = "COMPLETE"
        declarations.append(
            {
                "asset_id": item.asset_id,
                "status": status,
                "fully_viewed_confirmed": item.asset_id not in (unwatched_assets or set()),
                "all_suspected_boundaries_checked": True,
                "complete_observation_declared": True,
                "no_boundary_observed": not asset_rows,
                "annotation_ids": [row.annotation_id for row in asset_rows],
                "uncertain_annotation_ids": uncertain,
                "source_work_id": item.source_work_id,
                "source_sha256": item.source_sha256,
                "frame_index_sha256": item.index_sha256,
                "human_attestation": (
                    None if status == "IN_PROGRESS" else "Synthetic declaration for test only."
                ),
                "declared_at_utc": None if status == "IN_PROGRESS" else now.isoformat(),
            }
        )
    statuses = {item["status"] for item in declarations}
    if statuses == {"COMPLETE"}:
        bundle_status = "COMPLETE"
    elif "IN_PROGRESS" not in statuses and "NEEDS_ARBITRATION" in statuses:
        bundle_status = "COMPLETE_WITH_ARBITRATION_REQUIRED"
    else:
        bundle_status = "IN_PROGRESS"
    write_json(
        completion_path,
        {
            "schema_version": "coframe.shot-annotation-completion/v1",
            "annotator_id": packet.annotator_id,
            "pilot_id": packet.pilot_id,
            "packet_sha256": packet_sha_override
            or hashlib.sha256(packet_path.read_bytes()).hexdigest(),
            "annotation_sha256": hashlib.sha256(submission_path.read_bytes()).hexdigest(),
            "status": bundle_status,
            "created_at_utc": now.isoformat(),
            "assets": declarations,
        },
        overwrite=False,
    )
    return completion_path


def _compare(
    gt_fixture: dict[str, Any],
    session: dict[str, Path],
    tmp_path: Path,
    *,
    rows_a: list[AnnotationRecord] | None = None,
    rows_b: list[AnnotationRecord] | None = None,
) -> Path:
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(session["a"], submission_a, gt_fixture, rows=rows_a)
    _write_submission(session["b"], submission_b, gt_fixture, rows=rows_b)
    output = tmp_path / "comparison.json"
    compare_independent_submissions(
        gt_fixture["paths"],
        packet_a=session["a"],
        submission_a=submission_a,
        packet_b=session["b"],
        submission_b=submission_b,
        output=output,
    )
    return output


def _arbitrate(
    paths: DatasetPaths,
    session: dict[str, Path],
    comparison_path: Path,
    decisions_path: Path,
    output: Path,
) -> dict[str, object]:
    return finalize_independent_arbitration(
        paths,
        comparison_path=comparison_path,
        decisions_path=decisions_path,
        output=output,
        packet_a=session["a"],
        packet_b=session["b"],
        submission_a=comparison_path.with_name("A.jsonl"),
        submission_b=comparison_path.with_name("B.jsonl"),
    )


def _decisions(comparison: Path, *, action: str = "CONFIRM_MATCH") -> dict[str, Any]:
    return {
        "schema_version": "coframe.phase031-gt-arbitration/v2",
        "comparison_sha256": sha256_file(comparison),
        "arbitrator_id": "ARBITRATOR_C",
        "reviewed_at_utc": (datetime.now(UTC) + timedelta(seconds=1)).isoformat(),
        "independence_confirmed": True,
        "human_attestation": "Synthetic attestation for tool validation.",
        "decisions": [
            {
                "item_id": item["item_id"],
                "decision": action,
                "evidence_notes": "Synthetic review evidence for tool validation.",
            }
            for item in read_json(comparison)["review_items"]
        ],
    }


def _frame(asset_id: str, index: int) -> dict[str, Any]:
    paths = DatasetPaths.from_repo(ROOT)
    with (paths.frame_indexes / f"{asset_id}.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            frame: dict[str, Any] = json.loads(line)
            if frame["frame_index"] == index:
                return frame
    raise AssertionError(f"Non-blind fixture has no frame {index}")


def _boundary(asset_id: str, start: int, end: int | None = None) -> dict[str, Any]:
    first = _frame(asset_id, start)
    result = {
        "boundary_type": "HARD_CUT" if end is None else "DISSOLVE",
        "start": {"frame_index": start, "pts": first["pts"]},
        "time_base_num": first["time_base_num"],
        "time_base_den": first["time_base_den"],
    }
    if end is not None:
        result["end"] = {"frame_index": end, "pts": _frame(asset_id, end)["pts"]}
    return result


def test_complete_record_without_completion_declaration_is_rejected(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(session["a"], submission_a, gt_fixture, declaration=False)
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="completion declarations"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_a,
            packet_b=session["b"],
            submission_b=submission_b,
            output=tmp_path / "comparison.json",
        )


def test_partial_asset_declaration_is_rejected(gt_fixture: dict[str, Any], tmp_path: Path) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(session["a"], submission_a, gt_fixture, omitted_assets={ASSETS[1]})
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="exactly the work packet assets"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_a,
            packet_b=session["b"],
            submission_b=submission_b,
            output=tmp_path / "comparison.json",
        )


def test_in_progress_draft_cannot_enter_formal_submission(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    packet = PilotWorkpacket.model_validate(read_json(session["a"]))
    draft = _row(
        packet,
        ASSETS[0],
        gt_fixture["frames"][ASSETS[0]],
        status="IN_PROGRESS",
        certainty="PROBABLE",
    )
    rows = [draft, _row(packet, ASSETS[1], gt_fixture["frames"][ASSETS[1]])]
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(session["a"], submission_a, gt_fixture, rows=rows)
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="unfinished drafts"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_a,
            packet_b=session["b"],
            submission_b=submission_b,
            output=tmp_path / "comparison.json",
        )


def test_unwatched_declaration_blocks_formal_submission(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(
        session["a"],
        submission_a,
        gt_fixture,
        unwatched_assets={ASSETS[0]},
    )
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="all three human confirmations"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_a,
            packet_b=session["b"],
            submission_b=submission_b,
            output=tmp_path / "comparison.json",
        )


def test_no_cut_asset_has_explicit_complete_observation_declaration(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    packet_a = PilotWorkpacket.model_validate(read_json(session["a"]))
    packet_b = PilotWorkpacket.model_validate(read_json(session["b"]))
    rows_a = [_row(packet_a, ASSETS[1], gt_fixture["frames"][ASSETS[1]])]
    rows_b = [_row(packet_b, ASSETS[1], gt_fixture["frames"][ASSETS[1]])]
    result = _compare(
        gt_fixture,
        session,
        tmp_path,
        rows_a=rows_a,
        rows_b=rows_b,
    )
    comparison = read_json(result)
    no_cut = next(
        item
        for item in comparison["annotator_a"]["asset_declarations"]
        if item["asset_id"] == ASSETS[0]
    )
    assert no_cut["no_boundary_observed"] is True
    assert no_cut["status"] == "COMPLETE"


def test_completion_digest_mismatch_is_rejected(gt_fixture: dict[str, Any], tmp_path: Path) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(
        session["a"],
        submission_a,
        gt_fixture,
        packet_sha_override="0" * 64,
    )
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="does not bind"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_a,
            packet_b=session["b"],
            submission_b=submission_b,
            output=tmp_path / "comparison.json",
        )


def test_a_b_packet_submission_mismatch_is_rejected(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    _write_submission(session["a"], submission_a, gt_fixture)
    _write_submission(session["b"], submission_b, gt_fixture)
    with pytest.raises(ValueError, match="Annotation annotator"):
        compare_independent_submissions(
            gt_fixture["paths"],
            packet_a=session["a"],
            submission_a=submission_b,
            packet_b=session["b"],
            submission_b=submission_a,
            output=tmp_path / "comparison.json",
        )


def test_certainty_is_independent_and_inconsistent_semantics_are_rejected(
    gt_fixture: dict[str, Any],
) -> None:
    packet = PilotWorkpacket.model_validate(read_json(gt_fixture["packet_a"]))
    frame = gt_fixture["frames"][ASSETS[0]]
    assert (
        _row(packet, ASSETS[0], frame, status="COMPLETE", certainty="UNCERTAIN").annotator_certainty
        == "UNCERTAIN"
    )
    assert (
        _row(packet, ASSETS[0], frame, status="COMPLETE", certainty="CERTAIN").annotator_certainty
        == "CERTAIN"
    )
    assert (
        _row(packet, ASSETS[0], frame, status="IN_PROGRESS", certainty="PROBABLE").annotation_status
        == "IN_PROGRESS"
    )
    with pytest.raises(ValidationError, match="require UNCERTAIN certainty"):
        _row(
            packet,
            ASSETS[0],
            frame,
            status="COMPLETE",
            certainty="CERTAIN",
            boundary_type="UNCERTAIN",
        )


def test_arbitration_closes_disagreements_and_detects_modified_seal(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path)
    decisions = tmp_path / "decisions.json"
    seal = tmp_path / "sealed-gt"
    write_json(decisions, _decisions(comparison))
    result = _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    assert result["status"] == "SEALED"
    assert verify_arbitration_seal(gt_fixture["paths"], seal)["status"] == "PASS"
    labels = seal / "final-labels.jsonl"
    os.chmod(labels, 0o600)
    with labels.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"tampered": True}) + "\n")
    with pytest.raises(ValueError, match="changed"):
        verify_arbitration_seal(gt_fixture["paths"], seal)


@pytest.mark.parametrize("action", ["MARK_UNCERTAIN", "PENDING", "missing"])
def test_unresolved_review_prevents_sealing(
    gt_fixture: dict[str, Any], tmp_path: Path, action: str
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path)
    document = _decisions(comparison, action="PENDING" if action == "missing" else action)
    if action == "missing":
        document["decisions"].pop()
    decisions = tmp_path / "decisions.json"
    write_json(decisions, document)
    seal = tmp_path / "blocked-seal"
    with pytest.raises(ValueError, match=r"Unresolved uncertainty|not decided every"):
        _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    assert not seal.exists()


@pytest.mark.parametrize("arbitrator", ["annotator_a", "ANNOTATOR_B", "ARBITRATOR_C"])
def test_independent_arbitrator_and_attestation_required(
    gt_fixture: dict[str, Any], tmp_path: Path, arbitrator: str
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path)
    document = _decisions(comparison)
    document["arbitrator_id"] = arbitrator
    document["human_attestation"] = "   "
    decisions = tmp_path / "decisions.json"
    write_json(decisions, document)
    with pytest.raises(ValueError, match=r"independent of both|human attestation"):
        _arbitrate(gt_fixture["paths"], session, comparison, decisions, tmp_path / "seal")


@pytest.mark.parametrize("tampering", ["relation", "candidate", "delete", "insert"])
def test_rebound_comparison_must_match_independent_recomputation(
    gt_fixture: dict[str, Any], tmp_path: Path, tampering: str
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path)
    altered = read_json(comparison)
    items = altered["review_items"]
    if tampering == "relation":
        items[0]["relation"] = "ANNOTATOR_B_ONLY"
    elif tampering == "candidate":
        items[0]["annotator_a"]["evidence_notes"] = "Changed candidate"
    elif tampering == "delete":
        items.pop()
        altered["arbitration_template"].pop()
    else:
        items.append({**items[0], "item_id": "fabricated"})
        altered["arbitration_template"].append(
            {**altered["arbitration_template"][0], "item_id": "fabricated"}
        )
    altered["review_item_count"] = len(items)
    write_json(comparison, altered)
    decisions = tmp_path / "rebound.json"
    write_json(decisions, _decisions(comparison))
    seal = tmp_path / "seal"
    with pytest.raises(ValueError, match="differs from independently recomputed"):
        _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    assert not seal.exists()


@pytest.mark.parametrize(
    "case", ["hard-cut", "gradual-endpoints", "uncertain", "wrong-pts", "wrong-base", "reversed"]
)
def test_independent_arbitration_correction_uses_exact_source_frames(
    gt_fixture: dict[str, Any], tmp_path: Path, case: str
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    asset = ASSETS[0]
    packets = [PilotWorkpacket.model_validate(read_json(session[slot])) for slot in ("a", "b")]
    source_rows = [
        _row(
            packet,
            asset,
            _frame(asset, frame),
            certainty="UNCERTAIN" if case == "uncertain" else "CERTAIN",
            boundary_type="UNCERTAIN" if case == "uncertain" else "HARD_CUT",
        )
        for packet, frame in zip(packets, (100, 104), strict=True)
    ]
    if case == "gradual-endpoints":
        for i, (start, end) in enumerate(((100, 119), (104, 124))):
            first = _frame(asset, start)
            last = _frame(asset, end)
            raw = source_rows[i].model_dump()
            raw.update(
                boundary_type="FADE_OUT",
                boundary_pts=None,
                start_frame_index=start,
                start_pts=first["pts"],
                start_time_us=first["presentation_time_us"],
                start_time=first["presentation_time"],
                end_frame_index=end,
                end_pts=last["pts"],
                end_time_us=last["presentation_time_us"],
                end_time=last["presentation_time"],
                end_boundary_mode="BOUNDARY_FRAME",
            )
            source_rows[i] = AnnotationRecord.model_validate(raw)

    comparison = _compare(
        gt_fixture, session, tmp_path, rows_a=[source_rows[0]], rows_b=[source_rows[1]]
    )
    originals = {
        p: sha256_file(p)
        for p in [*session.values(), *tmp_path.glob("*.jsonl"), *tmp_path.glob("*.completion.json")]
    }
    document = _decisions(comparison, action="REJECT_BOTH")
    queued = read_json(comparison)["review_items"]
    assert queued and all(item["asset_id"] == asset for item in queued)
    correct_index = next(i for i, item in enumerate(queued) if item["annotator_a"] is not None)
    correction = _boundary(asset, 102, {"gradual-endpoints": 122, "reversed": 99}.get(case))
    if case == "wrong-pts":
        correction["start"]["pts"] += 1
    if case == "wrong-base":
        correction["time_base_den"] += 1
    document["decisions"][correct_index].update(decision="CORRECT", correction=correction)
    decisions = tmp_path / "decisions.json"
    write_json(decisions, document)
    seal = tmp_path / "seal"
    if case in {"wrong-pts", "wrong-base", "reversed"}:
        with pytest.raises(ValueError, match=r"frame identity|time base|start_pts"):
            _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
        assert not seal.exists()
        return
    _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    rows = read_jsonl(seal / "final-labels.jsonl")
    assert len(rows) == 1
    row = rows[0]
    assert row["annotator_id"] == "ARBITRATOR_C"
    assert row["annotator_certainty"] == "CERTAIN"
    if case == "gradual-endpoints":
        assert (row["boundary_type"], row["start_frame_index"], row["end_frame_index"]) == (
            "DISSOLVE",
            102,
            122,
        )
    else:
        assert (row["frame_index"], row["pts"]) == (102, _frame(asset, 102)["pts"])
    assert {p: sha256_file(p) for p in originals} == originals


@pytest.mark.parametrize("case", ["complete", "missing-review", "duplicate", "overlap"])
def test_arbitrator_adds_missed_boundary_only_with_full_review_and_no_conflict(
    gt_fixture: dict[str, Any], tmp_path: Path, case: str
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path, rows_a=[], rows_b=[])
    asset = ASSETS[0]
    document = _decisions(comparison)
    assert document["decisions"] == []
    missed = {
        "asset_id": asset,
        "boundary": _boundary(asset, 102),
        "evidence_notes": "Synthetic missed boundary evidence at frame 102.",
    }
    document["missed_boundaries"] = [missed]
    if case != "missing-review":
        document["full_asset_reviews"] = [
            {
                "asset_id": asset,
                "fully_viewed_confirmed": True,
                "all_suspected_boundaries_checked": True,
                "human_attestation": "Synthetic full review for test only.",
            }
        ]
    if case == "duplicate":
        document["missed_boundaries"].append(missed)
    if case == "overlap":
        document["missed_boundaries"].append({**missed, "boundary": _boundary(asset, 100, 104)})
    decisions = tmp_path / "decisions.json"
    write_json(decisions, document)
    seal = tmp_path / "seal"
    if case != "complete":
        with pytest.raises(ValueError, match=r"full asset review|retain conflicts"):
            _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
        assert not seal.exists()
        return
    _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    rows = read_jsonl(seal / "final-labels.jsonl")
    assert len(rows) == 1 and rows[0]["frame_index"] == 102
    closure = read_json(seal / "arbitration.json")
    assert closure["missed_boundaries"][0]["final_annotation_id"] == rows[0]["annotation_id"]
    final = {a["asset_id"]: a for a in read_json(seal / "final-completion.json")["assets"]}
    assert final[asset]["no_boundary_observed"] is False
    assert final[ASSETS[1]]["no_boundary_observed"] is True


def test_owner_receipt_and_external_hash_detect_rewritten_labels_and_manifest(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    comparison = _compare(gt_fixture, session, tmp_path)
    decisions = tmp_path / "decisions.json"
    write_json(decisions, _decisions(comparison))
    seal = tmp_path / "seal"
    result = _arbitrate(gt_fixture["paths"], session, comparison, decisions, seal)
    trusted = result["seal_manifest_sha256"]
    assert isinstance(trusted, str)
    receipt = tmp_path / "owner-receipt.json"
    assert (
        main(
            [
                "--repo-root",
                str(ROOT),
                "verify-seal",
                "--seal",
                str(seal),
                "--expected-manifest-sha256",
                trusted.upper(),
                "--owner-id",
                "OWNER",
                "--owner-attestation",
                "Synthetic owner verification for testing only.",
                "--receipt",
                str(receipt),
            ]
        )
        == 0
    )
    owner = read_json(receipt)
    assert owner["expected_manifest_sha256"] == trusted
    assert owner["verification_scope"] == "TRUSTED_EXTERNAL_MANIFEST_SHA256"
    assert owner["files"] == result["files"]
    with pytest.raises(ValueError, match="independent verifier"):
        verify_arbitration_seal(
            gt_fixture["paths"],
            seal,
            expected_manifest_sha256=trusted,
            owner_id="arbitrator_c",
            owner_attestation="Synthetic",
            receipt_path=tmp_path / "bad.json",
        )
    labels = seal / "final-labels.jsonl"
    manifest_path = seal / "seal-manifest.json"
    manifest = read_json(manifest_path)
    rows = read_jsonl(labels)
    rows[0]["evidence_notes"] = "Rewritten after seal."
    for path in (labels, manifest_path):
        os.chmod(path, 0o600)
    write_jsonl(labels, rows)
    manifest["files"][labels.name] = {
        "sha256": sha256_file(labels),
        "size_bytes": labels.stat().st_size,
    }
    write_json(manifest_path, manifest)
    assert verify_arbitration_seal(gt_fixture["paths"], seal)["verification_scope"] == (
        "LOCAL_MANIFEST_CONSISTENCY"
    )
    with pytest.raises(ValueError, match="trusted external SHA-256"):
        verify_arbitration_seal(gt_fixture["paths"], seal, expected_manifest_sha256=trusted)


def test_r1_archived_workpackets_and_submission_contract(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    archived = ROOT / "docs/acceptance/evidence/phase-03-1-gt-01/nonblind-session"
    session = {}
    for slot in ("a", "b"):
        packet_path = archived / f"ANNOTATOR_{slot.upper()}-workpacket.json"
        packet = PilotWorkpacket.model_validate(read_json(packet_path))
        assert len(packet.verify_assignment(gt_fixture["paths"])) == 16
        session[slot] = packet_path
    comparison = _compare(gt_fixture, session, tmp_path)
    result = read_json(comparison)
    assert result["schema_version"] == "coframe.phase031-gt-comparison/v1"
    assert result["annotator_a"]["assets"] == result["annotator_b"]["assets"]
    assert len(result["annotator_a"]["assets"]) == 16
    assert len(result["annotator_a"]["asset_declarations"]) == 16


def test_upgrade_preserves_v1_arbitration_decisions_and_digest(tmp_path: Path) -> None:
    legacy = tmp_path / "v1.json"
    upgraded = tmp_path / "v2.json"
    original = {
        "schema_version": "coframe.phase031-gt-arbitration/v1",
        "comparison_sha256": "a" * 64,
        "arbitrator_id": "ARBITRATOR_C",
        "reviewed_at_utc": "2026-12-06T07:00:00Z",
        "decisions": [
            {"item_id": "known", "decision": "MARK_UNCERTAIN", "evidence_notes": "Synthetic"}
        ],
    }
    write_json(legacy, original)
    original_digest = sha256_file(legacy)
    assert (
        main(
            [
                "upgrade-review",
                "--input",
                str(legacy),
                "--output",
                str(upgraded),
                "--human-attestation",
                "Synthetic migration attestation, for testing only.",
            ]
        )
        == 0
    )
    result = read_json(upgraded)
    assert result.pop("independence_confirmed") is True
    assert result.pop("human_attestation") == "Synthetic migration attestation, for testing only."
    assert result.pop("schema_version") == "coframe.phase031-gt-arbitration/v2"
    assert result == {key: value for key, value in original.items() if key != "schema_version"}
    assert sha256_file(legacy) == original_digest


def test_viewer_local_http_security_and_resource_release(
    gt_fixture: dict[str, Any], tmp_path: Path
) -> None:
    session = _copy_session(gt_fixture, tmp_path)
    packet = PilotWorkpacket.model_validate(read_json(session["a"]))
    server = ViewerServer(
        ("127.0.0.1", 0),
        gt_fixture["paths"],
        pilot=packet,
        pilot_sha256=sha256_file(session["a"]),
    )
    assert server.request_timeout_seconds == 15
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def connection() -> http.client.HTTPConnection:
        return http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)

    try:
        try:
            hostile = connection()
            hostile.putrequest("GET", "/", skip_host=True)
            hostile.putheader("Host", "rebind.example")
            hostile.endheaders()
        except PermissionError:
            pytest.skip("sandbox denied loopback socket connection")
        assert hostile.getresponse().status == 403
        hostile.close()

        cross_origin = connection()
        cross_origin.request(
            "POST",
            "/api/validate-annotation",
            body=b"{}\n",
            headers={
                "Content-Type": "application/x-ndjson",
                "Origin": "https://evil.example",
            },
        )
        assert cross_origin.getresponse().status == 403
        cross_origin.close()

        unauthorized = connection()
        unauthorized.request("GET", "/api/frame?asset_id=outside-packet&index=0")
        assert unauthorized.getresponse().status == 404
        unauthorized.close()

        oversized = connection()
        oversized.putrequest("POST", "/api/validate-annotation")
        oversized.putheader("Content-Type", "application/x-ndjson")
        oversized.putheader("Content-Length", str(4 * 1024 * 1024 + 1))
        oversized.endheaders()
        assert oversized.getresponse().status == 413
        oversized.close()

        frame = gt_fixture["frames"][ASSETS[0]]
        invalid = _row(packet, ASSETS[0], frame, status="COMPLETE", certainty="CERTAIN")
        invalid_body = invalid.model_dump(mode="json") | {
            "annotator_certainty": "CERTAIN",
            "boundary_type": "UNCERTAIN",
            "boundary_pts": None,
        }
        semantic = connection()
        semantic.request(
            "POST",
            "/api/validate-annotation",
            body=(json.dumps(invalid_body) + "\n").encode(),
            headers={"Content-Type": "application/x-ndjson"},
        )
        assert semantic.getresponse().status == 422
        semantic.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()
