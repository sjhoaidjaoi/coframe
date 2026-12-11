/**
 * Strict revision sidecar, operation log, legacy migration and read-only state
 * diagnostics (R00.2-R1 directed repair).
 *
 * All functions that write state assume the caller holds the project lock.
 * `readStateSummary()` is the only public state inspection path and performs no
 * initialization, migration, recovery, revision bump or log append.
 */
import fs from 'node:fs';
import path from 'node:path';
import {
  COMMAND_SCHEMA_VERSION,
  OPERATION_TYPES,
  RESULT_SCHEMA_VERSION,
  STATE_SCHEMA_VERSION,
} from './command-schema.mjs';
import {
  appendFileDurable,
  assertContained,
  assertSafeDirectoryPath,
  canonicalRecordHash,
  ensureSafeDirectory,
  fsyncDirectory,
  lstatOrNull,
  parseJsonLines,
  quarantineAndTruncateTornTail,
  quarantineBytes,
  quarantineFile,
  readRegularFile,
  repairProvableTornTail,
  sha256Buffer,
  sha256Text,
  writeFileAtomic,
} from './durable-fs.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash, isAuthoritativeHash } from './edit-state-hash.mjs';
import { emptyLockSet, normalizeLockSet } from './lock-set.mjs';
import {
  FINGERPRINT_VERSION,
  LEDGER_SCHEMA_VERSION,
  buildLedgerEntry,
  buildLedgerIndex,
  isRequestFingerprint,
  ledgerStableKey,
  readLedgerDetailed,
  requestFingerprint,
  validateLedgerEntry,
  validateStoredResult,
} from './idempotency.mjs';
import { listJournals } from './journal.mjs';
import { assertComponent } from './workspace.mjs';

export const LEGACY_STATE_SCHEMA_VERSION = 'coframe.edit-state/v1';
export const SUPPORTED_STATE_SCHEMAS = Object.freeze([LEGACY_STATE_SCHEMA_VERSION, STATE_SCHEMA_VERSION]);
export const APPLIED_HISTORY_LIMIT = 200;
export const LEGACY_MIGRATION_SCHEMA_VERSION = 'coframe.legacy-migration/v1';
export const HISTORY_ANCHOR_VERSION = 'coframe.history-anchor/v1';

/**
 * A hash chain over the ledger's identity records.
 *
 * `appliedCommands` is a bounded convenience index (200 entries). The ledger is
 * the unbounded source of truth, so the sidecar stores this anchor: the number
 * of ledger records it has observed plus the chain head over their
 * commandId/idempotencyKey/fingerprint triples. A truncated ledger (fewer
 * records than the anchor claims) or a replaced record (different identity
 * sequence) is then detectable instead of being silently accepted as "no
 * history"; the chain uses only fields that survive ledger validation and are
 * present in both the index entry and the ledger record.
 */
function anchorRecordKey(entry) {
  return `${ledgerStableKey(entry)}\u0000${typeof entry?.fingerprint === 'string' ? entry.fingerprint : ''}`;
}

function anchorGenesis() {
  return `sha256:${sha256Text('genesis')}`;
}

export function ledgerAnchorHash(entries) {
  let head = anchorGenesis();
  for (const entry of entries) head = `sha256:${sha256Text(`${head}\n${anchorRecordKey(entry)}`)}`;
  return head;
}

export function nextLedgerAnchor(anchor, entry) {
  const previousHead = anchor?.ledgerHeadHash ?? anchorGenesis();
  return {
    version: HISTORY_ANCHOR_VERSION,
    ledgerEntryCount: (anchor?.ledgerEntryCount ?? 0) + 1,
    ledgerHeadHash: `sha256:${sha256Text(`${previousHead}\n${anchorRecordKey(entry)}`)}`,
  };
}

function historyAnchorFor(entries) {
  return {
    version: HISTORY_ANCHOR_VERSION,
    ledgerEntryCount: entries.length,
    ledgerHeadHash: ledgerAnchorHash(entries),
  };
}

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
  return assertContained(
    workspaceRoot,
    path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe'),
    'edit-state directory',
  );
}

export function editStatePath(workspaceRoot, projectId) {
  return assertContained(workspaceRoot, path.join(editStateDir(workspaceRoot, projectId), 'edit-state.json'), 'edit-state file');
}

export function oplogPath(workspaceRoot, projectId) {
  return assertContained(workspaceRoot, path.join(editStateDir(workspaceRoot, projectId), 'oplog.jsonl'), 'oplog file');
}

function emptyState(projectId, hash) {
  const now = new Date().toISOString();
  return {
    schemaVersion: STATE_SCHEMA_VERSION,
    projectId,
    revision: 0,
    hashVersion: EDIT_STATE_HASH_VERSION,
    authoritativeHash: hash,
    legacyTimelineHash: null,
    timelineHash: hash,
    initializedAt: now,
    updatedAt: now,
    lastCommandId: null,
    appliedCommands: [],
    externalChangeCount: 0,
    recoveryUnverified: false,
    legacyHistoryUnverifiable: false,
    migrationConflict: false,
    recoveryConflict: false,
    // R00.2.5-T02: human review locks travel with the revision sidecar, so the
    // same journaled transaction writes them and no failure path can half-apply them.
    locks: emptyLockSet(),
  };
}

function isObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function isRevision(value) {
  return Number.isInteger(value) && value >= 0;
}

function isTimestamp(value) {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value));
}

function validateAppliedIndexEntry(entry, { legacy = false } = {}) {
  if (!isObject(entry)) return 'applied command must be an object';
  for (const field of ['commandId', 'idempotencyKey', 'operationType']) {
    if (typeof entry[field] !== 'string' || entry[field].length === 0) return `${field} is required`;
  }
  if (!legacy && !OPERATION_TYPES.includes(entry.operationType)) return 'operationType is unsupported';
  if (!legacy && !isRequestFingerprint(entry.fingerprint)) return 'fingerprint is invalid';
  if (!legacy && entry.fingerprintVersion !== undefined && entry.fingerprintVersion !== FINGERPRINT_VERSION) {
    return 'fingerprintVersion is unsupported';
  }
  if (!legacy) {
    const stored = validateStoredResult(entry.result, {
      expectedCommand: {
        commandId: entry.commandId,
        projectId: entry.projectId ?? entry.result?.projectId,
        operationType: entry.operationType,
      },
    });
    if (!stored.ok) return stored.reason;
  }
  return null;
}

function validateV1(state) {
  if (state.schemaVersion !== LEGACY_STATE_SCHEMA_VERSION) return 'legacy schema is not v1';
  if (typeof state.projectId !== 'string' || state.projectId.length === 0) return 'projectId is required';
  if (!isRevision(state.revision)) return 'revision must be an integer >= 0';
  if (typeof state.timelineHash !== 'string' || state.timelineHash.length === 0) return 'timelineHash is required';
  if (!Array.isArray(state.appliedCommands)) return 'appliedCommands must be an array';
  for (const entry of state.appliedCommands) {
    const problem = validateAppliedIndexEntry(entry, { legacy: true });
    if (problem) return `legacy appliedCommands: ${problem}`;
  }
  return null;
}

function validateV2(state) {
  if (state.schemaVersion !== STATE_SCHEMA_VERSION) return 'schemaVersion must be coframe.edit-state/v2';
  if (typeof state.projectId !== 'string' || state.projectId.length === 0) return 'projectId is required';
  if (!isRevision(state.revision)) return 'revision must be an integer >= 0';
  if (state.hashVersion !== EDIT_STATE_HASH_VERSION) return 'hashVersion must be coframe.edit-state-hash/v2';
  if (!isAuthoritativeHash(state.authoritativeHash)) return 'authoritativeHash is invalid';
  if (state.timelineHash !== undefined && state.timelineHash !== state.authoritativeHash) {
    return 'timelineHash must equal authoritativeHash';
  }
  if (!isTimestamp(state.initializedAt) || !isTimestamp(state.updatedAt)) return 'timestamps must be ISO-8601';
  if (state.lastCommandId !== null && typeof state.lastCommandId !== 'string') return 'lastCommandId is invalid';
  if (!Array.isArray(state.appliedCommands)) return 'appliedCommands must be an array';
  if (!isRevision(state.externalChangeCount)) return 'externalChangeCount must be an integer >= 0';
  if (state.historyAnchor !== undefined) {
    const anchor = state.historyAnchor;
    if (!isObject(anchor) || anchor.version !== HISTORY_ANCHOR_VERSION) return 'historyAnchor version is invalid';
    if (!isRevision(anchor.ledgerEntryCount)) return 'historyAnchor ledgerEntryCount is invalid';
    if (typeof anchor.ledgerHeadHash !== 'string' || !/^sha256:[0-9a-f]{64}$/.test(anchor.ledgerHeadHash)) {
      return 'historyAnchor ledgerHeadHash is invalid';
    }
  }
  for (const field of ['recoveryUnverified', 'legacyHistoryUnverifiable', 'migrationConflict', 'recoveryConflict']) {
    if (state[field] !== undefined && typeof state[field] !== 'boolean') return `${field} must be boolean`;
  }
  if (state.locks !== undefined) {
    try {
      normalizeLockSet(state.locks);
    } catch (error) {
      return `locks: ${error.message}`;
    }
  }
  for (const entry of state.appliedCommands) {
    const problem = validateAppliedIndexEntry(entry);
    if (problem) return `appliedCommands: ${problem}`;
  }
  return null;
}

