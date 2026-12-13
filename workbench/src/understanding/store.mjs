/**
 * Persistence for CoFrameClipUnderstanding/v1.
 *
 * Results live under `projects/{projectId}/coframe/understanding/{assetId}/`
 * and are keyed by source SHA-256. No timeline, EditCommand or edit-state file
 * is read or written here. The original media is opened read-only.
 */
import fs from 'node:fs';
import path from 'node:path';
import {
  assertContained,
  ensureSafeDirectory,
  readRegularFile,
  writeFileAtomic,
} from '../durable-fs.mjs';
import { assertComponent, workspacePaths } from '../workspace.mjs';
import { validateUnderstanding, SCHEMA_VERSION } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError } from './errors.mjs';
import { hashFile } from './ffmpeg.mjs';

const HASH = /^[a-f0-9]{64}$/;

export function understandingRoots(workspaceRoot, projectId, assetId) {
  assertComponent(projectId, 'projectId');
  assertComponent(assetId, 'assetId');
  const paths = workspacePaths(workspaceRoot);
  const base = assertContained(
    workspaceRoot,
    path.join(paths.projectDir(projectId), 'coframe', 'understanding', assetId),
    'understanding directory',
  );
  return {
    base,
    jobFile: path.join(base, 'job.json'),
    latestFile: path.join(base, 'latest.json'),
    analysisDir: (hash) => {
      if (!HASH.test(hash)) {
        throw new UnderstandingError(ERROR_CODES.INVALID_ARGUMENT, 'source hash must be 64 lowercase hex characters');
      }
      return path.join(base, hash);
    },
    analysisFile: (hash) => path.join(base, hash, 'analysis.json'),
  };
}

export function saveUnderstanding(workspaceRoot, document) {
  const validated = validateUnderstanding(document);
  const roots = understandingRoots(workspaceRoot, validated.projectId, validated.assetId);
  const directory = roots.analysisDir(validated.sourceHash);
  ensureSafeDirectory(workspaceRoot, directory);
  const file = roots.analysisFile(validated.sourceHash);
  const payload = JSON.stringify(validated, null, 2);
  writeFileAtomic(workspaceRoot, file, payload);
  writeFileAtomic(workspaceRoot, roots.latestFile, JSON.stringify({
    schemaVersion: SCHEMA_VERSION,
    projectId: validated.projectId,
    assetId: validated.assetId,
    sourceHash: validated.sourceHash,
    analysisVersion: validated.analysisVersion,
    status: validated.status,
    semanticStatus: validated.semanticStatus,
    relativePath: path.relative(roots.base, file).split(path.sep).join('/'),
    updatedAt: validated.updatedAt,
  }, null, 2));
  return { document: validated, path: file, directory };
}

export function loadLatestUnderstanding(workspaceRoot, projectId, assetId, { actualHash = null } = {}) {
  const roots = understandingRoots(workspaceRoot, projectId, assetId);
  if (!fs.existsSync(roots.latestFile)) return null;
  let latest;
  try {
    latest = JSON.parse(readRegularFile(roots.latestFile, {
      allowMissing: false,
      maxBytes: 1024 * 1024,
      label: 'understanding latest manifest',
    }).toString('utf8'));
  } catch (error) {
    throw new UnderstandingError(ERROR_CODES.STORE_READ_FAILED, `cannot read understanding manifest: ${error.message}`, {
      file: roots.latestFile,
    });
  }
  if (latest.schemaVersion !== SCHEMA_VERSION || !HASH.test(latest.sourceHash)) {
    throw new UnderstandingError(ERROR_CODES.STORE_READ_FAILED, 'understanding manifest is not a v1 manifest');
  }
  const file = path.resolve(roots.base, latest.relativePath ?? '');
  assertContained(roots.base, file, 'analysis file');
  const document = validateUnderstanding(JSON.parse(
    readRegularFile(file, {
      allowMissing: false,
      maxBytes: 16 * 1024 * 1024,
      label: 'understanding analysis',
    }).toString('utf8'),
  ));
  return {
    document,
    latest,
    file,
    stale: actualHash !== null && actualHash !== document.sourceHash,
    staleReason: actualHash !== null && actualHash !== document.sourceHash ? 'source_hash_changed' : null,
  };
}

export function verifyUnderstandingFreshness(workspaceRoot, projectId, assetId, sourceFile, { signal } = {}) {
  const loaded = loadLatestUnderstanding(workspaceRoot, projectId, assetId);
  if (!loaded) return null;
  const actualHash = hashFile(sourceFile, { signal });
  return {
    ...loaded,
    actualHash,
    stale: actualHash !== loaded.document.sourceHash,
    staleReason: actualHash !== loaded.document.sourceHash ? 'source_hash_changed' : null,
  };
}

export function analysisPaths(workspaceRoot, projectId, assetId, sourceHash) {
  const roots = understandingRoots(workspaceRoot, projectId, assetId);
  const directory = roots.analysisDir(sourceHash);
  return {
    directory,
    analysisFile: roots.analysisFile(sourceHash),
    keyframesDirectory: path.join(directory, 'keyframes'),
  };
}

export function writeJob(workspaceRoot, projectId, assetId, job) {
  const roots = understandingRoots(workspaceRoot, projectId, assetId);
  ensureSafeDirectory(workspaceRoot, roots.base);
  const normalized = {
    schemaVersion: 'CoFrameUnderstandingJob/v1',
    projectId,
    assetId,
    status: job.status,
    stage: job.stage ?? null,
    percent: Number.isFinite(job.percent) ? Math.max(0, Math.min(100, Math.round(job.percent))) : 0,
    message: typeof job.message === 'string' ? job.message.slice(0, 300) : null,
    sourceHash: job.sourceHash ?? null,
    errorCode: job.errorCode ?? null,
    errorMessage: job.errorMessage ? String(job.errorMessage).slice(0, 500) : null,
    updatedAt: new Date().toISOString(),
  };
  writeFileAtomic(workspaceRoot, roots.jobFile, JSON.stringify(normalized, null, 2));
  return normalized;
}

export function readJob(workspaceRoot, projectId, assetId) {
  const roots = understandingRoots(workspaceRoot, projectId, assetId);
  if (!fs.existsSync(roots.jobFile)) return null;
  try {
    return JSON.parse(fs.readFileSync(roots.jobFile, 'utf8'));
  } catch {
    return null;
  }
}

export function listUnderstandingAssetIds(workspaceRoot, projectId) {
  const roots = understandingRoots(workspaceRoot, projectId, 'placeholder');
  const directory = path.dirname(roots.base);
  if (!fs.existsSync(directory)) return [];
  return fs.readdirSync(directory, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .filter((name) => /^[A-Za-z0-9._:-]{1,128}$/.test(name))
    .sort();
}

export function resolveKeyframeFile(workspaceRoot, projectId, assetId, sourceHash, relativePath) {
  const paths = analysisPaths(workspaceRoot, projectId, assetId, sourceHash);
  if (typeof relativePath !== 'string' || relativePath.includes('..') || path.isAbsolute(relativePath)) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'keyframe path is not contained');
  }
  const file = assertContained(paths.directory, path.resolve(paths.directory, relativePath), 'keyframe file');
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'keyframe file does not exist');
  }
  return file;
}
