/**
 * Owner-authorized recovery for the CoFrame edit command layer (R00.2.5-T02-R2).
 *
 * Why this module exists
 * ----------------------
 * R00.2.5-T02-R1 gated recovery behind a fixed confirmation string
 * (`RESTORE-VERIFIED-HISTORY`) and three free-text fields. That is not
 * authentication: anybody who can read the CLI help can reproduce the string,
 * and the AI entry had the same `recover` subcommand as the owner console. The
 * T02-R1 review found that the AI editing CLI could therefore perform a
 * recovery write.
 *
 * The fix is a real owner-HMAC grant, bound to all of:
 *   - the action (`recover` only),
 *   - the concrete workspace,
 *   - the project id,
 *   - the exact recovery plan (a digest over the bytes the recovery will act on),
 *   - a random single-use nonce and a short validity window,
 *   - the owner key id.
 *
 * Recovery writes are only reachable through this module, and only from a
 * principal whose channel is `owner` (the trusted owner console). The AI entry
 * refuses `recover` and `migrate` before any file is touched.
 *
 * Trust assumption (local prototype, stated explicitly)
 * -----------------------------------------------------
 * This is process-level separation, not OS-level isolation. Any process running
 * as the same Windows user that can read the owner key file can mint a grant.
 * The prototype assumes the owner key is stored outside the repository
 * (`%USERPROFILE%\.coframe\owner-key.json`) with an ACL that ordinary automation
 * is not granted, and it must not claim production-grade isolation. See
 * `docs/coframe-v2/security/windows-acl-check-2026-12-12.md` and
 * `docs/ARCHITECTURE.md`.
 */
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { canonicalJson } from './timeline-v1.mjs';
import { ERROR_CODES } from './command-schema.mjs';
import {
  appendFileDurable,
  lstatOrNull,
  pathsReferToSameLocation,
  readRegularFile,
  realPathOrNull,
} from './durable-fs.mjs';
import { workspacePaths } from './workspace.mjs';

export const RECOVERY_ACTION = 'recover';
/**
 * R2.1: v2 covers every file whose bytes or existence can change the recovery
 * decision/result, not just the four sidecars and the journal list.
 */
export const RECOVERY_PLAN_SCHEMA_VERSION = 'coframe.recovery-plan/v2';
export const RECOVERY_GRANT_SCHEMA_VERSION = 'coframe.recovery-grant/v1';
export const RECOVERY_AUDIT_SCHEMA_VERSION = 'coframe.recovery-audit/v1';
export const RECOVERY_NONCE_SCHEMA_VERSION = 'coframe.recovery-nonce/v1';
export const DEFAULT_RECOVERY_TTL_MS = 300_000;
/** A grant may never be valid for more than one hour, even if a caller asks. */
export const MAX_RECOVERY_TTL_MS = 3_600_000;
/** Tolerated clock skew for `issuedAt` in the future. */
const MAX_CLOCK_SKEW_MS = 60_000;
const NONCE_PATTERN = /^[A-Za-z0-9_-]{16,128}$/;
const PLAN_INPUT_MAX_BYTES = 64 * 1024 * 1024;
const NONCE_LOG_MAX_BYTES = 64 * 1024 * 1024;

/** Error type whose `code` is a stable EditResult error code. */
export class RecoveryAuthorizationError extends Error {
  constructor(code, message, details = {}) {
    super(message);
    this.name = 'RecoveryAuthorizationError';
    this.code = code;
    this.status = 'rejected';
    this.details = details;
  }
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/**
 * Canonical workspace identity used by grants and plans.
 *
 * `path.resolve()` only normalizes `..`/`.` lexically; it does not resolve a
 * junction or a directory symlink. The R2 review found that the code claimed
 * realpath normalization while it only lower-cased the lexical path. This
 * function now asks the OS for the real path, so two aliases of the same
 * workspace cannot be used to bypass grant binding. Windows comparisons are
 * case-insensitive.
 */
export function normalizeWorkspace(workspaceRoot) {
  const resolved = path.resolve(workspaceRoot);
  const real = realPathOrNull(resolved, 'workspace root');
  if (real === null) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `workspace root does not exist: ${resolved}`,
      { workspace: resolved },
    );
  }
  const stat = lstatOrNull(real);
  if (!stat || !stat.isDirectory()) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `workspace root is not a directory: ${resolved}`,
      { workspace: resolved },
    );
  }
  return process.platform === 'win32' ? real.toLowerCase() : real;
}

