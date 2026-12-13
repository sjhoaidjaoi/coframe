/**
 * Trusted caller context for the CoFrame edit command layer (R00.2.5-T02-R1).
 *
 * Why this module exists
 * ----------------------
 * `EditCommand/v1` is attacker-controlled JSON. `source.kind`, `source.actor`,
 * `force`, `overrideReason` and `lockedBy` are ordinary fields, so neither the
 * schema nor the executor may treat them as proof of a human operator. The
 * authority to lock, unlock or force must come from the *process* that calls the
 * executor, never from the payload it forwards.
 *
 * Channels
 * --------
 * - `ai`     : the AI pipeline / automation entry (`coframe-edit.mjs`). It may
 *              submit ordinary edits only. It cannot claim `source.kind=human`,
 *              cannot create or release locks, and cannot force an override.
 * - `owner`  : the local owner console (`coframe-owner-console.mjs`), which runs
 *              with the owner key and attaches an HMAC grant to every command.
 *              The key lives outside the repository; an AI that only writes
 *              JSON cannot produce a valid grant.
 *
 * Default = `ai`. Forgetting to pass a principal can never grant human
 * authority; it fail-closes to the least privileged channel.
 *
 * Trust assumption (local prototype, stated explicitly)
 * -----------------------------------------------------
 * The boundary is process-level, not OS-level: whoever can read the owner key
 * file can sign grants. The prototype therefore assumes the owner key is stored
 * outside the repository (for example `%USERPROFILE%\\.coframe\\owner-key.json`)
 * and that any automated agent is not given read access to it. When this layer
 * is exposed over HTTP, the server must bind the caller's role itself and must
 * never accept a role from the request body. See
 * `docs/coframe-v2/edit-command-protocol.md` §9.2.
 */
