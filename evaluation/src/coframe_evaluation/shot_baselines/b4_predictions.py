"""Read and fuse saved hard-cut detections without reference data."""

from collections.abc import Iterable
from pathlib import Path

from shot_baselines.b4_evidence_fusion import B4Parameters, fuse_asset
from shot_baselines.contracts import Detection

MAX_DETECTION_BYTES = 16 * 1024 * 1024
BASELINES = ("b1", "b2", "b3")


def read_detections(path: Path) -> list[Detection]:
    with path.open("rb") as stream:
        data = stream.read(MAX_DETECTION_BYTES + 1)
    if len(data) > MAX_DETECTION_BYTES:
        raise ValueError(f"Detection file exceeds limit: {path}")
    return [Detection.model_validate_json(line) for line in data.splitlines() if line]


def detections_by_asset(
    events: Iterable[Detection], asset_ids: Iterable[str]
) -> dict[str, list[Detection]]:
    result: dict[str, list[Detection]] = {asset_id: [] for asset_id in sorted(asset_ids)}
    seen = set()
    for event in events:
        if (
            event.start.asset_id not in result
            or event.detection_id in seen
            or event.kind != "HARD_CUT"
        ):
            raise ValueError("Detection row is outside the requested asset set or duplicated")
        seen.add(event.detection_id)
        result[event.start.asset_id].append(event)
    for rows in result.values():
        rows.sort(key=lambda event: (event.start.frame_index, event.detection_id))
    return result


def fuse_predictions(
    by_method: dict[str, dict[str, list[Detection]]],
    asset_ids: Iterable[str],
    parameters: B4Parameters,
) -> dict[str, list[Detection]]:
    return {
        asset_id: fuse_asset(
            [event for method in BASELINES for event in by_method[method][asset_id]],
            parameters.as_parameters(),
        )
        for asset_id in asset_ids
    }
