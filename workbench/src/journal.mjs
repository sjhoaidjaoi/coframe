/**
 * Per-project mutual exclusion, write-ahead transaction journal and recovery
 * (R00.2-R1).
 *
 * R00.2.4 committed four files (`project.json`, `media-links.json`,
 * `edit-state.json`, `oplog.jsonl`) with independent temp+rename writes and
 * called the result "atomic". It is not: a crash between two renames leaves a
 * project whose revision, audit log and media association disagree.
 *
 * This module provides the minimal mechanism that makes the commit recoverable
 * without touching FreeCut:
 *
 * 1. A per-project lock file created with `open(..., 'wx')` — the only
 *    filesystem primitive that is atomic across processes on Windows and POSIX.
 *    Stale locks (dead pid or expired TTL) are reclaimed by renaming the lock
 *    aside, never by deleting someone else's live lock.
 * 2. A write-ahead journal: the full intended content of every file plus the
 *    log/ledger entries is written and fsynced BEFORE any target file changes.
 * 3. `reconcile()` re-applies any prepared transaction. Every step is
 *    idempotent (full-document replacement, and append steps are guarded by
 *    `txnId` + `seq`), so repeated recovery converges to the same state.
 *
 * Scope boundary (documented, not hidden): this lock is honoured by CoFrame
 * command processes only. FreeCut's browser editor does not take it, so a
 * browser save can still race a command. That race is handled by the executor's
 * pre-commit out-of-band check, which refuses to overwrite a document that
 * changed after it was read. Until a shared lock exists upstream, AI and manual
 * editing of the same project is "detect and refuse", not mutual exclusion.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {
  DurableFsError,
  appendFileDurable,
  appendNeedsNewlineSeparator,
  assertContained,
  assertSafeDirectoryPath,
  assertTornTailProvable,
  canonicalRecordHash,
  ensureSafeDirectory,
  fsyncDirectory,
  lstatOrNull,
  parseJsonLines,
  quarantineAndTruncateTornTail,
  quarantineBytes,
  quarantineFile,
  readRegularFile,
  sha256Buffer,
  sha256Text,
  uniqueSuffix,
  writeFileAtomic as durableWriteFileAtomic,
} from './durable-fs.mjs';
import { authoritativeEditStateHash, isAuthoritativeHash } from './edit-state-hash.mjs';
import { ledgerStableKey, validateLedgerEntry } from './idempotency.mjs';
import { assertComponent } from './workspace.mjs';

export const JOURNAL_SCHEMA_VERSION = 'coframe.txn-journal/v2';
export const LEGACY_JOURNAL_SCHEMA_VERSION = 'coframe.txn-journal/v1';
export const DEFAULT_LOCK_TTL_MS = 60_000;
export const DEFAULT_MALFORMED_LOCK_GRACE_MS = 10_000;
export const JOURNAL_MAX_BYTES = 32 * 1024 * 1024;
export const TXN_ID_PATTERN = /^txn-[A-Za-z0-9._-]{1,120}$/;
/**
 * The only accepted step order. `project` must come first so that the project
 * precondition is proven before any other file in the transaction is touched.
 */
export const CANONICAL_STEP_ORDER = Object.freeze(['project', 'media-links', 'sidecar', 'oplog', 'ledger']);
const PROJECT_HASH_VERSION = 'coframe.edit-state-hash/v2';

export class JournalError extends Error {
  constructor(code, message, detail = {}) {
    super(message);
    this.name = 'JournalError';
    this.code = code;
    this.detail = detail;
  }
}

function coframeDir(workspaceRoot, projectId) {
  assertComponent(projectId, 'projectId');
  return assertContained(
    workspaceRoot,
    path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe'),
    'project coframe directory',
  );
}

export function lockPath(workspaceRoot, projectId) {
  return assertContained(workspaceRoot, path.join(coframeDir(workspaceRoot, projectId), 'lock.json'), 'project lock');
}

export function journalDir(workspaceRoot, projectId) {
  return assertContained(workspaceRoot, path.join(coframeDir(workspaceRoot, projectId), 'journal'), 'journal directory');
}

function writeFileAtomic(workspaceRoot, file, contents) {
  return durableWriteFileAtomic(workspaceRoot, file, contents, { mode: 0o600 });
}

function readJsonFile(file, { maxBytes = JOURNAL_MAX_BYTES } = {}) {
  try {
    const bytes = readRegularFile(file, { allowMissing: true, maxBytes, label: 'JSON file' });
    return bytes === null ? null : JSON.parse(bytes.toString('utf8'));
  } catch {
    return null;
  }
}

function processAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    // EPERM means the process exists but is not ours.
    return error.code === 'EPERM';
  }
}

function inspectLock(file) {
  const stat = lstatOrNull(file);
  if (!stat) return { status: 'missing', lock: null, stat: null, raw: null };
  if (stat.isSymbolicLink()) return { status: 'symlink', lock: null, stat, raw: null };
  if (!stat.isFile()) return { status: 'not-file', lock: null, stat, raw: null };
  let raw;
  try {
    raw = readRegularFile(file, { allowMissing: false, maxBytes: 64 * 1024, label: 'project lock' });
  } catch (error) {
    return { status: 'unreadable', lock: null, stat, raw: null, detail: error.message };
  }
  try {
    const lock = JSON.parse(raw.toString('utf8'));
    if (!lock || typeof lock !== 'object' || Array.isArray(lock)) {
      return { status: 'malformed', lock: null, stat, raw, detail: 'lock payload must be an object' };
    }
    return { status: 'ok', lock, stat, raw };
  } catch (error) {
    return { status: 'malformed', lock: null, stat, raw, detail: error.message };
  }
}