import { createHmac, randomBytes, timingSafeEqual, createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { canonicalJson } from './timeline-v1.mjs';
import { ERROR_CODES } from './command-schema.mjs';

export const PRINCIPAL_SCHEMA_VERSION = 'coframe.principal/v1';
export const GRANT_SCHEMA_VERSION = 'coframe.owner-grant/v1';
export const CHANNELS = Object.freeze(['ai', 'owner']);
export const LOCK_OPERATIONS = Object.freeze(['lockItems', 'unlockItems']);
/** Default lifetime of one signed owner grant. One command, short window. */
export const DEFAULT_GRANT_TTL_MS = 120_000;

const OWNER_KEY_SCHEMA = 'coframe.owner-key/v1';
const KEY_BYTES = 32;

function fail(code, message) {
  return { ok: false, code, message };
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/** Command content that a grant is bound to (the grant itself is excluded). */
export function grantPayload(command) {
  const copy = { ...command };
  delete copy.ownerGrant;
  return canonicalJson(copy);
}

export function commandDigest(command) {
  return `sha256:${createHash('sha256').update(grantPayload(command), 'utf8').digest('hex')}`;
}

function grantSignature({ key, envelope }) {
  return createHmac('sha256', key).update(canonicalJson(envelope), 'utf8').digest('base64url');
}

function normalizeKey(key) {
  if (Buffer.isBuffer(key)) return key;
  if (typeof key === 'string') return Buffer.from(key, 'base64url');
  throw new Error('owner key must be a Buffer or base64url string');
}

function assertChannel(channel) {
  if (!CHANNELS.includes(channel)) {
    throw new Error(`principal channel must be one of ${CHANNELS.join(', ')}: ${JSON.stringify(channel)}`);
  }
}

/** The automation channel. Least privilege, and the safe default. */
export function createAiPrincipal({ actor = 'coframe-ai', tool = 'coframe-edit.mjs' } = {}) {
  if (!actor) throw new Error('ai principal requires a non-empty actor');
  return Object.freeze({ schemaVersion: PRINCIPAL_SCHEMA_VERSION, channel: 'ai', actor, tool, key: null, keyId: null });
}

/**
 * The human channel. Requires the owner key; the executor verifies a signed
 * grant per command, so holding the key is what makes an operator the owner.
 */
export function createOwnerPrincipal({ actor, key, keyId, tool = 'coframe-owner-console.mjs' } = {}) {
  if (!actor) throw new Error('owner principal requires a non-empty --operator');
  const normalized = normalizeKey(key);
  if (normalized.length < KEY_BYTES) throw new Error(`owner key must be at least ${KEY_BYTES} bytes`);
  return Object.freeze({
    schemaVersion: PRINCIPAL_SCHEMA_VERSION,
    channel: 'owner',
    actor,
    tool,
    key: normalized,
    keyId: keyId ?? `owner-${createHash('sha256').update(normalized).digest('hex').slice(0, 8)}`,
  });
}

export const DEFAULT_AI_PRINCIPAL = createAiPrincipal();

function isPrincipal(value) {
  return (
    isPlainObject(value) &&
    value.schemaVersion === PRINCIPAL_SCHEMA_VERSION &&
    CHANNELS.includes(value.channel) &&
    typeof value.actor === 'string' &&
    value.actor.length > 0
  );
}

/**
 * Authorize one already-schema-validated command against the trusted principal.
 * This is the only place human authority is decided.
 *
 * @returns {{ok: true, audit: object|null} | {ok: false, code: string, message: string}}
 */
export function authorizeCommand(command, principal, { now = Date.now() } = {}) {
  const claimsHuman = command.source?.kind === 'human';
  const needsOwnerAuthority = claimsHuman || command.force === true || LOCK_OPERATIONS.includes(command.operationType);

  // Ordinary AI/system commands need no human authority and run on either channel.
  if (!needsOwnerAuthority) return { ok: true, audit: null };

  if (!isPrincipal(principal) || principal.channel === 'ai') {
    // A forged identity claim is reported as such even for lock operations: the
    // payload must not be able to pick which error it "deserves".
    if (claimsHuman) {
      return fail(
        ERROR_CODES.SOURCE_NOT_AUTHORIZED,
        'source.kind "human" is not accepted from the AI/automation entry; the caller identity is bound by the host entry, not by the command JSON',
      );
    }
    if (LOCK_OPERATIONS.includes(command.operationType)) {
      return fail(
        ERROR_CODES.LOCK_REQUIRES_HUMAN,
        `${command.operationType} requires the owner console (channel "owner" with a signed grant); AI/automation callers cannot take or release locks`,
      );
    }
    return fail(
      ERROR_CODES.LOCK_OVERRIDE_REQUIRES_HUMAN,
      'force=true requires the owner console; an AI/automation caller cannot mint an override',
    );
  }

  // channel === 'owner'
  const grant = command.ownerGrant;
  if (!isPlainObject(grant)) {
    return fail(
      ERROR_CODES.OWNER_GRANT_REQUIRED,
      'owner-channel command is missing ownerGrant; run it through `coframe-owner-console.mjs apply`, which signs each command with the owner key',
    );
  }
  if (grant.schemaVersion !== GRANT_SCHEMA_VERSION) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, `ownerGrant.schemaVersion must be ${GRANT_SCHEMA_VERSION}`);
  }
  if (grant.commandId !== command.commandId || grant.projectId !== command.projectId) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant is bound to a different commandId/projectId');
  }
  if (grant.digest !== commandDigest(command)) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant does not match this command content (tampered or reused grant)');
  }
  if (typeof grant.expiresAt !== 'number' || grant.expiresAt < now) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant has expired; re-sign the command with the owner console');
  }
  if (typeof grant.issuedAt !== 'number' || grant.issuedAt > now + 60_000) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant issuedAt is not a plausible local timestamp');
  }
  if (grant.keyId !== principal.keyId) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant was signed by a different owner key than the trusted host loaded');
  }
  const envelope = grantEnvelope(grant);
  const expected = grantSignature({ key: principal.key, envelope });
  const actual = typeof grant.signature === 'string' ? Buffer.from(grant.signature, 'base64url') : Buffer.alloc(0);
  const expectedBuf = Buffer.from(expected, 'base64url');
  if (actual.length !== expectedBuf.length || !timingSafeEqual(actual, expectedBuf)) {
    return fail(ERROR_CODES.OWNER_GRANT_INVALID, 'ownerGrant signature is not valid for the owner key');
  }
  if (command.source?.kind !== 'human') {
    return fail(ERROR_CODES.SOURCE_NOT_AUTHORIZED, 'an owner-channel command must declare source.kind "human"');
  }
  return {
    ok: true,
    audit: {
      type: 'owner-authorized',
      channel: 'owner',
      actor: principal.actor,
      tool: principal.tool,
      keyId: principal.keyId,
      commandId: command.commandId,
      operationType: command.operationType,
      force: command.force === true,
      overrideReason: command.overrideReason ?? null,
      grantIssuedAt: grant.issuedAt,
      grantExpiresAt: grant.expiresAt,
    },
  };
}

