"""Package the slim R00.2-R1 owner review ZIP.

Includes ONLY: source changed/added in this round, the tests, the R1 documents,
key evidence (JSON + logs + UI screenshots) and the necessary rendered MP4s.

Excludes: node_modules, environment files, secrets, the full FreeCut upstream,
the isolated workspace media (43 MB source media), temporary debug helpers and
every file that was not touched by R00.2-R1.
"""
import hashlib
import json
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT_DIR = REPO / ".tools" / "r00.2-r1" / "owner-review-package"
OUT_DIR.mkdir(parents=True, exist_ok=True)
ZIP_PATH = OUT_DIR / "CoFrame-R00.2-R1-review.zip"
INDEX_PATH = OUT_DIR / "R00.2-R1-REVIEW-INDEX.md"

SOURCE_FILES = [
    # new modules
    "workbench/src/edit-state-hash.mjs",
    "workbench/src/idempotency.mjs",
    "workbench/src/journal.mjs",
    # modified modules
    "workbench/src/state-store.mjs",
    "workbench/src/executor.mjs",
    "workbench/src/command-schema.mjs",
    "workbench/src/workspace.mjs",
    "workbench/bin/coframe-edit.mjs",
    "workbench/package.json",
    # tests (new + modified)
    "workbench/tests/helpers/workspace.mjs",
    "workbench/tests/idempotency.test.mjs",
    "workbench/tests/edit-state-hash.test.mjs",
    "workbench/tests/sidecar-recovery.test.mjs",
    "workbench/tests/journal.test.mjs",
    "workbench/tests/integration-r1.test.mjs",
    "workbench/tests/concurrency.test.mjs",
    "workbench/tests/fault-injection.test.mjs",
    "workbench/tests/state-store.test.mjs",
    "workbench/tests/integration-six-ops.test.mjs",
    # scripts
    "scripts/r00_2_r1/render_change_verification.mjs",
    "scripts/r00_2_r1/export_render_path_probe.mjs",
    # documents
    "docs/coframe-v2/acceptance/R00.2-R1-acceptance.md",
    "docs/coframe-v2/acceptance/R00.2-R1-idempotency-design.md",
    "docs/coframe-v2/acceptance/R00.2-R1-edit-state-hash-design.md",
    "docs/coframe-v2/acceptance/R00.2-R1-commit-recovery-architecture.md",
    "docs/coframe-v2/acceptance/R00.2-R1-p1-classification.md",
    "docs/coframe-v2/acceptance/R00.2-R1-status.json",
    "docs/agent/CURRENT_STATE.md",
    "docs/agent/HANDOFF.md",
    "docs/agent/TASKS.md",
]

EVIDENCE_FILES = [
    ".tools/r00.2-r1/evidence/render-change-verification.json",
    ".tools/r00.2-r1/evidence/export-render-path.json",
    ".tools/r00.2-r1/evidence/before-project.json",
    ".tools/r00.2-r1/evidence/after-project.json",
    ".tools/r00.2-r1/logs-workbench-tests.txt",
    ".tools/r00.2-r1/logs-workbench-per-file.txt",
    ".tools/r00.2-r1/logs-freecut-targeted-tests.log",
    ".tools/r00.2-r1/logs-model-isolation.txt",
    ".tools/r00.2-r1/logs-render-run.txt",
    ".tools/r00.2-r1/logs-renderpath-probe.txt",
    ".tools/r00.2-r1/ui/before-01-editor.png",
    ".tools/r00.2-r1/ui/after-01-editor.png",
    ".tools/r00.2-r1/ui/after-02-manual-split.png",
    ".tools/r00.2-r1/ui/after-03-reopened.png",
    ".tools/r00.2-r1/ui/renderpath-probe-export.png",
]

ARTIFACT_FILES = [
    ".tools/r00.2-r1/artifacts/r1-before.mp4",
    ".tools/r00.2-r1/artifacts/r1-after-commands.mp4",
    ".tools/r00.2-r1/artifacts/r1-after-manual.mp4",
    ".tools/r00.2-r1/artifacts/r1-renderpath-probe.mp4",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    groups = [
        ("source-and-docs", SOURCE_FILES),
        ("evidence", EVIDENCE_FILES),
        ("artifacts", ARTIFACT_FILES),
    ]
    missing = []
    entries = []
    for group, files in groups:
        for relative in files:
            absolute = REPO / relative
            if not absolute.exists():
                missing.append(relative)
                continue
            entries.append((group, relative, absolute))

    if missing:
        raise SystemExit(f"missing files, refusing to build a partial package: {missing}")

    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as archive:
        for group, relative, absolute in entries:
            archive.write(absolute, arcname=f"{group}/{relative}")

    rows = []
    for group, relative, absolute in entries:
        rows.append(
            {
                "group": group,
                "path": relative,
                "bytes": absolute.stat().st_size,
                "sha256": sha256(absolute),
            }
        )

    zip_bytes = ZIP_PATH.stat().st_size
    zip_sha = sha256(ZIP_PATH)

    lines = [
        "# CoFrame R00.2-R1 精简审核包索引",
        "",
        "本包只包含 R00.2-R1 本轮**修改/新增**的源码、测试、文档、关键证据与必要成片。",
        "",
        "## 排除内容",
        "",
        "- `node_modules`、环境变量文件、API Key、密码、私钥",
        "- 完整 FreeCut 上游仓库（`.tools/freecut-upstream`）",
        "- 隔离工作区中的源媒体（`.tools/r00.2-r1/workspace`，约 43 MB）",
        "- 临时调试脚本（`.tools/r00.2-r1/tmp`）",
        "- 本轮未修改的任何文件",
        "",
        "## 文件清单",
        "",
        "| 分组 | 相对路径 | 字节 | SHA256 |",
        "| --- | --- | ---: | --- |",
    ]
    for row in rows:
        lines.append(f"| `{row['group']}` | `{row['path']}` | {row['bytes']} | `{row['sha256']}` |")

    lines += [
        "",
        "## ZIP 校验",
        "",
        "| ZIP | 字节 | SHA256 |",
        "| --- | ---: | --- |",
        f"| `CoFrame-R00.2-R1-review.zip` | {zip_bytes} | `{zip_sha}` |",
        "",
        "## 说明",
        "",
        "- 本包不改变任何阶段状态；`R00_2_STAGE_STATUS` 仍为 `IN_PROGRESS_NOT_PASS`。",
        "- 本轮未执行 commit / push / reset / clean / stash。",
        "- 阶段结论只能由负责人书面确认。",
        "",
    ]
    INDEX_PATH.write_text("\n".join(lines), encoding="utf-8")

    print(
        json.dumps(
            {
                "zip": str(ZIP_PATH),
                "bytes": zip_bytes,
                "sha256": zip_sha,
                "entries": len(rows),
                "index": str(INDEX_PATH),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
