"""Autonomous multi-view semantic event graph construction."""

from eventgraph.contracts import (
    EventAssociation,
    EventCandidate,
    EventCandidateV2,
    EventEdge,
    EventEvidenceWindow,
    EventFrameSample,
    EventGraphConfig,
    EventGraphResult,
    EventGraphResultV2,
    EventRecord,
    EventShot,
    EventSignal,
    EventUserConstraint,
)
from eventgraph.core import ALGORITHM_VERSION, EventGraph

VERSION = ALGORITHM_VERSION
__version__ = "0.1.1"

__all__ = [
    "VERSION",
    "EventAssociation",
    "EventCandidate",
    "EventCandidateV2",
    "EventEdge",
    "EventEvidenceWindow",
    "EventFrameSample",
    "EventGraph",
    "EventGraphConfig",
    "EventGraphResult",
    "EventGraphResultV2",
    "EventRecord",
    "EventShot",
    "EventSignal",
    "EventUserConstraint",
]