/**
 * Inspect without repairing. A v2 missing a required field is never reclassified
 * as v1 merely because a legacy field is absent.
 */
export function inspectStateFile(file) {
  const stat = lstatOrNull(file);
  if (!stat) return { status: 'missing' };
  if (stat.isSymbolicLink() || !stat.isFile()) {
    return { status: 'invalid-schema', detail: 'sidecar must be a regular file' };
  }
  let bytes;
  try {
    bytes = readRegularFile(file, { allowMissing: false, maxBytes: 64 * 1024 * 1024, label: 'edit-state sidecar' });
  } catch (error) {
    return { status: 'corrupt-json', detail: `unreadable: ${error.message}` };
  }
  let parsed;
  try {
    parsed = JSON.parse(bytes.toString('utf8'));
  } catch (error) {
    return { status: 'corrupt-json', detail: error.message, bytes };
  }
  if (!isObject(parsed)) return { status: 'invalid-schema', detail: 'sidecar must be a JSON object', bytes };
  if (!SUPPORTED_STATE_SCHEMAS.includes(parsed.schemaVersion)) {
    return {
      status: 'invalid-schema',
      detail: `unsupported schemaVersion ${JSON.stringify(parsed.schemaVersion)}`,
      bytes,
      rawState: parsed,
    };
  }
  if (parsed.schemaVersion === LEGACY_STATE_SCHEMA_VERSION) {
    const problem = validateV1(parsed);
    return problem
      ? { status: 'invalid-schema', detail: problem, bytes, rawState: parsed }
      : { status: 'legacy', state: parsed, bytes };
  }
  const problem = validateV2(parsed);
  return problem
    ? { status: 'invalid-schema', detail: problem, bytes, rawState: parsed }
    : { status: 'ok', state: parsed, bytes };
}

function writeStateFile(file, workspaceRoot, projectId, state) {
  const problem = validateV2(state);
  if (problem) throw new EditStateError('INVALID_SCHEMA', `refusing to write invalid edit-state/v2: ${problem}`);
  if (state.projectId !== projectId) throw new EditStateError('PROJECT_STATE_UNREADABLE', 'state projectId mismatch');
  writeFileAtomic(workspaceRoot, file, JSON.stringify(state, null, 2));
}

export function readOpLogStrict(workspaceRoot, projectId) {
  const file = oplogPath(workspaceRoot, projectId);
  const parsed = parseJsonLines(file);
  const hardCorruption = parsed.issues.map((issue) => ({ ...issue, tornTail: false }));
  const corruptLines = [
    ...hardCorruption,
    ...(parsed.tail?.invalid ? [{ ...parsed.tail, tornTail: true }] : []),
  ];
  return {
    entries: parsed.entries.map((item) => item.value),
    corruptLines,
    hardCorruption,
    issues: parsed.issues,
    exists: parsed.exists,
    bytes: parsed.bytes,
    tail: parsed.tail,
    endedWithNewline: parsed.endedWithNewline,
    file,
  };
}

export function readOpLog(workspaceRoot, projectId) {
  const { entries, corruptLines } = readOpLogStrict(workspaceRoot, projectId);
  return [
    ...entries,
    ...corruptLines.map((line) => ({ type: 'unreadable-entry', raw: line.raw ?? null, line: line.line })),
  ];
}

export function appendOpLog(workspaceRoot, projectId, entry) {
  const file = oplogPath(workspaceRoot, projectId);
  const parsed = parseJsonLines(file);
  if (parsed.issues.length > 0 || parsed.tail?.invalid) {
    throw new EditStateError('STATE_CORRUPTED', 'op log is not safe for append', {
      issues: parsed.issues,
      tail: parsed.tail,
    });
  }
  const prefix = parsed.exists && parsed.bytes > 0 && !parsed.endedWithNewline ? '\n' : '';
  appendFileDurable(workspaceRoot, file, `${prefix}${JSON.stringify(entry)}\n`);
  return file;
}

function maxRevision(value, seen = new Set()) {
  if (!value || typeof value !== 'object' || seen.has(value)) return -1;
  seen.add(value);
  let maximum = -1;
  for (const [key, child] of Object.entries(value)) {
    if (['revision', 'revisionBefore', 'revisionAfter'].includes(key) && isRevision(child)) {
      maximum = Math.max(maximum, child);
    } else if (child && typeof child === 'object') {
      maximum = Math.max(maximum, maxRevision(child, seen));
    }
  }
  return maximum;
}

function legacyMigrationPaths(workspaceRoot, projectId) {
  const dir = editStateDir(workspaceRoot, projectId);
  return {
    dir,
    backupDir: path.join(dir, 'legacy-backups'),
    pending: path.join(dir, 'legacy-migration-pending.json'),
    report: path.join(dir, 'legacy-migration-report.json'),
  };
}

