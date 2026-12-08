"""Licensed-media audio probing and bounded FFmpeg PCM decoding."""

from coframe_evaluation.coaudio.config import (
    FROZEN_CONFIG,
    load_frozen,
    source_files,
    source_sha256,
)
from coframe_evaluation.coaudio.decoder import (
    AudioDecodeError,
    AudioProbe,
    AudioRights,
    analyze_authorized_audio,
    decode_pcm,
    probe_audio,
)

__all__ = [
    "FROZEN_CONFIG",
    "AudioDecodeError",
    "AudioProbe",
    "AudioRights",
    "analyze_authorized_audio",
    "decode_pcm",
    "load_frozen",
    "probe_audio",
    "source_files",
    "source_sha256",
]
