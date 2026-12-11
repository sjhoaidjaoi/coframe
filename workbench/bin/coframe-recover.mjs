#!/usr/bin/env node
/**
 * RISK-19: READ-ONLY recovery diagnosis for a CoFrame project.
 *
 * This command never writes. It inspects every history source, exports the raw
 * evidence paths, lists the records that cannot be verified, and prints the
 * owner-facing recovery plan. A write recovery is only performed by
 * `coframe-edit.mjs recover`, which requires an explicit owner confirmation
 * phrase and appends an immutable authorization record.
 *
 * Usage:
 *   node workbench/bin/coframe-recover.mjs diagnose --workspace <dir> --project <id> [--json <file>]
 *
 * Exit codes: 0 nothing to recover, 2 recovery/conflict detected (read-only),
 * 1 usage or environment failure.
 */
import fs from 'node:fs';
import path from 'node:path';
import { listJournals } from '../src/journal.mjs';
// T02-R1 defect fix: readLedgerDetailed lives in idempotency.mjs; importing it
// from state-store.mjs made this CLI fail with a SyntaxError before it could
// diagnose anything (found by the real-process crash test).
import { readLedgerDetailed } from '../src/idempotency.mjs';
import { readOpLogStrict, readStateSummary } from '../src/state-store.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';

const OWNER_CONFIRMATION_PHRASE = 'RESTORE-VERIFIED-HISTORY';

class UsageError extends Error {}

function parseArgs(argv) {
  const args = { _: [] };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[index + 1];
      if (next && !next.startsWith('--')) {
        args[key] = next;
        index += 1;
      } else {
        args[key] = true;
      }
    } else {
      args._.push(token);
    }
  }
  return args;
}

function requireArg(args, name) {
  const value = args[name];
  if (!value || value === true) throw new UsageError(`missing --${name}`);
  return value;
}

function unverifiableRecords(ledger) {
  return ledger.entries
    .filter((entry) => entry?.legacyRecordUnverifiable === true)
    .map((entry) => ({ commandId: entry.commandId ?? null, idempotencyKey: entry.idempotencyKey ?? null }));
}

function diagnose(workspace, projectId) {
  const { project, projectFile } = loadProjectDocument(workspace, projectId);
  const summary = readStateSummary(workspace, projectId, project);
  const oplog = readOpLogStrict(workspace, projectId);
  const ledger = readLedgerDetailed(workspace, projectId);
  const journals = listJournals(workspace, projectId, { includeFile: true });
  const dir = path.join(workspace, 'projects', projectId, 'coframe');
  const sources = {
    sidecar: {
      path: path.join(dir, 'edit-state.json'),
      exists: fs.existsSync(path.join(dir, 'edit-state.json')),
    },
    project: { path: projectFile },
    oplog: {
      path: oplog.file,
      exists: oplog.exists,
      entries: oplog.entries.length,
      hardCorruption: oplog.hardCorruption?.length ?? 0,
      tornTail: oplog.tail?.invalid === true,
      endedWithNewline: oplog.endedWithNewline ?? null,
    },
    ledger: {
      path: path.join(dir, 'idempotency.jsonl'),
      exists: ledger.exists,
      entries: ledger.entries.length,
      hardCorruption: ledger.hardCorruption.length,
      tornTail: ledger.tail?.invalid === true,
      unverifiable: unverifiableRecords(ledger),
    },
    journals: journals.map((journal) => ({
      file: journal.file ?? null,
      txnId: journal.txn?.txnId ?? null,
      state: journal.txn?.state ?? null,
    })),
  };
  const requiresRecovery =
    summary.requiresRecovery === true ||
    summary.recoveryConflict === true ||
    summary.recoveryUnverified === true;
  return {
    schemaVersion: 'coframe.recovery-diagnosis/v1',
    generatedAt: new Date().toISOString(),
    readOnly: true,
    workspace,
    projectId,
    project: { path: projectFile, revision: project?.revision ?? null },
    state: {
      status: summary.status ?? null,
      revision: summary.revision ?? null,
      recordedHash: summary.recordedHash ?? null,
      stateHash: summary.stateHash ?? null,
      drift: summary.drift === true,
      recoveryUnverified: summary.recoveryUnverified ?? null,
      recoveryConflict: summary.recoveryConflict ?? null,
      requiresRecovery,
    },
    sources,
    unverifiable: sources.ledger.unverifiable,
    plan: {
      ownerConfirmationPhrase: OWNER_CONFIRMATION_PHRASE,
      steps: [
        '1. Copy projects/<id>/ (project.json, coframe/, journals/) to an offline backup and record SHA256 of every file.',
        '2. Run `node workbench/bin/coframe-recover.mjs diagnose --workspace <dir> --project <id>` and archive the JSON.',
        '3. Review every source marked damaged/torn/unverifiable; decide which sources are authoritative.',
        '4. If a torn op-log tail is present, keep the original file; it is only truncated when the journal proves the exact missing record.',
        '5. Only when every history source is verifiable: run `node workbench/bin/coframe-edit.mjs recover --workspace <dir> --project <id> --owner-confirm RESTORE-VERIFIED-HISTORY --operator <name> --reason <text>`.',
        '6. The recovery appends a state-recovered op-log record and an immutable authorization record; it never rewrites or deletes history.',
        '7. If any source stays unverifiable, keep the project read-only. No administrative unlock exists.',
      ],
    },
  };
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const command = args._[0];
  if (!command || command === 'help' || args.help) {
    console.log('usage: node workbench/bin/coframe-recover.mjs diagnose --workspace <dir> --project <id> [--json <file>]');
    return 0;
  }
  if (command !== 'diagnose') throw new UsageError(`unknown command "${command}"`);
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  const report = diagnose(workspace, projectId);
  const text = JSON.stringify(report, null, 2);
  if (args.json && args.json !== true) fs.writeFileSync(path.resolve(args.json), `${text}\n`);
  console.log(text);
  return report.state.requiresRecovery ? 2 : 0;
}

try {
  process.exitCode = main();
} catch (error) {
  if (error instanceof UsageError) {
    console.error(`usage error: ${error.message}`);
    process.exitCode = 1;
  } else {
    console.error(error?.stack ?? String(error));
    process.exitCode = 1;
  }
}
