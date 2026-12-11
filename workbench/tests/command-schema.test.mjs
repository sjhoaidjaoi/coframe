import assert from 'node:assert/strict';
import test from 'node:test';
import {
  COMMAND_SCHEMA_VERSION,
  ERROR_CODES,
  OPERATION_TYPES,
  RESULT_SCHEMA_VERSION,
  buildResult,
  validateCommand,
} from '../src/command-schema.mjs';

function base(overrides = {}) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: 'cmd-1',
    projectId: 'p1',
    expectedRevision: 4,
    operationType: 'addClip',
    params: { mediaId: 'm1', startFrame: 0 },
    source: { kind: 'human', actor: 'developer' },
    idempotencyKey: 'idem-1',
    ...overrides,
  };
}

test('the R00.2.4 six, the R00.2.5-T01 two and the R00.2.5-T02 three are supported', () => {
  assert.deepEqual(OPERATION_TYPES, [
    'addClip',
    'moveClip',
    'splitClip',
    'trimClip',
    'removeClip',
    'setVolume',
    'addText',
    'addTransition',
    'batchEdit',
    'lockItems',
    'unlockItems',
  ]);
});

test('a well-formed command is accepted and normalized', () => {
  const result = validateCommand(base());
  assert.equal(result.ok, true);
  assert.equal(result.command.params.linked, undefined);
  assert.equal(result.command.expectedRevision, 4);

  const move = validateCommand(base({ operationType: 'moveClip', params: { itemId: 'c1', startFrame: 30 } }));
  assert.equal(move.ok, true);
  assert.equal(move.command.params.linked, true);

  const trim = validateCommand(
    base({ operationType: 'trimClip', params: { itemId: 'c1', edge: 'start', change: 'shrink', frames: 10 } }),
  );
  assert.equal(trim.ok, true);
  assert.equal(trim.command.params.frames, 10);
});

test('schema version, operation type and envelope fields are enforced', () => {
  assert.equal(validateCommand(base({ schemaVersion: 'coframe.edit-command/v0' })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ operationType: 'addEffect' })).code, ERROR_CODES.UNSUPPORTED_OPERATION);
  assert.equal(validateCommand(base({ commandId: '' })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ projectId: '../etc' })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ expectedRevision: -1 })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ source: { kind: 'robot', actor: 'x' } })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ source: { kind: 'ai' } })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ idempotencyKey: undefined })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand('not an object').code, ERROR_CODES.COMMAND_INVALID);
});

test('addClip rejects a half-specified or empty source window', () => {
  const half = validateCommand(base({ params: { mediaId: 'm1', startFrame: 0, sourceInFrame: 5 } }));
  assert.equal(half.ok, false);
  assert.equal(half.code, ERROR_CODES.COMMAND_INVALID);

  const empty = validateCommand(base({ params: { mediaId: 'm1', startFrame: 0, sourceInFrame: 5, sourceOutFrame: 5 } }));
  assert.equal(empty.code, ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS);

  const negative = validateCommand(base({ params: { mediaId: 'm1', startFrame: -1 } }));
  assert.equal(negative.code, ERROR_CODES.TIMELINE_RANGE_INVALID);
});

test('trimClip requires explicit edge, change and a positive frame count', () => {
  assert.equal(
    validateCommand(base({ operationType: 'trimClip', params: { itemId: 'c1', edge: 'middle', change: 'shrink', frames: 1 } })).code,
    ERROR_CODES.COMMAND_INVALID,
  );
  assert.equal(
    validateCommand(base({ operationType: 'trimClip', params: { itemId: 'c1', edge: 'start', change: 'stretch', frames: 1 } })).code,
    ERROR_CODES.COMMAND_INVALID,
  );
  assert.equal(
    validateCommand(base({ operationType: 'trimClip', params: { itemId: 'c1', edge: 'start', change: 'shrink', frames: 0 } })).code,
    ERROR_CODES.TIMELINE_RANGE_INVALID,
  );
  assert.equal(
    validateCommand(base({ operationType: 'trimClip', params: { itemId: 'c1', edge: 'start', change: 'shrink', frames: -5 } })).code,
    ERROR_CODES.TIMELINE_RANGE_INVALID,
  );
});

test('removeClip accepts one id or a list and refuses neither', () => {
  assert.equal(validateCommand(base({ operationType: 'removeClip', params: {} })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(
    validateCommand(base({ operationType: 'removeClip', params: { itemIds: [] } })).code,
    ERROR_CODES.COMMAND_INVALID,
  );
  const both = validateCommand(
    base({ operationType: 'removeClip', params: { itemId: 'c1', itemIds: ['c1', 'c2'] } }),
  );
  assert.equal(both.ok, true);
  assert.deepEqual(both.command.params.itemIds, ['c1', 'c2']);
});

test('setVolume enforces the workbench gain range', () => {
  assert.equal(validateCommand(base({ operationType: 'setVolume', params: { itemId: 'c1', volumeDb: -61 } })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ operationType: 'setVolume', params: { itemId: 'c1', volumeDb: 13 } })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ operationType: 'setVolume', params: { itemId: 'c1', volumeDb: Number.NaN } })).code, ERROR_CODES.COMMAND_INVALID);
  assert.equal(validateCommand(base({ operationType: 'setVolume', params: { itemId: 'c1', volumeDb: -6.5 } })).ok, true);
});

test('result envelopes carry the contract fields', () => {
  const command = validateCommand(base()).command;
  const result = buildResult(command, {
    status: 'applied',
    code: ERROR_CODES.OK,
    revisionBefore: 4,
    revisionAfter: 5,
    affected: { clipIds: ['c1'], linkedClipIds: ['c1', 'c2'] },
    verification: { passed: true, checks: [{ name: 'x', passed: true }] },
    inverse: { operationType: 'removeClip', params: { itemIds: ['c1'] } },
  });
  assert.equal(result.schemaVersion, RESULT_SCHEMA_VERSION);
  assert.equal(result.commandId, 'cmd-1');
  assert.equal(result.revisionAfter, 5);
  assert.equal(result.affected.linkedClipIds.length, 2);
  assert.ok(result.executedAt);
});