function sha256Hex(value) {
  return createHash('sha256').update(value).digest('hex');
}

function planUnsafe(message, details = {}) {
  return new RecoveryAuthorizationError(ERROR_CODES.RECOVERY_PLAN_UNSAFE, message, details);
}

/** Deterministic code-unit ordering. Never rely on `readdir` order or locale. */
function compareNames(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

function planRoot(workspaceRoot) {
  const resolved = path.resolve(workspaceRoot);
  const real = realPathOrNull(resolved, 'workspace root');
  if (real === null) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `workspace root does not exist: ${resolved}`,
    );
  }
  const stat = lstatOrNull(real);
  if (!stat || !stat.isDirectory()) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `workspace root is not a directory: ${resolved}`,
    );
  }
  return real;
}

/** Plan-relative path with forward slashes (used in records and error details). */
function planRelative(root, target) {
  return path.relative(root, target).split(path.sep).join('/');
}

/**
 * Verify every existing component of `target` between the plan root and the
 * target's parent.
 *
 * Recovery must not only check the final file: a missing file inside a linked
 * parent would otherwise be recorded as a legitimate `missing` input. Every
 * component that exists must be a real directory whose real path equals its
 * lexical path, so a symlink, junction or reparse point is refused before any
 * child is described. A missing component stops the walk: nothing can exist
 * below a missing directory, and the nearest existing ancestor was just proven
 * real.
 */
function assertPlanAncestorChain(root, target, label) {
  const relative = path.relative(root, target);
  if (relative === '' || relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) {
    throw planUnsafe(`${label} is outside the recovery plan root`, { file: target });
  }
  const segments = relative.split(path.sep);
  let current = root;
  for (let index = 0; index < segments.length - 1; index += 1) {
    current = path.join(current, segments[index]);
    const stat = lstatOrNull(current);
    if (!stat) return;
    const file = planRelative(root, current);
    if (stat.isSymbolicLink()) {
      throw planUnsafe(`${label} ancestor must not be a symbolic link`, { file });
    }
    if (!stat.isDirectory()) {
      throw planUnsafe(`${label} ancestor must be a real directory`, { file });
    }
    const real = realPathOrNull(current, `${label} ancestor`);
    if (real === null || !pathsReferToSameLocation(real, current)) {
      throw planUnsafe(`${label} ancestor resolves through a link or reparse point`, { file, realPath: real });
    }
  }
}

/**
 * Validate a plan directory (e.g. `projects/<id>/coframe`) itself.
 *
 * `allowMissing` preserves the legitimate "the sidecar directory does not exist
 * yet" recovery case, but only after the ancestor chain above was proven safe.
 */
function assertPlanDirectoryPath(root, dir, label, { allowMissing }) {
  assertPlanAncestorChain(root, dir, label);
  const file = planRelative(root, dir);
  const stat = lstatOrNull(dir);
  if (!stat) {
    if (allowMissing) return { exists: false };
    throw planUnsafe(`${label} is missing`, { file });
  }
  if (stat.isSymbolicLink()) {
    throw planUnsafe(`${label} must not be a symbolic link`, { file });
  }
  if (!stat.isDirectory()) {
    throw planUnsafe(`${label} must be a real directory`, { file });
  }
  const real = realPathOrNull(dir, label);
  if (real === null || !pathsReferToSameLocation(real, dir)) {
    throw planUnsafe(`${label} resolves through a link or reparse point`, { file, realPath: real });
  }
  return { exists: true };
}

