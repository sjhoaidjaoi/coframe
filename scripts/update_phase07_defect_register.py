"""Append Phase 06 entry repairs and Phase 07 findings to the canonical register."""

from __future__ import annotations

# ruff: noqa: E501
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"


def issue(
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
    evidence: list[str],
    *,
    planned_phase: str = "Phase 07",
    owner_status: str = "WITHIN_PHASE_07_SCOPE",
) -> dict[str, object]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": category,
        "discovered_stage": "Phase 06 owner review / Phase 07",
        "description": description,
        "impact": impact,
        "original_evidence_paths": evidence,
        "reproduction": reproduction,
        "root_cause": root_cause,
        "proposed_resolution": resolution,
        "final_acceptance_criteria": criteria,
        "closure_evidence": evidence if status == "CLOSED" else None,
        "current_status": status,
        "blocks_phase_03_2_development": False,
        "owner_authorization_status": owner_status,
        "owner_deferral_requested": status in {"DEFERRED_NOT_CLOSED", "NOT_RUN", "OPEN_PLANNED", "OPEN"},
        "planned_phase": planned_phase,
        "affected_area": category,
    }


NEW_ISSUES = [
    issue(
        "STORYOPT-HARD-CONSTRAINT-01",
        "StoryOpt hard constraints were reported satisfied without direct evaluation",
        "P1",
        "STORYOPT_CONSTRAINT_CORRECTNESS",
        "The former result path inferred satisfaction from issue substrings and omitted several constraint kinds.",
        "Impossible event, term, audio, duration, aspect and budget requests could produce FEASIBLE output.",
        "Submit missing MUST_INCLUDE_EVENT/TERM, REQUIRE_AUDIO, MAX_DURATION, MIN_DURATION and budget counterexamples.",
        "Constraint reporting was not a single semantic verifier over actual selected clips.",
        "Added constraint_report/evaluate_constraint and covered every current ConstraintKind.",
        "Each constraint has SATISFIED/UNSATISFIED/UNKNOWN/UNSUPPORTED with actual timeline evidence; no string matching.",
        "CLOSED",
        ["algorithms/src/storyopt/validation.py", "algorithms/src/storyopt/core.py", "tests/test_storyopt.py"],
    ),
    issue(
        "STORYOPT-TIMELINE-IDENTITY-01",
        "Independent timeline validation accepted forged event and duration mappings",
        "P1",
        "STORYOPT_TIMELINE_INTEGRITY",
        "Candidate, event, source/output duration, output frames, transition and authorization identities were incompletely checked.",
        "Tampered timelines could be published as renderable.",
        "Change a selected event to an unknown ID and alter source/output durations.",
        "Validation focused on selected candidate ranges and did not reconstruct every mapping.",
        "Added independent source/event/asset/shot/stream, mapping, adjacency, overlap, audio, subtitle and graph identity checks.",
        "Forged timelines fail with explicit validation issues.",
        "CLOSED",
        ["algorithms/src/storyopt/validation.py", "tests/test_storyopt.py"],
    ),
    issue(
        "STORYOPT-TRANSITION-EVIDENCE-01",
        "Explicit hard cuts and ordinary switches could become unsupported dissolves",
        "P1",
        "STORYOPT_TRANSITION_SEMANTICS",
        "Same-event exact candidates were treated as a multiview transition without respecting HARD_CUT or local overlap evidence.",
        "The rendered edit could contradict user intent and overstate multicamera synchronization.",
        "Request HARD_CUT with two same-event viewpoints.",
        "Transition branch did not prioritize hard-cut preference or independently verify overlap.",
        "HARD_CUT now wins; nonzero multiview transitions require distinct views, independent evidence, same component and overlap.",
        "Transition kind/evidence is reproduced in the executable plan and validation.",
        "CLOSED",
        ["algorithms/src/storyopt/core.py", "algorithms/src/storyopt/validation.py", "tests/test_storyopt.py"],
    ),
    issue(
        "STORYOPT-CROP-EVIDENCE-01",
        "Cropped StoryOpt candidates inherited evidence outside their source interval",
        "P1",
        "STORYOPT_LOCAL_EVIDENCE",
        "Crop variants copied whole EventGraph candidate keyframes, quality, audio and semantic labels.",
        "Selection reasons could rely on content absent from the rendered crop.",
        "Create a long candidate with disjoint local evidence windows and inspect each crop variant.",
        "Candidate construction ignored EventGraph evidence window boundaries and frame samples.",
        "EventGraph v2 now carries local windows/frame samples; StoryOpt computes crop-local evidence and mapped reference ranges.",
        "Every crop carries only overlapping evidence, keyframes, quality and frame samples; unsupported exact mapping degrades.",
        "CLOSED",
        ["algorithms/src/eventgraph/contracts.py", "algorithms/src/eventgraph/core.py", "algorithms/src/storyopt/candidates.py"],
    ),
    issue(
        "STORYOPT-INTENT-NEGATION-01",
        "Rule intent confused no-subtitles, duplicate suppression, range bounds and focus versus must-include",
        "P1",
        "STORYOPT_INTENT_SEMANTICS",
        "Negations and duration phrases were conflated with content exclusions or optional preferences.",
        "Correct user requirements were rejected or silently changed.",
        "Parse no subtitles, no repeated scenery, min/max durations, muted source audio with music, and must/focus terms.",
        "Regex categories were too broad and the intent validator treated mute+music as a conflict.",
        "Added structured no-subtitle/no-duplicate/range semantics, separated must and focus, and allowed mute+music.",
        "Intent output preserves negations, bounds, focus and unsupported clarifications without false LLM claims.",
        "CLOSED",
        ["algorithms/src/storyopt/intent.py", "algorithms/src/storyopt/contracts.py", "tests/test_storyopt.py"],
    ),
    issue(
        "STORYOPT-MUSIC-AUTH-01",
        "Music authorization trusted manifest booleans and used unsafe relative paths",
        "P1",
        "STORYOPT_MUSIC_AUTHORIZATION",
        "Music contract lacked current file hash, actual audio stream, scope, export use and revocation identity.",
        "Unlicensed or replaced music could enter planning and rendering.",
        "Replace a music file, withdraw an entry, use an out-of-scope path, or remove its audio stream.",
        "Music manifest validation did not bind file bytes, stream identity, MediaAsset, authorization version and export use.",
        "Added v2 music authentication with path containment, SHA-256, FFprobe audio, MediaAsset binding and revalidation.",
        "Only currently authorized, immutable, audible music reaches the executable plan; revocation changes identity.",
        "CLOSED",
        ["backend/src/coframe_backend/storyopt/pipeline.py", "algorithms/src/storyopt/contracts.py", ".tools/phase-07/live/storyopt-music-manifest.json"],
    ),
    issue(
        "STORYOPT-SEARCH-STATUS-01",
        "Search exhaustion and duration overshoot were mislabeled as proof or feasible output",
        "P1",
        "STORYOPT_SEARCH_CORRECTNESS",
        "Beam search allowed a state above the hard upper duration and did not distinguish proof from bounded search failure.",
        "A selected timeline could exceed MAX_DURATION; UNKNOWN search results were reported as infeasible or feasible.",
        "Set MAX_DURATION below a selected state and inspect solver_status; disable double-candidate branches.",
        "State expansion retained upper-bound slack and one multi-view option did not add the second candidate.",
        "Strict upper-bound expansion, true pair branches, clip budgets and PROVEN_INFEASIBLE/SEARCH_EXHAUSTED/TIMEOUT statuses.",
        "No selected state exceeds a hard upper bound; non-proof search failures are never called proven infeasible.",
        "CLOSED",
        ["algorithms/src/storyopt/core.py", "tests/test_storyopt.py"],
    ),
    issue(
        "STORYOPT-SUBTITLE-QUANTIZE-01",
        "Sub-frame ASR intervals made an otherwise valid timeline non-renderable",
        "P2",
        "STORYOPT_SUBTITLE_QUANTIZATION",
        "A real short transcript could quantize to an empty frame interval.",
        "The complete render plan was rejected instead of preserving a minimal observable subtitle frame.",
        "Build a plan from real campus ASR including sub-frame segments.",
        "Subtitle start/end conversion required positive duration without a minimum-frame rule.",
        "Short subtitle intervals now expand to one bounded output frame and remain tied to their authorized source text.",
        "Subtitle quantization stays inside its clip and remains observable in the MP4.",
        "CLOSED",
        ["algorithms/src/storyopt/render_plan.py", ".tools/phase-07/review/experiment-b-campus-frames/subtitle.jpg"],
    ),
    issue(
        "STORYOPT-RENDER-TIMEBASE-01",
        "FFmpeg xfade rejected mixed video timebases",
        "P1",
        "STORYOPT_RENDER_EXECUTION",
        "Clip concat/xfade chains exposed 1/1000000 and 1/30 timebases to the same xfade input.",
        "Any mixed hard-cut/dissolve chain failed before writing output.",
        "Render a plan with prior concat followed by xfade.",
        "Timebase normalization was applied to leaf clips but not intermediate chains.",
        "Re-normalize fps/timebase after every concat/xfade chain.",
        "Mixed transitions render successfully and hard output frame counts are exact.",
        "CLOSED",
        ["backend/src/coframe_backend/storyrender/engine.py", ".tools/phase-07/review/evidence.json"],
    ),
    issue(
        "STORYOPT-PUBLISH-REENTRANT-01",
        "Worker authorization heartbeat recursively re-entered source identity checks",
        "P1",
        "WORKER_AUTHORIZATION_REENTRANCY",
        "File hashing and FFprobe checkpoints called authorization again and exhausted database connections or waited on locks.",
        "Automatic edit and render tasks could deadlock or fail despite valid inputs.",
        "Run long StoryOpt/StoryRender tasks under Worker heartbeat.",
        "Checkpoint authorization had no reentrancy guard and long transactions mixed file probes with locked dependencies.",
        "Added guarded authorization, deferral journal cleanup, idempotent atomic journal writes, and separated unlocked read verification from publication locks.",
        "Worker tasks complete without recursive authorization or lock-wait timeouts.",
        "CLOSED",
        [
            "backend/src/coframe_backend/media/task_service.py",
            "backend/src/coframe_backend/media/task_artifacts.py",
            "backend/src/coframe_backend/storyopt/pipeline.py",
            "backend/src/coframe_backend/storyrender/service.py",
            "backend/tests/test_phase070_mysql.py",
        ],
    ),
    issue(
        "PHASE07-MUSIC-READ-LOCK-01",
        "Music read verification could deadlock against its own Worker authorization checkpoint",
        "P1",
        "WORKER_READ_LOCK_REENTRANCY",
        "Published music revalidation hashed and probed the file while the outer render transaction retained authorization locks.",
        "A valid automatic render could fail with MySQL lock-wait timeout during source identity verification.",
        "Run a music-backed AUTO_EDIT through STORY_RENDER with periodic Worker heartbeat authorization.",
        "Read verification reused lock-acquiring repository paths while file hashing re-entered source identity.",
        "Propagated lock=False through StoryOpt/EventGraph/Alignment/Analysis read verification; publication keeps lock=True.",
        "Read/liveness checks acquire no row locks while final publication still locks and revalidates dependencies.",
        "CLOSED",
        [
            "backend/src/coframe_backend/storyopt/repository.py",
            "backend/src/coframe_backend/storyrender/service.py",
            "backend/tests/test_phase070_mysql.py",
        ],
    ),
    issue(
        "PHASE07-EMPTY-AUDIO-FILTER-01",
        "A plan with no audio tracks generated an unconnected FFmpeg audio output",
        "P1",
        "STORY_RENDER_AUDIO_GRAPH",
        "The renderer always emitted an [aout] filter branch even when the command intentionally mapped no audio.",
        "Muted-source, no-music plans failed before producing a video.",
        "Render a valid StoryRenderPlan whose audio_tracks tuple is empty.",
        "Audio filters were built independently of whether any audio track would be mapped.",
        "Audio filter construction and concat/xfade branches now run only when the plan has audio tracks.",
        "No-audio plans render a validated silent video; audio plans retain source or silence plus music mixing.",
        "CLOSED",
        [
            "backend/src/coframe_backend/storyrender/engine.py",
            ".tools/phase-07/review/effect-controls/effect-controls.json",
        ],
    ),
    issue(
        "PHASE07-MULTIDEVICE-NATURAL-01",
        "No independent multi-phone natural matching activity was captured for Phase 07",
        "P2",
        "PHASE07_DATA_SCOPE",
        "Experiments use public engineering derivatives and controlled variants; they are not independent phone captures.",
        "Original multi-phone natural film and synchronization quality remain unverified.",
        "No authorized simultaneous multi-phone activity package is available.",
        "Native device capture was deferred under the owner-approved roadmap scope.",
        "Run an authorized simultaneous multi-phone travel/campus experiment and independent human review in a later phase.",
        "At least two genuinely independent devices capture the same activity with current consent and alignment evidence.",
        "NOT_RUN",
        ["docs/acceptance/phase-07-report.md", ".tools/phase-07/review/evidence.json"],
        planned_phase="Phase 12 / Phase 13",
        owner_status="AWAITING_AUTHORIZATION",
    ),
    issue(
        "PHASE07-FORMAL-RENDER-01",
        "Phase 07 renderer is a core prototype rather than a production render service",
        "P2",
        "PHASE07_RENDER_SCOPE",
        "The minimum effects and MP4 path are implemented, but complete product rendering, Media3 parity and advanced effects remain later scope.",
        "Final Android editing and product-grade rendering are not yet available.",
        "Inspect supported_effects and the Phase 08 gate.",
        "Phase 07 intentionally implements only minimum core effects.",
        "Validate full render-api parity, advanced effects, long media and Android playback in later authorized phases.",
        "Formal render acceptance covers Android, API, long media, cancellation/recovery and effect parity.",
        "OPEN_PLANNED",
        ["docs/acceptance/phase-07-report.md", "docs/acceptance/phase-08-next-stage-gate.md"],
        planned_phase="Phase 09 / Phase 11",
        owner_status="DEFERRED_TO_LATER_PHASE",
    ),
]


