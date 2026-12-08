from __future__ import annotations

import sys
import time
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from coaudio import AudioFeatureConfig, AudioStreamMetadata, CoAudio
from coaudio.contracts import RationalTimeBase
from coaudio.features import PcmChunk
from coframe_evaluation.cosense.models import LocalVision, LocalWhisper, ModelError, _infer
from cokey.contracts import (
    BudgetInformation,
    CoverageEvidence,
    FormalQualityReference,
    Keyframe,
    KeyframeQuality,
    RedundancyEvidence,
)
from cosense.contracts import (
    ModelIdentity,
    SemanticFeature,
    SemanticLabel,
    VisualFeature,
    embedding_similarity,
    user_subject_feature,
)
from cosense.speech import SpeechGrant, SpeechHypothesis, map_segments, speech_windows
from cosense.visual import VisualConfig, compare_visual, extract_visual
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

SOURCE = "a" * 64
CONFIG = VisualConfig()


def _frame(*, textured: bool = True) -> tuple[Keyframe, FrameSample]:
    identity = FrameIdentity(
        asset_id="test-source",
        source_sha256=SOURCE,
        source_stream_index=0,
        frame_index=1,
        pts=1,
        time_base_num=1,
        time_base_den=25,
        first_pts=0,
        source_time_us=40_000,
        relative_time_us=40_000,
    )
    image = ImageInfo(
        source_width=240,
        source_height=360,
        display_width=360,
        display_height=240,
        width=360,
        height=240,
        sar_num=1,
        sar_den=1,
        rotation_degrees=90,
        source_pixel_format="yuv420p",
        source_colour_space="bt709",
        source_colour_range="tv",
        source_colour_transfer="bt709",
        source_colour_primaries="bt709",
        normalization="test-display",
    )
    samples = (
        np.random.default_rng(3501).integers(10, 246, (240, 360, 3), dtype=np.uint8)
        if textured
        else np.full((240, 360, 3), 90, dtype=np.uint8)
    )
    key = Keyframe(
        keyframe_id="b" * 64,
        shot_interval_id="test-shot",
        frame=identity,
        rank=1,
        shot_budget=1,
        config_sha256="c" * 64,
        selection_reason=(),
        representative_score=1.0,
        coverage_evidence=CoverageEvidence(
            shot_content_coverage=1.0,
            shot_time_coverage=1.0,
            candidate_count=1,
            selected_time_us=40_000,
            shot_duration_us=80_000,
            normalized_position=0.5,
        ),
        redundancy_evidence=RedundancyEvidence(),
        provisional_quality=KeyframeQuality(),
        budget_information=BudgetInformation(
            per_shot_budget=1,
            selected_rank=1,
            global_budget=1,
            global_keyframes_used=1,
        ),
        formal_quality=FormalQualityReference(
            quality_window_id="d" * 64,
            config_sha256="e" * 64,
            state="AVAILABLE",
            technical_quality_score=0.9,
            window_start_us=0,
            window_end_us=80_000,
        ),
    )
    return key, FrameSample(FrameMetadata(identity=identity, image=image), samples.tobytes())


def _visual() -> VisualFeature:
    return extract_visual(*_frame(), CONFIG)


def test_real_input_identity_and_display_rotation_contract() -> None:
    key, sample = _frame()
    feature = extract_visual(key, sample, CONFIG)
    assert feature.image.rotation_degrees == 90
    assert feature.image.display_width == 360
    assert 0 < len(feature.orb_points) <= 500
    assert len(feature.orb_descriptors[0]) == 64
    assert sum(feature.hsv_histogram) == pytest.approx(1.0)


