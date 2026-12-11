/**
 * Request fingerprinting and the durable idempotency ledger (R00.2-R1).
 *
 * R00.2.4 decided "same work" by comparing only commandId + idempotencyKey +
 * operationType. An independent review reproduced that a command with the same
 * id and key but *different params* was treated as a replay, so a real edit was
 * silently swallowed. That is fixed here:
 *
 * - The fingerprint is a digest of the NORMALIZED command content
 *   (schemaVersion, projectId, operationType, params).
 * - Identity fields (commandId, idempotencyKey) and transport metadata
 *   (expectedRevision, source, issuedAt, reason) are NOT part of the
 *   fingerprint; see `FINGERPRINT_EXCLUDED_FIELDS` for the rationale.
 * - The ledger is append-only and unbounded, so a command whose in-file index
 *   entry was evicted can still be recognised. Losing the index entry must
 *   never turn a retry into a second real edit.
 * - A replay returns the COMPLETE stored EditResult/v1 with an explicit replay
 *   marker. When the stored result is unavailable (legacy history), the command
 *   is refused instead of being re-executed.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { RESULT_SCHEMA_VERSION } from './command-schema.mjs';
import {
  appendFileDurable,
  assertContained,
  canonicalRecordHash,
  parseJsonLines,
  readRegularFile,
} from './durable-fs.mjs';
import { canonicalJson } from './timeline-v1.mjs';
import { assertComponent } from './workspace.mjs';

export const FINGERPRINT_VERSION = 'coframe.request-fingerprint/v1';
export const LEDGER_SCHEMA_VERSION = 'coframe.idempotency-ledger/v1';
export const REPLAY_ENVELOPE_SCHEMA_VERSION = 'coframe.edit-result-replay/v1';

/** Fields that participate in the fingerprint. */
export const FINGERPRINT_FIELDS = Object.freeze([
  'schemaVersion',
  'projectId',
  'operationType',
  'params',
]);

/**
 * Fields deliberately excluded, with the contract for each:
 *
 * - commandId / idempotencyKey: identity, not content. They are compared
 *   separately; including them would make "same id, different params" look
 *   like different content and hide the conflict.
 * - expectedRevision: a retry of an already-applied command legitimately
 *   carries a stale expectedRevision. Replay is decided BEFORE the revision
 *   check, so the value must not influence content identity.
 * - source / issuedAt / reason: provenance and timestamps with no effect on
 *   the resulting edit state.
 * - ownerGrant: R00.2.5-T02-R1. The grant is bound to the command content, so it
 *   cannot change the effect; keeping it out of the fingerprint means a replay
 *   does not need a fresh signature and a re-signed retry stays a replay.
 */
export const FINGERPRINT_EXCLUDED_FIELDS = Object.freeze([
  'commandId',
  'idempotencyKey',
  'expectedRevision',
  'source',
  'issuedAt',
  'reason',
  'ownerGrant',
]);

export function fingerprintInput(command) {
  const input = {};
  for (const field of FINGERPRINT_FIELDS) input[field] = command[field] ?? null;
  return input;
}

/**
 * Deterministic digest of the normalized command content.
 * Key order in the incoming JSON is irrelevant: `params` must already be the
 * output of `validateCommand` (defaults filled in), and canonical JSON sorts
 * keys recursively.
 */
export function requestFingerprint(command) {
  return `sha256:${createHash('sha256').update(canonicalJson(fingerprintInput(command))).digest('hex')}`;
}

export function ledgerPath(workspaceRoot, projectId) {
  assertComponent(projectId, 'projectId');
  return assertContained(
    workspaceRoot,
    path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe', 'idempotency.jsonl'),
    'idempotency ledger',
  );
}

