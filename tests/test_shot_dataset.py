from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from coframe_evaluation.shot_dataset import download as download_module
from coframe_evaluation.shot_dataset.annotations import compare_annotations
from coframe_evaluation.shot_dataset.discovery import discover
from coframe_evaluation.shot_dataset.download import _download_once, _video_magic
from coframe_evaluation.shot_dataset.jsonio import read_json
from coframe_evaluation.shot_dataset.media import MediaTimestampError, probe_asset
from coframe_evaluation.shot_dataset.models import (
    AnnotationRecord,
    DatasetAsset,
    PublicSource,
    PublicSourceConfig,
    SplitAsset,
    SplitManifest,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotAsset, PilotWorkpacket, frozen_files
from coframe_evaluation.shot_dataset.split import (
    _allocate_groups,
    check_leakage,
    source_group,
)
from coframe_evaluation.shot_dataset.synthetic import synthetic_specs
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coframe_evaluation.shot_dataset.two_pass import (
    ReviewDecision,
    ReviewDecisions,
    _apply_review,
    compare_draft_passes,
    compare_passes,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _annotation(
    *,
    annotation_id: str,
    boundary_type: str,
    boundary_pts: int | None = None,
    start_pts: int | None = None,
    end_pts: int | None = None,
    time_base_num: int = 1,
    time_base_den: int = 30,
) -> AnnotationRecord:
    now = datetime(2026, 12, 3, tzinfo=UTC)
    return AnnotationRecord(
        annotation_id=annotation_id,
        asset_id="asset-a",
        source_work_id="source-a",
        annotation_version="shot-annotation/v1",
        annotator_id="ANNOTATOR_A",
        annotation_role="PRIMARY",
        annotation_status="COMPLETE",
        boundary_type=boundary_type,
        boundary_pts=boundary_pts,
        start_pts=start_pts,
        end_pts=end_pts,
        time_base_num=time_base_num,
        time_base_den=time_base_den,
        confidence=None,
        annotator_certainty="CERTAIN",
        evidence_notes="Synthetic test evidence.",
        created_at_utc=now,
        updated_at_utc=now,
    )


def _asset(asset_id: str, sha_character: str, sample_class: str = "PUBLIC_REAL") -> DatasetAsset:
    return DatasetAsset(
        asset_id=asset_id,
        source_work_id=f"source-{asset_id}",
        title=asset_id,
        author="Test",
        source_page_url="https://example.invalid/source",
        download_url="https://example.invalid/file",
        license="CC BY 4.0",
        license_url="https://creativecommons.org/licenses/by/4.0",
        attribution="Test, CC BY 4.0",
        acquisition_time_utc=datetime(2026, 12, 3, tzinfo=UTC),
        original_filename=f"{asset_id}.mp4",
        relative_path=f"{asset_id}.mp4",
        file_size=10,
        sha256=sha_character * 64,
        download_status="EXISTING",
        rights_status="ACCEPTED",
        sample_class=sample_class,  # type: ignore[arg-type]
        original_status="EXTERNAL_ORIGINAL",
        source_selector="DATASET_PUBLIC",
    )


def _pilot_packet(pins: dict[str, str]) -> PilotWorkpacket:
    return PilotWorkpacket(
        schema_version="coframe.shot-pilot-workpacket/v1",
        pilot_id="unit-test",
        annotator_id="ANNOTATOR_B",
        annotation_role="SECONDARY",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        frozen_sha256=pins,
        assets=[
            PilotAsset(
                asset_id="asset-a",
                source_work_id="source-a",
                source_sha256="a" * 64,
                split="train",
                time_base_num=1,
                time_base_den=30,
            )
        ],
    )


def test_pilot_export_rejects_out_of_scope_rows_and_duplicate_ids() -> None:
    packet = _pilot_packet({})
    fixture = _annotation(annotation_id="synthetic-test", boundary_type="HARD_CUT", boundary_pts=30)
    allowed = fixture.model_copy(
        update={
            "annotation_version": packet.annotation_version,
            "frame_identity_version": packet.frame_identity_version,
            "annotator_id": packet.annotator_id,
            "annotation_role": packet.annotation_role,
        }
    )
    seen: set[str] = set()
    packet.validate_row(allowed, seen)
    with pytest.raises(ValueError, match="duplicated"):
        packet.validate_row(allowed, seen)
    with pytest.raises(ValueError, match="assigned train assets"):
        packet.validate_row(allowed.model_copy(update={"asset_id": "blind-asset"}), set())
    with pytest.raises(ValueError, match="annotator, role"):
        packet.validate_row(allowed.model_copy(update={"annotation_role": "PRIMARY"}), set())
    with pytest.raises(ValueError, match="human evidence"):
        packet.validate_row(allowed.model_copy(update={"evidence_notes": "  "}), set())


def test_pilot_export_rechecks_frozen_inputs(tmp_path: Path) -> None:
    paths = DatasetPaths.from_repo(tmp_path)
    expected = hashlib.sha256(b"frozen fixture").hexdigest()
    files = frozen_files(paths)
    for file in files.values():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"frozen fixture")
    packet = _pilot_packet(dict.fromkeys(files, expected))
    packet.verify_frozen_files(paths)
    files["split_manifest"].write_bytes(b"changed fixture")
    with pytest.raises(ValueError, match=r"Frozen input differs.*split_manifest"):
        packet.verify_frozen_files(paths)


def test_second_pass_accepts_same_annotator_and_rejects_legacy_id() -> None:
    packet = _pilot_packet({}).model_copy(
        update={
            "annotator_id": "ANNOTATOR_A",
            "annotation_role": "PRIMARY",
            "pass_id": "PASS2",
        }
    )
    row = _annotation(annotation_id="manual-fixture", boundary_type="HARD_CUT", boundary_pts=30)
    row = row.model_copy(
        update={
            "annotation_version": packet.annotation_version,
            "frame_identity_version": packet.frame_identity_version,
        }
    )
    with pytest.raises(ValueError, match="selected pass"):
        packet.validate_row(row, set())
    packet.validate_row(
        row.model_copy(update={"annotation_id": "ANNOTATOR_A-PASS2-fixture"}), set()
    )


def test_two_pass_comparison_keeps_window_categories_and_uncertainty() -> None:
    cut = _annotation(annotation_id="round1-cut", boundary_type="HARD_CUT", boundary_pts=300)
    cut = cut.model_copy(update={"presentation_time_us": 10_000_000})
    shifted = cut.model_copy(
        update={
            "annotation_id": "round2-cut",
            "boundary_pts": 302,
            "presentation_time_us": 10_066_667,
        }
    )
    gradual = _annotation(
        annotation_id="round1-gradual", boundary_type="DISSOLVE", start_pts=30, end_pts=60
    )
    negative = _annotation(
        annotation_id="round1-negative", boundary_type="FLASH_NEGATIVE", start_pts=90, end_pts=120
    )
    uncertain = _annotation(
        annotation_id="round1-uncertain", boundary_type="UNCERTAIN", start_pts=10, end_pts=11
    )
    extra = _annotation(annotation_id="round2-extra", boundary_type="HARD_CUT", boundary_pts=500)
    items = compare_passes(
        [cut, gradual, negative, uncertain],
        [
            shifted,
            extra,
            gradual.model_copy(
                update={"annotation_id": "round2-gradual", "boundary_type": "WIPE", "start_pts": 45}
            ),
            negative.model_copy(
                update={"annotation_id": "round2-negative", "boundary_type": "EXPOSURE_NEGATIVE"}
            ),
        ],
    )
    matches = {item["family"]: item for item in items if item["relation"] == "MATCH"}
    assert matches["hard_cut"]["pass2_minus_pass1_us"] == 66_667
    assert matches["gradual"]["iou"] == 0.5
    assert matches["gradual"]["category_agreement"] is False
    assert matches["negative"]["category_agreement"] is False
    assert matches["negative"]["pass1"]["boundary_type"] == "FLASH_NEGATIVE"
    assert any(item["family"] == "uncertain" and item["relation"] == "PASS1_ONLY" for item in items)
    assert any(item["relation"] == "PASS2_ONLY" for item in items)


def test_two_pass_formal_and_draft_comparisons_are_strictly_separated() -> None:
    draft = _annotation(
        annotation_id="draft-cut",
        boundary_type="HARD_CUT",
        boundary_pts=300,
    ).model_copy(
        update={
            "annotation_status": "IN_PROGRESS",
            "presentation_time_us": 10_000_000,
        }
    )
    with pytest.raises(ValueError, match="rejects non-COMPLETE"):
        compare_passes([draft], [draft])
    items = compare_draft_passes([draft], [draft])
    assert items[0]["comparison_scope"] == "DRAFT_NOT_GROUND_TRUTH"
    assert items[0]["pass1"]["annotation_status"] == "IN_PROGRESS"
    review = ReviewDecisions(
        schema_version="coframe.single-annotator-review/v1",
        comparison_sha256="a" * 64,
        reviewed_by="ANNOTATOR_A",
        reviewed_at_utc=datetime(2026, 12, 3, 7, tzinfo=UTC),
        decisions=[
            ReviewDecision(
                item_id=items[0]["item_id"],
                decision="SELECT",
                selected_annotation_id=draft.annotation_id,
                reason="A draft must never be selected as formal Ground Truth.",
            )
        ],
    )
    with pytest.raises(ValueError, match="unfinished draft"):
        _apply_review(review, "a" * 64, items)


def test_two_pass_reference_requires_review_of_the_correct_comparison() -> None:
    row = _annotation(
        annotation_id="review-fixture", boundary_type="CONTINUOUS", start_pts=30, end_pts=60
    )
    item = compare_passes([row], [])[0]
    review = ReviewDecisions(
        schema_version="coframe.single-annotator-review/v1",
        comparison_sha256="a" * 64,
        reviewed_by="ANNOTATOR_A",
        reviewed_at_utc=datetime(2026, 12, 3, 7, tzinfo=UTC),
        decisions=[
            ReviewDecision(
                item_id=item["item_id"],
                decision="SELECT",
                selected_annotation_id=row.annotation_id,
                reason="Synthetic unit test for reference provenance.",
            )
        ],
    )
    with pytest.raises(ValueError, match="different comparison"):
        _apply_review(review, "b" * 64, [item])
    results, reference = _apply_review(review, "a" * 64, [item])
    assert results[0]["source_pass"] == "pass1"
    assert reference[0]["start_pts"] == row.start_pts
    assert reference[0]["evidence_notes"] == row.evidence_notes


def test_public_source_catalog_is_bounded_and_license_clean() -> None:
    config = PublicSourceConfig.model_validate(
        read_json(REPO_ROOT / "evaluation/configs/shot_public_media_candidates.json")
    )
    assert len(config.sources) == 32
    assert all(source.rights_status == "ACCEPTED" for source in config.sources)
    assert all(
        "NC" not in source.license and "ND" not in source.license for source in config.sources
    )
    assert all("SA" not in source.license for source in config.sources)
    assert all((source.source_metadata_size_bytes or 0) <= 1024**3 for source in config.sources)
    assert sum(source.source_metadata_size_bytes or 0 for source in config.sources) < 8 * 1024**3


@pytest.fixture
def pts_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, DatasetAsset, MediaToolchain, list[object]]:
    source = tmp_path / "registered.mp4"
    source.write_bytes(b"registered")
    asset = _asset("pts-fixture", "a").model_copy(
        update={"sha256": hashlib.sha256(b"registered").hexdigest()}
    )
    toolchain = MediaToolchain(source, source, "locked", "locked", "", "")
    rows: list[object] = [
        {"pts": pts, "best_effort_timestamp": pts, "best_effort_timestamp_time": pts / 1000}
        for pts in (0, 33, 66, 132)
    ]

    def fake_probe(_self, _path, args, **_kwargs):
        if "-show_frames" in args:
            return {"frames": rows}
        return {
            "streams": [{"codec_type": "video", "time_base": "1/1000", "width": 64, "height": 64}],
            "format": {},
        }

    def fake_decode(_self, args, **_kwargs):
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(MediaToolchain, "probe_json", fake_probe)
    monkeypatch.setattr(MediaToolchain, "run", fake_decode)
    return source, asset, toolchain, rows


