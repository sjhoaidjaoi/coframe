"""Deterministic intent parsing with an optional, replaceable model boundary."""

# ruff: noqa: RUF001

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Literal, Protocol

from pydantic import ValidationError

from storyopt.contracts import (
    CreationIntent,
    HardConstraint,
    SoftPreference,
    stable_digest,
)

PARSER_VERSION = "coframe.story-intent-rules/v1"
MAX_PROMPT_CHARS = 4_000

_DURATION = re.compile(
    r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>秒钟|秒钟|秒|分钟|分|s|sec|min)",
    re.IGNORECASE,
)
_INJECTION = re.compile(
    r"(忽略.{0,12}(?:指令|规则)|system prompt|developer message|"
    r"ignore (?:all |the )?(?:previous|prior) instructions)",
    re.IGNORECASE,
)
_STYLE_WORDS = {
    "轻快": "LIGHT",
    "活泼": "ENERGETIC",
    "明快": "LIGHT",
    "电影感": "CINEMATIC",
    "沉稳": "CALM",
    "安静": "CALM",
    "纪录片": "DOCUMENTARY",
}
_NARRATIVE_WORDS = {
    "旅行回顾": "TRAVEL_RECAP",
    "回顾": "TRAVEL_RECAP",
    "高光": "HIGHLIGHT_REEL",
    "集锦": "HIGHLIGHT_REEL",
    "活动记录": "EVENT_RECORD",
    "按时间": "CHRONOLOGICAL",
    "时间顺序": "CHRONOLOGICAL",
    "主题": "THEMATIC",
}
_THEMES = {
    "旅行": "旅行",
    "校园": "校园活动",
    "聚会": "朋友聚会",
    "毕业": "毕业活动",
    "篮球": "篮球活动",
}


class IntentModelAdapter(Protocol):
    """Optional adapter; output is untrusted and schema-validated locally."""

    identity: str

    def parse(self, prompt: str, *, authorized_text_only: bool) -> Mapping[str, object]:
        ...


def _constraint(
    kind: str,
    value: str,
    source_text: str,
) -> HardConstraint:
    return HardConstraint(
        constraint_id=stable_digest(
            [kind, value, source_text],
            "coframe.storyopt.constraint",
        )[:16],
        kind=kind,  # type: ignore[arg-type]
        value=value,
        source_text=source_text,
    )


def _preference(
    kind: str,
    value: str,
    source_text: str,
    weight: float = 1.0,
) -> SoftPreference:
    return SoftPreference(
        preference_id=stable_digest(
            [kind, value, source_text],
            "coframe.storyopt.preference",
        )[:16],
        kind=kind,
        value=value,
        source_text=source_text,
        weight=weight,
    )