function createCompleteFileExclusive(workspaceRoot, file, payload) {
  const parent = path.dirname(file);
  ensureSafeDirectory(workspaceRoot, parent);
  const temp = path.join(parent, `.${path.basename(file)}.candidate-${uniqueSuffix()}`);
  const handle = fs.openSync(temp, 'wx', 0o600);
  try {
    fs.writeFileSync(handle, JSON.stringify(payload, null, 2), 'utf8');
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  try {
    // A hard link is an atomic create-if-absent primitive on Windows and POSIX.
    // The destination therefore never exposes the partial payload write window,
    // and a destination that already exists is never replaced (EEXIST).
    fs.linkSync(temp, file);
    fsyncDirectory(parent);
    return true;
  } catch (error) {
    if (error.code === 'EEXIST') return false;
    if (['EPERM', 'ENOTSUP', 'EXDEV', 'EACCES', 'ENOSYS', 'EINVAL', 'EMLINK'].includes(error.code)) {
      // There is NO safe fallback. `rename` replaces an existing destination, so
      // two writers could each publish a lock file and both believe they own the
      // project — the loser's lock silently disappears. A filesystem that cannot
      // create atomically must therefore fail closed.
      throw new JournalError(
        'LOCK_EXCLUSIVE_CREATE_UNSUPPORTED',
        'this filesystem cannot create the project lock atomically; refusing to fall back to a replacing rename',
        { file, reason: 'hard-link-unavailable', filesystemError: error.code },
      );
    }
    throw error;
  } finally {
    try {
      fs.unlinkSync(temp);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
}

function reclaimGuardPath(file) {
  return `${file}.reclaim`;
}

function acquireReclaimGuard(workspaceRoot, file, { now, hostname }) {
  const guard = reclaimGuardPath(file);
  const payload = {
    token: `reclaim-${process.pid}-${now()}-${uniqueSuffix()}`,
    pid: process.pid,
    hostname,
    acquiredAt: now(),
    expiresAt: now() + DEFAULT_LOCK_TTL_MS,
  };
  const created = createCompleteFileExclusive(workspaceRoot, guard, payload);
  if (created) return { path: guard, token: payload.token };
  const inspected = inspectLock(guard);
  throw new JournalError(
    'LOCK_STATE_UNKNOWN',
    'stale-lock reclamation is already guarded; refusing to move a lock based on an unverified owner',
    { guard, guardStatus: inspected.status, guardOwner: inspected.lock },
  );
}

function releaseReclaimGuard(workspaceRoot, guard, token) {
  const inspected = inspectLock(guard);
  if (inspected.status !== 'ok' || inspected.lock.token !== token) return false;
  try {
    fs.unlinkSync(guard);
    fsyncDirectory(path.dirname(guard));
    return true;
  } catch {
    return false;
  }
}

/**
 * Acquire the per-project lock.
 * @param {{commandId?: string, ttlMs?: number, waitMs?: number, pollMs?: number,
 *          now?: () => number, token?: string}} [options]
 */
export async function acquireProjectLock(workspaceRoot, projectId, options = {}) {
  const {
    commandId = null,
    ttlMs = DEFAULT_LOCK_TTL_MS,
    waitMs = 0,
    pollMs = 25,
    now = () => Date.now(),
    token = `${process.pid}-${now()}-${uniqueSuffix()}`,
  } = options;
  const file = lockPath(workspaceRoot, projectId);
  const hostname = os.hostname();
  const deadline = now() + waitMs;
  let attempts = 0;

  for (;;) {
    attempts += 1;
    ensureSafeDirectory(workspaceRoot, path.dirname(file));
    const payload = {
      token,
      pid: process.pid,
      hostname,
      commandId,
      acquiredAt: now(),
      expiresAt: now() + ttlMs,
    };
    if (createCompleteFileExclusive(workspaceRoot, file, payload)) {
      return { token, path: file, acquiredAt: payload.acquiredAt, attempts };
    }

    const inspected = inspectLock(file);
    const lock = inspected.lock;
    if (inspected.status === 'symlink' || inspected.status === 'not-file') {
      throw new JournalError('LOCK_STATE_UNKNOWN', 'project lock is not a regular file', {
        file,
        status: inspected.status,
      });
    }
    if (inspected.status === 'malformed' || inspected.status === 'unreadable') {
      const ageMs = inspected.stat ? Math.max(0, now() - inspected.stat.mtimeMs) : Number.POSITIVE_INFINITY;
      if (ageMs <= DEFAULT_MALFORMED_LOCK_GRACE_MS) {
        throw new JournalError('LOCK_STATE_UNKNOWN', 'project lock payload is incomplete or malformed', {
          file,
          status: inspected.status,
          ageMs,
        });
      }
      const guard = acquireReclaimGuard(workspaceRoot, file, { now, hostname });
      try {
        const current = inspectLock(file);
        if (
          current.stat &&
          inspected.stat &&
          (current.stat.dev !== inspected.stat.dev || current.stat.ino !== inspected.stat.ino)
        ) {
          throw new JournalError('LOCK_UNAVAILABLE', 'project lock changed while reclamation was being guarded', {
            file,
          });
        }
        const quarantined = quarantineFile(
          workspaceRoot,
          file,
          path.dirname(file),
          `${path.basename(file)}.malformed.${now()}`,
        );
        fs.unlinkSync(file);
        fsyncDirectory(path.dirname(file));
        attempts += 1;
        // The malformed lock is now preserved and removed. Loop so this caller
        // competes through the same atomic create-if-absent path as everyone
        // else, rather than assuming ownership merely because it quarantined.
        void quarantined;
      } finally {
        releaseReclaimGuard(workspaceRoot, guard.path, guard.token);
      }
      continue;
    }

    const differentHost = lock.hostname !== hostname;
    if (differentHost) {
      throw new JournalError(
        'LOCK_OWNER_HOST_UNKNOWN',
        `project "${projectId}" is locked on another host (${lock.hostname}); distributed shared locks are unsupported`,
        { lock, attempts },
      );
    }
    const ownerAlive = processAlive(lock.pid);
    if (ownerAlive) {
      if (now() >= deadline) {
        throw new JournalError(
          'LOCK_UNAVAILABLE',
          `project "${projectId}" is locked by live pid ${lock.pid} since ${lock.acquiredAt}`,
          { lock, attempts },
        );
      }
      await new Promise((resolve) => setTimeout(resolve, pollMs));
      continue;
    }

    // Serialize dead-lock reclamation and re-check that the exact observed
    // inode is still present before moving it. A later owner's lock is never
    // mistaken for the stale snapshot.
    const guard = acquireReclaimGuard(workspaceRoot, file, { now, hostname });
    try {
      const current = inspectLock(file);
      if (current.status === 'ok' && processAlive(current.lock.pid)) {
        await new Promise((resolve) => setTimeout(resolve, pollMs));
        continue;
      }
      if (
        !current.stat ||
        !inspected.stat ||
        current.stat.dev !== inspected.stat.dev ||
        current.stat.ino !== inspected.stat.ino
      ) {
        await new Promise((resolve) => setTimeout(resolve, pollMs));
        continue;
      }
      const stale = path.join(path.dirname(file), `${path.basename(file)}.stale-${now()}-${uniqueSuffix()}`);
      fs.renameSync(file, stale);
      fsyncDirectory(path.dirname(file));
    } finally {
      releaseReclaimGuard(workspaceRoot, guard.path, guard.token);
    }
  }
}

export function releaseProjectLock(workspaceRoot, projectId, token) {
  const file = lockPath(workspaceRoot, projectId);
  const inspected = inspectLock(file);
  if (inspected.status !== 'ok' || inspected.lock.token !== token) {
    // Never delete a lock we do not own.
    return false;
  }
  try {
    fs.unlinkSync(file);
    fsyncDirectory(path.dirname(file));
    return true;
  } catch {
    return false;
  }
}

function isObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function assertTxnId(txnId, label = 'txnId') {
  if (
    typeof txnId !== 'string' ||
    !TXN_ID_PATTERN.test(txnId) ||
    txnId === '.' ||
    txnId === '..' ||
    /[\\/\0]/.test(txnId)
  ) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', `${label} has an unsafe format`, { txnId });
  }
  return txnId;
}

/**
 * Enforce the canonical step sequence before anything is written.
 *
 * The second independent review showed that a hand-built journal whose steps
 * were ordered `[ledger, sidecar, project]` wrote the ledger and the sidecar
 * before discovering that the project precondition failed. A transaction whose
 * step order is not exactly `project → media-links → sidecar → oplog → ledger`
 * (with no duplicates) is rejected as structurally invalid.
 */
function assertStepPlan(steps) {
  const seen = new Set();
  let lastIndex = -1;
  for (const step of steps) {
    if (seen.has(step.kind)) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', `journal has a duplicate ${step.kind} step`, {
        kind: step.kind,
      });
    }
    seen.add(step.kind);
    const index = CANONICAL_STEP_ORDER.indexOf(step.kind);
    if (index < lastIndex) {
      throw new JournalError(
        'JOURNAL_SCHEMA_INVALID',
        `journal steps are out of order: ${step.kind} must precede the previous step`,
        { kind: step.kind },
      );
    }
    lastIndex = index;
  }
  return steps;
}

