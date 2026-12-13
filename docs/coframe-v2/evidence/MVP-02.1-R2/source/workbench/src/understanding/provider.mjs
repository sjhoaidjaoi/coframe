/**
 * Replaceable multimodal model provider boundary.
 *
 * Security rules enforced here:
 * - external calls are disabled unless the owner explicitly enables them;
 * - the API key is read from CoFrame's own environment variable only, is kept
 *   in a closure, and is redacted from every error;
 * - only selected JPEG keyframes plus text are sent, never the source video;
 * - every response is validated against locally established shot ids and
 *   timestamps before it can enter project data.
 */
import fs from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { validateProviderOutput } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError, isAbortError, understandingError } from './errors.mjs';
import { sha256Buffer, sha256Text } from '../durable-fs.mjs';

const DEFAULT_CONFIG = Object.freeze({
  provider: 'openai-compatible',
  modelId: null,
  baseUrl: null,
  externalEnabled: false,
  requestTimeoutMs: 90000,
  maxRetries: 1,
  maxKeyframes: 6,
  maxImageBytes: 2 * 1024 * 1024,
  allowedDataTypes: ['keyframes', 'prompt'],
});
const ALLOWED_DATA_TYPES = new Set(['keyframes', 'prompt']);
const REQUIRED_DATA_TYPES = Object.freeze(['keyframes', 'prompt']);
const RETRYABLE_STATUS = new Set([408, 409, 425, 429, 500, 502, 503, 504]);

function booleanFromEnv(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  return String(value).trim().toLowerCase() === 'true';
}

function integerFromEnv(value, fallback, { min, max, name }) {
  if (value === undefined || value === null || value === '') return fallback;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < min || parsed > max) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, `${name} must be an integer in [${min}, ${max}]`);
  }
  return parsed;
}

function normalizeBaseUrl(value) {
  if (typeof value !== 'string' || value.trim() === '') {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'COFRAME_MODEL_BASE_URL is required');
  }
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'model base URL is invalid');
  }
  if (url.username || url.password) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'model base URL must not contain credentials');
  }
  const local = ['127.0.0.1', 'localhost', '::1', '[::1]'].includes(url.hostname);
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'model base URL must use HTTPS (HTTP only for loopback)');
  }
  if (url.search || url.hash) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'model base URL must not contain query or fragment');
  }
  return url.toString();
}

function readConfigFile(repoRoot) {
  if (!repoRoot) return {};
  const file = path.join(repoRoot, 'workbench', 'understanding.provider.json');
  if (!fs.existsSync(file)) return {};
  try {
    const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('configuration must be an object');
    }
    for (const forbidden of ['apiKey', 'api_key', 'token', 'secret', 'authorization']) {
      if (Object.prototype.hasOwnProperty.call(parsed, forbidden)) {
        throw new Error(`configuration must not contain "${forbidden}"; credentials belong in COFRAME_MODEL_API_KEY`);
      }
    }
    return parsed;
  } catch (error) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, `provider configuration is invalid: ${error.message}`);
  }
}

/**
 * Resolve the provider configuration. The API key is deliberately absent from
 * the returned object; `hasApiKey` is the only credential fact exposed.
 */