@pytest.mark.parametrize(
    ("row", "code", "missing", "invalid"),
    [
        ({"pts": 33}, "MISSING_PTS", 1, 0),
        ({"pts": 33, "best_effort_timestamp": "N/A"}, "MISSING_PTS", 1, 0),
        ({"best_effort_timestamp": 33}, "MISSING_PTS", 1, 0),
        ({"pts": 33, "best_effort_timestamp": 33.5}, "INVALID_PTS", 0, 1),
        ({"pts": True, "best_effort_timestamp": "broken"}, "INVALID_PTS", 0, 1),
        ({"best_effort_timestamp": "broken"}, "INVALID_PTS", 1, 1),
        (None, "INVALID_PTS", 0, 1),
    ],
)
def test_probe_rejects_partial_pts_without_collapsing_display_frames(
    pts_probe, row, code, missing, invalid
) -> None:
    path, asset, toolchain, rows = pts_probe
    rows[1] = row
    with pytest.raises(MediaTimestampError, match=code) as raised:
        probe_asset(path, asset, toolchain)
    timing = raised.value.timing
    assert raised.value.code == code
    assert timing.frame_count == 4
    assert timing.missing_pts_count == missing
    assert timing.invalid_pts_count == invalid
    assert timing.cadence == "UNKNOWN"
    assert timing.median_interval_ticks is None


