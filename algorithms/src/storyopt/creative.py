"""Creative-value, pacing, continuity and story-beat signals for StoryOpt v0.3."""

from __future__ import annotations

# ruff: noqa: RUF001
import statistics
from dataclasses import dataclass
from itertools import pairwise

from storyopt.contracts import (
    ClipCandidate,
    CreationIntent,
    NarrativeBeatKind,
    ShotScale,
    StoryBeatPlan,
    StoryNarrativePlan,
    StoryOptConfig,
    clamp,
)

_LOW_VALUE_TERMS = (
    "road",
    "street",
    "traffic",
    "empty",
    "waiting",
    "floor",
    "ground",
    "wall",
    "sign",
    "static",
    "blank",
    "道路",
    "马路",
    "交通",
    "等待",
    "地面",
    "墙面",
    "静止",
)
_HIGHLIGHT_TERMS = (
    "food",
    "market",
    "dance",
    "performer",
    "performance",
    "ceremony",
    "celebrate",
    "friends",
    "people",
    "smile",
    "sunset",
    "food",
    "activity",
    "market",
    "食物",
    "市场",
    "朋友",
    "人物",
    "笑",
    "日落",
    "活动",
    "颁奖",
    "表演",
    "舞蹈",
    "毕业",
    "校园",
    "旅行",
)
_CLOSE_TERMS = (
    "close",
    "portrait",
    "face",
    "person",
    "hand",
    "food",
    "product",
    "speaker",
    "特写",
    "人物",
    "手",
    "食物",
    "商品",
    "舞台",
)
_WIDE_TERMS = (
    "wide",
    "establishing",
    "landscape",
    "street",
    "road",
    "crowd",
    "market",
    "building",
    "全景",
    "风景",
    "街",
    "市场",
    "建筑",
    "校园",
)
_RISK_PENALTIES = {
    "BLACK_SCREEN": 0.45,
    "BLACK": 0.45,
    "MOTION_UNSTABLE": 0.22,
    "MOTION_BLUR": 0.24,
    "BLUR": 0.18,
    "OCCLUSION": 0.16,
    "FREEZE": 0.28,
    "OVEREXPOSED": 0.12,
    "UNDEREXPOSED": 0.12,
}


@dataclass(frozen=True, slots=True)
class StyleProfile:
    preferred_clip_us: int
    minimum_clip_us: int
    maximum_clip_us: int
    transition_us: int
    opening_beat: NarrativeBeatKind
    structure: str


@dataclass(frozen=True, slots=True)
class CandidateCreativeSignals:
    content_value: float
    low_value: float
    information_density: float
    shot_scale: ShotScale
    meaningful_audio: bool


@dataclass(frozen=True, slots=True)
class SequenceCreativeSignals:
    content_value: float
    continuity: float
    music_sync: float
    low_value_penalty: float
    abrupt_cut_penalty: float
    pacing_fit: float


@dataclass(frozen=True, slots=True)
class ClipCreativeMetadata:
    narrative_beat: NarrativeBeatKind
    shot_scale: ShotScale
    creative_value: float
    motion_effect: str


def style_profile(intent: CreationIntent, config: StoryOptConfig) -> StyleProfile:
    if intent.style in {"LIGHT", "ENERGETIC"}:
        preferred, minimum, transition = 3_200_000, 1_600_000, 450_000
        maximum = 7_500_000
        opening: NarrativeBeatKind = "COLD_OPEN"
        structure = "COLD_OPEN_TO_RESOLUTION"
    elif intent.style == "CINEMATIC":
        preferred, minimum, transition = 5_500_000, 3_000_000, 850_000
        maximum = 10_000_000
        opening = "ESTABLISHING"
        structure = "ESTABLISH_DEVELOP_RESOLVE"
    elif intent.style == "DOCUMENTARY":
        preferred, minimum, transition = 5_000_000, 2_800_000, 600_000
        maximum = 10_000_000
        opening = "ESTABLISHING"
        structure = "CAMPUS_RECORD" if intent.theme == "校园活动" else "ESTABLISH_DEVELOP_RESOLVE"
    else:
        preferred, minimum, transition = 4_800_000, 2_600_000, 700_000
        maximum = 9_000_000
        opening = "ESTABLISHING"
        structure = "CALM_JOURNEY"
    if intent.narrative_mode == "HIGHLIGHT_REEL":
        structure = "HIGHLIGHT_ARC"
    return StyleProfile(
        preferred_clip_us=preferred,
        minimum_clip_us=max(config.minimum_clip_duration_us, minimum),
        maximum_clip_us=min(config.maximum_clip_duration_us, maximum),
        transition_us=min(config.transition_duration_us, transition),
        opening_beat=opening,
        structure=structure,
    )


def _text(candidate: ClipCandidate) -> str:
    return " ".join(
        (
            candidate.event_title,
            *candidate.labels,
            *candidate.semantic_evidence,
            *candidate.audio_evidence,
            *candidate.reasons,
        )
    ).casefold()


def _term_hits(text: str, terms: tuple[str, ...]) -> int:
    return sum(term.casefold() in text for term in terms)


