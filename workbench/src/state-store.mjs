/**
 * Revision sidecar, op log and verified recovery (R00.2-R1).
 *
 * FreeCut's project document is the authoritative edit state and carries no
 * revision counter, so CoFrame keeps a companion sidecar next to it:
 *
 *   projects/{projectId}/coframe/edit-state.json      revision + state hash + index
 *   projects/{projectId}/coframe/oplog.jsonl          append-only audit log
 *   projects/{projectId}/coframe/idempotency.jsonl    append-only idempotency ledger
 *
 * R00.2-R1 changes three things that R00.2.4 got wrong:
 *
 * 1. The stored digest is now the AUTHORITATIVE edit-state hash
 *    (`edit-state-hash.mjs`), not the lossy projection hash. A legacy sidecar
 *    is migrated explicitly instead of being trusted.
 * 2. A damaged sidecar is never treated as a first run. Missing, corrupt JSON,
 *    schema errors and project-id mismatches are distinguished; recovery is
 *    attempted only from a verified op log, and anything unverifiable fails
 *    closed so history cannot be bypassed.
 * 3. The in-file `appliedCommands` index is capped, but idempotency decisions
 *    are made against the unbounded ledger, so evicting an index entry can
 *    never turn a retry into a second real edit.
 */
import fs from 'node:fs';
import path from 'node:path';
import { STATE_SCHEMA_VERSION } from './command-schema.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from './edit-state-hash.mjs';
import { appendLedgerEntry, readLedger, requestFingerprint } from './idempotency.mjs';
import { assertComponent } from './workspace.mjs';

export const LEGACY_STATE_SCHEMA_VERSION = 'coframe.edit-state/v1';
export const SUPPORTED_STATE_SCHEMAS = Object.freeze([LEGACY_STATE_SCHEMA_VERSION, STATE_SCHEMA_VERSION]);
export const APPLIED_HISTORY_LIMIT = 200;

export class EditStateError extends Error {
  constructor(code, message, detail = {}) {
    super(message);
    this.name = 'EditStateError';
    this.code = code;
    this.detail = detail;
  }
}

export function editStateDir(workspaceRoot, projectId) {
  assertComponent(projectId, 'projectId');
  return path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe');
}

export function editStatePath(workspaceRoot, projectId) {
  return path.join(editStateDir(workspaceRoot, projectId), 'edit-state.json');
}

export function oplogPath(workspaceRoot, projectId) {
  return path.join(editStateDir(workspaceRoot, projectId), 'oplog.jsonl');
}

function emptyState(projectId, hash) {
  const now = new Date().toISOString();
  return {
    schemaVersion: STATE_SCHEMA_VERSION,
    projectId,
    revision: 0,
    hashVersion: EDIT_STATE_HASH_VERSION,
    authoritativeHash: hash,
    // Retained for audit only; the projection digest is lossy and is never used
    // for concurrency decisions any more.
    legacyTimelineHash: null,
    timelineHash: hash,
    initializedAt: now,
    updatedAt: now,
    lastCommandId: null,
    appliedCommands: [],
    externalChangeCount: 0,
  };
}

function writeStateFile(file, state) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = `${file}.tmp-${process.pid}-${Date.now()}`;
  fs.writeFileSync(temp, JSON.stringify(state, null, 2), 'utf8');
  fs.renameSync(temp, file);
}

/**
 * Inspect the sidecar without repairing it.
 * @returns {{status:'missing'|'ok'|'legacy'|'corrupt-json'|'invalid-schema', state?: object, detail?: string}}
 */
export function inspectStateFile(file) {
  if (!fs.existsSync(file)) return { status: 'missing' };
  let raw;
  try {
    raw = fs.readFileSync(file, 'utf8');
  } catch (error) {
    return { status: 'corrupt-json', detail: `unreadable: ${error.message}` };
  }
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    return { status: 'corrupt-json', detail: error.message };
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { status: 'invalid-schema', detail: 'sidecar must be a JSON object' };
  }
  if (!SUPPORTED_STATE_SCHEMAS.includes(parsed.schemaVersion)) {
    return { status: 'invalid-schema', detail: `unsupported schemaVersion ${JSON.stringify(parsed.schemaVersion)}` };
  }
  if (typeof parsed.projectId !== 'string' || parsed.projectId.length === 0) {
    return { status: 'invalid-schema', detail: 'projectId must be a non-empty string' };
  }
  if (!Number.isInteger(parsed.revision) || parsed.revision < 0) {
    return { status: 'invalid-schema', detail: 'revision must be an integer >= 0' };
  }
  if (!Array.isArray(parsed.appliedCommands)) {
    return { status: 'invalid-schema', detail: 'appliedCommands must be an array' };
  }
  if (typeof parsed.timelineHash !== 'string' && typeof parsed.authoritativeHash !== 'string') {
    return { status: 'invalid-schema', detail: 'no state hash present' };
  }
  const isLegacy = parsed.schemaVersion === LEGACY_STATE_SCHEMA_VERSION || typeof parsed.authoritativeHash !== 'string';
  return { status: isLegacy ? 'legacy' : 'ok', state: parsed };
}

