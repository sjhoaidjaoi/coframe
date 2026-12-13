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
  // R00.2.5-T02: one atomic transaction over the eight edit operations, plus
  // the human-only lock mutations that protect reviewed material from AI edits.
  'batchEdit',
  'lockItems',
  'unlockItems',
]);

/** Operations that may appear inside a batch (never a batch, never a lock). */
export const BATCHABLE_OPERATIONS = Object.freeze([
  'addClip',
  'moveClip',
  'splitClip',
  'trimClip',
  'removeClip',
  'setVolume',
  'addText',
  'addTransition',
]);

/** Hard ceiling for one batchEdit transaction (T02 contract). */
export const BATCH_MAX_OPERATIONS = 200;

/**
 * Forward reference from a later operation to a value an earlier operation
 * produced on the same in-memory timeline, e.g. `"@a1.clipIds.0"`.
 * Allowed fields: `clipIds` / `linkedClipIds` of the referenced operation's
 * `affected()` result.
 */
export const BATCH_REF_PATTERN = /^@([A-Za-z0-9._:-]{1,64})\.(clipIds|linkedClipIds)(?:\.([0-9]{1,3}))?$/;

/** Lock scopes the LockSet understands. */
export const LOCK_TYPES = Object.freeze(['item', 'range']);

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
  // R00.2.5-T02: batch and lock semantics.
  BATCH_INVALID: 'BATCH_INVALID',
  BATCH_TOO_LARGE: 'BATCH_TOO_LARGE',
  LOCKED_RANGE_CONFLICT: 'LOCKED_RANGE_CONFLICT',
  LOCK_SET_INVALID: 'LOCK_SET_INVALID',
  LOCK_NOT_FOUND: 'LOCK_NOT_FOUND',
  // The lock state is human-only. An AI caller cannot take, release or override
  // a lock, and cannot mint its own `force` authorization.
  LOCK_REQUIRES_HUMAN: 'LOCK_REQUIRES_HUMAN',
  LOCK_OVERRIDE_REQUIRES_HUMAN: 'LOCK_OVERRIDE_REQUIRES_HUMAN',
  // R00.2.5-T02-R1: authority comes from the trusted host entry, never from the
  // envelope. These codes are returned when a command's claimed identity does
  // not match the principal the host loaded, or when the owner grant is missing,
  // expired, bound to other content, or signed by another key.
  SOURCE_NOT_AUTHORIZED: 'SOURCE_NOT_AUTHORIZED',
  OWNER_GRANT_REQUIRED: 'OWNER_GRANT_REQUIRED',
  OWNER_GRANT_INVALID: 'OWNER_GRANT_INVALID',
  // R00.2.5-T02-R2: recovery is a separate, owner-only write. The AI entry and
  // any automation principal are refused outright (fail-closed), and a recovery
  // grant that is missing, expired, replayed, signed by another key, or bound to
  // a different workspace/project/plan is refused as invalid.
  RECOVERY_REQUIRES_OWNER: 'RECOVERY_REQUIRES_OWNER',
  RECOVERY_GRANT_INVALID: 'RECOVERY_GRANT_INVALID',
  // R00.2.5-T02-R2.1: the recovery plan itself cannot be described safely
  // (a key input is a link/non-regular file, or its real path cannot be
  // verified), the nonce could not be durably consumed, or a mandatory
  // recovery audit record could not be persisted. In every case the recovery
  // write must not start.
  RECOVERY_PLAN_UNSAFE: 'RECOVERY_PLAN_UNSAFE',
  RECOVERY_NONCE_UNRECORDED: 'RECOVERY_NONCE_UNRECORDED',
  RECOVERY_AUDIT_FAILED: 'RECOVERY_AUDIT_FAILED',
  // Recovery mutations already happened, but the final `succeeded` audit line
  // is not durable. Reported as a structured, non-PASS result, never as an
  // ordinary success.
  RECOVERY_COMPLETED_AUDIT_INCOMPLETE: 'RECOVERY_COMPLETED_AUDIT_INCOMPLETE',
  // `migrate` has no independent implementation yet; it must not be silently
  // mapped onto `recover`.
  MIGRATION_NOT_SUPPORTED: 'MIGRATION_NOT_SUPPORTED',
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

function collectBatchRefs(value, found) {
  if (typeof value === 'string') {
    if (BATCH_REF_PATTERN.test(value)) found.push(value);
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) collectBatchRefs(item, found);
    return;
  }
  if (isPlainObject(value)) {
    for (const item of Object.values(value)) collectBatchRefs(item, found);
  }
}

/**
 * Batch references (`@opId.clipIds.0`) are resolved at execution time, but the
 * per-operation normalizers check id syntax. Validation therefore runs on a copy
 * whose references are replaced by legal placeholder ids; the placeholders are
 * swapped back afterwards so the executed plan keeps the reference.
 */
