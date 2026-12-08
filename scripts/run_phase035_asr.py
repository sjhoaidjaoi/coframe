"""Exercise local Chinese ASR on six authorized AISHELL-1 utterances and controls."""

from __future__ import annotations

import argparse
import math
import re
import tarfile
import unicodedata
import wave
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from coaudio import AudioFeatureConfig, CoAudio
from coframe_evaluation.coaudio.decoder import AudioRights, decode_pcm, probe_audio
from coframe_evaluation.cosense.models import WHISPER, LocalWhisper
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from cosense.speech import SpeechGrant

BASE = ROOT / ".tools/phase-03-5-cosense"
FROZEN = ROOT / "evaluation/configs/cosense/frozen.json"
LICENSE = "AISHELL-1 OpenSLR SLR33 Apache-2.0; internal local transcription evaluation"
RATE = 16_000


def _normalized(text: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKC", text.casefold())
        if unicodedata.category(character)[0] in {"L", "N"}
    )


def _errors(reference: str, hypothesis: str) -> tuple[int, int, int]:
    """Return substitutions, deletions and insertions with stable tie-breaking."""

    prev = [(0, 0, column) for column in range(len(hypothesis) + 1)]
    for i, left in enumerate(reference, start=1):
        row = [(0, i, 0)]
        for j, right in enumerate(hypothesis, start=1):
            s, d, add = prev[j - 1]
            substitute = s + int(left != right), d, add
            s, d, add = prev[j]
            delete = s, d + 1, add
            s, d, add = row[j - 1]
            insert = s, d, add + 1
            row.append(min((substitute, delete, insert), key=sum))
        prev = row
    return prev[-1]


def _read_references(source: Path, spec: dict[str, Any], audio_dir: Path) -> list[tuple[Path, str]]:
    references_path = source / "aishell_transcript_v0.8.txt"
    if sha256_file(references_path) != spec["transcripts_sha256"]:
        raise ValueError("ASR reference digest mismatch")
    clips = []
    for name, digest in spec["speakers"].items():
        source_tar = source / name
        if sha256_file(source_tar) != digest:
            raise ValueError("AISHELL archive digest mismatch")
        with tarfile.open(source_tar, "r:gz") as archive:
            speaker = name.removesuffix(".tar.gz")
            members = sorted(
                (
                    row
                    for row in archive.getmembers()
                    if row.isfile()
                    and re.fullmatch(rf"train/{speaker}/BAC009{speaker}W[0-9]{{4}}\.wav", row.name)
                    and 32_000 < row.size < 480_000
                ),
                key=lambda row: row.name,
            )[: spec["utterances_per_speaker"]]
            if len(members) != spec["utterances_per_speaker"]:
                raise ValueError("Not enough bounded public reference utterances")
            for member in members:
                handle = archive.extractfile(member)
                if handle is None:
                    raise ValueError("AISHELL audio member missing")
                with handle:
                    raw = handle.read(member.size + 1)
                if len(raw) != member.size:
                    raise ValueError("AISHELL audio member truncated")
                destination = audio_dir / Path(member.name).name
                destination.write_bytes(raw)
                clips.append(destination)
    keys = {path.stem for path in clips}
    references = {}
    with references_path.open(encoding="utf-8") as lines:
        for line in lines:
            key, _, text = line.partition(" ")
            if key in keys:
                references[key] = text.strip()
    if keys != set(references):
        raise ValueError("AISHELL reference is missing for a selected clip")
    return [(clip, references[clip.stem]) for clip in clips]