def main() -> int:
    document = json.loads(REGISTER.read_text(encoding="utf-8"))
    rows = document["issues"]
    by_id = {row["id"]: index for index, row in enumerate(rows)}
    for row in NEW_ISSUES:
        if row["id"] in by_id:
            rows[by_id[row["id"]]] = row
        else:
            by_id[row["id"]] = len(rows)
            rows.append(row)
    for issue_id in (
        "STORYOPT-EFFECT-RENDER-01",
        "STORYOPT-MUSIC-LIBRARY-01",
    ):
        index = by_id[issue_id]
        row = rows[index]
        row["current_status"] = "CLOSED"
        row["closure_evidence"] = [
            "backend/src/coframe_backend/storyrender/engine.py",
            "algorithms/src/storyopt/render_plan.py",
            ".tools/phase-07/review/evidence.json",
        ]
        row["owner_authorization_status"] = "WITHIN_PHASE_07_SCOPE"
        row["owner_deferral_requested"] = False
        row["proposed_resolution"] = (
            "Implemented and validated the approved minimum Phase 07 effects and project-generated music path."
        )
    document["issue_count"] = len(rows)
    document["status_summary"] = dict(
        sorted(Counter(row["current_status"] for row in rows).items())
    )
    severity = Counter(row["severity"] for row in rows)
    severity.setdefault("P0", 0)
    document["severity_summary"] = dict(sorted(severity.items()))
    document["phase"] = "Phase 07 end-to-end automatic film prototype"
    document["last_updated_by_stage"] = "Phase 06 entry repair and Phase 07"
    document["updated_at"] = "2026-12-08"
    document["no_p0_statement"] = (
        "Phase 06 repair and Phase 07 found no newly reproduced P0 data loss, "
        "unauthorized access or command-execution defect in the tested local scope."
    )
    owner_ids = set(document.get("owner_approval_required_issue_ids", []))
    owner_ids.update({"PHASE07-MULTIDEVICE-NATURAL-01", "PHASE07-FORMAL-RENDER-01"})
    document["owner_approval_required_issue_ids"] = sorted(owner_ids)
    record = document.setdefault("owner_authorization_record", {})
    record.update(
        {
            "phase_06_status": "PASS_WITH_APPROVED_SCOPE",
            "phase_07_authorization": "APPROVED",
            "phase_07_status": "OWNER_REVIEW_REQUIRED",
            "phase_08_authorization": "NOT_GRANTED",
            "phase_07_minimum_render_scope": "APPROVED_MINIMUM_EFFECTS",
            "phase_07_natural_multidevice": "NOT_RUN",
        }
    )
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
