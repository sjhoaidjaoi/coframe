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
import { assertComponent } from './workspace.mjs';

export const JOURNAL_SCHEMA_VERSION = 'coframe.txn-journal/v1';
export const DEFAULT_LOCK_TTL_MS = 60_000;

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
  return path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe');
}

export function lockPath(workspaceRoot, projectId) {
  return path.join(coframeDir(workspaceRoot, projectId), 'lock.json');
}

export function journalDir(workspaceRoot, projectId) {
  return path.join(coframeDir(workspaceRoot, projectId), 'journal');
}

function writeFileAtomic(file, contents) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = `${file}.tmp-${process.pid}-${Date.now()}`;
  const handle = fs.openSync(temp, 'w');
  try {
    fs.writeFileSync(handle, contents, 'utf8');
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  fs.renameSync(temp, file);
}

function readJsonFile(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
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

function lockIsStale(lock, { ttlMs, now, hostname }) {
  if (!lock || typeof lock !== 'object') return true;
  const expired = Number.isFinite(lock.expiresAt) ? now > lock.expiresAt : true;
  const sameHost = lock.hostname === hostname;
  const ownerDead = sameHost ? !processAlive(lock.pid) : true;
  // A lock whose owner is still alive is never stolen, even past its TTL.
  if (sameHost && !ownerDead) return false;
  return expired || ownerDead;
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
    token = `${process.pid}-${now()}-${Math.random().toString(36).slice(2, 10)}`,
  } = options;
  const file = lockPath(workspaceRoot, projectId);
  const hostname = os.hostname();
  const deadline = now() + waitMs;
  let attempts = 0;

  for (;;) {
    attempts += 1;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const payload = {
      token,
      pid: process.pid,
      hostname,
      commandId,
      acquiredAt: now(),
      expiresAt: now() + ttlMs,
    };
    try {
      const handle = fs.openSync(file, 'wx');
      try {
        fs.writeFileSync(handle, JSON.stringify(payload, null, 2), 'utf8');
        fs.fsyncSync(handle);
      } finally {
        fs.closeSync(handle);
      }
      return { token, path: file, acquiredAt: payload.acquiredAt, attempts };
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }

    const existing = readJsonFile(file);
    if (lockIsStale(existing, { ttlMs, now: now(), hostname })) {
      // Reclaim by moving the stale lock aside; whoever wins the next `wx`
      // create owns the project. The stale file is kept as evidence.
      const stale = `${file}.stale-${now()}-${process.pid}`;
      try {
        fs.renameSync(file, stale);
      } catch {
        // Another process reclaimed it first; retry the normal path.
      }
      continue;
    }

    if (now() >= deadline) {
      throw new JournalError(
        'LOCK_UNAVAILABLE',
        `project "${projectId}" is locked by pid ${existing?.pid} on ${existing?.hostname} since ${existing?.acquiredAt}`,
        { lock: existing, attempts },
      );
    }
    await new Promise((resolve) => setTimeout(resolve, pollMs));
  }
}

export function releaseProjectLock(workspaceRoot, projectId, token) {
  const file = lockPath(workspaceRoot, projectId);
  const current = readJsonFile(file);
  if (!current || current.token !== token) {
    // Never delete a lock we do not own.
    return false;
  }
  try {
    fs.unlinkSync(file);
    return true;
  } catch {
    return false;
  }
}

