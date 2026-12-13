/**
 * Single-clip analysis orchestration.
 *
 * Local analysis is always completed and persisted first. External semantics
 * are an explicit, consented second step; a failed provider call leaves the
 * local document intact and records the failed semantic attempt.
 */
import path from 'node:path';
import { validateUnderstanding, validateProviderOutput } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError, isAbortError } from './errors.mjs';
import { analyzeClip, recordAnalysisFailure, resolveMediaSource } from './media-analyzer.mjs';
import {
  assertExternalConsent,
  createExternalProvider,
  describeProvider,
  loadProviderConfig,
  mergeSemanticResult,
} from './provider.mjs';
import { analysisPaths, loadLatestUnderstanding, saveUnderstanding, writeJob } from './store.mjs';

function keyframesForProvider(document, workspaceRoot, projectId, assetId) {
  const paths = analysisPaths(workspaceRoot, projectId, assetId, document.sourceHash);
  return document.sceneSegments.map((segment) => {
    const file = path.resolve(paths.directory, segment.keyframe.relativePath);
    return {
      id: segment.keyframe.id,
      shotId: segment.shotId,
      file,
      bytes: segment.keyframe.bytes,
    };
  });
}

function semanticFailure(document, error, { config, consent, keyframes, requestId = null, attempted = false }) {
  const now = new Date().toISOString();
  const exporter = config && attempted
    ? {
      enabled: config.externalEnabled === true,
      authorized: consent?.authorized === true,
      dataTypes: ['keyframes', 'prompt'],
      keyframeIds: (keyframes ?? []).slice(0, config.maxKeyframes).map((frame) => frame.id),
      purpose: 'single_clip_semantic_understanding',
      bytes: (keyframes ?? []).slice(0, config.maxKeyframes).reduce((total, frame) => total + (frame.bytes ?? 0), 0),
      occurredAt: now,
    }
    : document.externalTransfer;
  const failure = {
    code: error?.code ?? ERROR_CODES.PROVIDER_UNAVAILABLE,
    message: String(error?.message ?? error).slice(0, 500),
    requestId,
    at: now,
  };
  return {
    ...document,
    status: 'partial',
    semanticStatus: isAbortError(error) ? 'cancelled' : 'failed',
    provider: {
      ...document.provider,
      id: config?.provider ?? null,
      modelId: config?.modelId ?? null,
      external: config?.externalEnabled === true,
      requestId,
      error: failure,
    },
    externalTransfer: exporter,
    updatedAt: now,
  };
}

/**
 * Run local analysis, then (optionally) an approved external semantic pass.
 *
 * `requestExternal` is intentionally separate from configuration. Both the
 * environment gate and per-run consent must be present.
 */
export async function analyzeSingleClip({
  workspaceRoot,
  projectId,
  assetId,
  repoRoot,
  requestExternal = false,
  consent = null,
  force = false,
  signal,
  onProgress,
  env = process.env,
  providerFactory = createExternalProvider,
  tools,
}) {
  let localResult;
  try {
    localResult = await analyzeClip({
      workspaceRoot,
      projectId,
      assetId,
      repoRoot,
      force,
      signal,
      onProgress,
      tools,
    });
  } catch (error) {
    recordAnalysisFailure(workspaceRoot, projectId, assetId, error);
    throw error;
  }
  if (!requestExternal) {
    return {
      ...localResult,
      semantic: {
        status: localResult.document.semanticStatus,
        reason: localResult.document.semanticStatus === 'not_run' ? 'external_not_requested' : 'existing_analysis',
      },
    };
  }

  let config;
  let acceptedConsent;
  let keyframes;
  let provider;
  let requestId = null;
  let attempted = false;
  try {
    config = loadProviderConfig({ repoRoot, env });
    acceptedConsent = assertExternalConsent(config, consent);
    provider = providerFactory(config, { env });
    keyframes = keyframesForProvider(localResult.document, workspaceRoot, projectId, assetId);
    writeJob(workspaceRoot, projectId, assetId, {
      status: 'running',
      stage: 'semantic',
      percent: 84,
      sourceHash: localResult.document.sourceHash,
      message: 'requesting approved semantic model',
    });
    attempted = true;
    const providerResult = await provider.analyze({
      local: localResult.document,
      keyframes,
      signal,
    });
    requestId = providerResult.requestId;
    const validated = validateProviderOutput(providerResult.raw, localResult.document);
    const merged = mergeSemanticResult(localResult.document, validated, {
      providerId: config.provider,
      modelId: config.modelId,
      requestId: providerResult.requestId,
      latencyMs: providerResult.latencyMs,
      usage: providerResult.usage,
      outbound: providerResult.outbound,
    });
    const saved = saveUnderstanding(workspaceRoot, validateUnderstanding(merged));
    writeJob(workspaceRoot, projectId, assetId, {
      status: 'succeeded',
      stage: 'complete',
      percent: 100,
      sourceHash: saved.document.sourceHash,
      message: 'semantic analysis complete',
    });
    return {
      ...localResult,
      document: saved.document,
      semantic: {
        status: saved.document.semanticStatus,
        provider: describeProvider(config),
        requestId: providerResult.requestId,
        stats: providerResult.stats,
      },
    };
  } catch (error) {
    const failed = validateUnderstanding(semanticFailure(localResult.document, error, {
      config,
      consent: acceptedConsent,
      keyframes,
      requestId: error?.requestId ?? requestId,
      attempted,
    }));
    saveUnderstanding(workspaceRoot, failed);
    writeJob(workspaceRoot, projectId, assetId, {
      status: isAbortError(error) ? 'cancelled' : 'failed',
      stage: 'semantic',
      percent: 84,
      sourceHash: failed.sourceHash,
      errorCode: error?.code ?? ERROR_CODES.PROVIDER_UNAVAILABLE,
      errorMessage: error?.message ?? String(error),
    });
    error.localAnalysisSaved = true;
    throw error;
  }
}

export function readClipUnderstanding(workspaceRoot, projectId, assetId, options = {}) {
  return loadLatestUnderstanding(workspaceRoot, projectId, assetId, options);
}

export function requireLocalSource(workspaceRoot, projectId, assetId) {
  return resolveMediaSource(workspaceRoot, projectId, assetId);
}

export { ERROR_CODES, UnderstandingError };