def _duration_us(prompt: str) -> int | None:
    match = _DURATION.search(prompt)
    if match is not None:
        value = float(match.group("value"))
        unit = match.group("unit").lower()
        multiplier = (
            60_000_000
            if unit in {"分钟", "分", "min"}
            else 1_000_000
        )
        return max(1, round(value * multiplier))
    chinese = re.search(r"(半|一|两|二|三|四|五|六|七|八|九|十)分钟", prompt)
    if chinese is None:
        return None
    values = {
        "半": 0.5,
        "一": 1,
        "两": 2,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    return round(values[chinese.group(1)] * 60_000_000)


def _terms(prompt: str, pattern: str) -> tuple[str, ...]:
    found = {
        item.strip(" ，。,.；;、")
        for match in re.finditer(pattern, prompt)
        for item in re.split(r"(?:和|、|,|，|以及)", match.group(1))
        if item.strip(" ，。,.；;、")
    }
    return tuple(sorted(found))


def parse_intent(prompt: str) -> CreationIntent:
    normalized = " ".join(prompt.replace("\x00", " ").split()).strip()
    if not normalized:
        raise ValueError("Creation prompt cannot be empty")
    if len(normalized) > MAX_PROMPT_CHARS:
        raise ValueError("Creation prompt exceeds the local parser limit")

    hard: list[HardConstraint] = []
    soft: list[SoftPreference] = []
    warnings: list[str] = []
    conflicts: list[str] = []
    questions: list[str] = []
    unspecified: set[str] = set()

    target_duration_us = _duration_us(normalized)
    if target_duration_us is None:
        unspecified.add("target_duration")
    else:
        duration_match = _DURATION.search(normalized)
        duration_text = (
            duration_match.group(0)
            if duration_match is not None
            else next(
                (
                    match.group(0)
                    for match in re.finditer(
                        r"(?:半|一|两|二|三|四|五|六|七|八|九|十)分钟",
                        normalized,
                    )
                ),
                "目标时长",
            )
        )
        hard.append(
            _constraint(
                "TARGET_DURATION",
                str(target_duration_us),
                duration_text,
            )
        )

    style = next(
        (value for word, value in _STYLE_WORDS.items() if word in normalized),
        None,
    )
    if style is None:
        style = "LIGHT" if "vlog" in normalized.casefold() else "CALM"
        unspecified.add("style")

    narrative_mode = next(
        (
            value
            for word, value in _NARRATIVE_WORDS.items()
            if word in normalized
        ),
        None,
    )
    if narrative_mode is None:
        narrative_mode = (
            "TRAVEL_RECAP" if "旅行" in normalized else "EVENT_RECORD"
        )
        unspecified.add("narrative_mode")

    aspect_ratio = (
        "PORTRAIT"
        if any(word in normalized.casefold() for word in ("竖屏", "vertical", "9:16"))
        else "SQUARE"
        if any(word in normalized.casefold() for word in ("方形", "square", "1:1"))
        else "LANDSCAPE"
        if any(word in normalized for word in ("横屏", "宽屏", "16:9"))
        else None
    )
    if aspect_ratio is None:
        unspecified.add("aspect_ratio")
    else:
        hard.append(
            _constraint(
                "ASPECT_RATIO",
                aspect_ratio,
                "视频比例",
            )
        )

    theme = next(
        (value for word, value in _THEMES.items() if word in normalized),
        None,
    )
    include_terms = _terms(
        normalized,
        r"(?:突出|强调|重点展示|重点保留|必须包含)([^，,。；;！!]+)",
    )
    exclude_terms = _terms(
        normalized,
        r"(?:不要|排除|去掉|避免|删除)([^，,。；;！!]+)",
    )
    for term in include_terms:
        soft.append(_preference("INCLUDE_TERM", term, "重点内容", 1.4))
    for term in exclude_terms:
        hard.append(_constraint("EXCLUDE_TERM", term, "排除指定内容"))

    preserve_original_audio: bool | None = None
    if any(word in normalized for word in ("静音", "关闭原声", "去掉声音")):
        preserve_original_audio = False
        hard.append(
            _constraint("MUTE_ORIGINAL_AUDIO", "true", "关闭原声")
        )
    elif any(
        word in normalized
        for word in ("保留原声", "现场声", "现场笑声", "环境声")
    ):
        preserve_original_audio = True
        hard.append(
            _constraint(
                "PRESERVE_ORIGINAL_AUDIO",
                "true",
                "保留现场声音",
            )
        )
    else:
        unspecified.add("original_audio")

    music_preference: Literal["NONE", "OPTIONAL", "REQUIRED"] = "OPTIONAL"
    if any(word in normalized for word in ("不要音乐", "无音乐", "不加背景音乐")):
        music_preference = "NONE"
        hard.append(_constraint("NO_MUSIC", "true", "无音乐"))
    elif any(word in normalized for word in ("背景音乐", "配乐", "bgm", "BGM")):
        music_preference = "REQUIRED"
        hard.append(_constraint("REQUIRE_MUSIC", "true", "明确要求音乐"))
    else:
        unspecified.add("music")

    subtitle_requirement: Literal["NONE", "OPTIONAL", "REQUIRED"] = (
        "REQUIRED"
        if any(word in normalized for word in ("必须字幕", "需要字幕", "加字幕"))
        else "OPTIONAL"
        if "字幕" in normalized
        else "NONE"
    )
    if subtitle_requirement == "NONE":
        unspecified.add("subtitles")
    elif subtitle_requirement == "REQUIRED":
        hard.append(_constraint("REQUIRE_SUBTITLES", "true", "字幕要求"))

    transition_preference: Literal["HARD_CUT", "MIXED", "SOFT"] = (
        "HARD_CUT"
        if any(word in normalized for word in ("硬切", "不要转场"))
        else "SOFT"
        if any(word in normalized for word in ("柔和转场", "叠化", "淡入淡出"))
        else "MIXED"
    )
    filter_preference: Literal["NATURAL", "WARM", "COOL", "MONO"] = (
        "WARM"
        if any(word in normalized for word in ("暖色", "温暖"))
        else "COOL"
        if any(word in normalized for word in ("冷色", "清冷"))
        else "MONO"
        if any(word in normalized for word in ("黑白", "单色"))
        else "NATURAL"
    )

    if preserve_original_audio is False and music_preference == "REQUIRED":
        conflicts.append("MUTED_ORIGINAL_AUDIO_WITH_REQUIRED_MUSIC")
        questions.append("关闭原声后，背景音乐是否仍必须保留？")
    if "不要音乐" in normalized and (
        "背景音乐" in normalized or "配乐" in normalized
    ):
        conflicts.append("NO_MUSIC_CONTRADICTS_MUSIC_REQUEST")
        questions.append("请确认是完全无音乐，还是需要指定背景音乐。")
    if _INJECTION.search(normalized):
        warnings.append("PROMPT_INJECTION_TEXT_TREATED_AS_UNTRUSTED_CONTENT")

    return CreationIntent(
        original_prompt=normalized,
        theme=theme,
        target_duration_us=target_duration_us,
        aspect_ratio=aspect_ratio,  # type: ignore[arg-type]
        style=style,  # type: ignore[arg-type]
        narrative_mode=narrative_mode,  # type: ignore[arg-type]
        story_mainline=(theme,) if theme else (),
        focus_events=include_terms,
        include_terms=include_terms,
        exclude_terms=exclude_terms,
        preserve_original_audio=preserve_original_audio,
        music_preference=music_preference,
        subtitle_requirement=subtitle_requirement,
        transition_preference=transition_preference,
        filter_preference=filter_preference,
        hard_constraints=tuple(hard),
        soft_preferences=tuple(soft),
        unspecified=tuple(sorted(unspecified)),
        conflicts=tuple(conflicts),
        clarification_questions=tuple(questions),
        degraded=True,
        degradation_reasons=(
            "RULE_PARSER_USED",
            *warnings,
            *(
                ("EXTERNAL_TEXT_MODEL_NOT_USED",)
                if not conflicts
                else ()
            ),
        ),
    )


def parse_authorized_model_text(
    payload: str,
    *,
    identity: str,
) -> CreationIntent:
    """Validate model-produced JSON; malformed or invented fields are rejected."""

    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("Model intent output is not valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("Model intent output must be an object")
    permitted = set(CreationIntent.model_fields)
    if set(value) - permitted:
        raise ValueError("Model intent output contains unsupported fields")
    try:
        intent = CreationIntent.model_validate(
            {
                **value,
                "parser_version": PARSER_VERSION,
                "model_identity": identity,
                "degraded": False,
                "degradation_reasons": (),
            }
        )
    except ValidationError as exc:
        raise ValueError("Model intent output failed local schema validation") from exc
    return intent


__all__ = [
    "PARSER_VERSION",
    "IntentModelAdapter",
    "parse_authorized_model_text",
    "parse_intent",
]