def _write_control(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setparams((1, 2, RATE, 0, "NONE", ""))
        handle.writeframes(samples.astype("<i2").tobytes())


def _controlled(
    path: Path,
    reference: str,
    destination: Path,
    seed: int,
) -> list[tuple[Path, str, str]]:
    with wave.open(str(path), "rb") as handle:
        if (handle.getnchannels(), handle.getsampwidth(), handle.getframerate()) != (1, 2, RATE):
            raise ValueError("Expected native mono16k AISHELL source")
        samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2")
    rng = np.random.default_rng(seed)
    signal = samples.astype(np.float64)
    axis = np.arange(samples.size) / RATE
    reference_level = float(np.sqrt(np.mean(signal * signal)))
    noise = rng.normal(0.0, reference_level / math.sqrt(10), samples.size)
    tones = (
        reference_level * 0.5 * (np.sin(2 * np.pi * 220 * axis) + np.sin(2 * np.pi * 330 * axis))
    )
    controls = (
        ("silence", np.zeros(RATE * 2, dtype=np.int16), ""),
        ("noise", signal + noise, reference),
        ("synthetic-music-background", signal + tones, reference),
        ("cross-window", np.concatenate((np.zeros(RATE * 11), signal)), reference),
    )
    paths = []
    for name, transformed, text in controls:
        output = destination / f"{name}.wav"
        _write_control(output, np.clip(transformed, -32768, 32767))
        paths.append((output, text, name))
    return paths


def run(output: Path, models: Path, source: Path) -> dict[str, Any]:
    freeze = read_json(FROZEN)
    tools = MediaToolchain.load(ROOT)
    whisper = LocalWhisper(
        models,
        freeze["models"]["whisper_windows_files"],
        approved_licenses=frozenset({"MIT"}),
    )
    audio_dir = output / "local-wave"
    audio_dir.mkdir(parents=True)
    licensed = _read_references(source, freeze["speech_reference"], audio_dir)
    controls = _controlled(*licensed[0], audio_dir, freeze["evaluation"]["seed"])
    cases = [(path, text, "REAL_AUTHORIZED_MANDARIN") for path, text in licensed] + controls
    rows, local = [], []
    for index, (path, reference, scope) in enumerate(cases):
        digest = sha256_file(path)
        asset_id = f"aishell-clip-{index + 1:02d}"
        probe = probe_audio(
            path,
            asset_id=asset_id,
            source_sha256=digest,
            tools=tools,
            rights=AudioRights("ACCEPTED", LICENSE),
            video_first_pts=0,
            video_time_base_num=1,
            video_time_base_den=RATE,
        )
        if probe.metadata is None:
            raise ValueError("Reference WAV does not have an audio track")
        with closing(decode_pcm(probe, tools, timeout_seconds=45)) as chunks:
            analysis = CoAudio().run(chunks, probe.metadata, AudioFeatureConfig()).result
        with closing(decode_pcm(probe, tools, timeout_seconds=90)) as chunks:
            feature, performance = whisper.transcribe(
                analysis,
                chunks,
                SpeechGrant(asset_id, digest, LICENSE, "LOCAL_ASR", True),
            )
        actual = "".join(segment.text for segment in feature.segments)
        normalized_reference, normalized_actual = _normalized(reference), _normalized(actual)
        subs, dels, ins = _errors(normalized_reference, normalized_actual)
        seconds = sum(row.seconds for row in performance)
        duration = analysis.decoded_pcm_duration_us / 1_000_000
        rows.append(
            {
                "id": asset_id,
                "source_sha256": digest,
                "scope": scope,
                "state": feature.state,
                "reason": feature.reason,
                "punctuation_removed_nfkc_casefold": True,
                "reference_characters": len(normalized_reference),
                "substitutions": subs,
                "deletions": dels,
                "insertions": ins,
                "text_missing": bool(reference) and not actual,
                "silence_false_transcript": scope == "silence" and bool(actual),
                "audio_seconds": duration,
                "inference_seconds": seconds,
                "real_time_factor": seconds / duration if duration else None,
                "process_metrics": [asdict(row) for row in performance],
                "timestamps": [
                    {
                        "start_us": segment.start_us,
                        "end_us": segment.end_us,
                        "granularity": segment.timestamp_granularity,
                    }
                    for segment in feature.segments
                ],
                "unsupported_timestamp_accuracy": "NO_TRUSTED_REFERENCE_TIMESTAMPS",
            }
        )
        local.append(
            {"id": asset_id, "reference": reference, "feature": feature.model_dump(mode="json")}
        )
        print(f"{asset_id} {scope}: {feature.state} {feature.reason}", flush=True)
    real = rows[: len(licensed)]
    errors = {
        name: sum(row[name] for row in real)
        for name in ("substitutions", "deletions", "insertions")
    }
    reference_chars = sum(row["reference_characters"] for row in real)
    report = {
        "schema_version": "coframe.cosense-asr-evaluation/v1",
        "scope": "AISHELL-1 APACHE-2.0 ENGINEERING SUBSET FROM TRAIN SPLIT",
        "license_reference": "https://openslr.org/33/",
        "model": WHISPER.model_dump(mode="json"),
        "reference_characters": reference_chars,
        **errors,
        "cer": sum(errors.values()) / reference_chars,
        "missing_transcripts": sum(row["text_missing"] for row in real),
        "silence_false_transcripts": sum(row["silence_false_transcript"] for row in rows),
        "timestamp_accuracy": "NOT_EVALUATED_NO_TRUSTED_REFERENCE_TIMESTAMPS",
        "rows": rows,
        "external_media_upload": False,
    }
    write_json(output / "asr-metrics.json", report)
    write_json(output / "asr-transcripts-local.json", local)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path, default=BASE / "models")
    parser.add_argument("--source", type=Path, default=BASE / "asr-source")
    args = parser.parse_args()
    run(args.output, args.models, args.source)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
