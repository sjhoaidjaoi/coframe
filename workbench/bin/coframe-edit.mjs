#!/usr/bin/env node
/**
 * CoFrame developer entry for the R00.2 edit command layer.
 *
 * Usage:
 *   node workbench/bin/coframe-edit.mjs state    --workspace <dir> --project <id>
 *   node workbench/bin/coframe-edit.mjs timeline --workspace <dir> --project <id>
 *   node workbench/bin/coframe-edit.mjs oplog    --workspace <dir> --project <id> [--limit 20]
 *   node workbench/bin/coframe-edit.mjs apply    --workspace <dir> --command <cmd.json> [--build]
 *   node workbench/bin/coframe-edit.mjs run      --workspace <dir> --commands <list.json> [--build]
 *
 * Exit codes: 0 applied / replay / read-only success, 2 rejected command,
 * 1 usage or environment failure.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { appendFileDurable, assertContained } from '../src/durable-fs.mjs';
import { EditCommandExecutor, FaultInjectionError, readCommandFile } from '../src/executor.mjs';
import { createAiPrincipal } from '../src/principal.mjs';
import { editStateDir, readOpLog } from '../src/state-store.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';
import { loadProjectDocument } from '../src/workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const DEFAULT_FREECUT_ROOT = path.join(REPO_ROOT, '.tools', 'freecut-upstream');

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
  if (!value || value === true) {
    throw new UsageError(`missing --${name}`);
  }
  return value;
}

class UsageError extends Error {}

function print(value, asJson) {
  if (asJson) {
    console.log(JSON.stringify(value, null, 2));
    return;
  }
  console.log(JSON.stringify(value, null, 2));
}

function resultView(result) {
  if (result?.schemaVersion === 'coframe.edit-result-replay/v1') {
    return {
      status: result.replay.marker,
      result: result.result,
      replay: result.replay,
    };
  }
  return {
    status: result?.status ?? 'unknown',
    result,
    replay: null,
  };
}

async function readOnly(command, args) {
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  const { project } = loadProjectDocument(workspace, projectId);
  if (command === 'timeline') {
    const timeline = toTimelineV1(project);
    print(timeline, true);
    return 0;
  }
  if (command === 'oplog') {
    const limit = args.limit ? Number(args.limit) : 20;
    const entries = readOpLog(workspace, projectId).slice(-limit);
    print(entries, true);
    return 0;
  }
  const executor = new EditCommandExecutor({
    workspaceRoot: workspace,
    freecutRoot: path.resolve(args['freecut-root'] ?? DEFAULT_FREECUT_ROOT),
  });
  print(executor.readState(projectId), true);
  return 0;
}

async function applyCommands(args) {
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const freecutRoot = path.resolve(args['freecut-root'] ?? DEFAULT_FREECUT_ROOT);
  const files = [];
  if (args.command) files.push(path.resolve(args.command));
  if (args.commands) {
    const list = JSON.parse(fs.readFileSync(path.resolve(args.commands), 'utf8'));
    if (!Array.isArray(list)) throw new UsageError('--commands file must contain a JSON array of command file paths or command objects');
    for (const entry of list) {
      files.push(typeof entry === 'string' ? path.resolve(entry) : entry);
    }
  }
  if (files.length === 0) throw new UsageError('missing --command or --commands');

  // Fault injection for crash-recovery tests. `--fault-mode exit` terminates the
  // process at the fault point (a real process death); the default throws.
  const faultAt = args['fault-at'] ?? process.env.COFRAME_FAULT_AT ?? null;
  const faultMode = args['fault-mode'] ?? process.env.COFRAME_FAULT_MODE ?? 'throw';
  const faultHook = faultAt
    ? (point) => {
        if (point !== faultAt) return;
        if (faultMode === 'exit') {
          process.stderr.write(`FAULT_INJECTED:${point}\n`);
          process.exit(137);
        }
        throw new FaultInjectionError(point);
      }
    : null;

  const executor = await EditCommandExecutor.create({
    workspaceRoot: workspace,
    freecutRoot,
    build: Boolean(args.build),
    faultHook,
    lock: { waitMs: args['lock-wait'] ? Number(args['lock-wait']) : 0 },
    // R00.2.5-T02-R1: this CLI is the AI/automation entry. The principal is bound
    // here, not read from --command JSON, so a payload claiming source.kind=human
    // is refused before it can reach the lock layer.
    principal: createAiPrincipal({ actor: 'coframe-edit-cli', tool: 'coframe-edit.mjs apply' }),
  });
  const results = [];
  try {
    for (const entry of files) {
      const command = typeof entry === 'string' ? readCommandFile(entry) : entry;
      const result = await executor.execute(command);
      results.push(result);
      const view = resultView(result);
      const actual = view.result;
      const line = `[${view.status}] ${actual.operationType ?? '?'} ${actual.commandId ?? '?'} -> ${actual.code}` +
        (actual.revisionAfter !== null && actual.revisionAfter !== undefined ? ` (rev ${actual.revisionBefore}->${actual.revisionAfter})` : '');
      console.error(line);
      if (actual.status === 'rejected') break;
    }
  } finally {
    await executor.close();
  }
  print(results.length === 1 ? results[0] : results, true);
  return results.some((result) => resultView(result).result?.status === 'rejected') ? 2 : 0;
}

const OWNER_CONFIRMATION_PHRASE = 'RESTORE-VERIFIED-HISTORY';

async function recoverProject(args) {
  const workspace = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  // RISK-19: recovery is a WRITE, so it is a separate explicit step. There is no
  // "clear recoveryUnverified" switch: the owner must name a recovery source and
  // repeat the exact confirmation phrase, and the authorization itself becomes an
  // append-only audit record next to the sidecar.
  if (args['owner-confirm'] !== OWNER_CONFIRMATION_PHRASE) {
    throw new UsageError(
      `recover writes state and requires --owner-confirm ${OWNER_CONFIRMATION_PHRASE} plus --operator <name> and --reason <text>; run coframe-recover.mjs diagnose first`,
    );
  }
  const operator = typeof args.operator === 'string' ? args.operator.trim() : '';
  const reason = typeof args.reason === 'string' ? args.reason.trim() : '';
  if (!operator || !reason) throw new UsageError('recover requires non-empty --operator and --reason');
  const stateDir = editStateDir(workspace, projectId);
  if (!fs.existsSync(stateDir)) throw new UsageError('project state directory does not exist; run coframe-recover.mjs diagnose first');
  const authorizationFile = path.join(stateDir, 'recovery-authorizations.jsonl');
  assertContained(workspace, authorizationFile);
  const authorization = {
    schemaVersion: 'coframe.recovery-authorization/v1',
    action: 'recover',
    projectId,
    operator,
    reason,
    confirmationPhrase: OWNER_CONFIRMATION_PHRASE,
    at: new Date().toISOString(),
  };
  appendFileDurable(workspace, authorizationFile, `${JSON.stringify(authorization)}\n`);
  const executor = new EditCommandExecutor({
    workspaceRoot: workspace,
    freecutRoot: path.resolve(args['freecut-root'] ?? DEFAULT_FREECUT_ROOT),
    lock: { waitMs: args['lock-wait'] ? Number(args['lock-wait']) : 0 },
  });
  const report = await executor.recover(projectId);
  print(report, true);
  return 0;
}

async function main() {
  const argv = process.argv.slice(2);
  const args = parseArgs(argv);
  const command = args._[0];
  if (!command || command === 'help' || args.help) {
    console.log(fs.readFileSync(new URL('./README.txt', import.meta.url), 'utf8'));
    return 0;
  }
  if (command === 'state' || command === 'timeline' || command === 'oplog') {
    return readOnly(command, args);
  }
  if (command === 'recover' || command === 'migrate') return recoverProject(args);
  if (command === 'apply' || command === 'run') return applyCommands(args);
  throw new UsageError(`unknown command "${command}"`);
}

main()
  .then((code) => {
    process.exitCode = code;
  })
  .catch((error) => {
    if (error instanceof UsageError) {
      console.error(`usage error: ${error.message}`);
      console.error('run `node workbench/bin/coframe-edit.mjs help` for usage');
      process.exitCode = 1;
      return;
    }
    console.error(error?.stack ?? String(error));
    process.exitCode = 1;
  });
