"""Independently verify a Phase 03.1.2.4 acceptance archive and public redaction."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

PUBLIC_MANIFEST = "SHA256SUMS.txt"
INTERNAL_MANIFEST = "SHA256SUMS-internal.txt"
ALLOWED_PUBLIC_SUFFIXES = frozenset(
    {
        ".csv",
        ".json",
        ".jsonl",
        ".lock",
        ".log",
        ".md",
        ".ps1",
        ".py",
        ".toml",
        ".txt",
        ".xml",
        ".yaml",
        ".yml",
    }
)
MEDIA_SUFFIXES = frozenset(
    {".avi", ".heic", ".jpeg", ".jpg", ".m4a", ".mkv", ".mov", ".mp3", ".mp4", ".png", ".wav"}
)
SECRET_PATTERNS = {
    "provider_key": re.compile(rb"(?i)(?:sk-|ghp_|github_pat_|AKIA|ASIA)[A-Za-z0-9_-]{16,}"),
    "key_assignment": re.compile(
        rb"(?i)(?:OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY|API_KEY)"
        rb"\s*[=:]\s*(?!<)([^\s<][^\r\n]{7,})"
    ),
    "token_assignment": re.compile(
        rb"(?i)(?:access_token|refresh_token|bearer_token|github_token|password)"
        rb"\s*[=:]\s*(?!<)([^\s<][^\r\n]{7,})"
    ),
    "private_key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "credentialed_mysql_uri": re.compile(rb"(?i)mysql(?:\+\w+)?://[^/\s:@]+:(?!<)([^@\s]{8,})@"),
}
WINDOWS_USER_PATH = re.compile(
    rb"(?i)[A-Z]:[\\/]+Users[\\/]+[^\\/\r\n\"']+(?:[\\/]+[^\\/\r\n\"']+)*"
)
MEDIA_SIGNATURES = (
    b"ftyp",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"RIFF",
    b"ID3",
    b"\x1aE\xdf\xa3",
)


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unsafe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return path.is_absolute() or ".." in path.parts or "\\" in name


def _verify_archive(path: Path, manifest_name: str) -> dict[str, object]:
    with ZipFile(path) as archive:
        names = archive.namelist()
        duplicate_names = sorted({name for name in names if names.count(name) > 1})
        unsafe_names = sorted(name for name in names if _unsafe_name(name))
        if duplicate_names:
            raise ValueError(f"{path.name} contains duplicate member names: {duplicate_names[:5]}")
        if unsafe_names:
            raise ValueError(f"{path.name} contains unsafe member names: {unsafe_names[:5]}")
        if manifest_name not in names:
            raise ValueError(f"{path.name} is missing {manifest_name}")
        bad_member = archive.testzip()
        if bad_member is not None:
            raise ValueError(f"{path.name} failed CRC verification: {bad_member}")
        rows = archive.read(manifest_name).decode("utf-8").splitlines()
        expected: dict[str, str] = {}
        for row in rows:
            digest, name = row.split("  ", 1)
            if name in expected:
                raise ValueError(f"{path.name} manifest repeats {name}")
            expected[name] = digest
        actual_members = set(names) - {manifest_name}
        if set(expected) != actual_members:
            missing = sorted(actual_members - set(expected))
            extra = sorted(set(expected) - actual_members)
            raise ValueError(
                f"{path.name} manifest member mismatch: missing={missing[:5]} extra={extra[:5]}"
            )
        for name, digest in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f"{path.name} member hash mismatch: {name}")
    return {
        "path": path.name,
        "sha256": _sha256(path),
        "bytes": path.stat().st_size,
        "members": len(names),
        "manifest": manifest_name,
        "manifest_members": len(expected),
        "crc": "PASS",
        "member_hashes": "PASS",
        "safe_member_paths": "PASS",
    }


def _scan_public(path: Path) -> dict[str, object]:
    username = Path.home().name.encode("utf-8")
    findings: dict[str, list[str]] = {}

    def add(kind: str, name: str) -> None:
        findings.setdefault(kind, []).append(name)

    with ZipFile(path) as archive:
        names = archive.namelist()
        for info in archive.infolist():
            name = info.filename
            payload = archive.read(info)
            normalized = payload.replace(b"\\\\", b"\\")
            suffix = PurePosixPath(name).suffix.lower()
            if suffix not in ALLOWED_PUBLIC_SUFFIXES:
                add("unexpected_non_text_entry", name)
            if suffix in MEDIA_SUFFIXES or any(
                part.lower() in {"blind_test", "blind-test"} for part in PurePosixPath(name).parts
            ):
                add("media_or_blind_data_entry", name)
            if PurePosixPath(name).name == ".env" or PurePosixPath(name).name.startswith(".env."):
                add("dotenv_entry", name)
            if username and (username in payload or username in normalized):
                add("local_username", name)
            if WINDOWS_USER_PATH.search(payload) or WINDOWS_USER_PATH.search(normalized):
                add("windows_user_path", name)
            if any(payload.startswith(signature) for signature in MEDIA_SIGNATURES):
                add("media_signature", name)
            for kind, pattern in SECRET_PATTERNS.items():
                if pattern.search(payload) or pattern.search(normalized):
                    add(kind, name)
    material = {
        kind: sorted(set(paths))
        for kind, paths in findings.items()
        if kind not in {"blind_test_mentions"}
    }
    return {
        "status": "PASS" if not material else "FAIL",
        "member_count": len(names),
        "finding_counts": {kind: len(paths) for kind, paths in material.items()},
        "findings": material,
        "private_or_raw_media_included": any(
            kind in material for kind in {"media_or_blind_data_entry", "media_signature"}
        ),
        "blind_test_data_included": bool(material.get("media_or_blind_data_entry")),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_archive", type=Path)
    parser.add_argument("--internal", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    public = _verify_archive(args.public_archive, PUBLIC_MANIFEST)
    public_scan = _scan_public(args.public_archive)
    internal = _verify_archive(args.internal, INTERNAL_MANIFEST) if args.internal else None
    result = {
        "schema_version": "coframe.phase03124-independent-archive-verification/v1",
        "status": "PASS" if public_scan["status"] == "PASS" and internal is not None else "FAIL",
        "public_archive": public,
        "internal_archive": internal,
        "public_scan": public_scan,
        "visual_api_called": False,
        "pass1_pass2_rerun": False,
        "blind_test_accessed": False,
    }
    encoded = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
