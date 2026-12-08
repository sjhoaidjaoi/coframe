"""Build and verify the Phase 03.1.1.5 evidence archive."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / ".tools/phase-03-1-1-5-acceptance"
STAGE = BASE / "review-materials"
ARCHIVE = BASE / "phase-03-1-1-5-acceptance.zip"
DATASET = ROOT / "datasets/shot_detection/supplemental_validation"
REAL_RUN = ROOT / ".tools/phase-03-1-1-5-runs/p03115-real-c"
SYNTH_RUN = ROOT / ".tools/phase-03-1-1-5-runs/p03115-synth-b"


def _sanitize(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig")
    for prefix in (str(ROOT), ROOT.as_posix()):
        text = re.sub(re.escape(prefix), "<repo>", text, flags=re.IGNORECASE)
    text = re.sub(r"(?i)[a-z]:[\\/]users[\\/][^\\/\s]+", "<user-home>", text)
    return re.sub(
        r"(?i)((?:password|secret|api[_ -]?key|db_password)\s*[=:]\s*)[^\r\n ]+",
        r"\1<redacted>",
        text,
    )


def _copy(origin: Path, relative: str, *, sanitize: bool = False) -> None:
    target = STAGE / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if sanitize:
        target.write_text(_sanitize(origin), encoding="utf-8")
    else:
        shutil.copyfile(origin, target)


def _final_status() -> dict[str, str]:
    return {
        "PHASE_03_1_1_5_STATUS": "PASS_CANDIDATE",
        "PHASE_03_1_1_4_STATUS": "PARTIAL",
        "PHASE_03_1_1_3_STATUS": "PASS_CANDIDATE",
        "PHASE_03_1_1_2_STATUS": "PASS_CANDIDATE",
        "PHASE_03_1_1_1_STATUS": "PASS",
        "HISTORICAL_START_SNAPSHOT": "VERIFIED",
        "HISTORICAL_END_SNAPSHOT": "MISSING",
        "RETROSPECTIVE_HASH_COMPARISON": "PASS",
        "B3_RETROSPECTIVE_AUDIT": "PARTIAL",
        "GIT_START_SNAPSHOT": "PASS",
        "GIT_END_SNAPSHOT": "PASS",
        "GIT_CHANGE_AUDIT": "PASS",
        "DATASET_ACQUISITION": "PASS",
        "DATASET_LICENSE_AUDIT": "PASS",
        "SUPPLEMENTAL_VALIDATION": "PASS",
        "GROUND_TRUTH_VALIDATION": "PARTIAL",
        "NATURAL_HARD_CUT_COVERAGE": "PASS",
        "SYNTHETIC_VALIDATION": "PASS",
        "B4_IMPLEMENTATION": "PASS",
        "B4_TRAIN_EXPERIMENT": "PASS",
        "B4_VALIDATION": "PARTIAL",
        "B4_FUSION": "PASS",
        "B4_PTS_MAPPING": "PASS",
        "B4_REGRESSION": "PASS",
        "B4_EVIDENCE_PACKAGE": "PASS",
        "B1_IMPLEMENTATION": "PASS",
        "B2_IMPLEMENTATION": "PASS",
        "B3_IMPLEMENTATION": "PASS",
        "COSHOT_IMPLEMENTATION": "NOT_STARTED",
        "BLIND_TEST_SCORING": "NOT_RUN",
        "OWNER_MANUAL_ACCEPTANCE": "PENDING",
    }


def _dependency_evidence() -> str:
    tools = MediaToolchain.load(ROOT)
    return "\n".join(
        [
            "schema_version=coframe.phase03115-dependency-evidence/v1",
            "experiment_lock=evaluation/dependencies/shot-baselines-win-amd64.lock",
            f"experiment_lock_sha256={sha256_file(ROOT / 'evaluation/dependencies/shot-baselines-win-amd64.lock')}",
            "scenedetect==0.7.3",
            "opencv-python==5.1.0.95",
            "numpy==2.5.5",
            "scipy==1.18.1",
            f"installed_scenedetect={version('scenedetect')}",
            f"installed_opencv_python={version('opencv-python')}",
            f"installed_numpy={version('numpy')}",
            f"installed_scipy={version('scipy')}",
            f"python={platform.python_version()}",
            f"ffmpeg_version={tools.ffmpeg_version}",
            f"ffmpeg_sha256={tools.ffmpeg_sha256}",
            f"ffprobe_version={tools.ffprobe_version}",
            f"ffprobe_sha256={tools.ffprobe_sha256}",
            "project_lock=uv.lock",
            f"project_lock_sha256={sha256_file(ROOT / 'uv.lock')}",
            "cloud_or_gpu=NONE",
            "",
        ]
    )


def _dataset_markdown() -> str:
    assets = [
        json.loads(line)
        for line in (DATASET / "asset_manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    sources = [
        json.loads(line)
        for line in (DATASET / "source_manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    by_asset = {row["asset_id"]: row for row in sources}
    lines = [
        "# 补充验证数据来源",
        "",
        "共 10 个独立真实公开来源。视频本体不打包进验收 ZIP；来源、许可、哈希和处理脚本保留。",
        "",
        "| asset_id | 帧数 | 时基 | 许可 | 来源哈希 |",
        "| --- | ---: | --- | --- | --- |",
    ]
    for asset in assets:
        if asset["partition"] != "supplemental_validation":
            continue
        source = by_asset[asset["asset_id"]]
        lines.append(
            f"| `{asset['asset_id']}` | {asset['frame_count']} | "
            f"{asset['time_base_num']}/{asset['time_base_den']} | {source['license']} | "
            f"`{asset['local_sha256']}` |"
        )
    lines += [
        "",
        "## 检索但未采用的官方 SBD 数据",
        "",
        "- AutoShot / SHOT：仓库公开视频与标注，但源视频来自短视频平台，仓库 MIT 许可不足以证明媒体可重分发。",
        "- ClipShots：仓库公开标注，但视频来自 YouTube/微博，未建立足以纳入验收包的媒体授权链。",
        "",
        "两者均未进入本地评测清单。",
        "",
        "## 标注来源",
        "",
        "- 真实硬切与负窗：`AI_ASSISTED_PROVISIONAL`。逐秒接触表提出候选，随后审阅相邻精确原始帧；没有用 B1–B4 预测反向生成标签。",
        "- 合成硬切和渐变：`SYNTHETIC_KNOWN_BOUNDARY`，由 FFmpeg 构造并在编码后逐帧索引验证。",
        "",
    ]
    return "\n".join(lines)


def _checksums(stage: Path) -> dict[str, str]:
    checksums = stage / "SHA256SUMS.txt"
    files = {
        path.relative_to(stage).as_posix(): path
        for path in sorted(stage.rglob("*"))
        if path.is_file() and path != checksums
    }
    hashes = {name: sha256_file(path) for name, path in files.items()}
    checksums.write_text(
        "".join(f"{digest}  {name}\n" for name, digest in hashes.items()),
        encoding="utf-8",
    )
    return hashes


def main() -> int:
    if STAGE.exists():
        raise FileExistsError("Phase 03.1.1.5 review-materials already exists")
    STAGE.mkdir(parents=True)
    end = read_json(BASE / "end-worktree.json")
    diff = read_json(BASE / "worktree-diff.json")
    unexpected = read_json(BASE / "unexpected-changes.json")
    if end["phase"] != "end" or diff["status"] != "PASS" or unexpected["status"] != "PASS":
        raise ValueError("End snapshot or worktree audit is not passing")
    status = _final_status()
    write_json(BASE / "final-status.json", status)
    required = (
        "phase-report.md",
        "b3-retrospective-file-audit.json",
        "b3-retrospective-file-audit.md",
        "start-worktree.json",
        "end-worktree.json",
        "worktree-diff.json",
        "unexpected-changes.json",
        "git-audit.txt",
        "dataset-manifest.json",
        "asset-manifest.jsonl",
        "source-manifest.jsonl",
        "ground-truth-manifest.jsonl",
        "license-manifest.json",
        "original-validation-results.json",
        "supplemental-validation-results.json",
        "synthetic-validation-results.json",
        "algorithm-config.yaml",
        "parameter-search.json",
        "train-experiment.json",
        "validation-experiment.json",
        "b1-b2-b3-b4-comparison.json",
        "per-asset-results.jsonl",
        "failure-cases.md",
        "performance-report.md",
        "performance-raw.json",
        "ablation-results.json",
        "unit-tests.log",
        "regression-tests.log",
        "dependency-lock-evidence.txt",
        "changed-files.txt",
        "SHA256SUMS.txt",
        "final-status.json",
    )
    source_files = [
        row["relative_path"]
        for row in diff["categories"]["authorized_phase_change"]
        if row["status"] in {"ADDED", "MODIFIED"}
    ]
    for relative in source_files:
        _copy(ROOT / relative, f"source/{relative}")
    _copy(
        ROOT / "docs/acceptance/phase-03-1-1-5-report.md",
        "phase-report.md",
    )
    shutil.copyfile(
        ROOT / "docs/acceptance/phase-03-1-1-5-report.md",
        BASE / "phase-report.md",
    )
    shutil.copyfile(
        ROOT / "evaluation/configs/b4_evidence_fusion.yaml",
        BASE / "algorithm-config.yaml",
    )
    for name in (
        "b3-retrospective-file-audit.json",
        "b3-retrospective-file-audit.md",
        "start-worktree.json",
        "end-worktree.json",
        "worktree-diff.json",
        "unexpected-changes.json",
        "git-audit.txt",
        "original-validation-results.json",
        "supplemental-validation-results.json",
        "synthetic-validation-results.json",
        "algorithm-config.yaml",
        "parameter-search.json",
        "train-experiment.json",
        "validation-experiment.json",
        "b1-b2-b3-b4-comparison.json",
        "per-asset-results.jsonl",
        "failure-cases.md",
        "performance-report.md",
        "performance-raw.json",
        "ablation-results.json",
        "unit-tests.log",
        "regression-tests.log",
        "final-status.json",
        "check-summary.json",
    ):
        _copy(BASE / name, name, sanitize=name.endswith(".log"))
    for source_name, target_name in (
        ("dataset_manifest.json", "dataset-manifest.json"),
        ("asset_manifest.jsonl", "asset-manifest.jsonl"),
        ("source_manifest.jsonl", "source-manifest.jsonl"),
        ("ground_truth_manifest.jsonl", "ground-truth-manifest.jsonl"),
        ("license_manifest.json", "license-manifest.json"),
    ):
        _copy(DATASET / source_name, target_name)
    _copy(
        ROOT / "docs/algorithms/phase-03/phase-03-1-1-b4-report.md",
        "b4-algorithm-report.md",
    )
    (STAGE / "dataset-source-report.md").write_text(_dataset_markdown(), encoding="utf-8")
    dependency_text = _dependency_evidence()
    (STAGE / "dependency-lock-evidence.txt").write_text(dependency_text, encoding="utf-8")
    (BASE / "dependency-lock-evidence.txt").write_text(dependency_text, encoding="utf-8")
    for run, label in ((REAL_RUN, "runs/real"), (SYNTH_RUN, "runs/synthetic")):
        for path in sorted(run.glob("*")):
            if path.is_file():
                _copy(path, f"{label}/{path.name}", sanitize=path.suffix == ".json")
    for path in sorted((DATASET / "candidate_reviews").glob("*.jpg")):
        _copy(path, f"review/candidate_reviews/{path.name}")
    for path in sorted((DATASET / "exact_boundary_reviews").glob("*.jpg")):
        _copy(path, f"review/exact_boundary_reviews/{path.name}")
    changed = [row for row in diff["changes"] if row["classification"] != "unexpected"]
    changed_text = "".join(
        f"{row['end_sha256']}  {row['relative_path']}\n"
        for row in changed
        if row["end_sha256"] is not None
    )
    (BASE / "changed-files.txt").write_text(changed_text, encoding="utf-8")
    _copy(BASE / "changed-files.txt", "changed-files.txt")
    _copy(BASE / "dependency-lock-evidence.txt", "dependency-lock-evidence.txt")
    for name in (item for item in required if item != "SHA256SUMS.txt"):
        if not (STAGE / name).is_file():
            raise FileNotFoundError(f"Missing required acceptance material: {name}")
    hashes = _checksums(STAGE)
    if not (STAGE / "SHA256SUMS.txt").is_file():
        raise FileNotFoundError("Missing required acceptance material: SHA256SUMS.txt")
    shutil.copyfile(STAGE / "SHA256SUMS.txt", BASE / "SHA256SUMS.txt")
    temporary = ARCHIVE.with_suffix(".zip.part")
    if temporary.exists():
        raise FileExistsError(temporary)
    with ZipFile(temporary, "x", ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in sorted(
            (item.relative_to(STAGE).as_posix(), item)
            for item in STAGE.rglob("*")
            if item.is_file() and item.name != "SHA256SUMS.txt"
        ):
            archive.write(path, name)
        archive.write(STAGE / "SHA256SUMS.txt", "SHA256SUMS.txt")
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("Acceptance ZIP CRC failed")
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Acceptance ZIP contains duplicate members")
        expected_names = set(hashes) | {"SHA256SUMS.txt"}
        if set(names) != expected_names:
            raise ValueError("Acceptance ZIP file list differs from checksum manifest")
        for line in archive.read("SHA256SUMS.txt").decode("utf-8").splitlines():
            digest, name = line.split("  ", 1)
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Acceptance ZIP member hash mismatch: {name}")
    temporary.replace(ARCHIVE)
    verification = {
        "schema_version": "coframe.phase03115-archive-verification/v1",
        "crc": "PASS",
        "file_list": "PASS",
        "sha256_entries_verified": len(hashes),
        "archive_sha256": sha256_file(ARCHIVE),
        "archive_bytes": ARCHIVE.stat().st_size,
    }
    write_json(BASE / "archive-verification.json", verification)
    print(ARCHIVE)
    print(json.dumps(verification, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileExistsError, FileNotFoundError, OSError, ValueError) as exc:
        print(f"PACKAGING_FAILED ({type(exc).__name__}): {exc}", file=__import__("sys").stderr)
        raise SystemExit(1) from exc