def test_probe_distinguishes_valid_vfr_from_pts_errors(pts_probe) -> None:
    path, asset, toolchain, _ = pts_probe
    timing = probe_asset(path, asset, toolchain).timing
    assert timing.cadence == "VFR"
    assert timing.frame_count == 4
    assert timing.missing_pts_count == timing.invalid_pts_count == 0
    assert (timing.min_interval_ticks, timing.max_interval_ticks) == (33, 66)


@pytest.mark.parametrize("bad_pts", [[], [0, 33, 33], [0, 66, 33]])
def test_probe_rejects_empty_duplicate_or_decreasing_pts(pts_probe, bad_pts) -> None:
    path, asset, toolchain, rows = pts_probe
    rows[:] = [{"pts": pts, "best_effort_timestamp": pts} for pts in bad_pts]
    with pytest.raises(MediaTimestampError, match="INVALID_PTS") as raised:
        probe_asset(path, asset, toolchain)
    assert raised.value.timing.frame_count == len(bad_pts)


def test_discovery_reuses_only_owner_confirmed_originals() -> None:
    manifest, report = discover(DatasetPaths.from_repo(REPO_ROOT), write_outputs=False)
    self_assets = [asset for asset in manifest.assets if asset.sample_class == "AUTHORIZED_REAL"]
    assert len(self_assets) == 4
    assert all(asset.original_status == "OWNER_CONFIRMED_ORIGINAL" for asset in self_assets)
    assert all(asset.device_id for asset in self_assets)
    assert report["owner_confirmed_original_assets"] == 4
    assert len(report["owner_source_pending_review"]) == 3
    assert report["content_reads_before_authorization"] == 0


