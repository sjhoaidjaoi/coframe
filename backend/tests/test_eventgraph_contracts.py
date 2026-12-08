from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from coframe_contracts.eventgraph import (
    EventGraphConstraintInput,
    EventGraphInput,
)
from coframe_contracts.task import TaskSubmission


def test_eventgraph_task_contract_resolves_alignment_not_client_sources() -> None:
    submission = TaskSubmission.model_validate(
        {
            "media_scope": "phase05-test",
            "input": {
                "task_type": "EVENT_GRAPH",
                "alignment_run_id": str(uuid4()),
                "constraints": [
                    {
                        "source_shot_id": "asset-a:shot-1",
                        "target_shot_id": "asset-b:shot-1",
                        "relation": "SAME_EVENT",
                        "source_ref": "user:same",
                    }
                ],
            },
        }
    )
    assert isinstance(submission.input, EventGraphInput)
    assert "asset_ids" not in submission.input.model_dump()


def test_eventgraph_constraint_rejects_self_reference() -> None:
    with pytest.raises(ValidationError):
        EventGraphConstraintInput(
            source_shot_id="same",
            target_shot_id="same",
            relation="DIFFERENT_EVENT",
            source_ref="user:test",
        )