/**
 * Describe one recovery input.
 *
 * A missing file is a legitimate plan state (recorded as `exists:false`). A
 * link, a directory where a file is expected, or a path whose real target is
 * different from its lexical path is refused: recovery must never read or write
 * through an alias that the owner did not authorize.
 */
function readPlanFile(root, relativePath, label) {
  const file = path.join(root, relativePath);
  const planPath = relativePath.split(path.sep).join('/');
  assertPlanAncestorChain(root, file, label);
  const stat = lstatOrNull(file);
  if (!stat) {
    return {
      record: { file: planPath, exists: false, type: 'missing', bytes: 0, sha256: null },
      bytes: null,
    };
  }
  if (stat.isSymbolicLink()) {
    throw planUnsafe(`${label} must not be a symbolic link`, { file: planPath });
  }
  if (!stat.isFile()) {
    throw planUnsafe(`${label} must be a regular file`, { file: planPath });
  }
  const real = realPathOrNull(file, label);
  if (real === null || !pathsReferToSameLocation(real, file)) {
    throw planUnsafe(`${label} resolves through a link or reparse point`, { file: planPath, realPath: real });
  }
  let bytes;
  try {
    bytes = readRegularFile(file, {
      allowMissing: false,
      maxBytes: PLAN_INPUT_MAX_BYTES,
      label,
    });
  } catch (error) {
    throw planUnsafe(`${label} cannot be read for the recovery plan (${error.code ?? error.name})`, {
      file: planPath,
      causeCode: error.code ?? error.name ?? null,
    });
  }
  return {
    record: {
      file: planPath,
      exists: true,
      type: 'file',
      bytes: bytes.length,
      sha256: `sha256:${sha256Hex(bytes)}`,
    },
    bytes,
  };
}

function listPlanDirectory(root, relativePath, label, { include }) {
  const dir = path.join(root, relativePath);
  const planPath = relativePath.split(path.sep).join('/');
  assertPlanAncestorChain(root, dir, label);
  const stat = lstatOrNull(dir);
  if (!stat) {
    return {
      dir: { file: planPath, exists: false, type: 'missing', entries: [] },
    };
  }
  if (stat.isSymbolicLink()) {
    throw planUnsafe(`${label} must not be a symbolic link`, { file: planPath });
  }
  if (!stat.isDirectory()) {
    throw planUnsafe(`${label} must be a directory`, { file: planPath });
  }
  const real = realPathOrNull(dir, label);
  if (real === null || !pathsReferToSameLocation(real, dir)) {
    throw planUnsafe(`${label} resolves through a link or reparse point`, { file: planPath, realPath: real });
  }
  let names;
  try {
    names = fs.readdirSync(dir).filter(include).sort(compareNames);
  } catch (error) {
    throw planUnsafe(`${label} cannot be listed (${error.code ?? error.name})`, {
      file: planPath,
      causeCode: error.code ?? error.name ?? null,
    });
  }
  const entries = names.map((name) => {
    const child = path.join(relativePath, name);
    return readPlanFile(root, child, `${label} entry`).record;
  });
  return {
    dir: { file: planPath, exists: true, type: 'directory', entries },
  };
}

/**
 * Read-only description of everything a recovery would act on.
 *
 * The digest of this plan is the authorization scope. It contains file content
 * hashes and existence/type information for every input the recovery path reads
 * (see `state-store.mjs`): the project document, edit state, op log, idempotency
 * ledger, journal inventory, and the legacy migration marker/report/backups.
 *
 * Deliberately excluded:
 *  - `coframe/recovery-nonces.jsonl`: one-time grant replay state. It is read
 *    and written by the authorization protocol itself (strictly, under the
 *    project lock), not an input to the recovery decision. Including it would
 *    make every issued grant change its own plan.
 *  - `coframe/recovery-audit.jsonl`: recovery audit output. It is append-only
 *    output, not an input, and is persisted with the strict append path.
 *  - `coframe/project.lock` / lock metadata: coordination state, not recovery
 *    input.
 */