export function loadProviderConfig({ repoRoot, env = process.env } = {}) {
  const fromFile = readConfigFile(repoRoot);
  const config = {
    ...DEFAULT_CONFIG,
    ...fromFile,
    externalEnabled: booleanFromEnv(env.COFRAME_EXTERNAL_MODEL_ENABLED, fromFile.externalEnabled ?? false),
    provider: env.COFRAME_MODEL_PROVIDER ?? fromFile.provider ?? DEFAULT_CONFIG.provider,
    modelId: env.COFRAME_MODEL_ID ?? fromFile.modelId ?? null,
    baseUrl: env.COFRAME_MODEL_BASE_URL ?? fromFile.baseUrl ?? null,
    requestTimeoutMs: integerFromEnv(
      env.COFRAME_MODEL_TIMEOUT_MS,
      Number(fromFile.requestTimeoutMs ?? DEFAULT_CONFIG.requestTimeoutMs),
      { min: 1000, max: 300000, name: 'model timeout' },
    ),
    maxRetries: integerFromEnv(
      env.COFRAME_MODEL_MAX_RETRIES,
      Number(fromFile.maxRetries ?? DEFAULT_CONFIG.maxRetries),
      { min: 0, max: 3, name: 'model retries' },
    ),
    maxKeyframes: integerFromEnv(
      env.COFRAME_MODEL_MAX_KEYFRAMES,
      Number(fromFile.maxKeyframes ?? DEFAULT_CONFIG.maxKeyframes),
      { min: 1, max: 12, name: 'max keyframes' },
    ),
    maxImageBytes: Number(fromFile.maxImageBytes ?? DEFAULT_CONFIG.maxImageBytes),
  };
  if (!Number.isFinite(config.maxImageBytes) || config.maxImageBytes < 64 * 1024 || config.maxImageBytes > 8 * 1024 * 1024) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'maxImageBytes is outside the supported range');
  }
  if (config.provider !== 'openai-compatible') {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, `unsupported provider "${config.provider}"`);
  }
  if (!Array.isArray(config.allowedDataTypes)
    || config.allowedDataTypes.length === 0
    || config.allowedDataTypes.some((type) => !ALLOWED_DATA_TYPES.has(type))) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'allowedDataTypes contains an unsupported value');
  }
  if (config.externalEnabled) {
    if (typeof config.modelId !== 'string' || config.modelId.trim() === '') {
      throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'COFRAME_MODEL_ID is required when external calls are enabled');
    }
    config.baseUrl = normalizeBaseUrl(config.baseUrl);
  }
  const apiKey = env.COFRAME_MODEL_API_KEY ?? '';
  return {
    ...config,
    hasApiKey: typeof apiKey === 'string' && apiKey.length > 0,
    apiKeyEnv: 'COFRAME_MODEL_API_KEY',
  };
}

export function describeProvider(config) {
  return {
    provider: config.provider,
    modelId: config.externalEnabled ? config.modelId : null,
    external: config.externalEnabled,
    enabled: config.externalEnabled,
    maxKeyframes: config.maxKeyframes,
    timeoutMs: config.requestTimeoutMs,
    retries: config.maxRetries,
    allowedDataTypes: [...config.allowedDataTypes],
    credentialSource: config.apiKeyEnv,
    hasApiKey: config.hasApiKey,
  };
}

export function assertExternalConsent(config, consent) {
  if (!config.externalEnabled) {
    throw new UnderstandingError(
      ERROR_CODES.EXTERNAL_MODEL_DISABLED,
      'external model calls are disabled; set COFRAME_EXTERNAL_MODEL_ENABLED=true only after owner approval',
    );
  }
  if (!config.hasApiKey) {
    throw new UnderstandingError(
      ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED,
      'COFRAME_MODEL_API_KEY is not set for this CoFrame installation',
    );
  }
  if (!consent || consent.authorized !== true) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, 'explicit per-run external transfer consent is required');
  }
  if (typeof consent.purpose !== 'string' || consent.purpose.trim().length < 4) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, 'consent purpose is required');
  }
  if (!Array.isArray(consent.dataTypes) || consent.dataTypes.length === 0) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, 'consent dataTypes are required');
  }
  for (const type of consent.dataTypes) {
    if (!config.allowedDataTypes.includes(type) || !ALLOWED_DATA_TYPES.has(type)) {
      throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, `data type "${type}" is not authorized`);
    }
  }
  const requested = new Set(consent.dataTypes);
  for (const required of REQUIRED_DATA_TYPES) {
    if (!config.allowedDataTypes.includes(required)) {
      throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, `provider configuration does not allow required data type "${required}"`);
    }
    if (!requested.has(required)) {
      throw new UnderstandingError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, `single-clip visual analysis requires simultaneous consent for "${required}"`);
    }
  }
  return {
    authorized: true,
    purpose: consent.purpose.trim().slice(0, 300),
    dataTypes: [...REQUIRED_DATA_TYPES],
    confirmedBy: typeof consent.confirmedBy === 'string' ? consent.confirmedBy.slice(0, 80) : 'owner',
    confirmedAt: new Date().toISOString(),
  };
}

