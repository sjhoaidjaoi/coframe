from __future__ import annotations

import xml.etree.ElementTree as ET
from importlib import import_module
from pathlib import Path
from types import ModuleType

import pytest

JUNIT_MEMBER = "junit.xml"
TEST_USERNAME = "local_user"


@pytest.fixture
def archive_repair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    repair = import_module("repair_phase03124_r6_archive")
    root = tmp_path / "repository"
    home = tmp_path / "profiles" / TEST_USERNAME
    root.mkdir()
    home.mkdir(parents=True)
    monkeypatch.setattr(repair, "ROOT", root)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    return repair


@pytest.mark.parametrize("location", ["attribute", "text", "tail"])
def test_junit_redacts_windows_paths_in_xml_values(
    archive_repair: ModuleType, location: str
) -> None:
    suite = ET.Element("testsuite")
    output = ET.SubElement(suite, "system-out")
    paths = r'"C:\Users\archive_fixture\archive report.log" and "D:/Other Folder/debug output.txt"'
    if location == "attribute":
        output.set("message", paths)
    else:
        setattr(output, location, paths)

    sanitized, _ = archive_repair._sanitize_junit(ET.tostring(suite), JUNIT_MEMBER)

    parsed = ET.fromstring(sanitized)  # noqa: S314 - synthetic test fixture
    parsed_output = parsed.find("system-out")
    assert parsed_output is not None
    value = (
        parsed_output.get("message")
        if location == "attribute"
        else getattr(parsed_output, location)
    )
    assert value == '"<LOCAL_PATH>" and "<LOCAL_PATH>"'


def test_junit_preserves_testcases_status_nodes_and_source_bytes(
    archive_repair: ModuleType, tmp_path: Path
) -> None:
    original = rb"""<testsuites>
      <testsuite tests="4" failures="1" errors="1" skipped="1">
        <testcase classname="sample" name="passed" file="tests/test_example.py" line="1" />
        <testcase classname="sample" name="failed">
          <failure message="assertion">C:\Scratch Space\failure.txt</failure>
        </testcase>
        <testcase classname="sample" name="errored">
          <error message="exception">D:/Scratch Space/error.txt</error>
        </testcase>
        <testcase classname="sample" name="skipped">
          <skipped message="unavailable">E:\Scratch Space\skipped.txt</skipped>
        </testcase>
      </testsuite>
    </testsuites>"""
    source = tmp_path / "original-junit.xml"
    source.write_bytes(original)
    source_bytes = source.read_bytes()

    sanitized, before = archive_repair._sanitize_junit(source_bytes, JUNIT_MEMBER)

    assert source_bytes == source.read_bytes() == original
    assert sanitized != source_bytes
    parsed = ET.fromstring(sanitized)  # noqa: S314 - synthetic test fixture
    cases = parsed.findall(".//testcase")
    assert len(cases) == before["testcase_nodes"] == 4
    assert [case.attrib["name"] for case in cases] == ["passed", "failed", "errored", "skipped"]
    assert cases[0].attrib == {
        "classname": "sample",
        "name": "passed",
        "file": "tests/test_example.py",
        "line": "1",
    }
    for case, tag, message in zip(
        cases[1:],
        ("failure", "error", "skipped"),
        ("assertion", "exception", "unavailable"),
        strict=True,
    ):
        assert len(case) == 1
        assert case[0].tag == tag
        assert case[0].get("message") == message
        assert case[0].text == "<LOCAL_PATH>"
    assert archive_repair._junit_details(sanitized) == before


def test_junit_allows_username_placeholder(archive_repair: ModuleType) -> None:
    suite = ET.Element("testsuite")
    suite.append(ET.Comment(TEST_USERNAME))
    ET.SubElement(suite, "system-out").text = TEST_USERNAME

    sanitized, _ = archive_repair._sanitize_junit(ET.tostring(suite), JUNIT_MEMBER)

    assert TEST_USERNAME.encode("utf-8") not in sanitized
    assert b"<LOCAL_USER>" in sanitized
    assert b"<system-out>&lt;LOCAL_USER&gt;</system-out>" in sanitized


@pytest.mark.parametrize(
    ("username", "residue"),
    [(TEST_USERNAME, "LoCaL_UsEr"), ("fixture&straße", "FIXTURE&STRASSE")],
)
def test_junit_rejects_username_residue_case_insensitively(
    archive_repair: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    username: str,
    residue: str,
) -> None:
    home = tmp_path / "profiles" / username
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    suite = ET.Element("testsuite")
    ET.SubElement(suite, "system-out").text = residue

    with pytest.raises(ValueError, match="retained a local username"):
        archive_repair._sanitize_junit(ET.tostring(suite, encoding="utf-8"), JUNIT_MEMBER)


def test_junit_rejects_malformed_source(archive_repair: ModuleType) -> None:
    with pytest.raises(ET.ParseError):
        archive_repair._sanitize_junit(b"<testsuite>", JUNIT_MEMBER)


def test_junit_rejects_malformed_redaction_output(
    archive_repair: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        archive_repair.phase03124_evidence_redaction,
        "redact_bytes",
        lambda *args, **kwargs: b"<testsuite>",
    )

    with pytest.raises(ET.ParseError):
        archive_repair._sanitize_junit(b"<testsuite />", JUNIT_MEMBER)


def test_non_xml_redaction_preserves_other_bytes_and_source(
    archive_repair: ModuleType, tmp_path: Path
) -> None:
    original = rb"path=C:\Users\archive_fixture\A Folder\report.txt" + b"\nowner=local_user\n\xff\n"
    source = tmp_path / "original-evidence.log"
    source.write_bytes(original)
    source_bytes = source.read_bytes()

    sanitized = archive_repair.phase03124_evidence_redaction.redact_bytes(
        source.name, source_bytes, root=archive_repair.ROOT, home=Path.home()
    )

    assert sanitized == b"path=<LOCAL_PATH>\nowner=<LOCAL_USER>\n\xff\n"
    assert source_bytes == source.read_bytes() == original
