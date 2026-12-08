"""Summarize B4 parameter ablations and concrete failure cases."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".tools/phase-03-1-1-5-acceptance"


def _best(rows: list[dict[str, Any]]) -> dict[str, Any]:
    winner = min(
        rows,
        key=lambda row: (
            -(row["hard_cut"]["100"]["f1"] or 0),
            row["difficult_negative_at_100_ms"]["all"]["false_positives_per_minute"],
            row["candidate_id"],
        ),
    )
    return {
        "candidate_id": winner["candidate_id"],
        "parameters": winner["parameters"],
        "tp": winner["hard_cut"]["100"]["tp"],
        "fp": winner["hard_cut"]["100"]["fp"],
        "fn": winner["hard_cut"]["100"]["fn"],
        "precision": winner["hard_cut"]["100"]["precision"],
        "recall": winner["hard_cut"]["100"]["recall"],
        "f1": winner["hard_cut"]["100"]["f1"],
        "false_positives_per_minute": winner["difficult_negative_at_100_ms"]["all"][
            "false_positives_per_minute"
        ],
    }


def main() -> int:
    search = read_json(EVIDENCE / "parameter-search.json")
    rows = search["rows"]
    groups: dict[str, dict[str, list[dict[str, Any]]]] = {
        "vote_threshold": defaultdict(list),
        "alignment_tolerance_us": defaultdict(list),
        "representative_strategy": defaultdict(list),
        "doublet_suppression_max_frames": defaultdict(list),
    }
    for row in rows:
        for field, values in groups.items():
            values[str(row["parameters"][field])].append(row)
    ablations = {
        field: {value: _best(items) for value, items in sorted(values.items())}
        for field, values in groups.items()
    }
    write_json(
        EVIDENCE / "ablation-results.json",
        {
            "schema_version": "coframe.b4-ablation-results/v1",
            "split": "train",
            "selection_metric": "100 ms micro F1, then difficult-negative FPPM",
            "ablations": ablations,
        },
    )
    real = read_json(EVIDENCE / "supplemental-validation-results.json")
    synthetic = read_json(EVIDENCE / "synthetic-validation-results.json")
    lines = [
        "# B4 失败案例",
        "",
        "冻结配置未使用验证集或扩充集调参。以下 FP/FN 均取 100 ms 主容差。",
        "",
        "## 真实扩充验证",
        "",
        "| 素材 | TP | FP | FN | F1 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in real["methods"]["b4"]["metrics"]["assets"]:
        metric = row["tolerances"]["100"]
        lines.append(
            f"| {row['asset_id']} | {metric['tp']} | {metric['fp']} | "
            f"{metric['fn']} | {metric['f1']} |"
        )
    lines += [
        "",
        "- 夜市素材的密集硬切、镜头运动和食品特写产生 27 个 FP，并漏检 4 个边界；"
        "`3/3` 投票在训练集提升精度，但对快速连续剪辑召回不足。",
        "- APSAN 校园报道漏检 3 个边界；UMGC 毕业典礼漏检 1 个；两者均出现少量相邻边界误合并或重复候选。",
        "- `golf`、`beach` 和 `traffic` 的 30 个无切窗口中 B4 为 0 FP。它们主要覆盖快速运动与连续运动，"
        "没有覆盖真实闪光、真实遮挡或真实渐变。",
        "",
        "## 合成已知边界验证",
        "",
        "| 素材 | TP | FP | FN | F1 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in synthetic["methods"]["b4"]["metrics"]["assets"]:
        metric = row["tolerances"]["100"]
        lines.append(
            f"| {row['asset_id']} | {metric['tp']} | {metric['fp']} | "
            f"{metric['fn']} | {metric['f1']} |"
        )
    lines += [
        "",
        "- 低对比度硬切 3/3 漏检，说明 B4 作为保守三票融合器无法创造三个基线都缺失的证据。",
        "- 混合硬切和相似场景硬切各漏检 1 个，主要原因是三算法未在冻结 `0 ms` 容差内同时命中。",
        "- 擦除负例产生 1 个 FP；淡入和溶解负例为 0 FP。单帧闪光负例中的候选因未形成 3/3 票而全部被抑制。",
        "",
        "## 不可声称的结论",
        "",
        "真实扩充标签是 AI 辅助暂定真值，不能宣称人工双标通过。未完整标注的素材区段不进入指标；"
        "本报告不把缺少标注的区段当作无切证据。",
        "",
    ]
    (EVIDENCE / "failure-cases.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(ablations, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, ValueError) as exc:
        print(f"B4_ANALYSIS_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