function grantEnvelope(grant) {
  return {
    schemaVersion: grant.schemaVersion,
    keyId: grant.keyId,
    commandId: grant.commandId,
    projectId: grant.projectId,
    digest: grant.digest,
    issuedAt: grant.issuedAt,
    expiresAt: grant.expiresAt,
    nonce: grant.nonce,
  };
}

/**
 * Attach a signed grant to a command. Only the owner console (which has the key)
 * calls this; tests use it to simulate that console.
 */
export function signOwnerCommand(command, principal, { now = Date.now(), ttlMs = DEFAULT_GRANT_TTL_MS, nonce } = {}) {
  if (!isPrincipal(principal) || principal.channel !== 'owner') {
    throw new Error('signOwnerCommand requires an owner principal');
  }
  if (!isPlainObject(command)) throw new Error('signOwnerCommand requires a command object');
  const issuedAt = now;
  const grant = {
    schemaVersion: GRANT_SCHEMA_VERSION,
    keyId: principal.keyId,
    commandId: command.commandId,
    projectId: command.projectId,
    digest: commandDigest(command),
    issuedAt,
    expiresAt: issuedAt + ttlMs,
    nonce: nonce ?? randomBytes(9).toString('base64url'),
  };
  grant.signature = grantSignature({ key: principal.key, envelope: grantEnvelope(grant) });
  return { ...command, ownerGrant: grant };
}

export function generateOwnerKey() {
  return randomBytes(KEY_BYTES);
}

function isInside(parent, child) {
  const inside = (from, to) => {
    const relative = path.relative(from, to);
    return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
  };
  if (inside(parent, child)) return true;
  // Windows paths are case-insensitive. `path.relative` usually handles this,
  // but compare a case-folded pair as well so a differently-cased alias cannot
  // slip past the check.
  if (process.platform === 'win32') return inside(parent.toLowerCase(), child.toLowerCase());
  return false;
}

/**
 * Resolve a path to the place the filesystem would really put it.
 *
 * `path.resolve()` is purely lexical: it does not follow a symlink or a Windows
 * junction in a parent directory. That is exactly the bypass this check must
 * close, so every existing component is resolved with `realpath`, and missing
 * trailing components are appended to the realpath of their nearest existing
 * ancestor. For a not-yet-created key file this answers "where would the write
 * really land?".
 */
function realTargetPath(target) {
  const absolute = path.resolve(target);
  let current = absolute;
  const missing = [];
  for (;;) {
    try {
      const real = fs.realpathSync.native(current);
      return missing.length === 0 ? real : path.join(real, ...missing.reverse());
    } catch (error) {
      if (error.code !== 'ENOENT' && error.code !== 'ENOTDIR') {
        throw new Error(`owner key path cannot be verified (${error.code ?? error.name}): ${target}`);
      }
      const parent = path.dirname(current);
      if (parent === current) return absolute;
      missing.push(path.basename(current));
      current = parent;
    }
  }
}

function assertOwnerKeyOutsideRepo(file, { repoRoot } = {}) {
  const target = path.resolve(file);
  if (!repoRoot) return target;
  let repoReal;
  try {
    repoReal = fs.realpathSync.native(path.resolve(repoRoot));
  } catch (error) {
    throw new Error(`owner key policy cannot be verified: repository root is unreadable (${error.code ?? error.name})`);
  }
  const targetReal = realTargetPath(target);
  if (isInside(repoReal, targetReal)) {
    throw new Error(`owner key must live outside the repository (refusing ${targetReal})`);
  }
  return target;
}

/**
 * Inspect the final owner-key component without following it.
 *
 * `existsSync()` is false for a dangling symlink, while `lstat()` still reports
 * the link itself. The final component must therefore always be classified with
 * `lstat`, never with an existence probe. On Windows a junction/mount point is a
 * directory, so the regular-file requirement below refuses it as well.
 */
function lstatOwnerKeyTarget(target) {
  try {
    return fs.lstatSync(target);
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return null;
    throw new Error(`owner key path cannot be verified (${error.code ?? error.name}): ${target}`);
  }
}