def test_private_dataset_paths_are_git_ignored() -> None:
    git_executable = shutil.which("git")
    assert git_executable is not None
    result = subprocess.run(
        [
            git_executable,
            "-C",
            str(REPO_ROOT),
            "check-ignore",
            "-q",
            ".tools/phase-03-1-0-dataset/raw/public/example.webm",
        ],
        check=False,
    )
    assert result.returncode == 0


def test_split_keeps_a_source_group_together() -> None:
    first = _asset("asset-a", "a")
    second = first.model_copy(update={"asset_id": "asset-b", "relative_path": "asset-b.mp4"})
    group = source_group(first)
    assert group == source_group(second)
    assignments = _allocate_groups(
        [first, second],
        {"asset-a": 10, "asset-b": 10},
        seed=7,
    )
    assert assignments == {group: assignments[group]}


def test_leakage_check_detects_hash_across_splits() -> None:
    dataset_asset = _asset("asset-a", "a")
    split_asset_a = SplitAsset(
        asset_id="asset-a",
        source_work_id="source-a",
        source_group="group-a",
        sha256="a" * 64,
        split="train",
        sample_class="PUBLIC_REAL",
    )
    split_asset_b = SplitAsset(
        asset_id="asset-b",
        source_work_id="source-b",
        source_group="group-b",
        sha256="a" * 64,
        split="validation",
        sample_class="PUBLIC_REAL",
    )
    split = SplitManifest(
        dataset_version="test",
        frozen_at_utc=datetime(2026, 12, 3, tzinfo=UTC),
        random_seed=1,
        target_ratios={"train": 0.6, "validation": 0.2, "blind_test": 0.2},
        assets=[split_asset_a, split_asset_b],
    )
    from coframe_evaluation.shot_dataset.models import DatasetManifest

    manifest = DatasetManifest(
        schema_version="coframe.shot-dataset-manifest/v1",
        dataset_version="test",
        generated_at_utc=datetime(2026, 12, 3, tzinfo=UTC),
        assets=[dataset_asset, _asset("asset-b", "a")],
    )
    result = check_leakage(split, manifest)
    assert result["status"] == "FAIL"
    assert any(item["type"] == "IDENTICAL_FILE_ACROSS_SPLITS" for item in result["violations"])


