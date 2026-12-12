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
import { appendFileDurable } from './durable-fs.mjs';
import { workspacePaths } from './workspace.mjs';

export const RECOVERY_ACTION = 'recover';
export const RECOVERY_PLAN_SCHEMA_VERSION = 'coframe.recovery-plan/v1';
export const RECOVERY_GRANT_SCHEMA_VERSION = 'coframe.recovery-grant/v1';
export const RECOVERY_AUDIT_SCHEMA_VERSION = 'coframe.recovery-audit/v1';
export const RECOVERY_NONCE_SCHEMA_VERSION = 'coframe.recovery-nonce/v1';
export const DEFAULT_RECOVERY_TTL_MS = 300_000;
/** A grant may never be valid for more than one hour, even if a caller asks. */
export const MAX_RECOVERY_TTL_MS = 3_600_000;
/** Tolerated clock skew for `issuedAt` in the future. */
const MAX_CLOCK_SKEW_MS = 60_000;
const NONCE_PATTERN = /^[A-Za-z0-9_-]{16,128}$/;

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

export function normalizeWorkspace(workspaceRoot) {
  const resolved = path.resolve(workspaceRoot);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

function sha256Hex(value) {
  return createHash('sha256').update(value).digest('hex');
}

function sha256File(file) {
  let bytes;
  try {
    bytes = fs.readFileSync(file);
  } catch (error) {
    if (error.code === 'ENOENT') return { exists: false, bytes: 0, sha256: null };
    throw error;
  }
  return { exists: true, bytes: bytes.length, sha256: `sha256:${sha256Hex(bytes)}` };
}

function listJournalDigests(coframeDir) {
  const dir = path.join(coframeDir, 'journal');
  let names;
  try {
    names = fs.readdirSync(dir);
  } catch (error) {
    if (error.code === 'ENOENT') return [];
    throw error;
  }
  return names
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => {
      const digest = sha256File(path.join(dir, name));
      return { name, bytes: digest.bytes, sha256: digest.sha256 };
    });
}

/**
 * Read-only description of everything a recovery would act on.
 *
 * The digest of this plan is the authorization scope. It contains file content
 * hashes, so editing project.json, edit-state.json, the op log, the idempotency
 * ledger or any journal after a grant was issued invalidates that grant.
 */
export function buildRecoveryPlan(workspaceRoot, projectId) {
  const paths = workspacePaths(workspaceRoot);
  const projectDir = paths.projectDir(projectId);
  const projectFile = paths.projectFile(projectId);
  if (!fs.existsSync(projectDir) || !fs.existsSync(projectFile)) {
    throw new RecoveryAuthorizationError(
      ERROR_CODES.PROJECT_NOT_FOUND,
      `project "${projectId}" not found in workspace; there is no recovery plan to authorize`,
    );
  }
  const coframeDir = path.join(projectDir, 'coframe');
  let projectRevision = null;
  try {
    const project = JSON.parse(fs.readFileSync(projectFile, 'utf8'));
    projectRevision = Number.isInteger(project?.revision) ? project.revision : null;
  } catch {
    // An unreadable project document is itself a recovery case; the digest still
    // binds its exact bytes, which is what authorization cares about.
  }
  return {
    schemaVersion: RECOVERY_PLAN_SCHEMA_VERSION,
    action: RECOVERY_ACTION,
    workspace: normalizeWorkspace(workspaceRoot),
    projectId,
    projectRevision,
    project: { file: 'project.json', ...sha256File(projectFile) },
    state: { file: 'coframe/edit-state.json', ...sha256File(path.join(coframeDir, 'edit-state.json')) },
    oplog: { file: 'coframe/oplog.jsonl', ...sha256File(path.join(coframeDir, 'oplog.jsonl')) },
    ledger: { file: 'coframe/idempotency.jsonl', ...sha256File(path.join(coframeDir, 'idempotency.jsonl')) },
    journals: listJournalDigests(coframeDir),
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
  const issuedAt = new Date(now).toISOString();
  const expiresAt = new Date(now + ttlMs).toISOString();
  const chosenNonce = nonce ?? randomBytes(18).toString('base64url');
  if (!NONCE_PATTERN.test(chosenNonce)) throw new Error('recovery nonce has an invalid format');
  const envelope = {
    schemaVersion: RECOVERY_GRANT_SCHEMA_VERSION,
    action: RECOVERY_ACTION,
    operator: person,
    keyId: principal.keyId,
    workspace: normalizeWorkspace(plan.workspace ?? ''),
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
  if (normalizeWorkspace(grant.workspace ?? '') !== normalizeWorkspace(workspaceRoot)) {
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

/** Read-only replay check over the append-only nonce log. */
export function isRecoveryNonceUsed(workspaceRoot, projectId, nonce) {
  const file = recoveryNoncePath(workspaceRoot, projectId);
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT') return false;
    throw error;
  }
  for (const line of text.split('\n')) {
    if (line.trim() === '') continue;
    let record;
    try {
      record = JSON.parse(line);
    } catch {
      // Fail closed: an unreadable nonce log can never prove a nonce is unused.
      throw new RecoveryAuthorizationError(
        ERROR_CODES.RECOVERY_GRANT_INVALID,
        'the recovery nonce log is unreadable; refusing to reuse an owner grant',
      );
    }
    if (record?.nonce === nonce) return true;
  }
  return false;
}

/** Consume one nonce. Append-only; history is never rewritten. */
export function consumeRecoveryNonce(workspaceRoot, projectId, grant, { at = new Date().toISOString() } = {}) {
  appendFileDurable(
    workspaceRoot,
    recoveryNoncePath(workspaceRoot, projectId),
    `${JSON.stringify({
      schemaVersion: RECOVERY_NONCE_SCHEMA_VERSION,
      action: grant.action,
      projectId,
      keyId: grant.keyId,
      nonce: grant.nonce,
      grantDigest: grantDigest(grant),
      at,
    })}\n`,
  );
}

/** Append one recovery audit record. History is append-only and never rewritten. */
export function appendRecoveryAudit(workspaceRoot, projectId, record, { at = new Date().toISOString() } = {}) {
  appendFileDurable(
    workspaceRoot,
    recoveryAuditPath(workspaceRoot, projectId),
    `${JSON.stringify({
      schemaVersion: RECOVERY_AUDIT_SCHEMA_VERSION,
      action: RECOVERY_ACTION,
      projectId,
      workspace: normalizeWorkspace(workspaceRoot),
      at,
      ...record,
    })}\n`,
  );
}