/** Preserve a damaged sidecar as diagnostic evidence. Never deletes it. */
function quarantineStateFile(file, reason) {
  if (!fs.existsSync(file)) return null;
  const target = `${file}.corrupt-${Date.now()}`;
  fs.copyFileSync(file, target);
  return { path: target, reason };
}

export function appendOpLog(workspaceRoot, projectId, entry) {
  const file = oplogPath(workspaceRoot, projectId);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, `${JSON.stringify(entry)}\n`, 'utf8');
  return file;
}

/**
 * Strict op-log read: corrupt lines are reported instead of being hidden
 * behind an `unreadable-entry` placeholder.
 */
export function readOpLogStrict(workspaceRoot, projectId) {
  const file = oplogPath(workspaceRoot, projectId);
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
      const tornTail = index === lines.length - 1 && !raw.endsWith('\n');
      corruptLines.push({ line: index + 1, raw: line, tornTail });
    }
  }
  return { entries, corruptLines, exists: true };
}

/** Backwards-compatible reader used by the CLI and existing tests. */
export function readOpLog(workspaceRoot, projectId) {
  const { entries, corruptLines } = readOpLogStrict(workspaceRoot, projectId);
  return [
    ...entries,
    ...corruptLines.map((line) => ({ type: 'unreadable-entry', raw: line.raw, line: line.line })),
  ];
}

function maxRevisionFromLog(entries) {
  let revision = -1;
  for (const entry of entries) {
    for (const field of ['revisionAfter', 'revision', 'revisionBefore']) {
      const value = entry[field];
      if (Number.isInteger(value) && value > revision) revision = value;
    }
  }
  return revision;
}

/**
 * Verified recovery of a sidecar from the op log.
 *
 * Recovery is only accepted when the log itself is intact. The recovered
 * revision is the highest revision the log ever acknowledged, so revision can
 * never move backwards. Idempotency history is rebuilt into the ledger from
 * `command-applied` entries; entries whose full result was never stored stay
 * recognisable but non-replayable, which makes a retry fail closed instead of
 * silently editing twice.
 */
export function recoverStateFromOpLog(workspaceRoot, projectId, project, { reason }) {
  const { entries, corruptLines, exists } = readOpLogStrict(workspaceRoot, projectId);
  if (corruptLines.length > 0) {
    throw new EditStateError(
      'STATE_CORRUPTED',
      `op log for project "${projectId}" has ${corruptLines.length} unreadable line(s); refusing to recover`,
      { corruptLines: corruptLines.slice(0, 5), reason },
    );
  }
  if (!exists || entries.length === 0) return null;

  const revision = maxRevisionFromLog(entries);
  if (revision < 0) return null;

  const hash = authoritativeEditStateHash(project);
  const lastVerified = [...entries]
    .reverse()
    .find((entry) => entry.hashVersion === EDIT_STATE_HASH_VERSION && typeof entry.stateHash === 'string');
  const recovered = {
    ...emptyState(projectId, hash),
    revision,
    recoveredFrom: 'oplog',
    recoveryReason: reason,
    recoveryUnverified: !lastVerified || lastVerified.stateHash !== hash,
    appliedCommands: [],
  };

  // Rebuild ledger history so idempotency protection survives the loss.
  const { entries: ledgerEntries } = readLedger(workspaceRoot, projectId);
  const known = new Set(ledgerEntries.map((entry) => `${entry.commandId}::${entry.idempotencyKey}`));
  for (const entry of entries) {
    if (entry.type !== 'command-applied') continue;
    if (typeof entry.commandId !== 'string' || typeof entry.idempotencyKey !== 'string') continue;
    const key = `${entry.commandId}::${entry.idempotencyKey}`;
    if (known.has(key)) continue;
    known.add(key);
    const command = {
      schemaVersion: entry.schemaVersion ?? null,
      projectId,
      operationType: entry.operationType ?? null,
      params: entry.params ?? null,
    };
    appendLedgerEntry(workspaceRoot, projectId, {
      fingerprintVersion: 'coframe.request-fingerprint/v1',
      fingerprint: entry.params ? requestFingerprint(command) : null,
      commandId: entry.commandId,
      idempotencyKey: entry.idempotencyKey,
      projectId,
      operationType: entry.operationType ?? null,
      revisionBefore: entry.revisionBefore ?? null,
      revisionAfter: entry.revisionAfter ?? null,
      appliedAt: entry.at ?? null,
      txnId: entry.txnId ?? null,
      recoveredFromOplog: true,
      // R00.2.4 never stored the full EditResult/v1, so a retry of such a
      // command is refused rather than replayed or re-executed.
      result: entry.result ?? null,
    });
  }

  return { state: recovered, revision, hash, lastVerified: lastVerified ?? null };
}

