"""Run the reviewed MobileNet graph in a short-lived CPU-only local process."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from coframe_evaluation.cosense.models import LocalVision


def main() -> None:
    inputs = json.loads(sys.stdin.buffer.read(8_000_001))
    if not 1 <= len(inputs) <= 4:
        raise ValueError("Invalid model batch")
    cv2.setNumThreads(2)
    cv2.ocl.setUseOpenCL(False)
    adapter = LocalVision(Path(sys.argv[1]), approved_licenses=frozenset({"Apache-2.0"}))
    weights = adapter._weights()
    graph = cv2.dnn.readNetFromONNX(str(weights.path))
    weights.reverify()
    graph.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    graph.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    mean = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
    rows = []
    for width, height, encoded in inputs:
        if not 1 <= width <= 640 or not 1 <= height <= 640:
            raise ValueError("Invalid image shape")
        bgr = np.frombuffer(base64.b64decode(encoded, validate=True), dtype=np.uint8).reshape(
            height, width, 3
        )
        # Cap resize work on very narrow frames before applying a center crop.
        crop_side = max(min(width, height), max(width, height) // 3)
        top, left = max(0, (height - crop_side) // 2), max(0, (width - crop_side) // 2)
        crop = bgr[top : height - top, left : width - left]
        h, w = crop.shape[:2]
        scale = 256 / min(h, w)
        if scale * max(h, w) > 1024:
            raise ValueError("Model image aspect ratio exceeds resize budget")
        rgb = cv2.resize(
            crop[:, :, ::-1], (round(w * scale), round(h * scale)), interpolation=cv2.INTER_LINEAR
        )
        y, x = (rgb.shape[0] - 224) // 2, (rgb.shape[1] - 224) // 2
        inputs_chw = (rgb[y : y + 224, x : x + 224].astype(np.float32) / 255 - mean) / std
        graph.setInput(np.ascontiguousarray(inputs_chw.transpose(2, 0, 1)[None]))
        logits = graph.forward().ravel().tolist()
        # This graph exports one tensor. CoSense uses the aligned 1000-class
        # logit space as its image embedding, preserving raw scores for labels.
        rows.append([logits, logits])
    print(json.dumps(rows, allow_nan=False))


if __name__ == "__main__":
    main()
