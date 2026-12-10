"""Generate deterministic project-owned music beds for Phase 07.1 experiments."""

# ruff: noqa: S603

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from storyopt import analyze_music_samples

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".tools/phase-07-1/assets/music"
SAMPLE_RATE = 48_000


def envelope(length: int, attack: float, release: float) -> np.ndarray:
    attack_frames = max(1, round(attack * SAMPLE_RATE))
    release_frames = max(1, round(release * SAMPLE_RATE))
    attack_curve = np.linspace(0.0, 1.0, attack_frames, endpoint=False)
    release_curve = np.linspace(1.0, 0.0, release_frames, endpoint=True)
    sustain = np.ones(max(0, length - attack_frames - release_frames))
    result = np.concatenate((attack_curve, sustain, release_curve))
    if result.size < length:
        result = np.pad(result, (0, length - result.size))
    return result[:length]


def tone(
    frequency: float,
    duration: float,
    *,
    amplitude: float,
    waveform: str = "sine",
    attack: float = 0.02,
    release: float = 0.18,
) -> np.ndarray:
    length = round(duration * SAMPLE_RATE)
    times = np.arange(length) / SAMPLE_RATE
    phase = 2 * np.pi * frequency * times
    if waveform == "triangle":
        signal = 2 * np.arcsin(np.sin(phase)) / np.pi
    elif waveform == "warm":
        signal = 0.70 * np.sin(phase) + 0.20 * np.sin(phase * 2) + 0.10 * np.sin(phase * 0.5)
    else:
        signal = np.sin(phase)
    return amplitude * signal * envelope(length, attack, release)


def add_at(target: np.ndarray, source: np.ndarray, start_seconds: float) -> None:
    start = max(0, round(start_seconds * SAMPLE_RATE))
    end = min(target.size, start + source.size)
    if end > start:
        target[start:end] += source[: end - start]


def composition(name: str, duration: float) -> tuple[np.ndarray, dict[str, object]]:
    rng = np.random.default_rng(71 if name == "light" else 171)
    samples = np.zeros(round(duration * SAMPLE_RATE), dtype=np.float64)
    if name == "light":
        bpm = 118.0
        chord_roots = (261.63, 196.00, 220.00, 174.61)
        chord_intervals = ((0, 4, 7), (0, 4, 7), (0, 3, 7), (0, 4, 7))
        melody_scale = (523.25, 587.33, 659.25, 783.99, 880.00)
    else:
        bpm = 72.0
        chord_roots = (220.00, 174.61, 261.63, 196.00)
        chord_intervals = ((0, 3, 7), (0, 4, 7), (0, 4, 7), (0, 4, 7))
        melody_scale = (440.00, 523.25, 587.33, 659.25, 783.99)
    beat = 60.0 / bpm
    bar = beat * 4
    bar_count = int(np.ceil(duration / bar))
    for bar_index in range(bar_count):
        bar_start = bar_index * bar
        root = chord_roots[bar_index % len(chord_roots)]
        intervals = chord_intervals[bar_index % len(chord_intervals)]
        chord_duration = min(bar * 1.08, duration - bar_start)
        for interval in intervals:
            add_at(
                samples,
                tone(
                    root * 2 ** (interval / 12),
                    chord_duration,
                    amplitude=0.045 if name == "light" else 0.070,
                    waveform="warm",
                    attack=0.08 if name == "light" else 0.35,
                    release=0.25 if name == "light" else 0.8,
                ),
                bar_start,
            )
        for beat_index in range(4):
            at = bar_start + beat_index * beat
            if at >= duration:
                break
            if name == "light" or beat_index in {0, 1, 2, 3}:
                kick_length = 0.13
                length = round(kick_length * SAMPLE_RATE)
                times = np.arange(length) / SAMPLE_RATE
                kick = (
                    (0.15 if name == "light" else 0.085)
                    * np.sin(2 * np.pi * (58 + 55 * np.exp(-times * 28)) * times)
                    * np.exp(-times * 18)
                )
                add_at(samples, kick, at)
            if name == "light" and beat_index in {1, 3}:
                noise = rng.normal(size=round(0.10 * SAMPLE_RATE))
                noise *= np.exp(-np.arange(noise.size) / SAMPLE_RATE * 35)
                add_at(samples, noise * 0.045, at)
            if name == "light":
                for half in (0.0, 0.5):
                    hat = rng.normal(size=round(0.035 * SAMPLE_RATE))
                    hat *= np.exp(-np.arange(hat.size) / SAMPLE_RATE * 110)
                    add_at(samples, hat * 0.018, at + half * beat)
        note_step = beat if name == "light" else beat * 1.5
        note_index = 0
        while bar_start + note_index * note_step < min(duration, bar_start + bar):
            if name == "light" or note_index % 2 == 0:
                note = melody_scale[int(rng.integers(0, len(melody_scale)))]
                add_at(
                    samples,
                    tone(
                        note,
                        min(note_step * 0.82, 0.8),
                        amplitude=0.055 if name == "light" else 0.040,
                        waveform="triangle",
                        attack=0.015,
                        release=0.12 if name == "light" else 0.30,
                    ),
                    bar_start + note_index * note_step,
                )
            note_index += 1
    peak = float(np.max(np.abs(samples)))
    if peak:
        samples *= 0.70 / peak
    left = samples.copy()
    right = np.roll(samples, 97) * 0.96
    stereo = np.stack((left, right), axis=1)
    metadata = {
        "name": name,
        "sample_rate_hz": SAMPLE_RATE,
        "duration_us": round(duration * 1_000_000),
        "bpm_ground_truth": bpm,
    }
    return stereo, metadata


