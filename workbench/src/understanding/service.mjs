/**
 * Single-clip analysis orchestration.
 *
 * Local analysis is always completed and persisted first. External semantics
 * are an explicit, consented second step; a failed provider call leaves the
 * local document intact and records the failed semantic attempt.
 */
import { validateUnderstanding, validateProviderOutput } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError, isAbortError } from './errors.mjs';
import { analyzeClip, recordAnalysisFailure, resolveMediaSource } from './media-analyzer.mjs';
import {
  assertExternalConsent,
  createExternalProvider,
  describeProvider,
  loadProviderConfig,
  mergeSemanticResult,
  selectKeyframes,
} from './provider.mjs';
import {
  assertUnderstandingIdentity,
  loadLatestUnderstanding,
  resolveVerifiedKeyframe,
  saveUnderstanding,
  writeJob,
} from './store.mjs';

function keyframesForProvider(document, workspaceRoot, config, identity) {
  const candidates = document.sceneSegments
    .filter((segment) => segment.keyframe)
    .map((segment) => ({ segment, shotId: segment.shotId, timeMs: segment.keyframe.timeMs }));
  return selectKeyframes(candidates, config.maxKeyframes).map(({ segment }) => (
    resolveVerifiedKeyframe(workspaceRoot, document, segment, {
      maxBytes: config.maxImageBytes,
      identity,
    })
  ));
}

function semanticFailure(document, error, {
  config,
  consent,
  keyframes,
  requestId = null,
  state = 'NOT_STARTED',
  dispatched = false,
}) {
  const now = new Date().toISOString();
  const exporter = config && state !== 'NOT_STARTED'
    ? {
      enabled: config.externalEnabled === true,
      authorized: consent?.authorized === true,
      state,
      dataTypes: consent?.dataTypes ?? [],
      keyframeIds: (keyframes ?? []).map((frame) => frame.id),
      purpose: 'single_clip_semantic_understanding',
      bytes: (keyframes ?? []).reduce((total, frame) => total + (frame.expectedBytes ?? 0), 0),
      occurredAt: dispatched ? now : null,
    }
    : { ...document.externalTransfer, state: 'NOT_STARTED', occurredAt: null };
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
  let state = 'NOT_STARTED';
  let dispatched = false;
  try {
    config = loadProviderConfig({ repoRoot, env });
    acceptedConsent = assertExternalConsent(config, consent);
    provider = providerFactory(config, { env });
    state = 'PREPARED';
    const identity = {
      projectId,
      assetId,
      sourceHash: localResult.document.sourceHash,
    };
    assertUnderstandingIdentity(localResult.document, identity, 'external request local analysis');
    keyframes = keyframesForProvider(localResult.document, workspaceRoot, config, identity);
    writeJob(workspaceRoot, projectId, assetId, {
      status: 'running',
      stage: 'semantic',
      percent: 84,
      sourceHash: localResult.document.sourceHash,
      message: 'requesting approved semantic model',
    });
    const providerResult = await provider.analyze({
      local: localResult.document,
      keyframes,
      signal,
      consent: acceptedConsent,
      onDispatch: () => {
        dispatched = true;
        state = 'REQUEST_DISPATCHED';
      },
    });
    requestId = providerResult.requestId;
    state = 'RESPONSE_RECEIVED';
    const validated = validateProviderOutput(providerResult.raw, localResult.document, {
      allowedShotIds: providerResult.outbound?.shotIds ?? keyframes.map((frame) => frame.shotId),
    });
    const merged = mergeSemanticResult(localResult.document, validated, {
      providerId: config.provider,
      modelId: config.modelId,
      requestId: providerResult.requestId,
      latencyMs: providerResult.latencyMs,
      usage: providerResult.usage,
      outbound: providerResult.outbound,
    });
    const saved = saveUnderstanding(workspaceRoot, validateUnderstanding(merged), identity);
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
      state: state === 'RESPONSE_RECEIVED'
        ? 'RESPONSE_RECEIVED'
        : dispatched
          ? 'OUTCOME_UNKNOWN'
          : (state === 'PREPARED' ? 'FAILED_BEFORE_DISPATCH' : 'NOT_STARTED'),
      dispatched,
    }));
    saveUnderstanding(workspaceRoot, failed, {
      projectId,
      assetId,
      sourceHash: localResult.document.sourceHash,
    });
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
