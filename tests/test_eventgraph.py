from __future__ import annotations

import hashlib

from eventgraph import (
    EventEvidenceWindow,
    EventGraph,
    EventGraphConfig,
    EventShot,
    EventSignal,
    EventUserConstraint,
)
from eventgraph.baselines import (
    file_time_baseline,
    fixed_weight_baseline,
    semantic_baseline,
    unconstrained_baseline,
    visual_baseline,
)
from eventgraph.core import extract_event_candidates


def _shot(
    name: str,
    *,
    start: int = 0,
    end: int = 5_000_000,
    mapped_start: int | None = 0,
    component: str | None = "component-a",
    alignment: str = "EXACT_SYNC",
    visual: tuple[float, ...] = (1.0, 0.0, 0.0),
    scene: tuple[str, ...] = ("campus",),
    activity: tuple[str, ...] = ("performance",),
    audio: tuple[str, ...] = ("audio-a", "audio-b", "audio-c"),
    speech: tuple[str, ...] = ("speech-a", "speech-b"),
    source_hash: str | None = None,
    viewpoint: str | None = None,
    keyframes: tuple[str, ...] = ("key-1",),
    signals: tuple[EventSignal, ...] = (),
    derived_from_asset_id: str | None = None,
    derivation_kind: str | None = None,
    support_start: int | None = None,
    support_end: int | None = None,
    evidence_windows: tuple[EventEvidenceWindow, ...] = (),
) -> EventShot:
    duration = end - start
    mapped_end = (
        mapped_start + duration
        if mapped_start is not None
        else None
    )
    return EventShot(
        shot_id=name,
        interval_id=f"interval-{name}",
        asset_id=f"asset-{name}",
        viewpoint_id=viewpoint or f"view-{name}",
        source_sha256=source_hash
        or hashlib.sha256(f"source:{name}".encode()).hexdigest(),
        start_us=start,
        end_us=end,
        mapped_start_us=mapped_start,
        mapped_end_us=mapped_end,
        alignment_component_id=component if alignment != "UNKNOWN" else None,
        alignment_status=alignment,  # type: ignore[arg-type]
        quality_score=0.86,
        visual_embedding=visual,
        visual_hash=hashlib.sha256(
            (
                f"{name}:" + ",".join(f"{value:.6f}" for value in visual)
            ).encode()
        ).hexdigest()[:16],
        scene_labels=scene,
        activity_labels=activity,
        audio_tokens=audio,
        speech_tokens=speech,
        keyframe_ids=keyframes,
        signals=signals,
        derived_from_asset_id=derived_from_asset_id,
        derivation_kind=derivation_kind,  # type: ignore[arg-type]
        alignment_support_start_us=support_start,
        alignment_support_end_us=support_end,
        evidence_windows=evidence_windows,
    )


def test_same_event_different_viewpoints_are_associated_with_evidence() -> None:
    shots = [
        _shot("a", mapped_start=0),
        _shot("b", mapped_start=500_000, viewpoint="view-b"),
    ]
    result = EventGraph().build(shots)
    assessment = result.assessments[0]
    assert assessment.status == "SAME_EVENT"
    assert assessment.support_groups >= 2
    assert {evidence.kind for evidence in assessment.evidence} >= {
        "TIME_ALIGNMENT",
        "VISUAL",
        "AUDIO",
        "ACTIVITY",
    }
    assert len(result.events) == 1
    assert result.events[0].time_status == "EXACT"
    assert result.events[0].importance.viewpoint_coverage == 1.0
    assert any(edge.relation == "ALTERNATIVE_VIEW" for edge in result.edges)


def test_visual_similarity_alone_does_not_create_same_event() -> None:
    shots = [
        _shot("a", audio=(), speech=(), activity=(), scene=()),
        _shot("b", audio=(), speech=(), activity=(), scene=()),
    ]
    result = EventGraph().build(shots)
    assessment = result.assessments[0]
    assert assessment.status != "SAME_EVENT"
    assert assessment.status == "POSSIBLY_SAME_EVENT"
    assert "MULTIMODAL_SUPPORT_BELOW_STRICT_SAME_EVENT_GATE" in assessment.reasons
    assert len(result.events) == 2


def test_same_scene_and_music_with_conflicting_activity_do_not_merge() -> None:
    shots = [
        _shot("a", activity=("graduation",)),
        _shot("b", activity=("basketball",)),
    ]
    result = EventGraph().build(shots)
    assessment = result.assessments[0]
    assert assessment.status != "SAME_EVENT"
    assert "ACTIVITY_LABEL_CONFLICT" in assessment.reasons
    assert len(result.events) == 2