function validateStep(step, schemaVersion) {  if (!isObject(step) || typeof step.kind !== 'string') {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal step must be an object with a kind');
  }
  if (!['project', 'media-links', 'sidecar', 'oplog', 'ledger'].includes(step.kind)) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', `unknown journal step kind ${step.kind}`);
  }
  if (['project', 'media-links', 'sidecar'].includes(step.kind)) {
    if (!Object.hasOwn(step, 'document') || (step.document !== null && !isObject(step.document))) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', `${step.kind} step requires an object or null document`);
    }
  } else if (step.kind === 'oplog') {
    if (!Array.isArray(step.entries) || step.entries.some((entry) => !isObject(entry))) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'oplog step requires an array of objects');
    }
  } else if (!isObject(step.entry)) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'ledger step requires one object entry');
  }
  if (schemaVersion === JOURNAL_SCHEMA_VERSION && step.kind === 'project') {
    if (!isAuthoritativeHash(step.projectHashBefore) || !isAuthoritativeHash(step.projectHashAfter)) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'v2 project step requires before/after authoritative hashes');
    }
  }
  return step;
}

function validateJournal(txn, { projectId = null, file = null } = {}) {
  if (!isObject(txn)) throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal must be an object', { file });
  if (![JOURNAL_SCHEMA_VERSION, LEGACY_JOURNAL_SCHEMA_VERSION].includes(txn.schemaVersion)) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', `unsupported journal schema ${txn.schemaVersion}`, { file });
  }
  assertTxnId(txn.txnId);
  if (typeof txn.projectId !== 'string' || txn.projectId.length === 0) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectId is required', { file });
  }
  try {
    assertComponent(txn.projectId, 'journal.projectId');
  } catch (error) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectId has an unsafe format', {
      file,
      projectId: txn.projectId,
    });
  }
  if (projectId && txn.projectId !== projectId) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectId does not match the load context', {
      file,
      expectedProjectId: projectId,
      actualProjectId: txn.projectId,
    });
  }
  if (!['prepared', 'committed', 'conflict'].includes(txn.state)) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', `unknown journal state ${txn.state}`, { file });
  }
  if (typeof txn.createdAt !== 'string' || Number.isNaN(Date.parse(txn.createdAt))) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal createdAt must be an ISO timestamp', { file });
  }
  if (!Array.isArray(txn.steps) || txn.steps.length === 0 || txn.steps.length > 16) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal steps must be an array within [1, 16]', { file });
  }
  txn.steps.forEach((step) => validateStep(step, txn.schemaVersion));
  assertStepPlan(txn.steps);
  if (txn.schemaVersion === JOURNAL_SCHEMA_VERSION && !txn.steps.some((step) => step.kind === 'project')) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'v2 journal requires a project step in first position', { file });
  }
  if (txn.schemaVersion === JOURNAL_SCHEMA_VERSION) {
    if (txn.hashVersion !== PROJECT_HASH_VERSION) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'v2 journal hashVersion is invalid', { file });
    }
    for (const field of ['projectHashBefore', 'projectHashAfter']) {
      if (!isAuthoritativeHash(txn[field])) {
        throw new JournalError('JOURNAL_SCHEMA_INVALID', `v2 journal ${field} is invalid`, { file });
      }
    }
    for (const field of ['revisionBefore', 'revisionAfter']) {
      if (!Number.isInteger(txn[field]) || txn[field] < 0) {
        throw new JournalError('JOURNAL_SCHEMA_INVALID', `v2 journal ${field} is invalid`, { file });
      }
    }
  }
  if (file) {
    const basename = path.basename(file, '.json');
    if (basename !== txn.txnId) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal basename must equal txnId', {
        file,
        basename,
        txnId: txn.txnId,
      });
    }
  }
  return txn;
}

