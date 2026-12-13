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
  assertRealPathContained,
  assertRegularFile,
  ensureSafeDirectory,
  pathsReferToSameLocation,
  readRegularFile,
  sha256Buffer,
  writeFileAtomic,
} from '../durable-fs.mjs';
import { assertComponent, workspacePaths } from '../workspace.mjs';
import { validateUnderstanding, SCHEMA_VERSION } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError } from './errors.mjs';
import { hashFile } from './ffmpeg.mjs';

const HASH = /^[a-f0-9]{64}$/;
const KEYFRAME_SHA256 = /^[a-f0-9]{64}$/;

function keyframeRejection(message, error) {
  if (error instanceof UnderstandingError) return error;
  return new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, message, {
    cause: error?.code ?? null,
  });
}

export function assertSafeKeyframeRelative(relativePath) {
  if (typeof relativePath !== 'string' || relativePath.length === 0 || relativePath.length > 300) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'keyframe path is not contained');
  }
  if (path.posix.isAbsolute(relativePath) || path.win32.isAbsolute(relativePath)) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'keyframe path is not contained');
  }
  const parts = relativePath.split(/[\\/]+/);
  if (parts.some((part) => part === '..' || part === '.' || part === '')) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'keyframe path is not contained');
  }
  return relativePath;
}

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

/**
 * The caller owns the trusted request identity. A document is never allowed to
 * choose the project, asset or hash directory it is written into.
 */
export function assertUnderstandingIdentity(document, expected, label = 'understanding') {
  if (!expected || typeof expected !== 'object') {
    throw new UnderstandingError(ERROR_CODES.INVALID_ARGUMENT, `${label} requires a trusted identity`);
  }
  if (document?.projectId !== expected.projectId) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, `${label} projectId does not match the request`, {
      expected: expected.projectId,
      actual: document?.projectId ?? null,
    });
  }
  if (document?.assetId !== expected.assetId) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, `${label} assetId does not match the request`, {
      expected: expected.assetId,
      actual: document?.assetId ?? null,
    });
  }
  if (document?.sourceHash !== expected.sourceHash) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, `${label} sourceHash does not match the request`, {
      expected: expected.sourceHash,
      actual: document?.sourceHash ?? null,
    });
  }
  return document;
}

export function saveUnderstanding(workspaceRoot, document, expected) {
  const validated = validateUnderstanding(document);
  assertUnderstandingIdentity(validated, expected, 'understanding document');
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
  if (latest.projectId !== projectId || latest.assetId !== assetId) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, 'understanding manifest belongs to another project or asset', {
      expectedProjectId: projectId,
      expectedAssetId: assetId,
      projectId: latest.projectId ?? null,
      assetId: latest.assetId ?? null,
    });
  }
  const expectedRelativePath = path.join(latest.sourceHash, 'analysis.json').split(path.sep).join('/');
  if (latest.relativePath !== expectedRelativePath) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, 'understanding manifest does not point at its own source hash file', {
      expected: expectedRelativePath,
      actual: latest.relativePath ?? null,
    });
  }
  const file = roots.analysisFile(latest.sourceHash);
  const resolved = path.resolve(roots.base, latest.relativePath ?? '');
  if (!pathsReferToSameLocation(resolved, file)) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, 'understanding manifest points outside its analysis slot', {
      expected: file,
      actual: resolved,
    });
  }
  assertContained(roots.base, file, 'analysis file');
  assertRealPathContained(workspaceRoot, file, 'understanding analysis file');
  const document = validateUnderstanding(JSON.parse(
    readRegularFile(file, {
      allowMissing: false,
      maxBytes: 16 * 1024 * 1024,
      label: 'understanding analysis',
    }).toString('utf8'),
  ));
  if (document.projectId !== projectId || document.assetId !== assetId) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, 'understanding document belongs to another project or asset', {
      expectedProjectId: projectId,
      expectedAssetId: assetId,
      projectId: document.projectId,
      assetId: document.assetId,
    });
  }
  if (document.sourceHash !== latest.sourceHash) {
    throw new UnderstandingError(ERROR_CODES.STORE_IDENTITY_MISMATCH, 'understanding document sourceHash does not match its manifest', {
      manifestSourceHash: latest.sourceHash,
      documentSourceHash: document.sourceHash,
    });
  }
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