def infer_shot_scale(candidate: ClipCandidate) -> ShotScale:
    text = _text(candidate)
    close = _term_hits(text, _CLOSE_TERMS)
    wide = _term_hits(text, _WIDE_TERMS)
    if close > wide:
        return "CLOSE"
    if wide > close:
        return "WIDE"
    if candidate.labels or candidate.evidence_windows:
        return "MEDIUM"
    return "UNKNOWN"


def candidate_signals(
    candidate: ClipCandidate,
    intent: CreationIntent,
    profile: StyleProfile,
) -> CandidateCreativeSignals:
    text = _text(candidate)
    label_count = len(
        {
            *candidate.labels,
            *candidate.semantic_evidence,
            *(
                label
                for window in candidate.evidence_windows
                for label in (*window.scene_labels, *window.activity_labels)
            ),
        }
    )
    evidence_count = len(candidate.evidence_windows)
    keyframe_count = len(candidate.keyframe_ids)
    information = clamp(
        0.18 * min(4, label_count) + 0.10 * min(5, evidence_count) + 0.05 * min(4, keyframe_count)
    )
    low_value = clamp(_term_hits(text, _LOW_VALUE_TERMS) * 0.28)
    if low_value and candidate.duration_us > profile.preferred_clip_us:
        low_value = clamp(low_value + 0.25)
    highlight = clamp(_term_hits(text, _HIGHLIGHT_TERMS) * 0.12)
    quality = candidate.quality if candidate.quality is not None else 0.45
    duration_fit = clamp(
        1.0
        - abs(candidate.duration_us - profile.preferred_clip_us)
        / max(profile.preferred_clip_us, profile.maximum_clip_us)
    )
    risk = clamp(
        sum(
            penalty
            for risk_name, penalty in _RISK_PENALTIES.items()
            if any(risk_name.casefold() in item.casefold() for item in candidate.quality_risks)
        )
    )
    focus_bonus = 0.12 if any(term.casefold() in text for term in intent.focus_events) else 0.0
    meaningful_audio = bool(candidate.audio_evidence or candidate.subtitles)
    value = clamp(
        0.20 * candidate.relevance
        + 0.17 * quality
        + 0.14 * candidate.event_importance
        + 0.20 * information
        + 0.10 * duration_fit
        + highlight
        + focus_bonus
        + (0.04 if meaningful_audio else 0.0)
        - low_value
        - risk
    )
    return CandidateCreativeSignals(
        content_value=value,
        low_value=low_value,
        information_density=information,
        shot_scale=infer_shot_scale(candidate),
        meaningful_audio=meaningful_audio,
    )


def _label_overlap(left: ClipCandidate, right: ClipCandidate) -> float:
    left_labels = {item.casefold() for item in (*left.labels, *left.semantic_evidence)}
    right_labels = {item.casefold() for item in (*right.labels, *right.semantic_evidence)}
    if not left_labels or not right_labels:
        return 0.0
    return len(left_labels & right_labels) / len(left_labels | right_labels)


def _nearest_beat_distance(
    time_us: int,
    beat_positions_us: tuple[int, ...],
) -> int | None:
    if not beat_positions_us:
        return None
    return min(abs(time_us - beat_us) for beat_us in beat_positions_us)