/** Write the journal entry durably. Must complete before any target write. */
export function writeJournal(workspaceRoot, projectId, txn) {
  const dir = journalDir(workspaceRoot, projectId);
  ensureSafeDirectory(workspaceRoot, dir);
  const value = {
    ...txn,
    schemaVersion: JOURNAL_SCHEMA_VERSION,
    projectId,
    hashVersion: PROJECT_HASH_VERSION,
    state: txn.state ?? 'prepared',
  };
  validateJournal(value, { projectId });
  const file = assertContained(
    workspaceRoot,
    path.join(dir, `${assertTxnId(value.txnId)}.json`),
    'journal entry',
  );
  writeFileAtomic(workspaceRoot, file, JSON.stringify(value, null, 2));
  return file;
}

export function readJournal(file, { workspaceRoot = null, projectId = null } = {}) {
  if (workspaceRoot) assertContained(workspaceRoot, file, 'journal file');
  const bytes = readRegularFile(file, { allowMissing: false, maxBytes: JOURNAL_MAX_BYTES, label: 'journal entry' });
  let txn;
  try {
    txn = JSON.parse(bytes.toString('utf8'));
  } catch (error) {
    throw new JournalError('JOURNAL_CORRUPTED', `journal entry ${file} is not valid JSON`, {
      file,
      detail: error.message,
    });
  }
  return validateJournal(txn, { projectId, file });
}

export function listJournals(workspaceRoot, projectId, { includeFile = false } = {}) {
  const dir = journalDir(workspaceRoot, projectId);
  assertSafeDirectoryPath(workspaceRoot, dir, { allowMissing: true });
  const stat = lstatOrNull(dir);
  if (!stat) return [];
  if (stat.isSymbolicLink() || !stat.isDirectory()) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal directory must be a real directory', { dir });
  }
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const records = [];
  for (const entry of entries) {
    if (!entry.name.endsWith('.json')) continue;
    const file = assertContained(workspaceRoot, path.join(dir, entry.name), 'journal child');
    const child = lstatOrNull(file);
    if (!child || child.isSymbolicLink() || !child.isFile()) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal child must be a regular file', { file });
    }
    if (entry.name.includes('.conflict-')) {
      let conflict;
      try {
        conflict = JSON.parse(
          readRegularFile(file, { allowMissing: false, maxBytes: JOURNAL_MAX_BYTES, label: 'journal conflict' }).toString('utf8'),
        );
      } catch (error) {
        throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal conflict record is unreadable', { file });
      }
      if (
        conflict?.schemaVersion !== 'coframe.txn-conflict/v1' ||
        conflict.state !== 'RECOVERY_CONFLICT' ||
        conflict.projectId !== projectId
      ) {
        throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal conflict record has an invalid schema', { file });
      }
      records.push({ txn: { ...conflict, _file: file }, file });
    } else {
      records.push({ txn: readJournal(file, { workspaceRoot, projectId }), file });
    }
  }
  return records
    .sort((a, b) => a.file.localeCompare(b.file))
    .map(({ txn, file }) => (includeFile ? { ...txn, _file: file } : txn));
}

function validateAppendEntry(kind, entry) {
  if (kind === 'oplog') {
    if (typeof entry.type !== 'string' || typeof entry.txnId !== 'string' || !Number.isInteger(entry.seq)) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'oplog entry requires type, txnId and integer seq');
    }
    return entry;
  }
  const validated = validateLedgerEntry(entry, { allowPreStrictSchema: false });
  if (!validated.ok) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', `ledger journal entry is invalid (${validated.reason})`, {
      reason: validated.reason,
    });
  }
  return validated.value;
}

function expectedAppendEntries(txn, kind) {
  const step = txn.steps.find((entry) => entry.kind === kind);
  if (!step) return [];
  if (kind === 'oplog') {
    return step.entries.map((entry, index) => validateAppendEntry(kind, { ...entry, txnId: txn.txnId, seq: index }));
  }
  return [validateAppendEntry(kind, { ...step.entry, txnId: txn.txnId })];
}

function appendKey(kind, entry) {
  return kind === 'oplog' ? `${entry.txnId}:${entry.seq}` : ledgerStableKey(entry);
}

/**
 * Fully validate an append-only file before writing and return the exact
 * records that are missing. A same-key different-content record is a hard
 * conflict; it is never skipped or overwritten.
 */
