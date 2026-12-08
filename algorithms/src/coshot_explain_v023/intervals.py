"""Construct deterministic, exact-frame shot and transition intervals."""

from __future__ import annotations

import hashlib
import json
from itertools import pairwise
from typing import Any, Literal, cast

from pydantic import Field

from shot_baselines.contracts import Contract, FrameIdentity

GRADUAL = frozenset({"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"})
TransitionType = Literal["FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"]
EndSource = Literal["NEXT_DISPLAY_PTS", "FROZEN_FRAME_DURATION", "UNKNOWN"]


class ShotInterval(Contract):
    schema_version: Literal["coframe.coshot-shot-interval/v1"] = "coframe.coshot-shot-interval/v1"
    interval_id: str
    asset_id: str
    source_sha256: str
    source_stream_index: int = Field(ge=0)
    detector_version: str
    config_sha256: str
    segment_type: Literal["SHOT", "TRANSITION"]
    start_frame_index: int = Field(ge=0)
    end_frame_index_exclusive: int = Field(ge=0)
    start_pts: int
    end_pts: int | None
    time_base_num: int = Field(gt=0)
    time_base_den: int = Field(gt=0)
    transition_type: Literal["FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"] | None = (
        None
    )
    end_source: Literal["NEXT_DISPLAY_PTS", "FROZEN_FRAME_DURATION", "UNKNOWN"]
    decision_id: str | None = None


def _endpoint(frames: list[FrameIdentity], index: int) -> tuple[int | None, EndSource]:
    if index < len(frames):
        return frames[index].pts, "NEXT_DISPLAY_PTS"
    last = frames[-1]
    if last.duration_pts is not None:
        return last.pts + last.duration_pts, "FROZEN_FRAME_DURATION"
    return None, "UNKNOWN"


def _row(
    frames: list[FrameIdentity],
    start: int,
    end: int,
    *,
    version: str,
    config_sha256: str,
    decision_id: str | None = None,
    transition_type: TransitionType | None = None,
) -> ShotInterval:
    if not frames or not 0 <= start < end <= len(frames):
        raise ValueError("Shot interval is outside the exact frame range")
    first = frames[start]
    end_pts, source = _endpoint(frames, end)
    payload = {
        "asset_id": first.asset_id,
        "source_sha256": first.source_sha256,
        "source_stream_index": first.source_stream_index,
        "detector_version": version,
        "config_sha256": config_sha256,
        "segment_type": "TRANSITION" if transition_type else "SHOT",
        "start": start,
        "end": end,
        "transition_type": transition_type,
        "decision_id": decision_id,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    segment_type: Literal["SHOT", "TRANSITION"] = "TRANSITION" if transition_type else "SHOT"
    return ShotInterval(
        interval_id=digest,
        asset_id=first.asset_id,
        source_sha256=first.source_sha256,
        source_stream_index=first.source_stream_index,
        detector_version=version,
        config_sha256=config_sha256,
        segment_type=segment_type,
        start_frame_index=start,
        end_frame_index_exclusive=end,
        start_pts=first.pts,
        end_pts=end_pts,
        time_base_num=first.time_base_num,
        time_base_den=first.time_base_den,
        transition_type=transition_type,
        end_source=source,
        decision_id=decision_id,
    )


def build_shot_intervals(
    frames: list[FrameIdentity],
    decisions: list[dict[str, Any]],
    *,
    detector_version: str,
    config_sha256: str,
) -> list[ShotInterval]:
    if not frames:
        return []
    if any(
        (
            frame.frame_index,
            frame.asset_id,
            frame.source_sha256,
            frame.source_stream_index,
            frame.time_base_num,
            frame.time_base_den,
        )
        != (
            index,
            frames[0].asset_id,
            frames[0].source_sha256,
            frames[0].source_stream_index,
            frames[0].time_base_num,
            frames[0].time_base_den,
        )
        for index, frame in enumerate(frames)
    ):
        raise ValueError("Shot intervals require one contiguous exact frame stream")
    primary = [row for row in decisions if row.get("continuation_of") is None]
    hard_cuts = sorted(
        {
            int(row["anchor"]["frame_index"])
            for row in primary
            if row["selected"]["kind"] == "HARD_CUT"
        }
    )
    transitions = []
    for row in primary:
        kind = row["selected"]["kind"]
        if kind not in GRADUAL:
            continue
        end = row["selected"]["end_frame"]
        if end is None:
            continue
        start_index = int(row["anchor"]["frame_index"])
        end_index = int(end["frame_index"])
        if not 0 < start_index < end_index <= len(frames):
            raise ValueError("Gradual transition has an invalid exact-frame interval")
        transitions.append((start_index, end_index, cast(TransitionType, kind), row["decision_id"]))
    transitions.sort()
    for previous, current in pairwise(transitions):
        if current[0] < previous[1]:
            raise ValueError("Gradual transition intervals overlap")

    result: list[ShotInterval] = []
    cursor = 0
    cut_index = 0
    for start, end, kind, decision_id in transitions:
        while cut_index < len(hard_cuts) and hard_cuts[cut_index] <= cursor:
            cut_index += 1
        while cut_index < len(hard_cuts) and hard_cuts[cut_index] < start:
            cut = hard_cuts[cut_index]
            if cut > cursor:
                result.append(
                    _row(
                        frames,
                        cursor,
                        cut,
                        version=detector_version,
                        config_sha256=config_sha256,
                    )
                )
                cursor = cut
            cut_index += 1
        if start > cursor:
            result.append(
                _row(
                    frames,
                    cursor,
                    start,
                    version=detector_version,
                    config_sha256=config_sha256,
                )
            )
        result.append(
            _row(
                frames,
                start,
                end,
                version=detector_version,
                config_sha256=config_sha256,
                decision_id=decision_id,
                transition_type=kind,
            )
        )
        cursor = end
        while cut_index < len(hard_cuts) and hard_cuts[cut_index] < cursor:
            cut_index += 1
    while cut_index < len(hard_cuts):
        cut = hard_cuts[cut_index]
        if cut > cursor:
            result.append(
                _row(
                    frames,
                    cursor,
                    cut,
                    version=detector_version,
                    config_sha256=config_sha256,
                )
            )
            cursor = cut
        cut_index += 1
    if cursor < len(frames):
        result.append(
            _row(
                frames,
                cursor,
                len(frames),
                version=detector_version,
                config_sha256=config_sha256,
            )
        )
    if (
        result[0].start_frame_index != 0
        or result[-1].end_frame_index_exclusive != len(frames)
        or any(
            current.start_frame_index != previous.end_frame_index_exclusive
            for previous, current in pairwise(result)
        )
    ):
        raise ValueError("Shot intervals do not form a legal complete partition")
    return result


__all__ = ["ShotInterval", "build_shot_intervals"]
