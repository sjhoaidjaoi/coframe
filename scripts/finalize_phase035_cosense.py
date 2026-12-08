"""Verify local engineering evidence and produce the allowlisted Phase 03.5 review ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from cosense.contracts import SemanticFeature, VisualFeature

BASE = ROOT / ".tools/phase-03-5-cosense"
COAUDIO = ROOT / ".tools/phase-03-4-coaudio"
ENGINEERING = BASE / "engineering-final"
ASR = BASE / "asr-final"
STEREO = BASE / "stereo-final.json"
FROZEN = ROOT / "evaluation/configs/cosense/frozen.json"
JUNIT = BASE / "phase035-targeted-r2.junit.xml"
STEM = "phase-03-5-cosense-public-r2"
PRIVATE_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]+Users[\\/]+|/home/[A-Za-z0-9._-]+/|#!sandbox\.)")
SECRET = re.compile(
    r"(?i)(?:BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|ghp_[a-z0-9]{30,}|sk-[a-z0-9]{32,})"
)
CONTENT_SUFFIXES = {".py", ".md", ".json", ".jsonl", ".xml", ".lock"}


def _test_counts(path: Path) -> dict[str, int]:
    suites = ET.fromstring(path.read_bytes())  # noqa: S314 -- local pytest result
    return {
        key: sum(int(row.get(key, "0")) for row in suites.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }


def _sanitized_junit(path: Path) -> bytes:
    suites = ET.fromstring(path.read_bytes())  # noqa: S314 -- local pytest result
    for row in suites.iter("testsuite"):
        row.attrib.pop("hostname", None)
    content = ET.tostring(suites, encoding="utf-8", xml_declaration=True).decode()
    content = re.sub(r"(?i)[A-Z]:[^\r\n<>\"']+?[\\/]Temp[\\/]", "[TEMP]/", content)
    content = re.sub(r"(?i)[A-Z]:[^\r\n<>\"']+?[\\/]coframe[\\/]", "[REPO]/", content)
    return content.encode()


def _verify() -> dict[str, object]:
    test_results = _test_counts(JUNIT)
    if test_results["tests"] <= 0 or any(
        test_results[key] for key in ("failures", "errors", "skipped")
    ):
        raise ValueError("Targeted test evidence does not pass")
    visual = read_json(ENGINEERING / "summary.json")
    if visual["config_sha256"] != sha256_file(FROZEN):
        raise ValueError("Final visual run differs from frozen configuration")
    sources = read_jsonl(ENGINEERING / "source-manifest.jsonl")
    statuses: Counter[str] = Counter()
    frames = shots_without_frames = shots_total = 0
    for origin in sources:
        asset = origin["asset_id"]
        by_id = {}
        with (ENGINEERING / "features" / f"{asset}.jsonl").open(encoding="utf-8") as rows:
            for row in rows:
                feature = VisualFeature.model_validate_json(row)
                if (
                    feature.frame.asset_id != asset
                    or feature.frame.source_sha256 != origin["source_sha256"]
                    or feature.quality is None
                    or feature.keyframe_id in by_id
                ):
                    raise ValueError("Visual evidence lost exact source or quality binding")
                by_id[feature.keyframe_id] = feature
        frames += len(by_id)
        rows = read_jsonl(ENGINEERING / "shots" / f"{asset}.jsonl")
        shots_total += len(rows)
        for shot_row in rows:
            shot = shot_row["shot"]
            ids = shot_row["keyframe_ids"]
            if not ids:
                shots_without_frames += 1
                if not shot_row["visual_unavailable_reason"]:
                    raise ValueError("A shot without keyframes must preserve its reason")
            for key in ids:
                frame = by_id[key].frame
                if not (
                    shot["asset_id"] == asset
                    and shot["detector_version"] == "coframe.coshot/v0.2.3"
                    and shot["start_frame_index"]
                    <= frame.frame_index
                    < shot["end_frame_index_exclusive"]
                ):
                    raise ValueError("CoSense shot loses source, time, or the CoShot version")
        model_file = ENGINEERING / "semantic" / f"{asset}.jsonl"
        if model_file.is_file():
            with model_file.open(encoding="utf-8") as rows:
                for row in rows:
                    feature = SemanticFeature.model_validate_json(row)
                    if feature.frame is None or not any(
                        feature.frame == original.frame and feature.quality == original.quality
                        for original in by_id.values()
                    ):
                        raise ValueError("Semantic evidence is detached from selected frame")
                    statuses[feature.state] += 1

    speech = read_json(ASR / "asr-metrics.json")
    stereo = read_json(STEREO)
    for row in stereo["pairs"]:
        observed = row["diagnostic"]["kind"] == "POSSIBLE_SHARED_CONTENT"
        if observed != row["reference_shared_static_scene"]:
            raise ValueError("Static stereo engineering relation failed")
    audio = read_json(COAUDIO / "entry-v011-recheck-verification.json")
    if (
        len(sources) != 17
        or frames != visual["visual_keyframes"]
        or dict(statuses) != visual["vision_outcomes"]
        or not statuses["AVAILABLE"]
        or audio["status"] != "PASS"
        or speech["missing_transcripts"]
        or speech["silence_false_transcripts"]
        or speech["external_media_upload"]
    ):
        raise ValueError("Engineering summaries are incomplete or inconsistent")
    return {
        "schema_version": "coframe.cosense-verification/v1",
        "state": "PASS",
        "targeted_junit": test_results,
        "source_count": len(sources),
        "keyframes": frames,
        "shot_rows": shots_total,
        "shots_without_keyframes_preserved": shots_without_frames,
        "vision_states": dict(statuses),
        "coaudio_supported_scope": audio["status"],
        "cer": speech["cer"],
        "stereo_reference_pairs": len(stereo["pairs"]),
        "external_media_upload": False,
        "blind_test_accessed": False,
    }


def _members() -> dict[str, bytes]:
    files = [
        *sorted((ROOT / "algorithms/src/coaudio").glob("*.py")),
        *sorted((ROOT / "algorithms/src/cosense").glob("*.py")),
        *sorted((ROOT / "evaluation/src/coframe_evaluation/cosense").glob("*.py")),
        *[
            ROOT / f"evaluation/src/coframe_evaluation/coaudio/{name}.py"
            for name in ("config", "decoder")
        ],
        *[
            ROOT / f"scripts/{name}.py"
            for name in (
                "run_phase034_coaudio",
                "verify_phase034_coaudio",
                "run_phase035_cosense",
                "run_phase035_asr",
                "run_phase035_stereo",
                "finalize_phase035_cosense",
            )
        ],
        ROOT / "tests/test_coaudio.py",
        ROOT / "tests/test_cosense.py",
        FROZEN,
        ROOT / "evaluation/configs/coaudio/frozen-v011.json",
        ROOT / "evaluation/dependencies/shot-baselines-win-amd64.lock",
        ROOT / "docs/algorithms/phase-03/cosense-algorithm-design.md",
        *[
            ROOT / f"docs/acceptance/{name}"
            for name in (
                "phase-03-5-coaudio-entry-repair.md",
                "phase-03-5-model-review.md",
                "phase-03-5-report.md",
                "phase-03-5-status.json",
                "phase-03-6-next-stage-gate.md",
                "phase-03-1-2-4-deferred-issues.json",
            )
        ],
    ]
    members = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in files}
    for path in (
        ENGINEERING / "summary.json",
        ENGINEERING / "source-manifest.jsonl",
        ENGINEERING / "visual-matching.json",
        ENGINEERING / "vision-model.json",
        ASR / "asr-metrics.json",
        STEREO,
        BASE / "verification.json",
        BASE / "check-history.json",
        COAUDIO / "entry-v011-recheck-verification.json",
        COAUDIO / "entry-v011-recheck" / "summary.json",
        COAUDIO / "entry-v011-recheck" / "controlled-results.json",
        COAUDIO / "entry-v011-recheck" / "freeze-identity.json",
    ):
        folder = "coaudio-entry" if path.is_relative_to(COAUDIO) else "cosense"
        members[f"evidence/{folder}/{path.name}"] = path.read_bytes()
    for original in (JUNIT, COAUDIO / "entry-v011-targeted.junit.xml"):
        members[f"evidence/{original.name}"] = _sanitized_junit(original)
    for name, raw in members.items():
        if Path(name).suffix not in CONTENT_SUFFIXES or PRIVATE_PATH.search(raw.decode("utf-8")):
            raise ValueError(f"Restricted public archive element {name}")
        if SECRET.search(raw.decode("utf-8")):
            raise ValueError(f"Secret pattern in public archive element {name}")
        if name.endswith(".py"):
            compile(raw, name, "exec")
        elif name.endswith(".json"):
            json.loads(raw)
        elif name.endswith(".jsonl"):
            for line in raw.splitlines():
                json.loads(line)
    return members


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    verification = _verify()
    write_json(BASE / "verification.json", verification)
    if args.verify_only:
        print(verification)
        return 0
    members = _members()
    digest = {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(members.items())}
    manifest = (
        json.dumps(
            {"schema_version": "coframe.archive-manifest/v1", "sha256": digest},
            indent=2,
            sort_keys=True,
        ).encode()
        + b"\n"
    )
    archive_path = BASE / f"{STEM}.zip"
    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        for name, raw in sorted(members.items()):
            archive.writestr(name, raw)
        archive.writestr("SHA256-MANIFEST.json", manifest)
    with ZipFile(archive_path) as archive:
        if archive.testzip() or set(archive.namelist()) != {*digest, "SHA256-MANIFEST.json"}:
            raise ValueError("ZIP integrity or member inventory mismatch")
        if any(
            hashlib.sha256(archive.read(name)).hexdigest() != value
            for name, value in digest.items()
        ):
            raise ValueError("Public ZIP member SHA-256 mismatch")
    release = {
        "schema_version": "coframe.phase035-archive-release/v1",
        "sha256": sha256_file(archive_path),
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "archive": archive_path.relative_to(ROOT).as_posix(),
        "members": len(digest) + 1,
        "member_hashes": len(digest),
        "status": "VERIFIED",
        "public_media": False,
    }
    sidecar = archive_path.with_suffix(".zip.sha256")
    sidecar.write_text(f"{release['sha256']}  {archive_path.name}\n", encoding="ascii")
    write_json(ROOT / "docs/acceptance/phase-03-5-archive-release.json", release)
    print(release)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
