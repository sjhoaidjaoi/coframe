import fs from 'node:fs';
import path from 'node:path';
import { FINGERPRINT_VERSION, LEDGER_SCHEMA_VERSION, requestFingerprint } from '../../src/idempotency.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from '../../src/edit-state-hash.mjs';
import { makeCommand } from './workspace.mjs';

export function commandFor(projectId, overrides = {}) {
  return makeCommand({
    projectId,
    operationType: 'setVolume',
    params: { itemId: 'clip-1', volumeDb: -6 },
    expectedRevision: 0,
    commandId: 'cmd-history-1',
    idempotencyKey: 'idem-history-1',
    ...overrides,
  });
}

export function resultFor(command, overrides = {}) {
  return {
    schemaVersion: 'coframe.edit-result/v1',
    commandId: command.commandId,
    projectId: command.projectId,
    operationType: command.operationType,
    status: 'applied',
    code: 'OK',
    message: `${command.operationType} applied`,
    revisionBefore: 0,
    revisionAfter: 1,
    idempotentReplay: false,
    affected: { clipIds: ['clip-1'], linkedClipIds: ['clip-1'] },
    verification: { passed: true, checks: [{ name: 'fixture', passed: true }] },
    inverse: { operationType: 'setVolume', params: { itemId: 'clip-1', volumeDb: 0 } },
    durationMs: 1,
    executedAt: '2026-12-10T00:00:00.000Z',
    txnId: 'txn-history-1',
    ...overrides,
  };
}

export function ledgerEntryFor(command, result = resultFor(command), txnId = result.txnId) {
  return {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint: requestFingerprint(command),
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId: command.projectId,
    operationType: command.operationType,
    revisionBefore: result.revisionBefore,
    revisionAfter: result.revisionAfter,
    appliedAt: result.executedAt,
    txnId,
    result,
  };
}

export function writeLedger(root, projectId, entries) {
  const file = path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, entries.map((entry) => `${JSON.stringify(entry)}\n`).join(''));
  return file;
}

export function makeTransaction(project, targetProject, overrides = {}) {
  const projectHashBefore = authoritativeEditStateHash(project);
  const projectHashAfter = authoritativeEditStateHash(targetProject);
  const command = commandFor(project.id);
  const result = resultFor(command, {
    projectId: project.id,
    txnId: overrides.txnId ?? 'txn-history-1',
  });
  return {
    schemaVersion: 'coframe.txn-journal/v2',
    txnId: 'txn-history-1',
    projectId: project.id,
    commandId: command.commandId,
    createdAt: '2026-12-10T00:00:00.000Z',
    state: 'prepared',
    hashVersion: EDIT_STATE_HASH_VERSION,
    projectHashBefore,
    projectHashAfter,
    revisionBefore: 0,
    revisionAfter: 1,
    steps: [
      {
        kind: 'project',
        document: targetProject,
        projectHashBefore,
        projectHashAfter,
      },
      {
        kind: 'media-links',
        document: { version: '1.0', mediaIds: [] },
      },
      {
        kind: 'sidecar',
        document: {
          schemaVersion: 'coframe.edit-state/v2',
          projectId: project.id,
          revision: 1,
          hashVersion: EDIT_STATE_HASH_VERSION,
          authoritativeHash: projectHashAfter,
          timelineHash: projectHashAfter,
          initializedAt: '2026-12-10T00:00:00.000Z',
          updatedAt: '2026-12-10T00:00:00.000Z',
          lastCommandId: command.commandId,
          appliedCommands: [],
          externalChangeCount: 0,
          recoveryUnverified: false,
          legacyHistoryUnverifiable: false,
          migrationConflict: false,
          recoveryConflict: false,
        },
      },
      {
        kind: 'oplog',
        entries: [
          {
            type: 'command-applied',
            commandId: command.commandId,
            idempotencyKey: command.idempotencyKey,
            at: '2026-12-10T00:00:00.000Z',
          },
          {
            type: 'command-result',
            commandId: command.commandId,
            status: 'applied',
            code: 'OK',
            at: '2026-12-10T00:00:00.000Z',
          },
        ],
      },
      { kind: 'ledger', entry: ledgerEntryFor(command, result, overrides.txnId ?? 'txn-history-1') },
    ],
    ...overrides,
  };
}

export function snapshotFiles(files) {
  const result = new Map();
  for (const file of files) {
    if (!fs.existsSync(file)) {
      result.set(file, null);
      continue;
    }
    const stat = fs.statSync(file);
    result.set(file, {
      bytes: fs.readFileSync(file).toString('base64'),
      mtimeMs: stat.mtimeMs,
    });
  }
  return result;
}

export function assertSnapshotEqual(assert, before, after) {
  assert.deepEqual(after, before);
}
