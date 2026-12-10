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
import { canonicalJson } from './timeline-v1.mjs';
import { assertComponent } from './workspace.mjs';

export const FINGERPRINT_VERSION = 'coframe.request-fingerprint/v1';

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
 */
export const FINGERPRINT_EXCLUDED_FIELDS = Object.freeze([
  'commandId',
  'idempotencyKey',
  'expectedRevision',
  'source',
  'issuedAt',
  'reason',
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
  return path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe', 'idempotency.jsonl');
}

export function appendLedgerEntry(workspaceRoot, projectId, entry) {
  const file = ledgerPath(workspaceRoot, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, `${JSON.stringify(entry)}\n`, 'utf8');
  return file;
}

/**
 * Read the ledger. Unparsable lines are reported, never silently dropped:
 * a truncated tail is recoverable (the entry was never acknowledged), but a
 * corrupt middle line means history can no longer be trusted.
 */
export function readLedger(workspaceRoot, projectId) {
  const file = ledgerPath(workspaceRoot, projectId);
  if (!fs.existsSync(file)) return { entries: [], corruptLines: [], exists: false };
  const raw = fs.readFileSync(file, 'utf8');
  const lines = raw.split('\n');
  const entries = [];
  const corruptLines = [];
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (line.trim().length === 0) continue;
    try {
      const parsed = JSON.parse(line);
      if (parsed && typeof parsed === 'object') entries.push(parsed);
      else corruptLines.push({ line: index + 1, raw: line });
    } catch {
      // A final line without a trailing newline is a torn append, not corruption
      // of committed history; anything else is corruption.
      const isTornTail = index === lines.length - 1 && !raw.endsWith('\n');
      if (isTornTail) corruptLines.push({ line: index + 1, raw: line, tornTail: true });
      else corruptLines.push({ line: index + 1, raw: line });
    }
  }
  return { entries, corruptLines, exists: true };
}

/**
 * Decide what to do with an incoming command.
 *
 * @returns {{kind:'new'} |
 *           {kind:'replay', entry: object} |
 *           {kind:'conflict', reason: string, entry?: object, other?: object}}
 */
export function resolveIdempotency({ entries, command, fingerprint }) {
  const byId = entries.filter((entry) => entry.commandId === command.commandId);
  const byKey = entries.filter((entry) => entry.idempotencyKey === command.idempotencyKey);

  if (byId.length === 0 && byKey.length === 0) return { kind: 'new' };
  if (byId.length > 1 || byKey.length > 1) {
    return { kind: 'conflict', reason: 'ambiguous-history', entry: byId[0] ?? byKey[0] };
  }
  const idEntry = byId[0] ?? null;
  const keyEntry = byKey[0] ?? null;
  if (idEntry && keyEntry && idEntry !== keyEntry) {
    return { kind: 'conflict', reason: 'id-and-key-hit-different-records', entry: idEntry, other: keyEntry };
  }
  const entry = idEntry ?? keyEntry;
  if (typeof entry.fingerprint !== 'string' || entry.fingerprint.length === 0) {
    return { kind: 'conflict', reason: 'legacy-record-unverifiable', entry };
  }
  if (entry.fingerprint !== fingerprint) {
    return {
      kind: 'conflict',
      reason: idEntry ? 'command-id-content-mismatch' : 'idempotency-key-content-mismatch',
      entry,
    };
  }
  if (!entry.result || typeof entry.result !== 'object') {
    return { kind: 'conflict', reason: 'result-unavailable', entry };
  }
  return { kind: 'replay', entry };
}

/** Build a ledger entry. The full EditResult/v1 is stored so a replay is exact. */
export function buildLedgerEntry({ command, fingerprint, result, txnId }) {
  return {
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

/**
 * Rebuild the replay envelope from a stored result. The returned object keeps
 * every EditResult/v1 field and adds explicit replay provenance.
 */
export function buildReplayResult(entry, command, { durationMs = null } = {}) {
  const stored = entry.result;
  return {
    ...stored,
    schemaVersion: stored.schemaVersion,
    commandId: stored.commandId ?? command.commandId,
    projectId: stored.projectId ?? command.projectId,
    operationType: stored.operationType ?? command.operationType,
    status: 'idempotent_replay',
    idempotentReplay: true,
    message: `command already applied at revision ${entry.revisionAfter}; stored result replayed without touching the project`,
    fingerprint: entry.fingerprint,
    fingerprintVersion: entry.fingerprintVersion ?? null,
    replayOf: {
      commandId: entry.commandId,
      idempotencyKey: entry.idempotencyKey,
      fingerprint: entry.fingerprint,
      revisionAfter: entry.revisionAfter,
      appliedAt: entry.appliedAt ?? null,
      txnId: entry.txnId ?? null,
    },
    replayedAt: new Date().toISOString(),
    durationMs,
  };
}
