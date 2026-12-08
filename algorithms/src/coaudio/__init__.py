"""CoAudio robust local audio features, timing evidence and fingerprint matching."""

from coaudio.contracts import (
    ALGORITHM_VERSION,
    AudioAnalysisResult,
    AudioFeatureConfig,
    AudioFingerprintObject,
    AudioMatchDiagnostics,
    AudioStreamMetadata,
    PcmClockRun,
)
from coaudio.core import AudioAnalysis, CoAudio, CoAudioCancelled
from coaudio.matching import match_fingerprints

VERSION = ALGORITHM_VERSION

__all__ = [
    "VERSION",
    "AudioAnalysis",
    "AudioAnalysisResult",
    "AudioFeatureConfig",
    "AudioFingerprintObject",
    "AudioMatchDiagnostics",
    "AudioStreamMetadata",
    "CoAudio",
    "CoAudioCancelled",
    "PcmClockRun",
    "match_fingerprints",
]