function inspectAppendFile(workspaceRoot, file, kind, expected, { mutate = true } = {}) {
  const parsed = parseJsonLines(file);
  if (parsed.issues.length > 0) {
    throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} file contains corrupted terminated lines`, {
      file,
      issues: parsed.issues.slice(0, 10),
    });
  }
  let effective = parsed;
  let quarantined = null;
  if (parsed.tail?.invalid) {
    if (!mutate) {
      // Read-only preflight: prove the torn tail is repairable without touching
      // the file. An unprovable tail aborts before any transaction write.
      assertTornTailProvable(parsed, expected, (entry) => appendKey(kind, entry));
    } else {
      quarantined = quarantineAndTruncateTornTail(
        workspaceRoot,
        file,
        parsed,
        expected,
        (entry) => appendKey(kind, entry),
      );
      effective = parseJsonLines(file);
      if (effective.issues.length > 0 || effective.tail?.invalid) {
        throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} file did not become parseable after tail quarantine`, {
          file,
        });
      }
    }
  }
  const byKey = new Map();
  for (const item of effective.entries) {
    if (
      kind === 'oplog' &&
      (typeof item.value.txnId !== 'string' || !Number.isInteger(item.value.seq))
    ) {
      // State initialization, external-change, rejection and recovery records
      // are legitimate audit records without transaction sequence fields.
      continue;
    }
    const key = appendKey(kind, item.value);
    const hash = canonicalRecordHash(item.value);
    if (byKey.has(key)) {
      const previous = byKey.get(key);
      if (previous.hash !== hash) {
        throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} has duplicate key with different content`, {
          file,
          key,
        });
      }
      throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} has an ambiguous duplicate key`, { file, key });
    }
    byKey.set(key, { entry: item.value, hash });
  }
  const missing = [];
  for (const entry of expected) {
    const key = appendKey(kind, entry);
    const existing = byKey.get(key);
    const hash = canonicalRecordHash(entry);
    if (!existing) missing.push(entry);
    else if (existing.hash !== hash) {
      throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} key exists with different content`, {
        file,
        key,
        expectedHash: hash,
        actualHash: existing.hash,
      });
    }
  }
  return { missing, quarantined, entries: effective.entries.map((item) => item.value) };
}

function appendGuarded(workspaceRoot, file, kind, expected) {
  const inspected = inspectAppendFile(workspaceRoot, file, kind, expected);
  if (inspected.missing.length === 0) return { count: 0, keys: [], quarantined: inspected.quarantined };
  // Only the trailing byte decides whether a separator is needed. Reading the
  // whole file here made every ledger above the 64 MiB read limit unappendable;
  // strict JSONL parsing still happens in `inspectAppendFile`.
  const prefix = appendNeedsNewlineSeparator(file) ? '\n' : '';
  appendFileDurable(
    workspaceRoot,
    file,
    `${prefix}${inspected.missing.map((entry) => JSON.stringify(entry)).join('\n')}\n`,
  );
  const after = inspectAppendFile(workspaceRoot, file, kind, expected);
  if (after.missing.length > 0) {
    throw new JournalError('JOURNAL_APPEND_CONFLICT', `${kind} append did not converge`, { file });
  }
  return {
    count: inspected.missing.length,
    keys: inspected.missing.map((entry) => appendKey(kind, entry)),
    quarantined: inspected.quarantined,
  };
}

function targetsFor(workspaceRoot, projectId) {
  assertComponent(projectId, 'projectId');
  const projectDir = assertContained(
    workspaceRoot,
    path.join(path.resolve(workspaceRoot), 'projects', projectId),
    'project directory',
  );
  return {
    project: assertContained(workspaceRoot, path.join(projectDir, 'project.json'), 'project target'),
    'media-links': assertContained(workspaceRoot, path.join(projectDir, 'media-links.json'), 'media-links target'),
    sidecar: assertContained(workspaceRoot, path.join(coframeDir(workspaceRoot, projectId), 'edit-state.json'), 'sidecar target'),
    oplog: assertContained(workspaceRoot, path.join(coframeDir(workspaceRoot, projectId), 'oplog.jsonl'), 'oplog target'),
    ledger: assertContained(
      workspaceRoot,
      path.join(coframeDir(workspaceRoot, projectId), 'idempotency.jsonl'),
      'ledger target',
    ),
  };
}

/**
 * Prove that the journal is internally self-consistent BEFORE any target file is
 * touched.
 *
 * The second independent review found that recovery only compared the *current*
 * `project.json` against the declared hashes. The journal's own payload was never
 * verified, so a tampered or truncated `project` step was written over the real
 * project and recovery reported success even though the result no longer hashed
 * to `projectHashAfter`. Everything below is a pure check: no writes.
 */
function assertTransactionConsistency(txn, projectId) {
  validateJournal(txn, { projectId });
  if (txn.projectId !== projectId) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectId does not match the target project', {
      txnId: txn.txnId,
      expectedProjectId: projectId,
      actualProjectId: txn.projectId,
    });
  }
  if (txn.schemaVersion !== JOURNAL_SCHEMA_VERSION) return txn;

  const projectSteps = txn.steps.filter((step) => step.kind === 'project');
  if (projectSteps.length !== 1) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'v2 journal requires exactly one project step', {
      txnId: txn.txnId,
      projectSteps: projectSteps.length,
    });
  }
  const [projectStep] = projectSteps;
  if (projectStep.projectHashBefore !== txn.projectHashBefore) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectHashBefore disagrees with its project step', {
      txnId: txn.txnId,
      journalHash: txn.projectHashBefore,
      stepHash: projectStep.projectHashBefore,
    });
  }
  if (projectStep.projectHashAfter !== txn.projectHashAfter) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal projectHashAfter disagrees with its project step', {
      txnId: txn.txnId,
      journalHash: txn.projectHashAfter,
      stepHash: projectStep.projectHashAfter,
    });
  }
  if (!projectStep.document) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'v2 project step must carry the target document', {
      txnId: txn.txnId,
    });
  }
  const documentHash = authoritativeEditStateHash(projectStep.document);
  if (documentHash !== projectStep.projectHashAfter) {
    throw new JournalError(
      'RECOVERY_CONFLICT',
      'the document carried by the journal does not hash to its declared afterHash; refusing to write it',
      {
        txnId: txn.txnId,
        projectId,
        declaredAfterHash: projectStep.projectHashAfter,
        documentHash,
        ownerAction: 'OWNER_REVIEW_REQUIRED',
      },
    );
  }

  for (const step of txn.steps) {
    if (step.kind !== 'sidecar' || !step.document) continue;
    if (step.document.projectId !== projectId) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal sidecar step belongs to a different project', {
        txnId: txn.txnId,
        expectedProjectId: projectId,
        actualProjectId: step.document.projectId ?? null,
      });
    }
    if (step.document.revision !== txn.revisionAfter) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal sidecar revision disagrees with revisionAfter', {
        txnId: txn.txnId,
        revisionAfter: txn.revisionAfter,
        sidecarRevision: step.document.revision ?? null,
      });
    }
  }

  for (const step of txn.steps) {
    if (step.kind !== 'ledger') continue;
    if (step.entry.projectId !== projectId) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal ledger entry belongs to a different project', {
        txnId: txn.txnId,
        expectedProjectId: projectId,
        actualProjectId: step.entry.projectId ?? null,
      });
    }
    if (typeof txn.commandId === 'string' && step.entry.commandId !== txn.commandId) {
      throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal ledger entry commandId disagrees with the transaction', {
        txnId: txn.txnId,
        journalCommandId: txn.commandId,
        ledgerCommandId: step.entry.commandId ?? null,
      });
    }
  }
  return txn;
}

/**
 * Prove every precondition of the whole transaction before the first write.
 *
 * Nothing in this phase mutates a file: document targets are inspected and
 * hashed, and append-only targets are parsed (a torn tail is only *proven*
 * repairable, never truncated here). `applyTransaction` refuses to start when
 * any step fails, so a journal ordered `[ledger, sidecar, project]` can no
 * longer write the ledger and sidecar before noticing that the project
 * precondition fails.
 */
function preflightTransaction(workspaceRoot, projectId, txn, { only = null } = {}) {
  const targets = targetsFor(workspaceRoot, projectId);
  const selected = only ? new Set(only) : null;
  const steps = txn.steps.filter((step) => !selected || selected.has(step.kind));
  if (selected) assertStepPlan(steps);
  const plan = { projectMode: 'write', missingAppends: new Map() };
  for (const step of steps) {
    if (['project', 'media-links', 'sidecar'].includes(step.kind)) {
      const file = targets[step.kind];
      const stat = lstatOrNull(file);
      if (stat?.isSymbolicLink()) {
        throw new JournalError('SYMLINK_REJECTED', `journal target ${step.kind} must not be a symbolic link`, { file });
      }
      if (stat && !stat.isFile()) {
        throw new JournalError('JOURNAL_SCHEMA_INVALID', `journal target ${step.kind} is not a regular file`, { file });
      }
      if (step.kind === 'project' && txn.schemaVersion === JOURNAL_SCHEMA_VERSION) {
        if (!stat) {
          throw new JournalError('RECOVERY_CONFLICT', 'project.json is missing; the journal cannot be applied', {
            txnId: txn.txnId,
            projectId,
            ownerAction: 'OWNER_REVIEW_REQUIRED',
            currentHash: null,
          });
        }
        let current;
        try {
          current = JSON.parse(
            readRegularFile(file, { allowMissing: false, label: 'project precondition' }).toString('utf8'),
          );
        } catch (error) {
          throw new JournalError('RECOVERY_CONFLICT', 'project.json cannot be parsed; owner review is required', {
            txnId: txn.txnId,
            projectId,
            detail: error.message,
            ownerAction: 'OWNER_REVIEW_REQUIRED',
            currentHash: null,
          });
        }
        const currentHash = authoritativeEditStateHash(current);
        if (currentHash === step.projectHashAfter) {
          plan.projectMode = 'already-after';
        } else if (currentHash !== step.projectHashBefore) {
          throw new JournalError(
            'RECOVERY_CONFLICT',
            'project no longer matches the journal before or after hash; owner review is required',
            {
              txnId: txn.txnId,
              projectId,
              projectHashBefore: step.projectHashBefore,
              projectHashAfter: step.projectHashAfter,
              currentHash,
            },
          );
        }
      }
      continue;
    }
    const expected = expectedAppendEntries(txn, step.kind);
    const file = targets[step.kind];
    const stat = lstatOrNull(file);
    if (stat?.isSymbolicLink()) {
      throw new JournalError('SYMLINK_REJECTED', `journal target ${step.kind} must not be a symbolic link`, { file });
    }
    plan.missingAppends.set(step.kind, inspectAppendFile(workspaceRoot, file, step.kind, expected, { mutate: false }).missing);
  }
  return plan;
}

/**
 * Apply a prepared transaction. Safe to run repeatedly and after a crash: file
 * steps replace whole documents, append steps skip entries already present.
 *
 * @param {{faultHook?: (point: string) => void, only?: string[]}} [options]
 *   `only` restricts application to the given step kinds. It is used to repair
 *   append-only files of an already-committed transaction without ever
 *   rewriting a document that a later commit may have superseded.
 */
export function applyTransaction(workspaceRoot, projectId, txn, { faultHook = null, only = null } = {}) {
  assertTransactionConsistency(txn, projectId);
  const plan = preflightTransaction(workspaceRoot, projectId, txn, { only });
  const targets = targetsFor(workspaceRoot, projectId);
  const applied = [];

  for (const step of txn.steps) {
    if (only && !only.includes(step.kind)) continue;
    if (step.kind === 'project' || step.kind === 'media-links' || step.kind === 'sidecar') {
      const file = targets[step.kind];
      if (step.kind === 'project' && plan.projectMode === 'already-after') {
        applied.push('project(already-after)');
        continue;
      }
      if (step.document === null) {
        const stat = lstatOrNull(file);
        if (stat?.isSymbolicLink()) {
          throw new JournalError('SYMLINK_REJECTED', 'refusing to unlink a symlinked journal target', { file });
        }
        if (stat) fs.unlinkSync(file);
      } else {
        writeFileAtomic(workspaceRoot, file, JSON.stringify(step.document, null, 2));
      }
      applied.push(step.kind);
      if (step.kind === 'project') faultHook?.('after-project');
      if (step.kind === 'media-links') faultHook?.('after-media-links');
      if (step.kind === 'sidecar') faultHook?.('after-sidecar');
      continue;
    }
    if (step.kind === 'oplog') {
      faultHook?.('before-oplog');
      const expected = expectedAppendEntries(txn, 'oplog');
      const append = appendGuarded(
        workspaceRoot,
        targets.oplog,
        'oplog',
        expected,
      );
      applied.push(`oplog(+${append.count})`);
      faultHook?.('after-oplog');
      continue;
    }
    if (step.kind === 'ledger') {
      const expected = expectedAppendEntries(txn, 'ledger');
      const append = appendGuarded(
        workspaceRoot,
        targets.ledger,
        'ledger',
        expected,
      );
      applied.push(`ledger(+${append.count})`);
      continue;
    }
    throw new JournalError('JOURNAL_CORRUPTED', `unknown journal step kind ${step.kind}`, { txnId: txn.txnId });
  }

  return applied;
}

/**
 * Return the actual missing append-only records, keyed by txnId+seq for the op
 * log and by commandId+idempotencyKey for the ledger.
 */
export function missingAppendSteps(workspaceRoot, projectId, txn) {
  const targets = targetsFor(workspaceRoot, projectId);
  const missing = [];
  for (const step of txn.steps) {
    if (step.kind !== 'oplog' && step.kind !== 'ledger') continue;
    const file = targets[step.kind];
    const expected = expectedAppendEntries(txn, step.kind);
    const inspected = inspectAppendFile(workspaceRoot, file, step.kind, expected);
    for (const entry of inspected.missing) {
      missing.push({ kind: step.kind, key: appendKey(step.kind, entry), entry });
    }
  }
  return {
    count: missing.length,
    keys: missing.map((entry) => entry.key),
    records: missing,
  };
}

export function markCommitted(workspaceRoot, projectId, txn) {
  assertTxnId(txn.txnId);
  const file = assertContained(
    workspaceRoot,
    path.join(journalDir(workspaceRoot, projectId), `${txn.txnId}.json`),
    'committed journal entry',
  );
  const next = { ...txn, state: 'committed', committedAt: new Date().toISOString() };
  validateJournal(next, { projectId, file });
  writeFileAtomic(workspaceRoot, file, JSON.stringify(next, null, 2));
  return file;
}

/**
 * Re-apply every prepared transaction. Idempotent: running it twice must leave
 * the same files and the same log/ledger entries.
 *
 * Committed transactions are NOT re-applied wholesale — a later commit may have
 * superseded their documents. Only their append-only steps are repaired when
 * entries are missing (for example after an op-log truncation).
 */
function writeConflictRecord(workspaceRoot, projectId, txn, { reason, currentHash = null, detail = null, evidence = null }) {
  const dir = journalDir(workspaceRoot, projectId);
  ensureSafeDirectory(workspaceRoot, dir);
  // The record name is derived from the journal's own bytes when available, so
  // a repeated reconcile of the same tampered journal reuses one record instead
  // of growing an unbounded pile, and no attacker-controlled field shapes it.
  const file = evidence
    ? path.join(dir, `${evidence}.conflict-${reason}.json`)
    : path.join(
        dir,
        `${assertTxnId(txn.txnId)}.conflict-${new Date().toISOString().replace(/[:.]/g, '-')}-${uniqueSuffix()}.json`,
      );
  const record = {
    schemaVersion: 'coframe.txn-conflict/v1',
    state: 'RECOVERY_CONFLICT',
    ownerAction: 'OWNER_REVIEW_REQUIRED',
    txnId: txn.txnId,
    projectId,
    reason,
    evidenceSha256: evidence,
    currentProjectHash: currentHash,
    journalProjectHashBefore: txn.projectHashBefore ?? txn.steps?.find((step) => step.kind === 'project')?.projectHashBefore ?? null,
    journalProjectHashAfter: txn.projectHashAfter ?? txn.steps?.find((step) => step.kind === 'project')?.projectHashAfter ?? null,
    detail,
    createdAt: new Date().toISOString(),
    note: 'The original journal and current manual project are preserved. No automatic merge or overwrite is permitted.',
  };
  if (!(evidence && fs.existsSync(file))) {
    writeFileAtomic(workspaceRoot, file, JSON.stringify(record, null, 2));
  }
  return { file, record };
}

function journalEvidenceId(workspaceRoot, projectId, txn) {
  try {
    const file = path.join(journalDir(workspaceRoot, projectId), `${assertTxnId(txn.txnId)}.json`);
    const bytes = readRegularFile(file, { allowMissing: true, label: 'journal evidence' });
    return bytes ? sha256Text(bytes).slice(0, 16) : null;
  } catch {
    return null;
  }
}

function conflictForPrepared(workspaceRoot, projectId, txn, error) {
  const currentHash = error?.detail?.currentHash ?? null;
  const reason = error.code === 'JOURNAL_PRECONDITION_UNVERIFIABLE'
    ? 'legacy-journal-precondition-unverifiable'
    : 'project-manual-conflict';
  const conflict = writeConflictRecord(workspaceRoot, projectId, txn, {
    reason,
    currentHash,
    detail: error.message,
    evidence: journalEvidenceId(workspaceRoot, projectId, txn),
  });
  throw new JournalError('RECOVERY_CONFLICT', error.message, {
    ...error.detail,
    conflictPath: conflict.file,
    ownerAction: 'OWNER_REVIEW_REQUIRED',
  });
}

/**
 * Reconcile while the caller already holds the project lock.
 *
 * Prepared v2 journals are guarded by before/after project hashes. Legacy v1
 * prepared journals have no reliable precondition and are converted into an
 * immutable conflict record instead of being replayed. Committed journals only
 * repair missing append-only records.
 */
/**
 * Detect journals whose *payload* fails structural validation before any step of
 * them can be replayed, and leave an independent, hash-addressed conflict record.
 *
 * The second independent review showed that tampering with `projectHashBefore`,
 * `projectHashAfter` or a step hash made `reconcile()` throw
 * `JOURNAL_SCHEMA_INVALID` without any durable evidence of the attempt. The
 * original journal is preserved byte-for-byte; the record name is derived from
 * the journal's own SHA256 (never from attacker-controlled fields), so repeated
 * reconciles of the same bytes do not create an unbounded pile of records.
 */
function scanInvalidJournalFiles(workspaceRoot, projectId) {
  const dir = journalDir(workspaceRoot, projectId);
  const stat = lstatOrNull(dir);
  if (!stat) return [];
  if (stat.isSymbolicLink() || !stat.isDirectory()) {
    throw new JournalError('JOURNAL_SCHEMA_INVALID', 'journal directory must be a real directory', { dir });
  }
  const invalid = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (!entry.name.endsWith('.json') || entry.name.includes('.conflict-')) continue;
    const file = path.join(dir, entry.name);
    const child = lstatOrNull(file);
    if (!child || !child.isFile()) continue;
    try {
      readJournal(file, { workspaceRoot, projectId });
      continue;
    } catch (error) {
      if (!(error instanceof JournalError)) throw error;
      let bytes;
      try {
        bytes = readRegularFile(file, { allowMissing: true, maxBytes: JOURNAL_MAX_BYTES, label: 'journal entry' });
      } catch (readError) {
        if (readError.code !== 'FILE_TOO_LARGE') throw readError;
        bytes = fs.readFileSync(file);
      }
      if (bytes === null) continue;
      const digest = sha256Buffer(bytes);
      const code = String(error.code ?? 'JOURNAL_INVALID').replace(/[^A-Za-z0-9_-]/g, '-').slice(0, 48);
      const recordFile = path.join(dir, `journal-invalid-${digest.slice(0, 16)}.conflict-${code}.json`);
      if (!lstatOrNull(recordFile)) {
        const record = {
          schemaVersion: 'coframe.txn-conflict/v1',
          state: 'RECOVERY_CONFLICT',
          ownerAction: 'OWNER_REVIEW_REQUIRED',
          txnId: `invalid-${digest.slice(0, 16)}`,
          projectId,
          reason: 'journal-integrity-invalid',
          errorCode: error.code ?? null,
          errorMessage: error.message,
          sourceJournal: {
            file: entry.name,
            bytes: bytes.length,
            sha256: `sha256:${digest}`,
          },
          note: 'The original journal file is preserved untouched and none of its steps was applied. The record name is derived from the source bytes, not from journal fields.',
          createdAt: new Date().toISOString(),
        };
        writeFileAtomic(workspaceRoot, recordFile, JSON.stringify(record, null, 2));
      }
      invalid.push({
        file,
        recordFile,
        sha256: `sha256:${digest}`,
        errorCode: error.code ?? null,
        errorMessage: error.message,
      });
    }
  }
  return invalid;
}

export function reconcileLocked(workspaceRoot, projectId, { faultHook = null } = {}) {
  const invalidJournals = scanInvalidJournalFiles(workspaceRoot, projectId);
  if (invalidJournals.length > 0) {
    throw new JournalError(
      'RECOVERY_CONFLICT',
      'journal integrity failure; the conflicting journal(s) were preserved for owner review and no step was applied',
      { ownerAction: 'OWNER_REVIEW_REQUIRED', invalidJournals },
    );
  }
  const report = {
    recovered: [],
    repairedAppends: [],
    alreadyCommitted: [],
    pending: [],
    conflicts: [],
  };
  const journals = listJournals(workspaceRoot, projectId);
  const conflictIds = new Set(
    journals
      .filter((txn) => txn.state === 'conflict' || txn.state === 'RECOVERY_CONFLICT')
      .map((txn) => txn.txnId),
  );
  for (const txn of journals) {
    if (txn.state === 'conflict' || txn.state === 'RECOVERY_CONFLICT') {
      if (!report.conflicts.includes(txn.txnId)) report.conflicts.push(txn.txnId);
      continue;
    }
    if (conflictIds.has(txn.txnId)) {
      if (!report.conflicts.includes(txn.txnId)) report.conflicts.push(txn.txnId);
      continue;
    }
    if (txn.state === 'committed') {
      const missing = missingAppendSteps(workspaceRoot, projectId, txn);
      if (missing.count > 0) {
        const applied = applyTransaction(workspaceRoot, projectId, txn, { only: ['oplog', 'ledger'] });
        report.repairedAppends.push({
          txnId: txn.txnId,
          commandId: txn.commandId ?? null,
          missingKeys: missing.keys,
          applied,
        });
      } else {
        report.alreadyCommitted.push(txn.txnId);
      }
      continue;
    }
    if (txn.schemaVersion !== JOURNAL_SCHEMA_VERSION) {
      conflictForPrepared(
        workspaceRoot,
        projectId,
        txn,
        new JournalError(
          'JOURNAL_PRECONDITION_UNVERIFIABLE',
          'legacy prepared journal has no before/after authoritative project hash',
          { txnId: txn.txnId },
        ),
      );
    }
    try {
      const applied = applyTransaction(workspaceRoot, projectId, txn, { faultHook });
      markCommitted(workspaceRoot, projectId, txn);
      report.recovered.push({ txnId: txn.txnId, commandId: txn.commandId ?? null, applied });
    } catch (error) {
      if (error instanceof JournalError && ['RECOVERY_CONFLICT', 'JOURNAL_APPEND_CONFLICT'].includes(error.code)) {
        conflictForPrepared(workspaceRoot, projectId, txn, error);
      }
      throw error;
    }
  }
  if (report.conflicts.length > 0) {
    throw new JournalError(
      'RECOVERY_CONFLICT',
      'recovery conflicts exist; owner review is required before any write',
      { ownerAction: 'OWNER_REVIEW_REQUIRED', txnIds: report.conflicts },
    );
  }
  return report;
}

/**
 * Public recovery entry point. Every caller writing state must use this lock.
 */
export async function reconcile(workspaceRoot, projectId, { faultHook = null, lock = {} } = {}) {
  const acquired = await acquireProjectLock(workspaceRoot, projectId, { commandId: 'recover', ...lock });
  try {
    return reconcileLocked(workspaceRoot, projectId, { faultHook });
  } finally {
    releaseProjectLock(workspaceRoot, projectId, acquired.token);
  }
}

/**
 * Historical evidence is never pruned. Kept as an explicit no-op for callers
 * that still link the old API.
 */
export function pruneCommittedJournals() {
  return 0;
}