/**
 * Resolve a keyframe through every safety layer: lexical containment, real-path
 * containment for every parent component, and a final non-symlink regular file.
 * Callers must still verify the expected size/hash before reading bytes.
 */
export function resolveKeyframeFile(workspaceRoot, projectId, assetId, sourceHash, relativePath) {
  const paths = analysisPaths(workspaceRoot, projectId, assetId, sourceHash);
  try {
    assertSafeKeyframeRelative(relativePath);
    const file = assertContained(paths.directory, path.resolve(paths.directory, relativePath), 'keyframe file');
    assertRealPathContained(workspaceRoot, file, 'keyframe file');
    assertRegularFile(file, { label: 'keyframe file' });
    return file;
  } catch (error) {
    throw keyframeRejection('keyframe path is not a safe contained regular file', error);
  }
}

/**
 * Re-verify and read one keyframe immediately before dispatch. The bytes must
 * match the document's byte count and SHA-256, not merely a metadata claim.
 */
export function readVerifiedKeyframe(frame, { maxBytes = 8 * 1024 * 1024 } = {}) {
  if (!frame || typeof frame.file !== 'string' || typeof frame.root !== 'string') {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_INTEGRITY, 'keyframe provenance is incomplete');
  }
  if (!Number.isInteger(frame.expectedBytes) || frame.expectedBytes <= 0 || !KEYFRAME_SHA256.test(frame.sha256 ?? '')) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_INTEGRITY, 'keyframe expected size or hash is invalid');
  }
  try {
    assertRealPathContained(frame.root, frame.file, 'keyframe file');
    const stat = assertRegularFile(frame.file, { label: 'keyframe file' });
    if (stat.size > maxBytes) {
      throw new UnderstandingError(ERROR_CODES.KEYFRAME_TOO_LARGE, 'keyframe exceeds the outbound image limit', {
        bytes: stat.size,
        maxBytes,
      });
    }
    if (stat.size !== frame.expectedBytes) {
      throw new UnderstandingError(ERROR_CODES.KEYFRAME_INTEGRITY, 'keyframe size does not match the analysis document');
    }
    const bytes = readRegularFile(frame.file, {
      allowMissing: false,
      maxBytes,
      label: 'keyframe file',
    });
    if (bytes.length !== frame.expectedBytes || bytes.length > maxBytes) {
      throw new UnderstandingError(ERROR_CODES.KEYFRAME_INTEGRITY, 'keyframe changed while it was being read');
    }
    if (sha256Buffer(bytes) !== frame.sha256) {
      throw new UnderstandingError(ERROR_CODES.KEYFRAME_INTEGRITY, 'keyframe SHA-256 does not match the analysis document');
    }
    return bytes;
  } catch (error) {
    if (error instanceof UnderstandingError) throw error;
    throw keyframeRejection('keyframe could not be verified immediately before reading', error);
  }
}

/**
 * Build the provider-facing frame descriptor only after the cached document and
 * the actual file agree on path, size and hash.
 */
export function resolveVerifiedKeyframe(workspaceRoot, document, segment, {
  maxBytes = 8 * 1024 * 1024,
  identity = null,
} = {}) {
  const keyframe = segment?.keyframe;
  if (!keyframe) {
    throw new UnderstandingError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'shot has no keyframe');
  }
  assertUnderstandingIdentity(document, identity, 'keyframe document');
  const file = resolveKeyframeFile(
    workspaceRoot,
    identity.projectId,
    identity.assetId,
    identity.sourceHash,
    keyframe.relativePath,
  );
  const frame = {
    id: keyframe.id,
    shotId: segment.shotId,
    file,
    root: path.resolve(workspaceRoot),
    expectedBytes: keyframe.bytes,
    bytes: null,
    sha256: keyframe.sha256,
    timeMs: keyframe.timeMs,
    startMs: segment.startMs,
    endMs: segment.endMs,
  };
  const bytes = readVerifiedKeyframe(frame, { maxBytes });
  return { ...frame, bytes, actualBytes: bytes.length };
}
