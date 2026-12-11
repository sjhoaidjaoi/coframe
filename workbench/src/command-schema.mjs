/**
 * CoFrame EditCommand/v1 wire contract.
 *
 * A command is a versioned, self-describing request to mutate the authoritative
 * timeline. It is validated in full *before* any workbench action runs, so a
 * malformed command can never reach the real edit layer.
 *
 * Semantics are deliberately explicit for machine authors (AI planners):
 * trim is expressed as edge + shrink/extend + positive frame count, never as a
 * signed delta with per-edge meaning.
 */

export const COMMAND_SCHEMA_VERSION = 'coframe.edit-command/v1';
export const RESULT_SCHEMA_VERSION = 'coframe.edit-result/v1';
// v2 stores the authoritative edit-state hash (`edit-state-hash.mjs`) instead of
// the lossy projection digest. v1 sidecars are migrated explicitly, never reset.
export const STATE_SCHEMA_VERSION = 'coframe.edit-state/v2';

export const OPERATION_TYPES = Object.freeze([
  'addClip',
  'moveClip',
  'splitClip',
  'trimClip',
  'removeClip',
  'setVolume',
  // R00.2.5-T01: real text and crossfade transition authoring through FreeCut.
  'addText',
  'addTransition',
]);

/** Upstream FreeCut TransitionType values supported by the edit layer. */
export const TRANSITION_TYPES = Object.freeze(['crossfade']);

/**
 * Built-in transition presentations that the FreeCut renderer resolves without a
 * custom registry. Anything outside this list is refused instead of being stored
 * as an object that would silently render as a plain cut.
 */
export const TRANSITION_PRESENTATIONS = Object.freeze([
  'fade',
  'wipe',
  'slide',
  'flip',
  'clockWipe',
  'iris',
  'dissolve',
]);

/** Text style values accepted by FreeCut's TextItem. */
export const TEXT_ALIGNS = Object.freeze(['left', 'center', 'right']);
export const TEXT_VERTICAL_ALIGNS = Object.freeze(['top', 'middle', 'bottom']);
export const TEXT_WEIGHTS = Object.freeze(['bold', 'semibold', 'medium']);

export const SOURCE_KINDS = Object.freeze(['human', 'ai', 'system']);

export const ERROR_CODES = Object.freeze({
  OK: 'OK',
  COMMAND_INVALID: 'COMMAND_INVALID',
  UNSUPPORTED_OPERATION: 'UNSUPPORTED_OPERATION',
  PROJECT_NOT_FOUND: 'PROJECT_NOT_FOUND',
  PROJECT_STATE_UNREADABLE: 'PROJECT_STATE_UNREADABLE',
  MEDIA_NOT_FOUND: 'MEDIA_NOT_FOUND',
  ITEM_NOT_FOUND: 'ITEM_NOT_FOUND',
  TRACK_NOT_FOUND: 'TRACK_NOT_FOUND',
  SOURCE_RANGE_OUT_OF_BOUNDS: 'SOURCE_RANGE_OUT_OF_BOUNDS',
  TIMELINE_RANGE_INVALID: 'TIMELINE_RANGE_INVALID',
  TRIM_CLAMPED: 'TRIM_CLAMPED',
  SPLIT_OUT_OF_RANGE: 'SPLIT_OUT_OF_RANGE',
  // R00.2.5-T01: text and transition authoring has its own precise failures so a
  // caller can tell a bad request from a missing upstream capability.
  TEXT_INVALID: 'TEXT_INVALID',
  TRANSITION_INVALID: 'TRANSITION_INVALID',
  TRANSITION_HANDLE_INSUFFICIENT: 'TRANSITION_HANDLE_INSUFFICIENT',
  TRANSITION_EXISTS: 'TRANSITION_EXISTS',
  REVISION_CONFLICT: 'REVISION_CONFLICT',
  DUPLICATE_COMMAND: 'DUPLICATE_COMMAND',
  // R00.2-R1: the id/key matched history but the command content could not be
  // proven identical, or the stored result is gone. Never re-execute silently.
  IDEMPOTENCY_HISTORY_UNVERIFIABLE: 'IDEMPOTENCY_HISTORY_UNVERIFIABLE',
  RECOVERY_REQUIRED: 'RECOVERY_REQUIRED',
  MIGRATION_REQUIRED: 'MIGRATION_REQUIRED',
  // R00.2-R1 directed repair (A02): legacy history sources disagree about the
  // revision. Migration stops instead of adopting the lower (or the higher) one.
  MIGRATION_CONFLICT: 'MIGRATION_CONFLICT',
  RECOVERY_CONFLICT: 'RECOVERY_CONFLICT',
  OWNER_REVIEW_REQUIRED: 'OWNER_REVIEW_REQUIRED',
  // R00.2-R1 directed repair (C01): the filesystem offers no atomic
  // create-if-absent primitive, so a project lock cannot be taken safely.
  LOCK_EXCLUSIVE_CREATE_UNSUPPORTED: 'LOCK_EXCLUSIVE_CREATE_UNSUPPORTED',
  // R00.2-R1: the document changed after it was read (manual browser save,
  // another process). The command is refused instead of overwriting the edit.
  CONCURRENT_MODIFICATION: 'CONCURRENT_MODIFICATION',
  LOCK_UNAVAILABLE: 'LOCK_UNAVAILABLE',
  LOCK_STATE_UNKNOWN: 'LOCK_STATE_UNKNOWN',
  LOCK_OWNER_HOST_UNKNOWN: 'LOCK_OWNER_HOST_UNKNOWN',
  STATE_CORRUPTED: 'STATE_CORRUPTED',
  RECOVERY_FAILED: 'RECOVERY_FAILED',
  JOURNAL_ERROR: 'JOURNAL_ERROR',
  JOURNAL_APPEND_CONFLICT: 'JOURNAL_APPEND_CONFLICT',
  JOURNAL_PRECONDITION_UNVERIFIABLE: 'JOURNAL_PRECONDITION_UNVERIFIABLE',
  JSONL_CORRUPTED: 'JSONL_CORRUPTED',
  JSONL_TORN_TAIL_UNVERIFIABLE: 'JSONL_TORN_TAIL_UNVERIFIABLE',
  APPLY_FAILED: 'APPLY_FAILED',
  VERIFICATION_FAILED: 'VERIFICATION_FAILED',
  WRITE_FAILED: 'WRITE_FAILED',
});