function backupLegacySidecar(workspaceRoot, projectId, file, bytes) {
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  const hash = sha256Buffer(bytes);
  const stat = fs.statSync(file);
  const stamp = new Date(stat.mtimeMs).toISOString().replace(/[:.]/g, '-');
  const backup = path.join(paths.backupDir, `edit-state.v1.${stamp}.${hash}.json`);
  ensureSafeDirectory(workspaceRoot, paths.backupDir);
  const existing = lstatOrNull(backup);
  if (existing) {
    const current = readRegularFile(backup, { allowMissing: false, label: 'legacy backup' });
    if (sha256Buffer(current) !== hash || !current.equals(bytes)) {
      throw new EditStateError('MIGRATION_CONFLICT', 'existing legacy backup hash does not match sidecar', { backup });
    }
    return { path: backup, bytes: current.length, sha256: hash, reused: true };
  }
  const handle = fs.openSync(backup, 'wx', 0o600);
  try {
    fs.writeFileSync(handle, bytes);
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  fsyncDirectory(path.dirname(backup));
  return { path: backup, bytes: bytes.length, sha256: hash, reused: false };
}

function normalizedLegacyCandidate(record, projectId, source) {
  const commandId = record.commandId;
  const idempotencyKey = record.idempotencyKey;
  const operationType = record.operationType;
  if (typeof commandId !== 'string' || typeof idempotencyKey !== 'string') {
    return { ok: false, reason: 'identity-unverifiable', source };
  }
  const tombstone = {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint: null,
    commandId,
    idempotencyKey,
    projectId,
    operationType: typeof operationType === 'string' ? operationType : 'legacy-unknown',
    revisionBefore: isRevision(record.revisionBefore) ? record.revisionBefore : null,
    revisionAfter: isRevision(record.revisionAfter) ? record.revisionAfter : null,
    appliedAt: isTimestamp(record.appliedAt) ? record.appliedAt : null,
    txnId: typeof record.txnId === 'string' ? record.txnId : null,
    result: null,
    legacyRecordUnverifiable: true,
    legacyReason: 'legacy-record-unverifiable',
    legacySource: source,
  };
  const params = record.params ?? record.command?.params;
  const schemaVersion = record.schemaVersion ?? record.command?.schemaVersion;
  const fingerprintVersion = record.fingerprintVersion;
  const fingerprint = record.fingerprint;
  const result = record.result;
  if (
    !isObject(params) ||
    schemaVersion !== COMMAND_SCHEMA_VERSION ||
    typeof operationType !== 'string' ||
    fingerprintVersion !== FINGERPRINT_VERSION ||
    !isRequestFingerprint(fingerprint)
  ) {
    return { ok: true, verifiable: false, entry: tombstone, source };
  }
  const command = { schemaVersion, projectId, operationType, params };
  if (requestFingerprint(command) !== fingerprint) {
    return { ok: true, verifiable: false, entry: tombstone, source };
  }
  const stored = validateStoredResult(result, { expectedCommand: { commandId, projectId, operationType } });
  if (!stored.ok) return { ok: true, verifiable: false, entry: tombstone, source };
  return {
    ok: true,
    verifiable: true,
    entry: buildLedgerEntry({
      command: { commandId, idempotencyKey, projectId, operationType },
      fingerprint,
      result,
      txnId: record.txnId ?? result.txnId ?? null,
    }),
    source,
  };
}

function buildMigrationCandidates(v1, oplogEntries, projectId) {
  const candidates = [];
  for (const record of v1.appliedCommands) {
    candidates.push(normalizedLegacyCandidate(record, projectId, 'v1-appliedCommands'));
  }
  for (const record of oplogEntries) {
    if (record?.type !== 'command-applied') continue;
    candidates.push(normalizedLegacyCandidate(record, projectId, 'oplog-command-applied'));
  }
  return candidates;
}

function inspectMigrationPending(workspaceRoot, projectId) {
  const { pending } = legacyMigrationPaths(workspaceRoot, projectId);
  const stat = lstatOrNull(pending);
  if (!stat) return null;
  if (stat.isSymbolicLink() || !stat.isFile()) {
    throw new EditStateError('MIGRATION_CONFLICT', 'legacy migration pending marker is not a regular file', {
      pending,
    });
  }
  let value;
  try {
    value = JSON.parse(readRegularFile(pending, { allowMissing: false, label: 'legacy migration marker' }).toString('utf8'));
  } catch (error) {
    throw new EditStateError('MIGRATION_CONFLICT', 'legacy migration pending marker is unreadable', {
      pending,
      detail: error.message,
    });
  }
  if (value.schemaVersion !== LEGACY_MIGRATION_SCHEMA_VERSION || value.projectId !== projectId) {
    throw new EditStateError('MIGRATION_CONFLICT', 'legacy migration pending marker has an invalid schema');
  }
  return { path: pending, value };
}

function ledgerEntriesFromMigrationMarker(marker) {
  if (!Array.isArray(marker?.ledgerEntries)) {
    throw new EditStateError('MIGRATION_CONFLICT', 'legacy migration marker has no ledger entry list');
  }
  return marker.ledgerEntries.map((entry) => {
    const validated = validateLedgerEntry(entry, { allowPreStrictSchema: false });
    if (!validated.ok) {
      throw new EditStateError('MIGRATION_CONFLICT', `legacy migration ledger entry is invalid (${validated.reason})`);
    }
    return validated.value;
  });
}

function importLegacyLedgerEntries(workspaceRoot, projectId, marker) {
  const expected = ledgerEntriesFromMigrationMarker(marker);
  const file = path.join(editStateDir(workspaceRoot, projectId), 'idempotency.jsonl');
  let parsed = parseJsonLines(file);
  if (parsed.issues.length > 0) {
    throw new EditStateError('STATE_CORRUPTED', 'existing ledger has corrupted terminated lines');
  }
  if (parsed.tail?.invalid) {
    quarantineAndTruncateTornTail(workspaceRoot, file, parsed, expected, ledgerStableKey);
    parsed = parseJsonLines(file);
  }
  const existing = [];
  for (const item of parsed.entries) {
    const validated = validateLedgerEntry(item.value);
    if (!validated.ok) throw new EditStateError('STATE_CORRUPTED', 'existing ledger entry is invalid');
    existing.push(validated.value);
  }
  const byKey = new Map();
  for (const entry of existing) {
    const key = ledgerStableKey(entry);
    if (byKey.has(key)) {
      if (canonicalRecordHash(byKey.get(key)) !== canonicalRecordHash(entry)) {
        throw new EditStateError('MIGRATION_CONFLICT', 'existing ledger has conflicting duplicate identity', { key });
      }
      throw new EditStateError('MIGRATION_CONFLICT', 'existing ledger has duplicate identity', { key });
    }
    byKey.set(key, entry);
  }
  const missing = [];
  for (const entry of expected) {
    const key = ledgerStableKey(entry);
    const current = byKey.get(key);
    if (!current) {
      missing.push(entry);
      byKey.set(key, entry);
    } else if (canonicalRecordHash(current) !== canonicalRecordHash(entry)) {
      throw new EditStateError('MIGRATION_CONFLICT', 'legacy record conflicts with existing ledger identity', { key });
    }
  }
  if (missing.length > 0) {
    const prefix = parsed.exists && parsed.bytes > 0 && !parsed.endedWithNewline ? '\n' : '';
    appendFileDurable(workspaceRoot, file, `${prefix}${missing.map((entry) => `${JSON.stringify(entry)}\n`).join('')}`);
  }
  return { imported: missing.length, existing: existing.length };
}

function writeMigrationMarker(workspaceRoot, projectId, marker) {
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  writeFileAtomic(workspaceRoot, paths.pending, JSON.stringify(marker, null, 2));
  return paths.pending;
}

function writeMigrationReport(workspaceRoot, projectId, report) {
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  writeFileAtomic(workspaceRoot, paths.report, JSON.stringify(report, null, 2));
  return paths.report;
}

function migrateLegacyState(workspaceRoot, projectId, inspected, project, { faultHook = null } = {}) {
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  ensureSafeDirectory(workspaceRoot, paths.dir);
  const file = editStatePath(workspaceRoot, projectId);
  const backup = backupLegacySidecar(workspaceRoot, projectId, file, inspected.bytes);
  faultHook?.('migration-after-backup');
  const oplog = readOpLogStrict(workspaceRoot, projectId);
  if (oplog.corruptLines.length > 0) {
    throw new EditStateError('STATE_CORRUPTED', 'legacy migration cannot proceed with a corrupt op log', {
      corruptLines: oplog.corruptLines.slice(0, 10),
    });
  }
  const existingLedger = readLedgerDetailed(workspaceRoot, projectId);
  if (existingLedger.hardCorruption.length > 0 || existingLedger.tail?.invalid) {
    throw new EditStateError('STATE_CORRUPTED', 'legacy migration cannot proceed with a damaged ledger', {
      issues: existingLedger.hardCorruption.slice(0, 10),
      tail: existingLedger.tail,
    });
  }

  // Every history source is inspected BEFORE the v1 sidecar revision is adopted.
  const revisionAudit = legacyRevisionAudit(
    inspected.state,
    oplog,
    existingLedger,
    journalEvidence(workspaceRoot, projectId),
    projectId,
  );

  let marker = inspectMigrationPending(workspaceRoot, projectId);
  if (!marker) {
    const candidates = buildMigrationCandidates(inspected.state, oplog.entries, projectId);
    const identityFailures = candidates.filter((entry) => !entry.ok);
    const grouped = new Map();
    for (const candidate of candidates.filter((entry) => entry.ok)) {
      const key = ledgerStableKey(candidate.entry);
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push(candidate);
    }
    const conflicts = [];
    const selected = [];
    for (const [key, records] of grouped) {
      const verifiable = records.filter((record) => record.verifiable);
      const pool = verifiable.length > 0 ? verifiable : records;
      const hashes = new Set(pool.map((record) => canonicalRecordHash(record.entry)));
      if (hashes.size > 1) {
        conflicts.push({ key, reason: 'legacy-record-content-conflict' });
      } else {
        // If an appliedCommands index lacks params/result but the op log has the
        // complete verifiable record, the stronger record wins. Silent loss of
        // the weaker source is not an issue: the raw v1 sidecar and op log are
        // both retained byte-for-byte.
        selected.push(pool[0].entry);
      }
    }
    for (const existing of existingLedger.entries) {
      const key = ledgerStableKey(existing);
      const records = grouped.get(key);
      if (
        records &&
        records
          .filter((record) => record.verifiable || records.every((candidate) => !candidate.verifiable))
          .some((record) => canonicalRecordHash(record.entry) !== canonicalRecordHash(existing))
      ) {
        conflicts.push({ key, reason: 'legacy-record-conflicts-with-ledger' });
      }
    }
    const requiresOwner = identityFailures.length > 0 || conflicts.length > 0 || revisionAudit.conflict;
    const entries = selected;
    marker = {
      path: null,
      value: {
        schemaVersion: LEGACY_MIGRATION_SCHEMA_VERSION,
        projectId,
        migrationId: `legacy-${backup.sha256.slice(0, 16)}`,
        createdAt: new Date().toISOString(),
        status: requiresOwner ? 'OWNER_REVIEW_REQUIRED' : 'prepared',
        backup,
        sourceRecordCount: candidates.length,
        verifiableCount: selected.filter((entry) => !entry.legacyRecordUnverifiable).length,
        unverifiableCount: selected.filter((entry) => entry.legacyRecordUnverifiable).length,
        supersededDuplicateCount: candidates.filter((entry) => entry.ok).length - selected.length,
        identityFailureCount: identityFailures.length,
        conflictCount: conflicts.length,
        requiresOwner,
        conflicts,
        migrationRevision: revisionAudit.maximum,
        revisionConflict: revisionAudit.conflict,
        revisionProblems: revisionAudit.problems,
        revisionSources: revisionAudit.sources,
        ledgerEntries: entries,
      },
    };
    marker.path = writeMigrationMarker(workspaceRoot, projectId, marker.value);
    faultHook?.('migration-after-marker');
  }

  if (marker.value.requiresOwner || marker.value.status === 'OWNER_REVIEW_REQUIRED') {
    const revisionConflict = marker.value.revisionConflict === true;
    const report = writeMigrationReport(workspaceRoot, projectId, {
      ...marker.value,
      status: 'OWNER_REVIEW_REQUIRED',
      completedAt: new Date().toISOString(),
      errorCode: revisionConflict ? 'legacyRevisionConflict' : 'legacyHistoryUnverifiable',
    });
    throw new EditStateError(
      'MIGRATION_CONFLICT',
      revisionConflict
        ? 'legacy history revision sources disagree; automatic migration is blocked pending owner arbitration'
        : 'legacy history requires owner arbitration; no ledger or v2 sidecar state was changed',
      {
        reportPath: report,
        markerPath: marker.path,
        conflicts: marker.value.conflicts,
        revisionConflict,
        revisionProblems: marker.value.revisionProblems ?? [],
        revisionSources: marker.value.revisionSources ?? [],
        highestSourceRevision: marker.value.migrationRevision ?? null,
        sidecarRevision: inspected.state.revision,
        // Read-only diagnostics: the original v1 sidecar is never rewritten here.
        sources: { sidecar: 'present', oplog: 'inspected', ledger: 'inspected', journal: 'inspected' },
      },
    );
  }

  faultHook?.('migration-before-ledger');
  const importResult = importLegacyLedgerEntries(workspaceRoot, projectId, marker.value);
  faultHook?.('migration-after-ledger');
  const hash = authoritativeEditStateHash(project);
  const migrated = {
    ...emptyState(projectId, hash),
    // The audited revision is used only when every source agrees; a disagreement
    // throws above rather than silently adopting the minimum or the maximum.
    revision: isRevision(revisionAudit.maximum) ? revisionAudit.maximum : inspected.state.revision,
    externalChangeCount: Number.isInteger(inspected.state.externalChangeCount)
      ? inspected.state.externalChangeCount
      : 0,
    initializedAt: isTimestamp(inspected.state.initializedAt) ? inspected.state.initializedAt : new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    lastCommandId:
      [...inspected.state.appliedCommands].reverse().find((entry) => typeof entry.commandId === 'string')?.commandId ?? null,
    appliedCommands: [],
    legacyTimelineHash: inspected.state.timelineHash,
    migratedFrom: LEGACY_STATE_SCHEMA_VERSION,
    legacyHistoryUnverifiable: marker.value.unverifiableCount > 0,
    recoveryUnverified: marker.value.unverifiableCount > 0,
    migrationConflict: false,
    recoveryConflict: false,
    legacyBackup: backup,
    legacyMigrationReport: paths.report,
  };
  // Re-read the ledger and import the capped audit index from it. The ledger is
  // authoritative and the index remains explicitly capped.
  const ledger = readLedgerDetailed(workspaceRoot, projectId);
  migrated.appliedCommands = ledger.entries
    .filter((entry) => !entry.legacyRecordUnverifiable)
    .slice(-APPLIED_HISTORY_LIMIT);
  migrated.appliedHistoryTruncated = ledger.entries.length > APPLIED_HISTORY_LIMIT;
  migrated.appliedHistoryEvictedCount = Math.max(0, ledger.entries.length - APPLIED_HISTORY_LIMIT);
  writeStateFile(file, workspaceRoot, projectId, migrated);
  faultHook?.('migration-after-sidecar');
  const report = writeMigrationReport(workspaceRoot, projectId, {
    ...marker.value,
    status: 'DONE',
    completedAt: new Date().toISOString(),
    importedLedgerEntries: importResult.imported,
    existingLedgerEntries: importResult.existing,
    stateSchemaVersion: STATE_SCHEMA_VERSION,
  });
  migrated.legacyMigrationReport = report;
  writeStateFile(file, workspaceRoot, projectId, migrated);
  faultHook?.('migration-before-final-marker');
  writeMigrationMarker(workspaceRoot, projectId, {
    ...marker.value,
    status: 'DONE',
    completedAt: new Date().toISOString(),
  });
  faultHook?.('migration-after-final-marker');
  writeMigrationMarker(workspaceRoot, projectId, {
    ...marker.value,
    status: 'DONE_PENDING_AUDIT',
    completedAt: new Date().toISOString(),
  });
  appendOpLog(workspaceRoot, projectId, {
    type: 'state-migrated',
    revision: migrated.revision,
    previousSchemaVersion: inspected.state.schemaVersion,
    legacyTimelineHash: inspected.state.timelineHash,
    stateHash: hash,
    hashVersion: EDIT_STATE_HASH_VERSION,
    sourceRecordCount: marker.value.sourceRecordCount,
    verifiableCount: marker.value.verifiableCount,
    unverifiableCount: marker.value.unverifiableCount,
    backupPath: backup.path,
    backupSha256: backup.sha256,
    migrationId: marker.value.migrationId,
    at: new Date().toISOString(),
  });
  writeMigrationMarker(workspaceRoot, projectId, {
    ...marker.value,
    status: 'DONE',
    completedAt: new Date().toISOString(),
  });
  faultHook?.('migration-after-audit');
  return { state: migrated, backup, report, marker: marker.path, imported: importResult.imported };
}

/**
 * Rebuild idempotency history from a complete op log. This is a lower-level
 * helper; `loadEditState` owns the write/locking context.
 */
export function recoverStateFromOpLog(workspaceRoot, projectId, project, { reason }) {
  const oplog = readOpLogStrict(workspaceRoot, projectId);
  if (oplog.corruptLines.length > 0) {
    throw new EditStateError('STATE_CORRUPTED', 'op log is corrupt; refusing recovery', {
      corruptLines: oplog.corruptLines.slice(0, 10),
      reason,
    });
  }
  if (!oplog.exists || oplog.entries.length === 0) return null;
  const revision = oplog.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1);
  if (revision < 0) return null;
  const hash = authoritativeEditStateHash(project);
  const verified = [...oplog.entries]
    .reverse()
    .find((entry) =>
      entry?.type === 'command-applied' &&
      entry.hashVersion === EDIT_STATE_HASH_VERSION &&
      entry.stateHash === hash,
    );
  const state = {
    ...emptyState(projectId, hash),
    revision,
    recoveredFrom: 'oplog',
    recoveryReason: reason,
    recoveryUnverified: !verified,
  };
  // R00.2.5-T02: a lock command journals the complete resulting LockSet in its
  // op-log entry (`locksAfter`). Recovery takes the newest one instead of
  // silently resetting the project to "nothing is locked".
  const lockSnapshot = [...oplog.entries]
    .reverse()
    .find((entry) => entry?.type === 'command-applied' && entry.locksAfter !== undefined);
  if (lockSnapshot) state.locks = normalizeLockSet(lockSnapshot.locksAfter);
  return { state, revision, hash, lastVerified: verified ?? null, oplog };
}

