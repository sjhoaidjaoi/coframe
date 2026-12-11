#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const registryFile = path.join(ROOT, 'docs', 'acceptance', 'phase-03-1-2-4-deferred-issues.json');
const registry = JSON.parse(fs.readFileSync(registryFile, 'utf8'));

const evidenceRoot = '.tools/r00.2-r1/repair-evidence';
const definitions = [
  ['R1-FIX-01', 'v1 sidecar history was not fully imported into the idempotency ledger', 'LEGACY_MIGRATION', 'workbench/src/state-store.mjs', ['workbench/tests/legacy-migration.test.mjs', `${evidenceRoot}/logs/npm-test-workbench.log`]],
  ['R1-FIX-02', 'Missing sidecar could reset revision and recovery uncertainty was not a write gate', 'REVISION_RECOVERY', 'workbench/src/state-store.mjs', ['workbench/tests/revision-recovery.test.mjs', `${evidenceRoot}/logs/npm-test-workbench.log`]],
  ['R1-FIX-03', 'Prepared journal recovery could overwrite a manual project save', 'MANUAL_EDIT_CONFLICT', 'workbench/src/journal.mjs', ['workbench/tests/prepared-journal-conflict.test.mjs', 'workbench/tests/integration-r1.test.mjs']],
  ['R1-FIX-04', 'Partial oplog and ledger appends were not detected by record key', 'APPEND_RECOVERY', 'workbench/src/journal.mjs', ['workbench/tests/partial-append-repair.test.mjs']],
  ['R1-FIX-05', 'JSONL torn tails could be joined to a new append', 'JSONL_INTEGRITY', 'workbench/src/durable-fs.mjs', ['workbench/tests/torn-tail-repair.test.mjs']],
  ['R1-FIX-06', 'Project lock publication, stale reclaim and CLI entry locking were incomplete', 'PROJECT_LOCK', 'workbench/src/journal.mjs', ['workbench/tests/lock-race.test.mjs', 'workbench/tests/recover-locking.test.mjs', 'workbench/tests/concurrency.test.mjs']],
  ['R1-FIX-07', 'Journal schema and path containment allowed traversal/symlink risk', 'JOURNAL_SECURITY', 'workbench/src/journal.mjs', ['workbench/tests/journal-security.test.mjs']],
  ['R1-FIX-08', 'v2 sidecar schema accepted structurally incomplete state', 'SIDECAR_SCHEMA', 'workbench/src/state-store.mjs', ['workbench/tests/sidecar-schema-strict.test.mjs']],
  ['R1-FIX-09', 'Replay overwrote original EditResult fields and ledger lookup was repeated-filter based', 'REPLAY_AND_SCALE', 'workbench/src/idempotency.mjs', ['workbench/tests/replay-contract.test.mjs', 'workbench/tests/ledger-scale.test.mjs', `${evidenceRoot}/benchmark/ledger-benchmark.json`]],
  ['R1-FIX-10', 'P1 registry and render-path evidence required independent re-audit', 'EVIDENCE_REAUDIT', 'scripts/r00_2_r1/reaudit_p1_registry.mjs', [`${evidenceRoot}/p1/p1-reaudit.json`]],
  ['R1-FIX-11', 'License, SBOM and model-isolation evidence were incomplete', 'SUPPLY_CHAIN', 'scripts/r00_2_r1/generate_supply_chain.mjs', [`${evidenceRoot}/supply-chain/third-party-licenses.json`, `${evidenceRoot}/supply-chain/freecut-sbom.cdx.json`, `${evidenceRoot}/logs/model-isolation-rerun.log`]],
  ['R1-FIX-12', 'Prior review ZIP omitted required source dependencies and fixtures', 'REPRODUCIBILITY', 'scripts/r00_2_r1/package_repair_review.ps1', [`${evidenceRoot}/review-package/package-result.json`, `${evidenceRoot}/logs/package-extraction-v2-npm-test.log`]],
];

const existingIds = new Set(registry.issues.map((issue) => issue.id));
for (const [id, title, category, codePath, evidence] of definitions) {
  if (existingIds.has(id)) continue;
  registry.issues.push({
    id,
    title,
    severity: ['R1-FIX-10', 'R1-FIX-11', 'R1-FIX-12'].includes(id) ? 'P2' : 'P1',
    category,
    discovered_stage: 'R00.2-R1 independent technical review / directed repair',
    description: title,
    impact: 'Could weaken R00.2-R1 data integrity, recovery, replay, security or review reproducibility before the fix.',
    reproduction: `Reproduce the corresponding focused scenario in ${evidence[0]}.`,
    root_cause: 'The prior R00.2-R1 implementation did not enforce the directed repair contract end to end.',
    proposed_resolution: `Implemented and verified in ${codePath}; retain the evidence and owner-review boundary.`,
    original_evidence_paths: [codePath, ...evidence],
    closure_evidence: [codePath, ...evidence],
    final_acceptance_criteria: 'Focused regression passes, fail-closed paths remain fail-closed, and the owner independently accepts the evidence.',
    current_status: 'CLOSED',
    blocks_phase_03_2_development: false,
    owner_authorization_status: 'R00_2_R1_OWNER_ACCEPTANCE_PENDING',
    owner_deferral_requested: false,
    planned_phase: 'R00.2-R1',
    affected_area: 'CoFrame command/recovery control layer or review evidence',
  });
  existingIds.add(id);
}

registry.issue_count = registry.issues.length;
registry.severity_summary = { P0: 0, P1: 0, P2: 0, P3: 0 };
registry.status_summary = {};
for (const issue of registry.issues) {
  registry.severity_summary[issue.severity] = (registry.severity_summary[issue.severity] ?? 0) + 1;
  registry.status_summary[issue.current_status] = (registry.status_summary[issue.current_status] ?? 0) + 1;
}
registry.updated_at = '2026-12-10';
registry.last_updated_by_stage = 'R00.2-R1 directed repair';
registry.owner_authorization_record = {
  ...(registry.owner_authorization_record ?? {}),
  r00_2_r1_repair_authorization: 'APPROVED',
  r00_2_r1_repair_status: 'PENDING_OWNER_ACCEPTANCE',
  r00_2_r1_authorization_received_at: '2026-12-10',
  r00_2_r1_authorization_source: 'Owner-provided CoFrame_R00.2-R1 directed repair task document',
};

fs.writeFileSync(registryFile, `${JSON.stringify(registry, null, 2)}\n`);
process.stdout.write(`${JSON.stringify({
  issueCount: registry.issue_count,
  severitySummary: registry.severity_summary,
  statusSummary: registry.status_summary,
  newIds: definitions.map((entry) => entry[0]),
}, null, 2)}\n`);
