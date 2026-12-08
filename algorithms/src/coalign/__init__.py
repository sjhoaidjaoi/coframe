"""CoAlign robust cross-device timing evidence and graph optimization."""

from coalign.contracts import (
    AlignmentComponent,
    AlignmentEdge,
    AlignmentResult,
    CoAlignAsset,
    CoAlignConfig,
    EvidencePoint,
    PairEvidence,
    TimeTransform,
    rational_round_us,
)
from coalign.core import CoAlign

VERSION = "coframe.coalign/v0.1.1"

__version__ = "0.1.1"
__all__ = [
    "VERSION",
    "AlignmentComponent",
    "AlignmentEdge",
    "AlignmentResult",
    "CoAlign",
    "CoAlignAsset",
    "CoAlignConfig",
    "EvidencePoint",
    "PairEvidence",
    "TimeTransform",
    "rational_round_us",
]