function hasPreparedJournal(workspaceRoot, projectId) {
  try {
    const journals = listJournals(workspaceRoot, projectId);
    return journals.find((txn) => txn.state === 'prepared') ?? null;
  } catch (error) {
    throw new EditStateError('RECOVERY_FAILED', `journal inventory failed: ${error.message}`, { cause: error.code });
  }
}

function journalEvidence(workspaceRoot, projectId) {
  try {
    const journals = listJournals(workspaceRoot, projectId);
    return {
      journals,
      maximumRevision: journals.reduce((maximum, txn) => Math.max(maximum, maxRevision(txn)), -1),
      prepared: journals.filter((txn) => txn.state === 'prepared'),
      conflicts: journals.filter((txn) => txn.state === 'conflict' || txn.state === 'RECOVERY_CONFLICT'),
      error: null,
    };
  } catch (error) {
    return { journals: [], maximumRevision: -1, prepared: [], conflicts: [], error };
  }
}

function historySnapshot(workspaceRoot, projectId, project, inspected) {
  const oplog = readOpLogStrict(workspaceRoot, projectId);
  const ledger = readLedgerDetailed(workspaceRoot, projectId);
  const journals = journalEvidence(workspaceRoot, projectId);
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  const migrationMarker = lstatOrNull(paths.pending) !== null;
  const migrationReport = lstatOrNull(paths.report) !== null;
  const highestSourceRevision = Math.max(
    inspected.state?.revision ?? -1,
    oplog.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1),
    ledger.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1),
    journals.maximumRevision,
  );
  return {
    project,
    inspected,
    oplog,
    ledger,
    journals,
    migrationMarker,
    migrationReport,
    highestSourceRevision,
    anyHistory:
      inspected.status === 'ok' ||
      inspected.status === 'legacy' ||
      oplog.entries.length > 0 ||
      ledger.entries.length > 0 ||
      journals.journals.length > 0 ||
      migrationMarker ||
      migrationReport,
  };
}

/**
 * Classify one append-only history source by FILE STATE, not by how many records
 * happened to parse.
 *
 * `absent`  — the file does not exist at all
 * `empty`   — the file exists but carries no record
 * `torn`    — the file ends with an unterminated record (repairable only by the
 *             journal protocol, never by ignoring it)
 * `damaged` — the file exists and cannot be verified (corrupted terminated line)
 * `present` — the file exists and at least one record is verifiable
 *
 * The second independent review found that only the parsed-record count was used,
 * so a damaged ledger counted as "no history" and the project was re-initialized
 * at revision 0.
 */
export function classifyHistorySource({ exists = false, bytes = 0, entries = [], hardCorruption = [], tail = null, issues = [] } = {}) {
  if (!exists) return 'absent';
  if (hardCorruption.length > 0 || issues.length > 0) return 'damaged';
  if (tail?.invalid) return 'torn';
  if (bytes === 0 || entries.length === 0) return 'empty';
  return 'present';
}