export function buildRecoveryPlan(workspaceRoot, projectId) {
  const root = planRoot(workspaceRoot);
  const paths = workspacePaths(root);
  const projectDir = paths.projectDir(projectId);
  const projectFile = paths.projectFile(projectId);
  const projectDirStat = lstatOrNull(projectDir);
  if (!projectDirStat) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `project "${projectId}" not found in workspace; there is no recovery plan to authorize`,
    );
  }
  assertPlanDirectoryPath(root, projectDir, 'project directory', { allowMissing: false });
  if (lstatOrNull(projectFile) === null) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `project "${projectId}" has no project.json; there is no recovery plan to authorize`,
    );
  }
  const relativeProjectDir = path.relative(root, projectDir).split(path.sep).join('/');
  const coframeDir = path.join(projectDir, 'coframe');
  const coframeRelative = path.relative(root, coframeDir).split(path.sep).join('/');
  // The coframe directory itself is the parent of every sidecar, journal and
  // legacy input below. Validate it explicitly (before the file-level missing
  // shortcuts) so a linked parent cannot turn the whole plan into `missing`.
  assertPlanDirectoryPath(root, coframeDir, 'coframe directory', { allowMissing: true });
  const projectInput = readPlanFile(root, `${relativeProjectDir}/project.json`, 'project.json');
  let projectRevision = null;
  try {
    const project = JSON.parse(projectInput.bytes.toString('utf8'));
    projectRevision = Number.isInteger(project?.revision) ? project.revision : null;
  } catch {
    // An unreadable project document is itself a recovery case; the digest still
    // binds its exact bytes, which is what authorization cares about.
  }
  const journalDir = listPlanDirectory(root, `${coframeRelative}/journal`, 'journal directory', {
    include: (name) => name.endsWith('.json'),
  });
  const legacyBackupDir = listPlanDirectory(
    root,
    `${coframeRelative}/legacy-backups`,
    'legacy backup directory',
    { include: () => true },
  );
  return {
    schemaVersion: RECOVERY_PLAN_SCHEMA_VERSION,
    action: RECOVERY_ACTION,
    workspace: normalizeWorkspace(root),
    projectId,
    projectRevision,
    project: projectInput.record,
    state: readPlanFile(root, `${coframeRelative}/edit-state.json`, 'edit-state sidecar').record,
    oplog: readPlanFile(root, `${coframeRelative}/oplog.jsonl`, 'op log').record,
    ledger: readPlanFile(root, `${coframeRelative}/idempotency.jsonl`, 'idempotency ledger').record,
    journals: journalDir.dir.entries,
    journalDir: { file: journalDir.dir.file, exists: journalDir.dir.exists, type: journalDir.dir.type },
    legacyPending: readPlanFile(
      root,
      `${coframeRelative}/legacy-migration-pending.json`,
      'legacy migration pending marker',
    ).record,
    legacyReport: readPlanFile(
      root,
      `${coframeRelative}/legacy-migration-report.json`,
      'legacy migration report',
    ).record,
    legacyBackups: legacyBackupDir.dir.entries,
    legacyBackupDir: {
      file: legacyBackupDir.dir.file,
      exists: legacyBackupDir.dir.exists,
      type: legacyBackupDir.dir.type,
    },
  };
}

export function recoveryPlanDigest(plan) {
  return `sha256:${sha256Hex(canonicalJson(plan))}`;
}

function grantEnvelope(grant) {
  const { signature: _signature, ...envelope } = grant;
  return envelope;
}

function grantDigest(grant) {
  return `sha256:${sha256Hex(canonicalJson(grantEnvelope(grant)))}`;
}

/** Digest of the signed grant envelope, for audit records. Null when absent. */
export function recoveryGrantDigest(grant) {
  return isPlainObject(grant) ? grantDigest(grant) : null;
}

function invalid(message, details = {}) {
  return { ok: false, code: ERROR_CODES.RECOVERY_GRANT_INVALID, message, ...details };
}