function maskBatchRefs(params) {
  const replacements = new Map();
  let counter = 0;
  const walk = (value) => {
    if (typeof value === 'string') {
      if (!BATCH_REF_PATTERN.test(value)) return value;
      const placeholder = `batch-ref-${(counter += 1)}`;
      replacements.set(placeholder, value);
      return placeholder;
    }
    if (Array.isArray(value)) return value.map(walk);
    if (isPlainObject(value)) {
      const out = {};
      for (const [key, item] of Object.entries(value)) out[key] = walk(item);
      return out;
    }
    return value;
  };
  const restore = (value) => {
    if (typeof value === 'string') return replacements.get(value) ?? value;
    if (Array.isArray(value)) return value.map(restore);
    if (isPlainObject(value)) {
      const out = {};
      for (const [key, item] of Object.entries(value)) out[key] = restore(item);
      return out;
    }
    return value;
  };
  return { value: walk(params), restore };
}

/**
 * A batch is validated in full before anything runs: every operation is
 * normalized by the same per-operation rule set as a standalone command, ids are
 * unique, and forward references must point at an earlier operation. A nested
 * batch and an embedded lock mutation are refused here, not at execution time.
 */
function normalizeBatchEdit(params) {
  const batchId = requireString(params.batchId, 'params.batchId', ITEM_ID);
  if (!batchId.ok) return batchId;
  if (!Array.isArray(params.operations)) {
    return fail(ERROR_CODES.BATCH_INVALID, 'params.operations must be an array');
  }
  if (params.operations.length === 0) {
    return fail(ERROR_CODES.BATCH_INVALID, 'a batch needs at least one operation');
  }
  if (params.operations.length > BATCH_MAX_OPERATIONS) {
    return fail(
      ERROR_CODES.BATCH_TOO_LARGE,
      `a batch holds at most ${BATCH_MAX_OPERATIONS} operations (received ${params.operations.length})`,
    );
  }
  const seen = new Set();
  const operations = [];
  for (const [index, raw] of params.operations.entries()) {
    if (!isPlainObject(raw)) return fail(ERROR_CODES.BATCH_INVALID, `operations[${index}] must be an object`);
    const operationType = raw.operationType;
    if (typeof operationType !== 'string') {
      return fail(ERROR_CODES.BATCH_INVALID, `operations[${index}].operationType must be a string`);
    }
    if (operationType === 'batchEdit') {
      return fail(ERROR_CODES.BATCH_INVALID, 'batches cannot be nested');
    }
    if (operationType === 'lockItems' || operationType === 'unlockItems') {
      return fail(
        ERROR_CODES.LOCK_REQUIRES_HUMAN,
        `lock mutations are human-only commands and cannot be embedded in a batch (operations[${index}])`,
      );
    }
    if (!BATCHABLE_OPERATIONS.includes(operationType)) {
      return fail(
        ERROR_CODES.UNSUPPORTED_OPERATION,
        `operations[${index}].operationType "${operationType}" is not batchable (supported: ${BATCHABLE_OPERATIONS.join(', ')})`,
      );
    }
    let opId;
    if (raw.opId !== undefined) {
      const id = requireString(raw.opId, `operations[${index}].opId`, ITEM_ID);
      if (!id.ok) return id;
      opId = id.value;
    } else {
      opId = `op-${index + 1}`;
    }
    if (seen.has(opId)) return fail(ERROR_CODES.BATCH_INVALID, `duplicate operation id "${opId}"`);
    if (raw.params === undefined) {
      return fail(ERROR_CODES.BATCH_INVALID, `operations[${index}].params is required`);
    }
    const masked = maskBatchRefs(raw.params);
    const normalized = validateOperationParams(operationType, masked.value);
    if (!normalized.ok) {
      return {
        ok: false,
        code: normalized.code,
        message: `operations[${index}] (${operationType}): ${normalized.message}`,
      };
    }
    const value = masked.restore(normalized.value);
    const refs = [];
    collectBatchRefs(value, refs);
    for (const ref of refs) {
      const target = BATCH_REF_PATTERN.exec(ref)[1];
      if (!seen.has(target)) {
        return fail(
          ERROR_CODES.BATCH_INVALID,
          `operations[${index}] references "${ref}" but "${target}" is not an earlier operation of this batch`,
        );
      }
    }
    seen.add(opId);
    operations.push({ index, opId, operationType, params: value, references: [...new Set(refs)] });
  }
  return { ok: true, value: { batchId: batchId.value, operations } };
}

