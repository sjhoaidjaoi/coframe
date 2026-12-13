#!/usr/bin/env node
/**
 * CoFrame OWNER console — the trusted human entry (R00.2.5-T02-R1).
 *
 * This is a separate program from `coframe-edit.mjs` on purpose:
 *
 *   coframe-edit.mjs            -> AI/automation channel (no human authority)
 *   coframe-owner-console.mjs   -> owner channel (holds the owner key, signs
 *                                  every command with an HMAC grant, appends an
 *                                  audit line)
 *
 * R00.2.5-T02-R2: this is also the only entry that may perform a recovery write
 * (`recover`), because only it can mint the owner-signed, single-use, plan-bound
 * recovery grant that the executor verifies.
 *
 * The AI pipeline must never be given this CLI, the owner key, or a way to
 * invoke it on the owner's behalf. The trust assumption is documented in
 * `workbench/src/principal.mjs` and `docs/coframe-v2/edit-command-protocol.md`.
 *
 * Usage:
 *   node workbench/bin/coframe-owner-console.mjs init-key --key <path-outside-repo>
 *   node workbench/bin/coframe-owner-console.mjs apply --workspace <dir> \
 *        --command <cmd.json> --operator <name> --reason <text> --key <path> [--build]
 *   node workbench/bin/coframe-owner-console.mjs apply --workspace <dir> \
 *        --commands <list.json> --operator <name> --reason <text> --key <path>
 *
 * Exit codes: 0 applied / replay, 2 rejected command, 1 usage or environment failure.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { EditCommandExecutor, readCommandFile } from '../src/executor.mjs';
import { buildResult, validateCommand } from '../src/command-schema.mjs';
import {
  buildRecoveryPlan,
  createRecoveryGrant,
  recoveryPlanDigest,
} from '../src/recovery-authorization.mjs';
import {
  createOwnerPrincipal,
  generateOwnerKey,
  loadOwnerKey,
  signOwnerCommand,
  writeOwnerKey,
} from '../src/principal.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const DEFAULT_FREECUT_ROOT = path.join(REPO_ROOT, '.tools', 'freecut-upstream');

class UsageError extends Error {}

function parseArgs(argv) {
  const args = { _: [] };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[index + 1];
      if (next && !next.startsWith('--')) {
        args[key] = next;
        index += 1;
      } else {
        args[key] = true;
      }
    } else {
      args._.push(token);
    }
  }
  return args;
}

function requireArg(args, name) {
  const value = args[name];
  if (!value || value === true) throw new UsageError(`missing --${name}`);
  return value;
}

function initKey(args) {
  const keyPath = requireArg(args, 'key');
  if (fs.existsSync(path.resolve(keyPath)) && !args.force) {
    throw new UsageError(`owner key already exists at ${path.resolve(keyPath)}; pass --force only to replace a lost key (existing locks stay verifiable, old grants stop working)`);
  }
  const written = writeOwnerKey(keyPath, generateOwnerKey(), { repoRoot: REPO_ROOT });
  console.log(
    JSON.stringify(
      {
        status: 'created',
        keyPath: written.path,
        keyId: written.keyId,
        note: 'Keep this file outside the repository and do not give an AI agent read access to it.',
      },
      null,
      2,
    ),
  );
  return 0;
}

async function applyCommands(args) {
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const operator = requireArg(args, 'operator');
  const reason = requireArg(args, 'reason');
  const keyPath = requireArg(args, 'key');
  const files = [];
  if (args.command) files.push(path.resolve(args.command));
  if (args.commands) {
    const list = JSON.parse(fs.readFileSync(path.resolve(args.commands), 'utf8'));
    if (!Array.isArray(list)) throw new UsageError('--commands file must contain a JSON array');
    for (const entry of list) files.push(typeof entry === 'string' ? path.resolve(entry) : entry);
  }
  if (files.length === 0) throw new UsageError('missing --command or --commands');

  const { key, keyId } = loadOwnerKey(keyPath, { repoRoot: REPO_ROOT });
  const principal = createOwnerPrincipal({ actor: operator, key, keyId });

  console.error(`[owner] operator=${operator} keyId=${keyId} reason=${JSON.stringify(reason)}`);
  const executor = await EditCommandExecutor.create({
    workspaceRoot: workspace,
    freecutRoot: path.resolve(args['freecut-root'] ?? DEFAULT_FREECUT_ROOT),
    build: Boolean(args.build),
    principal,
  });
  const results = [];
  try {
    for (const entry of files) {
      const raw = typeof entry === 'string' ? readCommandFile(entry) : entry;
      // Sign exactly the normalized command the executor will run, so the grant
      // covers the executed semantics (defaults included) and not a looser
      // pre-normalization shape.
      const validated = validateCommand(raw);
      if (!validated.ok) {
        const refused = buildResult(raw, { status: 'rejected', code: validated.code, message: validated.message });
        results.push(refused);
        console.error(`[rejected] command schema: ${validated.code} ${validated.message}`);
        break;
      }
      const command = signOwnerCommand(validated.command, principal);
      const result = await executor.execute(command);
      results.push(result);
      const actual = result.replay ? result.result : result;
      console.error(`[${actual.status}] ${actual.operationType} ${actual.commandId} -> ${actual.code}`);
      if (actual.status === 'rejected') break;
    }
  } finally {
    await executor.close();
  }
  console.log(JSON.stringify(results.length === 1 ? results[0] : results, null, 2));
  const anyRejected = results.some((result) => (result.replay ? result.result : result).status === 'rejected');
  return anyRejected ? 2 : 0;
}

/**
 * R00.2.5-T02-R2: the only entry that may perform a recovery write.
 *
 * The grant is minted here, from the recovery plan computed at this moment, and
 * is bound to action + workspace + projectId + plan digest + nonce + expiry. The
 * executor re-computes the plan under the project lock and refuses if anything
 * changed between this plan read and the write. The owner key never leaves this
 * process: only the keyId, nonce and plan digest are printed.
 */
