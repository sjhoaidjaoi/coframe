/**
 * R00.2.5-T02-R1: the trusted human-authority boundary.
 *
 * The envelope is attacker-controlled. These tests prove that:
 *   - the AI/automation entry cannot obtain human authority by writing
 *     `source.kind="human"`, `force=true`, `overrideReason` or a fake grant;
 *   - the owner-console entry can, but only with a grant signed by the owner key
 *     over exactly that command content, and every such command is audited;
 *   - ordinary edits are unaffected.
 *
 * Like the other T02 suites these run against the real FreeCut action layer.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES, validateCommand } from '../src/command-schema.mjs';
import { EditCommandExecutor } from '../src/executor.mjs';
import { FreeCutBridge } from '../src/freecut-bridge.mjs';
import {
  createAiPrincipal,
  createOwnerPrincipal,
  generateOwnerKey,
  signOwnerCommand,
} from '../src/principal.mjs';
import { readStateFile, createWorkspace } from './helpers/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const FREECUT_ROOT = process.env.COFRAAME_FREECUT_ROOT ?? path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const SKIP =
  process.env.COFRAAME_SKIP_INTEGRATION === '1' || !fs.existsSync(path.join(FREECUT_ROOT, 'dist', 'headless.html'));

const PROJECT_ID = 'p1';
const VIDEO = 'm-video';
const AI = { kind: 'ai', actor: 'forged-ai', tool: 'node:test' };
const HUMAN = { kind: 'human', actor: 'owner', tool: 'node:test' };

const OWNER = createOwnerPrincipal({ actor: 'owner', key: generateOwnerKey() });
/** A second key that belongs to somebody else: same claim, different authority. */
const STRANGER = createOwnerPrincipal({ actor: 'owner', key: generateOwnerKey() });

function envelope({ commandId, operationType, params, expectedRevision, source, force, overrideReason, ownerGrant }) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId,
    projectId: PROJECT_ID,
    expectedRevision,
    operationType,
    params,
    source: source ?? AI,
    idempotencyKey: commandId,
    ...(force === undefined ? {} : { force }),
    ...(overrideReason === undefined ? {} : { overrideReason }),
    ...(ownerGrant === undefined ? {} : { ownerGrant }),
  };
}

/**
 * Sign exactly the normalized command the executor will run (the owner console
 * does the same), so the grant covers executed semantics rather than the looser
 * pre-normalization shape.
 */
function signed(command, principal = OWNER, options) {
  const validated = validateCommand(command);
  assert.equal(validated.ok, true, JSON.stringify(validated));
  return signOwnerCommand(validated.command, principal, options);
}

async function withExecutor(channel, body) {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: FREECUT_ROOT,
    bridge,
    principal: channel === 'owner' ? OWNER : createAiPrincipal({ actor: 'attacker' }),
  });
  try {
    return await body({ ws, executor });
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
}

async function seed(executor) {
  const result = await executor.execute(
    envelope({
      commandId: 'seed-a',
      operationType: 'addClip',
      params: { mediaId: VIDEO, startFrame: 0, sourceInFrame: 0, sourceOutFrame: 179 },
      expectedRevision: 0,
    }),
  );
  assert.equal(result.status, 'applied', JSON.stringify(result));
  return result.affected.clipIds[0];
}

test('T02-R1: AI entry forging source.kind=human cannot take a lock', { skip: SKIP }, async () => {
  await withExecutor('ai', async ({ ws, executor }) => {
    const clipId = await seed(executor);
    const result = await executor.execute(
      envelope({
        commandId: 'forge-lock',
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }] },
        expectedRevision: 1,
        source: HUMAN,
      }),
    );
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.SOURCE_NOT_AUTHORIZED);
    const state = readStateFile(ws.root, PROJECT_ID);
    assert.equal(state.revision, 1, 'a refused authority claim must not bump the revision');
    assert.deepEqual(state.locks.entries, []);
  });
});