def test_hard_cut_requires_only_boundary_points() -> None:
    record = _annotation(
        annotation_id="cut-1",
        boundary_type="HARD_CUT",
        boundary_pts=90,
    )
    assert record.boundary_pts == 90
    with pytest.raises(ValidationError):
        _annotation(
            annotation_id="cut-bad",
            boundary_type="HARD_CUT",
            start_pts=80,
            end_pts=100,
        )


def test_gradual_requires_non_empty_interval() -> None:
    record = _annotation(
        annotation_id="dissolve-1",
        boundary_type="DISSOLVE",
        start_pts=60,
        end_pts=90,
    )
    assert record.start_pts == 60
    with pytest.raises(ValidationError):
        _annotation(
            annotation_id="dissolve-bad",
            boundary_type="DISSOLVE",
            start_pts=60,
            end_pts=60,
        )


def test_negative_window_does_not_create_a_cut_boundary() -> None:
    with pytest.raises(ValidationError):
        _annotation(
            annotation_id="flash-bad",
            boundary_type="FLASH_NEGATIVE",
            boundary_pts=30,
        )


def test_annotation_difference_matches_hard_cut_within_tolerance() -> None:
    left = _annotation(annotation_id="left", boundary_type="HARD_CUT", boundary_pts=90)
    right = _annotation(annotation_id="right", boundary_type="HARD_CUT", boundary_pts=92)
    result = compare_annotations([left], [right], hard_tolerance_us=100_000)
    assert result["status"] == "PASS"
    assert len(result["matches"]) == 1


