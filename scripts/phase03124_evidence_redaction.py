"""XML-aware and byte-safe redaction for Phase 03.1.2.4 evidence."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

WINDOWS_USER_PATH = re.compile(
    rb"(?i)[A-Z]:[\\/]+Users[\\/]+[^\\/\r\n\"']+(?:[\\/]+[^\\/\r\n\"']+)*"
)
XML_DRIVE_PATH = re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/][^<>\"'\r\n]+")


def _replacements(root: Path, home: Path) -> tuple[tuple[str, str], ...]:
    candidates = (
        (str(root), "<REPO>"),
        (root.as_posix(), "<REPO>"),
        (str(home), "<LOCAL_HOME>"),
        (home.as_posix(), "<LOCAL_HOME>"),
        (home.name, "<LOCAL_USER>"),
    )
    return tuple(sorted(candidates, key=lambda item: len(item[0]), reverse=True))


def _redact_text(value: str, replacements: tuple[tuple[str, str], ...]) -> str:
    for source, target in replacements:
        value = value.replace(source, target)
        value = value.replace(source.replace("\\", "\\\\"), target)
    return XML_DRIVE_PATH.sub("<LOCAL_PATH>", value)


def _redact_xml(data: bytes, root: Path, home: Path) -> bytes:
    replacements = _replacements(root, home)
    parser = ET.XMLParser(  # noqa: S314 - local generated JUnit
        target=ET.TreeBuilder(insert_comments=True)
    )
    tree = ET.parse(io.BytesIO(data), parser=parser)  # noqa: S314 - local generated JUnit
    for element in tree.iter():
        for key, value in element.attrib.items():
            element.set(key, _redact_text(value, replacements))
        if element.text:
            element.text = _redact_text(element.text, replacements)
        if element.tail:
            element.tail = _redact_text(element.tail, replacements)
    output = io.BytesIO()
    tree.write(output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    return output.getvalue()


def redact_bytes(name: str, data: bytes, *, root: Path, home: Path) -> bytes:
    """Redact one archive member without ever substituting inside XML markup."""

    if name.lower().endswith(".xml"):
        return _redact_xml(data, root.resolve(), home.resolve())
    data = WINDOWS_USER_PATH.sub(b"<LOCAL_PATH>", data)
    for source, target in _replacements(root.resolve(), home.resolve()):
        data = data.replace(source.encode("utf-8"), target.encode("utf-8"))
        data = data.replace(source.replace("\\", "\\\\").encode("utf-8"), target.encode("utf-8"))
    return data
