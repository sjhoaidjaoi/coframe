"""Build paired B1/B2/B3 synthetic fixtures and frozen B3 failure evidence."""

import argparse
from pathlib import Path

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_baselines.b1_runner import read_frozen_config as read_b1
from coframe_evaluation.shot_baselines.b2_runner import read_frozen_config as read_b2
from coframe_evaluation.shot_baselines.preprocess import image_setup
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from shot_baselines.b1_grayscale_diff import B1Detector
from shot_baselines.b2_hsv_histogram import B2Detector
from shot_baselines.b3_pyscenedetect import B3Detector
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample

RED = (0, 0, 255)
BLUE = (255, 0, 0)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
BASE = TimeBase(1, 25)


def _frame(case, index, values, *, pts=None, first=0, size=(4, 4)):
    width, height = size
    image = image_setup(
        {"width": width, "height": height, "pix_fmt": "yuv420p"}, 256, synthetic=True
    ).image
    pts = index if pts is None else pts
    identity = FrameIdentity(
        asset_id=case,
        source_sha256="b" * 64,
        source_stream_index=0,
        frame_index=index,
        pts=pts,
        first_pts=first,
        source_time_us=ticks_to_us(pts, BASE),
        relative_time_us=ticks_to_us(pts - first, BASE),
        time_base_num=BASE.numerator,
        time_base_den=BASE.denominator,
    )
    raw = bytes(
        component
        for value in values
        for component in (value if isinstance(value, tuple) else (value,) * 3)
    )
    return FrameSample(FrameMetadata(identity=identity, image=image), raw)


def _fixture(case, values, *, size=(4, 4), expected=()):
    return {
        "case": case,
        "known_hard_cut_display_indices": list(expected),
        "frames": [_frame(case, index, values[index], size=size) for index in range(len(values))],
    }


def fixtures():
    def four(color):
        return [color] * 16

    return [
        _fixture("ordinary_hard_cut", [four(RED)] * 20 + [four(BLUE)] * 20, expected=(20,)),
        _fixture("continuous_static", [four(RED)] * 40),
        _fixture(
            "continuous_motion",
            [[(80 + index % 4,) * 3] * 16 for index in range(40)],
        ),
        _fixture("flash_negative", [four(RED)] * 20 + [four(WHITE)] + [four(RED)] * 19),
        _fixture(
            "gradual_change",
            [[(0, 0, value)] * 16 for value in range(255, 0, -8)],
        ),
        _fixture("occlusion_negative", [four(RED)] * 20 + [four(BLACK)] + [four(RED)] * 19),
        _fixture(
            "low_light_hard_cut",
            [four((0, 0, 20))] * 20 + [four((20, 0, 0))] * 20,
            expected=(20,),
        ),
        _fixture(
            "high_light_hard_cut",
            [four((200, 200, 200))] * 20 + [four((0, 255, 255))] * 20,
            expected=(20,),
        ),
        _fixture(
            "low_resolution_hard_cut",
            [[RED] * 4] * 20 + [[BLUE] * 4] * 20,
            size=(2, 2),
            expected=(20,),
        ),
        _fixture(
            "high_resolution_hard_cut",
            [[RED] * (40 * 24)] * 20 + [[BLUE] * (40 * 24)] * 20,
            size=(40, 24),
            expected=(20,),
        ),
    ]


def run_detections(case):
    params = case.pop("frames")
    outputs = {}
    for name, detector, config in (
        ("b1", B1Detector(), read_b1(Path.cwd())[0]),
        ("b2", B2Detector(), read_b2(Path.cwd())[1]),
        ("b3", B3Detector(), None),
    ):
        if name == "b3":
            from coframe_evaluation.shot_baselines.b3_runner import read_frozen_config

            config = read_frozen_config(Path.cwd())[1]
        outputs[name] = [
            {
                "frame_index": event.start.frame_index,
                "pts": event.start.pts,
                "score": event.score,
                "algorithm_version": event.algorithm_version,
            }
            for event in detector.detect(params, config.as_parameters())
        ]
    case["detections"] = outputs
    return case


def failure_evidence(root):
    train = read_json(root / ".tools/phase-03-1-1-4-acceptance/train-experiment.json")
    validation = read_json(root / ".tools/phase-03-1-1-4-acceptance/validation-experiment.json")
    cases = []
    for split, result in (("train", train), ("validation", validation)):
        for asset in result["assets"]:
            examples = []
            for event in asset["false_positives_at_100_ms"]:
                examples.append(
                    {
                        "kind": "FALSE_POSITIVE",
                        "prediction": event["prediction"],
                        "overlapping_reference_windows": event["overlapping_reference_windows"],
                    }
                )
            for event in asset["false_negatives_at_100_ms"]:
                examples.append(
                    {
                        "kind": "FALSE_NEGATIVE",
                        "reference_id": event["reference_id"],
                        "reference_frame": event["frame"],
                    }
                )
            if examples:
                cases.append(
                    {
                        "split": split,
                        "asset_id": asset["asset_id"],
                        "reference_types": asset["reference_types"],
                        "detections": asset["detections"],
                        "examples": examples,
                    }
                )
    return {
        "diagnostic_only": True,
        "algorithm": "b3-pyscenedetect-content/v1",
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    root = Path.cwd()
    cases = [run_detections(dict(case)) for case in fixtures()]
    write_json(
        output / "paired-independent-fixtures.json",
        {
            "detector": "B3 ContentDetector scenedetect==0.7.3",
            "cases": cases,
        },
    )
    write_json(output / "failure-evidence.json", failure_evidence(root))
    print("Wrote paired independent fixtures and frozen B3 failure evidence")


if __name__ == "__main__":
    main()
