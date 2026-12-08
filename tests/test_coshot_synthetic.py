from __future__ import annotations

from datetime import UTC, datetime
from filecmp import cmp
from pathlib import Path

import pytest

from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.models import DatasetManifest
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.synthetic import generate_synthetic, synthetic_specs
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain

ROOT = Path(__file__).resolve().parents[1]
FROZEN_DIGEST = "fbf69ce32fc81c6ad24bf3d14c0f8c2f27aa844616c79ae8e33521c6716731f4"


def test_synthetic_recipes_against_locked_ffmpeg(tmp_path: Path) -> None:
    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").exists():
        pytest.skip("locked Windows FFmpeg is unavailable")
    paths = DatasetPaths.from_repo(tmp_path)
    paths.metadata.mkdir(parents=True)
    manifest = DatasetManifest(
        schema_version="coframe.shot-dataset-manifest/v1",
        dataset_version="coshot-synthetic-test",
        generated_at_utc=datetime.now(UTC),
        assets=[],
    )
    write_json(paths.manifest, manifest.model_dump(mode="json"))
    toolchain = MediaToolchain.load(ROOT)
    regenerated = generate_synthetic(paths, toolchain)
    assert len(regenerated.records) == len(synthetic_specs()) == 25
    for spec, record in zip(synthetic_specs(), regenerated.records, strict=True):
        assert record.synthetic_id == spec.synthetic_id
        assert record.input_content == list(spec.inputs)
        assert record.ffmpeg_arguments[record.ffmpeg_arguments.index("-filter_complex") + 1] == (
            spec.filter_complex
        )
        assert record.boundary_verification == "PASS"
        assert record.duration_pts == round(spec.duration_seconds * 15360)

    mixed = regenerated.records[-1]
    assert mixed.synthetic_id == "syn-mixed-transitions"
    assert mixed.output_sha256 == FROZEN_DIGEST
    assert mixed.duration_pts == 145920
    assert mixed.events[-1].boundary_pts == 122880
    original = DatasetPaths.from_repo(ROOT).synthetic / mixed.relative_path
    if original.exists():
        assert cmp(original, paths.synthetic / mixed.relative_path, shallow=False)

    original_recipe = paths.metadata / "synthetic_manifest.json"
    historical = regenerated.model_copy(
        update={"generator_script_version": "coframe-synthetic-shot-generator/v1"}
    )
    write_json(original_recipe, historical.model_dump(mode="json"))
    sealed = original_recipe.read_bytes()
    with pytest.raises(RuntimeError, match="independent output root"):
        generate_synthetic(paths, toolchain)
    assert original_recipe.read_bytes() == sealed