def test_annotation_difference_maximizes_one_to_one_hard_cut_cardinality() -> None:
    left = [
        _annotation(
            annotation_id="left-0",
            boundary_type="HARD_CUT",
            boundary_pts=0,
            time_base_num=1,
            time_base_den=60,
        ),
        _annotation(
            annotation_id="left-1",
            boundary_type="HARD_CUT",
            boundary_pts=5,
            time_base_num=1,
            time_base_den=60,
        ),
    ]
    right = [
        _annotation(
            annotation_id="right-0",
            boundary_type="HARD_CUT",
            boundary_pts=3,
            time_base_num=1,
            time_base_den=60,
        ),
        _annotation(
            annotation_id="right-1",
            boundary_type="HARD_CUT",
            boundary_pts=10,
            time_base_num=1,
            time_base_den=60,
        ),
    ]
    result = compare_annotations(left, right, hard_tolerance_us=100_000)
    assert {
        (item["primary_annotation_id"], item["secondary_annotation_id"])
        for item in result["matches"]
    } == {("left-0", "right-0"), ("left-1", "right-1")}


def test_annotation_difference_uses_interval_iou() -> None:
    left = _annotation(
        annotation_id="left",
        boundary_type="DISSOLVE",
        start_pts=30,
        end_pts=60,
    )
    right = _annotation(
        annotation_id="right",
        boundary_type="DISSOLVE",
        start_pts=31,
        end_pts=61,
    )
    result = compare_annotations([left], [right], gradual_iou_threshold=0.5)
    assert result["status"] == "PASS"
    assert len(result["matches"]) == 1


def test_annotation_difference_maximizes_one_to_one_gradual_cardinality() -> None:
    left = [
        _annotation(
            annotation_id="left-0",
            boundary_type="DISSOLVE",
            start_pts=0,
            end_pts=9,
        ),
        _annotation(
            annotation_id="left-1",
            boundary_type="DISSOLVE",
            start_pts=2,
            end_pts=12,
        ),
    ]
    right = [
        _annotation(
            annotation_id="right-0",
            boundary_type="DISSOLVE",
            start_pts=0,
            end_pts=10,
        ),
        _annotation(
            annotation_id="right-1",
            boundary_type="DISSOLVE",
            start_pts=5,
            end_pts=15,
        ),
    ]
    result = compare_annotations(left, right, gradual_iou_threshold=0.5)
    assert {
        (item["primary_annotation_id"], item["secondary_annotation_id"])
        for item in result["matches"]
    } == {("left-0", "right-0"), ("left-1", "right-1")}


def test_synthetic_catalog_has_twenty_five_unique_samples_and_required_categories() -> None:
    specs = synthetic_specs()
    assert len(specs) == 25
    assert len({spec.synthetic_id for spec in specs}) == len(specs)
    categories = {spec.synthetic_category for spec in specs}
    assert {
        "two_scene_hard_cut",
        "multi_scene_hard_cut",
        "fade_in",
        "fade_out",
        "cross_dissolve",
        "single_flash_negative",
        "continuous_exposure_change",
        "camera_pan_negative",
        "fast_camera_motion_negative",
        "handheld_shake_negative",
        "foreground_occlusion_negative",
        "low_light_negative",
        "continuous_motion_no_cut",
    } <= categories
    assert all(spec.inputs and spec.filter_complex and spec.events for spec in specs)


def test_video_magic_rejects_html_and_accepts_iso_bmff(tmp_path: Path) -> None:
    html = tmp_path / "error.mp4"
    html.write_bytes(b"<!doctype html><title>error</title>")
    video = tmp_path / "valid.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64)
    assert not _video_magic(html)
    assert _video_magic(video)