/**
 * Load (or initialize) the edit state for a project.
 *
 * @returns {{state: object, drift: boolean, previousRevision: number|null, hash: string,
 *            recovered: boolean, migrated: boolean}}
 */
export function loadEditState(workspaceRoot, projectId, project, { persistDrift = true } = {}) {
  const hash = authoritativeEditStateHash(project);
  const file = editStatePath(workspaceRoot, projectId);
  const inspected = inspectStateFile(file);

  if (inspected.status === 'missing') {
    const recovery = recoverStateFromOpLog(workspaceRoot, projectId, project, { reason: 'sidecar-missing' });
    if (recovery) {
      writeStateFile(file, recovery.state);
      appendOpLog(workspaceRoot, projectId, {
        type: 'state-recovered',
        revision: recovery.state.revision,
        stateHash: hash,
        hashVersion: EDIT_STATE_HASH_VERSION,
        recoveryUnverified: recovery.state.recoveryUnverified,
        reason: 'sidecar-missing',
        at: new Date().toISOString(),
      });
      return { state: recovery.state, drift: false, previousRevision: null, hash, recovered: true, migrated: false };
    }
    const fresh = emptyState(projectId, hash);
    writeStateFile(file, fresh);
    appendOpLog(workspaceRoot, projectId, {
      type: 'state-initialized',
      revision: fresh.revision,
      stateHash: hash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      at: fresh.initializedAt,
    });
    return { state: fresh, drift: false, previousRevision: null, hash, recovered: false, migrated: false };
  }

  if (inspected.status === 'corrupt-json' || inspected.status === 'invalid-schema') {
    const quarantined = quarantineStateFile(file, inspected.detail);
    const recovery = recoverStateFromOpLog(workspaceRoot, projectId, project, {
      reason: `sidecar-${inspected.status}`,
    });
    if (!recovery) {
      throw new EditStateError(
        'STATE_CORRUPTED',
        `edit state for project "${projectId}" is ${inspected.status} (${inspected.detail}) and there is no op log to recover from; refusing to continue`,
        { quarantined, status: inspected.status },
      );
    }
    writeStateFile(file, recovery.state);
    appendOpLog(workspaceRoot, projectId, {
      type: 'state-recovered',
      revision: recovery.state.revision,
      stateHash: hash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      recoveryUnverified: recovery.state.recoveryUnverified,
      reason: `sidecar-${inspected.status}`,
      quarantined: quarantined?.path ?? null,
      at: new Date().toISOString(),
    });
    return { state: recovery.state, drift: false, previousRevision: null, hash, recovered: true, migrated: false };
  }

  const stored = inspected.state;
  if (stored.projectId !== projectId) {
    throw new EditStateError(
      'PROJECT_STATE_UNREADABLE',
      `edit state belongs to project "${stored.projectId}" but was loaded for "${projectId}"`,
    );
  }

  if (inspected.status === 'legacy') {
    // One-time, explicitly logged migration. The legacy digest cannot prove
    // whether the document drifted, so this load performs NO drift detection;
    // from the next load on the authoritative hash is authoritative.
    const migrated = {
      ...stored,
      schemaVersion: STATE_SCHEMA_VERSION,
      hashVersion: EDIT_STATE_HASH_VERSION,
      authoritativeHash: hash,
      legacyTimelineHash: stored.timelineHash ?? null,
      timelineHash: hash,
      updatedAt: new Date().toISOString(),
      migratedFrom: stored.schemaVersion ?? 'unknown',
    };
    writeStateFile(file, migrated);
    appendOpLog(workspaceRoot, projectId, {
      type: 'state-migrated',
      revision: migrated.revision,
      previousSchemaVersion: stored.schemaVersion ?? null,
      legacyTimelineHash: stored.timelineHash ?? null,
      stateHash: hash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      note: 'legacy projection digest replaced by the authoritative edit-state hash; drift during the migration window is not detectable',
      at: migrated.updatedAt,
    });
    return { state: migrated, drift: false, previousRevision: stored.revision, hash, recovered: false, migrated: true };
  }

  if (stored.authoritativeHash === hash) {
    return { state: stored, drift: false, previousRevision: stored.revision, hash, recovered: false, migrated: false };
  }

  const previousRevision = stored.revision;
  const next = {
    ...stored,
    revision: stored.revision + 1,
    authoritativeHash: hash,
    timelineHash: hash,
    updatedAt: new Date().toISOString(),
    externalChangeCount: (stored.externalChangeCount ?? 0) + 1,
  };
  if (persistDrift) {
    writeStateFile(file, next);
    appendOpLog(workspaceRoot, projectId, {
      type: 'external-change',
      revisionBefore: previousRevision,
      revisionAfter: next.revision,
      previousStateHash: stored.authoritativeHash,
      stateHash: hash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      at: next.updatedAt,
      note: 'timeline changed outside the command layer; revision advanced before validation',
    });
  }
  return { state: next, drift: true, previousRevision, hash, recovered: false, migrated: false };
}