@pytest.mark.parametrize("identity_change", ["foreign-source", "same-microseconds-new-pts"])
def test_frame_mismatch_fails_closed(identity_change: str) -> None:
    key, sample = _frame()
    update = (
        {"source_sha256": "f" * 64}
        if identity_change == "foreign-source"
        else {"pts": 2, "time_base_den": 50}
    )
    identity = FrameIdentity.model_validate({**key.frame.model_dump(), **update})
    wrong = FrameSample(sample.metadata.model_copy(update={"identity": identity}), sample.pixels)
    with pytest.raises(ValueError, match="frame identity"):
        extract_visual(key, wrong, CONFIG)


def test_low_texture_orb_is_missing_but_color_is_present() -> None:
    feature = extract_visual(*_frame(textured=False), CONFIG)
    assert feature.state == "PARTIAL"
    assert not feature.orb_points and not feature.orb_descriptors
    assert sum(feature.hsv_histogram) == pytest.approx(1)
    assert compare_visual(feature, feature, CONFIG).kind == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize("descriptors", [("deaf",), (tuple(range(32)),)])
def test_descriptor_wrong_type_or_dimension_is_rejected(descriptors: tuple[object, ...]) -> None:
    feature = _visual()
    with pytest.raises(ValidationError):
        VisualFeature.model_validate(
            {
                **feature.model_dump(),
                "orb_points": ((0.5, 0.5),),
                "orb_descriptors": descriptors,
            }
        )


def test_visual_geometry_rejects_scene_similarity_and_reports_perfect_pixels() -> None:
    first = _visual()
    assert compare_visual(first, first, CONFIG).kind == "NEAR_DUPLICATE"
    different_source = first.model_copy(
        update={"frame": first.frame.model_copy(update={"source_sha256": "f" * 64})}
    )
    assert compare_visual(first, different_source, CONFIG).kind == "POSSIBLE_SHARED_CONTENT"
    # Exact descriptors paired to independently permuted two-dimensional positions.
    rng = np.random.default_rng(137)
    order = rng.permutation(len(first.orb_points))
    permuted = first.model_copy(
        update={
            "pixel_sha256": "f" * 64,
            "orb_points": tuple(first.orb_points[i] for i in order),
        }
    )
    diagnostic = compare_visual(first, permuted, CONFIG)
    assert diagnostic.kind == "CONFLICTING_EVIDENCE"
    assert diagnostic.time_or_event_claim == "NOT_EVALUATED"
    assert diagnostic.geometry_inliers < diagnostic.reciprocal_matches
    no_local = first.model_copy(
        update={
            "pixel_sha256": "f" * 64,
            "orb_points": (),
            "orb_descriptors": (),
            "state": "PARTIAL",
        }
    )
    assert compare_visual(first, no_local, CONFIG).kind == "SCENE_SIMILAR"


def test_uncertainty_propagates_through_quality_aware_rejection() -> None:
    key, sample = _frame()
    assert key.formal_quality is not None
    quality = key.formal_quality.model_copy(
        update={
            "selection_status": "RETAINED_WITH_RISK",
            "risk_flags": ("SUSPECTED_MOTION",),
        }
    )
    updated = key.model_copy(update={"formal_quality": quality})
    feature = extract_visual(updated, sample, CONFIG)
    match = compare_visual(feature, feature, CONFIG)
    assert feature.state == "PARTIAL"
    assert match.kind == "INSUFFICIENT_EVIDENCE" and "SUSPECTED_MOTION" in match.uncertainty


def test_embeddings_require_matching_model_digest_and_dimensions() -> None:
    feature = _visual()
    model = ModelIdentity(
        name="unit",
        version="1",
        weight_sha256=SOURCE,
        preprocessing_version="v1",
        license_id="MIT",
    )
    first = SemanticFeature(
        variant="IMAGE_EMBEDDING",
        state="AVAILABLE",
        asset_id=feature.frame.asset_id,
        source_sha256=SOURCE,
        frame=feature.frame,
        model=model,
        dimension=2,
        normalization="L2",
        embedding=(1.0, 0.0),
    )
    second = first.model_copy(
        update={"model": model.model_copy(update={"weight_sha256": "f" * 64})}
    )
    assert embedding_similarity(first, first) == 1
    with pytest.raises(ValueError, match="Incompatible"):
        embedding_similarity(first, second)
    with pytest.raises(ValidationError):
        SemanticFeature.model_validate({**first.model_dump(), "dimension": 3})