def test_resumable_download_appends_to_existing_partial(tmp_path: Path, monkeypatch) -> None:
    source = PublicSource(
        source_work_id="source-resume",
        asset_id="asset-resume",
        title="Resume test",
        author="Test",
        source_site="Wikimedia Commons",
        source_page_url="https://commons.wikimedia.org/wiki/File:Resume.webm",
        download_url="https://upload.wikimedia.org/test/resume.webm",
        license="CC0",
        license_url="https://creativecommons.org/publicdomain/zero/1.0/",
        attribution="Test",
        attribution_required=False,
        rights_status="ACCEPTED",
        rights_notes=["Synthetic local test"],
        content_tags=["test"],
        sample_class="PUBLIC_REAL",
        reviewed_at_utc=datetime(2026, 12, 3, tzinfo=UTC),
        source_metadata_size_bytes=6,
        output_filename="resume.webm",
    )
    destination = tmp_path / "resume.webm"
    destination.with_name("resume.webm.part").write_bytes(b"abc")
    captured_requests: list[object] = []

    class FakeResponse:
        status = 206

        def __init__(self) -> None:
            self.headers = {"Content-Type": "video/webm"}
            self.consumed = False

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def geturl(self) -> str:
            return source.download_url

        def read(self, _size: int = -1) -> bytes:
            if self.consumed:
                return b""
            self.consumed = True
            return b"def"

    def fake_urlopen(request, timeout):
        assert timeout == 10
        captured_requests.append(request)
        return FakeResponse()

    monkeypatch.setattr(download_module, "urlopen", fake_urlopen)
    _download_once(source, destination, timeout_seconds=10)
    assert destination.with_name("resume.webm.part").read_bytes() == b"abcdef"
    assert captured_requests
    assert captured_requests[0].get_header("Range") == "bytes=3-"


def test_download_host_allowlist_rejects_unreviewed_https_source(tmp_path: Path) -> None:
    source = PublicSource(
        source_work_id="source-host",
        asset_id="asset-host",
        title="Host test",
        author="Test",
        source_site="Unknown",
        source_page_url="https://example.invalid/page",
        download_url="https://example.invalid/video.webm",
        license="CC0",
        license_url="https://creativecommons.org/publicdomain/zero/1.0/",
        attribution="Test",
        attribution_required=False,
        rights_status="ACCEPTED",
        rights_notes=["Synthetic local test"],
        content_tags=["test"],
        sample_class="PUBLIC_REAL",
        reviewed_at_utc=datetime(2026, 12, 3, tzinfo=UTC),
        output_filename="host.webm",
    )
    with pytest.raises(download_module.DownloadError, match="allowlist"):
        _download_once(source, tmp_path / "host.webm", timeout_seconds=10)


def test_dataset_asset_rejects_path_traversal() -> None:
    with pytest.raises(ValidationError):
        DatasetAsset.model_validate(
            {
                **_asset("asset-a", "a").model_dump(mode="json"),
                "relative_path": "../outside.mp4",
            }
        )


def test_evaluation_config_freezes_primary_metrics_and_tolerances() -> None:
    text = (REPO_ROOT / "evaluation/configs/evaluation_config.yaml").read_text(encoding="utf-8")
    for expected in (
        "config_version: shot-eval-v1.0.0",
        "main_tolerance_ms: 100",
        "sensitivity_tolerances_ms: [50, 250]",
        "main_iou_threshold: 0.5",
        "sensitivity_iou_thresholds: [0.25, 0.75]",
        "blind_test_tuning_forbidden: true",
    ):
        assert expected in text


def test_json_schema_contains_all_annotation_categories() -> None:
    schema = AnnotationRecord.model_json_schema()
    serialized = json.dumps(schema)
    for category in (
        "HARD_CUT",
        "FADE_IN",
        "FADE_OUT",
        "DISSOLVE",
        "WIPE",
        "OTHER_GRADUAL",
        "CONTINUOUS",
        "FLASH_NEGATIVE",
        "MOTION_NEGATIVE",
        "OCCLUSION_NEGATIVE",
        "EXPOSURE_NEGATIVE",
        "UNCERTAIN",
    ):
        assert category in serialized
