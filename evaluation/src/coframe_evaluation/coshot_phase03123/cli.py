"""Command-line workflow for candidate-blind natural review."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from coframe_evaluation.coshot_phase03123.review import WORK, build, serve, smoke
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.single_annotator import (
    Assignment,
    PassPacket,
    compare_session,
    issue_pass,
    review_session,
    seal_pass,
)
from coframe_evaluation.shot_dataset.two_pass import ReviewDecisions


def _packet(root: Path, pass_id: str) -> PassPacket:
    return PassPacket.model_validate(read_json(root / f"{pass_id}-packet.json"))


def _progress(root: Path, path: Path, pass_id: str) -> set[str]:
    document = read_json(path)
    if (
        document.get("schema_version") != "coframe.review-progress/v1"
        or document.get("pass_id") != pass_id
        or document.get("annotator_id") != "ANNOTATOR_A"
        or document.get("all_assigned_assets_reviewed") is not True
    ):
        raise ValueError("Coverage progress is not a complete attestation for this pass")
    viewed = document.get("viewed_assets")
    if not isinstance(viewed, list) or any(not isinstance(item, str) for item in viewed):
        raise ValueError("Coverage progress has an invalid asset list")
    expected = {item.asset_id for item in _packet(root, pass_id).assignments}
    if set(viewed) != expected or len(viewed) != len(expected):
        raise ValueError("Coverage progress does not cover every assigned asset exactly once")
    return set(viewed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=WORK)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("build")
    serve_parser = commands.add_parser("serve")
    serve_parser.add_argument("pass_id", choices=("PASS1", "PASS2"))
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8766)
    seal_parser = commands.add_parser("seal")
    seal_parser.add_argument("pass_id", choices=("PASS1", "PASS2"))
    seal_parser.add_argument("export", type=Path)
    seal_parser.add_argument("progress", type=Path)
    commands.add_parser("issue-pass2")
    commands.add_parser("compare")
    commands.add_parser("smoke")
    review_parser = commands.add_parser("review")
    review_parser.add_argument("decisions", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.action == "build":
        result = build(root)
    elif args.action == "serve":
        serve(root, args.pass_id, args.host, args.port)
        return
    elif args.action == "seal":
        packet = _packet(root, args.pass_id)
        digest = seal_pass(
            root,
            packet,
            args.export.resolve(),
            {
                item.asset_id: root / "indexes" / f"{item.asset_id}.jsonl"
                for item in packet.assignments
            },
            full_review_attested=_progress(root, args.progress.resolve(), args.pass_id),
        )
        result = {"status": "SEALED", "pass_id": args.pass_id, "seal_sha256": digest}
    elif args.action == "issue-pass2":
        assignments = tuple(
            Assignment.model_validate(row) for row in read_json(root / "assignments.json")
        )
        packet = issue_pass(root, "PASS2", assignments)
        result = {
            "status": "PASS2_READY",
            "pass_id": packet.pass_id,
            "assignments": len(packet.assignments),
        }
    elif args.action == "compare":
        result = {"comparison_sha256": compare_session(root)}
    elif args.action == "smoke":
        result = smoke(root, "PASS1")
        write_json(root / "review-smoke.json", result)
    else:
        decisions = ReviewDecisions.model_validate(read_json(args.decisions))
        result = {"reference_state": review_session(root, decisions)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