test('T02-R1: AI entry forging a human identity with force=true cannot override', { skip: SKIP }, async () => {
  await withExecutor('owner', async (ownerWs) => {
    // Lock through the real owner console, then attack the same project from the
    // AI entry with a payload that claims to be the owner.
    const clipId = await seed(ownerWs.executor);
    const lock = await ownerWs.executor.execute(
      signed(
        envelope({
          commandId: 'owner-lock',
          operationType: 'lockItems',
          params: { items: [{ itemId: clipId }] },
          expectedRevision: 1,
          source: HUMAN,
        }),
        OWNER,
      ),
    );
    assert.equal(lock.status, 'applied', JSON.stringify(lock));

    const aiBridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
    const aiExecutor = new EditCommandExecutor({
      workspaceRoot: ownerWs.ws.root,
      freecutRoot: FREECUT_ROOT,
      bridge: aiBridge,
      principal: createAiPrincipal({ actor: 'attacker' }),
    });
    try {
      const result = await aiExecutor.execute(
        envelope({
          commandId: 'forge-force',
          operationType: 'removeClip',
          params: { itemIds: [clipId] },
          expectedRevision: 2,
          source: HUMAN,
          force: true,
          overrideReason: 'I am the owner, trust me',
        }),
      );
      assert.equal(result.status, 'rejected', JSON.stringify(result));
      assert.equal(result.code, ERROR_CODES.SOURCE_NOT_AUTHORIZED);
      assert.equal(readStateFile(ownerWs.ws.root, PROJECT_ID).revision, 2);
      assert.equal(readStateFile(ownerWs.ws.root, PROJECT_ID).locks.entries.length, 1);
    } finally {
      await aiBridge.close?.();
    }
  });
});

test('T02-R1: AI entry cannot release a lock by claiming a human actor', { skip: SKIP }, async () => {
  await withExecutor('owner', async ({ ws, executor }) => {
    const clipId = await seed(executor);
    const lock = await executor.execute(
      signed(
        envelope({
          commandId: 'owner-lock',
          operationType: 'lockItems',
          params: { items: [{ itemId: clipId }] },
          expectedRevision: 1,
          source: HUMAN,
        }),
        OWNER,
      ),
    );
    assert.equal(lock.status, 'applied', JSON.stringify(lock));
    const lockId = readStateFile(ws.root, PROJECT_ID).locks.entries[0].lockId;

    const aiBridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
    const aiExecutor = new EditCommandExecutor({
      workspaceRoot: ws.root,
      freecutRoot: FREECUT_ROOT,
      bridge: aiBridge,
      principal: createAiPrincipal({ actor: 'attacker' }),
    });
    try {
      const result = await aiExecutor.execute(
        envelope({
          commandId: 'forge-unlock',
          operationType: 'unlockItems',
          params: { lockIds: [lockId] },
          expectedRevision: 2,
          source: { kind: 'human', actor: 'owner', tool: 'forged' },
        }),
      );
      assert.equal(result.code, ERROR_CODES.SOURCE_NOT_AUTHORIZED, JSON.stringify(result));
      assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 1);
    } finally {
      await aiBridge.close?.();
    }
  });
});

test('T02-R1: a fabricated ownerGrant from another key is refused', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: FREECUT_ROOT,
    bridge,
    principal: OWNER,
  });
  try {
    const clipId = await seed(executor);
    // The attacker copies a well-formed grant, but signs it with their own key
    // and presents it to a host that loaded the real owner key.
    const forged = signed(
      envelope({
        commandId: 'forged-grant',
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }] },
        expectedRevision: 1,
        source: HUMAN,
      }),
      STRANGER,
    );
    const result = await executor.execute(forged);
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.OWNER_GRANT_INVALID);
    assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 0);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('T02-R1: an owner-channel command without a signed grant is refused', { skip: SKIP }, async () => {
  await withExecutor('owner', async ({ ws, executor }) => {
    const clipId = await seed(executor);
    const result = await executor.execute(
      envelope({
        commandId: 'no-grant',
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }] },
        expectedRevision: 1,
        source: HUMAN,
      }),
    );
    assert.equal(result.status, 'rejected', JSON.stringify(result));
    assert.equal(result.code, ERROR_CODES.OWNER_GRANT_REQUIRED);
    assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 0);
  });
});

