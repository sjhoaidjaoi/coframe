/**
 * R00.2.5-T02-R1: real independent-process crash, recovery, lock persistence
 * and replay evidence.
 *
 * Every step below runs in its OWN `node` process through the real CLIs:
 *   1. a batch enters the transaction (journal prepared) and the child process
 *      DIES with `--fault-at after-journal --fault-mode exit` (exit code 137),
 *   2. a fresh `coframe-recover.mjs diagnose` reports the prepared transaction,
 *   3. the AI entry (`coframe-edit.mjs recover|migrate`) is refused and writes
 *      nothing,
 *   4. a fresh `coframe-owner-console.mjs recover` (owner-signed single-use
 *      grant) restores a complete committed state,
 *   5. retrying the same batch in another fresh process replays idempotently,
 *   6. the owner console binds a real human identity and locks a clip,
 *   7. a fresh process reads the persisted LockSet back,
 *   8. an AI-principal process is refused on the locked clip, and a forged
 *      human unlock payload is refused too.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';
import { createWorkspace, readStateFile } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const FREECUT_ROOT = process.env.COFRAAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const EDIT = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-edit.mjs');
const RECOVER = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-recover.mjs');
const CONSOLE = path.join(REPO_ROOT, 'workbench', 'bin', 'coframe-owner-console.mjs');
const SKIP =
  process.env.COFRAAME_SKIP_ACTION_TESTS === '1' || !fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'))
    ? 'FreeCut build-master headless bundle is not available'
    : false;

const PROJECT_ID = 'p1';
const VIDEO = 'm-video';

function node(args) {
  const result = spawnSync(process.execPath, args, {
    encoding: 'utf8',
    timeout: 300_000,
    env: { ...process.env, COFRAME_FAULT_AT: '', COFRAME_FAULT_MODE: '' },
  });
  return {
    status: result.status,
    signal: result.signal,
    stdout: result.stdout ?? '',
    stderr: result.stderr ?? '',
  };
}

function command({ commandId, operationType, params, expectedRevision, source, idempotencyKey }) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: source ?? { kind: 'ai', actor: 'r00.2.5-t02-r1-real-process', tool: 'node:test' },
    idempotencyKey: idempotencyKey ?? commandId,
  };
}

async function seedProject(executor) {
  const ids = {};
  let revision = 0;
  for (const [key, startFrame] of [['A', 0], ['B', 179], ['C', 358]]) {
    const result = await executor.execute(
      command({
        commandId: `seed-${key}`,
        expectedRevision: revision,
        operationType: 'addClip',
        params: { mediaId: VIDEO, startFrame, sourceInFrame: 60, sourceOutFrame: 239 },
      }),
    );
    assert.equal(result.status, 'applied', `seed ${key}: ${JSON.stringify(result)}`);
    ids[key] = result.affected.clipIds[0];
    revision += 1;
  }
  return { ids, revision };
}

test('R00.2.5-T02-R1: a real child process death mid-transaction recovers in a fresh process', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const cmdFile = path.join(ws.root, 'cmd-crash.json');
  const diagFile = path.join(ws.root, 'recover-diagnose.json');
  const stateDir = path.join(ws.root, 'projects', PROJECT_ID, 'coframe');
  const keyFile = path.join(os.tmpdir(), `coframe-owner-${Date.now()}-${process.pid}.key`);
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  try {
    const executor = new EditCommandExecutor({ workspaceRoot: ws.root, freecutRoot: FREECUT_ROOT, bridge });
    const { ids, revision } = await seedProject(executor);
    await executor.close();
    await bridge.close?.();

    const batchCommand = command({
      commandId: 'batch-real-crash',
      expectedRevision: revision,
      operationType: 'batchEdit',
      params: {
        batchId: 'batch-real-crash',
        operations: [
          { opId: 'add-text', operationType: 'addText', params: { text: '河北师范大学', startFrame: 10, durationInFrames: 90 } },
          { opId: 'vol-a', operationType: 'setVolume', params: { itemId: ids.A, volumeDb: -6 } },
          { opId: 'x-fade', operationType: 'addTransition', params: { leftClipId: ids.A, rightClipId: ids.B, type: 'crossfade', durationInFrames: 15 } },
        ],
      },
    });
    fs.writeFileSync(cmdFile, JSON.stringify(batchCommand, null, 2));

    // 1-3. The batch enters the transaction, then the child process really dies.
    const crash = node([
      EDIT, 'apply',
      '--workspace', ws.root,
      '--command', cmdFile,
      '--fault-at', 'after-journal',
      '--fault-mode', 'exit',
    ]);
    assert.equal(crash.signal, null, `child must exit on its own: ${JSON.stringify(crash)}`);
    assert.equal(crash.status, 137, `real process death must report 137: ${JSON.stringify(crash)}`);
    assert.match(crash.stderr, /FAULT_INJECTED:after-journal/);

    const midState = readStateFile(ws.root, PROJECT_ID);
    assert.equal(midState.revision, revision, 'the dead process committed nothing');
    assert.equal(
      toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project).clips.filter((clip) => clip.kind === 'text').length,
      0,
      'no partial timeline edit survived the process death',
    );
    const journalDir = path.join(stateDir, 'journal');
    const batchJournals = fs
      .readdirSync(journalDir)
      .map((name) => path.join(journalDir, name))
      .map((file) => ({ file, record: JSON.parse(fs.readFileSync(file, 'utf8')) }))
      .filter((entry) => entry.record.commandId === 'batch-real-crash');
    assert.equal(batchJournals.length, 1, 'exactly one prepared transaction exists for the batch');
    assert.equal(batchJournals[0].record.state, 'prepared');
    assert.equal(batchJournals[0].record.revisionBefore, revision);

    // 4. A fresh read-only process diagnoses the prepared transaction.
    const diagnose = node([RECOVER, 'diagnose', '--workspace', ws.root, '--project', PROJECT_ID, '--json', diagFile]);
    assert.equal(diagnose.status, 2, `diagnose must report a pending recovery: ${JSON.stringify(diagnose)}`);
    assert.ok(fs.existsSync(diagFile));
    const diagnosis = JSON.parse(fs.readFileSync(diagFile, 'utf8'));
    const diagnosisText = JSON.stringify(diagnosis);
    assert.match(diagnosisText, /batch-real-crash|journal/i);

    // 4b. R00.2.5-T02-R2: the AI entry must fail closed. `recover` and `migrate`
    // are owner-only writes; the AI CLI refuses both before touching any file.
    const journalBefore = fs.readFileSync(batchJournals[0].file, 'utf8');
    const aiRecover = node([
      EDIT, 'recover',
      '--workspace', ws.root,
      '--project', PROJECT_ID,
      '--operator', 'owner',
      '--reason', 'AI must not recover',
      '--owner-confirm', 'RESTORE-VERIFIED-HISTORY',
    ]);
    assert.equal(aiRecover.status, 2, `AI recover must be refused: ${JSON.stringify(aiRecover)}`);
    assert.match(aiRecover.stdout, /RECOVERY_REQUIRES_OWNER/);
    const aiMigrate = node([
      EDIT, 'migrate',
      '--workspace', ws.root,
      '--project', PROJECT_ID,
      '--operator', 'owner',
      '--reason', 'AI must not migrate',
    ]);
    assert.equal(aiMigrate.status, 2, `AI migrate must be refused: ${JSON.stringify(aiMigrate)}`);
    assert.match(aiMigrate.stdout, /MIGRATION_NOT_SUPPORTED/);
    assert.equal(fs.readFileSync(batchJournals[0].file, 'utf8'), journalBefore, 'a refused recovery wrote no journal');
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision, 'a refused recovery changed no revision');

    // 5. A fresh owner process signs a single-use grant over the live plan and
    // recovers the whole transaction.
    const initKey = node([CONSOLE, 'init-key', '--key', keyFile]);
    assert.equal(initKey.status, 0, `init-key failed: ${JSON.stringify(initKey)}`);
    const recover = node([
      CONSOLE, 'recover',
      '--workspace', ws.root,
      '--project', PROJECT_ID,
      '--operator', 'owner',
      '--reason', 'T02-R2 real process crash recovery',
      '--key', keyFile,
    ]);
    assert.equal(recover.status, 0, `recover failed: ${JSON.stringify(recover)}`);
    const recoveredState = readStateFile(ws.root, PROJECT_ID);
    assert.equal(recoveredState.revision, revision + 1, 'the recovered transaction is a complete commit');
    const recoveredTimeline = toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project);
    assert.equal(recoveredTimeline.clips.filter((clip) => clip.kind === 'text').length, 1);
    assert.equal(recoveredTimeline.clips.find((clip) => clip.id === ids.A).volumeDb, -6);
    assert.equal(recoveredTimeline.transitions.length, 1);
    const recoveredJournal = JSON.parse(fs.readFileSync(batchJournals[0].file, 'utf8'));
    assert.notEqual(recoveredJournal.state, 'prepared', 'recovery retired the prepared journal');
    assert.equal(recoveredJournal.revisionAfter, revision + 1);
    assert.ok(fs.existsSync(path.join(stateDir, 'recovery-audit.jsonl')), 'recovery audit was appended');
    assert.ok(fs.existsSync(path.join(stateDir, 'recovery-nonces.jsonl')), 'grant nonce was consumed');

    // 6. Retrying the same batch in a fresh process is an idempotent replay.
    const retry = node([EDIT, 'apply', '--workspace', ws.root, '--command', cmdFile]);
    assert.equal(retry.status, 0, `replay must succeed: ${JSON.stringify(retry)}`);
    assert.match(retry.stdout, /idempotent_replay/);
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, revision + 1, 'the replay did not commit twice');
    assert.equal(
      toTimelineV1(loadProjectDocument(ws.root, PROJECT_ID).project).clips.filter((clip) => clip.kind === 'text').length,
      1,
      'no duplicated text after the replay',
    );

    // 7. The trusted owner console locks a clip in its own process (the key was
    // created for the recovery step above).
    const lockFile = path.join(ws.root, 'cmd-owner-lock.json');
    fs.writeFileSync(
      lockFile,
      JSON.stringify(
        command({
          commandId: 'owner-lock-a',
          expectedRevision: revision + 1,
          operationType: 'lockItems',
          params: { items: [{ itemId: ids.A }], reason: 'T02-R1 owner lock evidence' },
          source: { kind: 'human', actor: 'owner', tool: 'coframe-owner-console.mjs' },
        }),
        null,
        2,
      ),
    );
    const lock = node([
      CONSOLE, 'apply',
      '--workspace', ws.root,
      '--command', lockFile,
      '--operator', 'owner',
      '--reason', 'T02-R1 owner lock evidence',
      '--key', keyFile,
    ]);
    assert.equal(lock.status, 0, `owner lock failed: ${JSON.stringify(lock)}`);

    // 8. A fresh process reads the persisted LockSet back from disk.
    const readerScript =
      "const fs=require('node:fs');const state=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));" +
      "console.log(JSON.stringify({locks:(state.locks&&state.locks.entries)||[],revision:state.revision}));";
    const statePath = path.join(stateDir, 'edit-state.json');
    const stateRead = node(['-e', readerScript, statePath]);
    assert.equal(stateRead.status, 0, `lock set read failed: ${JSON.stringify(stateRead)}`);
    const state = JSON.parse(stateRead.stdout);
    const locks = state.locks;
    assert.equal(locks.length, 1, `the lock survived the process restart: ${JSON.stringify(state)}`);
    assert.equal(state.revision, revision + 2);
    const lockId = locks[0].lockId ?? locks[0].id;
    fs.writeFileSync(path.join(ws.root, 'lock-id.txt'), lockId);

    // 9. An AI process is refused on the locked clip.
    const aiEditFile = path.join(ws.root, 'cmd-ai-edit.json');
    fs.writeFileSync(
      aiEditFile,
      JSON.stringify(
        command({
          commandId: 'ai-edit-locked-a',
          expectedRevision: revision + 2,
          operationType: 'setVolume',
          params: { itemId: ids.A, volumeDb: -12 },
        }),
        null,
        2,
      ),
    );
    const aiEdit = node([EDIT, 'apply', '--workspace', ws.root, '--command', aiEditFile]);
    assert.equal(aiEdit.status, 2, `the AI edit must be refused: ${JSON.stringify(aiEdit)}`);
    assert.match(aiEdit.stdout, /LOCKED/);

    // 10. Forging a human unlock through the AI CLI is refused, and the lock stays.
    const forgeFile = path.join(ws.root, 'cmd-forged-unlock.json');
    fs.writeFileSync(
      forgeFile,
      JSON.stringify(
        command({
          commandId: 'forged-unlock',
          expectedRevision: revision + 2,
          operationType: 'unlockItems',
          params: { lockIds: [lockId] },
          source: { kind: 'human', actor: 'owner', tool: 'forged' },
        }),
        null,
        2,
      ),
    );
    const forged = node([EDIT, 'apply', '--workspace', ws.root, '--command', forgeFile]);
    assert.equal(forged.status, 2, `the forged unlock must be refused: ${JSON.stringify(forged)}`);
    assert.match(forged.stdout, /SOURCE_NOT_AUTHORIZED|LOCK_REQUIRES_HUMAN|OWNER_GRANT_REQUIRED/);
    const afterForge = node(['-e', readerScript, statePath]);
    const afterForgeState = JSON.parse(afterForge.stdout);
    const afterForgeLocks = afterForgeState.locks;
    assert.equal(afterForgeLocks.length, 1, 'the forged unlock left the lock in place');
    assert.equal(afterForgeState.revision, revision + 2, 'the lock command moved the revision exactly once');
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
    fs.rmSync(keyFile, { force: true });
  }
});