export class ProviderError extends UnderstandingError {
  constructor(code, message, { retryable = false, status = null, requestId = null, detail = {} } = {}) {
    super(code, message, { ...detail, status, requestId });
    this.name = 'ProviderError';
    this.retryable = retryable;
    this.status = status;
    this.requestId = requestId;
  }
}

function delay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason ?? Object.assign(new Error('cancelled'), { name: 'AbortError', code: 'ABORT_ERR' }));
      return;
    }
    const timer = setTimeout(resolve, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal.reason ?? Object.assign(new Error('cancelled'), { name: 'AbortError', code: 'ABORT_ERR' }));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function combineSignals(signal, timeoutMs) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort(new ProviderError(ERROR_CODES.PROVIDER_TIMEOUT, `model request timed out after ${timeoutMs} ms`, {
      retryable: false,
    }));
  }, timeoutMs);
  timer.unref?.();
  const onAbort = () => controller.abort(signal.reason ?? Object.assign(new Error('cancelled'), { name: 'AbortError', code: 'ABORT_ERR' }));
  if (signal?.aborted) onAbort();
  signal?.addEventListener('abort', onAbort, { once: true });
  return {
    signal: controller.signal,
    timedOut: () => timedOut,
    cleanup: () => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
    },
  };
}

/**
 * Deterministic, full-duration keyframe coverage.
 *
 * The first and last available shots are always represented; the remaining
 * picks are evenly spaced by position so the prompt sees the whole clip rather
 * than only its opening shots.
 */
export function selectKeyframes(keyframes, maxKeyframes) {
  const ordered = [...keyframes].sort((left, right) => (
    (left.timeMs - right.timeMs) || left.shotId.localeCompare(right.shotId)
  ));
  const limit = Math.max(1, Math.min(maxKeyframes, ordered.length));
  if (ordered.length <= limit) return ordered;
  if (limit === 1) return [ordered[0]];
  const indexes = [];
  for (let index = 0; index < limit; index += 1) {
    indexes.push(Math.round((index * (ordered.length - 1)) / (limit - 1)));
  }
  return [...new Set(indexes)].map((index) => ordered[index]);
}

export function buildPrompt(local, shotIds = null) {
  const allowed = shotIds === null ? null : new Set(shotIds);
  const shots = local.sceneSegments.filter((segment) => allowed === null || allowed.has(segment.shotId)).map((segment) => ({
    shotId: segment.shotId,
    startMs: segment.startMs,
    endMs: segment.endMs,
    localQuality: segment.quality,
  }));
  return [
    'You are the visual analysis component of CoFrame, an editable video creation tool.',
    'You receive one representative JPEG frame for each shot in the JSON shot list, sampled across the full clip duration.',
    'Return ONE JSON object only. Do not use markdown.',
    'Ground every statement in the visible frames. If something is not visible, use "unknown", null, or set uncertain=true. Never invent people, objects, events, shot ids, or timestamps.',
    'You may only reference shotId values from the supplied list, and only those with a supplied frame. Action offsets are milliseconds from the start of that shot and must stay inside it.',
    'Creative-value fields are opinions, not facts; keep confidence low when unsure.',
    'Required shape:',
    'Every returned segment MUST include every field below. Use explicit null for description when no description is justified; use "unknown" explicitly for scene/camera values; objects and actions MUST be arrays (empty is allowed); creative MUST include all fields.',
    '{"segments":[{"shotId":"shot-0001","description":null,"scene":{"setting":"indoor|outdoor|mixed|unknown","environment":null,"confidence":0.0},"objects":[{"label":"...","count":1,"confidence":0.0,"uncertain":false}],"actions":[{"description":"...","startOffsetMs":0,"endOffsetMs":1000,"confidence":0.0,"continuity":"continuous|interrupted|unclear","uncertain":false}],"camera":{"shotSize":"extreme_wide|wide|medium|close_up|extreme_close_up|unknown","angle":"eye_level|high_angle|low_angle|overhead|unknown","movement":"static|pan|tilt|zoom|dolly|handheld|unknown","stability":"stable|slight_shake|shaky|unknown","confidence":0.0},"creative":{"suitableForOpening":null,"containsKeyEvent":null,"suitableForEmotion":null,"suitableForTransition":null,"wasteFlags":[],"notes":null,"confidence":0.0},"confidence":0.0}],"overall":{"summary":null,"confidence":0.0}}',
    'A static frame may support scene, visible objects and coarse shot size; it cannot prove action continuity, camera movement, or off-screen events. When those need temporal evidence, use null/"unknown" rather than guessing.',
    `Shot list: ${JSON.stringify(shots)}`,
  ].join('\n');
}