def test_same_location_different_time_stays_separate_even_with_similar_content() -> None:
    config = EventGraphConfig(maximum_event_phase_gap_us=10_000_000)
    shots = [
        _shot("a", mapped_start=0),
        _shot("b", mapped_start=20_000_000),
    ]
    result = EventGraph(config).build(shots)
    assessment = result.assessments[0]
    assert assessment.status != "SAME_EVENT"
    assert "TIME_PHASE_OUTSIDE_CONTEXT" in assessment.reasons
    assert len(result.events) == 2


def test_cross_alignment_components_are_event_only_and_never_compared_in_time() -> None:
    shots = [
        _shot("a", component="component-a", mapped_start=0),
        _shot("b", component="component-b", mapped_start=0),
    ]
    result = EventGraph().build(shots)
    assessment = result.assessments[0]
    assert "CROSS_TIME_COMPONENT_COMPARISON_BLOCKED" in assessment.reasons
    assert "SYNCHRONOUS_TIME_CLAIM_BLOCKED_ACROSS_COMPONENTS" in assessment.reasons
    event = next(row for row in result.events if "b" in row.shot_ids)
    if len(event.shot_ids) > 1:
        assert event.time_status == "UNKNOWN"


def test_single_bridge_cannot_merge_a_b_c() -> None:
    shots = [
        _shot("a", visual=(1.0, 0.0, 0.0), activity=("ceremony",)),
        _shot("b", visual=(0.70, 0.714, 0.0), activity=("ceremony",)),
        _shot("c", visual=(0.0, 1.0, 0.0), activity=("ceremony",)),
    ]
    result = EventGraph().build(
        shots,
        constraints=[
            EventUserConstraint(
                source_shot_id="a",
                target_shot_id="c",
                relation="DIFFERENT_EVENT",
                source_ref="user:ac-different",
            )
        ],
    )
    labels = {frozenset(event.shot_ids) for event in result.events}
    assert frozenset({"a", "b", "c"}) not in labels
    assert labels == {frozenset({"a"}), frozenset({"b"}), frozenset({"c"})}
    assert any(
        assessment.status == "DIFFERENT_EVENT"
        for assessment in result.assessments
    )


def test_conflicting_must_and_cannot_links_return_constraint_conflict() -> None:
    shots = [_shot("a"), _shot("b"), _shot("c")]
    constraints = [
        EventUserConstraint(
            source_shot_id="a",
            target_shot_id="b",
            relation="SAME_EVENT",
            source_ref="user:ab",
        ),
        EventUserConstraint(
            source_shot_id="b",
            target_shot_id="c",
            relation="SAME_EVENT",
            source_ref="user:bc",
        ),
        EventUserConstraint(
            source_shot_id="a",
            target_shot_id="c",
            relation="DIFFERENT_EVENT",
            source_ref="user:ac",
        ),
    ]
    result = EventGraph().build(shots, constraints=constraints)
    assert result.status == "CONSTRAINT_CONFLICT"
    assert result.conflicts
    assert {conflict.reason for conflict in result.conflicts} == {
        "MUST_LINK_CONTRADICTS_CANNOT_LINK"
    }


def test_long_shot_is_split_into_multiple_event_candidates() -> None:
    shot = _shot(
        "long",
        end=12_000_000,
        signals=(
            EventSignal(time_us=4_000_000, visual_change=0.9, semantic_change=0.8),
            EventSignal(time_us=8_000_000, visual_change=0.8, audio_change=0.8),
        ),
    )
    candidates = extract_event_candidates(shot, EventGraphConfig())
    assert len(candidates) == 3
    assert candidates[0].end_us == candidates[1].start_us
    assert all(
        "MULTI_EVENT_SHOT_SEGMENTED" in candidate.reasons
        for candidate in candidates
    )
    result = EventGraph().build([shot])
    assert len(result.events) == 3
    assert all(
        assessment.status == "DIFFERENT_EVENT"
        for assessment in result.assessments
    )


def test_no_keyframe_or_audio_is_preserved_as_explicit_limited_candidate() -> None:
    shot = _shot("limited", keyframes=(), audio=(), speech=(), activity=())
    result = EventGraph().build([shot])
    assert result.events
    assert "NO_KEYFRAME_CONTENT_INFORMATION_LIMITED" in result.events[0].reasons
    assert result.metrics.candidates == 1


