"""Stable repository and local-dataset locations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class DatasetPaths:
    repo_root: Path
    dataset_root: Path
    raw: Path
    raw_public: Path
    raw_self: Path
    synthetic: Path
    metadata: Path
    annotations: Path
    contact_sheets: Path
    frame_indexes: Path
    frame_previews: Path
    blind_labels: Path
    splits: Path
    evaluation: Path
    reports: Path
    manifest: Path
    public_incoming: Path

    @classmethod
    def from_repo(cls, repo_root: Path) -> DatasetPaths:
        repo = repo_root.resolve()
        root = repo / ".tools/phase-03-1-0-dataset"
        return cls(
            repo_root=repo,
            dataset_root=root,
            raw=root / "raw",
            raw_public=root / "raw/public",
            raw_self=root / "raw/self",
            synthetic=root / "synthetic",
            metadata=root / "metadata",
            annotations=root / "annotations",
            contact_sheets=root / "annotations/contact_sheets",
            frame_indexes=root / "annotations/frame_indexes",
            frame_previews=root / "annotations/frame_previews",
            blind_labels=root / "annotations/blind_labels",
            splits=root / "splits",
            evaluation=root / "evaluation",
            reports=root / "reports",
            manifest=root / "metadata/dataset_manifest.json",
            public_incoming=root / "raw/public/.incoming",
        )

    def ensure(self) -> None:
        for path in (
            self.raw,
            self.raw_public,
            self.raw_self,
            self.synthetic,
            self.metadata,
            self.annotations,
            self.contact_sheets,
            self.frame_indexes,
            self.frame_previews,
            self.blind_labels,
            self.splits,
            self.evaluation,
            self.reports,
            self.public_incoming,
        ):
            path.mkdir(parents=True, exist_ok=True)


SELF_AUTHORIZED_ROOT = Path(".tools/phase-02-1-real-acceptance-20261202-media/originals")
PUBLIC_EXISTING_ROOT = Path(".tools/phase-02-4-acceptance/public-test-media")
SELF_IMPORT_EVIDENCE = Path(".tools/phase-02-1-acceptance/02-real-import.json")
SELF_AUTH_MANIFEST = Path(".tools/phase-02-1-acceptance-run/authorization-granted-20261202.json")
PUBLIC_INVENTORY = Path(".tools/phase-02-4-acceptance/public-test-media/inventory.json")
FFMPEG_LOCK = Path("infra/toolchains/ffmpeg.lock.json")
PUBLIC_SOURCE_CANDIDATES = Path("evaluation/configs/shot_public_media_candidates.json")
INITIAL_ACQUISITION_SELECTION = Path("evaluation/configs/initial_acquisition_selection.json")
EVALUATION_CONFIG = Path("evaluation/configs/evaluation_config.yaml")
