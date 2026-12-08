"""Upsert Phase 05 repair and Phase 06 entries into the canonical register."""

from __future__ import annotations

# ruff: noqa: E501
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"


def issue(
    *,
    issue_id: str,
    title: str,
    severity: str,
    category: str,
    description: str,
    impact: str,
    reproduction: str,
    root_cause: str,
    resolution: str,
    criteria: str,
    status: str,
    evidence: list[str] | None = None,
    planned_phase: str = "Phase 06",
    blocks: bool = False,
    owner_status: str = "WITHIN_PHASE_06_SCOPE",
) -> dict[str, object]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": category,
        "discovered_stage": "Phase 05 owner review / Phase 06",
        "description": description,
        "impact": impact,
        "original_evidence_paths": evidence or [],
        "reproduction": reproduction,
        "root_cause": root_cause,
        "proposed_resolution": resolution,
        "final_acceptance_criteria": criteria,
        "closure_evidence": evidence if status == "CLOSED" else None,
        "current_status": status,
        "blocks_phase_03_2_development": blocks,
        "owner_authorization_status": owner_status,
        "owner_deferral_requested": status in {
            "DEFERRED_NOT_CLOSED",
            "OPEN_PLANNED",
        },
        "planned_phase": planned_phase,
        "affected_area": category,
    }


