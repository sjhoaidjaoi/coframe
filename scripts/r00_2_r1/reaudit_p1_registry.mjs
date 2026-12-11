#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const REGISTRY = path.join(ROOT, 'docs', 'acceptance', 'phase-03-1-2-4-deferred-issues.json');
const OUTPUT = path.join(ROOT, '.tools', 'r00.2-r1', 'repair-evidence', 'p1');
fs.mkdirSync(OUTPUT, { recursive: true });

const registry = JSON.parse(fs.readFileSync(REGISTRY, 'utf8'));
if (!Array.isArray(registry.issues)) throw new Error('canonical registry has no issues array');
const p1Current = registry.issues.filter((issue) => issue.severity === 'P1');
// Directed-repair P1 entries are the ones this programme added on top of the
// historical registry: the first R00.2-R1 round used `R1-FIX-*`, the second
// independent-review round uses `R00.2-R1-SR-*`.
const DIRECTED_REPAIR_PREFIXES = ['R1-FIX-', 'R00.2-R1-SR-'];
const isDirectedRepair = (issue) => DIRECTED_REPAIR_PREFIXES.some((prefix) => issue.id.startsWith(prefix));
const originalP1 = p1Current.filter((issue) => !isDirectedRepair(issue));
const addedP1 = p1Current.filter((issue) => isDirectedRepair(issue));
const p1 = originalP1;
const statusCounts = {};
for (const issue of p1) statusCounts[issue.current_status] = (statusCounts[issue.current_status] ?? 0) + 1;

function evidenceItems(issue) {
  if (Array.isArray(issue.closure_evidence)) return issue.closure_evidence;
  if (typeof issue.closure_evidence === 'string' && issue.closure_evidence.trim()) return [issue.closure_evidence];
  return [];
}

function candidatePaths(text) {
  const matches = text.match(/(?:\.tools|docs|tests|backend|algorithms|contracts|evaluation|android|scripts)\/[A-Za-z0-9_.@+\-/]+/g) ?? [];
  return [...new Set(matches.map((entry) => entry.replace(/[).,;:]$/, '')))];
}

const rows = p1.map((issue) => {
  const items = evidenceItems(issue);
  const paths = [...new Set(items.flatMap(candidatePaths))];
  const existingPaths = paths.filter((file) => fs.existsSync(path.join(ROOT, file)));
  return {
    id: issue.id,
    title: issue.title,
    severity: issue.severity,
    category: issue.category,
    currentStatus: issue.current_status,
    plannedPhase: issue.planned_phase,
    ownerAuthorizationStatus: issue.owner_authorization_status,
    closureEvidence: issue.closure_evidence ?? null,
    extractedEvidencePaths: paths,
    existingEvidencePaths: existingPaths,
    closureEvidencePresent: items.length > 0,
    closurePathsResolved: paths.length === 0 ? null : existingPaths.length > 0,
  };
});

const closed = rows.filter((row) => row.currentStatus === 'CLOSED');
const closedWithoutEvidence = closed.filter((row) => !row.closureEvidencePresent);
const closedWithUnresolvedDeclaredPaths = closed.filter(
  (row) => row.extractedEvidencePaths.length > 0 && row.existingEvidencePaths.length === 0,
);
const unresolved = rows.filter((row) => row.currentStatus !== 'CLOSED');
const registryConsistent =
  registry.issue_count === registry.issues.length &&
  registry.severity_summary?.P1 === p1Current.length &&
  Object.entries(statusCounts).every(([key, value]) => registry.status_summary?.[key] === undefined || registry.status_summary[key] >= value);

const status = !registryConsistent
  ? 'BLOCKED'
  : closedWithoutEvidence.length > 0 || closedWithUnresolvedDeclaredPaths.length > 0
    ? 'NEEDS_FIX'
    : 'PASS_WITH_BOUNDARY';

const report = {
  schemaVersion: 'coframe.p1-reaudit/v1',
  generatedAt: new Date().toISOString(),
  registry: path.relative(ROOT, REGISTRY),
  registryUpdatedAt: registry.updated_at,
  registryIssueCount: registry.issue_count,
  actualIssueCount: registry.issues.length,
  p1TotalCurrent: p1Current.length,
  originalP1Total: originalP1.length,
  addedDirectedRepairP1Total: addedP1.length,
  addedDirectedRepairP1Ids: addedP1.map((issue) => issue.id),
  p1ByStatus: statusCounts,
  registryConsistent,
  closedCount: closed.length,
  closedWithoutEvidenceCount: closedWithoutEvidence.length,
  closedWithUnresolvedDeclaredPathsCount: closedWithUnresolvedDeclaredPaths.length,
  unresolvedCount: unresolved.length,
  status,
  boundary: 'This audit reads the canonical registry and verifies that declared evidence references are present. It does not replace owner acceptance or claim that deferred/OPEN items are closed.',
  rows,
};

const renderValue = (value) => {
  if (Array.isArray(value)) return value.join('<br>');
  if (value === null || value === undefined) return '—';
  return String(value).replace(/\|/g, '\\|').replace(/\n/g, ' ');
};
const markdown = [
  '# R00.2-R1 P1 Registry Re-audit',
  '',
  `Status: \`${status}\``,
  '',
  `- Registry issues: **${registry.issues.length}** (\`issue_count=${registry.issue_count}\`)`,
  `- Current P1 total: **${p1Current.length}** (${originalP1.length} original + ${addedP1.length} R1-FIX P1)`,
  `- Original P1 re-audited below: **${originalP1.length}**`,
  `- P1 status distribution: ${Object.entries(statusCounts).map(([key, value]) => `\`${key}\`=${value}`).join(', ')}`,
  `- CLOSED without closure evidence: **${closedWithoutEvidence.length}**`,
  `- CLOSED with declared paths but none resolvable: **${closedWithUnresolvedDeclaredPaths.length}**`,
  '',
  '## Original 71 P1 records',
  '',
  '| ID | Category | Status | Closure evidence |',
  '| --- | --- | --- | --- |',
  ...rows.map((row) => `| \`${row.id}\` | ${renderValue(row.category)} | \`${row.currentStatus}\` | ${renderValue(row.closureEvidence)} |`),
  '',
  '## Non-CLOSED records retained',
  '',
  '| ID | Status | Planned phase | Owner status |',
  '| --- | --- | --- | --- |',
  ...unresolved.map((row) => `| \`${row.id}\` | \`${row.currentStatus}\` | ${renderValue(row.plannedPhase)} | \`${renderValue(row.ownerAuthorizationStatus)}\` |`),
  '',
  'The canonical JSON registry was read-only. This audit does not overwrite historical status or evidence.',
  '',
].join('\n');

fs.writeFileSync(path.join(OUTPUT, 'p1-reaudit.json'), `${JSON.stringify(report, null, 2)}\n`);
fs.writeFileSync(path.join(OUTPUT, 'P1-REAUDIT.md'), markdown);
process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
