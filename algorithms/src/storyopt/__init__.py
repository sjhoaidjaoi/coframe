"""Intent-driven constrained narrative planning."""

from storyopt.candidates import (
    build_clip_candidates,
    enrich_subtitles,
    event_planning_records,
)
from storyopt.contracts import (
    AudioTrackPlan,
    ClipCandidate,
    CreationIntent,
    EventPlanningRecord,
    HardConstraint,
    MusicAsset,
    SourceSubtitle,
    StoryOptConfig,
    StoryOptInput,
    StoryOptResult,
    StoryTimeline,
    TimelineClip,
    TimelineValidation,
    TransitionPlan,
)
from storyopt.core import ALGORITHM_VERSION, materialize_selection, optimize_story
from storyopt.intent import parse_authorized_model_text, parse_intent
from storyopt.render_preview import to_hard_cut_preview_plan
from storyopt.validation import validate_timeline

VERSION = ALGORITHM_VERSION
__version__ = "0.1.0"

__all__ = [
    "ALGORITHM_VERSION",
    "VERSION",
    "AudioTrackPlan",
    "ClipCandidate",
    "CreationIntent",
    "EventPlanningRecord",
    "HardConstraint",
    "MusicAsset",
    "SourceSubtitle",
    "StoryOptConfig",
    "StoryOptInput",
    "StoryOptResult",
    "StoryTimeline",
    "TimelineClip",
    "TimelineValidation",
    "TransitionPlan",
    "build_clip_candidates",
    "enrich_subtitles",
    "event_planning_records",
    "materialize_selection",
    "optimize_story",
    "parse_authorized_model_text",
    "parse_intent",
    "to_hard_cut_preview_plan",
    "validate_timeline",
]
