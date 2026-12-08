"""Repair Phase 03.1.2.4 public JUnit evidence and build archive revision r6."""

# ruff: noqa: RUF001

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import unescape
from zipfile import ZIP_DEFLATED, ZipFile

import phase03124_evidence_redaction
from verify_phase03124_archive import _scan_public

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tools/phase-03-1-2-4"
R5_PUBLIC = WORK / "phase-03-1-2-4-acceptance-r5.zip"
R6_PUBLIC = WORK / "phase-03-1-2-4-acceptance-r6.zip"
PUBLIC_MANIFEST = "SHA256SUMS.txt"
EXTERNAL_SHA = WORK / "phase-03-1-2-4-acceptance-r6.zip.sha256"
EXTERNAL_RECEIPT = WORK / "archive-verification-r6.json"
JUNIT_REPORT = WORK / "junit-xml-verification-r6.json"
CHANGE_LIST = WORK / "r6-change-list.md"

XML_MEMBERS = (
    ".tools/phase-03-1-2-4/baseline-junit.xml",
    ".tools/phase-03-1-2-4/coshot-junit-r4.xml",
    ".tools/phase-03-1-2-4/regression-junit-r4.xml",
    ".tools/phase-03-1-2-4/regression-junit.xml",
    ".tools/phase-03-1-2-4/tests-junit-next.xml",
)
SOURCE_SCRIPT_MEMBERS = (
    "scripts/finalize_phase03124.py",
    "scripts/phase03124_evidence_redaction.py",
    "scripts/repair_phase03124_r6_archive.py",
    "scripts/verify_phase03124_r6_archive.py",
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json(data: bytes) -> dict:
    return json.loads(data.decode("utf-8-sig"))


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _junit_details(data: bytes) -> dict[str, object]:
    root = ET.fromstring(data)  # noqa: S314 - local generated JUnit evidence
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    cases = root.findall(".//testcase")
    declared = {
        key: sum(int(suite.attrib.get(key, 0)) for suite in suites)
        for key in ("tests", "failures", "errors", "skipped")
    }
    status_nodes = {
        "failure": len(root.findall(".//failure")),
        "error": len(root.findall(".//error")),
        "skipped": len(root.findall(".//skipped")),
    }
    identities = [
        (
            case.attrib.get("classname", ""),
            case.attrib.get("name", ""),
            case.attrib.get("file", ""),
            case.attrib.get("line", ""),
        )
        for case in cases
    ]
    return {
        **declared,
        "testcase_nodes": len(cases),
        "status_nodes": status_nodes,
        "testcase_identities": identities,
    }


def _verify_r5_member_set(archive: ZipFile) -> None:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("r5 contains duplicate members")
    if PUBLIC_MANIFEST not in names:
        raise ValueError("r5 is missing its public manifest")
    if archive.testzip() is not None:
        raise ValueError("r5 failed CRC verification")
    expected: dict[str, str] = {}
    for line in archive.read(PUBLIC_MANIFEST).decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name in expected:
            raise ValueError(f"r5 manifest repeats {name}")
        expected[name] = digest
    if set(expected) != set(names) - {PUBLIC_MANIFEST}:
        raise ValueError("r5 member set differs from its manifest")
    for name, digest in expected.items():
        if _sha(archive.read(name)) != digest:
            raise ValueError(f"r5 member hash mismatch: {name}")


def _r5_xml_state(data: Mapping[str, bytes]) -> dict[str, str]:
    result: dict[str, str] = {}
    for name in XML_MEMBERS:
        try:
            ET.fromstring(data[name])  # noqa: S314 - local archive evidence
        except ET.ParseError as error:
            result[name] = f"FAIL: {error}"
        else:
            result[name] = "PASS"
    return result


def _sanitize_junit(data: bytes, name: str) -> tuple[bytes, dict[str, object]]:
    before = _junit_details(data)
    home = Path.home()
    sanitized = phase03124_evidence_redaction.redact_bytes(
        name,
        data,
        root=ROOT,
        home=home,
    )
    after = _junit_details(sanitized)
    for key in ("tests", "failures", "errors", "skipped", "testcase_nodes", "status_nodes"):
        if before[key] != after[key]:
            raise ValueError(f"{name} changed JUnit {key}: {before[key]} -> {after[key]}")
    if before["testcase_identities"] != after["testcase_identities"]:
        raise ValueError(f"{name} changed or lost testcase identities")
    username = home.name.casefold()
    content = unescape(sanitized.decode("utf-8"))
    if username and any(username in part.casefold() for part in content.split("<LOCAL_USER>")):
        raise ValueError(f"{name} retained a local username")
    if b"C:\\Users\\" in sanitized or b"C:/Users/" in sanitized:
        raise ValueError(f"{name} retained a Windows user path")
    return sanitized, before


def _r6_acceptance_report(base: bytes) -> bytes:
    text = base.decode("utf-8")
    text = text.replace(
        "`phase-03-1-2-4-acceptance-r5.zip`；内部完整包："
        "`phase-03-1-2-4-acceptance-r5-internal.zip`",
        "`phase-03-1-2-4-acceptance-r6.zip`",
    )
    text = text.replace(
        "以交付根目录的 `archive-verification.json` 外部回执为准。",
        "以独立交付的 `archive-verification-r6.json` 和 "
        "`archive-independent-verification-r6.json` 外部回执为准。",
    )
    repair = (
        "## r6 证据归档修复\n\n"
        "- 保留并重新使用了原始 `regression-junit-r4.xml`（22:50 运行），"
        "其汇总为 389 项、0 失败、0 错误、2 跳过，与 `test-results.json` 一致。\n"
        "- `regression-junit.xml` 是 r4 前的历史运行记录，仍保留原始 388 项，"
        "不作为当前全量回归的权威汇总。\n"
        "- 所有 JUnit XML 均改为解析 XML 后仅对属性、文本和尾文本执行路径脱敏；"
        "没有对 XML 标记流使用正则替换。\n"
        "- r6 中 5 个 XML 成员均可由标准解析器读取；原始与脱敏后的测试用例身份、"
        "顺序以及 failures/errors/skipped 节点数逐项一致。\n"
        "- 本次未重新运行 pytest，未调用视觉 API，未重跑 PASS1/PASS2，"
        "未修改参考标签、原始素材、CoShot v0.2.3、冻结配置或实验结果。\n\n"
    )
    marker = "## 证据包"
    marker_index = text.find(marker)
    if marker_index < 0:
        raise ValueError("Acceptance report evidence section was not found")
    text = text[:marker_index] + repair + text[marker_index:]
    return text.encode("utf-8")


def _test_results_with_junit(
    base: bytes,
    details: Mapping[str, dict[str, object]],
) -> bytes:
    results = _load_json(base)
    current = details[".tools/phase-03-1-2-4/regression-junit-r4.xml"]
    full = results["full_non_mysql"]
    current_metrics = {key: current[key] for key in ("tests", "failures", "errors", "skipped")}
    if current_metrics != full:
        raise ValueError(
            f"Authoritative JUnit differs from test-results: {current_metrics} != {full}"
        )
    baseline = details[".tools/phase-03-1-2-4/baseline-junit.xml"]
    baseline_metrics = {key: baseline[key] for key in ("tests", "failures", "errors", "skipped")}
    if baseline_metrics != results["baseline_pytest"]:
        raise ValueError("Baseline JUnit differs from test-results")
    coshot = details[".tools/phase-03-1-2-4/coshot-junit-r4.xml"]
    if coshot["tests"] - coshot["skipped"] != results["targeted_coshot"]["passed"]:
        raise ValueError("CoShot JUnit passed count differs from test-results")
    if coshot["skipped"] != results["targeted_coshot"]["skipped"]:
        raise ValueError("CoShot JUnit skipped count differs from test-results")

    def summary(name: str) -> dict[str, object]:
        item = details[name]
        return {
            "file": PurePosixPath(name).name,
            "tests": item["tests"],
            "failures": item["failures"],
            "errors": item["errors"],
            "skipped": item["skipped"],
            "testcase_nodes": item["testcase_nodes"],
        }

    results["junit_evidence"] = {
        "schema_version": "coframe.phase03124-junit-evidence/v2",
        "archive_revision": "r6",
        "standard_parser": "xml.etree.ElementTree",
        "all_xml_members_parse": True,
        "xml_member_count": len(XML_MEMBERS),
        "authoritative_regression": summary(".tools/phase-03-1-2-4/regression-junit-r4.xml"),
        "authoritative_matches_full_non_mysql": True,
        "legacy_regression_pre_r4": {
            **summary(".tools/phase-03-1-2-4/regression-junit.xml"),
            "role": "HISTORICAL_PRE_R4",
            "matches_full_non_mysql": False,
        },
        "targeted_coshot": summary(".tools/phase-03-1-2-4/coshot-junit-r4.xml"),
        "baseline_pytest": summary(".tools/phase-03-1-2-4/baseline-junit.xml"),
        "failed_diagnostic_run": {
            **summary(".tools/phase-03-1-2-4/tests-junit-next.xml"),
            "role": "FAILED_DIAGNOSTIC_RUN_NOT_REGRESSION_SUMMARY",
        },
    }
    return _json_bytes(results)


def _final_status_for_r6(base: bytes, member_count: int) -> bytes:
    status = _load_json(base)
    status["archive_revision"] = "r6"
    status["archive_receipt_external"] = EXTERNAL_RECEIPT.name
    status["archive_receipt"] = {
        "schema_version": "coframe.phase03124-archive-receipt-reference/v1",
        "status": "EXTERNAL_ONLY",
        "archive": R6_PUBLIC.name,
        "archive_revision": "r6",
        "member_count": member_count,
        "note": (
            "ZIP hash, CRC, per-member hash and redaction results are recorded outside "
            "the ZIP to avoid a self-referential archive hash."
        ),
    }
    return _json_bytes(status)


def main() -> int:
    if R6_PUBLIC.exists() or EXTERNAL_SHA.exists() or EXTERNAL_RECEIPT.exists():
        raise FileExistsError("r6 outputs already exist; historical revisions are never replaced")
    if not R5_PUBLIC.is_file():
        raise FileNotFoundError(R5_PUBLIC)

    with ZipFile(R5_PUBLIC) as archive:
        _verify_r5_member_set(archive)
        r5_names = archive.namelist()
        r5_data = {name: archive.read(name) for name in r5_names}
    public_data = dict(r5_data)
    r5_sha = _sha(R5_PUBLIC.read_bytes())
    r5_xml_state = _r5_xml_state(public_data)

    sanitized: dict[str, bytes] = {}
    details: dict[str, dict[str, object]] = {}
    for name in XML_MEMBERS:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(source)
        sanitized[name], details[name] = _sanitize_junit(source.read_bytes(), name)
        public_data[name] = sanitized[name]
    for name in SOURCE_SCRIPT_MEMBERS:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(source)
        public_data[name] = phase03124_evidence_redaction.redact_bytes(
            name,
            source.read_bytes(),
            root=ROOT,
            home=Path.home(),
        )

    report = {
        "schema_version": "coframe.phase03124-junit-xml-verification/v1",
        "archive_revision": "r6",
        "source_rerun": False,
        "redaction_method": "PARSE_XML_THEN_REDACT_NODE_ATTRIBUTES_TEXT_AND_TAIL",
        "xml_members": {
            name: {
                "standard_xml_parse": "PASS",
                "tests": details[name]["tests"],
                "failures": details[name]["failures"],
                "errors": details[name]["errors"],
                "skipped": details[name]["skipped"],
                "testcase_nodes": details[name]["testcase_nodes"],
                "testcase_identities_preserved": True,
                "status_nodes_preserved": True,
            }
            for name in XML_MEMBERS
        },
        "all_xml_members_parse": True,
        "all_testcase_nodes_preserved": True,
        "authoritative_regression_file": "regression-junit-r4.xml",
        "authoritative_regression_matches_test_results": True,
        "legacy_regression_note": (
            "regression-junit.xml records the pre-r4 historical run with 388 cases; "
            "it is preserved and is not the current full-regression summary."
        ),
        "r5_xml_parse_before_repair": r5_xml_state,
    }
    report_bytes = _json_bytes(report)
    public_data[JUNIT_REPORT.relative_to(ROOT).as_posix()] = report_bytes

    public_data[".tools/phase-03-1-2-4/acceptance-report.md"] = _r6_acceptance_report(
        public_data[".tools/phase-03-1-2-4/acceptance-report.md"]
    )
    public_data[".tools/phase-03-1-2-4/test-results.json"] = _test_results_with_junit(
        public_data[".tools/phase-03-1-2-4/test-results.json"],
        details,
    )
    public_data[".tools/phase-03-1-2-4/final-status.json"] = _final_status_for_r6(
        public_data[".tools/phase-03-1-2-4/final-status.json"],
        len(public_data) + 1,
    )

    public_data_without_manifest = dict(public_data)
    public_data_without_manifest.pop(PUBLIC_MANIFEST, None)
    r5_payload = {name: data for name, data in r5_data.items() if name != PUBLIC_MANIFEST}
    if not set(public_data_without_manifest) >= set(r5_payload):
        raise ValueError("r6 lost r5 public members")
    changed_members = sorted(
        name
        for name, data in public_data_without_manifest.items()
        if name in r5_payload and data != r5_payload[name]
    )
    added_members = sorted(set(public_data_without_manifest) - set(r5_payload))

    change_list = (
        "# Phase 03.1.2.4 r6 变更清单\n\n"
        f"- 来源公共包：`{R5_PUBLIC.name}`，SHA-256 `{r5_sha}`；未覆盖。\n"
        "- 原始 pytest JUnit 存在，因此没有重新运行 pytest。\n"
        "- 使用 XML 解析后的节点级脱敏重建四个损坏 JUnit；baseline JUnit "
        "重新规范化后保持相同测试集合。\n"
        "- 将 XML-aware 脱敏、r6 修复和独立验证脚本同步进公共包。\n"
        "- 更新 r6 的 `SHA256SUMS.txt`。\n\n"
        "## 仓库脚本变更\n\n"
        "- `M scripts/finalize_phase03124.py`\n"
        "- `A scripts/phase03124_evidence_redaction.py`\n"
        "- `A scripts/repair_phase03124_r6_archive.py`\n"
        "- `A scripts/verify_phase03124_r6_archive.py`\n\n"
        "## 变更成员\n\n"
        + "".join(f"- `{name}`\n" for name in changed_members)
        + "\n## 新增成员\n\n"
        + "".join(f"- `{name}`\n" for name in added_members)
        + f"- `{CHANGE_LIST.relative_to(ROOT).as_posix()}`\n"
    ).encode("utf-8")
    public_data[CHANGE_LIST.relative_to(ROOT).as_posix()] = change_list

    manifest = "".join(
        f"{_sha(data)}  {name}\n"
        for name, data in sorted(public_data.items())
        if name != PUBLIC_MANIFEST
    ).encode("utf-8")
    public_data[PUBLIC_MANIFEST] = manifest

    temporary = R6_PUBLIC.with_suffix(".zip.part")
    if temporary.exists():
        raise FileExistsError(temporary)
    with ZipFile(temporary, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(public_data.items()):
            archive.writestr(name, data)
    temporary.replace(R6_PUBLIC)

    with ZipFile(R6_PUBLIC) as archive:
        if archive.testzip() is not None:
            raise ValueError("r6 failed CRC verification")
        expected = {
            name: digest
            for digest, name in (
                line.split("  ", 1)
                for line in archive.read(PUBLIC_MANIFEST).decode("utf-8").splitlines()
            )
        }
        actual_names = set(archive.namelist()) - {PUBLIC_MANIFEST}
        if set(expected) != actual_names:
            raise ValueError("r6 manifest member set differs")
        for name, digest in expected.items():
            if _sha(archive.read(name)) != digest:
                raise ValueError(f"r6 member hash mismatch: {name}")
    scan = _scan_public(R6_PUBLIC)
    if scan["status"] != "PASS":
        raise ValueError(f"r6 failed public redaction scan: {scan['findings']}")

    r6_bytes = R6_PUBLIC.read_bytes()
    r6_sha = _sha(r6_bytes)
    EXTERNAL_SHA.write_text(f"{r6_sha}  {R6_PUBLIC.name}\n", encoding="ascii", newline="\n")
    receipt = {
        "schema_version": "coframe.phase03124-archive-verification/v3",
        "status": "PASS",
        "archive_revision": "r6",
        "archive": R6_PUBLIC.name,
        "sha256": r6_sha,
        "bytes": len(r6_bytes),
        "members": len(public_data),
        "manifest": PUBLIC_MANIFEST,
        "manifest_members": len(public_data) - 1,
        "crc": "PASS",
        "member_hashes": "PASS",
        "public_redaction_scan": scan,
        "junit_xml_parse": "PASS: 5/5",
        "authoritative_regression_counts": {
            key: details[".tools/phase-03-1-2-4/regression-junit-r4.xml"][key]
            for key in ("tests", "failures", "errors", "skipped")
        },
        "preserved_r5": True,
        "r5_sha256": r5_sha,
        "source_rerun": False,
    }
    EXTERNAL_RECEIPT.write_bytes(_json_bytes(receipt))
    JUNIT_REPORT.write_bytes(report_bytes)
    CHANGE_LIST.write_bytes(change_list)
    print(
        json.dumps(
            {
                "status": "PASS",
                "archive": str(R6_PUBLIC),
                "sha256": r6_sha,
                "members": len(public_data),
                "junit_xml_parse": "5/5 PASS",
                "changed_members": changed_members,
                "added_members": added_members,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