const ITEM_ID = /^[A-Za-z0-9._:-]{1,128}$/;
const COMMAND_ID = /^[A-Za-z0-9._:-]{1,128}$/;

function fail(code, message) {
  return { ok: false, code, message };
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function isInt(value) {
  return Number.isInteger(value);
}

function requireString(value, name, pattern) {
  if (typeof value !== 'string' || value.length === 0) {
    return { ok: false, code: ERROR_CODES.COMMAND_INVALID, message: `${name} must be a non-empty string` };
  }
  if (pattern && !pattern.test(value)) {
    return { ok: false, code: ERROR_CODES.COMMAND_INVALID, message: `${name} has an invalid format` };
  }
  return { ok: true, value };
}

function optionalBoolean(value, name) {
  if (value === undefined) return { ok: true, value: undefined };
  if (typeof value !== 'boolean') {
    return { ok: false, code: ERROR_CODES.COMMAND_INVALID, message: `${name} must be a boolean` };
  }
  return { ok: true, value };
}

function normalizeAddClip(params) {
  const mediaId = requireString(params.mediaId, 'params.mediaId', ITEM_ID);
  if (!mediaId.ok) return mediaId;
  if (!isInt(params.startFrame) || params.startFrame < 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.startFrame must be an integer >= 0');
  }
  if (params.trackId !== undefined) {
    const trackId = requireString(params.trackId, 'params.trackId', ITEM_ID);
    if (!trackId.ok) return trackId;
  }
  if (
    params.durationInFrames !== undefined &&
    (!isInt(params.durationInFrames) || params.durationInFrames <= 0)
  ) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.durationInFrames must be an integer > 0');
  }
  const hasIn = params.sourceInFrame !== undefined;
  const hasOut = params.sourceOutFrame !== undefined;
  if (hasIn !== hasOut) {
    return fail(
      ERROR_CODES.COMMAND_INVALID,
      'params.sourceInFrame and params.sourceOutFrame must be provided together',
    );
  }
  if (hasIn) {
    if (!isInt(params.sourceInFrame) || params.sourceInFrame < 0) {
      return fail(ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS, 'params.sourceInFrame must be an integer >= 0');
    }
    if (!isInt(params.sourceOutFrame) || params.sourceOutFrame <= params.sourceInFrame) {
      return fail(
        ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS,
        'params.sourceOutFrame must be an integer greater than params.sourceInFrame',
      );
    }
  }
  return {
    ok: true,
    value: {
      mediaId: mediaId.value,
      startFrame: params.startFrame,
      trackId: params.trackId,
      durationInFrames: params.durationInFrames,
      sourceInFrame: params.sourceInFrame,
      sourceOutFrame: params.sourceOutFrame,
    },
  };
}

