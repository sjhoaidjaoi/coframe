from __future__ import annotations

import os
import shutil
import subprocess
from contextlib import closing

import pytest

from coframe_evaluation.cokey.config import load_frozen
from coframe_evaluation.cokey.dataset import (
    authorized_assets,
    cokey_shots,
    engineering_results,
)
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import decode_supplemental_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from cokey import CoKey
from cokey.selector import CokeyCancelled


def _ffmpeg_children() -> int:
    powershell = shutil.which("powershell")
    if powershell is None:
        return 0
    completed = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-Command",
            (
                f"@(Get-CimInstance Win32_Process -Filter 'ParentProcessId={os.getpid()}' "
                "| Where-Object Name -eq 'ffmpeg.exe').Count"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return int(completed.stdout.strip() or 0)


def test_real_decoder_cancellation_releases_ffmpeg() -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    _, config = load_frozen()
    results = engineering_results()
    asset = next(item for item in authorized_assets() if item.asset.asset_id == "boat-trip")
    shots = cokey_shots(
        asset.asset.asset_id,
        results,
        boundary_guard_ms=config.boundary_guard_ms,
    )
    tools = MediaToolchain.load(ROOT)
    calls = 0

    def cancel() -> bool:
        nonlocal calls
        calls += 1
        return calls > 2

    with (
        pytest.raises(CokeyCancelled),
        closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(long_edge=128, timeout_seconds=60, threads=1),
                DecodeTiming(),
            )
        ) as samples,
    ):
        CoKey().collect(samples, shots, config, cancel=cancel)
    assert _ffmpeg_children() == 0


def test_engineering_shot_conversion_preserves_exact_identity() -> None:
    _, config = load_frozen()
    results = engineering_results()
    asset = next(
        item for item in authorized_assets() if item.asset.asset_id == "fireworks-original"
    )
    shots = cokey_shots(
        asset.asset.asset_id,
        results,
        boundary_guard_ms=config.boundary_guard_ms,
    )
    source = next(row for row in results["assets"] if row["asset_id"] == asset.asset.asset_id)
    assert shots[0].start_frame_index == 0
    assert shots[-1].end_frame_index_exclusive == asset.asset.index.summary.frame_count
    assert shots[-1].end_relative_time_us == round(source["duration_seconds"] * 1_000_000)
    assert all(shot.upstream_state == "PROVISIONAL_SHOT_OUTPUT" for shot in shots)