def test_same_source_duplicate_is_grouped_without_deleting_originals() -> None:
    source = "b" * 64
    shots = [
        _shot("a", source_hash=source),
        _shot("b", source_hash=source, viewpoint="view-b"),
    ]
    result = EventGraph().build(shots)
    assert result.duplicates
    assert result.duplicates[0].duplicate_kind in {
        "EXACT_FILE",
        "SAME_SOURCE_OVERLAP",
        "TRANSCODE_OR_CROP",
    }
    assert {shot for event in result.events for shot in event.shot_ids} == {"a", "b"}
    assert result.duplicates[0].independent_view_count == 1
    assert any(edge.relation == "NEAR_DUPLICATE" for edge in result.edges)
    assert {
        row.event_id for row in result.candidates if row.event_id is not None
    } == {result.events[0].event_id}


def test_baselines_share_candidate_ids_and_are_explicitly_single_linkage() -> None:
    shots = [_shot("a"), _shot("b"), _shot("c")]
    running = [
        file_time_baseline(shots),
        visual_baseline(shots),
        semantic_baseline(shots),
        fixed_weight_baseline(shots),
        unconstrained_baseline(shots, ()),
    ]
    candidate_count = EventGraph().build(shots).metrics.candidates
    assert all(sum(len(cluster) for cluster in row.clusters) == candidate_count for row in running)
    assert all("BASELINE_SINGLE_LINKAGE_MAY_CHAIN" in row.warnings for row in running[:1])


def test_unknown_relations_are_preserved_not_written_as_negative_edges() -> None:
    left = _shot("a", visual=(1.0, 0.0, 0.0), audio=(), speech=(), activity=())
    right = _shot("b", visual=(0.0, 1.0, 0.0), audio=(), speech=(), activity=())
    result = EventGraph().build([left, right])
    assert result.assessments[0].status == "UNKNOWN"
    assert not any(edge.relation == "CONFLICTS" for edge in result.edges)


def test_pair_budget_is_explicit() -> None:
    config = EventGraphConfig(max_candidate_pairs=1)
    result = EventGraph(config).build([_shot("a"), _shot("b"), _shot("c")])
    assert result.status == "PAIR_BUDGET_EXCEEDED"
    assert len(result.candidates) == 3


def test_order_constraint_cycle_is_reported() -> None:
    result = EventGraph().build(
        [_shot("a"), _shot("b")],
        constraints=[
            EventUserConstraint(
                source_shot_id="a",
                target_shot_id="b",
                relation="BEFORE",
                source_ref="user:a-before-b",
            ),
            EventUserConstraint(
                source_shot_id="b",
                target_shot_id="a",
                relation="BEFORE",
                source_ref="user:b-before-a",
            ),
        ],
    )
    assert result.status == "CONSTRAINT_CONFLICT"
    assert any(conflict.reason == "ORDER_CONSTRAINT_CYCLE" for conflict in result.conflicts)


def test_exact_time_contradicting_user_order_is_reported() -> None:
    result = EventGraph().build(
        [
            _shot(
                "a",
                mapped_start=0,
                audio=(),
                speech=(),
                activity=(),
                scene=(),
            ),
            _shot(
                "b",
                mapped_start=10_000_000,
                audio=(),
                speech=(),
                activity=(),
                scene=(),
            ),
        ],
        constraints=[
            EventUserConstraint(
                source_shot_id="b",
                target_shot_id="a",
                relation="BEFORE",
                source_ref="user:b-before-a",
            )
        ],
    )
    assert result.status == "CONSTRAINT_CONFLICT"
    assert any(
        conflict.reason == "EXACT_TIME_CONTRADICTS_USER_ORDER"
        for conflict in result.conflicts
    )


def test_incremental_update_uses_safe_full_rebuild_fallback() -> None:
    prior_shots = [
        _shot(
            "a",
            visual=(1.0, 0.0, 0.0),
            audio=("a1", "a2", "a3"),
            activity=("ceremony",),
        ),
        _shot(
            "b",
            visual=(1.0, 0.0, 0.0),
            audio=("a1", "a2", "a3"),
            activity=("ceremony",),
        ),
        _shot(
            "c",
            mapped_start=60_000_000,
            visual=(0.0, 1.0, 0.0),
            audio=("c1", "c2", "c3"),
            activity=("basketball",),
        ),
        _shot(
            "d",
            mapped_start=60_000_000,
            visual=(0.0, 1.0, 0.0),
            audio=("c1", "c2", "c3"),
            activity=("basketball",),
        ),
    ]
    builder = EventGraph()
    prior = builder.build(prior_shots)
    changed = [
        prior_shots[0].model_copy(
            update={
                "visual_embedding": (0.0, 0.0, 1.0),
                "activity_labels": ("lecture",),
                "audio_tokens": ("z1", "z2", "z3"),
            }
        ),
        *prior_shots[1:],
    ]
    updated = builder.incremental_update(
        prior,
        changed,
        changed_shot_ids=("a",),
    )
    direct = builder.build(changed)
    assert updated.execution_strategy == "FULL_REBUILD_SAFE_FALLBACK"
    assert updated.recomputed_shot_ids == ("a", "b", "c", "d")
    assert updated.copied_shot_ids == ()
    assert updated.events == direct.events
    assert updated.nodes == direct.nodes
    assert updated.edges == direct.edges
    assert updated.assessments == direct.assessments
    assert "FULL_REBUILD_SAFE_FALLBACK" in updated.warnings