function imageData(frame, maxImageBytes) {
  const bytes = frame.bytes;
  if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
    throw new ProviderError(ERROR_CODES.KEYFRAME_INTEGRITY, `keyframe ${frame.id} has no verified bytes`);
  }
  if (bytes.length > maxImageBytes || bytes.length !== frame.expectedBytes) {
    throw new ProviderError(ERROR_CODES.KEYFRAME_TOO_LARGE, `keyframe ${frame.id} exceeds the outbound image limit`);
  }
  if (sha256Buffer(bytes) !== frame.sha256) {
    throw new ProviderError(ERROR_CODES.KEYFRAME_INTEGRITY, `keyframe ${frame.id} changed after verification`);
  }
  if (bytes[0] !== 0xff || bytes[1] !== 0xd8) {
    throw new ProviderError(ERROR_CODES.PROVIDER_INVALID_RESPONSE, 'provider keyframe is not a JPEG');
  }
  return { bytes, dataUrl: `data:image/jpeg;base64,${bytes.toString('base64')}` };
}

function extractContent(payload) {
  const content = payload?.choices?.[0]?.message?.content;
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    const text = content
      .filter((part) => part && part.type === 'text' && typeof part.text === 'string')
      .map((part) => part.text)
      .join('\n');
    if (text) return text;
  }
  throw new ProviderError(ERROR_CODES.PROVIDER_INVALID_RESPONSE, 'model response has no text content');
}

function parseJsonText(text) {
  const trimmed = text.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  try {
    return JSON.parse(trimmed);
  } catch (error) {
    throw new ProviderError(ERROR_CODES.PROVIDER_INVALID_RESPONSE, `model returned invalid JSON: ${error.message}`);
  }
}

function redact(message, secret) {
  if (!message) return message;
  let redacted = String(message);
  if (secret) redacted = redacted.split(secret).join('[REDACTED]');
  return redacted.slice(0, 800);
}

/**
 * OpenAI-compatible chat-completions provider. Created only after consent.
 */
