#!/usr/bin/env node
/**
 * Register the six defects raised by the SECOND independent technical review of
 * R00.2-R1 (A01, A02, A03, B01, C01, C02) in the single authoritative defect
 * registry.
 *
 * Idempotent: re-running only adds ids that are still missing. Nothing already
 * registered is rewritten or removed.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const registryFile = path.join(ROOT, 'docs', 'acceptance', 'phase-03-1-2-4-deferred-issues.json');
const registry = JSON.parse(fs.readFileSync(registryFile, 'utf8'));

const evidenceRoot = '.tools/r00.2-r1/repair-evidence';
const runRoot = '.tools/r00.2-r1/repair-runs/second-review-repair';

const definitions = [
  {
    id: 'R00.2-R1-SR-A01',
    title: 'v2 sidecar history was trusted without checking the ledger, so executed commands were judged new again',
    category: 'HISTORY_CONSISTENCY',
    codePath: 'workbench/src/state-store.mjs',
    description:
      'A schema-valid v2 sidecar was accepted as complete history. When the idempotency ledger was missing, empty or missing a claimed record, the already executed command was classified as new and was executed against the real FreeCut action layer a second time.',
    reproduction:
      'Write a valid v2 sidecar claiming one applied command at revision 1, delete idempotency.jsonl, then submit that exact command. Before the fix the FreeCut bridge was called again.',
    rootCause:
      'History completeness was inferred from schema validity alone. Ledger, op log and journal were never cross-checked against sidecar.appliedCommands before idempotency resolution.',
    resolution:
      'loadEditState now runs auditV2History: sidecar.appliedCommands are matched against the ledger by stable identity and fingerprint; missing verifiable records are restored by APPEND ONLY; any missing, unverifiable or contradictory source sets recoveryUnverified / recoveryConflict so the executor write gate refuses new edits. Verified replays still return before the gate.',
    evidence: [
      'workbench/tests/history-consistency.test.mjs',
      `${runRoot}/per-file/history-consistency.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
  {
    id: 'R00.2-R1-SR-A02',
    title: 'legacy v1 migration adopted the v1 sidecar revision and ignored higher op-log, ledger or journal revisions',
    category: 'MIGRATION_REVISION',
    codePath: 'workbench/src/state-store.mjs',
    description:
      'Legacy migration used inspected.state.revision only. A higher revision in the op log, ledger or a committed journal was ignored, so a project reopened at a revision that never existed.',
    reproduction:
      'Write a v1 sidecar at revision 2 and op-log records up to revision 6, then load the state. Before the fix the migration completed at revision 2.',
    rootCause:
      'No cross-source revision audit existed before the migration marker was written; the code neither detected nor blocked a revision disagreement.',
    resolution:
      'legacyRevisionAudit inspects sidecar, op log, ledger and journal revisions plus per-record revisionBefore/revisionAfter, projectId and cross-source command agreement. Any disagreement raises MIGRATION_CONFLICT with a read-only report (errorCode legacyRevisionConflict) before the ledger import and before the v2 sidecar write. Neither the minimum nor the maximum is adopted, and the original v1 sidecar stays byte-identical.',
    evidence: [
      'workbench/tests/legacy-revision-conflict.test.mjs',
      `${runRoot}/per-file/legacy-revision-conflict.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
  {
    id: 'R00.2-R1-SR-A03',
    title: 'A damaged or empty ledger counted as "no history" and the project was re-initialized at revision 0',
    category: 'REVISION_INITIALIZATION',
    codePath: 'workbench/src/state-store.mjs',
    description:
      'Recoverability was decided by counting successfully parsed records. A ledger file that existed but was damaged produced zero records, so the project was treated as brand new and initialized at revision 0.',
    reproduction:
      'Delete the sidecar, write a malformed terminated line into idempotency.jsonl, then load the state. Before the fix a revision-0 sidecar and a state-initialized op-log entry were written.',
    rootCause:
      'File existence and file state were not part of the decision; only parsed record counts were.',
    resolution:
      'classifyHistorySource classifies every source as absent / empty / torn / damaged / present from file state. Revision-0 initialization now requires that ALL sources are absent. Any damaged source throws STATE_CORRUPTED with read-only detail.sources, preserves the damaged bytes and writes no sidecar or op-log entry.',
    evidence: [
      'workbench/tests/corrupt-ledger-init.test.mjs',
      `${runRoot}/per-file/corrupt-ledger-init.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
  {
    id: 'R00.2-R1-SR-B01',
    title: 'Journal recovery never verified the journal payload against its declared afterHash',
    category: 'JOURNAL_PRECONDITION',
    codePath: 'workbench/src/journal.mjs',
    description:
      'Recovery compared only the current project.json to the declared before/after hashes. A tampered or truncated project step inside the journal was written over the real project while recovery reported success, leaving a file that no longer matched the hash the journal promised.',
    reproduction:
      'Prepare a valid v2 journal, mutate steps[0].document while leaving projectHashAfter unchanged, then apply or reconcile. Before the fix the tampered document replaced project.json.',
    rootCause:
      'The journal was treated as trusted input. Its own document was never hashed, and journal-level versus step-level hashes, the sidecar revision association and the ledger commandId association were not checked.',
    resolution:
      'assertTransactionConsistency runs at the top of applyTransaction, before any target write, and requires exactly one project step, journal-level hashes equal to the step hashes, authoritativeEditStateHash(step.document) === step.projectHashAfter, sidecar projectId and revision matching the transaction, and ledger projectId and commandId matching the transaction. A failure is converted into one immutable conflict record while the original journal and project stay untouched.',
    evidence: [
      'workbench/tests/journal-afterhash.test.mjs',
      `${runRoot}/per-file/journal-afterhash.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
  {
    id: 'R00.2-R1-SR-C01',
    title: 'Project lock silently downgraded to a replacing rename when hard links were unavailable',
    category: 'PROJECT_LOCK',
    codePath: 'workbench/src/journal.mjs',
    description:
      'createCompleteFileExclusive fell back to fs.renameSync on EPERM/ENOTSUP/EXDEV. rename REPLACES an existing destination, so two independent processes could each publish a lock file and both believe they owned the project while the loser lock disappeared.',
    reproduction:
      'Force fs.linkSync to throw EPERM, create a competing lock inside the publish window, then acquire. Before the fix the competing lock was replaced and the caller believed it owned the project.',
    rootCause:
      'A non-atomic publish was used as a "best effort" fallback, so the mutual-exclusion guarantee depended on the filesystem.',
    resolution:
      'The rename fallback is removed. When no atomic create-if-absent primitive is available the acquisition throws LOCK_EXCLUSIVE_CREATE_UNSUPPORTED and leaves any existing lock byte-identical. The stale-reclaim guard and inode re-check are unchanged, apply/recover/migrate still share the same lock, and a different hostname is still never treated as a dead owner.',
    evidence: [
      'workbench/tests/lock-exclusive-create.test.mjs',
      `${runRoot}/per-file/lock-exclusive-create.log`,
      `${runRoot}/per-file/lock-race.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
  {
    id: 'R00.2-R1-SR-C02',
    title: 'Ledger append read the whole file to test for a trailing newline, so any ledger above 64 MiB could never be appended to',
    category: 'LEDGER_SCALE',
    codePath: 'workbench/src/journal.mjs',
    description:
      'appendGuarded read the entire append-only file through readRegularFile, whose default safety limit is 64 MiB, only to decide whether a newline separator was needed. A legitimate apply against a larger ledger failed with FILE_TOO_LARGE.',
    reproduction:
      'Create a valid ledger larger than 64 MiB, then apply a transaction carrying a ledger step. Before the fix the append failed with FILE_TOO_LARGE instead of appending one record.',
    rootCause:
      'A whole-file read was used for a single-byte decision.',
    resolution:
      'appendNeedsNewlineSeparator / readFileTail read at most the final byte without loading the rest. Strict JSONL parsing, append-only semantics, duplicate-identity conflict detection and the absence of any truncation path are all preserved and covered by a real >64 MiB append test.',
    evidence: [
      'workbench/tests/ledger-large-append.test.mjs',
      `${runRoot}/per-file/ledger-large-append.log`,
      `${runRoot}/npm-test-full.log`,
    ],
  },
];

const existingIds = new Set(registry.issues.map((issue) => issue.id));
const added = [];
for (const definition of definitions) {
  if (existingIds.has(definition.id)) continue;
  registry.issues.push({
    id: definition.id,
    title: definition.title,
    severity: 'P1',
    category: definition.category,
    discovered_stage: 'R00.2-R1 second independent technical review / directed repair round 2',
    description: definition.description,
    impact:
      'Before the fix this could re-execute an already-applied edit against the real FreeCut action layer, reopen a project at a revision that never existed, re-initialize a project with real history at revision 0, overwrite a manual edit from a tampered journal, allow two processes to believe they own the same project lock, or make any ledger above 64 MiB permanently unappendable.',
    reproduction: definition.reproduction,
    root_cause: definition.rootCause,
    proposed_resolution: definition.resolution,
    original_evidence_paths: [definition.codePath, ...definition.evidence],
    closure_evidence: [definition.codePath, ...definition.evidence],
    final_acceptance_criteria:
      'The focused regression reproduces the defect on the pre-fix source, passes on the fixed source, the fail-closed path stays fail-closed, and the owner independently accepts the evidence.',
    current_status: 'CLOSED',
    blocks_phase_03_2_development: false,
    owner_authorization_status: 'R00_2_R1_OWNER_ACCEPTANCE_PENDING',
    owner_deferral_requested: false,
    planned_phase: 'R00.2-R1',
    affected_area: 'CoFrame command/recovery control layer',
  });
  existingIds.add(definition.id);
  added.push(definition.id);
}

registry.issue_count = registry.issues.length;
registry.severity_summary = { P0: 0, P1: 0, P2: 0, P3: 0 };
registry.status_summary = {};
for (const issue of registry.issues) {
  registry.severity_summary[issue.severity] = (registry.severity_summary[issue.severity] ?? 0) + 1;
  registry.status_summary[issue.current_status] = (registry.status_summary[issue.current_status] ?? 0) + 1;
}
registry.updated_at = '2026-12-10';
registry.last_updated_by_stage = 'R00.2-R1 second independent review directed repair';
registry.owner_authorization_record = {
  ...(registry.owner_authorization_record ?? {}),
  r00_2_r1_second_review_repair_authorization: 'APPROVED',
  r00_2_r1_second_review_repair_status: 'PENDING_OWNER_ACCEPTANCE',
  r00_2_r1_second_review_authorization_source:
    'Owner-provided R00.2-R1 second independent review directed repair task document',
};

fs.writeFileSync(registryFile, `${JSON.stringify(registry, null, 2)}\n`);
process.stdout.write(
  `${JSON.stringify(
    {
      issueCount: registry.issue_count,
      severitySummary: registry.severity_summary,
      statusSummary: registry.status_summary,
      registeredNow: added,
      alreadyPresent: definitions.map((entry) => entry.id).filter((id) => !added.includes(id)),
    },
    null,
    2,
  )}\n`,
);