export function appendLedgerEntry(workspaceRoot, projectId, entry) {
  const validated = validateLedgerEntry(entry, { allowPreStrictSchema: false });
  if (!validated.ok) {
    throw new Error(`ledger entry is invalid (${validated.reason})`);
  }
  const file = ledgerPath(workspaceRoot, projectId);
  const parsed = parseJsonLines(file);
  if (parsed.issues.length > 0 || parsed.tail?.invalid) {
    throw new Error('idempotency ledger is not safe for append');
  }
  const prefix = parsed.exists && parsed.bytes > 0 && !parsed.endedWithNewline ? '\n' : '';
  appendFileDurable(workspaceRoot, file, `${prefix}${JSON.stringify(validated.value)}\n`);
  return file;
}

/**
 * Strict ledger reader. A malformed terminated line, non-object JSON or an
 * unknown schema is hard corruption. An invalid unterminated tail is reported
 * separately and may only be repaired through the journal protocol.
 */
export function readLedgerDetailed(workspaceRoot, projectId) {
  const file = ledgerPath(workspaceRoot, projectId);
  const parsed = parseJsonLines(file);
  const hardCorruption = parsed.issues.slice();
  const entries = [];
  for (const item of parsed.entries) {
    const validated = validateLedgerEntry(item.value, { line: item.line });
    if (!validated.ok) hardCorruption.push({ ...validated, offset: item.offset, raw: item.raw });
    else entries.push(validated.value);
  }
  return { ...parsed, file, entries, hardCorruption };
}

export function readLedger(workspaceRoot, projectId) {
  const detailed = readLedgerDetailed(workspaceRoot, projectId);
  return {
    entries: detailed.entries,
    corruptLines: [
      ...detailed.hardCorruption.map((issue) => ({ ...issue, tornTail: false })),
      ...(detailed.tail?.invalid ? [{ ...detailed.tail, tornTail: true }] : []),
    ],
    exists: detailed.exists,
    tail: detailed.tail,
    file: detailed.file,
  };
}

function isObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function isRevision(value) {
  return Number.isInteger(value) && value >= 0;
}

export function isRequestFingerprint(value) {
  return typeof value === 'string' && /^sha256:[0-9a-f]{64}$/.test(value);
}

/** Validate the complete stored EditResult/v1 used by replay. */
export function validateStoredResult(result, { expectedCommand = null } = {}) {
  if (!isObject(result)) return { ok: false, reason: 'result-missing' };
  if (result.schemaVersion !== RESULT_SCHEMA_VERSION) return { ok: false, reason: 'result-schema-invalid' };
  for (const field of ['commandId', 'projectId', 'operationType', 'code', 'message', 'executedAt']) {
    if (typeof result[field] !== 'string') return { ok: false, reason: `result-${field}-invalid` };
  }
  if (result.status !== 'applied' && result.status !== 'rejected') {
    return { ok: false, reason: 'result-status-invalid' };
  }
  if (!isRevision(result.revisionBefore) || !isRevision(result.revisionAfter)) {
    return { ok: false, reason: 'result-revision-invalid' };
  }
  if (typeof result.idempotentReplay !== 'boolean') {
    return { ok: false, reason: 'result-idempotentReplay-invalid' };
  }
  if (
    !isObject(result.affected) ||
    !Array.isArray(result.affected.clipIds) ||
    !Array.isArray(result.affected.linkedClipIds)
  ) {
    return { ok: false, reason: 'result-affected-invalid' };
  }
  if (
    !isObject(result.verification) ||
    typeof result.verification.passed !== 'boolean' ||
    !Array.isArray(result.verification.checks)
  ) {
    return { ok: false, reason: 'result-verification-invalid' };
  }
  if (!Object.hasOwn(result, 'inverse')) return { ok: false, reason: 'result-inverse-missing' };
  if (typeof result.durationMs !== 'number' || !Number.isFinite(result.durationMs) || result.durationMs < 0) {
    return { ok: false, reason: 'result-duration-invalid' };
  }
  if (Number.isNaN(Date.parse(result.executedAt))) return { ok: false, reason: 'result-executedAt-invalid' };
  if (typeof result.txnId !== 'string' || result.txnId.length === 0) {
    return { ok: false, reason: 'result-txnId-invalid' };
  }
  if (expectedCommand) {
    if (result.commandId !== expectedCommand.commandId) return { ok: false, reason: 'result-command-mismatch' };
    if (result.projectId !== expectedCommand.projectId) return { ok: false, reason: 'result-project-mismatch' };
    if (result.operationType !== expectedCommand.operationType) {
      return { ok: false, reason: 'result-operation-mismatch' };
    }
  }
  return { ok: true, value: result };
}