function historySources(snapshot) {
  const inspected = snapshot.inspected;
  const sidecarStatus =
    inspected.status === 'missing'
      ? 'absent'
      : inspected.status === 'ok' || inspected.status === 'legacy'
        ? 'present'
        : 'damaged';
  return {
    sidecar: sidecarStatus,
    oplog: classifyHistorySource({
      exists: snapshot.oplog.exists,
      bytes: snapshot.oplog.bytes ?? 0,
      entries: snapshot.oplog.entries,
      hardCorruption: snapshot.oplog.hardCorruption ?? snapshot.oplog.corruptLines.filter((line) => !line.tornTail),
      issues: snapshot.oplog.issues ?? [],
      tail: snapshot.oplog.tail,
    }),
    ledger: classifyHistorySource({
      exists: snapshot.ledger.exists,
      bytes: snapshot.ledger.bytes ?? 0,
      entries: snapshot.ledger.entries,
      hardCorruption: snapshot.ledger.hardCorruption,
      tail: snapshot.ledger.tail,
      issues: snapshot.ledger.issues,
    }),
    journal: snapshot.journals.error
      ? 'damaged'
      : snapshot.journals.journals.length > 0
        ? 'present'
        : 'absent',
    migrationMarker: snapshot.migrationMarker ? 'present' : 'absent',
    migrationReport: snapshot.migrationReport ? 'present' : 'absent',
  };
}

/** Normalise a sidecar index entry into a strict, appendable ledger record. */
function ledgerEnvelopeFromIndexEntry(entry, projectId) {
  const validated = validateLedgerEntry(
    {
      schemaVersion: LEDGER_SCHEMA_VERSION,
      fingerprintVersion: entry.fingerprintVersion ?? FINGERPRINT_VERSION,
      fingerprint: entry.fingerprint,
      commandId: entry.commandId,
      idempotencyKey: entry.idempotencyKey,
      projectId: entry.projectId ?? projectId,
      operationType: entry.operationType,
      revisionBefore: isRevision(entry.revisionBefore) ? entry.revisionBefore : null,
      revisionAfter: isRevision(entry.revisionAfter) ? entry.revisionAfter : null,
      appliedAt: isTimestamp(entry.appliedAt) ? entry.appliedAt : null,
      txnId: typeof entry.txnId === 'string' ? entry.txnId : null,
      result: entry.result,
    },
    { allowPreStrictSchema: false },
  );
  return validated.ok ? validated.value : null;
}

/**
 * Cross-check a strictly valid v2 sidecar against every other history source.
 *
 * A schema-valid sidecar only proves the SHAPE of the file. The second
 * independent review reproduced that a missing ledger made every recorded command
 * look new again, so the same edit was executed twice against FreeCut. History is
 * therefore only treated as complete when the ledger, the op log and the journal
 * agree with the sidecar.
 *
 * `fail-closed` here means: a conflicting source blocks new writes, and a missing
 * source blocks new writes while its verifiable records are restored append-only.
 * Nothing is ever deleted or rewritten.
 */
function auditV2History(workspaceRoot, projectId, state) {
  const oplog = readOpLogStrict(workspaceRoot, projectId);
  const ledger = readLedgerDetailed(workspaceRoot, projectId);
  const journals = journalEvidence(workspaceRoot, projectId);
  const claimed = Array.isArray(state.appliedCommands) ? state.appliedCommands : [];
  const sources = {
    oplog: classifyHistorySource({
      exists: oplog.exists,
      bytes: oplog.bytes ?? 0,
      entries: oplog.entries,
      hardCorruption: oplog.hardCorruption ?? oplog.corruptLines.filter((line) => !line.tornTail),
      issues: oplog.issues ?? [],
      tail: oplog.tail,
    }),
    ledger: classifyHistorySource({
      exists: ledger.exists,
      bytes: ledger.bytes ?? 0,
      entries: ledger.entries,
      hardCorruption: ledger.hardCorruption,
      tail: ledger.tail,
      issues: ledger.issues,
    }),
    journal: journals.error ? 'damaged' : journals.journals.length > 0 ? 'present' : 'absent',
  };
  const audit = {
    sources,
    claimedCount: claimed.length,
    ledgerEntryCount: ledger.entries.length,
    ledgerMaxRevision: ledger.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1),
    repairs: [],
    fingerprintConflicts: [],
    recoveryUnverified: state.recoveryUnverified === true,
    recoveryConflict: state.recoveryConflict === true,
    ledgerAhead: false,
    reasons: [],
  };

  if (journals.error) {
    audit.recoveryConflict = true;
    audit.reasons.push('journal-inventory-failed');
  }
  if (journals.conflicts.length > 0) {
    audit.recoveryConflict = true;
    audit.reasons.push('journal-conflict');
  }
  if (sources.ledger === 'damaged') {
    audit.recoveryConflict = true;
    audit.reasons.push('ledger-damaged');
  }
  if (sources.oplog === 'damaged') {
    audit.recoveryConflict = true;
    audit.reasons.push('oplog-damaged');
  }

  // RISK-20: the sidecar's appliedCommands list is a 200-entry convenience
  // index, so it cannot prove that the unbounded ledger was not truncated. The
  // stored anchor names how many ledger records the sidecar has observed and the
  // chain head over their identities. Fewer records than claimed, or a different
  // identity sequence, is refused instead of being read as "no history".
  const storedAnchor = state.historyAnchor;
  if (isObject(storedAnchor) && storedAnchor.version === HISTORY_ANCHOR_VERSION) {
    if (ledger.entries.length < storedAnchor.ledgerEntryCount) {
      audit.recoveryConflict = true;
      audit.recoveryUnverified = true;
      audit.reasons.push('ledger-history-truncated');
    } else if (ledgerAnchorHash(ledger.entries.slice(0, storedAnchor.ledgerEntryCount)) !== storedAnchor.ledgerHeadHash) {
      audit.recoveryConflict = true;
      audit.recoveryUnverified = true;
      audit.reasons.push('ledger-anchor-mismatch');
    } else if (ledger.entries.length === storedAnchor.ledgerEntryCount) {
      audit.historyAnchor = storedAnchor;
    } else {
      // The ledger holds records the sidecar has not committed yet: keep the
      // chain but re-anchor on everything the ledger actually contains so the
      // next write extends the real sequence instead of re-using an index.
      audit.historyAnchor = historyAnchorFor(ledger.entries);
      audit.reasons.push('ledger-ahead-of-anchor');
    }
  } else {
    audit.historyAnchor = historyAnchorFor(ledger.entries);
    if (storedAnchor !== undefined) audit.reasons.push('history-anchor-invalid');
  }
  if (audit.recoveryConflict) return audit;

  const byKey = new Map();
  const duplicates = [];
  for (const entry of ledger.entries) {
    const key = ledgerStableKey(entry);
    if (byKey.has(key)) duplicates.push(key);
    byKey.set(key, entry);
  }
  if (duplicates.length > 0) {
    audit.recoveryConflict = true;
    audit.reasons.push('ledger-duplicate-identity');
    return audit;
  }

  if (claimed.length === 0 && state.revision === 0) {
    const ledgerHasHistory = ledger.entries.some(
      (entry) =>
        (isRevision(entry.revisionAfter) && entry.revisionAfter > 0) ||
        (isRevision(entry.revisionBefore) && entry.revisionBefore > 0),
    );
    if (ledgerHasHistory) {
      audit.recoveryUnverified = true;
      audit.reasons.push('sidecar-behind-ledger');
    }
    if (sources.ledger === 'empty' || sources.oplog === 'empty') {
      audit.recoveryUnverified = true;
      audit.reasons.push('empty-history-source');
    }
    return audit;
  }

  for (const entry of claimed) {
    const key = ledgerStableKey(entry);
    const existing = byKey.get(key);
    if (!existing) {
      const envelope = ledgerEnvelopeFromIndexEntry(entry, projectId);
      if (envelope) {
        audit.repairs.push(envelope);
        audit.reasons.push('claimed-record-missing-from-ledger');
      } else {
        audit.recoveryConflict = true;
        audit.reasons.push('claimed-record-unverifiable');
      }
      audit.recoveryUnverified = true;
      continue;
    }
    if (existing.fingerprint !== entry.fingerprint) {
      audit.fingerprintConflicts.push(key);
      audit.recoveryConflict = true;
      audit.reasons.push('ledger-fingerprint-conflict');
    }
  }
  if (sources.ledger !== 'present') {
    audit.recoveryUnverified = true;
    audit.reasons.push('ledger-incomplete');
  }
  if (sources.oplog !== 'present') {
    audit.recoveryUnverified = true;
    audit.reasons.push('oplog-incomplete');
  }
  if (audit.ledgerMaxRevision > state.revision) {
    audit.ledgerAhead = true;
    audit.recoveryUnverified = true;
    audit.reasons.push('ledger-ahead-of-sidecar');
  }
  return audit;
}

