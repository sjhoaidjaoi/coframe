from __future__ import annotations

import pytest
from pydantic import ValidationError

from coframe_evaluation.shot_dataset.endpoint_review import EndpointSelection, verify_endpoints
from coframe_evaluation.shot_dataset.frames import build_frame_records
from coframe_evaluation.shot_dataset.models import TimeBase
from coframe_evaluation.shot_dataset.pilot import EndpointReviewTask, PilotAsset, PilotWorkpacket


@pytest.fixture
def packet() -> PilotWorkpacket:
    return PilotWorkpacket(
        schema_version="coframe.shot-pilot-workpacket/v1",
        pilot_id="endpoint-fixture",
        annotator_id="ANNOTATOR_A",
        annotation_role="PRIMARY",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        frozen_sha256={},
        assets=[
            PilotAsset(
                asset_id="fixture",
                source_work_id="fixture-work",
                source_sha256="a" * 64,
                split="train",
                time_base_num=1,
                time_base_den=15360,
            )
        ],
        pass_id="PASS2",
        endpoint_review=EndpointReviewTask(
            annotation_id="ANNOTATOR_A-PASS2-abcd",
            source_export_sha256="b" * 64,
            frame_index_sha256="c" * 64,
        ),
    )


@pytest.fixture
def frames(packet: PilotWorkpacket):
    return build_frame_records(
        asset_id=packet.assets[0].asset_id,
        source_sha256=packet.assets[0].source_sha256,
        stream_index=0,
        time_base=TimeBase(num=1, den=15360),
        rows=[
            {"pts": 505500, "duration": 100},
            {"pts": 506368, "duration": 400},
            {"pts": 506880, "duration": 512},
        ],
    )


def test_endpoints_follow_display_order_and_keep_selected_identity(packet, frames) -> None:
    choice = EndpointSelection(
        start_frame_index=0, end_frame_index=1, end_boundary_mode="LAST_INCLUDED_FRAME"
    )
    preview = verify_endpoints(packet, choice, frames)
    assert preview["exclusive_end"]["pts"] == 506880
    assert preview["selected_end_frame"]["pts"] == 506368
    assert preview["owner_confirmed"] is False
    assert preview["final_display_frame_included"] is False


def test_last_displayed_frame_uses_eof_only_when_included(packet, frames) -> None:
    boundary = EndpointSelection(
        start_frame_index=0, end_frame_index=2, end_boundary_mode="BOUNDARY_FRAME"
    )
    excluded = verify_endpoints(packet, boundary, frames)
    assert excluded["exclusive_end"]["pts"] == 506880
    assert excluded["final_display_frame_included"] is False

    included = boundary.model_copy(update={"end_boundary_mode": "LAST_INCLUDED_FRAME"})
    result = verify_endpoints(packet, included, frames)
    assert result["exclusive_end"] == {
        "pts": 507392,
        "presentation_time_us": 33033333,
        "presentation_time": "00:00:33.033333",
    }
    assert result["final_display_frame_included"] is True
    frames[-1] = frames[-1].model_copy(update={"duration_pts": None})
    with pytest.raises(ValueError, match="duration_pts"):
        verify_endpoints(packet, included, frames)


def test_empty_or_out_of_range_interval_and_unattested_evidence_fail(packet, frames) -> None:
    selection = EndpointSelection(
        start_frame_index=1, end_frame_index=1, end_boundary_mode="BOUNDARY_FRAME"
    )
    with pytest.raises(ValueError, match="正时长"):
        verify_endpoints(packet, selection, frames)
    with pytest.raises(ValueError, match="显示帧范围"):
        verify_endpoints(packet, selection.model_copy(update={"end_frame_index": 3}), frames)
    selection = selection.model_copy(
        update={"end_boundary_mode": "LAST_INCLUDED_FRAME", "owner_confirmed": True}
    )
    with pytest.raises(ValueError, match="画面证据"):
        verify_endpoints(packet, selection, frames)
    selection = selection.model_copy(update={"evidence_notes": "Independent fixture observation"})
    assert verify_endpoints(packet, selection, frames)["owner_confirmed"] is True
    with pytest.raises(ValidationError):
        EndpointSelection.model_validate(
            {"start_frame_index": 1.5, **selection.model_dump(exclude={"start_frame_index"})}
        )