def write_wav(path: Path, samples: np.ndarray) -> None:
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = np.round(pcm * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm.tobytes())


def encode(ffmpeg: Path, source: Path, target: Path, color: str) -> None:
    subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:r=30",
            "-i",
            str(source),
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
    )


def encoded_duration_us(ffprobe: Path, path: Path) -> int:
    completed = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return round(float(completed.stdout.strip()) * 1_000_000)


def main() -> int:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    ffmpeg = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
    ffprobe = ROOT / ".tools/ffmpeg/9.1/bin/ffprobe.exe"
    manifest_rows: list[dict[str, object]] = []
    for name, duration, color, music_id in (
        ("light", 34.0, "0x173c3d", "music-light-v2"),
        ("calm", 38.0, "0x273243", "music-calm-v2"),
    ):
        samples, metadata = composition(name, duration)
        analysis = analyze_music_samples(
            samples.mean(axis=1),
            sample_rate_hz=SAMPLE_RATE,
        )
        target = OUTPUT / f"music-{name}-v2.mp4"
        with tempfile.TemporaryDirectory(prefix="coframe-phase071-music-") as directory:
            wav_path = Path(directory) / f"music-{name}.wav"
            write_wav(wav_path, samples)
            encode(ffmpeg, wav_path, target, color)
        metadata["duration_us"] = encoded_duration_us(ffprobe, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        manifest_rows.append(
            {
                "music_id": music_id,
                **metadata,
                "file_path": target.name,
                "file_sha256": digest,
                "tempo_bpm": analysis.tempo_bpm,
                "beat_confidence": analysis.beat_confidence,
                "beat_positions_us": list(analysis.beat_positions_us),
                "downbeat_positions_us": list(analysis.downbeat_positions_us),
                "energy_curve": list(analysis.energy_curve),
                "mood": list(analysis.mood),
                "license_id": "PROJECT_OWNED_COMPOSITION_V1",
                "attribution": "Deterministic synthesis composed in CoFrame Phase 07.1",
                "authorization_ref": f"phase071-project-owned:{music_id}:v1",
                "authorization_version": 1,
                "internal_use_authorized": True,
                "derivative_authorized": True,
                "export_authorized": True,
                "withdrawn": False,
            }
        )
    document = {
        "schema_version": "coframe.phase071-music-library/v1",
        "assets": manifest_rows,
        "classification": "PROJECT_OWNED_SYNTHESIZED_MUSIC",
    }
    path = OUTPUT / "music-library.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
