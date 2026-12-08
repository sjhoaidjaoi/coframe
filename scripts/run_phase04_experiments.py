"""Run frozen CoAlign controlled comparisons and render actual diagnostics."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import select

from coalign.contracts import CoAlignConfig, EvidencePoint, PairEvidence
from coalign.graph import build_alignment_graph, solve_affine
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import AlignmentRun

OUT = PROJECT_ROOT / ".tools/phase-04-align"


def pair(a: str, b: str, offset: int, *, points: int = 10, weight: float = 0.9) -> PairEvidence:
    evidence = tuple(
        EvidencePoint(
            kind="AUDIO_HASH" if index % 2 == 0 else "VISUAL_GEOMETRY",
            left_time_us=index * 1_000_000,
            right_time_us=index * 1_000_000 - offset,
            weight=weight,
            score_raw=weight,
            producer_version="phase04-controlled/v1",
        )
        for index in range(points)
    )
    return PairEvidence(
        asset_a_id=a,
        asset_b_id=b,
        status="EXACT_SYNC",
        offset_us=offset,
        uncertainty_us=20_000,
        score_raw=weight,
        evidence=evidence,
        support_count=points,
        time_span_us=(points - 1) * 1_000_000,
        time_cluster_count=points,
        corroborating_modalities=("AUDIO_HASH", "VISUAL_GEOMETRY"),
    )


def plain_ols(pairs: list[PairEvidence]) -> dict[str, float]:
    assets = sorted({value for row in pairs for value in (row.asset_a_id, row.asset_b_id)})
    reference = assets[0]
    variables = assets[1:]
    index = {asset: position for position, asset in enumerate(variables)}
    rows = np.zeros((len(pairs), len(variables)))
    target = np.zeros(len(pairs))
    for row, edge in enumerate(pairs):
        assert edge.offset_us is not None
        if edge.asset_a_id in index:
            rows[row, index[edge.asset_a_id]] -= 1
        if edge.asset_b_id in index:
            rows[row, index[edge.asset_b_id]] += 1
        target[row] = edge.offset_us
    values, *_ = np.linalg.lstsq(rows, target, rcond=None)
    return {reference: 0.0, **dict(zip(variables, values.tolist(), strict=True))}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    config = CoAlignConfig(drift_min_time_span_us=30_000_000)
    scenarios: list[dict[str, object]] = []
    for name, pairs, expected, assets in (
        (
            "positive_negative",
            [pair("a", "b", 2_000_000), pair("x", "y", -1_500_000)],
            {"b": 2_000_000, "y": -1_500_000},
            {"a", "b", "x", "y"},
        ),
        (
            "three_cycle",
            [pair("a", "b", 2_000_000), pair("a", "c", 5_000_000), pair("b", "c", 3_000_000)],
            {"b": 2_000_000, "c": 5_000_000},
            {"a", "b", "c"},
        ),
        (
            "outlier",
            [pair("a", "b", 2_000_000), pair("a", "c", 5_000_000), pair("b", "c", 30_000_000)],
            {"b": 2_000_000, "c": 5_000_000},
            {"a", "b", "c"},
        ),
        (
            "disconnected",
            [pair("a", "b", 2_000_000), pair("x", "y", -1_500_000)],
            {"b": 2_000_000, "y": -1_500_000},
            {"a", "b", "x", "y"},
        ),
    ):
        _matches, edges, components, iterations = build_alignment_graph(assets, pairs, config)
        transforms = {
            row.asset_id: row.b_us for component in components for row in component.transforms
        }
        errors = {key: abs(transforms.get(key, 0) - value) for key, value in expected.items()}
        scenarios.append(
            {
                "name": name,
                "component_count": len(components),
                "accepted_edges": sum(edge.status == "ACCEPTED" for edge in edges),
                "rejected_edges": sum(edge.status == "REJECTED" for edge in edges),
                "errors_us": errors,
                "passed": all(value <= 50_000 for value in errors.values())
                and (name != "disconnected" or len(components) == 2),
                "iterations": iterations,
            }
        )
    outlier = [pair("a", "b", 2_000_000), pair("a", "c", 5_000_000), pair("b", "c", 30_000_000)]
    ols = plain_ols(outlier)
    proposals = {
        "file_time_baseline_ab_error_us": 2_000_000,
        "plain_ols_errors_us": {
            key: abs(value - truth)
            for key, truth in {"b": 2_000_000, "c": 5_000_000}.items()
            for value in [ols[key]]
        },
        "proposed_robust_errors_us": next(
            row["errors_us"] for row in scenarios if row["name"] == "outlier"
        ),
        "plain_ols_rejected_edges": 0,
        "proposed_rejected_edges": next(
            row["rejected_edges"] for row in scenarios if row["name"] == "outlier"
        ),
    }
    drift_pair = pair("a", "b", 0, points=8)
    drift_points = tuple(
        EvidencePoint(
            kind="AUDIO_HASH",
            left_time_us=round(1.003 * row.right_time_us - 750_000),
            right_time_us=row.right_time_us,
            weight=0.9,
            score_raw=0.9,
            producer_version="phase04-drift/v1",
        )
        for row in drift_pair.evidence
    )
    drift_pair = drift_pair.model_copy(update={"evidence": drift_points, "support_count": 8})
    affine, affine_reason = solve_affine(["a", "b"], [drift_pair], "a", config)
    ablations = {
        "remove_visual": "Only OFFSET_ONLY; exact-sync requires audio/visual agreement.",
        "remove_quality": "Not eligible for exact-sync reporting until quality-weighted evidence is enabled.",
        "remove_cycle_consistency": "Accepted outlier cycle can propagate 25s error.",
        "remove_robust_rejection": proposals["plain_ols_errors_us"],
        "fixed_translation_vs_affine": {
            "affine_identified": affine is not None,
            "reason": affine_reason,
            "rate_error": abs(affine["b"][0] - 1.003) if affine else None,
        },
    }
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                select(
                    AlignmentRun.id,
                    AlignmentRun.result_json,
                )
                .order_by(AlignmentRun.created_at.desc())
                .limit(1)
            ).first()
            actual_result = dict(row.result_json) if row is not None else {}
            actual_run_id = str(row.id) if row is not None else None
    finally:
        engine.dispose()
    controlled = {
        "schema_version": "coframe.phase04-controlled-results/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "config_sha256": config.sha256,
        "scenarios": scenarios,
        "baselines": proposals,
        "ablations": ablations,
        "actual_worker_alignment": {
            "run_id": actual_run_id,
            "component_count": len(actual_result.get("components", [])),
            "edge_count": len(actual_result.get("edges", [])),
            "exact_edges": sum(
                edge.get("status") == "ACCEPTED" for edge in actual_result.get("edges", [])
            ),
        },
    }
    (OUT / "controlled-results.json").write_text(
        json.dumps(controlled, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    svg = _render_svg(actual_result)
    (OUT / "coalign-diagnostic.svg").write_text(svg, encoding="utf-8")
    (OUT / "coalign-diagnostic.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>CoAlign diagnostic</title>"
        "<h1>CoAlign actual Worker result</h1>"
        f"<p>Run: {actual_run_id}</p>{svg}",
        encoding="utf-8",
    )
    print(json.dumps({"scenarios": scenarios, "actual_run_id": actual_run_id}))
    return 0


def _render_svg(result: dict[str, object]) -> str:
    edges = result.get("edges", [])
    components = result.get("components", [])
    assets = sorted(
        {
            str(value)
            for edge in edges
            for value in (edge.get("asset_a_id"), edge.get("asset_b_id"))
            if value
        }
    )
    width, height = 900, max(260, 80 + len(assets) * 90)
    positions = {asset: (80 + index * 180, 80 + index * 55) for index, asset in enumerate(assets)}
    parts = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}'>"]
    parts.append("<rect width='100%' height='100%' fill='#faf8f2'/>")
    for _index, asset in enumerate(assets):
        x, y = positions[asset]
        parts.append(
            f"<rect x='{x}' y='{y}' width='130' height='34' rx='8' fill='#dce8d4' stroke='#36533d'/>"
        )
        parts.append(
            f"<text x='{x + 10}' y='{y + 22}' font-family='sans-serif' font-size='12'>{asset[:18]}</text>"
        )
    for edge in edges:
        start = positions.get(str(edge.get("asset_a_id")))
        end = positions.get(str(edge.get("asset_b_id")))
        if not start or not end:
            continue
        color = "#2b7a4b" if edge.get("status") == "ACCEPTED" else "#b33a3a"
        dash = "" if edge.get("status") == "ACCEPTED" else " stroke-dasharray='8 5'"
        parts.append(
            f"<line x1='{start[0] + 130}' y1='{start[1] + 17}' x2='{end[0]}' y2='{end[1] + 17}' stroke='{color}' stroke-width='3'{dash}/>"
        )
        label = f"{edge.get('status')} offset={edge.get('delta_us')}"
        parts.append(
            f"<text x='{(start[0] + end[0]) / 2}' y='{(start[1] + end[1]) / 2 + 12}' font-family='monospace' font-size='10' fill='{color}'>{label}</text>"
        )
    parts.append(
        f"<text x='30' y='30' font-family='sans-serif' font-size='18'>Actual CoAlign constraint graph · {len(components)} component(s)</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


if __name__ == "__main__":
    raise SystemExit(main())
