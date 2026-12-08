from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from coframe_evaluation.shot_dataset.frames import build_frame_records
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord, FrameIndexRecord, TimeBase
from coframe_evaluation.shot_dataset.single_annotator import (
    Assignment,
    PassPacket,
    compare_session,
    issue_pass,
    review_session,
    seal_pass,
)
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from coframe_evaluation.shot_dataset.two_pass import ReviewDecision, ReviewDecisions


def _row(packet: PassPacket, frame: FrameIndexRecord) -> AnnotationRecord:
    now = datetime.now(UTC)
    return AnnotationRecord(
        annotation_id=f"ANNOTATOR_A-{packet.pass_id}-fixture",
        asset_id=frame.asset_id,
        source_work_id="test-work",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        annotator_id="ANNOTATOR_A",
        annotation_role="PRIMARY",
        annotation_status="COMPLETE",
        boundary_type="HARD_CUT",
        frame_index=frame.frame_index,
        pts=frame.pts,
        presentation_time=frame.presentation_time,
        presentation_time_us=frame.presentation_time_us,
        boundary_pts=frame.pts,
        time_base_num=1,
        time_base_den=30,
        annotator_certainty="CERTAIN",
        evidence_notes=f"private observation for {packet.pass_id}",
        created_at_utc=now,
        updated_at_utc=now,
    )


def test_sealed_passes_isolate_observations_and_keep_review_history(tmp_path: Path) -> None:
    source_sha = "a" * 64
    index = tmp_path / "clip.jsonl"
    frames = build_frame_records(
        asset_id="clip",
        source_sha256=source_sha,
        stream_index=0,
        time_base=TimeBase(num=1, den=30),
        rows=[{"pts": n + 40, "duration": 1} for n in range(4)],
    )
    write_jsonl(index, (row.model_dump(mode="json") for row in frames))
    assignment = Assignment(
        asset_id="clip",
        split="validation",
        source_work_id="test-work",
        source_sha256=source_sha,
        index_sha256=sha256_file(index),
    )
    assignments = (assignment,)
    root = tmp_path / "session"
    with pytest.raises(ValidationError):
        Assignment.model_validate({**assignment.model_dump(), "split": "blind_test"})
    with pytest.raises(ValueError, match="sealed first"):
        issue_pass(root, "PASS2", assignments)
    first = issue_pass(root, "PASS1", assignments)
    pass1 = tmp_path / "first.jsonl"
    pass2 = tmp_path / "second.jsonl"
    write_jsonl(pass1, [_row(first, frames[1]).model_dump(mode="json")])
    indexes = {"clip": index}
    with pytest.raises(ValueError, match="full viewing"):
        seal_pass(root, first, pass1, indexes, full_review_attested=set())
    seal_pass(root, first, pass1, indexes, full_review_attested={"clip"})
    with pytest.raises(FileExistsError):
        seal_pass(root, first, pass1, indexes, full_review_attested={"clip"})
    second = issue_pass(root, "PASS2", assignments)
    assert "private observation" not in second.model_dump_json()
    with pytest.raises(ValueError, match="outside its issued pass"):
        seal_pass(root, second, pass1, indexes, full_review_attested={"clip"})
    write_jsonl(pass2, [_row(second, frames[2]).model_dump(mode="json")])
    seal_pass(root, second, pass2, indexes, full_review_attested={"clip"})
    fingerprint = compare_session(root)
    comparison = read_json(root / "comparison.json")
    assert comparison["inter_annotator_agreement"] == "NOT_APPLICABLE"
    item = comparison["review_items"][0]
    assert item["pass2_minus_pass1_us"] == 33333
    pending = ReviewDecisions(
        schema_version="coframe.single-annotator-review/v1",
        comparison_sha256=fingerprint,
        reviewed_by="ANNOTATOR_A",
        reviewed_at_utc=datetime.now(UTC),
        decisions=[],
    )
    assert review_session(root, pending) == "AI_ASSISTED_PROVISIONAL"
    final = pending.model_copy(
        update={
            "reviewed_at_utc": datetime.now(UTC),
            "decisions": [
                ReviewDecision(
                    item_id=item["item_id"],
                    decision="SELECT",
                    selected_annotation_id=item["pass2"]["annotation_id"],
                    reason="The state first changes at the later exact PTS.",
                )
            ],
        }
    )
    assert review_session(root, final) == "SINGLE_ANNOTATOR_REVIEWED"
    revisions = sorted((root / "reviews").glob("*.json"))
    assert len(revisions) == 2
    assert read_json(revisions[1])["reference"][0]["pts"] == frames[2].pts
    seal = root / "PASS1-seal.json"
    envelope = read_json(seal)
    assert envelope["payload"]["original_export_utf8"] == pass1.read_bytes().decode()
    envelope["payload"]["original_export_utf8"] = ""
    write_json(seal, envelope)
    with pytest.raises(ValueError, match="seal has changed"):
        review_session(root, final)
