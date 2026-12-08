from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from coframe_backend.analysis.cache import (
    AnalysisCacheIdentity,
    cache_reuse_class,
    is_cache_reusable,
)
from coframe_backend.analysis.objects import AnalysisObjectStore
from coframe_backend.config import Settings
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_artifacts import Candidate, JournalState
from coframe_contracts.task import AnalysisInput, TaskSubmission
from coframe_evaluation.cosense.models import (
    ModelError,
    _child_environment,
    _infer,
    _parse_whisper_json,
)


def _identity(**updates: object) -> AnalysisCacheIdentity:
    values: dict[str, object] = {
        "scope_id": "1" * 32,
        "asset_id": "00000000-0000-4000-8000-000000000001",
        "source_sha256": "a" * 64,
        "source_stream_index": 0,
        "source_time_map_version": "b" * 64,
        "time_contract_version": "coframe.time/source-pts-half-open/v1",
        "module": "COQUALITY",
        "algorithm_version": "coframe.coquality/v0.1.1",
        "schema_version": "coframe.coquality-result/v1",
        "config_sha256": "c" * 64,
        "dependency_digest": "d" * 64,
        "model_weight_sha256": None,
        "preprocessing_version": "shot-bgr/v1",
        "runtime_identity": "python=3.12;opencv=5",
        "label_mapping_sha256": None,
        "authorization_purposes": ("ORIGINAL_READ", "VISUAL_ANALYSIS"),
        "authorization_versions": (("ORIGINAL_READ", 1), ("VISUAL_ANALYSIS", 2)),
    }
    values.update(updates)
    return AnalysisCacheIdentity(**values)  # type: ignore[arg-type]


def test_cache_identity_changes_for_every_material_dependency() -> None:
    baseline = _identity()
    assert baseline.sha256 == _identity().sha256
    changes = (
        {"config_sha256": "e" * 64},
        {"dependency_digest": "f" * 64},
        {"model_weight_sha256": "1" * 64},
        {"runtime_identity": "python=3.13"},
        {"authorization_versions": (("ORIGINAL_READ", 1), ("VISUAL_ANALYSIS", 3))},
    )
    assert all(_identity(**change).sha256 != baseline.sha256 for change in changes)


def test_cache_reuse_distinguishes_deterministic_unavailability_from_failures() -> None:
    assert is_cache_reusable("AVAILABLE", None)
    assert cache_reuse_class("UNAVAILABLE", "NO_AUDIO") == "DETERMINISTIC_NO_AUDIO"
    assert cache_reuse_class("UNAVAILABLE", "ASR_NOT_REQUESTED") == "USER_DISABLED"
    assert cache_reuse_class("UNAVAILABLE", "MODEL_UNAVAILABLE") == "MODEL_MISSING"
    assert cache_reuse_class("FAILED", "TASK_TIMEOUT") == "TIMEOUT"
    assert (
        cache_reuse_class("PARTIAL", "UNRELIABLE_PCM_TIME", module="COAUDIO")
        == "DETERMINISTIC_PARTIAL"
    )
    assert is_cache_reusable("PARTIAL", "UNRELIABLE_PCM_TIME", module="COAUDIO")
    assert not is_cache_reusable("PARTIAL", "WINDOW_FAILED", module="COSENSE_ASR")
    assert not is_cache_reusable("UNAVAILABLE", "MODEL_UNAVAILABLE")
    assert not is_cache_reusable("UNAVAILABLE", "ARTIFACT_INTEGRITY_FAILED")


def test_analysis_request_cannot_supply_authorization_and_requires_asr_module() -> None:
    asset_id = uuid4()
    with pytest.raises(ValidationError):
        AnalysisInput.model_validate(
            {
                "task_type": "MULTIMODAL_ANALYSIS",
                "asset_id": asset_id,
                "requested_modules": ["COSHOT"],
                "authorization_reference": "forged",
            }
        )
    with pytest.raises(ValidationError, match="ASR cannot"):
        AnalysisInput(
            task_type="MULTIMODAL_ANALYSIS",
            asset_id=asset_id,
            requested_modules=[
                "COSHOT",
                "COQUALITY",
                "COKEY",
                "COAUDIO",
                "COSENSE_VISUAL",
                "COSENSE_SEMANTIC",
            ],
            asr_requested=True,
        )
    with pytest.raises(ValidationError, match="core modules"):
        AnalysisInput(
            task_type="MULTIMODAL_ANALYSIS",
            asset_id=asset_id,
            requested_modules=["COSHOT"],
        )
    with pytest.raises(ValidationError, match="unique"):
        AnalysisInput(
            task_type="MULTIMODAL_ANALYSIS",
            asset_id=asset_id,
            requested_modules=["COSHOT", "COSHOT"],
        )