export function createExternalProvider(config, {
  env = process.env,
  fetchImpl = globalThis.fetch,
  sleep = delay,
} = {}) {
  const apiKey = env.COFRAME_MODEL_API_KEY ?? '';
  if (!config.externalEnabled) {
    throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_DISABLED, 'external provider is disabled');
  }
  if (!apiKey) throw new UnderstandingError(ERROR_CODES.EXTERNAL_MODEL_NOT_CONFIGURED, 'missing CoFrame model API key');
  if (typeof fetchImpl !== 'function') throw new UnderstandingError(ERROR_CODES.PROVIDER_UNAVAILABLE, 'fetch is unavailable');
  const endpoint = new URL(
    config.baseUrl.endsWith('/') ? `${config.baseUrl}chat/completions` : `${config.baseUrl}/chat/completions`,
  ).toString();
  const stats = {
    requests: 0,
    retries: 0,
    successes: 0,
    failures: 0,
    timeouts: 0,
    cancelled: 0,
    lastLatencyMs: null,
  };

  async function analyze({ local, keyframes, signal, consent, onDispatch }) {
    const acceptedConsent = assertExternalConsent(config, consent);
    const selected = selectKeyframes(keyframes, config.maxKeyframes);
    if (selected.length === 0) {
      throw new ProviderError(ERROR_CODES.KEYFRAME_NOT_FOUND, 'no keyframes are available for semantic analysis');
    }
    const images = selected.map((frame) => {
      return { frame, ...imageData(frame, config.maxImageBytes) };
    });
    const outboundBytes = images.reduce((total, image) => total + image.bytes.length, 0);
    const sentShotIds = images.map((image) => image.frame.shotId);
    const actualDataTypes = [...REQUIRED_DATA_TYPES];
    if (actualDataTypes.length !== acceptedConsent.dataTypes.length
      || actualDataTypes.some((type) => !acceptedConsent.dataTypes.includes(type))) {
      throw new ProviderError(ERROR_CODES.EXTERNAL_CONSENT_REQUIRED, 'actual request fields do not match consent');
    }
    const requestId = randomUUID();
    const body = {
      model: config.modelId,
      temperature: 0,
      max_tokens: 4096,
      response_format: { type: 'json_object' },
      messages: [
        {
          role: 'user',
          content: [
            { type: 'text', text: buildPrompt(local, sentShotIds) },
            ...images.map((image) => ({
              type: 'image_url',
              image_url: { url: image.dataUrl, detail: 'low' },
            })),
          ],
        },
      ],
    };
    let lastError = null;
    for (let attempt = 0; attempt <= config.maxRetries; attempt += 1) {
      if (signal?.aborted) {
        stats.cancelled += 1;
        throw new ProviderError(ERROR_CODES.PROVIDER_CANCELLED, 'model request cancelled', {
          requestId,
          detail: { cancelled: true },
        });
      }
      const started = Date.now();
      const timeout = combineSignals(signal, config.requestTimeoutMs);
      let retryAfterSeconds = null;
      stats.requests += 1;
      try {
        const responsePromise = fetchImpl(endpoint, {
          method: 'POST',
          redirect: 'error',
          headers: {
            authorization: `Bearer ${apiKey}`,
            'content-type': 'application/json',
            'x-coframe-request-id': requestId,
          },
          body: JSON.stringify(body),
          signal: timeout.signal,
        });
        // Mark dispatch only after fetch has actually been invoked; a
        // synchronous failure (invalid URL, unavailable fetch) is not a send.
        onDispatch?.({ requestId, dataTypes: actualDataTypes, shotIds: sentShotIds });
        const response = await responsePromise;
        stats.lastLatencyMs = Date.now() - started;
        if (!response.ok) {
          const status = response.status;
          retryAfterSeconds = Number(response.headers?.get?.('retry-after'));
          const retryable = RETRYABLE_STATUS.has(status);
          const code = status === 401 || status === 403
            ? ERROR_CODES.PROVIDER_AUTH_FAILED
            : status === 429
              ? ERROR_CODES.PROVIDER_RATE_LIMITED
              : ERROR_CODES.PROVIDER_HTTP_ERROR;
          const text = await response.text().catch(() => '');
          throw new ProviderError(code, redact(`model returned HTTP ${status}: ${text}`, apiKey), {
            retryable,
            status,
            requestId,
          });
        }
        const payload = await response.json().catch((error) => {
          throw new ProviderError(ERROR_CODES.PROVIDER_INVALID_RESPONSE, `model response is not JSON: ${error.message}`, {
            requestId,
          });
        });
        const raw = parseJsonText(extractContent(payload));
        const validated = validateProviderOutput(raw, local, { allowedShotIds: sentShotIds });
        stats.successes += 1;
        return {
          raw,
          validated,
          requestId,
          latencyMs: stats.lastLatencyMs,
          usage: payload.usage ?? null,
          outbound: {
            dataTypes: actualDataTypes,
            keyframeIds: images.map((image) => image.frame.id),
            shotIds: sentShotIds,
            keyframeCount: images.length,
            imageBytes: outboundBytes,
            purpose: 'single_clip_semantic_understanding',
          },
          stats: { ...stats },
        };
      } catch (error) {
        lastError = error;
        if (isAbortError(error) || timeout.timedOut()) {
          stats.timeouts += timeout.timedOut() ? 1 : 0;
          stats.cancelled += signal?.aborted ? 1 : 0;
          const timeoutError = timeout.timedOut()
            ? new ProviderError(ERROR_CODES.PROVIDER_TIMEOUT, `model request timed out after ${config.requestTimeoutMs} ms`, {
              requestId,
            })
            : new ProviderError(ERROR_CODES.PROVIDER_CANCELLED, 'model request cancelled', {
              requestId,
              detail: { cancelled: true },
            });
          throw timeoutError;
        }
        if (!(error instanceof ProviderError)) {
          lastError = new ProviderError(ERROR_CODES.PROVIDER_UNAVAILABLE, redact(`model request failed: ${error.message}`, apiKey), {
            retryable: true,
            requestId,
          });
        }
        if (!lastError.retryable || attempt >= config.maxRetries) break;
        stats.retries += 1;
        const waitMs = Number.isFinite(retryAfterSeconds) && retryAfterSeconds > 0
          ? Math.min(5000, retryAfterSeconds * 1000)
          : Math.min(5000, 400 * 2 ** attempt);
        await sleep(waitMs, signal);
      } finally {
        timeout.cleanup();
      }
    }
    stats.failures += 1;
    if (lastError?.retryable) {
      throw new ProviderError(ERROR_CODES.PROVIDER_RETRY_EXHAUSTED, `retry budget exhausted after ${stats.requests} attempts: ${lastError.message}`, {
        requestId,
        status: lastError.status ?? null,
        detail: { attempts: stats.requests },
      });
    }
    throw lastError ?? new ProviderError(ERROR_CODES.PROVIDER_UNAVAILABLE, 'model request failed', { requestId });
  }

  return {
    id: config.provider,
    modelId: config.modelId,
    external: true,
    analyze,
    stats: () => ({ ...stats }),
  };
}