function normalizeLockItems(params) {
  if (!Array.isArray(params.items) || params.items.length === 0) {
    return fail(ERROR_CODES.LOCK_SET_INVALID, 'params.items must be a non-empty array');
  }
  if (params.items.length > 200) {
    return fail(ERROR_CODES.LOCK_SET_INVALID, 'a lock command may create at most 200 locks');
  }
  const items = [];
  const seen = new Set();
  for (const [index, raw] of params.items.entries()) {
    if (!isPlainObject(raw)) return fail(ERROR_CODES.LOCK_SET_INVALID, `params.items[${index}] must be an object`);
    let entry;
    if (raw.itemId !== undefined) {
      const id = requireString(raw.itemId, `params.items[${index}].itemId`, ITEM_ID);
      if (!id.ok) return id;
      entry = { itemId: id.value };
    } else {
      const trackId = requireString(raw.trackId, `params.items[${index}].trackId`, ITEM_ID);
      if (!trackId.ok) return trackId;
      if (!isInt(raw.startFrame) || raw.startFrame < 0) {
        return fail(
          ERROR_CODES.TIMELINE_RANGE_INVALID,
          `params.items[${index}].startFrame must be an integer >= 0`,
        );
      }
      if (!isInt(raw.endFrame) || raw.endFrame <= raw.startFrame) {
        return fail(
          ERROR_CODES.TIMELINE_RANGE_INVALID,
          `params.items[${index}].endFrame must be an integer greater than startFrame`,
        );
      }
      entry = { trackId: trackId.value, startFrame: raw.startFrame, endFrame: raw.endFrame };
    }
    const key = entry.itemId ?? `${entry.trackId}:${entry.startFrame}:${entry.endFrame}`;
    if (seen.has(key)) return fail(ERROR_CODES.LOCK_SET_INVALID, `duplicate lock target "${key}"`);
    seen.add(key);
    items.push(entry);
  }
  if (params.reason !== undefined && typeof params.reason !== 'string') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'params.reason must be a string when present');
  }
  return { ok: true, value: { items, reason: params.reason } };
}

function normalizeUnlockItems(params) {
  if (params.all === true) {
    if (params.lockIds !== undefined) {
      return fail(ERROR_CODES.COMMAND_INVALID, 'unlockItems accepts either all:true or params.lockIds, not both');
    }
    return { ok: true, value: { all: true, lockIds: [] } };
  }
  if (!Array.isArray(params.lockIds) || params.lockIds.length === 0) {
    return fail(ERROR_CODES.COMMAND_INVALID, 'unlockItems requires params.lockIds or all:true');
  }
  const lockIds = [];
  for (const value of params.lockIds) {
    const id = requireString(value, 'params.lockIds[]', ITEM_ID);
    if (!id.ok) return id;
    lockIds.push(id.value);
  }
  return { ok: true, value: { all: false, lockIds: [...new Set(lockIds)] } };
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
  batchEdit: normalizeBatchEdit,
  lockItems: normalizeLockItems,
  unlockItems: normalizeUnlockItems,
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
      `operationType "${raw.operationType}" is not part of R00.2.5 (supported: ${OPERATION_TYPES.join(', ')})`,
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
  if (raw.force !== undefined && typeof raw.force !== 'boolean') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'force must be a boolean when present');
  }
  if (raw.overrideReason !== undefined && typeof raw.overrideReason !== 'string') {
    return fail(ERROR_CODES.COMMAND_INVALID, 'overrideReason must be a string when present');
  }
  // A lock override is an explicit human authorization. An AI caller cannot mint
  // one by setting force=true: the override must name a human source and a reason.
  if (raw.force === true) {
    if (raw.source.kind !== 'human') {
      return fail(
        ERROR_CODES.LOCK_OVERRIDE_REQUIRES_HUMAN,
        `force=true requires source.kind "human" (received "${raw.source.kind}"); locks cannot be bypassed by an AI caller`,
      );
    }
    if (typeof raw.overrideReason !== 'string' || raw.overrideReason.trim().length === 0) {
      return fail(
        ERROR_CODES.LOCK_OVERRIDE_REQUIRES_HUMAN,
        'force=true requires a non-empty overrideReason recorded in the audit trail',
      );
    }
  }
  // The LockSet is human review state: only a human source may take or release a lock.
  if ((raw.operationType === 'lockItems' || raw.operationType === 'unlockItems') && raw.source.kind !== 'human') {
    return fail(
      ERROR_CODES.LOCK_REQUIRES_HUMAN,
      `${raw.operationType} is human-only (source.kind must be "human", received "${raw.source.kind}")`,
    );
  }

  const normalized = validateOperationParams(raw.operationType, raw.params);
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
      force: raw.force === true,
      overrideReason: raw.overrideReason,
      // R00.2.5-T02-R1: an owner-console grant rides with the command but is not
      // an edit parameter. It is dropped from the fingerprint (like source) and
      // verified by the trusted executor entry, never trusted here.
      ownerGrant: raw.ownerGrant,
    },
  };
}

/**
 * Validate and normalize the params of one operation. Shared by the standalone
 * command path and by batchEdit, so a batch can never accept a params shape that
 * a standalone command would refuse.
 */
export function validateOperationParams(operationType, params) {
  const normalizer = NORMALIZERS[operationType];
  if (!normalizer) {
    return fail(ERROR_CODES.UNSUPPORTED_OPERATION, `operationType "${operationType}" has no parameter contract`);
  }
  if (!isPlainObject(params)) return fail(ERROR_CODES.COMMAND_INVALID, 'params must be an object');
  return normalizer(params);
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
    // R00.2.5-T02: populated only when the command was refused by a human lock.
    lockConflicts: fields.lockConflicts ?? null,
    durationMs: fields.durationMs ?? null,
    executedAt: fields.executedAt ?? new Date().toISOString(),
  };
}
