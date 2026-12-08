"""Frozen work packets for independent train-set annotation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from coframe_evaluation.shot_dataset.jsonio import read_json
from coframe_evaluation.shot_dataset.models import (
    AnnotationRecord,
    AnnotationWorkpacket,
    DatasetManifest,
    SplitManifest,
    StrictModel,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import sha256_file

FIRST_ROUND = "PASS1"


def frozen_files(paths: DatasetPaths) -> dict[str, Path]:
    return {
        "dataset_manifest": paths.manifest,
        "split_manifest": paths.splits / "split_manifest.json",
        "annotation_schema": paths.annotations / "annotation_schema.json",
        "workpacket": paths.annotations / "workpacket.json",
        "evaluation_config": paths.repo_root / "evaluation/configs/evaluation_config.yaml",
    }


class PilotAsset(StrictModel):
    asset_id: str
    source_work_id: str
    source_sha256: str
    index_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    split: Literal["train", "validation"]
    time_base_num: int
    time_base_den: int


class EndpointReviewTask(StrictModel):
    annotation_id: str = Field(pattern=r"^ANNOTATOR_A-PASS[12]-[a-f0-9-]+$")
    source_export_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    frame_index_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class PilotWorkpacket(StrictModel):
    schema_version: Literal["coframe.shot-pilot-workpacket/v1"]
    pilot_id: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    annotator_id: Literal["ANNOTATOR_A", "ANNOTATOR_B"]
    annotation_role: Literal["PRIMARY", "SECONDARY"]
    annotation_version: Literal["shot-annotation/v1.1"]
    frame_identity_version: Literal["coframe.frame-index/v1"]
    frozen_sha256: dict[str, str]
    assets: list[PilotAsset] = Field(min_length=1, max_length=64)
    pass_id: Literal["PASS1", "PASS2"] | None = None
    endpoint_review: EndpointReviewTask | None = None

    def verify_frozen_files(self, paths: DatasetPaths) -> None:
        expected = frozen_files(paths)
        if self.frozen_sha256.keys() != expected.keys():
            raise ValueError("Pilot packet does not name the required frozen inputs")
        for name, path in expected.items():
            try:
                actual = sha256_file(path)
            except OSError as exc:
                raise ValueError(f"Frozen input is unavailable: {name}") from exc
            if actual != self.frozen_sha256[name]:
                raise ValueError(f"Frozen input differs from the pilot packet: {name}")

    def verify_assignment(self, paths: DatasetPaths) -> set[str]:
        self.verify_frozen_files(paths)
        expected_role = "PRIMARY" if self.annotator_id == "ANNOTATOR_A" else "SECONDARY"
        if self.annotation_role != expected_role or (
            self.pass_id is not None and self.annotator_id != "ANNOTATOR_A"
        ):
            raise ValueError("Pilot annotator and role do not match")
        if self.endpoint_review is not None and (
            len(self.assets) != 1
            or self.pass_id is None
            or not self.endpoint_review.annotation_id.startswith(f"ANNOTATOR_A-{self.pass_id}-")
        ):
            raise ValueError("Endpoint review requires one asset and an annotation from this pass")
        manifest = DatasetManifest.model_validate(read_json(paths.manifest))
        splits = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
        work = AnnotationWorkpacket.model_validate(read_json(paths.annotations / "workpacket.json"))
        by_asset = {item.asset_id: item for item in manifest.assets}
        by_split = {item.asset_id: item for item in splits.assets}
        by_work = {item.asset_id: item for item in work.items}
        ids = {item.asset_id for item in self.assets}
        if len(ids) != len(self.assets):
            raise ValueError("Pilot packet contains duplicate assets")
        for item in self.assets:
            asset = by_asset.get(item.asset_id)
            split = by_split.get(item.asset_id)
            job = by_work.get(item.asset_id)
            if (
                asset is None
                or split is None
                or job is None
                or split.split not in {"train", "validation"}
                or job.split not in {"train", "validation"}
                or asset.sample_class not in {"PUBLIC_REAL", "AUTHORIZED_REAL"}
                or asset.rights_status != "ACCEPTED"
                or asset.original_status not in {"EXTERNAL_ORIGINAL", "OWNER_CONFIRMED_ORIGINAL"}
                or not item.source_work_id
                == asset.source_work_id
                == job.source_work_id
                == split.source_work_id
                or not item.source_sha256 == asset.sha256 == split.sha256
                or (item.time_base_num, item.time_base_den)
                != (job.time_base_num, job.time_base_den)
            ):
                raise ValueError(
                    f"Pilot asset does not match the approved non-blind set: {item.asset_id}"
                )
            if item.index_sha256 is not None:
                index_path = paths.frame_indexes / f"{item.asset_id}.jsonl"
                if not index_path.is_file() or sha256_file(index_path) != item.index_sha256:
                    raise ValueError(f"Exact frame index changed for {item.asset_id}")
        return ids

    def validate_row(self, row: AnnotationRecord, seen_ids: set[str]) -> None:
        item = next((asset for asset in self.assets if asset.asset_id == row.asset_id), None)
        if item is None or row.source_work_id != item.source_work_id:
            raise ValueError("Annotation outside the assigned train assets")
        if (row.time_base_num, row.time_base_den) != (item.time_base_num, item.time_base_den):
            raise ValueError("Annotation time base differs from the assigned source")
        if (
            row.annotator_id != self.annotator_id
            or row.annotation_role != self.annotation_role
            or row.annotation_status not in {"IN_PROGRESS", "COMPLETE"}
            or row.annotation_version != self.annotation_version
            or row.frame_identity_version != self.frame_identity_version
        ):
            raise ValueError("Annotation annotator, role, state or version differs from the pilot")
        if not row.annotation_id.strip() or row.annotation_id in seen_ids:
            raise ValueError("Annotation ID is empty or duplicated")
        if self.pass_id is not None:
            prefix = f"{self.annotator_id}-{self.pass_id}-"
            legacy_pass1 = self.pass_id == FIRST_ROUND and row.annotation_id.startswith("manual-")
            if not legacy_pass1 and not row.annotation_id.startswith(prefix):
                raise ValueError("Annotation ID does not belong to the selected pass")
        if not row.evidence_notes.strip() or row.confidence is not None:
            raise ValueError("Pilot annotations require human evidence and null confidence")
        if row.boundary_type in {
            "FADE_IN",
            "FADE_OUT",
            "DISSOLVE",
            "WIPE",
            "OTHER_GRADUAL",
        } and (row.start_pts is None or row.end_pts is None):
            raise ValueError("Gradual annotations require both exact endpoints")
        seen_ids.add(row.annotation_id)