def sequence_signals(
    selected: tuple[ClipCandidate, ...],
    intent: CreationIntent,
    config: StoryOptConfig,
    profile: StyleProfile,
    *,
    duration_us: int,
) -> SequenceCreativeSignals:
    if not selected:
        return SequenceCreativeSignals(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    values = tuple(candidate_signals(row, intent, profile) for row in selected)
    content = sum(row.content_value for row in values) / len(values)
    low_value = sum(row.low_value for row in values) / len(values)
    continuity_rows: list[float] = []
    abrupt_rows: list[float] = []
    for left, right in pairwise(selected):
        same_event = left.event_id == right.event_id
        overlap = _label_overlap(left, right)
        duration_similarity = clamp(
            1.0
            - abs(left.duration_us - right.duration_us)
            / max(1, left.duration_us, right.duration_us)
        )
        continuity_rows.append(
            clamp((0.34 if same_event else 0.16) + 0.36 * overlap + 0.18 * duration_similarity)
        )
        value_drop = max(
            0.0,
            candidate_signals(left, intent, profile).content_value
            - candidate_signals(right, intent, profile).content_value,
        )
        abrupt = clamp(
            value_drop * 0.55
            + (0.35 if min(left.duration_us, right.duration_us) < profile.minimum_clip_us else 0)
            + (0.20 if left.event_id != right.event_id and overlap == 0 else 0)
        )
        abrupt_rows.append(abrupt)
    continuity = sum(continuity_rows) / len(continuity_rows) if continuity_rows else 1.0
    abrupt = sum(abrupt_rows) / len(abrupt_rows) if abrupt_rows else 0.0
    durations = [row.duration_us for row in selected]
    median = statistics.median(durations)
    pacing_fit = clamp(
        1.0 - abs(median - profile.preferred_clip_us) / max(profile.preferred_clip_us, 1)
    )
    music_sync = 0.5
    if intent.music_preference != "NONE" and duration_us > 0:
        # Exact beat positions are evaluated after music selection in core.
        # This neutral prior avoids pretending a match without analyzed beats.
        music_sync = 0.5
    return SequenceCreativeSignals(
        content_value=content,
        continuity=continuity,
        music_sync=music_sync,
        low_value_penalty=low_value,
        abrupt_cut_penalty=abrupt,
        pacing_fit=pacing_fit,
    )


def music_sync_score(
    clip_end_times_us: tuple[int, ...],
    beat_positions_us: tuple[int, ...],
    transition_us: int,
) -> float:
    distances = [
        distance
        for time_us in clip_end_times_us[:-1]
        if (distance := _nearest_beat_distance(time_us, beat_positions_us)) is not None
    ]
    if not distances:
        return 0.5
    tolerance = max(120_000, transition_us)
    return sum(clamp(1.0 - distance / tolerance) for distance in distances) / len(distances)


def _title_and_logline(intent: CreationIntent) -> tuple[str, str]:
    if intent.theme == "校园活动":
        return "校园的一天", "从环境与人物开始，展开活动过程，最后落在共同经历。"
    if intent.style in {"LIGHT", "ENERGETIC"}:
        return "轻快旅途", "以一个高光开场，快速展开不同活动，最后回到轻松收束。"
    if intent.style == "CINEMATIC":
        return "沿途的光", "先建立空间，再逐步展开人物和活动，在高光后缓慢收束。"
    return "慢慢走过", "以环境建立开场，保留完整动作和场景氛围，最后自然收尾。"


def build_story_plan(
    selected: tuple[ClipCandidate, ...],
    clip_ids: tuple[str, ...],
    clip_outputs: tuple[tuple[int, int], ...],
    intent: CreationIntent,
    profile: StyleProfile,
) -> tuple[StoryNarrativePlan, dict[str, ClipCreativeMetadata]]:
    if not selected:
        raise ValueError("Story planning requires selected clips")
    values = tuple(candidate_signals(row, intent, profile) for row in selected)
    peak_index = max(
        range(len(selected)),
        key=lambda index: values[index].content_value,
    )
    kinds: list[NarrativeBeatKind] = ["DEVELOPMENT"] * len(selected)
    kinds[0] = profile.opening_beat
    if len(selected) >= 5:
        kinds[1] = "ESTABLISHING"
    kinds[-1] = "RESOLUTION"
    if peak_index not in {0, len(selected) - 1}:
        kinds[peak_index] = (
            "ACTIVITY_PEAK"
            if intent.style in {"LIGHT", "ENERGETIC"} or intent.narrative_mode == "HIGHLIGHT_REEL"
            else "EMOTIONAL_PEAK"
        )
    labels = {
        "COLD_OPEN": ("开场", "用高信息量画面快速吸引注意"),
        "ESTABLISHING": ("环境", "建立地点、人物和活动语境"),
        "DEVELOPMENT": ("展开", "推进事件和动作，不连续重复相似内容"),
        "ACTIVITY_PEAK": ("活动高光", "保留最重要的活动或动作高光"),
        "EMOTIONAL_PEAK": ("情绪高光", "突出情绪与人物关系，而非只追求技术质量"),
        "RESOLUTION": ("收束", "用较完整的画面自然结束影片"),
    }
    metadata: dict[str, ClipCreativeMetadata] = {}
    for index, (candidate, signals) in enumerate(zip(selected, values, strict=True)):
        motion = "NONE"
        if (index == 0 and intent.style in {"LIGHT", "ENERGETIC", "CINEMATIC"}) or (
            index == peak_index and signals.content_value >= 0.55
        ):
            motion = "PUSH_IN"
        elif index == len(selected) - 1:
            motion = "PUSH_OUT"
        metadata[candidate.candidate_id] = ClipCreativeMetadata(
            narrative_beat=kinds[index],
            shot_scale=signals.shot_scale,
            creative_value=signals.content_value,
            motion_effect=motion,
        )
    beats: list[StoryBeatPlan] = []
    start = 0
    while start < len(selected):
        kind = kinds[start]
        end = start + 1
        while end < len(selected) and kinds[end] == kind:
            end += 1
        label, purpose = labels[kind]
        beats.append(
            StoryBeatPlan(
                beat_id=f"beat-{len(beats) + 1}",
                kind=kind,
                label=label,
                purpose=purpose,
                clip_ids=clip_ids[start:end],
                output_start_us=clip_outputs[start][0],
                output_end_us=clip_outputs[end - 1][1],
            )
        )
        start = end
    title, logline = _title_and_logline(intent)
    return (
        StoryNarrativePlan(
            title=title,
            logline=logline,
            structure=profile.structure,  # type: ignore[arg-type]
            beats=tuple(beats),
            style_curve=tuple(row.content_value for row in values),
        ),
        metadata,
    )


__all__ = [
    "CandidateCreativeSignals",
    "ClipCreativeMetadata",
    "SequenceCreativeSignals",
    "ShotScale",
    "StyleProfile",
    "build_story_plan",
    "candidate_signals",
    "infer_shot_scale",
    "music_sync_score",
    "sequence_signals",
    "style_profile",
]