/**
 * Merge validated model patches into the local document. Timestamps remain the
 * local ones; model evidence is appended only to the shot it described.
 */
function modelEvidenceIdFor(runToken, shotId) {
  const suffix = shotId.length > 96 ? sha256Text(shotId).slice(0, 24) : shotId;
  return `ev-model-${runToken}-${suffix}`;
}

function unknownSemantics() {
  return {
    description: null,
    scene: { setting: 'unknown', environment: null, confidence: 0 },
    objects: [],
    actions: [],
    camera: {
      shotSize: 'unknown',
      angle: 'unknown',
      movement: 'unknown',
      stability: 'unknown',
      confidence: 0,
    },
    creative: {
      suitableForOpening: null,
      containsKeyEvent: null,
      suitableForEmotion: null,
      suitableForTransition: null,
      wasteFlags: [],
      notes: null,
      confidence: 0,
    },
    confidence: 0,
  };
}

export function mergeSemanticResult(local, validated, providerResult) {
  const shotById = new Map(validated.segments.map((segment) => [segment.shotId, segment]));
  const providerId = providerResult.providerId;
  const modelId = providerResult.modelId;
  const requestId = providerResult.requestId;
  const runToken = sha256Text(`semantic-request:${requestId ?? 'missing'}`).slice(0, 16);
  const evidenceById = new Map(local.evidenceReferences.map((ref) => [ref.id, ref]));
  const observedAt = new Date().toISOString();
  const segments = local.sceneSegments.map((segment) => {
    const patch = shotById.get(segment.shotId);
    const localEvidence = segment.evidence.filter((id) => evidenceById.get(id)?.type !== 'model_observation');
    if (!patch) {
      return {
        ...segment,
        ...unknownSemantics(),
        semanticSource: 'not_run',
        evidence: localEvidence,
      };
    }
    const modelEvidenceId = modelEvidenceIdFor(runToken, segment.shotId);
    const evidence = [...localEvidence, modelEvidenceId];
    return {
      ...segment,
      description: patch.description,
      scene: patch.scene,
      objects: patch.objects.map((object) => ({
        ...object,
        evidence: [modelEvidenceId],
      })),
      actions: patch.actions.map((action) => ({
        ...action,
        evidence: [modelEvidenceId],
      })),
      camera: patch.camera,
      creative: patch.creative,
      semanticSource: 'external_model',
      confidence: patch.confidence,
      evidence,
    };
  });
  const modelEvidence = validated.segments.map((patch) => {
    const localSegment = local.sceneSegments.find((segment) => segment.shotId === patch.shotId);
    return {
      id: modelEvidenceIdFor(runToken, patch.shotId),
      type: 'model_observation',
      assetId: local.assetId,
      startMs: localSegment.startMs,
      endMs: localSegment.endMs,
      shotId: patch.shotId,
      keyframeId: localSegment.keyframe.id,
      source: `${providerId}/${modelId} request ${requestId}`,
      description: `model observation grounded to local shot ${patch.shotId}`,
    };
  });
  for (const ref of modelEvidence) evidenceById.set(ref.id, ref);
  const detectedObjects = [];
  const actionDescriptions = [];
  const cameraMovement = [];
  for (const segment of segments) {
    for (const object of segment.objects) {
      const existing = detectedObjects.find((entry) => entry.label === object.label);
      if (existing) {
        if (!existing.shotIds.includes(segment.shotId)) existing.shotIds.push(segment.shotId);
        existing.count = existing.count === null || object.count === null ? (existing.count ?? object.count) : Math.max(existing.count, object.count);
        existing.confidence = Math.max(existing.confidence, object.confidence);
      } else {
        detectedObjects.push({
          label: object.label,
          shotIds: [segment.shotId],
          count: object.count,
          confidence: object.confidence,
        });
      }
    }
    for (const action of segment.actions) {
      actionDescriptions.push({
        description: action.description,
        shotId: segment.shotId,
        startMs: action.startMs,
        endMs: action.endMs,
        confidence: action.confidence,
      });
    }
    if (segment.camera.movement !== 'unknown') {
      cameraMovement.push({
        shotId: segment.shotId,
        movement: segment.camera.movement,
        confidence: segment.camera.confidence,
      });
    }
  }
  const confidenceValues = segments.filter((segment) => segment.semanticSource === 'external_model').map((segment) => segment.confidence);
  const confidence = confidenceValues.length > 0
    ? Math.round((confidenceValues.reduce((total, value) => total + value, 0) / confidenceValues.length) * 1000) / 1000
    : 0;
  return {
    ...local,
    status: validated.missingShotIds.length > 0 ? 'partial' : 'complete',
    semanticStatus: validated.missingShotIds.length > 0 ? 'partial' : 'complete',
    sceneSegments: segments,
    detectedObjects,
    actionDescriptions,
    cameraMovement,
    evidenceReferences: [...evidenceById.values()],
    confidence,
    overallSummary: validated.overall.summary,
    provider: {
      id: providerId,
      modelId,
      external: true,
      requestId,
      latencyMs: providerResult.latencyMs,
      usage: providerResult.usage,
      error: null,
    },
    externalTransfer: {
      enabled: true,
      authorized: true,
      state: 'RESPONSE_RECEIVED',
      dataTypes: providerResult.outbound?.dataTypes ?? ['keyframes', 'prompt'],
      keyframeIds: providerResult.outbound?.keyframeIds ?? validated.segments.map((segment) => segment.shotId),
      purpose: providerResult.outbound?.purpose ?? 'single_clip_semantic_understanding',
      bytes: providerResult.outbound?.imageBytes ?? 0,
      occurredAt: observedAt,
    },
    updatedAt: observedAt,
  };
}