/** Write the journal entry durably. Must complete before any target write. */
export function writeJournal(workspaceRoot, projectId, txn) {
  const dir = journalDir(workspaceRoot, projectId);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${txn.txnId}.json`);
  writeFileAtomic(file, JSON.stringify({ ...txn, schemaVersion: JOURNAL_SCHEMA_VERSION }, null, 2));
  return file;
}

export function readJournal(file) {
  const txn = readJsonFile(file);
  if (!txn || typeof txn !== 'object' || !txn.txnId) {
    throw new JournalError('JOURNAL_CORRUPTED', `journal entry ${file} is unreadable`, { file });
  }
  return txn;
}

export function listJournals(workspaceRoot, projectId) {
  const dir = journalDir(workspaceRoot, projectId);
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir)
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => readJournal(path.join(dir, name)));
}

function appendGuarded(file, entries, keyOf) {
  let existing = '';
  if (fs.existsSync(file)) existing = fs.readFileSync(file, 'utf8');
  const seen = new Set();
  for (const line of existing.split('\n')) {
    if (line.trim().length === 0) continue;
    try {
      const parsed = JSON.parse(line);
      seen.add(keyOf(parsed));
    } catch {
      // Unparsable lines are left untouched; strict readers decide what to do.
    }
  }
  const missing = entries.filter((entry) => !seen.has(keyOf(entry)));
  if (missing.length === 0) return 0;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, missing.map((entry) => `${JSON.stringify(entry)}\n`).join(''), 'utf8');
  return missing.length;
}

function targetsFor(workspaceRoot, projectId) {
  const projectDir = path.join(path.resolve(workspaceRoot), 'projects', projectId);
  return {
    project: path.join(projectDir, 'project.json'),
    'media-links': path.join(projectDir, 'media-links.json'),
    sidecar: path.join(coframeDir(workspaceRoot, projectId), 'edit-state.json'),
    oplog: path.join(coframeDir(workspaceRoot, projectId), 'oplog.jsonl'),
    ledger: path.join(coframeDir(workspaceRoot, projectId), 'idempotency.jsonl'),
  };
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
  const targets = targetsFor(workspaceRoot, projectId);
  const applied = [];

  for (const step of txn.steps) {
    if (only && !only.includes(step.kind)) continue;
    if (step.kind === 'project' || step.kind === 'media-links' || step.kind === 'sidecar') {
      const file = targets[step.kind];
      if (step.document === null) {
        if (fs.existsSync(file)) fs.unlinkSync(file);
      } else {
        writeFileAtomic(file, JSON.stringify(step.document, null, 2));
      }
      applied.push(step.kind);
      if (step.kind === 'project') faultHook?.('after-project');
      if (step.kind === 'media-links') faultHook?.('after-media-links');
      if (step.kind === 'sidecar') faultHook?.('after-sidecar');
      continue;
    }
    if (step.kind === 'oplog') {
      faultHook?.('before-oplog');
      const count = appendGuarded(
        targets.oplog,
        step.entries.map((entry, index) => ({ ...entry, txnId: txn.txnId, seq: index })),
        (entry) => `${entry.txnId}:${entry.seq}`,
      );
      applied.push(`oplog(+${count})`);
      faultHook?.('after-oplog');
      continue;
    }
    if (step.kind === 'ledger') {
      const count = appendGuarded(
        targets.ledger,
        [{ ...step.entry, txnId: txn.txnId }],
        (entry) => `${entry.txnId}:${entry.commandId}:${entry.idempotencyKey}`,
      );
      applied.push(`ledger(+${count})`);
      continue;
    }
    throw new JournalError('JOURNAL_CORRUPTED', `unknown journal step kind ${step.kind}`, { txnId: txn.txnId });
  }

  return applied;
}

/** How many append-only entries of a transaction are missing from disk. */
export function missingAppendSteps(workspaceRoot, projectId, txn) {
  const targets = targetsFor(workspaceRoot, projectId);
  let missing = 0;
  for (const step of txn.steps) {
    if (step.kind !== 'oplog' && step.kind !== 'ledger') continue;
    const file = targets[step.kind];
    const existing = fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : '';
    const seen = new Set();
    for (const line of existing.split('\n')) {
      if (line.trim().length === 0) continue;
      try {
        seen.add(JSON.parse(line).txnId);
      } catch {
        // ignored here; strict readers handle corruption
      }
    }
    if (!seen.has(txn.txnId)) missing += 1;
  }
  return missing;
}

export function markCommitted(workspaceRoot, projectId, txn) {
  const file = path.join(journalDir(workspaceRoot, projectId), `${txn.txnId}.json`);
  writeFileAtomic(file, JSON.stringify({ ...txn, state: 'committed', committedAt: new Date().toISOString() }, null, 2));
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
export function reconcile(workspaceRoot, projectId, { faultHook = null } = {}) {
  const report = { recovered: [], repairedAppends: [], alreadyCommitted: [], pending: [] };
  for (const txn of listJournals(workspaceRoot, projectId)) {
    if (txn.state === 'committed') {
      const missing = missingAppendSteps(workspaceRoot, projectId, txn);
      if (missing > 0) {
        const applied = applyTransaction(workspaceRoot, projectId, txn, { only: ['oplog', 'ledger'] });
        report.repairedAppends.push({ txnId: txn.txnId, commandId: txn.commandId ?? null, applied });
      } else {
        report.alreadyCommitted.push(txn.txnId);
      }
      continue;
    }
    const applied = applyTransaction(workspaceRoot, projectId, txn, { faultHook });
    markCommitted(workspaceRoot, projectId, txn);
    report.recovered.push({ txnId: txn.txnId, commandId: txn.commandId ?? null, applied });
  }
  return report;
}

/** Remove committed journal files older than the retention window. */
export function pruneCommittedJournals(workspaceRoot, projectId, { keepMs = 7 * 24 * 3600 * 1000, now = () => Date.now() } = {}) {
  const dir = journalDir(workspaceRoot, projectId);
  if (!fs.existsSync(dir)) return 0;
  let removed = 0;
  for (const name of fs.readdirSync(dir)) {
    if (!name.endsWith('.json')) continue;
    const file = path.join(dir, name);
    const txn = readJsonFile(file);
    if (!txn || txn.state !== 'committed') continue;
    const committedAt = Date.parse(txn.committedAt ?? '');
    if (Number.isFinite(committedAt) && now() - committedAt < keepMs) continue;
    fs.unlinkSync(file);
    removed += 1;
  }
  return removed;
}
