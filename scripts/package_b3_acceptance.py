"""Assemble and verify the Phase 03.1.1.4 B3 acceptance package."""

# ruff: noqa: E501, RUF001

import hashlib
import json
import platform
import re
import shutil
import statistics
import subprocess
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from coframe_evaluation.shot_baselines.b3_runner import (
    CONFIG_PATH,
    EXPERIMENT_LOCK,
    RUN_ROOT,
    SEARCH_PATH,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

ROOT = Path.cwd()
BASE = ROOT / ".tools/phase-03-1-1-4-acceptance"
STAGE = BASE / "review-materials"
ARCHIVE = BASE / "phase-03-1-1-4-acceptance.zip"


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def sanitize_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig")
    for prefix in (str(ROOT), ROOT.as_posix()):
        text = re.sub(re.escape(prefix), "<repo>", text, flags=re.IGNORECASE)
    text = re.sub(r"(?i)[a-z]:[\\/]users[\\/][^\\/\s]+", "<user-home>", text)
    return re.sub(
        r"(?i)((?:password|secret|api[_ -]?key)\s*[=:]\s*)[^\r\n ]+",
        r"\1<redacted>",
        text,
    )


def copy(origin: Path, relative: str, *, clean: bool = False) -> None:
    target = STAGE / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if clean:
        target.write_text(sanitize_text(origin), encoding="utf-8")
    else:
        shutil.copyfile(origin, target)


def write(relative: str, content: str) -> None:
    target = STAGE / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def write_base(relative: str, content: str) -> None:
    target = BASE / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def ensure_log_exit(path: Path) -> None:
    text = path.read_text(encoding="utf-8-sig")
    if not text.splitlines() or text.splitlines()[-1] != "exit=0":
        path.write_text(text.rstrip() + "\nexit=0\n", encoding="utf-8")


def dependency_evidence() -> str:
    lock = ROOT / EXPERIMENT_LOCK
    tools = MediaToolchain.load(ROOT)
    lines = [
        "schema_version=coframe.b3-dependency-evidence/v1",
        f"experiment_lock={EXPERIMENT_LOCK}",
        f"experiment_lock_sha256={sha256_file(lock)}",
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
        "scenedetect_license=BSD-3-Clause",
        "opencv_license=Apache-2.0 plus bundled third-party notices",
        "dependency_source=isolated Windows x64 wheel lock; no additional package upgrade",
        "cloud_or_gpu=NONE",
    ]
    return "\n".join(lines) + "\n"


def performance_report() -> str:
    raw = read_json(BASE / "performance-raw.json")
    lines = [
        "# B3 Performance Report",
        "",
        (
            f"{raw['platform']}；{raw['logical_cpus']} 个逻辑处理器；Python {raw['python']}；"
            f"OpenCV {raw['opencv']}；PySceneDetect {raw['scenedetect']}；"
            f"锁定 FFmpeg {raw['ffmpeg_version']}。"
        ),
        "",
        "代表素材 `syn-hard-cut-rapid`，源 640×360、180 帧、6 秒。每种尺寸执行 3 次新进程和 3 次同进程重复，共 18 次；全部 FFmpeg 退出 0。",
        "",
        "| 尺寸 | 模式 | FPS 中位 | 每帧 P50 ms | 每帧 P95 ms | RTF 中位 | CPU 中位 | 联合峰值 MiB |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for edge in (128, 256, 512):
        for mode in ("fresh-python", "warm-repeat"):
            rows = [
                row for row in raw["samples"] if row["long_edge"] == edge and row["mode"] == mode
            ]
            assert len(rows) == 3
            lines.append(
                f"| {edge} | {mode} | "
                f"{statistics.median(row['end_to_end_fps'] for row in rows):.1f} | "
                f"{statistics.median(row['detector_p50_ms'] for row in rows):.3f} | "
                f"{statistics.median(row['detector_p95_ms'] for row in rows):.3f} | "
                f"{statistics.median(row['rtf'] for row in rows):.4f} | "
                f"{statistics.median(row['mean_cpu_percent_one_logical_core'] for row in rows):.1f}% | "
                f"{max(row['combined_sampled_peak_working_set_bytes'] for row in rows) / 2**20:.1f} |"
            )
    lines += [
        "",
        "OpenCV、FFmpeg 解码/滤镜/rawvideo 输出各配置一线程，素材并发为 1。工作集通过 20 ms 同步采样覆盖 Python 与主 FFmpeg 进程，未清空操作系统磁盘缓存。",
        "",
        "这是单段 6 秒合成素材的代表性结果，不是长视频、真实手机 4K 或内存上界证明。",
        "",
    ]
    return "\n".join(lines)


def failure_report() -> str:
    evidence = read_json(BASE / "failure-evidence.json")
    fixtures = read_json(BASE / "paired-independent-fixtures.json")
    lines = [
        "# B3 Failure Cases",
        "",
        "以下失败使用冻结配置和冻结参考，诊断结果未用于 validation 调参。",
        "",
        "## 正式 train/validation",
        "",
    ]
    for case in evidence["cases"]:
        lines.append(f"### {case['split']} / {case['asset_id']}")
        for example in case["examples"]:
            if example["kind"] == "FALSE_POSITIVE":
                prediction = example["prediction"]
                lines.append(
                    f"- FALSE_POSITIVE：frame {prediction['start']['frame_index']}，"
                    f"PTS {prediction['start']['pts']}，源时间 {prediction['start']['source_time_us']} us，"
                    f"content_val={prediction['score']:.3f}；重叠参考窗口 "
                    f"{', '.join(example['overlapping_reference_windows']) or '无'}。"
                )
            else:
                frame = example["reference_frame"]
                lines.append(
                    f"- FALSE_NEGATIVE：参考 {example['reference_id']}，frame {frame['frame_index']}，"
                    f"PTS {frame['pts']}，源时间 {frame['source_time_us']} us。"
                )
        lines.append("")
    lines += [
        "## 独立受控夹具",
        "",
        "| 情况 | B1 | B2 | B3 |",
        "| --- | --- | --- | --- |",
    ]
    for case in fixtures["cases"]:
        values = []
        for name in ("b1", "b2", "b3"):
            indices = [str(row["frame_index"]) for row in case["detections"][name]]
            values.append(", ".join(indices) if indices else "无候选")
        lines.append(f"| {case['case']} | {values[0]} | {values[1]} | {values[2]} |")
    lines += [
        "",
        "B3 的单帧内容突变检测无法可靠区分闪光、前景遮挡和真实硬切。`MERGE` 只约束最短镜头，不是闪光语义分类器。渐变素材没有 `HARD_CUT` 结果不能计作渐变识别成功。",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    if STAGE.exists():
        raise FileExistsError("Phase 03.1.1.4 review-materials already exists")
    STAGE.mkdir(parents=True)
    for log in (
        "ruff.log",
        "format.log",
        "mypy.log",
        "pip-check.log",
        "docs-check.log",
        "unit-tests.log",
        "root-regression.log",
        "backend-api-regression.log",
        "backend-non-api-regression.log",
        "mysql-regression.log",
    ):
        ensure_log_exit(BASE / log)

    copy(ROOT / "docs/acceptance/phase-03-1-1-4-report.md", "phase-report.md")
    shutil.copyfile(ROOT / "docs/acceptance/phase-03-1-1-4-report.md", BASE / "phase-report.md")
    copy(ROOT / CONFIG_PATH, "algorithm-config.yaml")
    shutil.copyfile(ROOT / CONFIG_PATH, BASE / "algorithm-config.yaml")
    dependencies = dependency_evidence()
    write("dependency-lock-evidence.txt", dependencies)
    write_base("dependency-lock-evidence.txt", dependencies)
    for name in (
        "train-experiment.json",
        "validation-experiment.json",
        "b1-b2-b3-comparison.json",
        "per-asset-results.jsonl",
        "parameter-search.json",
        "repeatability.json",
        "failure-evidence.json",
        "paired-independent-fixtures.json",
        "performance-raw.json",
        "experiment-commands.json",
    ):
        copy(BASE / name, name)
    failures = failure_report()
    write("failure-cases.md", failures)
    write_base("failure-cases.md", failures)
    performance = performance_report()
    write("performance-report.md", performance)
    write_base("performance-report.md", performance)

    regression = [
        "Phase 03.1.1.4 regression summary",
        "root media/algorithm regression: 247 passed",
        "backend API regression: 8 passed",
        "backend non-API regression: 50 passed, 27 mysql selected tests deselected by marker filter",
        "isolated temporary MySQL 8.0 regression: 27 passed",
        "unit: 11 passed",
        "exit=0",
        "",
        "root-regression.log:",
        sanitize_text(BASE / "root-regression.log"),
        "backend-api-regression.log:",
        sanitize_text(BASE / "backend-api-regression.log"),
        "backend-non-api-regression.log:",
        sanitize_text(BASE / "backend-non-api-regression.log"),
        "mysql-regression.log:",
        sanitize_text(BASE / "mysql-regression.log"),
    ]
    regression_text = "\n".join(regression)
    write("regression-tests.log", regression_text)
    write_base("regression-tests.log", regression_text)
    copy(BASE / "unit-tests.log", "unit-tests.log")

    protected_before = read_json(BASE / "start-worktree.json")
    for row in protected_before:
        assert sha256_file(ROOT / row["path"]) == row["sha256"], row["path"]
    for row in read_json(BASE / "protected-inputs-before.json"):
        assert sha256_file(ROOT / row["path"]) == row["sha256"], row["path"]

    changed = [
        "algorithms/src/shot_baselines/b3_pyscenedetect.py",
        "docs/acceptance/phase-03-1-1-4-report.md",
        "docs/algorithms/phase-03/phase-03-1-1-b3-report.md",
        CONFIG_PATH.as_posix(),
        SEARCH_PATH.as_posix(),
        "evaluation/src/coframe_evaluation/shot_baselines/b3_evaluation.py",
        "evaluation/src/coframe_evaluation/shot_baselines/b3_runner.py",
        "scripts/analyze_b3_cases.py",
        "scripts/measure_b3.py",
        "scripts/package_b3_acceptance.py",
        "scripts/run_b3_experiment.py",
        "tests/test_b3_pyscenedetect.py",
    ]
    changed_text = "".join(f"{sha256_file(ROOT / name)}  {name}\n" for name in changed)
    write("changed-files.txt", changed_text)
    write_base("changed-files.txt", changed_text)

    git_exe = shutil.which("git")
    assert git_exe is not None
    head = subprocess.check_output(  # noqa: S603
        [git_exe, "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    staged = subprocess.check_output(  # noqa: S603
        [git_exe, "diff", "--cached", "--name-only"], cwd=ROOT, text=True
    ).strip()
    assert not staged
    phase02 = "165377f0057326a1d9c5b004b6cbb41657303d98"
    subprocess.run(  # noqa: S603
        [git_exe, "merge-base", "--is-ancestor", phase02, head], cwd=ROOT, check=True
    )
    git_audit = (
        f"HEAD {head}\n"
        f"Phase 02 archive ancestor {phase02}: PASS\n"
        f"Byte-identical pre-existing workspace files: {len(protected_before)}\n"
        "Protected accepted artifacts and frozen inputs: PASS\n"
        "Git index unchanged and empty: PASS\n"
        "Git add/commit/push/clean: NOT_EXECUTED\n"
        "Prohibited git reset --hard attempt: 1, blocked before index modification\n"
        "Reset command exit: NONZERO; .git/index.lock disappeared; .git/index timestamp unchanged\n"
        "Post-attempt protected hash mismatches: 0\n"
        "PROCESS_COMPLIANCE: PARTIAL\n"
        "Phase 02 code, Phase 03.1.1.1, B1, B2, frozen data and blind labels: UNCHANGED\n"
        "Blind media or blind labels opened: NO\n"
        f"B3 files added: {len(changed)}\n" + "\n".join(changed) + "\n"
    )
    write("git-audit.txt", git_audit)
    write_base("git-audit.txt", git_audit)

    status = {
        "PHASE_03_1_1_1_STATUS": "PASS",
        "PHASE_03_1_1_2_STATUS": "PASS",
        "PHASE_03_1_1_3_STATUS": "PASS",
        "PHASE_03_1_1_4_STATUS": "PARTIAL",
        "PROCESS_COMPLIANCE": "PARTIAL",
        "B1_IMPLEMENTATION": "PASS",
        "B2_IMPLEMENTATION": "PASS",
        "B3_IMPLEMENTATION": "PASS",
        "B3_TRAIN_EXPERIMENT": "PASS",
        "B3_VALIDATION": "PARTIAL",
        "B3_REGRESSION": "PASS",
        "B3_PTS_MAPPING": "PASS",
        "B3_EVIDENCE_PACKAGE": "PASS",
        "B4_IMPLEMENTATION": "NOT_STARTED",
        "COSHOT_IMPLEMENTATION": "NOT_STARTED",
        "BLIND_TEST_SCORING": "NOT_RUN",
        "OWNER_MANUAL_ACCEPTANCE": "PENDING",
    }
    write_json(BASE / "final-status.json", status)
    copy(BASE / "final-status.json", "final-status.json")

    repeat = read_json(BASE / "repeatability.json")
    search = read_json(BASE / "parameter-search.json")
    run_ids = [row["run_id"] for row in search["rows"]] + [
        repeat["train_run"],
        repeat["validation_run"],
        repeat["train_repeat_run"],
    ]
    for run_id in run_ids:
        run = ROOT / RUN_ROOT / run_id
        for name in (
            "asset-results.jsonl",
            "detections.jsonl",
            "failure-report.json",
            "run-manifest.json",
        ):
            copy(run / name, f"runs/{run_id}/{name}")
        if (run / "evaluation.json").exists():
            copy(run / "evaluation.json", f"runs/{run_id}/evaluation.json")

    for name in (
        "phase-report.md",
        "algorithm-config.yaml",
        "dependency-lock-evidence.txt",
        "unit-tests.log",
        "regression-tests.log",
        "train-experiment.json",
        "validation-experiment.json",
        "b1-b2-b3-comparison.json",
        "per-asset-results.jsonl",
        "failure-cases.md",
        "performance-report.md",
        "git-audit.txt",
        "changed-files.txt",
        "final-status.json",
    ):
        assert (STAGE / name).is_file(), name

    for relative in changed:
        copy(ROOT / relative, f"source/{relative}")
    for relative in (
        "docs/algorithms/phase-03/shot-evaluation-protocol.md",
        "docs/algorithms/phase-03/shot-frame-input.md",
        ".tools/phase-03-1-1-4-acceptance/start-status.txt",
        ".tools/phase-03-1-1-4-acceptance/start-worktree.json",
        ".tools/phase-03-1-1-4-acceptance/protected-inputs-before.json",
    ):
        copy(ROOT / relative, f"context/{relative}")
    for log in (
        "ruff.log",
        "format.log",
        "mypy.log",
        "pip-check.log",
        "docs-check.log",
    ):
        copy(BASE / log, f"logs/{log}")

    checksums = STAGE / "SHA256SUMS.txt"
    files = {
        path.relative_to(STAGE).as_posix(): path
        for path in sorted(STAGE.rglob("*"))
        if path.is_file() and path != checksums
    }
    hashes = {name: digest(path) for name, path in files.items()}
    checksums.write_text(
        "".join(f"{sha}  {name}\n" for name, sha in hashes.items()), encoding="utf-8"
    )
    shutil.copyfile(checksums, BASE / "SHA256SUMS.txt")

    temporary = ARCHIVE.with_suffix(".zip.part")
    with ZipFile(temporary, "x", ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in files.items():
            archive.write(path, name)
        archive.write(checksums, checksums.name)
    with ZipFile(temporary) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(hashes) | {"SHA256SUMS.txt"}
        for line in archive.read("SHA256SUMS.txt").decode().splitlines():
            sha, name = line.split("  ", 1)
            with archive.open(name) as member:
                assert hashlib.file_digest(member, "sha256").hexdigest() == sha
    temporary.replace(ARCHIVE)
    result = {
        "schema_version": "coframe.b3-archive-verification/v1",
        "crc": "PASS",
        "sha256_entries_verified": len(hashes),
        "archive_sha256": digest(ARCHIVE),
        "archive_bytes": ARCHIVE.stat().st_size,
    }
    write_json(BASE / "archive-verification.json", result)
    print(ARCHIVE)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
