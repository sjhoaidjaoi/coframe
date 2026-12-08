from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Membership,
    PublicSource,
    _safe_relative_media_path,
    check_isolation,
)
from coframe_evaluation.shot_dataset.jsonio import read_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain


def test_independent_sources_only() -> None:
    train = Membership(
        asset_id="train-sample",
        split="train",
        source_work_id="source-a",
        source_dependency_group="a",
    )
    copied = train.model_copy(update={"asset_id": "other-edit", "split": "validation"})
    with pytest.raises(ValueError, match="source_work"):
        check_isolation([train, copied])
    reencoded = copied.model_copy(update={"source_work_id": "another-url"})
    with pytest.raises(ValueError, match="source_group"):
        check_isolation([train, reencoded])
    check_isolation([train, reencoded.model_copy(update={"source_dependency_group": "b"})])
    with pytest.raises(ValidationError):
        Membership.model_validate({**train.model_dump(), "split": "blind_test"})


def test_unicode_and_case_safe_offline_media_paths() -> None:
    assert _safe_relative_media_path("旅行 素材/首日 Clip.MP4") == "旅行 素材/首日 Clip.MP4"
    for invalid in (
        "../视频.mp4",
        "/视频.mp4",
        "C:\\视频.mp4",
        " blind/视频.mp4",
        "视频.mp4 ",
        "视频.txt",
        "blind/视频.mp4",
    ):
        with pytest.raises(ValueError):
            _safe_relative_media_path(invalid)

    def source(asset_id: str, file_name: str, group: str) -> PublicSource:
        return PublicSource(
            asset_id=asset_id,
            split="train",
            source_work_id=f"work-{group}",
            source_dependency_group=group,
            file=file_name,
            title="fixture",
            author="fixture",
            source_page="https://example.invalid",
            download_url="https://example.invalid/video",
            license="CC0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            sha1=None,
            tags=[],
        )

    with pytest.raises(ValueError, match="Case-insensitive"):
        check_isolation(
            [
                source("first", "素材/Clip.mp4", "a"),
                source("second", "素材/clip.mp4", "b"),
            ]
        )


def test_new_synthetic_catalog_exact_pts_recipe_and_repeat(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    from coframe_evaluation.shot_dataset.coshot_controls import CASES, Recipe, build_controls

    if not (ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe").exists():
        pytest.skip("locked Windows FFmpeg is unavailable")
    tools = MediaToolchain.load(ROOT)
    first, second = tmp_path / "first", tmp_path / "second"
    build_controls(first, tools)
    build_controls(second, tools)
    all_rows = []
    for split in ("train", "validation"):
        left = read_json(first / f"{split}.json")["asset_rows"]
        right = read_json(second / f"{split}.json")["asset_rows"]
        assert len(left) == len(right) == len(CASES)
        for a, b, scenario in zip(left, right, CASES, strict=True):
            row = IndexedAsset.model_validate(a)
            all_rows.append(row)
            recipe = Recipe(split, scenario)
            assert a["recipe"] == b["recipe"]
            assert row.recipe is not None and row.recipe["case"] == scenario
            assert row.recipe["expected_frame_count"] == 90
            assert row.index.source_sha256 == b["index"]["source_sha256"]
            assert row.index.index_sha256 == b["index"]["index_sha256"]
            identities = list(row.open(first, split).index.records())
            assert [frame.pts for frame in identities] == recipe.expected_pts
            assert row.video_stream["duration_ts"] == row.recipe["expected_duration_pts"]
    check_isolation(all_rows)
    duplicate = all_rows[0].model_copy(
        update={
            "asset_id": "renamed-clip",
            "source_dependency_group": "fresh-group",
            "source_work_id": "fresh-work",
            "split": "validation",
        }
    )
    with pytest.raises(ValueError, match="sha256"):
        check_isolation([all_rows[0], duplicate])