function parseTimestamp(value) {
  if (typeof value !== 'string' || value.length === 0) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * Mint one owner recovery grant. Only a trusted owner principal can sign; a
 * caller without the key cannot produce a valid signature.
 */
export function createRecoveryGrant({
  principal,
  plan,
  operator = null,
  ttlMs = DEFAULT_RECOVERY_TTL_MS,
  now = Date.now(),
  nonce = null,
}) {
  if (!principal || principal.channel !== 'owner' || !principal.key) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_REQUIRES_OWNER,
      'only the owner principal (owner console with the owner key) can create a recovery grant',
    );
  }
  if (!isPlainObject(plan) || plan.schemaVersion !== RECOVERY_PLAN_SCHEMA_VERSION) {
    throw new Error('a signed recovery grant requires a recovery plan');
  }
  if (plan.action !== RECOVERY_ACTION) throw new Error('the recovery plan action must be recover');
  if (!Number.isFinite(ttlMs) || ttlMs <= 0 || ttlMs > MAX_RECOVERY_TTL_MS) {
    throw new Error(`recovery grant ttl must be within (0, ${MAX_RECOVERY_TTL_MS}] ms`);
  }
  const person = operator ?? principal.actor;
  if (typeof person !== 'string' || person.length === 0) throw new Error('operator must be a non-empty string');
  if (typeof plan.workspace !== 'string' || plan.workspace.length === 0) {
    throw new Error('a recovery plan must carry a normalized workspace');
  }
  const issuedAt = new Date(now).toISOString();
  const expiresAt = new Date(now + ttlMs).toISOString();
  const chosenNonce = nonce ?? randomBytes(18).toString('base64url');
  if (!NONCE_PATTERN.test(chosenNonce)) throw new Error('recovery nonce has an invalid format');
  const envelope = {
    schemaVersion: RECOVERY_GRANT_SCHEMA_VERSION,
    action: RECOVERY_ACTION,
    operator: person,
    keyId: principal.keyId,
    workspace: normalizeWorkspace(plan.workspace),
    projectId: plan.projectId,
    recoveryPlanDigest: recoveryPlanDigest(plan),
    issuedAt,
    expiresAt,
    nonce: chosenNonce,
  };
  const signature = createHmac('sha256', principal.key).update(canonicalJson(envelope), 'utf8').digest('base64url');
  return { ...envelope, signature };
}

/**
 * Verify a grant against the *live* plan and the caller's bindings.
 *
 * Pure read: it does not consume the nonce. The executor consumes the nonce
 * under the project lock immediately before it writes.
 */
