from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from coframe_evaluation.shot_dataset.gt_annotation import (
    compare_independent_submissions,
    prepare_nonblind_session,
    serve,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.viewer import annotation_conflicts

ROOT = Path(__file__).resolve().parents[1]


def _record(
    *,
    annotation_id: str,
    boundary_type: str,
    boundary_pts: int | None = None,
    start_pts: int | None = None,
    end_pts: int | None = None,
) -> AnnotationRecord:
    now = datetime.now(UTC)
    return AnnotationRecord(
        annotation_id=annotation_id,
        asset_id="fixture",
        source_work_id="fixture-work",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        annotator_id="ANNOTATOR_A",
        annotation_role="PRIMARY",
        annotation_status="COMPLETE",
        boundary_type=boundary_type,
        frame_index=0 if boundary_pts is not None else None,
        pts=boundary_pts,
        presentation_time_us=0 if boundary_pts is not None else None,
        presentation_time="00:00:00.000000" if boundary_pts is not None else None,
        boundary_pts=boundary_pts,
        start_frame_index=0 if start_pts is not None else None,
        start_pts=start_pts,
        start_time_us=0 if start_pts is not None else None,
        start_time="00:00:00.000000" if start_pts is not None else None,
        end_frame_index=1 if end_pts is not None else None,
        end_pts=end_pts,
        end_time_us=100000 if end_pts is not None else None,
        end_time="00:00:00.100000" if end_pts is not None else None,
        end_boundary_mode="BOUNDARY_FRAME" if end_pts is not None else None,
        time_base_num=1,
        time_base_den=30,
        confidence=None,
        annotator_certainty="CERTAIN",
        evidence_notes="Fixture observation.",
        created_at_utc=now,
        updated_at_utc=now,
    )


def test_conflict_detection_is_conservative_and_exact() -> None:
    duplicate_cut = annotation_conflicts(
        [
            _record(annotation_id="a", boundary_type="HARD_CUT", boundary_pts=30),
            _record(annotation_id="b", boundary_type="HARD_CUT", boundary_pts=30),
        ]
    )
    assert duplicate_cut[0]["kind"] == "DUPLICATE_HARD_CUT"
    overlap = annotation_conflicts(
        [
            _record(annotation_id="c", boundary_type="DISSOLVE", start_pts=0, end_pts=60),
            _record(annotation_id="d", boundary_type="FADE_OUT", start_pts=30, end_pts=90),
        ]
    )
    assert overlap[0]["kind"] == "OVERLAPPING_GRADUAL_INTERVALS"
    no_conflict = annotation_conflicts(
        [
            _record(annotation_id="e", boundary_type="DISSOLVE", start_pts=0, end_pts=60),
            _record(annotation_id="f", boundary_type="FADE_OUT", start_pts=60, end_pts=90),
        ]
    )
    assert no_conflict == []
    inside = annotation_conflicts(
        [
            _record(annotation_id="g", boundary_type="DISSOLVE", start_pts=0, end_pts=60),
            _record(annotation_id="h", boundary_type="HARD_CUT", boundary_pts=30),
        ]
    )
    assert inside[0]["kind"] == "HARD_CUT_INSIDE_GRADUAL_INTERVAL"


def test_prepare_dual_nonblind_packets_and_compare_submissions(tmp_path: Path) -> None:
    paths = DatasetPaths.from_repo(ROOT)
    if not paths.manifest.is_file() or not paths.frame_indexes.is_dir():
        pytest.skip("local CoShot dataset is unavailable")
    asset_id = "pub-nasa-artemis-ii-rollout"
    session = tmp_path / "gt-session"
    prepared = prepare_nonblind_session(paths, session, asset_ids={asset_id})
    assert prepared["blind_test_read"] is False
    packet_a_path = session / "ANNOTATOR_A-workpacket.json"
    packet_b_path = session / "ANNOTATOR_B-workpacket.json"
    packet_a = PilotWorkpacket.model_validate(read_json(packet_a_path))
    packet_b = PilotWorkpacket.model_validate(read_json(packet_b_path))
    assert packet_a.annotator_id == "ANNOTATOR_A"
    assert packet_b.annotator_id == "ANNOTATOR_B"
    assert packet_a.assets == packet_b.assets
    assert packet_a.assets[0].split == "train"
    assert packet_a.assets[0].index_sha256 is not None
    with pytest.raises(ValueError, match="loopback"):
        serve(paths, host="0.0.0.0", port=0, pilot=packet_a)  # noqa: S104

    frame = read_jsonl(paths.frame_indexes / f"{asset_id}.jsonl")[1]
    now = datetime.now(UTC)
    rows = {}
    for packet, label in ((packet_a, "A"), (packet_b, "B")):
        rows[label] = AnnotationRecord(
            annotation_id=f"ANNOTATOR_{label}-gt-fixture",
            asset_id=asset_id,
            source_work_id=packet.assets[0].source_work_id,
            annotation_version="shot-annotation/v1.1",
            frame_identity_version="coframe.frame-index/v1",
            annotator_id=packet.annotator_id,
            annotation_role=packet.annotation_role,
            annotation_status="COMPLETE",
            boundary_type="HARD_CUT",
            frame_index=frame["frame_index"],
            pts=frame["pts"],
            presentation_time_us=frame["presentation_time_us"],
            presentation_time=frame["presentation_time"],
            boundary_pts=frame["pts"],
            time_base_num=packet.assets[0].time_base_num,
            time_base_den=packet.assets[0].time_base_den,
            confidence=None,
            annotator_certainty="CERTAIN",
            evidence_notes=f"Independent {label} fixture review.",
            created_at_utc=now,
            updated_at_utc=now,
        )
    submission_a = tmp_path / "A.jsonl"
    submission_b = tmp_path / "B.jsonl"
    write_jsonl(submission_a, [rows["A"].model_dump(mode="json")])
    write_jsonl(submission_b, [rows["B"].model_dump(mode="json")])
    for packet, label, submission, packet_path in (
        (packet_a, "A", submission_a, packet_a_path),
        (packet_b, "B", submission_b, packet_b_path),
    ):
        write_json(
            submission.with_name(submission.name.removesuffix(".jsonl") + ".completion.json"),
            {
                "schema_version": "coframe.shot-annotation-completion/v1",
                "annotator_id": packet.annotator_id,
                "pilot_id": packet.pilot_id,
                "packet_sha256": hashlib.sha256(packet_path.read_bytes()).hexdigest(),
                "annotation_sha256": hashlib.sha256(submission.read_bytes()).hexdigest(),
                "status": "COMPLETE",
                "created_at_utc": now.isoformat(),
                "assets": [
                    {
                        "asset_id": asset_id,
                        "status": "COMPLETE",
                        "fully_viewed_confirmed": True,
                        "all_suspected_boundaries_checked": True,
                        "complete_observation_declared": True,
                        "no_boundary_observed": False,
                        "annotation_ids": [rows[label].annotation_id],
                        "uncertain_annotation_ids": [],
                        "source_work_id": packet.assets[0].source_work_id,
                        "source_sha256": packet.assets[0].source_sha256,
                        "frame_index_sha256": packet.assets[0].index_sha256,
                        "human_attestation": "Synthetic tool test only.",
                        "declared_at_utc": now.isoformat(),
                    }
                ],
            },
            overwrite=False,
        )
    output = tmp_path / "comparison.json"
    result = compare_independent_submissions(
        paths,
        packet_a=packet_a_path,
        submission_a=submission_a,
        packet_b=packet_b_path,
        submission_b=submission_b,
        output=output,
    )
    assert result["status"] == "PASS"
    assert result["review_items"] == 1
    comparison = read_json(output)
    assert comparison["reference_state"] == "NEEDS_HUMAN_ARBITRATION"
    assert comparison["annotator_a"]["source_and_index_verified"] is True
    assert comparison["annotator_b"]["source_and_index_verified"] is True
