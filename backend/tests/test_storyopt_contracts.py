from __future__ import annotations

# ruff: noqa: RUF001
from uuid import uuid4

import pytest

from coframe_contracts.auto_edit import AutoEditRunStatus, AutoEditTaskInput
from coframe_contracts.story_render import StoryRenderTaskInput
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import TaskSubmission


def test_storyopt_task_contract_resolves_graph_server_side() -> None:
    submission = TaskSubmission.model_validate(
        {
            "media_scope": "phase06-test",
            "input": {
                "task_type": "STORY_OPT",
                "graph_run_id": str(uuid4()),
                "prompt": "剪一个30秒轻快旅行vlog，保留现场原声",
            },
        }
    )
    assert isinstance(submission.input, StoryOptTaskInput)
    assert "asset_ids" not in submission.input.model_dump()
    assert submission.input.requested_music_ids == []


def test_storyopt_prompt_limits_are_enforced() -> None:
    with pytest.raises(ValueError):
        StoryOptTaskInput(
            task_type="STORY_OPT",
            graph_run_id=uuid4(),
            prompt="",
        )


def test_phase07_task_discriminators_are_versioned_and_strict() -> None:
    asset_ids = [uuid4(), uuid4()]
    auto = TaskSubmission.model_validate(
        {
            "media_scope": "phase07-test",
            "input": {
                "task_type": "AUTO_EDIT",
                "asset_ids": [str(value) for value in asset_ids],
                "prompt": "制作30秒旅行回顾",
                "requested_music_ids": ["music-light"],
            },
        }
    )
    assert isinstance(auto.input, AutoEditTaskInput)
    render = TaskSubmission.model_validate(
        {
            "media_scope": "phase07-test",
            "input": {
                "task_type": "STORY_RENDER",
                "storyopt_run_id": str(uuid4()),
            },
        }
    )
    assert isinstance(render.input, StoryRenderTaskInput)


def test_auto_edit_status_exposes_observable_stage_timings() -> None:
    status = AutoEditRunStatus.model_validate(
        {
            "run_id": str(uuid4()),
            "scope_id": str(uuid4()),
            "task_id": str(uuid4()),
            "status": "RUNNING",
            "stage": "ALIGNMENT",
            "progress": 25,
            "asset_ids": [str(uuid4())],
            "prompt": "制作一段旅行回顾",
            "requested_music_ids": [],
            "analysis_task_ids": {},
            "analysis_run_ids": {},
            "alignment_task_id": None,
            "alignment_run_id": None,
            "eventgraph_task_id": None,
            "eventgraph_run_id": None,
            "storyopt_task_id": None,
            "storyopt_run_id": None,
            "render_task_id": None,
            "render_run_id": None,
            "timings": {"analysis_ms": 1234},
            "error_code": None,
            "error_summary": None,
            "created_at": "2026-12-08T00:00:00Z",
            "updated_at": "2026-12-08T00:00:01Z",
            "completed_at": None,
        }
    )
    assert status.timings == {"analysis_ms": 1234}