export function verifyRecoveryGrant({
  principal,
  plan,
  grant,
  workspaceRoot,
  projectId,
  now = Date.now(),
  nonceAlreadyUsed = false,
}) {
  if (!principal || principal.channel !== 'owner' || !principal.key) {
    return {
      ok: false,
      code: ERROR_CODES.RECOVERY_REQUIRES_OWNER,
      message: 'recovery requires the trusted owner console; the AI entry cannot recover',
    };
  }
  if (grant === null || grant === undefined) {
    return {
      ok: false,
      code: ERROR_CODES.OWNER_GRANT_REQUIRED,
      message: 'recovery requires an owner-signed recovery grant',
    };
  }
  if (!isPlainObject(grant)) return invalid('recovery grant must be a JSON object');
  if (grant.schemaVersion !== RECOVERY_GRANT_SCHEMA_VERSION) {
    return invalid(`recovery grant schemaVersion must be ${RECOVERY_GRANT_SCHEMA_VERSION}`);
  }
  if (grant.action !== RECOVERY_ACTION) return invalid('recovery grant action must be recover');
  if (typeof grant.operator !== 'string' || grant.operator.length === 0) return invalid('recovery grant operator is required');
  if (typeof grant.keyId !== 'string' || grant.keyId.length === 0) return invalid('recovery grant keyId is required');
  if (typeof grant.nonce !== 'string' || !NONCE_PATTERN.test(grant.nonce)) return invalid('recovery grant nonce is invalid');
  const issuedAt = parseTimestamp(grant.issuedAt);
  const expiresAt = parseTimestamp(grant.expiresAt);
  if (issuedAt === null || expiresAt === null) return invalid('recovery grant timestamps must be valid ISO-8601 values');
  if (expiresAt <= issuedAt) return invalid('recovery grant expiresAt must be after issuedAt');
  if (expiresAt - issuedAt > MAX_RECOVERY_TTL_MS) return invalid('recovery grant validity window is too long');
  if (issuedAt > now + MAX_CLOCK_SKEW_MS) return invalid('recovery grant issuedAt is in the future');
  if (expiresAt <= now) return invalid('recovery grant has expired');
  if (grant.keyId !== principal.keyId) return invalid('recovery grant was signed by a different owner key');
  if (typeof grant.workspace !== 'string' || grant.workspace.length === 0) {
    return invalid('recovery grant workspace is missing');
  }
  let grantWorkspace;
  let liveWorkspace;
  try {
    grantWorkspace = normalizeWorkspace(grant.workspace);
    liveWorkspace = normalizeWorkspace(workspaceRoot);
  } catch {
    // An unverifiable workspace (deleted, unreadable, reparse failure) can never
    // be proven equal to the grant binding.
    return invalid('recovery grant workspace cannot be verified');
  }
  if (grantWorkspace !== liveWorkspace) {
    return invalid('recovery grant is bound to a different workspace');
  }
  if (grant.projectId !== projectId || plan.projectId !== projectId) {
    return invalid('recovery grant is bound to a different project');
  }
  if (grant.recoveryPlanDigest !== recoveryPlanDigest(plan)) {
    return invalid('the recovery plan changed after this grant was issued');
  }
  if (typeof grant.signature !== 'string' || grant.signature.length === 0) {
    return invalid('recovery grant signature is missing');
  }
  const expected = createHmac('sha256', principal.key)
    .update(canonicalJson(grantEnvelope(grant)), 'utf8')
    .digest('base64url');
  const given = Buffer.from(grant.signature, 'base64url');
  const wanted = Buffer.from(expected, 'base64url');
  if (given.length !== wanted.length || !timingSafeEqual(given, wanted)) {
    return invalid('recovery grant signature is invalid');
  }
  if (nonceAlreadyUsed) return invalid('recovery grant nonce was already used (replay refused)');
  return {
    ok: true,
    code: null,
    message: 'owner recovery grant verified',
    planDigest: grant.recoveryPlanDigest,
    grantDigest: grantDigest(grant),
  };
}

export function recoveryNoncePath(workspaceRoot, projectId) {
  return path.join(workspacePaths(workspaceRoot).projectDir(projectId), 'coframe', 'recovery-nonces.jsonl');
}

export function recoveryAuditPath(workspaceRoot, projectId) {
  return path.join(workspacePaths(workspaceRoot).projectDir(projectId), 'coframe', 'recovery-audit.jsonl');
}

/**
 * Strict read of the append-only nonce log.
 *
 * The nonce log is authorization state, not a recovery input, so it is not part
 * of the plan digest. It still gets its own fail-closed treatment: a link, a
 * non-regular file, a malformed line, a foreign project id or a duplicate nonce
 * makes replay impossible to prove and therefore refuses the grant.
 */