def test_subject_labels_require_explicit_authorization() -> None:
    frame = _visual().frame
    labels = (SemanticLabel(class_id="subject-1", name="演出者", language="zh-CN"),)
    denied = user_subject_feature(frame, labels, authorization_ref=None)
    granted = user_subject_feature(frame, labels, authorization_ref="project-subject-scope/v1")
    assert denied.state == "BLOCKED" and not denied.labels
    assert granted.state == "AVAILABLE" and granted.labels == labels


def test_missing_model_bad_digest_and_license_reject_before_inference(tmp_path: Path) -> None:
    key, sample = _frame()
    allowed = LocalVision(tmp_path, approved_licenses=frozenset({"Apache-2.0"}))
    denied = LocalVision(tmp_path, approved_licenses=frozenset())
    for adapter, reason in (
        (allowed, "MODEL_FILE_MISSING_OR_REDIRECTED"),
        (denied, "MODEL_LICENSE_DENIED"),
    ):
        rows, metrics = adapter.interpret((sample,), quality=(key.formal_quality,))
        assert {row.reason for row in rows} == {reason}
        assert metrics is None
    (tmp_path / "mobilenetv2-12.onnx").write_bytes(b"invalid")
    rows, _ = allowed.interpret((sample,), quality=(key.formal_quality,))
    assert {row.reason for row in rows} == {"MODEL_DIGEST_OR_IDENTITY_MISMATCH"}
    with pytest.raises(ModelError, match="MODEL_INPUT_BUDGET"):
        allowed.interpret((sample,) * 5, quality=(key.formal_quality,) * 5)


def _pcm() -> tuple[AudioStreamMetadata, tuple[PcmChunk, ...]]:
    stream = AudioStreamMetadata(
        asset_id="asr-pcm",
        source_sha256=SOURCE,
        audio_stream_index=0,
        source_codec="pcm_s16le",
        source_sample_rate_hz=16000,
        source_channels=1,
        video_first_pts=16000,
        video_time_base=RationalTimeBase(num=1, den=16000),
        video_first_time_us=1_000_000,
        downmix_method="identity-mono/v1",
        authorization_reference="local audio feature",
    )
    samples = np.random.default_rng(3501).integers(-1000, 1000, 1600, dtype=np.int16)
    return stream, (PcmChunk(samples, 0, 1, 16000, 0), PcmChunk(samples, 32000, 1, 16000, 1600))


def test_asr_purpose_denied_without_iterating_pcm(tmp_path: Path) -> None:
    stream, chunks = _pcm()
    analysis = CoAudio().run(chunks, stream, AudioFeatureConfig()).result

    def forbidden():
        pytest.fail("Unauthorized ASR tried to consume PCM")
        yield from chunks

    transcriber = LocalWhisper(tmp_path, {}, approved_licenses=frozenset({"MIT"}))
    row, metrics = transcriber.transcribe(
        analysis,
        forbidden(),
        SpeechGrant(stream.asset_id, SOURCE, "video license", "AUDIO_FEATURE", True),
    )
    assert row.state == "BLOCKED" and row.reason == "ASR_PURPOSE_NOT_AUTHORIZED"
    assert not metrics