/** Restore verifiable records by APPENDING them. Never rewrite or delete. */
function appendLedgerRepairs(workspaceRoot, projectId, entries) {
  if (entries.length === 0) return 0;
  const file = path.join(editStateDir(workspaceRoot, projectId), 'idempotency.jsonl');
  const parsed = parseJsonLines(file);
  if (parsed.issues.length > 0 || parsed.tail?.invalid) {
    throw new EditStateError('STATE_CORRUPTED', 'refusing to repair a damaged ledger', { file });
  }
  const prefix = parsed.exists && parsed.bytes > 0 && !parsed.endedWithNewline ? '\n' : '';
  appendFileDurable(workspaceRoot, file, `${prefix}${entries.map((entry) => `${JSON.stringify(entry)}\n`).join('')}`);
  return entries.length;
}

/**
 * Audit the revisions claimed by every source BEFORE a legacy migration.
 *
 * The second independent review reproduced that migration used only
 * `v1Sidecar.revision`. A higher op-log/ledger/journal revision was ignored, so a
 * project reopened at a revision that never existed. Neither the minimum nor the
 * maximum is a resolution: a disagreement means history was lost or forked.
 */
function legacyRevisionAudit(v1State, oplog, ledger, journals, projectId) {
  const v1Revision = v1State.revision;
  const sources = [
    { name: 'v1-sidecar', revision: v1Revision },
    { name: 'oplog', revision: oplog.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1) },
    { name: 'ledger', revision: ledger.entries.reduce((maximum, entry) => Math.max(maximum, maxRevision(entry)), -1) },
    { name: 'journal', revision: journals.maximumRevision },
  ].filter((source) => isRevision(source.revision));

  const maximum = sources.reduce((highest, source) => Math.max(highest, source.revision), -1);
  const problems = [];

  for (const source of sources) {
    if (source.name === 'v1-sidecar') continue;
    if (source.revision > v1Revision) {
      problems.push({
        reason: 'source-revision-higher-than-sidecar',
        source: source.name,
        revision: source.revision,
        sidecarRevision: v1Revision,
      });
    }
  }

  const byCommand = new Map();
  for (const record of v1State.appliedCommands ?? []) {
    if (record?.projectId !== undefined && record.projectId !== projectId) {
      problems.push({
        reason: 'record-project-mismatch',
        commandId: typeof record.commandId === 'string' ? record.commandId : null,
        recordProjectId: record.projectId,
      });
    }
    if (isRevision(record?.revisionBefore) && isRevision(record?.revisionAfter) && record.revisionAfter < record.revisionBefore) {
      problems.push({
        reason: 'revision-inverted',
        commandId: typeof record.commandId === 'string' ? record.commandId : null,
        revisionBefore: record.revisionBefore,
        revisionAfter: record.revisionAfter,
      });
    }
    if (isRevision(record?.revisionAfter) && record.revisionAfter > v1Revision) {
      problems.push({
        reason: 'record-revision-above-sidecar',
        commandId: typeof record.commandId === 'string' ? record.commandId : null,
        revisionAfter: record.revisionAfter,
        sidecarRevision: v1Revision,
      });
    }
    if (typeof record?.commandId === 'string') {
      if (!byCommand.has(record.commandId)) byCommand.set(record.commandId, []);
      byCommand.get(record.commandId).push({
        source: 'v1-appliedCommands',
        revisionAfter: isRevision(record.revisionAfter) ? record.revisionAfter : null,
      });
    }
  }
  for (const record of oplog.entries) {
    if (record?.type !== 'command-applied' || typeof record.commandId !== 'string') continue;
    if (!byCommand.has(record.commandId)) continue;
    byCommand.get(record.commandId).push({
      source: 'oplog-command-applied',
      revisionAfter: isRevision(record.revisionAfter) ? record.revisionAfter : null,
    });
  }
  for (const [commandId, records] of byCommand) {
    const values = new Set(records.filter((record) => isRevision(record.revisionAfter)).map((record) => record.revisionAfter));
    if (values.size > 1) {
      problems.push({
        reason: 'command-revision-disagreement',
        commandId,
        revisions: [...values].sort((a, b) => a - b),
        sources: records.map((record) => record.source),
      });
    }
  }

  return {
    conflict: problems.length > 0,
    problems,
    sources,
    maximum,
    v1Revision,
    revisionConflict: problems.length > 0,
  };
}

function importOplogHistoryToLedger(workspaceRoot, projectId, oplogEntries) {
  const candidates = buildMigrationCandidates({ appliedCommands: [] }, oplogEntries, projectId);
  const identityFailures = candidates.filter((entry) => !entry.ok);
  if (identityFailures.length > 0) {
    return { unverifiable: true, imported: 0, identityFailures: identityFailures.length };
  }
  const grouped = new Map();
  for (const candidate of candidates) {
    const key = ledgerStableKey(candidate.entry);
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(candidate);
  }
  const expected = [];
  for (const [key, records] of grouped) {
    const verifiable = records.filter((record) => record.verifiable);
    const pool = verifiable.length > 0 ? verifiable : records;
    if (new Set(pool.map((record) => canonicalRecordHash(record.entry))).size > 1) {
      throw new EditStateError('STATE_CORRUPTED', 'op-log history contains conflicting records for one identity', { key });
    }
    expected.push(pool[0].entry);
  }
  if (expected.length === 0) return { unverifiable: false, imported: 0 };
  const file = path.join(editStateDir(workspaceRoot, projectId), 'idempotency.jsonl');
  let parsed = parseJsonLines(file);
  if (parsed.issues.length > 0 || parsed.tail?.invalid) {
    throw new EditStateError('STATE_CORRUPTED', 'ledger is damaged while rebuilding op-log history');
  }
  const existing = [];
  for (const item of parsed.entries) {
    const validated = validateLedgerEntry(item.value);
    if (!validated.ok) throw new EditStateError('STATE_CORRUPTED', 'existing ledger entry is invalid');
    existing.push(validated.value);
  }
  const byKey = new Map(existing.map((entry) => [ledgerStableKey(entry), entry]));
  const missing = [];
  for (const entry of expected) {
    const key = ledgerStableKey(entry);
    const current = byKey.get(key);
    if (!current) missing.push(entry);
    else if (canonicalRecordHash(current) !== canonicalRecordHash(entry)) {
      throw new EditStateError('STATE_CORRUPTED', 'op-log history conflicts with the existing ledger', { key });
    }
  }
  if (missing.length > 0) {
    const prefix = parsed.exists && parsed.bytes > 0 && !parsed.endedWithNewline ? '\n' : '';
    appendFileDurable(workspaceRoot, file, `${prefix}${missing.map((entry) => `${JSON.stringify(entry)}\n`).join('')}`);
  }
  return { unverifiable: expected.some((entry) => entry.legacyRecordUnverifiable), imported: missing.length };
}

function recoverToState(workspaceRoot, projectId, snapshot, reason) {
  const hash = authoritativeEditStateHash(snapshot.project);
  if (snapshot.ledger.hardCorruption.length > 0 || snapshot.ledger.tail?.invalid) {
    throw new EditStateError('STATE_CORRUPTED', 'idempotency ledger is corrupt; recovery is unsafe', {
      issues: snapshot.ledger.hardCorruption.slice(0, 10),
      tail: snapshot.ledger.tail,
      reason,
    });
  }
  // RISK-21: a torn tail is only repaired when the exact expected record can be
  // proven from the journal. Middle damage (issues before the tail) is never
  // repaired automatically; an unprovable tail leaves the file untouched.
  const hardOplogDamage = snapshot.oplog.corruptLines.filter((line) => !line.tornTail);
  const tornOplogTail = snapshot.oplog.corruptLines.some((line) => line.tornTail);
  if (hardOplogDamage.length > 0) {
    throw new EditStateError('STATE_CORRUPTED', 'op log has corruption before its tail; recovery is unsafe', {
      corruptLines: hardOplogDamage.slice(0, 10),
      reason,
    });
  }
  let oplogTailRepair = null;
  let historySource = snapshot.oplog;
  if (tornOplogTail) {
    oplogTailRepair = repairProvableTornTail(
      workspaceRoot,
      snapshot.oplog.file,
      snapshot.oplog.entries,
      (entry) => `${entry?.type ?? '?'}\u0000${entry?.revision ?? entry?.revisionAfter ?? '?'}\u0000${entry?.at ?? ''}`,
    );
    historySource = readOpLogStrict(workspaceRoot, projectId);
    if (historySource.corruptLines.length > 0) {
      throw new EditStateError('STATE_CORRUPTED', 'op log still damaged after provable torn-tail repair', {
        corruptLines: historySource.corruptLines.slice(0, 10),
        reason,
      });
    }
  }
  const verified = [...historySource.entries]
    .reverse()
    .find((entry) =>
      entry?.type === 'command-applied' &&
      entry.hashVersion === EDIT_STATE_HASH_VERSION &&
      entry.stateHash === hash,
    );
  const ledgerRebuild =
    historySource.entries.length > 0
      ? importOplogHistoryToLedger(workspaceRoot, projectId, historySource.entries)
      : { unverifiable: false, imported: 0 };
  return {
    ...emptyState(projectId, hash),
    revision: Math.max(0, snapshot.highestSourceRevision),
    recoveredFrom: verified ? 'oplog' : 'history-summary',
    recoveryReason: reason,
    recoveryEvidence: oplogTailRepair
      ? { tornTail: 'quarantined-and-truncated', quarantined: oplogTailRepair.quarantined }
      : null,
    recoveryUnverified: !verified,
    legacyHistoryUnverifiable:
      ledgerRebuild.unverifiable ||
      snapshot.ledger.entries.some((entry) => entry.legacyRecordUnverifiable) ||
      snapshot.migrationReport,
    recoveryConflict: snapshot.journals.conflicts.length > 0,
  };
}

