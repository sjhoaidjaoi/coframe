"""CoQuality multidimensional technical quality and suspected-invalid intervals."""

from coquality.cokey_adapter import apply_formal_quality, select_with_formal_quality
from coquality.contracts import (
    CoQualityConfig,
    CoQualityResult,
    InvalidInterval,
    QualityComponent,
    QualityWindow,
    UncertaintyInterval,
)
from coquality.core import CoQuality, CoQualityCancelled

VERSION = "coframe.coquality/v0.1.1"

__all__ = [
    "VERSION",
    "CoQuality",
    "CoQualityCancelled",
    "CoQualityConfig",
    "CoQualityResult",
    "InvalidInterval",
    "QualityComponent",
    "QualityWindow",
    "UncertaintyInterval",
    "apply_formal_quality",
    "select_with_formal_quality",
]
