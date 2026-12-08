"""Autonomous CoAlign candidate, local evidence and global graph pipeline."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from itertools import combinations

from coalign.contracts import AlignmentResult, CoAlignAsset, CoAlignConfig, PairEvidence
from coalign.graph import build_alignment_graph
from coalign.matching import (
    fuse_pair,
    match_audio_evidence,
    match_visual_evidence,
    semantic_event_evidence,
)
from coaudio import AudioFingerprintObject
from cosense.contracts import SemanticFeature, VisualFeature
from cosense.visual import VisualConfig


class CoAlign:
    def __init__(
        self,
        config: CoAlignConfig | None = None,
        *,
        visual_config: VisualConfig | None = None,
    ) -> None:
        self.config = config or CoAlignConfig()
        self.visual_config = visual_config or VisualConfig()

    def align(
        self,
        assets: Sequence[CoAlignAsset],
        *,
        audio_fingerprints: Mapping[str, AudioFingerprintObject | None] | None = None,
        visual_features: Mapping[str, tuple[VisualFeature, ...]] | None = None,
        semantic_features: Mapping[str, tuple[SemanticFeature, ...]] | None = None,
        check_cancel: Callable[[], None] | None = None,
    ) -> AlignmentResult:
        if len(assets) < 2 or len(assets) > self.config.max_assets:
            raise ValueError("CoAlign asset count is outside the configured bound")
        identities = [asset.asset_id for asset in assets]
        if len(set(identities)) != len(identities):
            raise ValueError("CoAlign asset identities must be unique")
        ordered = sorted(assets, key=lambda item: item.asset_id)
        pairs = list(combinations(ordered, 2))
        if len(pairs) > self.config.max_candidate_pairs:
            raise ValueError("CoAlign candidate-pair budget exceeded")
        audio = audio_fingerprints or {}
        visuals = visual_features or {}
        semantics = semantic_features or {}
        pair_matches: list[PairEvidence] = []
        for left, right in pairs:
            if check_cancel:
                check_cancel()
            audio_pair = match_audio_evidence(
                left.asset_id,
                right.asset_id,
                audio.get(left.asset_id),
                audio.get(right.asset_id),
                self.config,
                check_cancel=check_cancel,
            )
            visual_pair = match_visual_evidence(
                left.asset_id,
                right.asset_id,
                visuals.get(left.asset_id, ()),
                visuals.get(right.asset_id, ()),
                self.config,
                visual_config=self.visual_config,
                check_cancel=check_cancel,
            )
            semantic_pair = semantic_event_evidence(
                left.asset_id,
                right.asset_id,
                semantics.get(left.asset_id, ()),
                semantics.get(right.asset_id, ()),
                self.config,
            )
            pair_matches.append(
                fuse_pair(audio_pair, visual_pair, semantic_pair, config=self.config)
            )
        _, edges, components, iterations = build_alignment_graph(
            set(identities),
            pair_matches,
            self.config,
        )
        aligned = {asset_id for component in components for asset_id in component.asset_ids}
        warnings = tuple(
            sorted(
                {
                    *(reason for edge in edges for reason in edge.reasons),
                    *(
                        reason
                        for component in components
                        for reason in component.reasons
                        if reason.startswith(("COMPONENT_", "FINAL_", "ALIGNMENT_"))
                    ),
                }
            )
        )
        return AlignmentResult(
            config_sha256=self.config.sha256,
            assets=tuple(ordered),
            pair_matches=tuple(pair_matches),
            edges=tuple(edges),
            components=tuple(components),
            rejected_pairs=tuple(
                pair
                for pair, edge in zip(pair_matches, edges, strict=True)
                if edge.status == "REJECTED"
            ),
            global_iterations=iterations,
            warnings=warnings,
            unaligned_assets=tuple(sorted(set(identities) - aligned)),
        )


__all__ = ["CoAlign"]
