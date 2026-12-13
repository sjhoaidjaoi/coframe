/**
 * CoFrame single-video understanding CLI.
 *
 * Commands never print or persist the model API key. External analysis is
 * opt-in twice: the CoFrame environment gate and an explicit consent purpose.
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { analyzeSingleClip, readClipUnderstanding, requireLocalSource } from './service.mjs';
import { loadProviderConfig, describeProvider } from './provider.mjs';
import { loadLatestUnderstanding, readJob, verifyUnderstandingFreshness } from './store.mjs';
import { ERROR_CODES, isAbortError } from './errors.mjs';
import { createUnderstandingServer } from './server.mjs';
import { listMediaIds, loadProjectDocument } from '../workspace.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..', '..');

export class UsageError extends Error {
  constructor(message) {
    super(message);
    this.name = 'UsageError';
    this.code = 'USAGE';
  }
}

function parseArgs(argv) {
  const result = { _: [] };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--')) {
      result._.push(token);
      continue;
    }
    const raw = token.slice(2);
    const equals = raw.indexOf('=');
    if (equals >= 0) {
      result[raw.slice(0, equals)] = raw.slice(equals + 1);
      continue;
    }
    if (['external', 'force', 'json', 'verify', 'help'].includes(raw)) {
      result[raw] = true;
      continue;
    }
    const next = argv[index + 1];
    if (next === undefined || next.startsWith('--')) throw new UsageError(`option --${raw} requires a value`);
    result[raw] = next;
    index += 1;
  }
  return result;
}

function requireArg(args, name) {
  const value = args[name];
  if (typeof value !== 'string' || value.trim() === '') throw new UsageError(`missing --${name}`);
  return value;
}

function print(value) {
  process.stdout.write(`${value}\n`);
}

function printJson(value) {
  print(JSON.stringify(value, null, 2));
}

function usage() {
  return `同幕 CoFrame · MVP-02.1 单视频理解

Usage:
  coframe-understanding analyze --workspace <dir> --project <id> --asset <id> [--force] [--json]
  coframe-understanding analyze ... --external --consent-purpose <text> [--consent-data keyframes,prompt]
  coframe-understanding show --workspace <dir> --project <id> --asset <id> [--verify] [--json]
  coframe-understanding list --workspace <dir> --project <id> [--json]
  coframe-understanding provider-status --workspace <dir> [--json]
  coframe-understanding serve --workspace <dir> [--project <id>] [--port 4317] [--freecut-url <url>]

External calls require:
  COFRAME_EXTERNAL_MODEL_ENABLED=true
  COFRAME_MODEL_PROVIDER=openai-compatible
  COFRAME_MODEL_ID=<approved model>
  COFRAME_MODEL_BASE_URL=https://<approved endpoint>
  COFRAME_MODEL_API_KEY=<CoFrame-only secret>
  --external --consent-purpose "<owner-approved purpose>"

The original MP4 is never sent. Only selected JPEG keyframes and text are sent.
`;
}

function summarize(document) {
  return {
    projectId: document.projectId,
    assetId: document.assetId,
    sourceHash: document.sourceHash,
    status: document.status,
    semanticStatus: document.semanticStatus,
    media: document.media,
    shots: document.sceneSegments.length,
    confidence: document.confidence,
    provider: document.provider,
    externalTransfer: document.externalTransfer,
    createdAt: document.createdAt,
    updatedAt: document.updatedAt,
  };
}

function printAnalysis(document, { cached } = {}) {
  const media = document.media;
  print(`asset      ${document.assetId} (${media.fileName})`);
  print(`sourceHash ${document.sourceHash}`);
  print(`status     ${document.status} / semantic=${document.semanticStatus}${cached ? ' / cached' : ''}`);
  print(`media      ${media.width}x${media.height} ${media.frameRate}fps ${(media.durationMs / 1000).toFixed(3)}s audio=${media.hasAudio}`);
  print(`shots      ${document.sceneSegments.length}`);
  print(`confidence ${document.confidence}`);
  print(`provider   ${document.provider.modelId ?? 'local-only'}`);
  if (document.externalTransfer.enabled) {
    print(`transfer   ${document.externalTransfer.keyframeIds.length} keyframes, ${document.externalTransfer.bytes} bytes, purpose=${document.externalTransfer.purpose}`);
  } else {
    print('transfer   none (external model not used)');
  }
  for (const segment of document.sceneSegments.slice(0, 12)) {
    print(`  ${segment.shotId} ${(segment.startMs / 1000).toFixed(2)}-${(segment.endMs / 1000).toFixed(2)}s quality=${segment.quality?.score ?? '—'} ${segment.description ?? '(semantic not run)'}`);
  }
  if (document.sceneSegments.length > 12) print(`  ... ${document.sceneSegments.length - 12} more`);
}

async function commandAnalyze(args) {
  const workspaceRoot = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  const assetId = requireArg(args, 'asset');
  loadProjectDocument(workspaceRoot, projectId);
  requireLocalSource(workspaceRoot, projectId, assetId);
  const external = args.external === true;
  let consent = null;
  if (external) {
    const purpose = requireArg(args, 'consent-purpose');
    const dataTypes = String(args['consent-data'] ?? 'keyframes,prompt').split(',').map((item) => item.trim()).filter(Boolean);
    consent = {
      authorized: true,
      purpose,
      dataTypes,
      confirmedBy: 'owner',
    };
  }
  const controller = new AbortController();
  const onSigint = () => controller.abort(Object.assign(new Error('cancelled by SIGINT'), { name: 'AbortError', code: 'ABORT_ERR' }));
  process.once('SIGINT', onSigint);
  try {
    const result = await analyzeSingleClip({
      workspaceRoot,
      projectId,
      assetId,
      repoRoot: REPO_ROOT,
      requestExternal: external,
      consent,
      force: args.force === true,
      signal: controller.signal,
      onProgress: (event) => {
        if (args.json !== true && process.stderr.isTTY) {
          process.stderr.write(`\r${String(event.percent).padStart(3, ' ')}% ${event.stage.padEnd(10)} ${event.message ?? ''}`.slice(0, 150));
        }
      },
    });
    if (args.json === true) {
      printJson({ ...summarize(result.document), semantic: result.semantic, cached: result.cached });
    } else {
      if (process.stderr.isTTY) process.stderr.write('\n');
      printAnalysis(result.document, { cached: result.cached });
    }
    return 0;
  } finally {
    process.removeListener('SIGINT', onSigint);
  }
}

async function commandShow(args) {
  const workspaceRoot = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  const assetId = requireArg(args, 'asset');
  let result = loadLatestUnderstanding(workspaceRoot, projectId, assetId);
  if (!result) {
    throw new Error(`asset "${assetId}" has no analysis`);
  }
  if (args.verify === true) {
    try {
      const source = requireLocalSource(workspaceRoot, projectId, assetId);
      result = verifyUnderstandingFreshness(workspaceRoot, projectId, assetId, source.file);
    } catch (error) {
      result = { ...result, stale: null, staleReason: 'freshness_check_unavailable' };
    }
  }
  const job = readJob(workspaceRoot, projectId, assetId);
  if (args.json === true) {
    printJson({ analysis: result.document, stale: result.stale ?? null, staleReason: result.staleReason ?? null, job });
  } else {
    printAnalysis(result.document);
    if (result.stale) print(`STALE      source hash changed (${result.actualHash})`);
    if (job) print(`lastJob    ${job.status} ${job.stage ?? ''} ${job.errorCode ?? ''}`);
  }
  return 0;
}

async function commandList(args) {
  const workspaceRoot = path.resolve(requireArg(args, 'workspace'));
  const projectId = requireArg(args, 'project');
  loadProjectDocument(workspaceRoot, projectId);
  const rows = listMediaIds(workspaceRoot).map((assetId) => {
    try {
      const loaded = loadLatestUnderstanding(workspaceRoot, projectId, assetId);
      return {
        assetId,
        analyzed: Boolean(loaded),
        sourceHash: loaded?.document.sourceHash ?? null,
        status: loaded?.document.status ?? null,
        semanticStatus: loaded?.document.semanticStatus ?? null,
        shots: loaded?.document.sceneSegments.length ?? null,
        job: readJob(workspaceRoot, projectId, assetId),
      };
    } catch (error) {
      return { assetId, analyzed: false, error: error.message };
    }
  });
  if (args.json === true) printJson({ projectId, assets: rows });
  else {
    print(`project ${projectId}`);
    for (const row of rows) {
      print(`  ${row.assetId.padEnd(28)} ${row.analyzed ? `${row.status}/${row.semanticStatus} shots=${row.shots}` : 'not analyzed'}`);
    }
  }
  return 0;
}

async function commandProviderStatus(args) {
  const workspaceRoot = path.resolve(requireArg(args, 'workspace'));
  void workspaceRoot;
  const config = loadProviderConfig({ repoRoot: REPO_ROOT });
  const description = describeProvider(config);
  if (args.json === true) {
    printJson(description);
  } else {
    print(`provider   ${description.provider}`);
    print(`enabled    ${description.enabled}`);
    print(`model      ${description.modelId ?? 'not configured'}`);
    print(`credential ${description.credentialSource} present=${description.hasApiKey}`);
    print(`limits     keyframes=${description.maxKeyframes} timeout=${description.timeoutMs}ms retries=${description.retries}`);
  }
  return 0;
}

async function commandServe(args) {
  const workspaceRoot = path.resolve(requireArg(args, 'workspace'));
  const port = Number(args.port ?? 4317);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new UsageError('--port must be 1..65535');
  const server = createUnderstandingServer({
    workspaceRoot,
    repoRoot: REPO_ROOT,
    defaultProjectId: typeof args.project === 'string' ? args.project : null,
    freecutUrl: typeof args['freecut-url'] === 'string' ? args['freecut-url'] : 'http://127.0.0.1:5173',
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', resolve);
  });
  print(`CoFrame understanding workbench: http://127.0.0.1:${port}`);
  print('Read-only analysis panel. FreeCut remains the editable timeline.');
  await new Promise((resolve) => {
    const shutdown = () => server.close(() => resolve());
    process.once('SIGINT', shutdown);
    process.once('SIGTERM', shutdown);
  });
  return 0;
}

export async function main(argv = process.argv.slice(2)) {
  const args = parseArgs(argv);
  if (args.help === true || args._.length === 0) {
    print(usage());
    return 0;
  }
  const command = args._[0];
  switch (command) {
    case 'analyze': return commandAnalyze(args);
    case 'show': return commandShow(args);
    case 'list': return commandList(args);
    case 'provider-status': return commandProviderStatus(args);
    case 'serve': return commandServe(args);
    default: throw new UsageError(`unknown command "${command}"`);
  }
}

export async function runCli(argv = process.argv.slice(2)) {
  try {
    const code = await main(argv);
    process.exitCode = code ?? 0;
  } catch (error) {
    if (error instanceof UsageError) {
      process.stderr.write(`${error.message}\n\n${usage()}`);
      process.exitCode = 2;
      return;
    }
    const code = error?.code ?? ERROR_CODES.PROVIDER_UNAVAILABLE;
    process.stderr.write(`[${code}] ${error?.message ?? error}\n`);
    if (error?.localAnalysisSaved) process.stderr.write('Local analysis was saved; semantic step did not complete.\n');
    if (isAbortError(error)) process.stderr.write('Analysis cancelled. No source or timeline file was modified.\n');
    process.exitCode = 1;
  }
}
