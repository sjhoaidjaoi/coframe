"""Command-line entry point for Phase 03.1.1.1 offline input checks."""

import argparse
import sys
from pathlib import Path

from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, ToolchainError

from .batch import BatchConfig, run_batch
from .decode import DecodeSettings
from .inputs import DEVELOPMENT_SPLITS, Dataset, InputError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="CoFrame repository root")
    parser.add_argument("--split", choices=sorted(DEVELOPMENT_SPLITS), action="append")
    parser.add_argument("--asset", action="append", help="Check one asset ID. Repeat for a batch.")
    parser.add_argument("--allow-public", action="store_true", help="Include accepted public media")
    parser.add_argument("--run-id", help="New directory name under .tools/shot-baseline-runs")
    parser.add_argument("--long-edge", type=int, default=256)
    parser.add_argument("--timeout-seconds", type=int, default=120, help="Deadline per media child")
    parser.add_argument("--threads", type=int, default=1, help="FFmpeg decoding/filter threads")
    args = parser.parse_args()
    try:
        config = BatchConfig(
            frozenset(args.split or ["train"]),
            args.allow_public,
            DecodeSettings(args.long_edge, args.timeout_seconds, args.threads),
        )
        dataset = Dataset(DatasetPaths.from_repo(args.repo))
        tools = MediaToolchain.load(dataset.paths.repo_root)
        output, succeeded = run_batch(dataset, tools, config, args.asset or [], run_id=args.run_id)
    except InputError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (ValueError, ToolchainError, OSError) as exc:
        print(f"INPUT_SETUP_ERROR ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(output.relative_to(dataset.paths.repo_root).as_posix())
    return 0 if succeeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
