"""Versioned local two-pass protocol for CoShot development sources."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from coframe_evaluation.shot_dataset.frames import FrameIndexRecord
from coframe_evaluation.shot_dataset.jsonio import (
    cache_file_lock,
    canonical_json,
    read_json,
    write_json,
)
from coframe_evaluation.shot_dataset.models import AnnotationRecord, StrictModel
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from coframe_evaluation.shot_dataset.two_pass import (
    MAX_PASS_BYTES,
    ReviewDecisions,
    _apply_review,
    compare_passes,
)
from coframe_evaluation.shot_dataset.viewer import validate_annotation_frames

PROTOCOL: Literal["SINGLE_ANNOTATOR_TWO_PASS"] = "SINGLE_ANNOTATOR_TWO_PASS"
PROVISIONAL = "AI_ASSISTED_PROVISIONAL"
PassID = Literal["PASS1", "PASS2"]
SECOND_ROUND: PassID = "PASS2"


class Assignment(StrictModel):
    asset_id: str = Field(pattern=r"^[a-z0-9-]{1,80}$")
    split: Literal["train", "validation"]
    source_work_id: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    index_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class PassPacket(StrictModel):
    schema_version: Literal["coframe.coshot-pass-packet/v1"] = "coframe.coshot-pass-packet/v1"
    protocol: Literal["SINGLE_ANNOTATOR_TWO_PASS"] = PROTOCOL
    annotator: Literal["ANNOTATOR_A"] = "ANNOTATOR_A"
    pass_id: PassID
    issued_at_utc: datetime
    assignments: tuple[Assignment, ...] = Field(min_length=1)


def _path(root: Path, pass_id: PassID, kind: str) -> Path:
    return root / f"{pass_id}-{kind}.json"


def issue_pass(root: Path, pass_id: PassID, assignments: tuple[Assignment, ...]) -> PassPacket:
    """The returned PASS2 packet contains scope and no earlier observations."""
    if len(assignments) != len({item.asset_id for item in assignments}):
        raise ValueError("Duplicate assignment")
    with cache_file_lock(root / ".session.lock"):
        if pass_id == SECOND_ROUND:
            first = _sealed(root, "PASS1")
            if first["packet"]["assignments"] != [item.model_dump() for item in assignments]:
                raise ValueError("PASS2 assignments differ from the sealed PASS1 scope")
        packet = PassPacket(
            pass_id=pass_id, assignments=assignments, issued_at_utc=datetime.now(UTC)
        )
        write_json(_path(root, pass_id, "packet"), packet.model_dump(mode="json"), overwrite=False)
        return packet


def _load_index(path: Path, assignment: Assignment) -> list[FrameIndexRecord]:
    if sha256_file(path) != assignment.index_sha256:
        raise ValueError(f"Index changed for {assignment.asset_id}")
    with path.open(encoding="utf-8") as stream:
        records = [FrameIndexRecord.model_validate_json(line) for line in stream if line.strip()]
    if (
        not records
        or any(
            row.asset_id != assignment.asset_id
            or row.source_sha256 != assignment.source_sha256
            or row.frame_index != index
            for index, row in enumerate(records)
        )
        or sha256_file(path) != assignment.index_sha256
    ):
        raise ValueError(f"Invalid exact frame index for {assignment.asset_id}")
    return records


def _check_row(
    row: AnnotationRecord, assignment: Assignment, index: list[FrameIndexRecord]
) -> None:
    if (
        row.annotator_id != "ANNOTATOR_A"
        or row.annotation_role != "PRIMARY"
        or row.asset_id != assignment.asset_id
        or row.source_work_id != assignment.source_work_id
        or row.annotation_status not in {"IN_PROGRESS", "COMPLETE"}
        or row.annotation_version != "shot-annotation/v1.1"
        or row.confidence is not None
        or not row.evidence_notes.strip()
    ):
        raise ValueError("Annotation differs from its human assignment")
    validate_annotation_frames(row, index)


def seal_pass(
    root: Path,
    packet: PassPacket,
    export: Path,
    indexes: dict[str, Path],
    *,
    full_review_attested: set[str],
) -> str:
    """Commit ordered, unmodified human input and the exact assignment in one file."""
    by_asset = {item.asset_id: item for item in packet.assignments}
    if full_review_attested != by_asset.keys() or indexes.keys() != by_asset.keys():
        raise ValueError("Record full viewing separately for every assigned asset")
    with cache_file_lock(root / ".session.lock"):
        recorded = PassPacket.model_validate(read_json(_path(root, packet.pass_id, "packet")))
        if packet != recorded:
            raise ValueError("Pass packet differs from the issued packet")
        if packet.pass_id == SECOND_ROUND:
            _sealed(root, "PASS1")
        with export.open("rb") as stream:
            raw = stream.read(MAX_PASS_BYTES + 1)
        if len(raw) > MAX_PASS_BYTES:
            raise ValueError("Pass export exceeds the size limit")
        text = raw.decode("utf-8")
        frames = {key: _load_index(indexes[key], item) for key, item in by_asset.items()}
        seen = set()
        sealed_at = datetime.now(UTC)
        for row in _rows(text):
            if (
                row.asset_id not in by_asset
                or row.annotation_id in seen
                or not row.annotation_id.startswith(f"ANNOTATOR_A-{packet.pass_id}-")
                or row.created_at_utc.utcoffset() is None
                or row.updated_at_utc.utcoffset() is None
                or not packet.issued_at_utc <= row.created_at_utc <= row.updated_at_utc <= sealed_at
            ):
                raise ValueError("Export row outside its issued pass")
            seen.add(row.annotation_id)
            _check_row(row, by_asset[row.asset_id], frames[row.asset_id])
        path = _path(root, packet.pass_id, "seal")
        payload = {
            "schema_version": "coframe.coshot-pass-seal/v1",
            "sealed_at_utc": sealed_at.isoformat(),
            "packet": packet.model_dump(mode="json"),
            "full_review_attested": sorted(full_review_attested),
            "original_export_utf8": text,
        }
        write_json(path, {"payload": payload, "sha256": _payload_digest(payload)}, overwrite=False)
        return sha256_file(path)


def _rows(export: str) -> list[AnnotationRecord]:
    return [
        AnnotationRecord.model_validate_json(line)
        for line in export.removeprefix("\ufeff").splitlines()
        if line.strip()
    ]


def _payload_digest(payload: object) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _sealed(root: Path, pass_id: PassID) -> dict[str, Any]:
    path = _path(root, pass_id, "seal")
    if not path.exists():
        raise ValueError(f"{pass_id} must be sealed first")
    envelope = read_json(path)
    result = envelope["payload"]
    if not isinstance(result, dict) or _payload_digest(result) != envelope["sha256"]:
        raise ValueError(f"{pass_id} seal has changed")
    return result


def compare_session(root: Path) -> str:
    with cache_file_lock(root / ".session.lock"):
        first, second = _sealed(root, "PASS1"), _sealed(root, "PASS2")
        items = compare_passes(
            _rows(first["original_export_utf8"]), _rows(second["original_export_utf8"])
        )
        path = root / "comparison.json"
        write_json(
            path,
            {
                "schema_version": "coframe.coshot-pass-comparison/v1",
                "protocol": PROTOCOL,
                "inter_annotator_agreement": "NOT_APPLICABLE",
                "pass1_sha256": sha256_file(_path(root, "PASS1", "seal")),
                "pass2_sha256": sha256_file(_path(root, "PASS2", "seal")),
                "review_items": items,
            },
            overwrite=False,
        )
        return sha256_file(path)


def review_session(root: Path, review: ReviewDecisions) -> str:
    """Retain original observations, reasons and revised records for each decision."""
    if review.reviewed_at_utc.utcoffset() != timedelta(0):
        raise ValueError("Review timestamp must be UTC")
    with cache_file_lock(root / ".session.lock"):
        path = root / "comparison.json"
        comparison = read_json(path)
        for pass_id in ("PASS1", "PASS2"):
            sealed = _sealed(root, pass_id)
            if sha256_file(_path(root, pass_id, "seal")) != comparison[f"{pass_id.lower()}_sha256"]:
                raise ValueError("Comparison does not bind the sealed inputs")
            if datetime.fromisoformat(sealed["sealed_at_utc"]) > review.reviewed_at_utc:
                raise ValueError("Review predates a sealed pass")
        items = comparison["review_items"]
        resolved, reference = _apply_review(review, sha256_file(path), items)
        pending = len(resolved) != len(items) or any(
            item["decision"] == "DEFER" or item["uncertainty_preserved"] for item in resolved
        )
        state = PROVISIONAL if pending else "SINGLE_ANNOTATOR_REVIEWED"
        # Each review is an immutable revision, including incomplete rounds.
        revision = root / "reviews" / f"{review.reviewed_at_utc.strftime('%Y%m%dT%H%M%S%f')}.json"
        write_json(
            revision,
            {
                "schema_version": "coframe.coshot-annotation-review/v1",
                "protocol": PROTOCOL,
                "reference_state": state,
                "review": review.model_dump(mode="json"),
                "resolved": resolved,
                "reference": [] if pending else reference,
            },
            overwrite=False,
        )
        return state


def main() -> None:
    parser = argparse.ArgumentParser(description="CoShot single-annotator session")
    parser.add_argument("--root", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    issue = commands.add_parser("issue")
    issue.add_argument("pass_id", choices=("PASS1", "PASS2"))
    issue.add_argument("assignments", type=Path)
    seal = commands.add_parser("seal")
    seal.add_argument("pass_id", choices=("PASS1", "PASS2"))
    seal.add_argument("export", type=Path)
    seal.add_argument("indexes", type=Path, help="Directory of <asset_id>.jsonl exact indexes")
    seal.add_argument("--viewed", nargs="+", required=True, help="Completely viewed asset IDs")
    commands.add_parser("compare")
    review = commands.add_parser("review")
    review.add_argument("decisions", type=Path)
    args = parser.parse_args()
    if args.action == "issue":
        assignments = tuple(Assignment.model_validate(row) for row in read_json(args.assignments))
        packet = issue_pass(args.root, args.pass_id, assignments)
        print(packet.model_dump_json(indent=2))
    elif args.action == "seal":
        packet = PassPacket.model_validate(read_json(_path(args.root, args.pass_id, "packet")))
        indexes = {
            item.asset_id: args.indexes / f"{item.asset_id}.jsonl" for item in packet.assignments
        }
        print(
            seal_pass(
                args.root, packet, args.export, indexes, full_review_attested=set(args.viewed)
            )
        )
    elif args.action == "compare":
        print(compare_session(args.root))
    else:
        decisions = ReviewDecisions.model_validate(read_json(args.decisions))
        print(json.dumps({"reference_state": review_session(args.root, decisions)}))


if __name__ == "__main__":
    main()