def main() -> int:
    document = json.loads(REGISTER.read_text(encoding="utf-8"))
    rows = document["issues"]
    new_rows = [
        issue(
            issue_id="EVENTGRAPH-DUPLICATE-TIME-01",
            title="Same-source disjoint intervals were classified as duplicates",
            severity="P1",
            category="EVENTGRAPH_DUPLICATE_SEMANTICS",
            description="Two similar shots from one file at 0-5s and 20-25s were joined via file identity.",
            impact="Unrelated time segments could be removed as duplicates and lose independent content.",
            reproduction="Build a one-source graph with two disjoint similar intervals.",
            root_cause="Duplicate logic treated source identity as sufficient and read mapped overlap.",
            resolution="Require local source overlap or explicit derivative evidence; never extrapolate file identity across disjoint time.",
            criteria="Disjoint same-source intervals have no duplicate group and do not add or lose source identity.",
            status="CLOSED",
            evidence=[
                "algorithms/src/eventgraph/core.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-DUPLICATE-CHAIN-01",
            title="Duplicate groups could chain through unsupported pairs",
            severity="P1",
            category="EVENTGRAPH_DUPLICATE_SEMANTICS",
            description="Single-link DSU growth could present A/B/C as one duplicate group when A and C had no relation.",
            impact="Transitive duplication could over-penalize genuinely distinct views.",
            reproduction="Use A~B and B~C with A!~C.",
            root_cause="Disjoint-set union accepted transitive connectivity without complete-link checking.",
            resolution="Require complete cross-pair support before union; retain pair-level evidence for unsupported chain pairs.",
            criteria="No duplicate group of three lacks all required pair relations; independent source count is truthful.",
            status="CLOSED",
            evidence=[
                "algorithms/src/eventgraph/core.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-INCREMENTAL-01",
            title="Incremental update retained stale events after constraints or removals changed",
            severity="P1",
            category="EVENTGRAPH_INCREMENTAL_CORRECTNESS",
            description="Empty changed_shot_ids and local region copying preserved an event that a full rebuild split or removed.",
            impact="Persisted graph could contradict current constraints, shot content or alignment.",
            reproduction="Add DIFFERENT_EVENT to A+B with no dirty shots, or remove B.",
            root_cause="Correctness depended on incomplete impact propagation and copied stale projections.",
            resolution="Use full rebuild safe fallback until local reuse has formal equivalence proof; clear copied results.",
            criteria="Incremental entry output equals a direct rebuild for events, nodes, edges and assessments; strategy is explicit.",
            status="CLOSED",
            evidence=[
                "algorithms/src/eventgraph/core.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-ALIGNMENT-SUPPORT-01",
            title="EventGraph mapped intervals outside CoAlign source support",
            severity="P1",
            category="EVENTGRAPH_TIME_MAPPING",
            description="EventGraph mapped arbitrary source times without enforcing valid_source_start_us/end_us.",
            impact="Coefficient extrapolation could be labeled EXACT_SYNC.",
            reproduction="Map a shot partially or fully outside a TimeTransform valid source range.",
            root_cause="Map caller checked only transform presence and nonempty output.",
            resolution="Require EXACT_SYNC and full support containment; preserve partial/outside/offset status without extrapolation.",
            criteria="Only fully supported exact source intervals map; all other states remain nonexact with support metadata.",
            status="CLOSED",
            evidence=[
                "backend/src/coframe_backend/eventgraph/pipeline.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-LOCAL-EVIDENCE-01",
            title="Whole-asset audio and shot evidence were inherited by every segment",
            severity="P1",
            category="EVENTGRAPH_LOCAL_EVIDENCE",
            description="Audio tokens were repeated across shots and long-shot splits inherited unrelated keyframes and semantics.",
            impact="Local event support could be fabricated from distant media evidence.",
            reproduction="Split a long shot with different audio/semantic windows.",
            root_cause="Candidate extraction used shot-level aggregate token lists without evidence timestamps.",
            resolution="Add EventEvidenceWindow and anchor/speech/keyframe/quality interval association.",
            criteria="Segment evidence comes only from overlapping windows; missing local evidence remains UNKNOWN.",
            status="CLOSED",
            evidence=[
                "algorithms/src/eventgraph/contracts.py",
                "algorithms/src/eventgraph/core.py",
                "backend/src/coframe_backend/eventgraph/pipeline.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-CANDIDATE-V2-01",
            title="EventGraph did not return StoryOpt-ready candidates",
            severity="P1",
            category="EVENTGRAPH_CONTRACT",
            description="Result exposed event IDs but not complete source-time, evidence, support and authorization candidate data.",
            impact="StoryOpt would need private projection or invented recovery.",
            reproduction="Inspect EventGraphResult v1 after build.",
            root_cause="Candidate contract stopped at internal scoring fields.",
            resolution="Keep v1 and add EventGraphResult/v2 with EventCandidateV2.",
            criteria="All candidates expose source interval, event, support, evidence, duplicate, feature and authorization identity.",
            status="CLOSED",
            evidence=[
                "algorithms/src/eventgraph/contracts.py",
                "algorithms/src/eventgraph/core.py",
                "tests/test_eventgraph.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-METRICS-01",
            title="Failed or empty EventGraph predictions received perfect metrics",
            severity="P1",
            category="EVENTGRAPH_EVALUATION",
            description="Pair budget failure, zero events and missing truth intersection produced precision/recall/F1/ARI/NMI of one.",
            impact="Algorithm failure could be reported as perfect quality.",
            reproduction="Run pair budget exceeded with controlled truth.",
            root_cause="Metrics intersected truth and predictions before denominators and treated zero denominators as one.",
            resolution="Report explicit failure/no-truth/no-prediction status, candidate coverage, missing predictions and order errors.",
            criteria="No valid prediction cannot score full F1; ARI may be negative; missing predictions count as errors.",
            status="CLOSED",
            evidence=[
                "evaluation/src/coframe_evaluation/eventgraph/metrics.py",
                "tests/test_eventgraph_metrics.py",
            ],
        ),
        issue(
            issue_id="EVENTGRAPH-PUBLISH-FENCE-02",
            title="EventGraph publication did not re-read CoAlign and prior dependencies",
            severity="P1",
            category="EVENTGRAPH_PUBLICATION",
            description="Feature bundles were rehashed, but current alignment state/result and prior graph authorization were not re-locked.",
            impact="A concurrent withdrawal or dependency change could commit stale graph output.",
            reproduction="Invalidate alignment or prior graph between CPU compute and publication.",
            root_cause="Publication validation covered bundles but not every declared dependency identity.",
            resolution="Re-read and compare alignment digest/status and prior graph readability inside the fenced transaction.",
            criteria="Any aligned, feature, prior or authorization change prevents commit.",
            status="CLOSED",
            evidence=[
                "backend/src/coframe_backend/eventgraph/pipeline.py",
                "backend/tests/test_phase050_mysql.py",
                "backend/tests/test_phase060_mysql.py",
            ],
        ),
        issue(
            issue_id="STORYOPT-NATURAL-QUALITY-01",
            title="No natural human evaluation of StoryOpt narrative quality",
            severity="P2",
            category="STORYOPT_EVALUATION_GAP",
            description="Controlled fixtures and one real engineering timeline do not establish natural narrative quality.",
            impact="No accuracy or preference claim beyond engineering legality.",
            reproduction="No authorized user study or independent narrative labels are available.",
            root_cause="Natural product evaluation belongs to Phase 13 and was not authorized.",
            resolution="Run frozen user and narrative evaluations in Phase 13.",
            criteria="Independent users, frozen prompts, blinded outputs, preference and correction evidence.",
            status="NOT_RUN",
            planned_phase="Phase 13",
            blocks=False,
            owner_status="AWAITING_PHASE_13_AUTHORIZATION",
        ),
        issue(
            issue_id="STORYOPT-USER-STUDY-01",
            title="No real user-satisfaction experiment",
            severity="P2",
            category="STORYOPT_EVALUATION_GAP",
            description="Soft objective score is not a user-satisfaction probability.",
            impact="User acceptance and subjective editing quality remain unknown.",
            reproduction="Not run.",
            root_cause="Phase 06 scope excludes formal user study.",
            resolution="Execute Phase 13 protocol with independent participants.",
            criteria="Preregistered protocol, consent, survey, retention and reproducible analysis.",
            status="NOT_RUN",
            planned_phase="Phase 13",
            blocks=False,
            owner_status="AWAITING_PHASE_13_AUTHORIZATION",
        ),
        issue(
            issue_id="STORYOPT-EFFECT-RENDER-01",
            title="Music, subtitles, filters and non-zero transitions are plans only",
            severity="P2",
            category="STORYOPT_RENDER_SCOPE",
            description="Phase 02 preview consumes hard cuts and source audio; planned effects are not rendered.",
            impact="The structural timeline is complete but not a Phase 07 final film.",
            reproduction="Inspect preview-render.json and StoryTimeline effect statuses.",
            root_cause="Full rendering is intentionally Phase 07/11 scope.",
            resolution="Implement and validate each effect in existing edit/render contracts.",
            criteria="Rendered output and Media3 semantics match planned transitions/audio/subtitles/filters.",
            status="OPEN_PLANNED",
            planned_phase="Phase 07 / Phase 11",
            blocks=False,
            owner_status="NOT_AUTHORIZED_YET",
        ),
        issue(
            issue_id="STORYOPT-ANDROID-01",
            title="No Android StoryOpt intent and timeline UI in Phase 06",
            severity="P3",
            category="STORYOPT_PRODUCT_SCOPE",
            description="Phase 06 provides API diagnostics, not final Compose editing screens.",
            impact="Mobile reasoning review and correction remain incomplete.",
            reproduction="No Android StoryOpt screen exists.",
            root_cause="Android productization belongs to Phase 09.",
            resolution="Implement Compose intent, reason, timeline and correction UI in Phase 09.",
            criteria="Android can submit, inspect and preview a validated StoryOpt timeline.",
            status="OPEN_PLANNED",
            planned_phase="Phase 09",
            blocks=False,
            owner_status="DEFERRED_TO_PHASE_09",
        ),
        issue(
            issue_id="STORYOPT-MUSIC-LIBRARY-01",
            title="No bundled licensed music library in Phase 06",
            severity="P2",
            category="STORYOPT_DATA_GAP",
            description="The music manifest contract and authorization checks exist, but no commercial or production library is bundled.",
            impact="Music may be unavailable and the product must explicitly fall back to no music.",
            reproduction="Request required music without a configured authorized manifest.",
            root_cause="Phase 06 requires local authorized music only and excludes library integration.",
            resolution="Integrate reviewed local/licensed music sources in Phase 07.",
            criteria="Music license, beat/mood metadata and render use are traceable and revocation-aware.",
            status="OPEN_PLANNED",
            planned_phase="Phase 07",
            blocks=False,
            owner_status="NOT_AUTHORIZED_YET",
        ),
        issue(
            issue_id="STORYOPT-OPTIMALITY-01",
            title="StoryOpt does not prove a global optimum",
            severity="P3",
            category="STORYOPT_ALGORITHM_LIMIT",
            description="Event Beam Search plus greedy fill is a bounded heuristic approximation.",
            impact="A different valid selection may score higher.",
            reproduction="Compare beam width 4 and 512 or exact enumeration on small fixtures.",
            root_cause="CPU bounded search and no CP-SAT dependency in Phase 06.",
            resolution="Benchmark exact or CP-SAT alternatives in Phase 12 and retain surrogate status.",
            criteria="Quality/runtime envelope is frozen and optimality claims match solver proof.",
            status="OPEN",
            planned_phase="Phase 12",
            blocks=False,
            owner_status="DEFERRED_OPTIMIZATION",
        ),
    ]
    by_id = {row["id"]: index for index, row in enumerate(rows)}
    for row in new_rows:
        if row["id"] in by_id:
            rows[by_id[row["id"]]] = row
        else:
            by_id[row["id"]] = len(rows)
            rows.append(row)
    document["issue_count"] = len(rows)
    counts = Counter(row["current_status"] for row in rows)
    document["status_summary"] = dict(sorted(counts.items()))
    severity = Counter(row["severity"] for row in rows)
    severity.setdefault("P0", 0)
    document["severity_summary"] = dict(sorted(severity.items()))
    document["last_updated_by_stage"] = (
        "Phase 05 EventGraph entry repair R1 and Phase 06 StoryOpt"
    )
    document["phase"] = "Phase 06 StoryOpt owner review"
    document["no_p0_statement"] = (
        "Phase 05 repair and Phase 06 found no newly reproduced P0 data loss, "
        "unauthorized access or command-execution defect in the tested local scope."
    )
    owner_ids = set(document.get("owner_approval_required_issue_ids", []))
    owner_ids.update(
        {
            "STORYOPT-NATURAL-QUALITY-01",
            "STORYOPT-USER-STUDY-01",
            "STORYOPT-EFFECT-RENDER-01",
            "STORYOPT-ANDROID-01",
            "STORYOPT-MUSIC-LIBRARY-01",
            "STORYOPT-OPTIMALITY-01",
        }
    )
    document["owner_approval_required_issue_ids"] = sorted(owner_ids)
    record = document.setdefault("owner_authorization_record", {})
    record.update(
        {
            "phase_05_status": "PASS_WITH_APPROVED_SCOPE",
            "phase_05_patch_version": "coframe.eventgraph/v0.1.1",
            "phase_06_authorization": "APPROVED",
            "phase_06_status": "OWNER_REVIEW_REQUIRED",
            "phase_07_authorization": "NOT_GRANTED",
        }
    )
    document["updated_at"] = "2026-12-07"
    REGISTER.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "issue_count": document["issue_count"],
                "status_summary": document["status_summary"],
                "severity_summary": document["severity_summary"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