function normalizeMoveClip(params) {
  const itemId = requireString(params.itemId, 'params.itemId', ITEM_ID);
  if (!itemId.ok) return itemId;
  if (!isInt(params.startFrame) || params.startFrame < 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.startFrame must be an integer >= 0');
  }
  if (params.trackId !== undefined) {
    const trackId = requireString(params.trackId, 'params.trackId', ITEM_ID);
    if (!trackId.ok) return trackId;
  }
  const linked = optionalBoolean(params.linked, 'params.linked');
  if (!linked.ok) return linked;
  return {
    ok: true,
    value: {
      itemId: itemId.value,
      startFrame: params.startFrame,
      trackId: params.trackId,
      linked: linked.value ?? true,
    },
  };
}

function normalizeSplitClip(params) {
  const itemId = requireString(params.itemId, 'params.itemId', ITEM_ID);
  if (!itemId.ok) return itemId;
  if (!isInt(params.frame) || params.frame < 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.frame must be an integer >= 0');
  }
  const linked = optionalBoolean(params.linked, 'params.linked');
  if (!linked.ok) return linked;
  return { ok: true, value: { itemId: itemId.value, frame: params.frame, linked: linked.value ?? true } };
}

function normalizeTrimClip(params) {
  const itemId = requireString(params.itemId, 'params.itemId', ITEM_ID);
  if (!itemId.ok) return itemId;
  if (params.edge !== 'start' && params.edge !== 'end') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'params.edge must be "start" or "end"');
  }
  if (params.change !== 'shrink' && params.change !== 'extend') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'params.change must be "shrink" or "extend"');
  }
  if (!isInt(params.frames) || params.frames <= 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.frames must be an integer > 0');
  }
  const linked = optionalBoolean(params.linked, 'params.linked');
  if (!linked.ok) return linked;
  return {
    ok: true,
    value: {
      itemId: itemId.value,
      edge: params.edge,
      change: params.change,
      frames: params.frames,
      linked: linked.value ?? true,
    },
  };
}

function normalizeRemoveClip(params) {
  const ids = [];
  if (params.itemId !== undefined) {
    const single = requireString(params.itemId, 'params.itemId', ITEM_ID);
    if (!single.ok) return single;
    ids.push(single.value);
  }
  if (params.itemIds !== undefined) {
    if (!Array.isArray(params.itemIds) || params.itemIds.length === 0) {
      return fail(ERROR_CODES.COMMAND_INVALID, 'params.itemIds must be a non-empty array');
    }
    for (const value of params.itemIds) {
      const id = requireString(value, 'params.itemIds[]', ITEM_ID);
      if (!id.ok) return id;
      ids.push(id.value);
    }
  }
  if (ids.length === 0) {
    return fail(ERROR_CODES.COMMAND_INVALID, 'removeClip requires params.itemId or params.itemIds');
  }
  const linked = optionalBoolean(params.linked, 'params.linked');
  if (!linked.ok) return linked;
  return { ok: true, value: { itemIds: [...new Set(ids)], linked: linked.value ?? true } };
}

function normalizeSetVolume(params) {
  const itemId = requireString(params.itemId, 'params.itemId', ITEM_ID);
  if (!itemId.ok) return itemId;
  const volume = params.volumeDb;
  if (typeof volume !== 'number' || !Number.isFinite(volume)) {
    return fail(ERROR_CODES.COMMAND_INVALID, 'params.volumeDb must be a finite number (dB)');
  }
  if (volume < -60 || volume > 12) {
    return fail(ERROR_CODES.COMMAND_INVALID, 'params.volumeDb must be within [-60, 12] dB');
  }
  return { ok: true, value: { itemId: itemId.value, volumeDb: volume } };
}