@pytest.mark.parametrize("no_audio", [True, False])
def test_no_audio_and_silence_do_not_call_model(tmp_path: Path, no_audio: bool) -> None:
    stream, chunks = _pcm()
    config = AudioFeatureConfig()
    if no_audio:
        analysis = CoAudio.no_audio(asset_id=stream.asset_id, source_sha256=SOURCE, config=config)
    else:
        silent = PcmChunk(np.zeros(1600, dtype=np.int16), 0, 1, 16000, 0)
        analysis = CoAudio().run((silent,), stream, config).result
    row, metrics = LocalWhisper(tmp_path, {}, approved_licenses=frozenset()).transcribe(
        analysis,
        chunks,
        SpeechGrant(stream.asset_id, SOURCE, "local ASR", "LOCAL_ASR", True),
    )
    assert row.reason == ("NO_AUDIO" if no_audio else "SILENCE")
    assert not row.segments and not metrics


def test_pcm_gap_negative_time_and_invalid_model_timestamp() -> None:
    stream, chunks = _pcm()
    analysis = CoAudio().run(chunks, stream, AudioFeatureConfig()).result
    grant = SpeechGrant(stream.asset_id, SOURCE, "local ASR", "LOCAL_ASR", True)
    earlier, later = tuple(speech_windows(analysis, chunks, grant))
    assert earlier.exact_start == Fraction(-1) and later.exact_start == Fraction(1)
    rows, bad = map_segments(
        earlier,
        (SpeechHypothesis(0, 80_000, "合法片段"), SpeechHypothesis(0, 120_000, "越界")),
    )
    assert bad == 1 and len(rows) == 1
    assert (rows[0].start_us, rows[0].end_us) == (-1_000_000, -920_000)
    assert rows[0].timestamp_granularity == "SEGMENT" and later.clock_run_id != earlier.clock_run_id
    wrong = PcmChunk(chunks[1].samples, 32001, 1, 16000, 1600)
    with pytest.raises(ValueError, match="PCM_REPLAY_CLOCK_MISMATCH"):
        tuple(speech_windows(analysis, (chunks[0], wrong), grant))


def test_native_worker_timeout_and_cancellation(tmp_path: Path) -> None:
    command = [sys.executable, "-c", "import time; time.sleep(15)"]
    started = time.monotonic()
    with pytest.raises(ModelError, match="MODEL_TIMEOUT"):
        _infer(command, b"", 0.1, None, cwd=tmp_path)
    assert time.monotonic() - started < 5
    calls = 0

    def cancel() -> None:
        nonlocal calls
        calls += 1
        if calls >= 3:
            raise InterruptedError("stop local worker")

    with pytest.raises(InterruptedError, match="stop local worker"):
        _infer(command, b"", 5, cancel, cwd=tmp_path)


def test_model_command_uses_only_local_process_and_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = __import__("coframe_evaluation.cosense.models", fromlist=["_infer"])
    destination = tmp_path / "local"
    destination.mkdir()
    seen = []

    class Popen:
        returncode = 0

        def __init__(self, args, **kwargs):
            seen.append(args)
            assert kwargs["stdin"] is models.subprocess.PIPE
            assert kwargs["stdout"] is models.subprocess.PIPE

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def communicate(self, data, **_):
            assert data == b"local"
            return b"result", None

        def poll(self):
            return 0

    monkeypatch.setattr(models.subprocess, "Popen", Popen)
    argv = [sys.executable, "-m", "coframe_evaluation.cosense.vision_worker", str(destination)]
    assert _infer(argv, b"local", 1, None)[0] == b"result"
    assert seen == [argv] and not any("://" in arg for arg in argv)


def test_controlled_rotation_preserves_geometry_evidence() -> None:
    key, sample = _frame()
    bgr = np.frombuffer(sample.pixels, np.uint8).reshape(240, 360, 3)
    rotated = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    image = sample.metadata.image.model_copy(update={"width": 240, "height": 360})
    variant = FrameSample(sample.metadata.model_copy(update={"image": image}), rotated.tobytes())
    before, after = (extract_visual(key, value, CONFIG) for value in (sample, variant))
    result = compare_visual(before, after, CONFIG)
    assert result.kind in {"NEAR_DUPLICATE", "POSSIBLE_SHARED_CONTENT"}