/**
 * Validate one ledger record. Current records carry an explicit schema. The
 * pre-strict R00.2-R1 shape is accepted only through the known field set and
 * current fingerprint version so existing history is not lost.
 */
export function validateLedgerEntry(entry, { line = null, allowPreStrictSchema = true } = {}) {
  if (!isObject(entry)) return { ok: false, reason: 'ledger-entry-not-object', line };
  if (entry.schemaVersion !== undefined && entry.schemaVersion !== LEDGER_SCHEMA_VERSION) {
    return { ok: false, reason: 'unknown-ledger-schema', line, schemaVersion: entry.schemaVersion };
  }
  if (entry.schemaVersion === undefined && !allowPreStrictSchema) {
    return { ok: false, reason: 'ledger-schema-missing', line };
  }
  if (entry.fingerprintVersion !== FINGERPRINT_VERSION) {
    return { ok: false, reason: 'fingerprint-version-unverifiable', line };
  }
  for (const field of ['commandId', 'idempotencyKey', 'projectId', 'operationType']) {
    if (typeof entry[field] !== 'string' || entry[field].length === 0) {
      return { ok: false, reason: `ledger-${field}-invalid`, line };
    }
  }
  const tombstone = entry.legacyRecordUnverifiable === true;
  if (tombstone) {
    if (entry.fingerprint !== null || entry.result !== null) {
      return { ok: false, reason: 'legacy-tombstone-not-null', line };
    }
    if (entry.legacyReason !== 'legacy-record-unverifiable') {
      return { ok: false, reason: 'legacy-tombstone-reason-invalid', line };
    }
  } else {
    if (!isRequestFingerprint(entry.fingerprint)) {
      return { ok: false, reason: 'fingerprint-invalid', line };
    }
    const result = validateStoredResult(entry.result);
    if (!result.ok) return { ok: false, reason: result.reason, line };
  }
  return {
    ok: true,
    value: {
      ...entry,
      schemaVersion: entry.schemaVersion ?? LEDGER_SCHEMA_VERSION,
    },
  };
}

export function ledgerStableKey(entry) {
  return `${entry.commandId}\u0000${entry.idempotencyKey}`;
}

export function ledgerContentHash(entry) {
  return canonicalRecordHash(entry);
}

/** Build a single-pass commandId/idempotencyKey index and expose duplicates. */
export function buildLedgerIndex(entries) {
  const byCommandId = new Map();
  const byIdempotencyKey = new Map();
  const duplicateCommandIds = [];
  const duplicateIdempotencyKeys = [];
  function add(map, key, entry, duplicates) {
    if (map.has(key)) {
      const existing = map.get(key);
      const list = Array.isArray(existing) ? existing : [existing];
      list.push(entry);
      map.set(key, list);
      duplicates.push(key);
    } else {
      map.set(key, entry);
    }
  }
  for (const entry of entries) {
    add(byCommandId, entry.commandId, entry, duplicateCommandIds);
    add(byIdempotencyKey, entry.idempotencyKey, entry, duplicateIdempotencyKeys);
  }
  return {
    byCommandId,
    byIdempotencyKey,
    duplicateCommandIds: [...new Set(duplicateCommandIds)],
    duplicateIdempotencyKeys: [...new Set(duplicateIdempotencyKeys)],
    count: entries.length,
  };
}

