"""CoKey adaptive representative keyframe selection."""

from cokey.contracts import (
    BudgetInformation,
    CokeyConfig,
    CokeyResult,
    CokeyShot,
    CoverageEvidence,
    FormalQualityReference,
    Keyframe,
    KeyframeQuality,
    RedundancyEvidence,
    UncoveredShot,
)
from cokey.selector import CandidateCollection, CoKey, CokeyCancelled, SelectionMethod

VERSION = "coframe.cokey/v0.1.1"

__all__ = [
    "VERSION",
    "BudgetInformation",
    "CandidateCollection",
    "CoKey",
    "CokeyCancelled",
    "CokeyConfig",
    "CokeyResult",
    "CokeyShot",
    "CoverageEvidence",
    "FormalQualityReference",
    "Keyframe",
    "KeyframeQuality",
    "RedundancyEvidence",
    "SelectionMethod",
    "UncoveredShot",
]
