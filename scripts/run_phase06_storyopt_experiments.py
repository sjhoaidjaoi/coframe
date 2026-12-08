"""Run reproducible controlled StoryOpt baselines, ablations and failure cases."""

from __future__ import annotations

# ruff: noqa: RUF001
import hashlib
import json
import platform
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from storyopt import ClipCandidate, EventPlanningRecord, StoryOptInput
from storyopt.baselines import remove_ablation, run_baselines
from storyopt.contracts import StoryOptConfig
from storyopt.evaluation import evaluate_baselines, evaluate_storyopt
from storyopt.intent import parse_intent

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/acceptance/evidence/phase-06/storyopt-experiments.json"
REAL = ROOT / "docs/acceptance/evidence/phase-06/real-timeline.json"


def _asset(name: str) -> UUID:
    digest = hashlib.sha256(name.encode()).digest()
    return UUID(bytes=digest[:16], version=4)


def _candidate(
    name: str,
    *,
    event_id: str,
    duration_us: int = 5_000_000,
    relevance: float = 0.78,
    quality: float = 0.82,
    viewpoint: str = "camera-a",
    labels: tuple[str, ...] = ("朋友", "旅行"),
    audio: bool = True,
    duplicate: str | None = None,
    alignment: str = "EXACT_SYNC",
    authorized: bool = True,
) -> ClipCandidate:
    reference = alignment == "EXACT_SYNC"
    return ClipCandidate(
        candidate_id=stable(name),
        event_graph_candidate_id=hashlib.sha256(
            f"graph:{name}".encode()
        ).hexdigest(),
        event_id=event_id,
        asset_id=_asset(name),
        source_sha256=hashlib.sha256(f"source:{name}".encode()).hexdigest(),
        shot_id=f"shot:{name}",
        viewpoint_id=viewpoint,
        source_start_us=0,
        source_end_us=duration_us,
        first_frame_index=0,
        last_frame_index=max(0, duration_us // 33_333),
        event_title=event_id.replace("-", " "),
        labels=labels,
        relevance=relevance,
        quality=quality,
        event_importance=0.85,
        duplicate_group_id=duplicate,
        duplicate_kind="VISUAL_NEAR_DUPLICATE" if duplicate else None,
        independent_view_evidence=reference,
        alignment_status=alignment,  # type: ignore[arg-type]
        reference_component_id="component-a" if reference else None,
        reference_start_us=0 if reference else None,
        reference_end_us=duration_us if reference else None,
        audio_evidence=("audio-token",) if audio else (),
        semantic_evidence=labels,
        content_evidence=labels,
        has_original_audio=audio,
        authorization_ok=authorized,
        authorization_refs=(f"grant:{name}",) if authorized else (),
        upstream_feature_identity=(f"fixture:{name}",),
        reasons=(
            "CONTROLLED_ENGINEERING_FIXTURE",
            "AUTHORIZED_INPUT" if authorized else "AUTHORIZATION_WITHDRAWN",
        ),
    )


def stable(value: str) -> str:
    return hashlib.sha256(
        f"coframe.phase06.fixture:{value}".encode()
    ).hexdigest()[:40]


def _input(
    prompt: str,
    candidates: tuple[ClipCandidate, ...],
    *,
    unknown_time: bool = False,
) -> StoryOptInput:
    events = tuple(
        EventPlanningRecord(
            event_id=event_id,
            title=f"{event_id} friends travel",
            labels=("朋友", "旅行"),
            importance=0.85 if index < 4 else 0.60,
            time_status=(
                "UNKNOWN"
                if unknown_time
                else "EXACT"
                if index % 2 == 0
                else "APPROXIMATE"
            ),
            core_start_ref_us=None if unknown_time else index * 10_000_000,
            core_end_ref_us=None if unknown_time else index * 10_000_000 + 5_000_000,
            must_include=False,
        )
        for index, event_id in enumerate(
            sorted(
                {
                    row.event_id
                    for row in candidates
                    if row.event_id is not None
                }
            )
        )
    )
    intent = parse_intent(prompt)
    return StoryOptInput(
        graph_run_id=UUID(
            bytes=hashlib.sha256(prompt.encode()).digest()[:16],
            version=4,
        ),
        graph_token=hashlib.sha256(f"graph:{prompt}".encode()).hexdigest(),
        graph_schema_version="coframe.eventgraph-result/v2",
        intent=intent,
        events=events,
        candidates=candidates,
        authorization_snapshot=tuple(
            sorted(
                {
                    ref
                    for row in candidates
                    for ref in row.authorization_refs
                }
            )
        ),
        config=StoryOptConfig(),
    )


def _cases() -> list[dict[str, object]]:
    travel_30 = tuple(
        _candidate(
            f"travel-{index}",
            event_id=f"event-{index}",
            duration_us=10_000_000,
            relevance=0.75 + index * 0.03,
        )
        for index in range(5)
    )
    campus_60 = tuple(
        _candidate(
            f"campus-{index}",
            event_id=f"campus-event-{index}",
            duration_us=10_000_000,
            relevance=0.70 + (index % 3) * 0.08,
            labels=("校园", "活动", "朋友"),
        )
        for index in range(8)
    )
    light = tuple(
        _candidate(
            f"light-{index}",
            event_id=f"light-event-{index}",
            duration_us=4_000_000,
            relevance=0.72 + index * 0.04,
            labels=("朋友", "日落", "互动"),
        )
        for index in range(7)
    )
    important = (
        _candidate("important-a", event_id="event-a", relevance=0.94),
        _candidate("important-b", event_id="event-b", relevance=0.91),
        _candidate("important-c", event_id="event-c", relevance=0.88),
        _candidate("filler", event_id="filler", relevance=0.30),
    )
    excluded = (
        _candidate("ad", event_id="event-ad", labels=("广告",)),
        _candidate("friends", event_id="event-friends", labels=("朋友",)),
        _candidate("sunset", event_id="event-sunset", labels=("日落",)),
    )
    audio = (
        _candidate("laugh", event_id="event-1", labels=("朋友笑声",)),
        _candidate("market", event_id="event-2", labels=("市场",)),
    )
    no_audio = (
        _candidate("silent-a", event_id="event-1", audio=False),
        _candidate("silent-b", event_id="event-2", audio=False),
    )
    no_music = (
        _candidate("music-a", event_id="event-1"),
        _candidate("music-b", event_id="event-2"),
    )
    duplicate = (
        _candidate(
            "duplicate-a",
            event_id="event-1",
            duplicate="d" * 64,
        ),
        _candidate(
            "duplicate-b",
            event_id="event-1",
            duplicate="d" * 64,
        ),
        _candidate("duplicate-c", event_id="event-2"),
    )
    multiview = (
        _candidate("view-a", event_id="event-1", viewpoint="camera-a"),
        _candidate("view-b", event_id="event-1", viewpoint="camera-b"),
        _candidate("view-c", event_id="event-2", viewpoint="camera-c"),
    )
    unknown = (
        _candidate(
            "unknown-a",
            event_id="event-1",
            alignment="UNKNOWN",
        ),
        _candidate(
            "unknown-b",
            event_id="event-2",
            alignment="UNKNOWN",
        ),
    )
    conflict = (
        _candidate("conflict-a", event_id="event-1"),
        _candidate("conflict-b", event_id="event-2"),
    )
    withdrawn = (
        _candidate(
            "withdrawn",
            event_id="event-1",
            authorized=False,
        ),
    )
    short = (_candidate("short", event_id="event-1", duration_us=5_000_000),)
    return [
        {
            "case": "30s_travel_highlight",
            "prompt": "剪一个30秒旅行高光视频，轻快，保留现场声",
            "input": _input(
                "剪一个30秒旅行高光视频，轻快，保留现场声",
                travel_30,
            ),
        },
        {
            "case": "60s_campus_recap",
            "prompt": "剪一个一分钟校园活动回顾，保留原声",
            "input": _input(
                "剪一个一分钟校园活动回顾，保留原声",
                campus_60,
            ),
        },
        {
            "case": "light_vlog",
            "prompt": "20秒轻快vlog，突出朋友互动和日落",
            "input": _input(
                "20秒轻快vlog，突出朋友互动和日落",
                light,
            ),
        },
        {
            "case": "preserve_important_events",
            "prompt": "15秒，重点保留朋友互动",
            "input": _input("15秒，重点保留朋友互动", important),
        },
        {
            "case": "exclude_requested_content",
            "prompt": "10秒，排除广告，突出朋友和日落",
            "input": _input("10秒，排除广告，突出朋友和日落", excluded),
        },
        {
            "case": "preserve_original_audio",
            "prompt": "10秒，保留现场笑声",
            "input": _input("10秒，保留现场笑声", audio),
        },
        {
            "case": "no_audio_track",
            "prompt": "10秒旅行回顾",
            "input": _input("10秒旅行回顾", no_audio),
        },
        {
            "case": "no_legal_music",
            "prompt": "10秒，必须有背景音乐",
            "input": _input("10秒，必须有背景音乐", no_music),
        },
        {
            "case": "duplicate_material",
            "prompt": "10秒旅行回顾，不要重复",
            "input": _input("10秒旅行回顾，不要重复", duplicate),
        },
        {
            "case": "credible_multiview",
            "prompt": "10秒高光，按时间顺序",
            "input": _input("10秒高光，按时间顺序", multiview),
        },
        {
            "case": "unknown_time_relation",
            "prompt": "10秒旅行回顾",
            "input": _input(
                "10秒旅行回顾",
                unknown,
                unknown_time=True,
            ),
        },
        {
            "case": "impossible_target_duration",
            "prompt": "30秒旅行回顾",
            "input": _input("30秒旅行回顾", short),
        },
        {
            "case": "conflicting_user_requirements",
            "prompt": "关闭原声，但必须有背景音乐",
            "input": _input(
                "关闭原声，但必须有背景音乐",
                conflict,
            ),
        },
        {
            "case": "model_unavailable_rule_fallback",
            "prompt": "10秒旅行回顾",
            "input": _input("10秒旅行回顾", audio),
        },
        {
            "case": "authorization_withdrawn",
            "prompt": "10秒旅行回顾",
            "input": _input("10秒旅行回顾", withdrawn),
        },
    ]


def _ablation_rows(story_input: StoryOptInput) -> list[dict[str, object]]:
    rows = []
    for component in (
        "event_coverage",
        "relevance",
        "duplicate_penalty",
        "viewpoint",
        "rhythm",
    ):
        variant = remove_ablation(story_input, component)
        metric = evaluate_storyopt(variant)
        rows.append(
            {
                "removed": component,
                "metric": asdict(metric),
            }
        )
    return rows


def main() -> int:
    cases: list[dict[str, object]] = []
    for definition in _cases():
        story_input = definition["input"]
        assert isinstance(story_input, StoryOptInput)
        metric = evaluate_storyopt(story_input)
        result = optimize = None
        from storyopt import optimize_story

        optimize = optimize_story
        result = optimize(story_input)
        baselines = run_baselines(story_input)
        baseline_metrics = evaluate_baselines(story_input, baselines)
        cases.append(
            {
                "case": definition["case"],
                "prompt": definition["prompt"],
                "intent": story_input.intent.model_dump(mode="json"),
                "storyopt": asdict(metric),
                "timeline": (
                    result.timeline.model_dump(mode="json")
                    if result.timeline is not None
                    else None
                ),
                "unselected": (
                    [row.model_dump(mode="json") for row in result.unselected_candidates]
                ),
                "constraints": [
                    row.model_dump(mode="json") for row in result.constraints
                ],
                "infeasibility_reasons": list(
                    result.infeasibility_reasons
                ),
                "baselines": [asdict(row) for row in baseline_metrics],
                "ablations": _ablation_rows(story_input),
            }
        )
    real_timeline = (
        json.loads(REAL.read_text(encoding="utf-8"))
        if REAL.is_file()
        else None
    )
    document = {
        "schema_version": "coframe.phase06-experiments/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "classification": "CONTROLLED_ENGINEERING_FIXTURES",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "config": StoryOptConfig().model_dump(mode="json"),
        "config_sha256": StoryOptConfig().sha256,
        "cases": cases,
        "real_timeline_evidence": real_timeline,
        "limitations": [
            "Controlled fixtures test constraint and optimization behavior; "
            "they are not user-satisfaction evidence.",
            "The real public engineering timeline proves structural integration, "
            "not natural narrative quality.",
            "No external text model is used in the reproducible baseline.",
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
