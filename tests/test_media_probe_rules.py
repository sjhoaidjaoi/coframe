from __future__ import annotations

import pytest

from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import (
    _cadence,
    _container_class,
    _hdr_status,
    _parse_ratio,
    _parse_seconds,
)


def _frames(timestamps: list[float]) -> dict[str, object]:
    return {
        "frames": [{"best_effort_timestamp_time": f"{timestamp:.6f}"} for timestamp in timestamps]
    }


def test_cadence_distinguishes_cfr_nominal_and_vfr() -> None:
    cfr = _cadence(
        _frames([index / 30 for index in range(31)]),
        max_samples=100,
        time_base_us=11,
    )
    nominal = _cadence(
        _frames([0.0, 0.000011, *[0.033322 * index for index in range(1, 30)]]),
        max_samples=100,
        time_base_us=11,
    )
    vfr = _cadence(
        _frames([0.0, 0.033333, 0.1, 0.133333, 0.166667]),
        max_samples=100,
        time_base_us=1667,
    )

    assert cfr.status == "CFR"
    assert cfr.sampled_full_sequence is True
    assert nominal.status == "CFR_NOMINAL_WITH_STARTUP_ANOMALY"
    assert vfr.status == "VFR"


def test_sampled_frame_sequence_never_claims_cfr() -> None:
    cadence = _cadence(
        _frames([index / 30 for index in range(11)]),
        max_samples=10,
        time_base_us=11,
    )

    assert cadence.status == "UNKNOWN"
    assert cadence.sampled_full_sequence is False


@pytest.mark.parametrize(
    ("transfer", "primaries", "expected"),
    [
        ("bt709", "bt709", "SDR"),
        ("smpte2084", "bt2020", "HDR"),
        ("arib-std-b67", "bt2020", "HDR"),
        ("bt709", "bt2020", "UNKNOWN"),
        (None, None, "UNKNOWN"),
    ],
)
def test_hdr_rules(transfer: str | None, primaries: str | None, expected: str) -> None:
    assert _hdr_status(transfer, primaries) == expected


def test_container_classification_uses_brand_not_extension() -> None:
    assert _container_class({"major_brand": "qt  "})[0] == "MOV"
    assert _container_class({"major_brand": "isom;mp42"})[0] == "MP4"
    with pytest.raises(MediaError, match="Only MP4 and MOV"):
        _container_class({"major_brand": "matroska"})


def test_missing_and_invalid_ratios_remain_unknown() -> None:
    assert _parse_ratio(None) is None
    assert _parse_ratio("0/0") is None
    assert _parse_ratio("not-a-ratio") is None


def test_invalid_probe_clocks_fail_with_structured_media_error() -> None:
    assert _parse_seconds("N/A", field="duration") is None
    with pytest.raises(MediaError) as caught:
        _parse_seconds("NaN", field="duration")
    assert caught.value.code == "INVALID_MEDIA_TIME"
