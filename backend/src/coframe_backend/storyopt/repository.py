"""Authorization-consistent StoryOpt read model and diagnostic."""

from __future__ import annotations

import html
from datetime import UTC
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.config import Settings
from coframe_backend.db.models import (
    StoryOptDependency,
    StoryOptRun,
    StoryOptTimelineClip,
)
from coframe_backend.eventgraph.repository import EventGraphRepository
from coframe_backend.media.errors import MediaError
from coframe_contracts.storyopt import StoryOptRunDetail, StoryOptRunStatus


class StoryOptRepository:
    def __init__(
        self,
        session: Session,
        scope_id: UUID,
        access: AnalysisAccessService,
        settings: Settings,
    ) -> None:
        self.session = session
        self.scope_id = scope_id
        self.access = access
        self.settings = settings

    def _run(self, run_id: UUID, *, lock: bool = True) -> StoryOptRun:
        run = self.session.scalar(
            select(StoryOptRun).where(
                StoryOptRun.id == run_id,
                StoryOptRun.scope_id == self.scope_id,
                StoryOptRun.status != "WITHDRAWN",
            )
        )
        if run is None:
            raise MediaError(
                code="STORYOPT_RESULT_UNAVAILABLE",
                message="StoryOpt result is unavailable",
                status_code=404,
            )
        EventGraphRepository(
            self.session,
            self.scope_id,
            self.access,
        )._run(run.graph_run_id, lock=lock)
        dependency_query = select(StoryOptDependency).where(StoryOptDependency.run_id == run.id)
        if lock:
            dependency_query = dependency_query.with_for_update()
        dependencies = list(self.session.scalars(dependency_query))
        self._verify_music_dependencies(run, dependencies, lock=lock)
        return run

    def _verify_music_dependencies(
        self,
        run: StoryOptRun,
        dependencies: list[StoryOptDependency],
        *,
        lock: bool,
    ) -> None:
        rows = [row for row in dependencies if row.dependency_type == "MUSIC"]
        if not rows:
            return
        music_ids = sorted(
            {
                str(row.payload_json.get("music_id"))
                for row in rows
                if row.payload_json.get("music_id")
            }
        )
        if len(music_ids) != len(rows):
            raise MediaError(
                code="STORYOPT_MUSIC_DEPENDENCY_INVALID",
                message="StoryOpt music dependency identity is incomplete",
                status_code=409,
            )
        from coframe_backend.storyopt.pipeline import StoryOptPipeline

        engine = cast(Engine, self.session.get_bind())
        current = StoryOptPipeline(self.settings, engine)._music(
            self.session,
            self.scope_id,
            music_ids,
            lock=lock,
            probe_files=True,
        )
        expected = {
            str(row.payload_json.get("music_id")): (
                str(row.payload_json.get("asset_id")),
                str(row.payload_json.get("file_sha256")),
                str(row.payload_json.get("authorization_ref")),
                int(str(row.payload_json.get("authorization_version", 0))),
            )
            for row in rows
        }
        actual = {
            row.music_id: (
                str(row.asset_id),
                row.file_sha256,
                row.authorization_ref,
                row.authorization_version,
            )
            for row in current
        }
        if actual != expected:
            raise MediaError(
                code="STORYOPT_MUSIC_AUTHORIZATION_CHANGED",
                message="StoryOpt music authorization changed after publication",
                status_code=404,
            )
        timeline = run.result_json.get("timeline")
        if isinstance(timeline, dict):
            audio_tracks = timeline.get("audio_tracks", [])
            expected_asset_ids = {item[0] for item in expected.values()}
            if isinstance(audio_tracks, list) and any(
                isinstance(row, dict)
                and row.get("kind") == "MUSIC"
                and str(row.get("asset_id")) not in expected_asset_ids
                for row in audio_tracks
            ):
                raise MediaError(
                    code="STORYOPT_MUSIC_DEPENDENCY_INVALID",
                    message="StoryOpt timeline references music without a dependency",
                    status_code=409,
                )

    def detail(self, run_id: UUID) -> StoryOptRunDetail:
        run = self._run(run_id)
        dependencies = list(
            self.session.scalars(
                select(StoryOptDependency)
                .where(StoryOptDependency.run_id == run.id)
                .order_by(
                    StoryOptDependency.dependency_type,
                    StoryOptDependency.dependency_id,
                )
            )
        )
        return StoryOptRunDetail(
            run=StoryOptRunStatus(
                run_id=run.id,
                scope_id=run.scope_id,
                task_id=run.task_id,
                graph_run_id=run.graph_run_id,
                status=cast(Any, run.status),
                algorithm_version=run.algorithm_version,
                config_sha256=run.config_sha256.hex(),
                input_digest=run.input_digest.hex(),
                created_at=run.created_at.replace(tzinfo=UTC),
                completed_at=(
                    run.completed_at.replace(tzinfo=UTC) if run.completed_at is not None else None
                ),
            ),
            result=dict(run.result_json),
            authorization_snapshot=list(run.authorization_snapshot),
            dependencies=[
                {
                    "dependency_type": row.dependency_type,
                    "dependency_id": row.dependency_id,
                    "dependency_digest": row.dependency_digest.hex(),
                    "payload": dict(row.payload_json),
                }
                for row in dependencies
            ],
        )

    def timeline(self, run_id: UUID) -> dict[str, object]:
        run = self._run(run_id)
        timeline = run.result_json.get("timeline")
        if not isinstance(timeline, dict):
            raise MediaError(
                code="STORYOPT_TIMELINE_UNAVAILABLE",
                message="StoryOpt result has no valid timeline",
                status_code=404,
            )
        return timeline

    def reasons(self, run_id: UUID) -> dict[str, object]:
        run = self._run(run_id)
        return {
            "schema_version": "coframe.storyopt-reasons/v1",
            "run_id": str(run.id),
            "objective": run.result_json.get("objective"),
            "constraints": run.result_json.get("constraints", []),
            "unselected_candidates": run.result_json.get("unselected_candidates", []),
            "warnings": run.result_json.get("warnings", []),
        }

    def unmet(self, run_id: UUID) -> dict[str, object]:
        run = self._run(run_id)
        constraints = cast(
            list[dict[str, object]],
            run.result_json.get("constraints", []),
        )
        return {
            "schema_version": "coframe.storyopt-unmet/v1",
            "run_id": str(run.id),
            "status": run.status,
            "unmet": [row for row in constraints if not bool(row.get("satisfied"))],
            "infeasibility_reasons": run.result_json.get("infeasibility_reasons", []),
            "adjustment_suggestions": run.result_json.get("adjustment_suggestions", []),
        }

    def clips(self, run_id: UUID) -> list[dict[str, object]]:
        run = self._run(run_id)
        rows = list(
            self.session.scalars(
                select(StoryOptTimelineClip)
                .where(StoryOptTimelineClip.run_id == run.id)
                .order_by(StoryOptTimelineClip.ordinal)
            )
        )
        return [
            {
                **dict(row.payload_json),
                "run_id": str(run.id),
            }
            for row in rows
        ]

    def visualization_html(self, run_id: UUID) -> str:
        run = self._run(run_id)
        result = run.result_json
        timeline = result.get("timeline")
        clips = self.clips(run_id)
        intent = result.get("intent")
        if intent is None and isinstance(timeline, dict):
            intent = timeline.get("intent")
        constraints = cast(list[dict[str, object]], result.get("constraints", []))
        unselected = cast(
            list[dict[str, object]],
            result.get("unselected_candidates", []),
        )
        warnings = cast(list[object], result.get("warnings", []))
        clip_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(row.get('ordinal')))}</td>"
            f"<td>{html.escape(str(row.get('event_id')))}</td>"
            f"<td>{html.escape(str(row.get('source_start_us')))}.."
            f"{html.escape(str(row.get('source_end_us')))}</td>"
            f"<td>{html.escape(str(row.get('output_start_us')))}.."
            f"{html.escape(str(row.get('output_end_us')))}</td>"
            f"<td>{html.escape(', '.join(cast(list[str], row.get('selection_reasons', []))))}</td>"
            "</tr>"
            for row in clips
        )
        transition_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(row.get('kind')))}</td>"
            f"<td>{html.escape(str(row.get('from_clip_id')))}</td>"
            f"<td>{html.escape(str(row.get('to_clip_id')))}</td>"
            f"<td>{html.escape(str(row.get('overlap_us')))}</td>"
            f"<td>{html.escape(str(row.get('render_status')))}</td>"
            "</tr>"
            for row in cast(
                list[dict[str, object]],
                timeline.get("transitions", []) if isinstance(timeline, dict) else [],
            )
        )
        constraint_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(row.get('constraint_id')))}</td>"
            f"<td>{html.escape(str(row.get('satisfied')))}</td>"
            f"<td>{html.escape(str(row.get('detail')))}</td>"
            "</tr>"
            for row in constraints
        )
        unselected_rows = "".join(
            "<li>"
            f"{html.escape(str(row.get('candidate_id')))}: "
            f"{html.escape(str(row.get('reason')))}"
            "</li>"
            for row in unselected
        )
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>CoFrame StoryOpt {html.escape(str(run.id))}</title>
<style>
body{{font:14px system-ui,sans-serif;margin:0;background:#f4f0e8;color:#19272f}}
header{{padding:24px;background:#153646;color:#fff}}main{{padding:24px;max-width:1300px;margin:auto}}
section{{background:#fff;margin:18px 0;padding:18px;border-radius:10px}}
table{{border-collapse:collapse;width:100%}}
th,td{{padding:7px;border:1px solid #cad2d6;text-align:left}}
code,pre{{overflow-wrap:anywhere;white-space:pre-wrap}}.meta{{opacity:.82}}
</style></head><body><header><h1>StoryOpt diagnostic</h1>
<p class="meta">Run {html.escape(str(run.id))} · status {html.escape(run.status)} ·
input {html.escape(run.input_digest.hex())}</p></header><main>
<section><h2>Creation intent</h2><pre>{html.escape(json_text(intent))}</pre></section>
<section><h2>Timeline clips</h2><table><thead><tr><th>#</th><th>Event</th>
<th>Source µs</th><th>Output µs</th><th>Reasons</th></tr></thead>
<tbody>{clip_rows or '<tr><td colspan="5">No valid timeline.</td></tr>'}</tbody></table></section>
<section><h2>Transitions</h2><table><thead><tr><th>Kind</th><th>From</th>
<th>To</th><th>Overlap</th><th>Render status</th></tr></thead>
<tbody>{transition_rows or '<tr><td colspan="5">None</td></tr>'}</tbody></table></section>
<section><h2>Hard constraints</h2><table><thead><tr><th>ID</th>
<th>Satisfied</th><th>Detail</th></tr></thead><tbody>{constraint_rows}</tbody></table></section>
<section><h2>Unselected candidates and reasons</h2>
<ul>{unselected_rows or "<li>None</li>"}</ul></section>
<section><h2>Warnings</h2><pre>{html.escape(json_text(warnings))}</pre></section>
<section><p>This page renders persisted algorithm output only. Unsupported filters,
music, subtitles and overlaps are shown by their declared phase status and are not
claimed as rendered media.</p></section></main></body></html>"""


def json_text(value: object) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


__all__ = ["StoryOptRepository"]