export function saveEditState(workspaceRoot, projectId, state) {
  writeStateFile(editStatePath(workspaceRoot, projectId), state);
}

/**
 * In-file index lookup. Kept for the CLI and older callers; the executor uses
 * the ledger (`idempotency.mjs`) because this index is capped.
 *
 * `sameWork` now requires an identical content fingerprint. An index entry
 * without a fingerprint (pre-R1 history) is never treated as the same work.
 */
export function findAppliedCommand(state, command) {
  const entries = Array.isArray(state?.appliedCommands) ? state.appliedCommands : [];
  const byId = entries.find((entry) => entry.commandId === command.commandId) ?? null;
  const byKey = entries.find((entry) => entry.idempotencyKey === command.idempotencyKey) ?? null;
  if (!byId && !byKey) return { duplicate: false };
  if (byId && byKey && byId !== byKey) {
    return { duplicate: true, sameWork: false, reason: 'id-and-key-hit-different-records', entry: byId, other: byKey };
  }
  const entry = byId ?? byKey;
  const fingerprint = requestFingerprint(command);
  if (typeof entry.fingerprint !== 'string' || entry.fingerprint.length === 0) {
    return { duplicate: true, sameWork: false, reason: 'legacy-record-unverifiable', entry };
  }
  const sameWork = entry.fingerprint === fingerprint;
  return {
    duplicate: true,
    sameWork,
    reason: sameWork ? null : byId ? 'command-id-content-mismatch' : 'idempotency-key-content-mismatch',
    entry,
  };
}

export function recordApplied(state, command, result, { fingerprint, txnId = null } = {}) {
  const entry = {
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    operationType: command.operationType,
    fingerprint: fingerprint ?? requestFingerprint(command),
    revisionBefore: result.revisionBefore,
    revisionAfter: result.revisionAfter,
    code: result.code,
    affected: result.affected,
    result,
    appliedAt: result.executedAt,
    txnId,
  };
  const appliedCommands = [...state.appliedCommands, entry].slice(-APPLIED_HISTORY_LIMIT);
  const evicted = Math.max(0, state.appliedCommands.length + 1 - APPLIED_HISTORY_LIMIT);
  return {
    ...state,
    appliedCommands,
    lastCommandId: command.commandId,
    appliedHistoryTruncated: (state.appliedHistoryTruncated ?? false) || evicted > 0,
    appliedHistoryEvictedCount: (state.appliedHistoryEvictedCount ?? 0) + evicted,
  };
}

export function summarizeState(workspaceRoot, projectId, project) {
  const { state, drift, hash, recovered, migrated } = loadEditState(workspaceRoot, projectId, project);
  return {
    projectId,
    revision: state.revision,
    stateHash: hash,
    hashVersion: EDIT_STATE_HASH_VERSION,
    drift,
    recovered,
    migrated,
    recoveryUnverified: state.recoveryUnverified ?? false,
    externalChangeCount: state.externalChangeCount ?? 0,
    lastCommandId: state.lastCommandId ?? null,
    appliedCommandCount: state.appliedCommands.length,
    appliedHistoryTruncated: state.appliedHistoryTruncated ?? false,
    appliedHistoryEvictedCount: state.appliedHistoryEvictedCount ?? 0,
    updatedAt: state.updatedAt,
  };
}
