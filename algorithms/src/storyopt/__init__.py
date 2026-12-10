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
    LocalEvidenceWindow,
    LocalFrameSample,
    MotionEffect,
    MusicAsset,
    NarrativeBeatKind,
    SourceSubtitle,
    StoryBeatPlan,
    StoryNarrativePlan,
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
from storyopt.music import MusicAnalysis, analyze_music_samples
from storyopt.render_plan import build_story_render_plan, quantize_frame
from storyopt.render_preview import to_hard_cut_preview_plan
from storyopt.validation import constraint_report, evaluate_constraint, validate_timeline

VERSION = ALGORITHM_VERSION
__version__ = "0.3.0"

__all__ = [
    "ALGORITHM_VERSION",
    "VERSION",
    "AudioTrackPlan",
    "ClipCandidate",
    "CreationIntent",
    "EventPlanningRecord",
    "HardConstraint",
    "LocalEvidenceWindow",
    "LocalFrameSample",
    "MotionEffect",
    "MusicAnalysis",
    "MusicAsset",
    "NarrativeBeatKind",
    "SourceSubtitle",
    "StoryBeatPlan",
    "StoryNarrativePlan",
    "StoryOptConfig",
    "StoryOptInput",
    "StoryOptResult",
    "StoryTimeline",
    "TimelineClip",
    "TimelineValidation",
    "TransitionPlan",
    "analyze_music_samples",
    "build_clip_candidates",
    "build_story_render_plan",
    "constraint_report",
    "enrich_subtitles",
    "evaluate_constraint",
    "event_planning_records",
    "materialize_selection",
    "optimize_story",
    "parse_authorized_model_text",
    "parse_intent",
    "quantize_frame",
    "to_hard_cut_preview_plan",
    "validate_timeline",
]
