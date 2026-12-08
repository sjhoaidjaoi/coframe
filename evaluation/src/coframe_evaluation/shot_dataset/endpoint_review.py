"""Resolve independently selected review endpoints against a frozen index."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from coframe_evaluation.shot_dataset.frames import (
    FrameIndexRecord,
    format_media_time_us,
    media_ticks_to_us,
)
from coframe_evaluation.shot_dataset.models import StrictModel, TimeBase
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket


class EndpointSelection(StrictModel):
    start_frame_index: int = Field(ge=0, strict=True)
    end_frame_index: int = Field(ge=0, strict=True)
    end_boundary_mode: Literal["BOUNDARY_FRAME", "LAST_INCLUDED_FRAME"]
    owner_confirmed: bool = Field(default=False, strict=True)
    evidence_notes: str = Field(default="", max_length=4000)


def _frame_identity(frame: FrameIndexRecord) -> dict[str, object]:
    return {
        "frame_index": frame.frame_index,
        "pts": frame.pts,
        "presentation_time_us": frame.presentation_time_us,
        "presentation_time": frame.presentation_time,
    }


def verify_endpoints(
    packet: PilotWorkpacket, selection: EndpointSelection, frames: list[FrameIndexRecord]
) -> dict[str, object]:
    task = packet.endpoint_review
    if task is None or packet.pass_id is None:
        raise ValueError("Endpoint review requires an assigned pass and origin annotation")
    if selection.owner_confirmed and not selection.evidence_notes.strip():
        raise ValueError("确认端点需要填写本轮独立观察的画面证据")
    start_index, end_index = selection.start_frame_index, selection.end_frame_index
    if not start_index <= end_index < len(frames):
        raise ValueError("请检查起止帧顺序和素材的显示帧范围")

    start, end = frames[start_index], frames[end_index]
    last_included = selection.end_boundary_mode == "LAST_INCLUDED_FRAME"
    includes_final_frame = last_included and end_index == len(frames) - 1
    exclusive_pts = end.pts
    if includes_final_frame:
        if end.duration_pts is None or end.duration_pts <= 0:
            raise ValueError("冻结帧索引缺少最后显示帧的正 duration_pts")
        exclusive_pts += end.duration_pts
    elif last_included:
        exclusive_pts = frames[end_index + 1].pts
    if exclusive_pts <= start.pts:
        raise ValueError("右开区间必须具有正时长")

    time_base = TimeBase(num=end.time_base_num, den=end.time_base_den)
    asset = packet.assets[0]
    if (time_base.num, time_base.den) != (asset.time_base_num, asset.time_base_den):
        raise ValueError("冻结帧索引时间基与工作包不一致")
    exclusive_us = media_ticks_to_us(exclusive_pts, time_base)
    return {
        "schema_version": "coframe.shot-endpoint-confirmation/v1",
        "pilot_id": packet.pilot_id,
        "annotator_id": packet.annotator_id,
        "pass_id": packet.pass_id,
        "origin_annotation_id": task.annotation_id,
        "asset_id": start.asset_id,
        "source_work_id": asset.source_work_id,
        "source_sha256": start.source_sha256,
        "source_export_sha256": task.source_export_sha256,
        "frame_index_sha256": task.frame_index_sha256,
        "frame_identity_version": packet.frame_identity_version,
        "time_base_num": time_base.num,
        "time_base_den": time_base.den,
        "start_frame": _frame_identity(start),
        "selected_end_frame": _frame_identity(end),
        "end_boundary_mode": selection.end_boundary_mode,
        "exclusive_end": {
            "pts": exclusive_pts,
            "presentation_time_us": exclusive_us,
            "presentation_time": format_media_time_us(exclusive_us),
        },
        "final_display_frame_included": includes_final_frame,
        "owner_confirmed": selection.owner_confirmed,
        "evidence_notes": selection.evidence_notes if selection.owner_confirmed else None,
    }