def test_analysis_task_round_trip_has_no_external_path_or_grant_fields() -> None:
    submission = TaskSubmission(
        media_scope="local-test",
        input=AnalysisInput(
            task_type="MULTIMODAL_ANALYSIS",
            asset_id=uuid4(),
            requested_modules=[
                "COSHOT",
                "COQUALITY",
                "COKEY",
                "COAUDIO",
                "COSENSE_VISUAL",
                "COSENSE_SEMANTIC",
            ],
        ),
    )
    payload = submission.model_dump(mode="json")
    assert "path" not in payload["input"]
    assert "authorization_reference" not in payload["input"]
    assert TaskSubmission.model_validate(payload) == submission


def test_scoped_derived_objects_ignore_display_names_and_keep_integrity(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        db_password=SecretStr("unused"),
        media_test_root=tmp_path,
    )
    store = AnalysisObjectStore(settings)
    content = "中文 空格.png".encode()
    first = store.commit(uuid4(), store.stage_bytes(content, "png"))
    second = store.commit(uuid4(), store.stage_bytes(content, "png"))
    assert first.object_key.startswith("analysis/")
    assert "中文" not in first.object_key
    assert first.object_key != second.object_key
    assert store.verify(first.path, first.sha256, first.size_bytes)
    with pytest.raises(MediaError, match="Unsafe"):
        store.resolve("../outside/payload.npz")


def test_concurrent_feature_object_commit_is_deduplicated(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        db_password=SecretStr("unused"),
        media_test_root=tmp_path,
    )
    store = AnalysisObjectStore(settings)
    scope_id = uuid4()
    content = b'{"schema_version":"fixture","embedding":[1,0]}'

    def publish() -> tuple[str, str]:
        stored = store.commit(scope_id, store.stage_bytes(content, "json"))
        return stored.object_key, stored.sha256

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _index: publish(), range(8)))
    assert len({row[0] for row in results}) == 1
    stored = store.resolve(results[0][0])
    assert store.verify(stored, results[0][1], len(content))


def test_multi_object_journal_is_backward_compatible() -> None:
    first = Candidate(
        key=f"analysis/{'a' * 24}/{'d' * 64}.png",
        sha256="d" * 64,
        size=10,
    )
    second = Candidate(
        key=f"analysis/{'e' * 24}/{'2' * 64}.json",
        sha256="2" * 64,
        size=20,
    )
    state = JournalState(candidates=[first, second])
    assert JournalState.model_validate_json(state.model_dump_json()).candidates == [
        first,
        second,
    ]
    assert Candidate.model_validate_json(first.model_dump_json()) == first


def test_structured_asr_distinguishes_blank_invalid_and_valid() -> None:
    document = {
        "transcription": [
            {"offsets": {"from": 0, "to": 500}, "text": "第一句"},
            {"offsets": {"from": 500, "to": 600}, "text": "   "},
            {"offsets": {"from": 700, "to": 700}, "text": "非法时间"},
            {"offsets": {"from": 800, "to": 1000}, "text": "第二句"},
        ]
    }
    parsed = _parse_whisper_json(json.dumps(document).encode())
    assert [row.text for row in parsed.hypotheses] == ["第一句", "第二句"]
    assert parsed.blank_records == 1
    assert parsed.invalid_records == 1
    assert parsed.errors == ("INVALID_TIME_2",)


def test_model_environment_excludes_unrelated_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    monkeypatch.setenv("COFRAME_SECRET", "must-not-leak")
    environment = _child_environment(tmp_path)
    assert "OPENAI_API_KEY" not in environment
    assert "COFRAME_SECRET" not in environment
    assert environment["TEMP"] == str(tmp_path)


def test_model_runtime_output_is_bounded_during_execution() -> None:
    script = "import sys; sys.stdout.write('x' * 600000); sys.stdout.flush()"
    with pytest.raises(ModelError, match="MODEL_OUTPUT_BUDGET"):
        _infer([sys.executable, "-c", script], b"", 10, None)
