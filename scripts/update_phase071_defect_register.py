"""Append Phase 07.1 quality findings to the canonical defect register."""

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
    description: str,
    impact: str,
    reproduction: str,
    root_cause: str,
    resolution: str,
    criteria: str,
    status: str,
    evidence: list[str],
    *,
    planned_phase: str = "Phase 07.1",
) -> dict[str, object]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": "PHASE071_VISUAL_QUALITY",
        "discovered_stage": "Phase 07 owner visual review / Phase 07.1",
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
        "owner_authorization_status": (
            "OWNER_VISUAL_REVIEW_PENDING" if status == "OPEN" else "WITHIN_PHASE_071_SCOPE"
        ),
        "owner_deferral_requested": status in {"OPEN", "NOT_RUN", "OPEN_PLANNED"},
        "planned_phase": planned_phase,
        "affected_area": "Intelligent editing and final film experience",
    }


NEW_ISSUES = [
    issue(
        "PHASE071-OWNER-VISUAL-QUALITY-01",
        "The owner found the Phase 07 films visually fragmented and not yet comparable to manual editing",
        "P1",
        "The Phase 07 output was technically valid but used too many short equal-weight shots and weak visible effects.",
        "The product did not meet the Phase 07 visual quality acceptance bar.",
        "Play the four Phase 07 owner-review films and compare them with a continuous edited story.",
        "Selection optimized event coverage and duration before shot value, minimum practical duration, story beats, effects and musical pacing.",
        "Added StoryOpt v0.3.2 creative planning, longer style-specific shots, story beats, visible grade/transitions/motion/titles, authored music and final quality checks.",
        "Owner must watch the four Phase 07.1 films and record a real decision; algorithmic checks cannot close this issue.",
        "OPEN",
        [
            ".tools/phase-07-1/review/owner-review/index.html",
            ".tools/phase-07-1/review/phase071-evidence.json",
            "docs/acceptance/phase-07-1-diagnosis.md",
        ],
        planned_phase="Phase 07.1 owner review",
    ),
    issue(
        "PHASE071-SHORT-CLIP-PACING-01",
        "StoryOpt selected excessive 0.07-1.2 second crops and produced a collage rather than paced scenes",
        "P1",
        "Old travel had 24 clips with a 1.2s median and 29% under 1.2s; old fast had 44% under 1.2s.",
        "Rapid near-identical cuts obscured actions and story progression.",
        "Inspect the old RenderPlans and count selected clip durations.",
        "Candidate windows preferred short start/end variants and selection did not penalize low-information ultra-short crops.",
        "Raised style-specific practical durations, removed short fill variants, added creative value, continuity and abrupt-cut penalties.",
        "New outputs have zero ultra-short clips and style-specific medians of 3.15-4.8s.",
        "CLOSED",
        [
            "algorithms/src/storyopt/creative.py",
            "algorithms/src/storyopt/candidates.py",
            "algorithms/src/storyopt/core.py",
            ".tools/phase-07-1/review/phase071-evidence.json",
        ],
    ),
    issue(
        "PHASE071-EFFECTIVE-DURATION-01",
        "Selection budgets counted pre-transition source duration and could fall below the requested minimum",
        "P1",
        "A 28s market plan selected 28s of source and only 24.83s of final output after nine dissolves.",
        "Search reported failure after selection and explicit transition requests consumed unexpected duration.",
        "Request 28s with dissolves from material whose raw duration is close to the target.",
        "State scoring and fill loops did not reserve adjacent transition overlaps.",
        "Selection now evaluates and fills by effective post-transition duration and reserves transition budget.",
        "The final market output is 27.57s and inside the 26-30s range.",
        "CLOSED",
        [
            "algorithms/src/storyopt/core.py",
            "tests/test_storyopt.py",
        ],
    ),
    issue(
        "PHASE071-STALE-MUSIC-IDENTITY-01",
        "AutoEdit and StoryOpt could reuse failed tasks after music manifest content changed",
        "P1",
        "Parent and child idempotency identities included music IDs but not current file/manifest digest.",
        "A corrected authorized music asset could remain hidden behind an old failed task.",
        "Change music duration or content while keeping music_id and resubmit AUTO_EDIT.",
        "Task identity was incomplete.",
        "AutoEdit and StoryOpt identities now include current music manifest digest and implementation versions.",
        "Changed music creates a new task; unchanged input still deduplicates.",
        "CLOSED",
        [
            "backend/src/coframe_backend/autoedit/service.py",
            "backend/src/coframe_backend/storyopt/service.py",
        ],
    ),
    issue(
        "PHASE071-INTENT-MIXED-TRANSITION-01",
        "A request combining dissolve and hard cuts was parsed as hard-cut-only",
        "P1",
        "Campus output initially rendered nine hard cuts despite asking for dissolve and hard-cut combination.",
        "The final output did not satisfy an explicit effect request.",
        "Parse 叠化与硬切结合 and inspect transition_preference.",
        "Hard-cut keyword precedence overrode mixed-transition semantics.",
        "Mixed wording now maps to MIXED; final campus output contains one dissolve and eight hard cuts.",
        "Explicit hard-cut-only and dissolve-only requests remain distinct.",
        "CLOSED",
        [
            "algorithms/src/storyopt/intent.py",
            "tests/test_storyopt.py",
        ],
    ),
    issue(
        "PHASE071-RENDER-RETRY-IDEMPOTENCY-01",
        "Retrying a failed render attempt collided with its deterministic StoryRenderRun ID",
        "P1",
        "A failed quality-diagnostic render and its retry both used the same attempt artifact ID.",
        "Valid StoryOpt plans could not be re-rendered after a transient renderer failure.",
        "Fail a StoryRender task after record creation, then retry the failed task.",
        "The service inserted a new row instead of restoring the failed same-attempt row.",
        "Same-attempt failed rows are now locked, identity-checked and reset to RUNNING; conflicting identities are rejected.",
        "Transient render retries preserve immutable plan/scope identity and can publish.",
        "CLOSED",
        [
            "backend/src/coframe_backend/storyrender/service.py",
        ],
    ),
    issue(
        "PHASE071-QUALITY-AUDIO-FILTER-01",
        "Quality review passed an audio filter through -vf and failed a valid output",
        "P1",
        "volumedetect was incorrectly executed as a video filter after successful render.",
        "A valid MP4 could not be published after the new quality check.",
        "Run final quality review on an AAC output.",
        "The diagnostic runner exposed only a video-filter path.",
        "Added fixed audio/video diagnostic modes; loudness and clipping checks now run with -af when appropriate.",
        "All four final films publish with loudness review and no video decode errors.",
        "CLOSED",
        [
            "backend/src/coframe_backend/media/runner.py",
            "backend/src/coframe_backend/storyrender/engine.py",
        ],
    ),
    issue(
        "PHASE071-SUBTITLE-ASR-QUALITY-01",
        "Local ASR text in the campus prototype contains low-confidence and visibly inaccurate phrases",
        "P2",
        "Campus captions are marked 待确认 but the visible text still reduces presentation quality.",
        "Captioned campus output remains below production editorial quality.",
        "Watch the campus subtitle frame and compare it with speech.",
        "The local ASR model lacks the accuracy and confidence calibration needed for final captions on this material.",
        "Keep low-confidence labels and pending confirmation; investigate reviewed ASR or human correction in a later approved scope.",
        "Reviewed transcription or explicit no-subtitle fallback is available for final presentation.",
        "OPEN",
        [
            ".tools/phase-07-1/review/owner-review/campus/subtitle.jpg",
            "docs/acceptance/phase-07-1-diagnosis.md",
        ],
        planned_phase="Phase 03 / Phase 11",
    ),
    issue(
        "PHASE071-NATURAL-SAME-TRIP-01",
        "No authorized natural multi-device same-trip source set was available",
        "P2",
        "The travel set is three contiguous windows from one public recording and does not establish independent-device behavior.",
        "Natural event understanding and multi-device editing remain unverified.",
        "Inspect the Phase 07.1 input manifest and preparation classification.",
        "No newly authorized multi-phone event package was supplied.",
        "Use public same-source windows for engineering validation and record the limitation.",
        "A genuinely independent multi-phone same-event set is later captured and human reviewed.",
        "NOT_RUN",
        [
            ".tools/phase-07-1/live/preparation.json",
            "docs/acceptance/phase-07-1-report.md",
        ],
        planned_phase="Phase 12 / Phase 13",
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
    document["issue_count"] = len(rows)
    document["status_summary"] = dict(
        sorted(Counter(row["current_status"] for row in rows).items())
    )
    severity = Counter(row["severity"] for row in rows)
    severity.setdefault("P0", 0)
    document["severity_summary"] = dict(sorted(severity.items()))
    record = document.setdefault("owner_authorization_record", {})
    record.update(
        {
            "phase_07_status": "OWNER_REVIEW_REQUIRED",
            "phase_07_1_authorization": "APPROVED",
            "phase_07_1_status": "OWNER_REVIEW_REQUIRED",
            "phase_07_owner_visual_acceptance": "PENDING_REVIEW",
            "phase_08_authorization": "NOT_GRANTED",
        }
    )
    document["phase"] = "Phase 07.1 high-quality intelligent editing enhancement"
    document["last_updated_by_stage"] = "Phase 07.1 owner visual review and quality enhancement"
    document["updated_at"] = "2026-12-08"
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