function normalizeAddText(params) {
  if (typeof params.text !== 'string' || params.text.trim().length === 0) {
    return fail(ERROR_CODES.TEXT_INVALID, 'params.text must be a non-empty string');
  }
  if (params.text.length > 2000) {
    return fail(ERROR_CODES.TEXT_INVALID, 'params.text must be at most 2000 characters');
  }
  if (!isInt(params.startFrame) || params.startFrame < 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.startFrame must be an integer >= 0');
  }
  if (!isInt(params.durationInFrames) || params.durationInFrames <= 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.durationInFrames must be an integer > 0');
  }
  if (params.trackId !== undefined) {
    const trackId = requireString(params.trackId, 'params.trackId', ITEM_ID);
    if (!trackId.ok) return trackId;
  }
  if (params.fontSize !== undefined && (typeof params.fontSize !== 'number' || !(params.fontSize > 0) || params.fontSize > 1000)) {
    return fail(ERROR_CODES.TEXT_INVALID, 'params.fontSize must be a number in (0, 1000]');
  }
  if (params.color !== undefined && !/^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/.test(params.color)) {
    return fail(ERROR_CODES.TEXT_INVALID, 'params.color must be #rrggbb or #rrggbbaa');
  }
  if (params.textAlign !== undefined && !TEXT_ALIGNS.includes(params.textAlign)) {
    return fail(ERROR_CODES.TEXT_INVALID, `params.textAlign must be one of ${TEXT_ALIGNS.join(', ')}`);
  }
  if (params.verticalAlign !== undefined && !TEXT_VERTICAL_ALIGNS.includes(params.verticalAlign)) {
    return fail(
      ERROR_CODES.TEXT_INVALID,
      `params.verticalAlign must be one of ${TEXT_VERTICAL_ALIGNS.join(', ')}`,
    );
  }
  if (params.fontWeight !== undefined && !TEXT_WEIGHTS.includes(params.fontWeight)) {
    return fail(ERROR_CODES.TEXT_INVALID, `params.fontWeight must be one of ${TEXT_WEIGHTS.join(', ')}`);
  }
  return {
    ok: true,
    value: {
      text: params.text,
      startFrame: params.startFrame,
      durationInFrames: params.durationInFrames,
      trackId: params.trackId,
      fontSize: params.fontSize,
      color: params.color,
      textAlign: params.textAlign,
      verticalAlign: params.verticalAlign,
      fontWeight: params.fontWeight,
    },
  };
}

function normalizeAddTransition(params) {
  const leftClipId = requireString(params.leftClipId, 'params.leftClipId', ITEM_ID);
  if (!leftClipId.ok) return leftClipId;
  const rightClipId = requireString(params.rightClipId, 'params.rightClipId', ITEM_ID);
  if (!rightClipId.ok) return rightClipId;
  if (leftClipId.value === rightClipId.value) {
    return fail(ERROR_CODES.TRANSITION_INVALID, 'leftClipId and rightClipId must be different clips');
  }
  if (!TRANSITION_TYPES.includes(params.type ?? 'crossfade')) {
    return fail(
      ERROR_CODES.TRANSITION_INVALID,
      `params.type must be one of ${TRANSITION_TYPES.join(', ')} (FreeCut only implements crossfade)`,
    );
  }
  if (!isInt(params.durationInFrames) || params.durationInFrames <= 0) {
    return fail(ERROR_CODES.TIMELINE_RANGE_INVALID, 'params.durationInFrames must be an integer > 0');
  }
  if (params.alignment !== undefined && (typeof params.alignment !== 'number' || params.alignment < 0 || params.alignment > 1)) {
    return fail(ERROR_CODES.TRANSITION_INVALID, 'params.alignment must be a number within [0, 1]');
  }
  if (params.presentation !== undefined && !TRANSITION_PRESENTATIONS.includes(params.presentation)) {
    return fail(
      ERROR_CODES.TRANSITION_INVALID,
      `params.presentation must be one of ${TRANSITION_PRESENTATIONS.join(', ')}`,
    );
  }
  return {
    ok: true,
    value: {
      leftClipId: leftClipId.value,
      rightClipId: rightClipId.value,
      type: params.type ?? 'crossfade',
      durationInFrames: params.durationInFrames,
      alignment: params.alignment ?? 0.5,
      presentation: params.presentation,
    },
  };
}

const NORMALIZERS = {
  addClip: normalizeAddClip,
  moveClip: normalizeMoveClip,
  splitClip: normalizeSplitClip,
  trimClip: normalizeTrimClip,
  removeClip: normalizeRemoveClip,
  setVolume: normalizeSetVolume,
  addText: normalizeAddText,
  addTransition: normalizeAddTransition,
};