/**
 * Refuse any final component that is not a real regular file.
 *
 * A symbolic link is refused whether or not its target exists: a dangling link
 * would otherwise let the subsequent write land at the link target. Returns
 * `true` for an existing regular file and `false` when the component is absent
 * (the caller may then create it).
 */
function assertOwnerKeyFinalComponent(target) {
  const stat = lstatOwnerKeyTarget(target);
  if (stat === null) return false;
  if (stat.isSymbolicLink()) {
    throw new Error(`owner key must be a regular file, not a link (including a dangling link): ${target}`);
  }
  if (!stat.isFile()) {
    throw new Error(`owner key must be a regular file, not a link or directory: ${target}`);
  }
  return true;
}

/**
 * Load the owner key from a file that must live outside the repository.
 *
 * Storing the key inside the repo would put it in front of every agent and in
 * reach of `git add`; both defeat the point. The repository root and the target
 * are both canonicalized (realpath, including Windows junction targets) before
 * the containment check, and the final file must be a real regular file rather
 * than a link. Loading applies exactly the same final-component rule as
 * `writeOwnerKey`, so a dangling link is refused instead of being reported as
 * "missing".
 */
export function loadOwnerKey(file, { repoRoot, mustExist = true } = {}) {
  const target = assertOwnerKeyOutsideRepo(file, { repoRoot });
  if (assertOwnerKeyFinalComponent(target) === false) {
    if (mustExist) throw new Error(`owner key file does not exist: ${target}; run \`coframe-owner-console.mjs init-key\``);
    return null;
  }
  // Re-check the canonical path after the lstat: the target itself may be a
  // link whose destination is inside the repository.
  assertOwnerKeyOutsideRepo(target, { repoRoot });
  const parsed = JSON.parse(fs.readFileSync(target, 'utf8'));
  if (parsed?.schemaVersion !== OWNER_KEY_SCHEMA) throw new Error(`owner key file has an unexpected schema: ${target}`);
  const key = Buffer.from(String(parsed.key ?? ''), 'base64url');
  if (key.length < KEY_BYTES) throw new Error(`owner key in ${target} is too short`);
  return { key, keyId: parsed.keyId, createdAt: parsed.createdAt };
}

export function writeOwnerKey(file, key, { repoRoot, now = Date.now() } = {}) {
  const target = assertOwnerKeyOutsideRepo(file, { repoRoot });
  // Classify the final component before creating anything. `existsSync()` must
  // not be used here: it answers false for a dangling symlink, which used to
  // let the write below follow the link into the repository.
  assertOwnerKeyFinalComponent(target);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  // The parent may have been created or replaced after the first check; resolve
  // again before creating anything, and refuse a link at the final component.
  assertOwnerKeyOutsideRepo(target, { repoRoot });
  const existsAfterMkdir = assertOwnerKeyFinalComponent(target);
  const document = {
    schemaVersion: OWNER_KEY_SCHEMA,
    keyId: `owner-${randomBytes(4).toString('hex')}`,
    key: normalizeKey(key).toString('base64url'),
    createdAt: new Date(now).toISOString(),
  };
  // `wx` (exclusive create) when the file did not exist at the last check: if
  // anything appears at the path between the check and the write, the write
  // fails instead of following it. Replacing an existing regular key stays
  // allowed (the console gates that behind an explicit --force).
  fs.writeFileSync(target, `${JSON.stringify(document, null, 2)}\n`, {
    mode: 0o600,
    flag: existsAfterMkdir ? 'w' : 'wx',
  });
  try {
    fs.chmodSync(target, 0o600);
  } catch {
    // Windows ACLs are managed by the user profile; mode is best effort.
  }
  return { key: Buffer.from(document.key, 'base64url'), keyId: document.keyId, createdAt: document.createdAt, path: target };
}

/**
 * Append the owner audit line. Deliberately separate from oplog.jsonl: the op
 * log can be rotated/rebuilt from committed state, while who authorized a human
 * override must survive independently. Called only after a grant is verified.
 */
export function ownerAuditPath(workspaceRoot, projectId) {
  return path.join(path.resolve(workspaceRoot), 'projects', projectId, 'coframe', 'owner-authorizations.jsonl');
}

export function ownerAuditRecord(audit, { projectId, at = new Date().toISOString() }) {
  return {
    schemaVersion: 'coframe.owner-authorization/v1',
    ...audit,
    projectId,
    at,
    note: 'Append-only. A line here means the owner key signed this exact command content.',
  };
}
