"""Run reproducible controlled Phase 05 EventGraph comparisons.

These fixtures exercise engineering behavior. They are not natural independent
multi-device recordings and are not a human Ground Truth benchmark.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from coframe_evaluation.eventgraph.metrics import evaluate_event_graph
from eventgraph import EventGraph, EventGraphConfig, EventShot, EventSignal, EventUserConstraint
from eventgraph.baselines import (
    file_time_baseline,
    fixed_weight_baseline,
    semantic_baseline,
    unconstrained_baseline,
    visual_baseline,
)
from eventgraph.core import extract_event_candidates

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/acceptance/evidence/phase-05/controlled-results.json"


def _shot(
    name: str,
    *,
    start_us: int = 0,
    mapped_start_us: int = 0,
    component: str = "component-a",
    visual: tuple[float, float, float] = (1.0, 0.0, 0.0),
    scene: tuple[str, ...] = ("campus",),
    activity: tuple[str, ...] = ("performance",),
    audio: tuple[str, ...] = ("audio-a", "audio-b", "audio-c"),
    speech: tuple[str, ...] = ("speech-a", "speech-b"),
    source: str | None = None,
    keyframes: tuple[str, ...] = ("key-1",),
    signals: tuple[EventSignal, ...] = (),
    end_us: int = 5_000_000,
) -> EventShot:
    return EventShot(
        shot_id=name,
        interval_id=f"shot-{name}",
        asset_id=f"asset-{name}",
        viewpoint_id=f"view-{name}",
        source_sha256=source
        or hashlib.sha256(f"source:{name}".encode()).hexdigest(),
        start_us=start_us,
        end_us=start_us + end_us,
        mapped_start_us=mapped_start_us,
        mapped_end_us=mapped_start_us + end_us,
        alignment_component_id=component,
        alignment_status="EXACT_SYNC",
        quality_score=0.84,
        visual_embedding=visual,
        visual_hash=hashlib.sha256(name.encode()).hexdigest()[:16],
        scene_labels=scene,
        activity_labels=activity,
        audio_tokens=audio,
        speech_tokens=speech,
        keyframe_ids=keyframes,
        signals=signals,
    )


def _case_definitions() -> list[dict[str, Any]]:
    shared_source = "a" * 64
    return [
        {
            "case": "same_event_different_viewpoints",
            "category": "SAME_EVENT",
            "shots": [_shot("a"), _shot("b", mapped_start_us=500_000)],
            "truth_shots": {"a": "event-1", "b": "event-1"},
        },
        {
            "case": "same_source_duplicate",
            "category": "DUPLICATE",
            "shots": [
                _shot("a", source=shared_source),
                _shot("b", source=shared_source),
            ],
            "truth_shots": {"a": "event-1", "b": "event-1"},
            "duplicate_truth": {("a", "b")},
        },
        {
            "case": "same_location_different_time",
            "category": "DIFFERENT_EVENT",
            "shots": [
                _shot("a"),
                _shot("b", mapped_start_us=60_000_000, activity=("ceremony",)),
            ],
            "truth_shots": {"a": "event-1", "b": "event-2"},
        },
        {
            "case": "same_music_different_activity",
            "category": "DIFFERENT_EVENT",
            "shots": [
                _shot("a", visual=(1.0, 0.0, 0.0), activity=("graduation",)),
                _shot("b", visual=(0.0, 1.0, 0.0), activity=("basketball",)),
            ],
            "truth_shots": {"a": "event-1", "b": "event-2"},
        },
        {
            "case": "partial_time_overlap",
            "category": "OVERLAP",
            "shots": [_shot("a"), _shot("b", mapped_start_us=2_500_000)],
            "truth_shots": {"a": "event-1", "b": "event-1"},
        },
        {
            "case": "event_contains_multiple_shots",
            "category": "MULTI_SHOT",
            "shots": [
                _shot("a"),
                _shot("b", mapped_start_us=5_000_000),
                _shot("c", mapped_start_us=10_000_000),
            ],
            "truth_shots": {"a": "event-1", "b": "event-1", "c": "event-1"},
        },
        {
            "case": "long_shot_multiple_events",
            "category": "LONG_SHOT",
            "shots": [
                _shot(
                    "long",
                    end_us=12_000_000,
                    signals=(
                        EventSignal(
                            time_us=4_000_000,
                            visual_change=0.9,
                            semantic_change=0.8,
                        ),
                        EventSignal(
                            time_us=8_000_000,
                            visual_change=0.9,
                            audio_change=0.6,
                        ),
                    ),
                )
            ],
            "truth_shots": {"long": "event-1"},
        },
        {
            "case": "no_audio",
            "category": "NO_AUDIO",
            "shots": [
                _shot("a", audio=()),
                _shot("b", audio=(), mapped_start_us=500_000),
            ],
            "truth_shots": {"a": "event-1", "b": "event-1"},
        },
        {
            "case": "no_keyframe",
            "category": "NO_KEYFRAME",
            "shots": [_shot("a", keyframes=())],
            "truth_shots": {"a": "event-1"},
        },
        {
            "case": "partial_semantic",
            "category": "PARTIAL_SEMANTICS",
            "shots": [
                _shot("a", scene=(), activity=()),
                _shot("b", scene=(), activity=()),
            ],
            "truth_shots": {"a": "event-1", "b": "event-1"},
        },
        {
            "case": "unrelated_material",
            "category": "UNRELATED",
            "shots": [
                _shot("a", visual=(1.0, 0.0, 0.0), activity=("lecture",)),
                _shot(
                    "b",
                    visual=(0.0, 1.0, 0.0),
                    activity=("sports",),
                    audio=(),
                    speech=(),
                ),
            ],
            "truth_shots": {"a": "event-1", "b": "event-2"},
        },
        {
            "case": "unfinished_alignment",
            "category": "UNKNOWN_TIME",
            "shots": [
                _shot("a", component="component-a"),
                _shot("b", component="component-b"),
            ],
            "truth_shots": {"a": "event-1", "b": "event-1"},
        },
        {
            "case": "explicit_evidence_conflict",
            "category": "CONFLICT",
            "shots": [_shot("a"), _shot("b", mapped_start_us=500_000)],
            "truth_shots": {"a": "event-1", "b": "event-2"},
            "constraints": [
                EventUserConstraint(
                    source_shot_id="a",
                    target_shot_id="b",
                    relation="DIFFERENT_EVENT",
                    source_ref="controlled:different",
                )
            ],
        },
        {
            "case": "bridge_conflict",
            "category": "BRIDGE_CONFLICT",
            "shots": [_shot("a"), _shot("b"), _shot("c")],
            "truth_shots": {"a": "event-1", "b": "event-2", "c": "event-3"},
            "constraints": [
                EventUserConstraint(
                    source_shot_id="a",
                    target_shot_id="c",
                    relation="DIFFERENT_EVENT",
                    source_ref="controlled:a-c-conflict",
                )
            ],
        },
    ]


def _truth_candidate_ids(
    case: dict[str, Any],
    config: EventGraphConfig,
) -> dict[str, str]:
    truth: dict[str, str] = {}
    for shot in case["shots"]:
        candidates = extract_event_candidates(shot, config)
        if case["case"] == "long_shot_multiple_events":
            for candidate in candidates:
                index = min(2, candidate.start_us // 4_000_000)
                truth[candidate.candidate_id] = f"event-{index + 1}"
        else:
            for candidate in candidates:
                truth[candidate.candidate_id] = case["truth_shots"][shot.shot_id]
    return truth


def main() -> int:
    config = EventGraphConfig()
    algorithm = EventGraph(config)
    rows: list[dict[str, Any]] = []
    for definition in _case_definitions():
        constraints = definition.get("constraints", [])
        started = time.perf_counter()
        result = algorithm.build(definition["shots"], constraints=constraints)
        elapsed_ms = (time.perf_counter() - started) * 1000
        truth = _truth_candidate_ids(definition, config)
        metric = evaluate_event_graph(result, truth) if result.events else None
        baselines = {
            "file_time": file_time_baseline(definition["shots"]).model_dump(mode="json"),
            "visual_only": visual_baseline(definition["shots"]).model_dump(mode="json"),
            "semantic_only": semantic_baseline(definition["shots"]).model_dump(mode="json"),
            "fixed_weight": fixed_weight_baseline(definition["shots"]).model_dump(mode="json"),
            "unconstrained": unconstrained_baseline(
                definition["shots"], constraints
            ).model_dump(mode="json"),
        }
        rows.append(
            {
                "case": definition["case"],
                "category": definition["category"],
                "status": result.status,
                "elapsed_ms": elapsed_ms,
                "candidates": result.metrics.candidates,
                "events": [
                    {
                        "event_id": event.event_id,
                        "shot_ids": event.shot_ids,
                        "time_status": event.time_status,
                        "importance": event.importance.model_dump(mode="json"),
                        "reasons": event.reasons,
                    }
                    for event in result.events
                ],
                "assessment_status_counts": {
                    status: sum(row.status == status for row in result.assessments)
                    for status in (
                        "SAME_EVENT",
                        "POSSIBLY_SAME_EVENT",
                        "DIFFERENT_EVENT",
                        "UNKNOWN",
                    )
                },
                "duplicates": len(result.duplicates),
                "conflicts": len(result.conflicts),
                "metrics": metric.model_dump(mode="json") if metric else None,
                "baselines": {
                    name: {
                        "cluster_count": len(value["clusters"]),
                        "warnings": value["warnings"],
                    }
                    for name, value in baselines.items()
                },
            }
        )
    document = {
        "schema_version": "coframe.phase05-controlled/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "data_classification": "CONTROLLED_ENGINEERING_FIXTURES_NOT_NATURAL_MULTIDEVICE",
        "config": config.model_dump(mode="json"),
        "config_sha256": config.sha256,
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "cases": rows,
        "limitations": [
            "No independent human event Ground Truth.",
            "No natural independently captured multi-device accuracy claim.",
            "Controlled labels test engineering gates rather than semantic generalization.",
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
