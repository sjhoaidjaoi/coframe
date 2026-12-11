import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { readLedger, requestFingerprint, resolveIdempotency } from '../src/idempotency.mjs';
import { EditStateError, loadEditState } from '../src/state-store.mjs';
import { createWorkspace, readStateFile } from './helpers/workspace.mjs';
import { commandFor, resultFor } from './helpers/r1-fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATE_MODULE = pathToFileURL(path.join(HERE, '..', 'src', 'state-store.mjs')).href;

function sidecarPath(root, projectId) {
  return path.join(root, 'projects', projectId, 'coframe', 'edit-state.json');
}

function writeV1(root, projectId, project, appliedCommands) {
  const file = sidecarPath(root, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const bytes = Buffer.from(
    JSON.stringify(
      {
        schemaVersion: 'coframe.edit-state/v1',
        projectId,
        revision: 8,
        timelineHash: 'sha256:legacy-projection',
        appliedCommands,
        externalChangeCount: 2,
      },
      null,
      2,
    ),
  );
  fs.writeFileSync(file, bytes);
  return { file, bytes };
}

function verifiableLegacyRecord(projectId, overrides = {}) {
  const command = commandFor(projectId, overrides.command ?? {});
  const result = resultFor(command, overrides.result ?? {});
  return {
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId,
    operationType: command.operationType,
    schemaVersion: command.schemaVersion,
    params: command.params,
    fingerprintVersion: 'coframe.request-fingerprint/v1',
    fingerprint: requestFingerprint(command),
    result,
    revisionBefore: result.revisionBefore,
    revisionAfter: result.revisionAfter,
    appliedAt: result.executedAt,
    txnId: result.txnId,
  };
}

test('v1 history is backed up byte-for-byte and imported once into the ledger', () => {
  const { root, projectId, project } = createWorkspace();
  const record = verifiableLegacyRecord(projectId);
  const v1 = writeV1(root, projectId, project, [record]);

  const first = loadEditState(root, projectId, project, { reason: 'legacy-test' });
  assert.equal(first.migrated, true);
  assert.equal(first.state.revision, 8);
  assert.equal(first.state.authoritativeHash, authoritativeEditStateHash(project));
  assert.equal(first.state.legacyHistoryUnverifiable, false);

  const ledger = readLedger(root, projectId);
  assert.equal(ledger.entries.length, 1);
  assert.equal(ledger.entries[0].commandId, record.commandId);
  assert.equal(ledger.entries[0].fingerprint, record.fingerprint);

  const backupReport = JSON.parse(
    fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'legacy-migration-report.json'), 'utf8'),
  );
  const backup = fs.readFileSync(backupReport.backup.path);
  assert.ok(backup.equals(v1.bytes));
  assert.equal(backupReport.status, 'DONE');

  const sidecar = JSON.parse(fs.readFileSync(v1.file, 'utf8'));
  assert.equal(sidecar.schemaVersion, 'coframe.edit-state/v2');
  assert.equal(sidecar.revision, 8);

  loadEditState(root, projectId, project, { reason: 'legacy-test-rerun' });
  assert.equal(readLedger(root, projectId).entries.length, 1, 'rerun must not duplicate imports');

  const retry = { ...record, expectedRevision: 0 };
  const decision = resolveIdempotency({
    entries: readLedger(root, projectId).entries,
    command: retry,
    fingerprint: requestFingerprint(retry),
  });
  assert.equal(decision.kind, 'replay', JSON.stringify(decision));
});

test('unverifiable v1 records become non-replayable tombstones and gate new writes', () => {
  const { root, projectId, project } = createWorkspace();
  writeV1(root, projectId, project, [
    {
      commandId: 'legacy-cmd-1',
      idempotencyKey: 'legacy-idem-1',
      operationType: 'setVolume',
      revisionBefore: 7,
      revisionAfter: 8,
    },
  ]);
  const loaded = loadEditState(root, projectId, project, { reason: 'legacy-unverifiable' });
  assert.equal(loaded.state.legacyHistoryUnverifiable, true);
  assert.equal(loaded.state.recoveryUnverified, true);
  const entry = readLedger(root, projectId).entries[0];
  assert.equal(entry.fingerprint, null);
  assert.equal(entry.result, null);
  assert.equal(entry.legacyRecordUnverifiable, true);

  const retry = commandFor(projectId, {
    commandId: 'legacy-cmd-1',
    idempotencyKey: 'legacy-idem-1',
  });
  const decision = resolveIdempotency({
    entries: [entry],
    command: retry,
    fingerprint: requestFingerprint(retry),
  });
  assert.equal(decision.kind, 'conflict');
  assert.equal(decision.reason, 'legacy-record-unverifiable');
});

test('conflicting v1 identities block migration and preserve the original sidecar', () => {
  const { root, projectId, project } = createWorkspace();
  const first = verifiableLegacyRecord(projectId);
  const second = verifiableLegacyRecord(projectId, {
    command: { params: { itemId: 'clip-1', volumeDb: -12 } },
  });
  const v1 = writeV1(root, projectId, project, [first, second]);
  assert.throws(
    () => loadEditState(root, projectId, project, { reason: 'legacy-conflict' }),
    (error) => error instanceof EditStateError && error.code === 'MIGRATION_CONFLICT',
  );
  assert.ok(fs.readFileSync(v1.file).equals(v1.bytes), 'the v1 sidecar must remain unchanged');
  assert.equal(fs.existsSync(path.join(root, 'projects', projectId, 'coframe', 'idempotency.jsonl')), false);
  assert.equal(readStateFile(root, projectId).schemaVersion, 'coframe.edit-state/v1');
});

const FAULT_POINTS = [
  'migration-after-backup',
  'migration-after-marker',
  'migration-before-ledger',
  'migration-after-ledger',
  'migration-after-sidecar',
  'migration-before-final-marker',
  'migration-after-final-marker',
];

for (const point of FAULT_POINTS) {
  test(`real child exit at ${point} resumes migration without duplicates or loss`, () => {
    const { root, projectId, project } = createWorkspace();
    const record = verifiableLegacyRecord(projectId);
    writeV1(root, projectId, project, [record]);
    const projectFile = path.join(root, 'projects', projectId, 'project.json');
    const script = [
      `import fs from 'node:fs';`,
      `import { loadEditState } from ${JSON.stringify(STATE_MODULE)};`,
      "const [root,projectId,projectFile,point]=process.argv.slice(1);",
      "const project=JSON.parse(fs.readFileSync(projectFile,'utf8'));",
      "loadEditState(root,projectId,project,{reason:'fault',faultHook:(hit)=>{if(hit===point)process.exit(137);}});",
    ].join('');
    const crashed = spawnSync(
      process.execPath,
      ['-e', script, root, projectId, projectFile, point],
      { encoding: 'utf8' },
    );
    assert.equal(crashed.status, 137, crashed.stderr);

    const resumed = loadEditState(root, projectId, project, { reason: 'resume' });
    assert.equal(resumed.state.schemaVersion, 'coframe.edit-state/v2');
    assert.equal(resumed.state.revision, 8);
    assert.equal(readLedger(root, projectId).entries.length, 1);
    const report = JSON.parse(
      fs.readFileSync(path.join(root, 'projects', projectId, 'coframe', 'legacy-migration-report.json'), 'utf8'),
    );
    assert.equal(report.status, 'DONE');
    assert.ok(fs.existsSync(report.backup.path));
    assert.equal(fs.readFileSync(projectFile, 'utf8'), JSON.stringify(project, null, 2));
  });
}