function persistRecoveredState(workspaceRoot, projectId, state, reason) {
  const file = editStatePath(workspaceRoot, projectId);
  writeStateFile(file, workspaceRoot, projectId, state);
  appendOpLog(workspaceRoot, projectId, {
    type: 'state-recovered',
    revision: state.revision,
    stateHash: state.authoritativeHash,
    hashVersion: EDIT_STATE_HASH_VERSION,
    recoveryUnverified: state.recoveryUnverified,
    reason,
    at: new Date().toISOString(),
  });
}

function finalizeMigrationAfterStateCommit(workspaceRoot, projectId, state) {
  const paths = legacyMigrationPaths(workspaceRoot, projectId);
  const marker = inspectMigrationPending(workspaceRoot, projectId);
  if (!marker) return { state, report: null };
  const reportExists = lstatOrNull(paths.report) !== null;
  if (marker.value.status === 'DONE' && reportExists) return { state, report: null };
  if (marker.value.status === 'DONE_PENDING_AUDIT' && reportExists) {
    const report = JSON.parse(fs.readFileSync(paths.report, 'utf8'));
    const oplog = readOpLogStrict(workspaceRoot, projectId);
    const auditExists = oplog.entries.some(
      (entry) => entry.type === 'state-migrated' && entry.migrationId === marker.value.migrationId,
    );
    if (!auditExists) {
      appendOpLog(workspaceRoot, projectId, {
        type: 'state-migrated',
        revision: state.revision,
        previousSchemaVersion: LEGACY_STATE_SCHEMA_VERSION,
        legacyTimelineHash: state.legacyTimelineHash ?? null,
        stateHash: state.authoritativeHash,
        hashVersion: EDIT_STATE_HASH_VERSION,
        sourceRecordCount: marker.value.sourceRecordCount,
        verifiableCount: marker.value.verifiableCount,
        unverifiableCount: marker.value.unverifiableCount,
        backupPath: marker.value.backup?.path ?? null,
        backupSha256: marker.value.backup?.sha256 ?? null,
        migrationId: marker.value.migrationId,
        at: new Date().toISOString(),
        resumedAfterInterruption: true,
      });
    }
    writeMigrationMarker(workspaceRoot, projectId, {
      ...marker.value,
      status: 'DONE',
      completedAt: new Date().toISOString(),
    });
    return { state, report: report.path ?? paths.report };
  }
  if (marker.value.requiresOwner || marker.value.status === 'OWNER_REVIEW_REQUIRED') {
    return {
      state: { ...state, migrationConflict: true, recoveryConflict: true },
      report: marker.path,
    };
  }
  if (marker.value.status !== 'DONE') {
    try {
      importLegacyLedgerEntries(workspaceRoot, projectId, marker.value);
    } catch (error) {
      throw new EditStateError('MIGRATION_CONFLICT', `migration finalization failed: ${error.message}`, {
        markerPath: marker.path,
      });
    }
  }
  const report = writeMigrationReport(workspaceRoot, projectId, {
    ...marker.value,
    status: 'DONE',
    completedAt: new Date().toISOString(),
    finalizedAfterSidecarCommit: true,
  });
  writeMigrationMarker(workspaceRoot, projectId, { ...marker.value, status: 'DONE', completedAt: new Date().toISOString() });
  return {
    state: {
      ...state,
      legacyMigrationReport: report,
      updatedAt: new Date().toISOString(),
    },
    report,
  };
}

/**
 * Load (and, under the caller's project lock, repair) the edit state.
 */
export function loadEditState(
  workspaceRoot,
  projectId,
  project,
  { persistDrift = true, reason = 'load', faultHook = null } = {},
) {
  assertSafeDirectoryPath(workspaceRoot, editStateDir(workspaceRoot, projectId), { allowMissing: true });
  const file = editStatePath(workspaceRoot, projectId);
  const inspected = inspectStateFile(file);
  const hash = authoritativeEditStateHash(project);
  const pending = hasPreparedJournal(workspaceRoot, projectId);
  if (pending) {
    throw new EditStateError('RECOVERY_REQUIRED', 'a prepared journal must be reconciled before state loading', {
      txnId: pending.txnId,
    });
  }
  if (
    inspected.status === 'invalid-schema' &&
    typeof inspected.rawState?.projectId === 'string' &&
    inspected.rawState.projectId !== projectId
  ) {
    throw new EditStateError(
      'PROJECT_STATE_UNREADABLE',
      `sidecar belongs to project "${inspected.rawState.projectId}" but was loaded for "${projectId}"`,
    );
  }
  const journalsNow = journalEvidence(workspaceRoot, projectId);
  const recoveryConflict = journalsNow.conflicts.length > 0;

  if (inspected.status === 'legacy') {
    if (inspected.state.projectId !== projectId) {
      throw new EditStateError('PROJECT_STATE_UNREADABLE', 'legacy sidecar projectId does not match the project');
    }
    const migrated = migrateLegacyState(workspaceRoot, projectId, inspected, project, { faultHook });
    return {
      state: migrated.state,
      drift: false,
      previousRevision: inspected.state.revision,
      hash,
      recovered: false,
      migrated: true,
      migration: migrated,
    };
  }

  if (inspected.status === 'ok') {
    if (inspected.state.projectId !== projectId) {
      throw new EditStateError('PROJECT_STATE_UNREADABLE', 'sidecar projectId does not match the requested project');
    }

    // A schema-valid sidecar is not proof that history is intact. Cross-check the
    // ledger, the op log and the journal, repair only by appending, and gate new
    // writes when anything is missing or contradictory.
    const audit = auditV2History(workspaceRoot, projectId, inspected.state);
    const unverifiable = ['oplog', 'ledger'].filter((name) => audit.sources[name] === 'damaged');
    if (unverifiable.length > 0) {
      throw new EditStateError(
        'STATE_CORRUPTED',
        `history source(s) ${unverifiable.join(', ')} exist but cannot be verified; refusing to load or rewrite state`,
        {
          sources: audit.sources,
          damagedSources: unverifiable,
          reason: 'history-source-damaged',
          ledgerEntries: audit.ledgerEntryCount,
        },
      );
    }
    if (audit.repairs.length > 0) {
      appendLedgerRepairs(workspaceRoot, projectId, audit.repairs);
    }
    const audited = {
      ...inspected.state,
      revision: audit.ledgerAhead
        ? Math.max(inspected.state.revision, audit.ledgerMaxRevision)
        : inspected.state.revision,
      historyAnchor: audit.historyAnchor ?? inspected.state.historyAnchor,
      recoveryUnverified: audit.recoveryUnverified,
      recoveryConflict: audit.recoveryConflict,
    };
    const auditChangedState =
      audited.revision !== inspected.state.revision ||
      JSON.stringify(audited.historyAnchor) !== JSON.stringify(inspected.state.historyAnchor) ||
      audited.recoveryUnverified !== inspected.state.recoveryUnverified ||
      audited.recoveryConflict !== inspected.state.recoveryConflict;

    if (audited.authoritativeHash === hash) {
      const finalized = finalizeMigrationAfterStateCommit(workspaceRoot, projectId, audited);
      const nextState = finalized.state !== audited ? finalized.state : audited;
      if ((finalized.report && finalized.state !== inspected.state) || auditChangedState) {
        writeStateFile(file, workspaceRoot, projectId, nextState);
      }
      return {
        state: recoveryConflict
          ? { ...nextState, recoveryConflict: true }
          : nextState,
        drift: false,
        previousRevision: inspected.state.revision,
        hash,
        recovered: false,
        migrated: false,
        historyAudit: audit,
      };
    }
    const previousRevision = audited.revision;
    const next = {
      ...audited,
      revision: audited.revision + 1,
      authoritativeHash: hash,
      timelineHash: hash,
      updatedAt: new Date().toISOString(),
      externalChangeCount: inspected.state.externalChangeCount + 1,
      recoveryConflict: audited.recoveryConflict || recoveryConflict,
    };
    if (persistDrift) {
      writeStateFile(file, workspaceRoot, projectId, next);
      appendOpLog(workspaceRoot, projectId, {
        type: 'external-change',
        revisionBefore: previousRevision,
        revisionAfter: next.revision,
        previousStateHash: inspected.state.authoritativeHash,
        stateHash: hash,
        hashVersion: EDIT_STATE_HASH_VERSION,
        at: next.updatedAt,
        note: 'timeline changed outside the command layer; revision advanced before validation',
      });
    }
    return { state: next, drift: true, previousRevision, hash, recovered: false, migrated: false, historyAudit: audit };
  }

  const snapshot = historySnapshot(workspaceRoot, projectId, project, inspected);
  const sources = historySources(snapshot);
  let quarantined = null;
  if (inspected.status === 'corrupt-json' || inspected.status === 'invalid-schema') {
    if (inspected.bytes) {
      quarantined = quarantineBytes(
        workspaceRoot,
        editStateDir(workspaceRoot, projectId),
        'edit-state.invalid',
        inspected.bytes,
      );
    } else if (fs.existsSync(file)) {
      quarantined = quarantineFile(
        workspaceRoot,
        file,
        editStateDir(workspaceRoot, projectId),
        'edit-state.invalid',
      );
    }
  }

  // A history source that exists but cannot be verified blocks everything. The
  // damaged file is never rewritten, truncated or replaced by an empty ledger.
  const chronicDamage = ['oplog', 'ledger', 'journal'].filter((name) => sources[name] === 'damaged');
  if (chronicDamage.length > 0) {
    throw new EditStateError(
      'STATE_CORRUPTED',
      `history source(s) ${chronicDamage.join(', ')} exist but cannot be verified; refusing to initialize or rewrite state`,
      {
        status: inspected.status,
        detail: inspected.detail ?? null,
        quarantined,
        sources,
        reason: 'history-source-damaged',
        damagedSources: chronicDamage,
      },
    );
  }

  const verifiableHistory =
    sources.oplog === 'present' ||
    sources.ledger === 'present' ||
    sources.journal === 'present' ||
    sources.migrationMarker === 'present' ||
    sources.migrationReport === 'present';

  if (!verifiableHistory) {
    const anyPresent = Object.values(sources).some((value) => value !== 'absent');
    if (inspected.status !== 'missing' || anyPresent) {
      throw new EditStateError(
        'STATE_CORRUPTED',
        `sidecar is ${inspected.status} and no verifiable history exists; refusing to initialize revision 0`,
        {
          status: inspected.status,
          detail: inspected.detail ?? null,
          quarantined,
          sources,
          reason: anyPresent ? 'history-exists-but-unverifiable' : 'sidecar-unverifiable-without-history',
        },
      );
    }
    // Every history source is genuinely absent: this is a first initialization.
    const fresh = emptyState(projectId, hash);
    writeStateFile(file, workspaceRoot, projectId, fresh);
    appendOpLog(workspaceRoot, projectId, {
      type: 'state-initialized',
      revision: 0,
      stateHash: hash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      at: fresh.initializedAt,
    });
    return { state: fresh, drift: false, previousRevision: null, hash, recovered: false, migrated: false };
  }

  const recovered = recoverToState(workspaceRoot, projectId, snapshot, `sidecar-${inspected.status}-${reason}`);
  persistRecoveredState(workspaceRoot, projectId, recovered, `sidecar-${inspected.status}-${reason}`);
  return {
    state: recovered,
    drift: false,
    previousRevision: inspected.state?.revision ?? null,
    hash,
    recovered: true,
    migrated: false,
    quarantined,
    sources,
  };
}

