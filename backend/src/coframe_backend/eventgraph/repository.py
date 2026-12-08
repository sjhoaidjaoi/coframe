"""Authorization-consistent EventGraph read model."""

from __future__ import annotations

import base64
import html
from datetime import UTC
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from coframe_backend.alignment.repository import AlignmentRepository
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.db.models import (
    AnalysisFeatureVersion,
    AnalysisKeyframe,
    EventGraphAssessment,
    EventGraphEdge,
    EventGraphEdgeEvidence,
    EventGraphEvent,
    EventGraphInput,
    EventGraphInputDependency,
    EventGraphNode,
    EventGraphRun,
)
from coframe_backend.media.errors import MediaError
from coframe_contracts.eventgraph import EventGraphRunDetail, EventGraphRunStatus


def _number(value: object) -> float:
    if isinstance(value, (int, float, str)):
        return float(value)
    raise ValueError("EventGraph numeric projection is invalid")


def _integer(value: object) -> int:
    if isinstance(value, (int, str)):
        return int(value)
    raise ValueError("EventGraph integer projection is invalid")


class EventGraphRepository:
    def __init__(
        self,
        session: Session,
        scope_id: UUID,
        access: AnalysisAccessService,
    ) -> None:
        self.session = session
        self.scope_id = scope_id
        self.access = access

    def _run(self, run_id: UUID) -> EventGraphRun:
        run = self.session.scalar(
            select(EventGraphRun).where(
                EventGraphRun.id == run_id,
                EventGraphRun.scope_id == self.scope_id,
                EventGraphRun.status != "WITHDRAWN",
            )
        )
        if run is None:
            raise MediaError(
                code="EVENTGRAPH_RESULT_UNAVAILABLE",
                message="EventGraph result is unavailable",
                status_code=404,
            )
        AlignmentRepository(
            self.session,
            self.scope_id,
            self.access,
        )._run(run.alignment_run_id)
        inputs = list(
            self.session.scalars(
                select(EventGraphInput).where(EventGraphInput.run_id == run.id)
            )
        )
        if len(inputs) < 2:
            raise MediaError(
                code="EVENTGRAPH_RESULT_UNAVAILABLE",
                message="EventGraph input set is unavailable",
                status_code=404,
            )
        analysis = AnalysisRepository(self.session, self.scope_id, self.access)
        for input_row in inputs:
            analysis._run(input_row.analysis_run_id)
        list(
            self.session.scalars(
                select(EventGraphInputDependency)
                .where(EventGraphInputDependency.run_id == run.id)
                .with_for_update()
            )
        )
        for input_row in inputs:
            versions = list(
                self.session.scalars(
                    select(AnalysisFeatureVersion.publication_state).where(
                        AnalysisFeatureVersion.id.in_(
                            UUID(value) for value in input_row.feature_version_ids
                        )
                    )
                )
            )
            if len(versions) != len(input_row.feature_version_ids) or any(
                state != "PUBLISHED" for state in versions
            ):
                raise MediaError(
                    code="EVENTGRAPH_DEPENDENCY_INVALID",
                    message="EventGraph feature dependency is unavailable",
                    status_code=403,
                )
        return run

    def detail(self, run_id: UUID) -> EventGraphRunDetail:
        run = self._run(run_id)
        inputs = list(
            self.session.scalars(
                select(EventGraphInput)
                .where(EventGraphInput.run_id == run.id)
                .order_by(EventGraphInput.asset_id)
            )
        )
        return EventGraphRunDetail(
            run=EventGraphRunStatus(
                run_id=run.id,
                scope_id=run.scope_id,
                task_id=run.task_id,
                alignment_run_id=run.alignment_run_id,
                prior_graph_run_id=run.prior_graph_run_id,
                status=cast(Any, run.status),
                algorithm_version=run.algorithm_version,
                config_sha256=run.config_sha256.hex(),
                input_digest=run.input_digest.hex(),
                created_at=run.created_at.replace(tzinfo=UTC),
                completed_at=(
                    run.completed_at.replace(tzinfo=UTC)
                    if run.completed_at is not None
                    else None
                ),
            ),
            result=dict(run.result_json),
            authorization_snapshot=list(run.authorization_snapshot),
            inputs=[
                {
                    "asset_id": str(row.asset_id),
                    "analysis_run_id": str(row.analysis_run_id),
                    "feature_bundle_digest": row.feature_bundle_digest.hex(),
                    "feature_version_ids": list(row.feature_version_ids),
                    "authorization_snapshot": list(row.authorization_snapshot),
                }
                for row in inputs
            ],
        )

    def events(self, run_id: UUID) -> list[dict[str, object]]:
        run = self._run(run_id)
        rows = list(
            self.session.scalars(
                select(EventGraphEvent)
                .where(EventGraphEvent.run_id == run.id)
                .order_by(
                    EventGraphEvent.core_start_ref_us,
                    EventGraphEvent.event_id,
                )
            )
        )
        return [
            {
                **dict(row.payload_json),
                "run_id": str(run.id),
            }
            for row in rows
        ]

    def graph(self, run_id: UUID) -> dict[str, object]:
        run = self._run(run_id)
        nodes = list(
            self.session.scalars(
                select(EventGraphNode)
                .where(EventGraphNode.run_id == run.id)
                .order_by(EventGraphNode.node_id)
            )
        )
        edges = list(
            self.session.scalars(
                select(EventGraphEdge)
                .where(EventGraphEdge.run_id == run.id)
                .order_by(EventGraphEdge.edge_id)
            )
        )
        evidence = list(
            self.session.scalars(
                select(EventGraphEdgeEvidence).where(
                    EventGraphEdgeEvidence.run_id == run.id
                )
            )
        )
        evidence_by_edge: dict[str, list[dict[str, object]]] = {}
        for row in evidence:
            evidence_by_edge.setdefault(row.edge_id, []).append(
                {
                    "evidence_id": row.evidence_id,
                    "kind": row.kind,
                    "score_raw": row.score_raw,
                    "weight": row.weight,
                    "source_ref": row.source_ref,
                    "reason": row.reason,
                }
            )
        assessments = list(
            self.session.scalars(
                select(EventGraphAssessment)
                .where(EventGraphAssessment.run_id == run.id)
                .order_by(
                    EventGraphAssessment.source_candidate_id,
                    EventGraphAssessment.target_candidate_id,
                )
            )
        )
        return {
            "schema_version": "coframe.eventgraph-read/v1",
            "run_id": str(run.id),
            "nodes": [dict(row.payload_json) for row in nodes],
            "edges": [
                {
                    **dict(row.payload_json),
                    "evidence": evidence_by_edge.get(row.edge_id, []),
                }
                for row in edges
            ],
            "assessments": [dict(row.payload_json) for row in assessments],
        }

    def assets(self, run_id: UUID) -> list[dict[str, object]]:
        run = self._run(run_id)
        rows = list(
            self.session.scalars(
                select(EventGraphInput)
                .where(EventGraphInput.run_id == run.id)
                .order_by(EventGraphInput.asset_id)
            )
        )
        return [
            {
                "asset_id": str(row.asset_id),
                "analysis_run_id": str(row.analysis_run_id),
                "feature_bundle_digest": row.feature_bundle_digest.hex(),
                "feature_version_ids": list(row.feature_version_ids),
            }
            for row in rows
        ]

    def visualization_html(self, run_id: UUID) -> str:
        """Render a self-contained diagnostic from actual stored graph/evidence."""

        run = self._run(run_id)
        graph = self.graph(run_id)
        events = self.events(run_id)
        inputs = list(
            self.session.scalars(
                select(EventGraphInput)
                .where(EventGraphInput.run_id == run.id)
                .order_by(EventGraphInput.asset_id)
            )
        )
        analysis_by_asset = {
            str(row.asset_id): row.analysis_run_id for row in inputs
        }
        analysis = AnalysisRepository(self.session, self.scope_id, self.access)
        thumbnails: dict[str, list[tuple[str, str]]] = {}
        remaining = 16
        for event in events:
            for shot_id in cast(list[str], event.get("shot_ids", [])):
                if remaining <= 0:
                    break
                asset_id, separator, interval_id = shot_id.partition(":")
                if not separator or asset_id not in analysis_by_asset:
                    continue
                analysis_run_id = analysis_by_asset[asset_id]
                version = analysis._module(analysis_run_id, "COSENSE_VISUAL")
                if version is None:
                    continue
                keyframe = self.session.scalar(
                    select(AnalysisKeyframe)
                    .where(
                        AnalysisKeyframe.run_id == analysis_run_id,
                        AnalysisKeyframe.shot_interval_id == interval_id,
                    )
                    .order_by(AnalysisKeyframe.rank, AnalysisKeyframe.frame_index)
                    .limit(1)
                )
                if keyframe is None:
                    continue
                payload = dict(keyframe.payload_json)
                artifact_id = payload.get("preview_artifact_id")
                if artifact_id is None:
                    continue
                try:
                    content = analysis.trusted.read_bytes(
                        version,
                        UUID(str(artifact_id)),
                        kind="KEYFRAME_IMAGE",
                        schema_version="coframe.keyframe-preview/v1",
                    )
                except MediaError:
                    continue
                encoded = base64.b64encode(content).decode("ascii")
                thumbnails.setdefault(str(event["event_id"]), []).append(
                    (
                        shot_id,
                        f"data:image/png;base64,{encoded}",
                    )
                )
                remaining -= 1
        cards: list[str] = []
        for event in events:
            event_id = str(event["event_id"])
            importance = cast(dict[str, object], event["importance"])
            image_markup = "".join(
                (
                    "<figure><img alt='Authorized keyframe' src='"
                    + source
                    + "'/><figcaption>"
                    + html.escape(shot_id)
                    + "</figcaption></figure>"
                )
                for shot_id, source in thumbnails.get(event_id, [])
            )
            cards.append(
                "<article class='event-card'>"
                f"<h3>{html.escape(str(event['title']))}</h3>"
                f"<p>Time: {html.escape(str(event['time_status']))} "
                f"({event.get('core_start_ref_us')}..{event.get('core_end_ref_us')} us)</p>"
                f"<p>Creative score: {_number(importance['creative_score']):.3f}; "
                f"viewpoint coverage: {_number(importance['viewpoint_coverage']):.3f}; "
                f"quality: {_number(importance['technical_quality']):.3f}</p>"
                f"<p>Shots: {html.escape(', '.join(cast(list[str], event['shot_ids'])))}</p>"
                "<div class='thumbs'>"
                f"{image_markup or '<p>No trusted preview available.</p>'}"
                "</div>"
                "</article>"
            )
        edge_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(edge['relation']))}</td>"
            f"<td>{html.escape(str(edge['source_node_id']))}</td>"
            f"<td>{html.escape(str(edge['target_node_id']))}</td>"
            f"<td>{_number(edge['score_raw']):.3f}</td>"
            f"<td>{html.escape(', '.join(cast(list[str], edge.get('reasons', []))))}</td>"
            "</tr>"
            for edge in cast(list[dict[str, object]], graph["edges"])
        )
        duplicate_markup = "".join(
            "<li>"
            f"{html.escape(str(group['duplicate_kind']))}: "
            f"{html.escape(', '.join(cast(list[str], group['shot_ids'])))}"
            "</li>"
            for group in cast(list[dict[str, object]], run.result_json.get("duplicates", []))
        )
        assessment_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(row['status']))}</td>"
            f"<td>{_number(row['score_raw']):.3f}</td>"
            f"<td>{_integer(row['support_groups'])}</td>"
            f"<td>{html.escape(', '.join(cast(list[str], row['reasons'])))}</td>"
            "</tr>"
            for row in cast(list[dict[str, object]], run.result_json["assessments"])
        )
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>CoFrame EventGraph {html.escape(str(run.id))}</title>
<style>
body{{font:14px system-ui,sans-serif;margin:0;background:#f5f2ea;color:#1c252b}}
header{{padding:24px;background:#173042;color:#fff}}main{{padding:24px;max-width:1400px;margin:auto}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
.event-card{{background:#fff;padding:16px;border-radius:10px;box-shadow:0 2px 8px #0002}}
.thumbs{{display:flex;overflow:auto;gap:8px}}figure{{margin:0;min-width:180px}}
img{{width:180px;height:110px;object-fit:cover;border-radius:6px}}figcaption{{font-size:11px;overflow-wrap:anywhere}}
table{{border-collapse:collapse;width:100%;background:#fff}}
th,td{{padding:7px;border:1px solid #ccd3d7;text-align:left}}
code{{overflow-wrap:anywhere}}section{{margin:24px 0}}.meta{{opacity:.8}}
</style></head><body><header><h1>CoFrame EventGraph diagnostic</h1>
<p class="meta">Run {html.escape(str(run.id))} · {html.escape(run.algorithm_version)} ·
status {html.escape(run.status)} · input {html.escape(run.input_digest.hex())}</p></header>
<main><section><h2>Events</h2><div class="grid">{''.join(cards)}</div></section>
<section><h2>Duplicate groups</h2><ul>{duplicate_markup or '<li>None</li>'}</ul></section>
<section><h2>Graph relationships</h2><table><thead><tr>
<th>Relation</th><th>Source</th><th>Target</th><th>Raw score</th><th>Reasons</th>
</tr></thead><tbody>{edge_rows}</tbody></table></section>
<section><h2>Candidate assessments</h2><table><thead><tr><th>Status</th>
<th>Raw score</th><th>Support groups</th><th>Reasons</th>
</tr></thead><tbody>{assessment_rows}</tbody></table></section>
<section><p>Unknown assessments are retained and are not rendered as negative edges.
All previews are read from authorization-checked keyframe objects for this run.</p></section>
</main></body></html>"""