/**
 * Decide what to do with an incoming command.
 *
 * @returns {{kind:'new'} |
 *           {kind:'replay', entry: object} |
 *           {kind:'conflict', reason: string, entry?: object, other?: object}}
 */
export function resolveIdempotency({ entries = null, index = null, command, fingerprint }) {
  const effectiveIndex = index ?? buildLedgerIndex(entries ?? []);
  const byId = effectiveIndex.byCommandId.get(command.commandId) ?? null;
  const byKey = effectiveIndex.byIdempotencyKey.get(command.idempotencyKey) ?? null;
  if (!byId && !byKey) return { kind: 'new' };
  if (Array.isArray(byId) || Array.isArray(byKey)) {
    return {
      kind: 'conflict',
      reason: 'ambiguous-history',
      entry: Array.isArray(byId) ? byId[0] : byKey[0],
    };
  }
  const idEntry = byId;
  const keyEntry = byKey;
  if (idEntry && keyEntry && ledgerStableKey(idEntry) !== ledgerStableKey(keyEntry)) {
    return { kind: 'conflict', reason: 'id-and-key-hit-different-records', entry: idEntry, other: keyEntry };
  }
  const entry = idEntry ?? keyEntry;
  if (entry.legacyRecordUnverifiable || entry.fingerprint === null || !isRequestFingerprint(entry.fingerprint)) {
    return { kind: 'conflict', reason: 'legacy-record-unverifiable', entry };
  }
  if (entry.fingerprint !== fingerprint) {
    return {
      kind: 'conflict',
      reason: idEntry ? 'command-id-content-mismatch' : 'idempotency-key-content-mismatch',
      entry,
    };
  }
  const stored = validateStoredResult(entry.result, { expectedCommand: command });
  if (!stored.ok) return { kind: 'conflict', reason: 'result-unavailable', entry, detail: stored.reason };
  return { kind: 'replay', entry };
}

/** Build a ledger entry. The full EditResult/v1 is stored so a replay is exact. */
export function buildLedgerEntry({ command, fingerprint, result, txnId }) {
  return {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint,
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId: command.projectId,
    operationType: command.operationType,
    revisionBefore: result?.revisionBefore ?? null,
    revisionAfter: result?.revisionAfter ?? null,
    appliedAt: result?.executedAt ?? null,
    txnId: txnId ?? null,
    result,
  };
}

export function buildLegacyTombstone({
  commandId,
  idempotencyKey,
  projectId,
  operationType,
  revisionBefore = null,
  revisionAfter = null,
  appliedAt = null,
  txnId = null,
  source = null,
}) {
  return {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint: null,
    commandId,
    idempotencyKey,
    projectId,
    operationType,
    revisionBefore,
    revisionAfter,
    appliedAt,
    txnId,
    result: null,
    legacyRecordUnverifiable: true,
    legacyReason: 'legacy-record-unverifiable',
    legacySource: source,
  };
}

/**
 * Rebuild the replay envelope from a stored result. The returned object keeps
 * every EditResult/v1 field and adds explicit replay provenance.
 */
export function buildReplayResult(entry, command, { durationMs = null } = {}) {
  const stored = validateStoredResult(entry.result, { expectedCommand: command });
  if (!stored.ok) {
    throw new Error(`stored EditResult/v1 cannot be replayed (${stored.reason})`);
  }
  return {
    schemaVersion: REPLAY_ENVELOPE_SCHEMA_VERSION,
    result: stored.value,
    replay: {
      marker: 'idempotent_replay',
      idempotentReplay: true,
      replayOf: {
        commandId: entry.commandId,
        idempotencyKey: entry.idempotencyKey,
        fingerprint: entry.fingerprint,
        fingerprintVersion: entry.fingerprintVersion,
        revisionAfter: entry.revisionAfter,
        appliedAt: entry.appliedAt ?? null,
        txnId: entry.txnId ?? null,
      },
      replayedAt: new Date().toISOString(),
      durationMs,
    },
  };
}