def test_same_source_disjoint_time_with_similar_visual_is_not_duplicate() -> None:
    source = "c" * 64
    shots = [
        _shot("a", source_hash=source, start=0, end=5_000_000),
        _shot("b", source_hash=source, start=20_000_000, end=25_000_000),
    ]
    result = EventGraph().build(shots)
    assert not result.duplicates
    assert result.candidates[0].duplicate_group_id is None
    assert all(
        "SAME_SOURCE_DUPLICATE" not in evidence.reason
        for assessment in result.assessments
        for evidence in assessment.evidence
    )


def test_same_source_partial_overlap_and_explicit_derivative_are_distinct() -> None:
    source = "d" * 64
    shots = [
        _shot("a", source_hash=source, start=0, end=5_000_000),
        _shot("b", source_hash=source, start=0, end=3_000_000),
        _shot(
            "c",
            source_hash="e" * 64,
            derived_from_asset_id="asset-a",
            derivation_kind="TRANSCODE",
        ),
    ]
    result = EventGraph().build(shots)
    kinds = {row.duplicate_kind for row in result.duplicates}
    assert "SAME_SOURCE_OVERLAP" in kinds
    assert "TRANSCODE_OR_CROP" in kinds
    assert all(
        row.independent_view_count == 1
        for row in result.duplicates
        if row.duplicate_kind == "SAME_SOURCE_OVERLAP"
    )


def test_cross_source_visual_match_preserves_two_independent_views() -> None:
    shots = [
        _shot("a", visual=(1.0, 0.0, 0.0), viewpoint="camera-a"),
        _shot("b", visual=(1.0, 0.0, 0.0), viewpoint="camera-b"),
    ]
    result = EventGraph().build(shots)
    duplicate = result.duplicates[0]
    assert duplicate.duplicate_kind == "VISUAL_NEAR_DUPLICATE"
    assert duplicate.independent_view_count == 2
    assert any(edge.relation == "ALTERNATIVE_VIEW" for edge in result.edges)


def test_duplicate_groups_do_not_chain_across_unsupported_pairs() -> None:
    shots = [
        _shot("a", visual=(1.0, 0.0, 0.0)),
        _shot("b", visual=(0.97, 0.243, 0.0)),
        _shot("c", visual=(0.90, 0.436, 0.0)),
    ]
    result = EventGraph().build(shots)
    assert all(len(group.candidate_ids) < 3 for group in result.duplicates)


def test_local_audio_evidence_is_not_inherited_by_disjoint_long_shot_segments() -> None:
    shot = _shot(
        "long",
        end=10_000_000,
        signals=(
            EventSignal(
                time_us=5_000_000,
                visual_change=0.9,
                semantic_change=0.8,
            ),
        ),
        evidence_windows=(
            EventEvidenceWindow(
                start_us=0,
                end_us=5_000_000,
                source_ref="audio:first",
                evidence_kind="AUDIO",
                audio_tokens=("first-a", "first-b"),
            ),
            EventEvidenceWindow(
                start_us=5_000_000,
                end_us=10_000_000,
                source_ref="audio:second",
                evidence_kind="AUDIO",
                audio_tokens=("second-a", "second-b"),
            ),
        ),
    )
    candidates = extract_event_candidates(shot, EventGraphConfig())
    assert candidates[0].audio_tokens == ("first-a", "first-b")
    assert candidates[1].audio_tokens == ("second-a", "second-b")
    assert candidates[0].keyframe_ids == ()
    assert candidates[1].keyframe_ids == ()


def test_candidate_v2_preserves_alignment_support_and_mapping_status() -> None:
    shots = [
        _shot(
            "a",
            end=10_000_000,
            support_start=0,
            support_end=5_000_000,
            signals=(
                EventSignal(
                    time_us=5_000_000,
                    visual_change=0.9,
                    semantic_change=0.8,
                ),
            ),
        ),
        _shot("b", mapped_start=500_000),
    ]
    result = EventGraph().build(shots)
    partial = next(
        row
        for row in result.candidates
        if row.shot_id == "a" and row.start_us >= 5_000_000
    )
    assert partial.mapping_status == "OUTSIDE_SUPPORT"
    assert partial.alignment_support_start_us == 0
    assert partial.alignment_support_end_us == 5_000_000
    assert partial.event_id is not None