/**
 * Validate and normalize an EditCommand/v1 envelope.
 * @returns {{ok: true, command: object} | {ok: false, code: string, message: string}}
 */
export function validateCommand(raw) {
  if (!isPlainObject(raw)) return fail(ERROR_CODES.COMMAND_INVALID, 'command must be a JSON object');
  if (raw.schemaVersion !== COMMAND_SCHEMA_VERSION) {
    return fail(
      ERROR_CODES.COMMAND_INVALID,
      `schemaVersion must be "${COMMAND_SCHEMA_VERSION}" (received ${JSON.stringify(raw.schemaVersion)})`,
    );
  }
  const commandId = requireString(raw.commandId, 'commandId', COMMAND_ID);
  if (!commandId.ok) return commandId;
  const projectId = requireString(raw.projectId, 'projectId', ITEM_ID);
  if (!projectId.ok) return projectId;
  if (!isInt(raw.expectedRevision) || raw.expectedRevision < 0) {
    return fail(ERROR_CODES.COMMAND_INVALID, 'expectedRevision must be an integer >= 0');
  }
  if (typeof raw.operationType !== 'string') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'operationType must be a string');
  }
  if (!OPERATION_TYPES.includes(raw.operationType)) {
    return fail(
      ERROR_CODES.UNSUPPORTED_OPERATION,
      `operationType "${raw.operationType}" is not part of R00.2.5-T01 (supported: ${OPERATION_TYPES.join(', ')})`,
    );
  }
  if (!isPlainObject(raw.params)) return fail(ERROR_CODES.COMMAND_INVALID, 'params must be an object');
  if (!isPlainObject(raw.source)) return fail(ERROR_CODES.COMMAND_INVALID, 'source must be an object');
  if (!SOURCE_KINDS.includes(raw.source.kind)) {
    return fail(ERROR_CODES.COMMAND_INVALID, `source.kind must be one of ${SOURCE_KINDS.join(', ')}`);
  }
  const actor = requireString(raw.source.actor, 'source.actor');
  if (!actor.ok) return actor;
  if (raw.source.tool !== undefined && typeof raw.source.tool !== 'string') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'source.tool must be a string when present');
  }
  const idempotencyKey = requireString(raw.idempotencyKey, 'idempotencyKey', COMMAND_ID);
  if (!idempotencyKey.ok) return idempotencyKey;
  if (raw.issuedAt !== undefined) {
    if (typeof raw.issuedAt !== 'string' || Number.isNaN(Date.parse(raw.issuedAt))) {
      return fail(ERROR_CODES.COMMAND_INVALID, 'issuedAt must be an ISO-8601 timestamp when present');
    }
  }
  if (raw.reason !== undefined && typeof raw.reason !== 'string') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'reason must be a string when present');
  }

  const normalized = NORMALIZERS[raw.operationType](raw.params);
  if (!normalized.ok) return normalized;

  return {
    ok: true,
    command: {
      schemaVersion: COMMAND_SCHEMA_VERSION,
      commandId: commandId.value,
      projectId: projectId.value,
      expectedRevision: raw.expectedRevision,
      operationType: raw.operationType,
      params: normalized.value,
      source: { kind: raw.source.kind, actor: actor.value, tool: raw.source.tool },
      idempotencyKey: idempotencyKey.value,
      issuedAt: raw.issuedAt,
      reason: raw.reason,
    },
  };
}

/** Build a well-formed result envelope. */
export function buildResult(command, fields) {
  return {
    schemaVersion: RESULT_SCHEMA_VERSION,
    commandId: command?.commandId ?? null,
    projectId: command?.projectId ?? null,
    operationType: command?.operationType ?? null,
    status: fields.status,
    code: fields.code,
    message: fields.message ?? '',
    revisionBefore: fields.revisionBefore ?? null,
    revisionAfter: fields.revisionAfter ?? null,
    idempotentReplay: fields.idempotentReplay ?? false,
    fingerprint: fields.fingerprint ?? null,
    fingerprintVersion: fields.fingerprintVersion ?? null,
    replayOf: fields.replayOf ?? null,
    txnId: fields.txnId ?? null,
    affected: fields.affected ?? { clipIds: [], linkedClipIds: [] },
    verification: fields.verification ?? { passed: false, checks: [] },
    inverse: fields.inverse ?? null,
    durationMs: fields.durationMs ?? null,
    executedAt: fields.executedAt ?? new Date().toISOString(),
  };
}
