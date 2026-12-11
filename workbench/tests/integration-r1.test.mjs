/**
 * R00.2-R1 integration: the fixed reliability behaviours against the REAL
 * FreeCut action layer (built harness + real Chrome), in an isolated workspace.
 *
 * Covers:
 *  - content-based idempotency (same id/key, different params must be refused)
 *  - replay across two executor instances, returning the full EditResult/v1
 *  - an out-of-band project change landing while a command is running
 *  - damaged state failing closed before any edit is attempted
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES, RESULT_SCHEMA_VERSION } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { readLedger } from '../src/idempotency.mjs';
import { readOpLogStrict } from '../src/state-store.mjs';
import { createWorkspace, makeCommand, readProject } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const FREECUT_ROOT = process.env.COFRAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP = process.env.COFRAME_SKIP_INTEGRATION === '1';

function addClipCommand(projectId, overrides = {}) {
  return makeCommand({
    projectId,
    operationType: 'addClip',
    params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 60 },
    expectedRevision: 0,
    ...overrides,
  });
}

test('R1 reliability behaviours against the real action layer', { skip: SKIP ? 'COFRAME_SKIP_INTEGRATION=1' : false, timeout: 600_000 }, async (t) => {
  if (!fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))) {
    t.skip(`FreeCut harness not built at ${path.join(FREECUT_ROOT, 'dist')}`);
    return;
  }

  const { root, projectId } = createWorkspace({ projectId: 'r1-itest' });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({ workspaceRoot: root, freecutRoot: FREECUT_ROOT, bridge });

  try {
    // --- 1. a real addClip through the command layer -----------------------
    const add = addClipCommand(projectId);
    const applied = await executor.execute(add);
    assert.equal(applied.status, 'applied', applied.message);
    assert.equal(applied.revisionAfter, 1);
    assert.ok(applied.fingerprint, 'the result must carry the request fingerprint');
    assert.ok(applied.txnId, 'the result must carry the transaction id');

    // --- 2. same id + key, different params: must be refused ---------------
    const tampered = { ...add, params: { mediaId: 'm-video', startFrame: 0, sourceInFrame: 0, sourceOutFrame: 30 } };
    const conflict = await executor.execute(tampered);
    assert.equal(conflict.status, 'rejected');
    assert.equal(conflict.code, ERROR_CODES.DUPLICATE_COMMAND);
    assert.match(conflict.message, /command-id-content-mismatch/);
    assert.equal(executor.readState(projectId).revision, 1, 'a conflict must not change the revision');

    // --- 3. same content, different JSON key order: still a replay ---------
    const reordered = {
      idempotencyKey: add.idempotencyKey,
      params: { sourceOutFrame: 60, sourceInFrame: 0, startFrame: 0, mediaId: 'm-video' },
      operationType: add.operationType,
      projectId: add.projectId,
      expectedRevision: 0,
      source: add.source,
      commandId: add.commandId,
      schemaVersion: COMMAND_SCHEMA_VERSION,
    };
    const projectBeforeReplay = fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8');
    const replay = await executor.execute(reordered);
    assert.equal(replay.schemaVersion, 'coframe.edit-result-replay/v1', JSON.stringify(replay));
    assert.equal(replay.replay.marker, 'idempotent_replay');
    assert.equal(replay.replay.idempotentReplay, true);
    assert.equal(replay.result.schemaVersion, RESULT_SCHEMA_VERSION);
    assert.equal(replay.result.code, ERROR_CODES.OK);
    assert.equal(replay.result.revisionBefore, applied.revisionBefore);
    assert.equal(replay.result.revisionAfter, applied.revisionAfter);
    assert.deepEqual(replay.result.affected, applied.affected);
    assert.deepEqual(replay.result.verification, applied.verification);
    assert.equal(replay.replay.replayOf.commandId, add.commandId);
    assert.equal(
      fs.readFileSync(path.join(root, 'projects', projectId, 'project.json'), 'utf8'),
      projectBeforeReplay,
      'a replay must not touch the project document',
    );

    // --- 4. replay across a second executor instance -----------------------
    const second = new EditCommandExecutor({ workspaceRoot: root, freecutRoot: FREECUT_ROOT, bridge });
    const crossExecutor = await second.execute(add);
    assert.equal(crossExecutor.replay.marker, 'idempotent_replay');
    assert.equal(crossExecutor.result.revisionAfter, 1);
    assert.equal(executor.readState(projectId).revision, 1);

    // --- 5. out-of-band change while a command is running ------------------
    const projectPath = path.join(root, 'projects', projectId, 'project.json');
    const racing = new EditCommandExecutor({
      workspaceRoot: root,
      freecutRoot: FREECUT_ROOT,
      bridge,
      faultHook: (point) => {
        if (point !== 'before-precommit') return;
        // Simulate the browser saving a manual edit while the command runs.
        const doc = JSON.parse(fs.readFileSync(projectPath, 'utf8'));
        doc.timeline.masterBusDb = -6;
        doc.updatedAt = Date.now();
        fs.writeFileSync(projectPath, JSON.stringify(doc, null, 2));
      },
    });
    const volumeCommand = makeCommand({
      projectId,
      operationType: 'setVolume',
      params: { itemId: applied.affected.clipIds[0], volumeDb: -6 },
      expectedRevision: 1,
    });
    const raced = await racing.execute(volumeCommand);
    assert.equal(raced.status, 'rejected');
    assert.equal(raced.code, ERROR_CODES.CONCURRENT_MODIFICATION);
    const afterRace = JSON.parse(fs.readFileSync(projectPath, 'utf8'));
    assert.equal(afterRace.timeline.masterBusDb, -6, 'the manual edit must survive');
    const volumeStillZero = afterRace.timeline.items.find((item) => item.id === applied.affected.clipIds[0]).volume;
    assert.equal(volumeStillZero, 0, 'the refused command must not have been committed');

    // --- 6. the next command sees the manual edit as an external change ----
    const state = executor.readState(projectId);
    assert.equal(state.revision, 1, 'read-only state inspection must not advance revision');
    assert.equal(state.drift, true);
    assert.equal(state.requiresRecovery, true);
    assert.equal(state.externalChangeCount, 0);

    // --- 7. ledger and op log are consistent ------------------------------
    const ledger = readLedger(root, projectId);
    assert.equal(ledger.entries.length, 1);
    assert.equal(ledger.entries[0].commandId, add.commandId);
    assert.equal(ledger.entries[0].result.status, 'applied');
    const log = readOpLogStrict(root, projectId);
    assert.equal(log.corruptLines.length, 0);
    assert.equal(log.entries.filter((entry) => entry.type === 'command-applied').length, 1);

    // --- 8. damaged state blocks editing ----------------------------------
    const sidecar = path.join(root, 'projects', projectId, 'coframe', 'edit-state.json');
    const oplogFile = path.join(root, 'projects', projectId, 'coframe', 'oplog.jsonl');
    const original = fs.readFileSync(sidecar, 'utf8');
    const originalLog = fs.readFileSync(oplogFile, 'utf8');
    // Damage the sidecar AND the op log: with an intact log the layer recovers,
    // so blocking requires history that can no longer be verified.
    fs.writeFileSync(sidecar, '{ broken');
    fs.appendFileSync(oplogFile, 'corrupted-history-line\n');
    const blocked = await executor.execute(
      makeCommand({ projectId, operationType: 'setVolume', params: { itemId: applied.affected.clipIds[0], volumeDb: -3 }, expectedRevision: 2 }),
    );
    assert.equal(blocked.status, 'rejected');
    assert.ok([ERROR_CODES.STATE_CORRUPTED, ERROR_CODES.RECOVERY_FAILED].includes(blocked.code));
    assert.ok(fs.existsSync(sidecar), 'the damaged sidecar must be preserved');
    // restore for cleanliness of the temp workspace
    fs.writeFileSync(sidecar, original);
    fs.writeFileSync(oplogFile, originalLog);
    assert.equal(readProject(root, projectId).id, projectId);
  } finally {
    await bridge.close();
  }
});