test('T02-R1: a grant bound to other content or past its expiry is refused', { skip: SKIP }, async () => {
  const ws = createWorkspace({ projectId: PROJECT_ID });
  const bridge = await FreeCutBridge.open({ freecutRoot: FREECUT_ROOT });
  const executor = new EditCommandExecutor({
    workspaceRoot: ws.root,
    freecutRoot: FREECUT_ROOT,
    bridge,
    principal: OWNER,
  });
  try {
    const clipId = await seed(executor);
    const bound = signed(
      envelope({
        commandId: 'bound-grant',
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }] },
        expectedRevision: 1,
        source: HUMAN,
      }),
      OWNER,
    );
    // Tamper with the payload after signing: the grant no longer covers it.
    const tampered = { ...bound, params: { items: [{ itemId: clipId }, { trackId: 'track-v1', startFrame: 0, endFrame: 10 }] } };
    const tamperedResult = await executor.execute(tampered);
    assert.equal(tamperedResult.code, ERROR_CODES.OWNER_GRANT_INVALID, JSON.stringify(tamperedResult));

    // A grant issued long ago is stale even though its signature is valid.
    const expired = signed(
      envelope({
        commandId: 'expired-grant',
        operationType: 'lockItems',
        params: { items: [{ itemId: clipId }] },
        expectedRevision: 1,
        source: HUMAN,
      }),
      OWNER,
      { now: Date.now() - 10 * 60_000, ttlMs: 60_000 },
    );
    const expiredResult = await executor.execute(expired);
    assert.equal(expiredResult.code, ERROR_CODES.OWNER_GRANT_INVALID, JSON.stringify(expiredResult));
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, 1);
    assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 0);
  } finally {
    await bridge.close?.();
    fs.rmSync(ws.root, { recursive: true, force: true });
  }
});

test('T02-R1: the owner console locks and unlocks, and every command is audited', { skip: SKIP }, async () => {
  await withExecutor('owner', async ({ ws, executor }) => {
    const clipId = await seed(executor);
    const lock = await executor.execute(
      signed(
        envelope({
          commandId: 'owner-lock',
          operationType: 'lockItems',
          params: { items: [{ itemId: clipId }], note: 'owner likes this shot' },
          expectedRevision: 1,
          source: HUMAN,
        }),
        OWNER,
      ),
    );
    assert.equal(lock.status, 'applied', JSON.stringify(lock));
    const lockId = readStateFile(ws.root, PROJECT_ID).locks.entries[0].lockId;

    const unlock = await executor.execute(
      signed(
        envelope({
          commandId: 'owner-unlock',
          operationType: 'unlockItems',
          params: { lockIds: [lockId] },
          expectedRevision: 2,
          source: HUMAN,
        }),
        OWNER,
      ),
    );
    assert.equal(unlock.status, 'applied', JSON.stringify(unlock));
    assert.deepEqual(readStateFile(ws.root, PROJECT_ID).locks.entries, []);

    const auditFile = path.join(ws.root, 'projects', PROJECT_ID, 'coframe', 'owner-authorizations.jsonl');
    const lines = fs.readFileSync(auditFile, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(lines.length, 2, JSON.stringify(lines));
    assert.deepEqual(
      lines.map((entry) => entry.commandId),
      ['owner-lock', 'owner-unlock'],
    );
    for (const entry of lines) {
      assert.equal(entry.channel, 'owner');
      assert.equal(entry.actor, 'owner');
      assert.equal(entry.keyId, OWNER.keyId);
      assert.equal(entry.schemaVersion, 'coframe.owner-authorization/v1');
    }
  });
});

test('T02-R1: ordinary AI edits still work, and a lock inside a batch is refused whole', { skip: SKIP }, async () => {
  await withExecutor('ai', async ({ ws, executor }) => {
    const clipId = await seed(executor);
    const move = await executor.execute(
      envelope({
        commandId: 'plain-move',
        operationType: 'moveClip',
        params: { itemId: clipId, startFrame: 120 },
        expectedRevision: 1,
      }),
    );
    assert.equal(move.status, 'applied', JSON.stringify(move));

    const batch = await executor.execute(
      envelope({
        commandId: 'batch-with-lock',
        operationType: 'batchEdit',
        params: {
          batchId: 'batch-with-lock',
          operations: [{ operationType: 'lockItems', params: { items: [{ itemId: clipId }] } }],
        },
        expectedRevision: 2,
        source: { kind: 'ai', actor: 'attacker', tool: 'node:test' },
      }),
    );
    assert.equal(batch.status, 'rejected', JSON.stringify(batch));
    assert.equal(batch.code, ERROR_CODES.LOCK_REQUIRES_HUMAN);
    assert.equal(readStateFile(ws.root, PROJECT_ID).revision, 2);
    assert.equal(readStateFile(ws.root, PROJECT_ID).locks.entries.length, 0);
  });
});
