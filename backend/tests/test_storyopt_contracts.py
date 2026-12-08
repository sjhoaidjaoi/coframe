from __future__ import annotations

# ruff: noqa: RUF001
from uuid import uuid4

import pytest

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