async function recoverProject(args) {
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  const operator = requireArg(args, 'operator');
  const reason = requireArg(args, 'reason');
  const keyPath = requireArg(args, 'key');
  const { key, keyId } = loadOwnerKey(keyPath, { repoRoot: REPO_ROOT });
  const principal = createOwnerPrincipal({ actor: operator, key, keyId });

  const plan = buildRecoveryPlan(workspace, projectId);
  const planDigest = recoveryPlanDigest(plan);
  if (typeof args['plan-digest'] === 'string' && args['plan-digest'] !== planDigest) {
    console.error(`[rejected] recover -> RECOVERY_GRANT_INVALID: plan digest mismatch (expected ${args['plan-digest']}, current ${planDigest})`);
    return 2;
  }
  const ttlSeconds = args['ttl-seconds'] === undefined ? 300 : Number(args['ttl-seconds']);
  if (!Number.isFinite(ttlSeconds) || ttlSeconds <= 0) throw new UsageError('--ttl-seconds must be a positive number');
  const grant = createRecoveryGrant({ principal, plan, operator, ttlMs: ttlSeconds * 1000 });
  console.error(
    `[owner] recover project=${projectId} operator=${operator} keyId=${keyId} plan=${planDigest} expiresAt=${grant.expiresAt} reason=${JSON.stringify(reason)}`,
  );

  const executor = new EditCommandExecutor({
    workspaceRoot: workspace,
    freecutRoot: path.resolve(args['freecut-root'] ?? DEFAULT_FREECUT_ROOT),
    lock: { waitMs: args['lock-wait'] ? Number(args['lock-wait']) : 0 },
    principal,
  });
  let report;
  try {
    report = await executor.recover(projectId, { authorization: grant, reason });
  } catch (error) {
    if (typeof error?.code === 'string' && (error.code.startsWith('RECOVERY_') || error.code === 'OWNER_GRANT_REQUIRED')) {
      console.error(`[rejected] recover -> ${error.code}: ${error.message}`);
      return 2;
    }
    throw error;
  }
  const auditIncomplete = report?.status === 'recovery-completed-audit-incomplete';
  if (auditIncomplete) {
    // Distinct exit code: the recovery writes DID happen, but the audit trail
    // did not. A caller must not confuse this with a clean success or a refusal.
    console.error(
      `[audit-incomplete] recover -> ${report.code}: recovery completed but the final audit record was not persisted; treat the result as unverified`,
    );
  }
  console.log(
    JSON.stringify(
      {
        ...report,
        schemaVersion: 'coframe.recovery-result/v1',
        planDigest,
        grant: {
          schemaVersion: grant.schemaVersion,
          action: grant.action,
          operator: grant.operator,
          keyId: grant.keyId,
          workspace: grant.workspace,
          projectId: grant.projectId,
          recoveryPlanDigest: grant.recoveryPlanDigest,
          issuedAt: grant.issuedAt,
          expiresAt: grant.expiresAt,
          nonce: grant.nonce,
        },
        report,
      },
      null,
      2,
    ),
  );
  return auditIncomplete ? 3 : 0;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const command = args._[0];
  if (!command || command === 'help' || args.help) {
    console.log(
      [
        'CoFrame owner console (trusted human entry).',
        '  init-key --key <path outside the repository>',
        '  apply --workspace <dir> --command <cmd.json> --operator <name> --reason <text> --key <path> [--build]',
        '  apply --workspace <dir> --commands <list.json> --operator <name> --reason <text> --key <path>',
        '  recover --workspace <dir> --project <id> --operator <name> --reason <text> --key <path> [--plan-digest <sha256:...>] [--ttl-seconds 300]',
        '',
        'recover is owner-only and requires the owner key; coframe-edit.mjs refuses it.',
        'Never expose this entry, or the owner key, to the AI pipeline.',
      ].join('\n'),
    );
    return 0;
  }
  if (command === 'init-key') return initKey(args);
  if (command === 'apply') return applyCommands(args);
  if (command === 'recover') return recoverProject(args);
  throw new UsageError(`unknown command "${command}"`);
}

main()
  .then((code) => {
    process.exitCode = code;
  })
  .catch((error) => {
    if (error instanceof UsageError) {
      console.error(`usage error: ${error.message}`);
      console.error('run `node workbench/bin/coframe-owner-console.mjs help` for usage');
      process.exitCode = 1;
      return;
    }
    console.error(error?.stack ?? String(error));
    process.exitCode = 1;
  });
