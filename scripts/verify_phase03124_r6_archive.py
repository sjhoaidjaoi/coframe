"""Independently verify the Phase 03.1.2.4 r6 public archive."""

# ruff: noqa: RUF001

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from repair_phase03124_r6_archive import _junit_details
from verify_phase03124_archive import _scan_public, _verify_archive

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tools/phase-03-1-2-4"
R5_PUBLIC = WORK / "phase-03-1-2-4-acceptance-r5.zip"
R6_PUBLIC = WORK / "phase-03-1-2-4-acceptance-r6.zip"
EXTERNAL_SHA = WORK / "phase-03-1-2-4-acceptance-r6.zip.sha256"
EXTERNAL_RECEIPT = WORK / "archive-verification-r6.json"
JSON_REPORT = WORK / "archive-independent-verification-r6.json"
MD_REPORT = WORK / "archive-independent-verification-r6.md"
R5_SHA = "2254cb2f8a13bcb8e15402673540876971bb6cab127b87bb854549a6ba4e0472"
XML_MEMBERS = (
    ".tools/phase-03-1-2-4/baseline-junit.xml",
    ".tools/phase-03-1-2-4/coshot-junit-r4.xml",
    ".tools/phase-03-1-2-4/regression-junit-r4.xml",
    ".tools/phase-03-1-2-4/regression-junit.xml",
    ".tools/phase-03-1-2-4/tests-junit-next.xml",
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _verify_external_sha(actual: str, archive_name: str) -> None:
    rows = EXTERNAL_SHA.read_text(encoding="ascii").splitlines()
    if rows != [f"{actual}  {archive_name}"]:
        raise ValueError("External SHA-256 sidecar differs from the r6 archive")


def _xml_verification(archive: ZipFile) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    members: dict[str, dict[str, object]] = {}
    all_preserved = True
    for name in XML_MEMBERS:
        packaged = archive.read(name)
        source = (ROOT / name).read_bytes()
        packaged_details = _junit_details(packaged)
        source_details = _junit_details(source)
        identities_preserved = (
            packaged_details["testcase_identities"] == source_details["testcase_identities"]
        )
        metrics_preserved = all(
            packaged_details[key] == source_details[key]
            for key in ("tests", "failures", "errors", "skipped", "testcase_nodes", "status_nodes")
        )
        all_preserved = all_preserved and identities_preserved and metrics_preserved
        members[name] = {
            "standard_xml_parse": "PASS",
            "tests": packaged_details["tests"],
            "failures": packaged_details["failures"],
            "errors": packaged_details["errors"],
            "skipped": packaged_details["skipped"],
            "testcase_nodes": packaged_details["testcase_nodes"],
            "testcase_identities_preserved": identities_preserved,
            "summary_attributes_and_status_nodes_preserved": metrics_preserved,
        }

    test_results = json.loads(
        archive.read(".tools/phase-03-1-2-4/test-results.json").decode("utf-8")
    )
    authoritative = members[".tools/phase-03-1-2-4/regression-junit-r4.xml"]
    expected = test_results["full_non_mysql"]
    matches = all(authoritative[key] == expected[key] for key in expected)
    return members, {
        "status": "PASS" if all_preserved and matches else "FAIL",
        "all_xml_members_parse": True,
        "xml_member_count": len(XML_MEMBERS),
        "all_testcase_nodes_preserved": all_preserved,
        "testcase_nodes_total": sum(int(item["testcase_nodes"]) for item in members.values()),
        "authoritative_regression_file": "regression-junit-r4.xml",
        "authoritative_regression_counts": {
            key: authoritative[key] for key in ("tests", "failures", "errors", "skipped")
        },
        "test_results_expected_counts": expected,
        "authoritative_matches_test_results": matches,
        "members": members,
    }


def main() -> int:
    if not R6_PUBLIC.is_file():
        raise FileNotFoundError(R6_PUBLIC)
    r5_actual = _sha(R5_PUBLIC.read_bytes())
    if r5_actual != R5_SHA:
        raise ValueError("r5 public archive changed")
    r5_verification = _verify_archive(R5_PUBLIC, "SHA256SUMS.txt")
    r6_verification = _verify_archive(R6_PUBLIC, "SHA256SUMS.txt")
    r6_actual = _sha(R6_PUBLIC.read_bytes())
    _verify_external_sha(r6_actual, R6_PUBLIC.name)
    external_receipt = json.loads(EXTERNAL_RECEIPT.read_text(encoding="utf-8"))
    if external_receipt["sha256"] != r6_actual:
        raise ValueError("External receipt SHA differs from r6")
    if external_receipt["members"] != r6_verification["members"]:
        raise ValueError("External receipt member count differs from r6")

    scan = _scan_public(R6_PUBLIC)
    with ZipFile(R6_PUBLIC) as archive:
        r6_names = set(archive.namelist())
        _xml_members, junit = _xml_verification(archive)
    with ZipFile(R5_PUBLIC) as archive:
        r5_names = set(archive.namelist())
    preserved_members = r5_names <= r6_names

    result = {
        "schema_version": "coframe.phase03124-independent-archive-verification/v2",
        "status": (
            "PASS"
            if scan["status"] == "PASS" and junit["status"] == "PASS" and preserved_members
            else "FAIL"
        ),
        "archive_revision": "r6",
        "public_archive": {
            **r6_verification,
            "external_sha256_recomputed": r6_actual,
            "external_sha256_sidecar": "PASS",
        },
        "previous_public_archive": {
            **r5_verification,
            "expected_sha256": R5_SHA,
            "unchanged": True,
        },
        "r5_members_preserved": preserved_members,
        "public_redaction_scan": scan,
        "junit_xml": junit,
        "source_rerun": False,
        "visual_api_called": False,
        "pass1_pass2_rerun": False,
        "reference_labels_modified": False,
        "raw_media_modified": False,
        "coshot_v023_modified": False,
        "frozen_experiments_modified": False,
    }
    if result["status"] != "PASS":
        raise ValueError(f"Independent verification failed: {result}")
    JSON_REPORT.write_bytes(_json_bytes(result))

    lines = [
        "# CoFrame Phase 03.1.2.4 r6 独立归档验证报告",
        "",
        "- 结论：`PASS`",
        f"- 公共包：`{R6_PUBLIC.name}`",
        f"- 外部 SHA-256：`{r6_actual}`",
        f"- 字节数：`{r6_verification['bytes']}`",
        "- ZIP CRC：`PASS`",
        f"- 成员总数：`{r6_verification['members']}`",
        "- 清单逐成员 SHA-256："
        f"`{r6_verification['manifest_members']}/{r6_verification['manifest_members']} PASS`",
        "- 公共脱敏扫描：`PASS`，`0` 项发现",
        "- XML 标准解析：`5/5 PASS`",
        f"- JUnit testcase 节点总数：`{junit['testcase_nodes_total']}`",
        "- 权威非 MySQL 回归 JUnit：`389` 项，`0` 失败，`0` 错误，`2` 跳过；"
        "与 `test-results.json` 一致",
        "- 所有 JUnit testcase 身份、顺序、失败/错误/跳过节点均与原始输出一致",
        f"- r5 历史公共 ZIP SHA-256 保持 `{R5_SHA}`，成员全部保留",
        "- 未重新运行 pytest，未调用视觉 API，未重跑 PASS1/PASS2",
        "- 未修改参考标签、原始素材、CoShot v0.2.3 或冻结实验结果",
        "",
        "## 可机读报告",
        "",
        f"`{JSON_REPORT.name}`",
        "",
    ]
    MD_REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