function readRecoveryNonceRecords(workspaceRoot, projectId) {
  const file = recoveryNoncePath(workspaceRoot, projectId);
  let bytes;
  try {
    bytes = readRegularFile(file, {
      allowMissing: true,
      maxBytes: NONCE_LOG_MAX_BYTES,
      label: 'recovery nonce log',
    });
  } catch (error) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_GRANT_INVALID,
      `the recovery nonce log is unreadable; refusing to reuse an owner grant (${error.code ?? error.name})`,
      { causeCode: error.code ?? error.name ?? null },
    );
  }
  if (bytes === null) return [];
  const records = [];
  const seen = new Set();
  for (const line of bytes.toString('utf8').split('\n')) {
    if (line.trim() === '') continue;
    let record;
    try {
      record = JSON.parse(line);
    } catch {
      throw new RecoveryAuthorizationError(
        ERROR_CODES.RECOVERY_GRANT_INVALID,
        'the recovery nonce log contains an unreadable record; refusing to reuse an owner grant',
      );
    }
    if (
      record?.schemaVersion !== RECOVERY_NONCE_SCHEMA_VERSION ||
      record?.projectId !== projectId ||
      typeof record?.nonce !== 'string' ||
      !NONCE_PATTERN.test(record.nonce) ||
      typeof record?.at !== 'string'
    ) {
      throw new RecoveryAuthorizationError(
        ERROR_CODES.RECOVERY_GRANT_INVALID,
        'the recovery nonce log contains an invalid record; refusing to reuse an owner grant',
      );
    }
    if (seen.has(record.nonce)) {
      throw new RecoveryAuthorizationError(
        ERROR_CODES.RECOVERY_GRANT_INVALID,
        'the recovery nonce log contains a duplicate nonce; refusing to reuse an owner grant',
      );
    }
    seen.add(record.nonce);
    records.push(record);
  }
  return records;
}

/** Read-only replay check over the append-only nonce log. */
export function isRecoveryNonceUsed(workspaceRoot, projectId, nonce) {
  return readRecoveryNonceRecords(workspaceRoot, projectId).some((record) => record.nonce === nonce);
}

/** Consume one nonce. Append-only; history is never rewritten. */
export function consumeRecoveryNonce(workspaceRoot, projectId, grant, { at = new Date().toISOString() } = {}) {
  if (
    !isPlainObject(grant) ||
    grant.action !== RECOVERY_ACTION ||
    grant.projectId !== projectId ||
    typeof grant.nonce !== 'string' ||
    !NONCE_PATTERN.test(grant.nonce)
  ) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_GRANT_INVALID,
      'a recovery nonce can only be consumed for a matching recovery grant',
    );
  }
  // Re-check under the caller's project lock: the read-only verify happened
  // earlier, and another process must not be able to squeeze a replay in.
  if (isRecoveryNonceUsed(workspaceRoot, projectId, grant.nonce)) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_GRANT_INVALID,
      'recovery grant nonce was already used (replay refused)',
    );
  }
  const record = {
    schemaVersion: RECOVERY_NONCE_SCHEMA_VERSION,
    action: grant.action,
    projectId,
    keyId: grant.keyId,
    nonce: grant.nonce,
    grantDigest: grantDigest(grant),
    at,
  };
  try {
    appendFileDurable(
      workspaceRoot,
      recoveryNoncePath(workspaceRoot, projectId),
      `${JSON.stringify(record)}\n`,
    );
  } catch (error) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_NONCE_UNRECORDED,
      `the one-time recovery nonce could not be persisted; recovery must not start (${error.code ?? error.name})`,
      { causeCode: error.code ?? error.name ?? null },
    );
  }
  return record;
}

/**
 * Append one recovery audit record. History is append-only and never rewritten.
 *
 * The append is durable (fsync + directory fsync) and refuses a link or a
 * non-regular target. A failure is surfaced as `RECOVERY_AUDIT_FAILED`; the
 * caller decides whether the recovery may start (started), must stop (failed),
 * or must report a completed-but-unrecorded recovery (succeeded).
 */
export function appendRecoveryAudit(workspaceRoot, projectId, record, { at = new Date().toISOString() } = {}) {
  const line = {
    schemaVersion: RECOVERY_AUDIT_SCHEMA_VERSION,
    action: RECOVERY_ACTION,
    projectId,
    workspace: normalizeWorkspace(workspaceRoot),
    at,
    ...record,
  };
  try {
    appendFileDurable(
      workspaceRoot,
      recoveryAuditPath(workspaceRoot, projectId),
      `${JSON.stringify(line)}\n`,
    );
  } catch (error) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.RECOVERY_AUDIT_FAILED,
      `the recovery ${record?.result ?? 'audit'} record could not be persisted (${error.code ?? error.name})`,
      {
        phase: record?.result ?? null,
        causeCode: error.code ?? error.name ?? null,
      },
    );
  }
  return line;
}
