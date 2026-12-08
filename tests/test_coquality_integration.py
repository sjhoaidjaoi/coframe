from __future__ import annotations

import os
import shutil
import subprocess
from contextlib import closing

import pytest

from coframe_evaluation.cokey.config import load_frozen as load_cokey_frozen
from coframe_evaluation.cokey.dataset import authorized_assets, cokey_shots, engineering_results
from coframe_evaluation.coquality.config import load_frozen as load_quality_frozen
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import decode_supplemental_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coquality import CoQuality, CoQualityCancelled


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


def test_real_decoder_cancellation_releases_ffmpeg_for_quality() -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    _, cokey_config = load_cokey_frozen()
    _, quality_config = load_quality_frozen()
    results = engineering_results()
    asset = next(item for item in authorized_assets() if item.asset.asset_id == "boat-trip")
    shots = cokey_shots(
        asset.asset.asset_id,
        results,
        boundary_guard_ms=cokey_config.boundary_guard_ms,
    )
    tools = MediaToolchain.load(ROOT)
    calls = 0

    def cancel() -> bool:
        nonlocal calls
        calls += 1
        return calls > 2

    with (
        pytest.raises(CoQualityCancelled),
        closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(long_edge=128, timeout_seconds=60, threads=1),
                DecodeTiming(),
            )
        ) as samples,
    ):
        CoQuality().run(samples, shots, quality_config, cancel=cancel)
    assert _ffmpeg_children() == 0
