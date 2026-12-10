"""Dependency-driven automatic edit coordination without nested Worker waits."""

from __future__ import annotations

import time
from uuid import UUID

from sqlalchemy import Engine

from coframe_backend.alignment.service import AlignmentService
from coframe_backend.analysis.service import AnalysisService
from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import AutoEditRun, StoryOptRun
from coframe_backend.db.session import create_session_factory
from coframe_backend.eventgraph.service import EventGraphService
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import Lease, TaskDeferred
from coframe_backend.storyopt.service import StoryOptService
from coframe_backend.storyrender.service import StoryRenderService
from coframe_contracts.alignment import AlignmentAssetInput, AlignmentInput
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.story_render import StoryRenderTaskInput
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import (
    DEFAULT_ANALYSIS_MODULES,
    AnalysisInput,
    TaskStage,
    TaskState,
    TaskStatus,
    TaskSubmission,
)
from storyopt import parse_intent


class AutoEditPipeline:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ_COMMITTED")
        )
        self.service = AutoEditService(settings, engine)
        self.queue = self.service.queue

    def run(self, lease: Lease) -> UUID:
        input_value = lease.submission.input
        if not isinstance(input_value, AutoEditTaskInput):
            raise ValueError("AutoEditPipeline requires AUTO_EDIT input")
        run = self.service.ensure_run(lease.task_id)
        try:
            if run.stage == "ANALYSIS":
                self._analysis(run.id, input_value)
            elif run.stage == "ALIGNMENT":
                self._alignment(run.id)
            elif run.stage == "EVENT_GRAPH":
                self._eventgraph(run.id)
            elif run.stage == "STORY_OPT":
                self._storyopt(run.id, input_value)
            elif run.stage == "RENDER":
                self._render(run.id)
            elif run.stage == "COMPLETE" and run.status == "SUCCEEDED":
                return run.id
            else:
                raise MediaError(
                    code="AUTO_EDIT_STATE_INVALID",
                    message="Automatic edit run state is invalid",
                )
            current = self._row(run.id)
            if current.status == "SUCCEEDED":
                return current.id
            raise TaskDeferred(
                TaskStage.WAITING,
                f"{current.stage}_CHILDREN_PENDING",
            )
        except MediaError as exc:
            self._fail(run.id, exc.code, exc.message)
            raise

    def _analysis(self, run_id: UUID, input_value: AutoEditTaskInput) -> None:
        self._start_timing(run_id, "analysis")
        row = self._row(run_id)
        intent = parse_intent(input_value.prompt)
        asr_requested = intent.subtitle_requirement != "NONE"
        modules = list(DEFAULT_ANALYSIS_MODULES)
        if asr_requested and "COSENSE_ASR" not in modules:
            modules.append("COSENSE_ASR")
        analysis_service = AnalysisService(self.settings, self.engine)
        task_map = {str(key): str(value) for key, value in row.analysis_task_ids.items()}
        for asset_id in input_value.asset_ids:
            key = str(asset_id)
            task_id = (
                UUID(task_map[key])
                if key in task_map
                else analysis_service.submit(
                    TaskSubmission(
                        media_scope=self.settings.resolved_media_scope_code,
                        input=AnalysisInput(
                            task_type="MULTIMODAL_ANALYSIS",
                            asset_id=asset_id,
                            requested_modules=modules,
                            asr_requested=asr_requested,
                            visual_model_requested=True,
                        ),
                        max_retries=2,
                    )
                ).task_id
            )
            task_map[key] = str(task_id)
        self._update(
            run_id,
            analysis_task_ids=task_map,
            progress=5,
        )
        statuses = {key: self._status(UUID(task_id)) for key, task_id in task_map.items()}
        if any(value.state != TaskState.SUCCEEDED for value in statuses.values()):
            return
        run_ids = {
            key: str(status.result_id)
            for key, status in statuses.items()
            if status.result_id is not None
        }
        self._update(
            run_id,
            analysis_run_ids=run_ids,
            stage="ALIGNMENT",
            progress=20,
        )
        self._finish_timing(run_id, "analysis")

    def _alignment(self, run_id: UUID) -> None:
        self._start_timing(run_id, "alignment")
        row = self._row(run_id)
        task_id = row.alignment_task_id
        if task_id is None:
            assets = [
                AlignmentAssetInput(
                    asset_id=UUID(str(asset_id)),
                    analysis_run_id=UUID(str(analysis_run_id)),
                )
                for asset_id, analysis_run_id in row.analysis_run_ids.items()
            ]
            if len(assets) < 2:
                raise MediaError(
                    code="AUTO_EDIT_ALIGNMENT_REQUIRES_MULTIPLE_ASSETS",
                    message="Automatic edit alignment requires at least two assets",
                    status_code=422,
                )
            task_id = (
                AlignmentService(self.settings, self.engine)
                .submit(
                    TaskSubmission(
                        media_scope=self.settings.resolved_media_scope_code,
                        input=AlignmentInput(
                            task_type="CROSS_DEVICE_ALIGNMENT",
                            assets=assets,
                        ),
                        max_retries=2,
                    )
                )
                .task_id
            )
            self._update(
                run_id,
                alignment_task_id=task_id,
                progress=30,
            )
        status = self._status(task_id)
        if status.state == TaskState.SUCCEEDED and status.result_id is not None:
            self._update(
                run_id,
                alignment_run_id=status.result_id,
                stage="EVENT_GRAPH",
                progress=40,
            )
            self._finish_timing(run_id, "alignment")

    def _eventgraph(self, run_id: UUID) -> None:
        self._start_timing(run_id, "event_graph")
        row = self._row(run_id)
        task_id = row.eventgraph_task_id
        if task_id is None:
            if row.alignment_run_id is None:
                raise MediaError(
                    code="AUTO_EDIT_ALIGNMENT_MISSING",
                    message="Automatic edit alignment result is unavailable",
                )
            task_id = (
                EventGraphService(self.settings, self.engine)
                .submit(
                    TaskSubmission(
                        media_scope=self.settings.resolved_media_scope_code,
                        input=EventGraphInput(
                            task_type="EVENT_GRAPH",
                            alignment_run_id=row.alignment_run_id,
                        ),
                        max_retries=2,
                    )
                )
                .task_id
            )
            self._update(
                run_id,
                eventgraph_task_id=task_id,
                progress=50,
            )
        status = self._status(task_id)
        if status.state == TaskState.SUCCEEDED and status.result_id is not None:
            self._update(
                run_id,
                eventgraph_run_id=status.result_id,
                stage="STORY_OPT",
                progress=60,
            )
            self._finish_timing(run_id, "event_graph")

    def _storyopt(
        self,
        run_id: UUID,
        input_value: AutoEditTaskInput,
    ) -> None:
        self._start_timing(run_id, "story_opt")
        row = self._row(run_id)
        task_id = row.storyopt_task_id
        if task_id is None:
            if row.eventgraph_run_id is None:
                raise MediaError(
                    code="AUTO_EDIT_EVENTGRAPH_MISSING",
                    message="Automatic edit EventGraph result is unavailable",
                )
            task_id = (
                StoryOptService(self.settings, self.engine)
                .submit(
                    TaskSubmission(
                        media_scope=self.settings.resolved_media_scope_code,
                        input=StoryOptTaskInput(
                            task_type="STORY_OPT",
                            graph_run_id=row.eventgraph_run_id,
                            prompt=input_value.prompt,
                            requested_music_ids=list(input_value.requested_music_ids),
                        ),
                        max_retries=1,
                    )
                )
                .task_id
            )
            self._update(
                run_id,
                storyopt_task_id=task_id,
                progress=70,
            )
        status = self._status(task_id)
        if status.state != TaskState.SUCCEEDED or status.result_id is None:
            return
        with self.sessions() as session:
            storyopt = session.get(StoryOptRun, status.result_id)
        if storyopt is None:
            raise MediaError(
                code="AUTO_EDIT_STORYOPT_MISSING",
                message="Automatic edit StoryOpt result is unavailable",
            )
        if storyopt.status != "FEASIBLE":
            self._finish(
                run_id,
                status="INFEASIBLE",
                stage="FAILED",
                progress=100,
                error_code="AUTO_EDIT_STORY_INFEASIBLE",
                error_summary=storyopt.status,
            )
            raise MediaError(
                code="AUTO_EDIT_STORY_INFEASIBLE",
                message="Automatic edit constraints are not feasible",
                status_code=409,
            )
        if not isinstance(storyopt.result_json.get("render_plan"), dict):
            raise MediaError(
                code="AUTO_EDIT_RENDER_PLAN_UNSUPPORTED",
                message="StoryOpt returned no executable Phase 07 render plan",
                status_code=409,
            )
        self._update(
            run_id,
            storyopt_run_id=storyopt.id,
            stage="RENDER",
            progress=80,
        )
        self._finish_timing(run_id, "story_opt")

    def _render(self, run_id: UUID) -> None:
        self._start_timing(run_id, "render")
        row = self._row(run_id)
        task_id = row.render_task_id
        if task_id is None:
            if row.storyopt_run_id is None:
                raise MediaError(
                    code="AUTO_EDIT_STORYOPT_MISSING",
                    message="Automatic edit StoryOpt result is unavailable",
                )
            task_id = (
                StoryRenderService(
                    self.settings,
                    self.engine,
                )
                .submit(
                    TaskSubmission(
                        media_scope=self.settings.resolved_media_scope_code,
                        input=StoryRenderTaskInput(
                            task_type="STORY_RENDER",
                            storyopt_run_id=row.storyopt_run_id,
                        ),
                        max_retries=1,
                    )
                )
                .task_id
            )
            self._update(
                run_id,
                render_task_id=task_id,
                progress=90,
            )
        status = self._status(task_id)
        if status.state != TaskState.SUCCEEDED or status.result_id is None:
            return
        render = StoryRenderService(self.settings, self.engine).get(status.result_id)
        if render.status != "SUCCEEDED":
            raise MediaError(
                code="AUTO_EDIT_RENDER_FAILED",
                message="Automatic edit render did not succeed",
                status_code=409,
            )
        self._finish(
            run_id,
            status="SUCCEEDED",
            stage="COMPLETE",
            progress=100,
            render_run_id=status.result_id,
        )
        self._finish_timing(run_id, "render")

    def _status(self, task_id: UUID) -> TaskStatus:
        status = self.queue.get(task_id)
        if status.state == TaskState.FAILED:
            raise MediaError(
                code=status.error_code or "AUTO_EDIT_CHILD_FAILED",
                message="Automatic edit child task failed",
                status_code=409,
            )
        if status.state == TaskState.CANCELLED:
            raise MediaError(
                code="AUTO_EDIT_CANCELLED",
                message="Automatic edit child task was cancelled",
                status_code=409,
            )
        return status

    def _row(self, run_id: UUID) -> AutoEditRun:
        with self.sessions() as session:
            row = session.get(AutoEditRun, run_id)
            if row is None:
                raise MediaError(
                    code="AUTO_EDIT_NOT_FOUND",
                    message="Automatic edit run is unavailable",
                )
            session.expunge(row)
            return row

    def _update(self, run_id: UUID, **fields: object) -> None:
        with self.sessions.begin() as session:
            row = session.get(AutoEditRun, run_id, with_for_update=True)
            if row is None:
                raise MediaError(
                    code="AUTO_EDIT_NOT_FOUND",
                    message="Automatic edit run is unavailable",
                )
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = utc_now_naive()

    def _start_timing(self, run_id: UUID, key: str) -> None:
        with self.sessions.begin() as session:
            row = session.get(AutoEditRun, run_id, with_for_update=True)
            if row is None:
                raise MediaError(
                    code="AUTO_EDIT_NOT_FOUND",
                    message="Automatic edit run is unavailable",
                )
            timings = dict(row.timings_json)
            timings.setdefault(f"{key}_started_at_unix_ms", round(time.time() * 1000))
            row.timings_json = timings
            row.updated_at = utc_now_naive()

    def _finish_timing(self, run_id: UUID, key: str) -> None:
        with self.sessions.begin() as session:
            row = session.get(AutoEditRun, run_id, with_for_update=True)
            if row is None:
                raise MediaError(
                    code="AUTO_EDIT_NOT_FOUND",
                    message="Automatic edit run is unavailable",
                )
            timings = dict(row.timings_json)
            started = timings.get(f"{key}_started_at_unix_ms")
            if isinstance(started, (int, float)):
                timings[f"{key}_ms"] = max(
                    0,
                    round(time.time() * 1000 - started),
                )
            row.timings_json = timings
            row.updated_at = utc_now_naive()

    def _finish(
        self,
        run_id: UUID,
        *,
        status: str,
        stage: str,
        progress: int,
        render_run_id: UUID | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> None:
        with self.sessions.begin() as session:
            row = session.get(AutoEditRun, run_id, with_for_update=True)
            if row is None:
                raise MediaError(
                    code="AUTO_EDIT_NOT_FOUND",
                    message="Automatic edit run is unavailable",
                )
            row.status = status
            row.stage = stage
            row.progress = progress
            row.render_run_id = render_run_id or row.render_run_id
            row.error_code = error_code
            row.error_summary = error_summary
            completed_at = utc_now_naive()
            row.updated_at = completed_at
            row.completed_at = completed_at
            timings = dict(row.timings_json)
            timings["total_ms"] = max(
                0,
                round((completed_at - row.created_at).total_seconds() * 1000),
            )
            row.timings_json = timings

    def _fail(self, run_id: UUID, code: str, message: str) -> None:
        with self.sessions.begin() as session:
            row = session.get(AutoEditRun, run_id, with_for_update=True)
            if row is None or row.status != "RUNNING":
                return
            row.status = "FAILED"
            row.stage = "FAILED"
            row.error_code = code[:80]
            row.error_summary = message[:500]
            completed_at = utc_now_naive()
            row.updated_at = completed_at
            row.completed_at = completed_at
            timings = dict(row.timings_json)
            timings["total_ms"] = max(
                0,
                round((completed_at - row.created_at).total_seconds() * 1000),
            )
            row.timings_json = timings


__all__ = ["AutoEditPipeline"]
