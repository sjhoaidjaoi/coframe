"""Command line entry point for Phase 03.1.0 dataset preparation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coframe_evaluation.shot_dataset.annotations import (
    create_annotation_package,
    run_difference_check,
)
from coframe_evaluation.shot_dataset.discovery import discover
from coframe_evaluation.shot_dataset.download import (
    MAX_SINGLE_FILE_BYTES,
    MAX_TOTAL_DOWNLOAD_BYTES,
    download_public_sources,
    initial_acquisition_selection,
)
from coframe_evaluation.shot_dataset.frames import (
    benchmark_frame_navigation,
    build_all_frame_indexes,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.media import audit_media
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.registries import build_registries
from coframe_evaluation.shot_dataset.reporting import build_report_summary
from coframe_evaluation.shot_dataset.split import build_split, build_statistics
from coframe_evaluation.shot_dataset.synthetic import generate_synthetic
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coframe_evaluation.shot_dataset.two_pass import ReviewDecisions, run_two_pass_review
from coframe_evaluation.shot_dataset.validation import validate_dataset
from coframe_evaluation.shot_dataset.viewer import serve, smoke_test


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _paths(args: argparse.Namespace) -> DatasetPaths:
    return DatasetPaths.from_repo(Path(args.repo_root).resolve())


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _download_failed(result: dict[str, object]) -> bool:
    rows = result.get("rows")
    if not isinstance(rows, list):
        raise RuntimeError("Download result has no row list")
    return any(row.get("download_status") == "FAILED" for row in rows if isinstance(row, dict))


def _download_selection(args: argparse.Namespace, paths: DatasetPaths) -> set[str] | None:
    if args.all_reviewed:
        return None
    if args.asset_ids:
        return set(args.asset_ids)
    return initial_acquisition_selection(paths.repo_root)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CoShot Phase 03.1.0 lawful dataset preparation")
    parser.add_argument(
        "--repo-root",
        default=str(_repo_root()),
        help="CoFrame repository root",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("discover", help="Discover existing authorized and public sources")
    download = commands.add_parser("download", help="Acquire accepted public sources")
    download.add_argument("--max-total-gib", type=float, default=8.0)
    download.add_argument("--max-file-gib", type=float, default=1.0)
    download.add_argument("--timeout-seconds", type=int, default=60)
    download.add_argument("--retries", type=int, default=3)
    download.add_argument("--inter-source-delay-seconds", type=float, default=5.0)
    download.add_argument("--max-rate-limit-wait-seconds", type=int, default=60)
    download.add_argument(
        "--asset-id",
        action="append",
        dest="asset_ids",
        help="Acquire only this reviewed asset ID; may be repeated",
    )
    download.add_argument(
        "--all-reviewed",
        action="store_true",
        help="Attempt every reviewed ACCEPTED source instead of the initial batch",
    )
    audit = commands.add_parser("audit", help="Probe, decode, hash, and deduplicate media")
    audit.add_argument("--skip-perceptual", action="store_true")
    commands.add_parser("synthetic", help="Generate and verify 25 controlled videos")
    split = commands.add_parser("split", help="Create frozen source-grouped split")
    split.add_argument("--seed", type=int, default=20261203)
    commands.add_parser("annotations", help="Create work packets and contact sheets")
    commands.add_parser("frame-indexes", help="Build exact displayed-frame PTS indexes")
    benchmark = commands.add_parser("frame-benchmark", help="Benchmark exact frame navigation")
    benchmark.add_argument("--asset-id", action="append", required=True)
    benchmark.add_argument("--output", type=Path, required=True)
    commands.add_parser("registries", help="Write license and source registries")
    commands.add_parser("validate", help="Run the required dataset integrity checks")
    commands.add_parser("summary", help="Assemble the machine-readable summary")
    commands.add_parser("pipeline", help="Run all non-interactive preparation steps")
    diff = commands.add_parser("diff", help="Compare two completed JSONL annotations")
    diff.add_argument("--primary", type=Path, required=True)
    diff.add_argument("--secondary", type=Path, required=True)
    diff.add_argument("--output", type=Path, required=True)
    diff.add_argument("--hard-tolerance-ms", type=int, default=100)
    diff.add_argument("--gradual-iou", type=float, default=0.5)
    two_pass = commands.add_parser("two-pass-report", help="Compare two independent passes by A")
    two_pass.add_argument("--pass1-workpacket", type=Path, required=True)
    two_pass.add_argument("--pass2-workpacket", type=Path, required=True)
    two_pass.add_argument("--pass1", type=Path, action="append", required=True)
    two_pass.add_argument("--pass2", type=Path, action="append", default=[])
    two_pass.add_argument(
        "--confirm-all-reviewed",
        action="store_true",
        help="Confirm the same person independently covered all three assets in both passes",
    )
    two_pass.add_argument("--decisions", type=Path)
    two_pass.add_argument("--output", type=Path, required=True)
    viewer = commands.add_parser("serve", help="Run the loopback-only annotation helper")
    viewer.add_argument("--host", default="127.0.0.1")
    viewer.add_argument("--port", type=int, default=8765)
    viewer.add_argument("--pilot-workpacket", type=Path)
    commands.add_parser("viewer-smoke", help="Verify the loopback annotation helper")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    paths = _paths(args)
    try:
        if args.command == "discover":
            _, report = discover(paths)
            _print(report)
            return 0
        toolchain = MediaToolchain.load(paths.repo_root)
        if args.command == "download":
            download_result = download_public_sources(
                paths,
                toolchain,
                max_total_bytes=round(args.max_total_gib * 1024**3),
                max_file_bytes=round(args.max_file_gib * 1024**3),
                timeout_seconds=args.timeout_seconds,
                retries=args.retries,
                inter_source_delay_seconds=args.inter_source_delay_seconds,
                max_rate_limit_wait_seconds=args.max_rate_limit_wait_seconds,
                selected_asset_ids=_download_selection(args, paths),
            )
            _print({key: value for key, value in download_result.items() if key != "rows"})
            return 0 if not _download_failed(download_result) else 1
        if args.command == "audit":
            audit_result = audit_media(
                paths,
                toolchain,
                compute_perceptual_candidates=not args.skip_perceptual,
            )
            _print(audit_result)
            return 0 if audit_result["failed_count"] == 0 else 1
        if args.command == "synthetic":
            synthetic_result = generate_synthetic(paths, toolchain)
            _print(
                {
                    "synthetic_assets": len(synthetic_result.records),
                    "hard_cuts": sum(
                        bool(event.boundary_type == "HARD_CUT")
                        for record in synthetic_result.records
                        for event in record.events
                    ),
                    "status": "PASS",
                }
            )
            return 0
        if args.command == "split":
            split_result = build_split(paths, seed=args.seed)
            statistics = build_statistics(paths, split_result)
            _print(statistics.model_dump(mode="json"))
            return 0
        if args.command == "annotations":
            packet = create_annotation_package(paths, toolchain)
            _print(
                {
                    "items": len(packet.items),
                    "annotator_slots": packet.annotator_slots,
                    "completion_ratio": packet.completion_ratio,
                }
            )
            return 0
        if args.command == "frame-indexes":
            _print(build_all_frame_indexes(paths, toolchain))
            return 0
        if args.command == "frame-benchmark":
            result = benchmark_frame_navigation(paths, toolchain, args.asset_id)
            write_json(args.output, result)
            _print(result)
            return 0
        if args.command == "registries":
            _print(build_registries(paths))
            return 0
        if args.command == "validate":
            validation_report = validate_dataset(paths, toolchain)
            _print(validation_report.model_dump(mode="json"))
            return 0 if validation_report.status == "PASS" else 1
        if args.command == "summary":
            _print(build_report_summary(paths))
            return 0
        if args.command == "diff":
            difference_result = run_difference_check(
                paths,
                primary_path=args.primary,
                secondary_path=args.secondary,
                output_path=args.output,
                hard_tolerance_us=args.hard_tolerance_ms * 1000,
                gradual_iou_threshold=args.gradual_iou,
            )
            _print(
                {
                    key: value
                    for key, value in difference_result.items()
                    if key not in {"matches", "disagreements"}
                }
            )
            return 0 if difference_result["status"] == "PASS" else 1
        if args.command == "two-pass-report":
            result = run_two_pass_review(
                paths,
                packet1=PilotWorkpacket.model_validate(read_json(args.pass1_workpacket)),
                packet2=PilotWorkpacket.model_validate(read_json(args.pass2_workpacket)),
                pass1_files=args.pass1,
                pass2_files=args.pass2,
                confirmed=args.confirm_all_reviewed,
                decisions=ReviewDecisions.model_validate(read_json(args.decisions))
                if args.decisions is not None
                else None,
                output=args.output,
            )
            _print(result)
            return 0
        if args.command == "serve":
            pilot = (
                None
                if args.pilot_workpacket is None
                else PilotWorkpacket.model_validate(read_json(args.pilot_workpacket))
            )
            serve(paths, host=args.host, port=args.port, pilot=pilot)
            return 0
        if args.command == "viewer-smoke":
            result = smoke_test(paths)
            _print(result)
            return 0 if result["status"] == "PASS" else 1
        if args.command == "pipeline":
            _, discovery = discover(paths)
            download_result = download_public_sources(
                paths,
                toolchain,
                max_total_bytes=MAX_TOTAL_DOWNLOAD_BYTES,
                max_file_bytes=MAX_SINGLE_FILE_BYTES,
                selected_asset_ids=initial_acquisition_selection(paths.repo_root),
            )
            if _download_failed(download_result):
                raise RuntimeError("One or more reviewed public downloads failed")
            audit_result = audit_media(paths, toolchain)
            if audit_result["failed_count"]:
                raise RuntimeError("One or more media integrity checks failed")
            synthetic_result = generate_synthetic(paths, toolchain)
            split_result = build_split(paths)
            registries = build_registries(paths)
            statistics = build_statistics(paths, split_result)
            packet = create_annotation_package(paths, toolchain)
            frame_indexes = build_all_frame_indexes(paths, toolchain)
            validation_report = validate_dataset(paths, toolchain)
            summary = build_report_summary(paths)
            _print(
                {
                    "discovery": discovery,
                    "download": {
                        key: value for key, value in download_result.items() if key != "rows"
                    },
                    "audit": audit_result,
                    "synthetic": len(synthetic_result.records),
                    "statistics": statistics.model_dump(mode="json"),
                    "annotation_items": len(packet.items),
                    "frame_indexes": frame_indexes["asset_count"],
                    "registries": registries,
                    "validation": validation_report.model_dump(mode="json"),
                    "summary": summary,
                }
            )
            return 0 if validation_report.status == "PASS" else 1
    except Exception as exc:
        print(f"PHASE_03_1_0_ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