export function saveEditState(workspaceRoot, projectId, state) {
  writeStateFile(editStatePath(workspaceRoot, projectId), workspaceRoot, projectId, state);
}

export function findAppliedCommand(state, command) {
  const entries = Array.isArray(state?.appliedCommands) ? state.appliedCommands : [];
  const matching = entries.filter(
    (entry) => entry.commandId === command.commandId || entry.idempotencyKey === command.idempotencyKey,
  );
  if (matching.length === 0) return { duplicate: false };
  if (matching.length > 1) return { duplicate: true, sameWork: false, reason: 'ambiguous-history', entry: matching[0] };
  const entry = matching[0];
  if (!isRequestFingerprint(entry.fingerprint)) {
    return { duplicate: true, sameWork: false, reason: 'legacy-record-unverifiable', entry };
  }
  const fingerprint = requestFingerprint(command);
  const sameWork = entry.fingerprint === fingerprint;
  return {
    duplicate: true,
    sameWork,
    reason: sameWork ? null : entry.commandId === command.commandId
      ? 'command-id-content-mismatch'
      : 'idempotency-key-content-mismatch',
    entry,
  };
}

export function recordApplied(state, command, result, { fingerprint, txnId = null } = {}) {
  const entry = {
    commandId: command.commandId,
    idempotencyKey: command.idempotencyKey,
    projectId: command.projectId,
    operationType: command.operationType,
    fingerprint: fingerprint ?? requestFingerprint(command),
    fingerprintVersion: FINGERPRINT_VERSION,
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
  const baseAnchor = isObject(state.historyAnchor) && state.historyAnchor.version === HISTORY_ANCHOR_VERSION
    ? state.historyAnchor
    : { ledgerHeadHash: ledgerAnchorHash(state.appliedCommands), ledgerEntryCount: state.appliedCommands.length };
  return {
    ...state,
    appliedCommands,
    historyAnchor: nextLedgerAnchor(baseAnchor, entry),
    lastCommandId: command.commandId,
    appliedHistoryTruncated: (state.appliedHistoryTruncated ?? false) || evicted > 0,
    appliedHistoryEvictedCount: (state.appliedHistoryEvictedCount ?? 0) + evicted,
  };
}

/**
 * Pure read-only summary. It never initializes, migrates, reconciles, writes a
 * revision or appends an op-log entry.
 */
export function readStateSummary(workspaceRoot, projectId, project) {
  assertSafeDirectoryPath(workspaceRoot, editStateDir(workspaceRoot, projectId), { allowMissing: true });
  const file = editStatePath(workspaceRoot, projectId);
  const inspected = inspectStateFile(file);
  const snapshot = historySnapshot(workspaceRoot, projectId, project, inspected);
  const sources = historySources(snapshot);
  const hash = authoritativeEditStateHash(project);
  const stored = inspected.state ?? null;
  const drift = inspected.status === 'ok' && stored.authoritativeHash !== hash;
  const requiresMigration = inspected.status === 'legacy';
  const damagedSources = ['oplog', 'ledger', 'journal'].filter((name) => sources[name] === 'damaged');
  const requiresRecovery =
    inspected.status === 'missing' ||
    inspected.status === 'corrupt-json' ||
    inspected.status === 'invalid-schema' ||
    snapshot.journals.prepared.length > 0 ||
    Boolean(snapshot.journals.error) ||
    snapshot.ledger.hardCorruption.length > 0 ||
    Boolean(snapshot.ledger.tail?.invalid) ||
    snapshot.oplog.corruptLines.length > 0 ||
    damagedSources.length > 0 ||
    drift;
  return {
    projectId,
    status: inspected.status,
    revision: stored?.revision ?? Math.max(0, snapshot.highestSourceRevision),
    storedRevision: stored?.revision ?? null,
    stateHash: hash,
    recordedHash: stored?.authoritativeHash ?? stored?.timelineHash ?? null,
    hashVersion: EDIT_STATE_HASH_VERSION,
    drift,
    requiresRecovery,
    requiresMigration,
    details: inspected.detail ?? null,
    recoveryUnverified: stored?.recoveryUnverified ?? (inspected.status !== 'ok' && snapshot.anyHistory),
    legacyHistoryUnverifiable:
      (stored?.legacyHistoryUnverifiable ?? false) ||
      snapshot.ledger.entries.some((entry) => entry.legacyRecordUnverifiable) ||
      snapshot.migrationReport,
    migrationConflict: stored?.migrationConflict ?? (snapshot.migrationReport && inspected.status === 'legacy'),
    recoveryConflict: stored?.recoveryConflict ?? snapshot.journals.conflicts.length > 0,
    pendingJournalIds: snapshot.journals.prepared.map((txn) => txn.txnId),
    conflictJournalIds: snapshot.journals.conflicts.map((txn) => txn.txnId),
    externalChangeCount: stored?.externalChangeCount ?? 0,
    lastCommandId: stored?.lastCommandId ?? null,
    appliedCommandCount: stored?.appliedCommands?.length ?? 0,
    ledgerEntryCount: snapshot.ledger.entries.length,
    oplogEntryCount: snapshot.oplog.entries.length,
    journalCount: snapshot.journals.journals.length,
    // Read-only classification of every history source by FILE STATE.
    historySources: sources,
    damagedHistorySources: damagedSources,
    allHistorySourcesAbsent: Object.values(sources).every((value) => value === 'absent'),
    journalInventoryError: snapshot.journals.error
      ? { code: snapshot.journals.error.code ?? 'JOURNAL_ERROR', message: snapshot.journals.error.message }
      : null,
    updatedAt: stored?.updatedAt ?? null,
    diagnostics:
      requiresRecovery || requiresMigration || snapshot.journals.conflicts.length > 0
        ? ['Run the lock-protected `recover` or `migrate` command and require owner review for conflicts.']
        : [],
  };
}

/** Compatibility wrapper; intentionally performs no writes. */
export function summarizeState(workspaceRoot, projectId, project) {
  return readStateSummary(workspaceRoot, projectId, project);
}
