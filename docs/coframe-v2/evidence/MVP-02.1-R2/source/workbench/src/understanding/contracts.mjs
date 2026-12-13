/**
 * CoFrameClipUnderstanding/v1 — the versioned semantic contract.
 *
 * The contract is deliberately stricter than the model prompt. Local media
 * analysis owns all timestamps and shot ids; a model may describe a shot and
 * place an action within that shot, but it can never create a shot, keyframe or
 * time range that the local pipeline did not already establish.
 */
import path from 'node:path';
import { understandingError, ERROR_CODES } from './errors.mjs';

export const SCHEMA_VERSION = 'CoFrameClipUnderstanding/v1';
export const ANALYSIS_VERSION = 'coframe.understanding/1.0.0';
export const MAX_SEGMENTS = 500;
export const MAX_ITEMS_PER_SEGMENT = 64;
export const MAX_TEXT = 600;

const SETTINGS = new Set(['indoor', 'outdoor', 'mixed', 'unknown']);
const SHOT_SIZES = new Set(['extreme_wide', 'wide', 'medium', 'close_up', 'extreme_close_up', 'unknown']);
const ANGLES = new Set(['eye_level', 'high_angle', 'low_angle', 'overhead', 'unknown']);
const MOVEMENTS = new Set(['static', 'pan', 'tilt', 'zoom', 'dolly', 'handheld', 'unknown']);
const STABILITY = new Set(['stable', 'slight_shake', 'shaky', 'unknown']);
const CONTINUITY = new Set(['continuous', 'interrupted', 'unclear']);
const SEMANTIC_STATUS = new Set(['not_run', 'complete', 'partial', 'failed', 'cancelled']);
const ANALYSIS_STATUS = new Set(['complete', 'partial', 'local_only', 'failed', 'cancelled']);
const TRANSFER_STATES = new Set([
  'NOT_STARTED',
  'PREPARED',
  'REQUEST_DISPATCHED',
  'RESPONSE_RECEIVED',
  'FAILED_BEFORE_DISPATCH',
  'OUTCOME_UNKNOWN',
]);
const SAFE_ID = /^[A-Za-z0-9._:-]{1,128}$/;
const SAFE_RELATIVE = /^(?!\/)(?!.*(?:^|[\\/])\.\.(?:[\\/]|$))[A-Za-z0-9._:\\/-]+$/;
const SHA256 = /^[a-f0-9]{64}$/;

function fail(code, message, detail = {}) {
  throw understandingError(code, message, detail);
}

function assertObject(value, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be an object`);
  }
  return value;
}

function assertArray(value, label, max = 10000) {
  if (!Array.isArray(value)) fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be an array`);
  if (value.length > max) fail(ERROR_CODES.SCHEMA_INVALID, `${label} exceeds ${max} entries`);
  return value;
}

function assertString(value, label, { min = 1, max = MAX_TEXT, allowEmpty = false } = {}) {
  if (typeof value !== 'string') fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be a string`);
  if (!allowEmpty && value.trim().length < min) fail(ERROR_CODES.SCHEMA_INVALID, `${label} is empty`);
  if (value.length > max) fail(ERROR_CODES.SCHEMA_INVALID, `${label} exceeds ${max} characters`);
  return value;
}

function assertId(value, label) {
  if (typeof value !== 'string' || !SAFE_ID.test(value) || value === '.' || value === '..') {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label} is not a safe id`);
  }
  return value;
}

function assertNumber(value, label, { min = -Infinity, max = Infinity, integer = false } = {}) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be a finite number`);
  }
  if (integer && !Number.isInteger(value)) fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be an integer`);
  if (value < min || value > max) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label} must be within [${min}, ${max}]`, { value });
  }
  return value;
}

function assertConfidence(value, label) {
  return assertNumber(value, label, { min: 0, max: 1 });
}

function requireOwn(value, key, label) {
  if (!Object.prototype.hasOwnProperty.call(value, key)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label}.${key} is required`);
  }
  return value[key];
}

function requireEnum(value, key, allowed, label) {
  const raw = requireOwn(value, key, label);
  if (!allowed.has(raw)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label}.${key} has an unsupported value`, { value: raw });
  }
  return raw;
}

export function createLocalUnderstanding({
  projectId,
  assetId,
  sourceHash,
  media,
  segments,
  audioSummary,
  evidenceReferences = [],
  createdAt = new Date().toISOString(),
}) {
  const document = {
    schemaVersion: SCHEMA_VERSION,
    analysisVersion: ANALYSIS_VERSION,
    projectId,
    assetId,
    sourceHash,
    status: 'local_only',
    semanticStatus: 'not_run',
    media,
    sceneSegments: segments,
    detectedObjects: [],
    actionDescriptions: [],
    cameraMovement: [],
    audioSummary: audioSummary ?? null,
    evidenceReferences,
    confidence: 0,
    overallSummary: null,
    provider: {
      id: null,
      modelId: null,
      external: false,
      requestId: null,
      latencyMs: null,
      usage: null,
      error: null,
    },
    externalTransfer: {
      enabled: false,
      authorized: false,
      state: 'NOT_STARTED',
      dataTypes: [],
      keyframeIds: [],
      purpose: null,
      bytes: 0,
      occurredAt: null,
    },
    createdAt,
    updatedAt: createdAt,
  };
  return validateUnderstanding(document);
}

function validateEvidenceList(list, label, segment) {
  assertArray(list, `${label}.evidence`, 16);
  const evidence = list.map((item, index) => assertString(item, `${label}.evidence[${index}]`, { max: 128 }));
  for (const ref of evidence) {
    if (!segment.evidence.includes(ref)) {
      fail(ERROR_CODES.SCHEMA_INVALID, `${label} references evidence not owned by its shot`, { ref });
    }
  }
  return evidence;
}

function validateObjects(objects, segment, label) {
  assertArray(objects, `${label}.objects`, MAX_ITEMS_PER_SEGMENT);
  return objects.map((object, index) => {
    const at = `${label}.objects[${index}]`;
    assertObject(object, at);
    return {
      label: assertString(object.label, `${at}.label`, { max: 120 }),
      count: requireOwn(object, 'count', at) === null
        ? null
        : assertNumber(object.count, `${at}.count`, { min: 0, max: 100, integer: true }),
      confidence: assertConfidence(object.confidence, `${at}.confidence`),
      evidence: validateEvidenceList(object.evidence ?? [], at, segment),
      uncertain: requireOwn(object, 'uncertain', at) === true,
    };
  });
}

function validateActions(actions, segment, label) {
  assertArray(actions, `${label}.actions`, MAX_ITEMS_PER_SEGMENT);
  return actions.map((action, index) => {
    const at = `${label}.actions[${index}]`;
    assertObject(action, at);
    const startMs = assertNumber(action.startMs, `${at}.startMs`, { min: segment.startMs, max: segment.endMs });
    const endMs = assertNumber(action.endMs, `${at}.endMs`, { min: segment.startMs, max: segment.endMs });
    if (!(startMs < endMs)) {
      fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, `${at} must satisfy startMs < endMs`, { startMs, endMs });
    }
    return {
      description: assertString(action.description, `${at}.description`, { max: 300 }),
      startMs,
      endMs,
      confidence: assertConfidence(action.confidence, `${at}.confidence`),
      evidence: validateEvidenceList(action.evidence ?? [], at, segment),
      continuity: requireEnum(action, 'continuity', CONTINUITY, at),
      uncertain: requireOwn(action, 'uncertain', at) === true,
    };
  });
}

function validateCreative(creative, label) {
  assertObject(creative, label);
  const flags = assertArray(requireOwn(creative, 'wasteFlags', label), `${label}.wasteFlags`, 16);
  const nullableBoolean = (key) => {
    const value = requireOwn(creative, key, label);
    if (value !== null && typeof value !== 'boolean') {
      fail(ERROR_CODES.SCHEMA_INVALID, `${label}.${key} must be a boolean or null`);
    }
    return value;
  };
  const notes = requireOwn(creative, 'notes', label);
  if (notes !== null && typeof notes !== 'string') {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label}.notes must be a string or null`);
  }
  return {
    suitableForOpening: nullableBoolean('suitableForOpening'),
    containsKeyEvent: nullableBoolean('containsKeyEvent'),
    suitableForEmotion: nullableBoolean('suitableForEmotion'),
    suitableForTransition: nullableBoolean('suitableForTransition'),
    wasteFlags: flags.map((flag, index) => assertString(flag, `${label}.wasteFlags[${index}]`, { max: 64 })),
    notes: notes === null ? null : assertString(notes, `${label}.notes`, { max: 300 }),
    confidence: assertConfidence(creative.confidence, `${label}.confidence`),
  };
}

function validateKeyframe(keyframe, segment, label) {
  assertObject(keyframe, label);
  if (keyframe === null) fail(ERROR_CODES.KEYFRAME_NOT_FOUND, `${label} is missing`);
  const relativePath = assertString(keyframe.relativePath, `${label}.relativePath`, { max: 300 });
  if (!SAFE_RELATIVE.test(relativePath) || path.isAbsolute(relativePath)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label}.relativePath must be a contained relative path`);
  }
  const timeMs = assertNumber(keyframe.timeMs, `${label}.timeMs`, { min: segment.startMs, max: segment.endMs });
  const sha256 = assertString(keyframe.sha256, `${label}.sha256`, { min: 64, max: 64 });
  if (!SHA256.test(sha256)) {
    fail(ERROR_CODES.SCHEMA_INVALID, `${label}.sha256 must be 64 lowercase hex characters`);
  }
  return {
    id: assertId(keyframe.id, `${label}.id`),
    relativePath,
    timeMs,
    width: assertNumber(keyframe.width, `${label}.width`, { min: 1, max: 16384, integer: true }),
    height: assertNumber(keyframe.height, `${label}.height`, { min: 1, max: 16384, integer: true }),
    bytes: assertNumber(keyframe.bytes, `${label}.bytes`, { min: 1, max: 32 * 1024 * 1024, integer: true }),
    sha256: assertString(keyframe.sha256, `${label}.sha256`, { min: 64, max: 64 }),
  };
}

function validateQuality(quality, label) {
  if (quality === null || quality === undefined) return null;
  assertObject(quality, label);
  return {
    score: assertNumber(quality.score, `${label}.score`, { min: 0, max: 100 }),
    brightness: assertNumber(quality.brightness, `${label}.brightness`, { min: 0, max: 1 }),
    contrast: assertNumber(quality.contrast, `${label}.contrast`, { min: 0, max: 1 }),
    sharpness: assertNumber(quality.sharpness, `${label}.sharpness`, { min: 0, max: 1 }),
    colorfulness: assertNumber(quality.colorfulness, `${label}.colorfulness`, { min: 0, max: 1 }),
    clippedHighlights: assertNumber(quality.clippedHighlights, `${label}.clippedHighlights`, { min: 0, max: 1 }),
    clippedShadows: assertNumber(quality.clippedShadows, `${label}.clippedShadows`, { min: 0, max: 1 }),
    flags: assertArray(quality.flags ?? [], `${label}.flags`, 12).map((flag, index) =>
      assertString(flag, `${label}.flags[${index}]`, { max: 64 })),
  };
}

export function validateUnderstanding(document) {
  assertObject(document, 'understanding');
  if (document.schemaVersion !== SCHEMA_VERSION) {
    fail(ERROR_CODES.SCHEMA_INVALID, `unsupported schemaVersion ${document.schemaVersion}`);
  }
  assertId(document.projectId, 'projectId');
  assertId(document.assetId, 'assetId');
  assertString(document.sourceHash, 'sourceHash', { min: 64, max: 64 });
  if (!ANALYSIS_STATUS.has(document.status)) fail(ERROR_CODES.SCHEMA_INVALID, 'invalid status');
  if (!SEMANTIC_STATUS.has(document.semanticStatus)) fail(ERROR_CODES.SCHEMA_INVALID, 'invalid semanticStatus');
  assertObject(document.media, 'media');
  const media = {
    durationMs: assertNumber(document.media.durationMs, 'media.durationMs', { min: 1, max: 24 * 60 * 60 * 1000 }),
    width: assertNumber(document.media.width, 'media.width', { min: 1, max: 16384, integer: true }),
    height: assertNumber(document.media.height, 'media.height', { min: 1, max: 16384, integer: true }),
    frameRate: assertNumber(document.media.frameRate, 'media.frameRate', { min: 0.01, max: 480 }),
    hasAudio: document.media.hasAudio === true,
    videoCodec: document.media.videoCodec === null ? null : assertString(document.media.videoCodec, 'media.videoCodec', { max: 32 }),
    audioCodec: document.media.audioCodec === null ? null : assertString(document.media.audioCodec, 'media.audioCodec', { max: 32 }),
    rotation: assertNumber(document.media.rotation ?? 0, 'media.rotation', { min: -360, max: 360, integer: true }),
    fileName: assertString(document.media.fileName, 'media.fileName', { max: 255 }),
    fileBytes: assertNumber(document.media.fileBytes, 'media.fileBytes', { min: 1, max: Number.MAX_SAFE_INTEGER, integer: true }),
  };

  const segments = assertArray(document.sceneSegments, 'sceneSegments', MAX_SEGMENTS);
  if (segments.length === 0) fail(ERROR_CODES.SCHEMA_INVALID, 'sceneSegments must not be empty');
  const shotIds = new Set();
  const keyframeIds = new Set();
  let previousEnd = 0;
  const validatedSegments = segments.map((segment, index) => {
    const at = `sceneSegments[${index}]`;
    assertObject(segment, at);
    const shotId = assertId(segment.shotId, `${at}.shotId`);
    if (shotIds.has(shotId)) fail(ERROR_CODES.SCHEMA_INVALID, `duplicate shotId ${shotId}`);
    shotIds.add(shotId);
    const startMs = assertNumber(segment.startMs, `${at}.startMs`, { min: 0, max: media.durationMs });
    const endMs = assertNumber(segment.endMs, `${at}.endMs`, { min: 0, max: media.durationMs });
    if (!(startMs < endMs)) {
      fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, `${at} must satisfy startMs < endMs`, { startMs, endMs });
    }
    if (startMs < previousEnd) {
      fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, `${at} overlaps the previous shot`, { startMs, previousEnd });
    }
    previousEnd = endMs;
    const keyframe = validateKeyframe(segment.keyframe, { startMs, endMs }, `${at}.keyframe`);
    if (keyframeIds.has(keyframe.id)) fail(ERROR_CODES.SCHEMA_INVALID, `duplicate keyframe id ${keyframe.id}`);
    keyframeIds.add(keyframe.id);
    const evidence = assertArray(segment.evidence ?? [], `${at}.evidence`, 16).map((ref, evidenceIndex) =>
      assertString(ref, `${at}.evidence[${evidenceIndex}]`, { max: 128 }));
    if (evidence.length === 0) fail(ERROR_CODES.SCHEMA_INVALID, `${at}.evidence must not be empty`);
    const scene = assertObject(requireOwn(segment, 'scene', at), `${at}.scene`);
    const camera = assertObject(requireOwn(segment, 'camera', at), `${at}.camera`);
    const description = requireOwn(segment, 'description', at);
    if (description !== null && typeof description !== 'string') {
      fail(ERROR_CODES.SCHEMA_INVALID, `${at}.description must be a string or null`);
    }
    return {
      shotId,
      startMs,
      endMs,
      keyframe,
      description: description === null ? null : assertString(description, `${at}.description`, { max: MAX_TEXT }),
      scene: {
        setting: requireEnum(scene, 'setting', SETTINGS, `${at}.scene`),
        environment: requireOwn(scene, 'environment', `${at}.scene`) === null
          ? null
          : assertString(scene.environment, `${at}.scene.environment`, { max: 300 }),
        confidence: assertConfidence(requireOwn(scene, 'confidence', `${at}.scene`), `${at}.scene.confidence`),
      },
      objects: validateObjects(requireOwn(segment, 'objects', at), { evidence, startMs, endMs }, at),
      actions: validateActions(requireOwn(segment, 'actions', at), { evidence, startMs, endMs }, at),
      camera: {
        shotSize: requireEnum(camera, 'shotSize', SHOT_SIZES, `${at}.camera`),
        angle: requireEnum(camera, 'angle', ANGLES, `${at}.camera`),
        movement: requireEnum(camera, 'movement', MOVEMENTS, `${at}.camera`),
        stability: requireEnum(camera, 'stability', STABILITY, `${at}.camera`),
        confidence: assertConfidence(requireOwn(camera, 'confidence', `${at}.camera`), `${at}.camera.confidence`),
      },
      creative: validateCreative(requireOwn(segment, 'creative', at), `${at}.creative`),
      quality: validateQuality(segment.quality, `${at}.quality`),
      semanticSource: (() => {
        const source = requireOwn(segment, 'semanticSource', at);
        if (!['local', 'external_model', 'not_run'].includes(source)) {
          fail(ERROR_CODES.SCHEMA_INVALID, `${at}.semanticSource is invalid`);
        }
        return source;
      })(),
      confidence: assertConfidence(requireOwn(segment, 'confidence', at), `${at}.confidence`),
      evidence,
    };
  });
  for (const segment of validatedSegments) {
    for (const object of segment.objects) {
      for (const ref of object.evidence) {
        if (!segment.evidence.includes(ref)) fail(ERROR_CODES.SCHEMA_INVALID, 'object evidence escapes its shot');
      }
    }
  }
  if (validatedSegments[0].startMs !== 0) {
    fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, 'first shot must begin at 0');
  }
  const last = validatedSegments.at(-1);
  if (last.endMs > media.durationMs) {
    fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, 'last shot ends after media duration');
  }

  const evidenceReferences = assertArray(document.evidenceReferences, 'evidenceReferences', 20000).map((ref, index) => {
    const at = `evidenceReferences[${index}]`;
    assertObject(ref, at);
    const type = ['local_shot', 'local_keyframe', 'local_quality', 'local_audio', 'model_observation'].includes(ref.type)
      ? ref.type
      : null;
    if (!type) fail(ERROR_CODES.SCHEMA_INVALID, `${at}.type is invalid`);
    const startMs = assertNumber(ref.startMs, `${at}.startMs`, { min: 0, max: media.durationMs });
    const endMs = assertNumber(ref.endMs, `${at}.endMs`, { min: 0, max: media.durationMs });
    if (!(startMs <= endMs)) fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, `${at} has an inverted range`);
    return {
      id: assertString(ref.id, `${at}.id`, { max: 128 }),
      type,
      assetId: assertId(ref.assetId, `${at}.assetId`),
      startMs,
      endMs,
      shotId: ref.shotId === null ? null : assertId(ref.shotId, `${at}.shotId`),
      keyframeId: ref.keyframeId === null ? null : assertId(ref.keyframeId, `${at}.keyframeId`),
      source: assertString(ref.source, `${at}.source`, { max: 300 }),
      description: assertString(ref.description, `${at}.description`, { max: 300 }),
    };
  });
  const evidenceIds = new Set(evidenceReferences.map((ref) => ref.id));
  if (evidenceIds.size !== evidenceReferences.length) {
    fail(ERROR_CODES.SCHEMA_INVALID, 'evidenceReferences contains duplicate ids');
  }
  for (const segment of validatedSegments) {
    for (const ref of segment.evidence) {
      if (!evidenceIds.has(ref)) {
        fail(ERROR_CODES.SCHEMA_INVALID, `segment ${segment.shotId} references missing evidence ${ref}`);
      }
    }
  }

  const provider = assertObject(document.provider ?? {}, 'provider');
  const transfer = assertObject(document.externalTransfer ?? {}, 'externalTransfer');
  const bytes = transfer.bytes === undefined ? 0 : assertNumber(transfer.bytes, 'externalTransfer.bytes', { min: 0, max: 100 * 1024 * 1024 });
  const transferState = transfer.state === undefined
    ? (transfer.enabled === true
      ? (transfer.occurredAt ? 'OUTCOME_UNKNOWN' : 'REQUEST_DISPATCHED')
      : 'NOT_STARTED')
    : transfer.state;
  if (!TRANSFER_STATES.has(transferState)) {
    fail(ERROR_CODES.SCHEMA_INVALID, 'externalTransfer.state is invalid');
  }
  const confidence = assertConfidence(document.confidence ?? 0, 'confidence');

  return {
    schemaVersion: SCHEMA_VERSION,
    analysisVersion: document.analysisVersion === ANALYSIS_VERSION ? ANALYSIS_VERSION : assertString(document.analysisVersion, 'analysisVersion', { max: 64 }),
    projectId: document.projectId,
    assetId: document.assetId,
    sourceHash: document.sourceHash,
    status: document.status,
    semanticStatus: document.semanticStatus,
    media,
    sceneSegments: validatedSegments,
    detectedObjects: assertArray(document.detectedObjects ?? [], 'detectedObjects', 2000).map((item, index) => {
      const at = `detectedObjects[${index}]`;
      assertObject(item, at);
      return {
        label: assertString(item.label, `${at}.label`, { max: 120 }),
        shotIds: assertArray(item.shotIds, `${at}.shotIds`, MAX_SEGMENTS).map((id, i) => assertId(id, `${at}.shotIds[${i}]`)),
        count: item.count === null || item.count === undefined
          ? null
          : assertNumber(item.count, `${at}.count`, { min: 0, max: 100, integer: true }),
        confidence: assertConfidence(item.confidence, `${at}.confidence`),
      };
    }),
    actionDescriptions: assertArray(document.actionDescriptions ?? [], 'actionDescriptions', 2000).map((item, index) => {
      const at = `actionDescriptions[${index}]`;
      assertObject(item, at);
      return {
        description: assertString(item.description, `${at}.description`, { max: 300 }),
        shotId: assertId(item.shotId, `${at}.shotId`),
        startMs: assertNumber(item.startMs, `${at}.startMs`, { min: 0, max: media.durationMs }),
        endMs: assertNumber(item.endMs, `${at}.endMs`, { min: 0, max: media.durationMs }),
        confidence: assertConfidence(item.confidence, `${at}.confidence`),
      };
    }),
    cameraMovement: assertArray(document.cameraMovement ?? [], 'cameraMovement', 2000).map((item, index) => {
      const at = `cameraMovement[${index}]`;
      assertObject(item, at);
      return {
        shotId: assertId(item.shotId, `${at}.shotId`),
        movement: MOVEMENTS.has(item.movement) ? item.movement : 'unknown',
        confidence: assertConfidence(item.confidence, `${at}.confidence`),
      };
    }),
    audioSummary: document.audioSummary === null || document.audioSummary === undefined
      ? null
      : validateAudioSummary(document.audioSummary),
    evidenceReferences,
    confidence,
    overallSummary: document.overallSummary === null || document.overallSummary === undefined
      ? null
      : assertString(document.overallSummary, 'overallSummary', { max: 1200 }),
    provider: {
      id: provider.id === null || provider.id === undefined ? null : assertString(provider.id, 'provider.id', { max: 64 }),
      modelId: provider.modelId === null || provider.modelId === undefined ? null : assertString(provider.modelId, 'provider.modelId', { max: 128 }),
      external: provider.external === true,
      requestId: provider.requestId === null || provider.requestId === undefined ? null : assertString(provider.requestId, 'provider.requestId', { max: 128 }),
      latencyMs: provider.latencyMs === null || provider.latencyMs === undefined ? null : assertNumber(provider.latencyMs, 'provider.latencyMs', { min: 0, max: 600000 }),
      usage: provider.usage === null || provider.usage === undefined ? null : assertObject(provider.usage, 'provider.usage'),
      error: provider.error === null || provider.error === undefined ? null : assertObject(provider.error, 'provider.error'),
    },
    externalTransfer: {
      enabled: transfer.enabled === true,
      authorized: transfer.authorized === true,
      state: transferState,
      dataTypes: assertArray(transfer.dataTypes ?? [], 'externalTransfer.dataTypes', 16).map((item, index) =>
        assertString(item, `externalTransfer.dataTypes[${index}]`, { max: 64 })),
      keyframeIds: assertArray(transfer.keyframeIds ?? [], 'externalTransfer.keyframeIds', 64).map((item, index) =>
        assertId(item, `externalTransfer.keyframeIds[${index}]`)),
      purpose: transfer.purpose === null || transfer.purpose === undefined ? null : assertString(transfer.purpose, 'externalTransfer.purpose', { max: 300 }),
      bytes,
      occurredAt: transfer.occurredAt === null || transfer.occurredAt === undefined
        ? null
        : assertString(transfer.occurredAt, 'externalTransfer.occurredAt', { max: 40 }),
    },
    createdAt: assertString(document.createdAt, 'createdAt', { max: 40 }),
    updatedAt: assertString(document.updatedAt, 'updatedAt', { max: 40 }),
  };
}

function validateAudioSummary(audio) {
  assertObject(audio, 'audioSummary');
  return {
    hasAudio: audio.hasAudio === true,
    codec: audio.codec === null ? null : assertString(audio.codec, 'audioSummary.codec', { max: 32 }),
    sampleRate: audio.sampleRate === null ? null : assertNumber(audio.sampleRate, 'audioSummary.sampleRate', { min: 1, max: 768000, integer: true }),
    channels: audio.channels === null ? null : assertNumber(audio.channels, 'audioSummary.channels', { min: 1, max: 64, integer: true }),
    meanDbfs: audio.meanDbfs === null ? null : assertNumber(audio.meanDbfs, 'audioSummary.meanDbfs', { min: -120, max: 20 }),
    maxDbfs: audio.maxDbfs === null ? null : assertNumber(audio.maxDbfs, 'audioSummary.maxDbfs', { min: -120, max: 20 }),
    silenceRatio: audio.silenceRatio === null ? null : assertNumber(audio.silenceRatio, 'audioSummary.silenceRatio', { min: 0, max: 1 }),
    asr: audio.asr ?? { status: 'not_run' },
  };
}

/**
 * Validate a model's shot patches against the local shot list.
 *
 * The model may omit a shot (recorded as partial) but may not invent one, move
 * a shot boundary, or create an action outside its shot.
 */
export function validateProviderOutput(raw, localUnderstanding, { allowedShotIds = null } = {}) {
  assertObject(raw, 'provider response');
  const shots = new Map(localUnderstanding.sceneSegments.map((shot) => [shot.shotId, shot]));
  const allowed = allowedShotIds === null ? null : new Set(allowedShotIds);
  const patches = assertArray(raw.segments, 'provider.segments', MAX_SEGMENTS);
  if (patches.length === 0) fail(ERROR_CODES.PROVIDER_INVALID_RESPONSE, 'provider returned no segments');
  const seen = new Set();
  const normalized = patches.map((patch, index) => {
    const at = `provider.segments[${index}]`;
    assertObject(patch, at);
    const shotId = assertId(patch.shotId, `${at}.shotId`);
    const local = shots.get(shotId);
    if (!local) fail(ERROR_CODES.SHOT_NOT_FOUND, `provider invented shotId ${shotId}`);
    if (allowed !== null && !allowed.has(shotId)) {
      fail(ERROR_CODES.PROVIDER_INVALID_RESPONSE, `provider returned shot ${shotId} without visual evidence`);
    }
    if (seen.has(shotId)) fail(ERROR_CODES.PROVIDER_INVALID_RESPONSE, `duplicate provider shotId ${shotId}`);
    seen.add(shotId);
    const scene = assertObject(requireOwn(patch, 'scene', at), `${at}.scene`);
    const camera = assertObject(requireOwn(patch, 'camera', at), `${at}.camera`);
    const creative = assertObject(requireOwn(patch, 'creative', at), `${at}.creative`);
    const description = requireOwn(patch, 'description', at);
    if (description !== null && typeof description !== 'string') {
      fail(ERROR_CODES.SCHEMA_INVALID, `${at}.description must be a string or null`);
    }
    const objects = assertArray(requireOwn(patch, 'objects', at), `${at}.objects`, MAX_ITEMS_PER_SEGMENT).map((object, objectIndex) => {
      const objectAt = `${at}.objects[${objectIndex}]`;
      assertObject(object, objectAt);
      return {
        label: assertString(object.label, `${objectAt}.label`, { max: 120 }),
        count: requireOwn(object, 'count', objectAt) === null
          ? null
          : assertNumber(object.count, `${objectAt}.count`, { min: 0, max: 100, integer: true }),
        confidence: assertConfidence(object.confidence, `${objectAt}.confidence`),
        uncertain: requireOwn(object, 'uncertain', objectAt) === true,
      };
    });
    const actions = assertArray(requireOwn(patch, 'actions', at), `${at}.actions`, MAX_ITEMS_PER_SEGMENT).map((action, actionIndex) => {
      const actionAt = `${at}.actions[${actionIndex}]`;
      assertObject(action, actionAt);
      const startOffsetMs = assertNumber(requireOwn(action, 'startOffsetMs', actionAt), `${actionAt}.startOffsetMs`, {
        min: 0,
        max: local.endMs - local.startMs,
      });
      const endOffsetMs = assertNumber(requireOwn(action, 'endOffsetMs', actionAt), `${actionAt}.endOffsetMs`, {
        min: 0,
        max: local.endMs - local.startMs,
      });
      if (!(startOffsetMs < endOffsetMs)) {
        fail(ERROR_CODES.TIMESTAMP_OUT_OF_RANGE, `${actionAt} offsets must satisfy start < end`);
      }
      return {
        description: assertString(action.description, `${actionAt}.description`, { max: 300 }),
        startMs: local.startMs + startOffsetMs,
        endMs: local.startMs + endOffsetMs,
        confidence: assertConfidence(action.confidence, `${actionAt}.confidence`),
        continuity: requireEnum(action, 'continuity', CONTINUITY, actionAt),
        uncertain: requireOwn(action, 'uncertain', actionAt) === true,
      };
    });
    const flags = assertArray(requireOwn(creative, 'wasteFlags', `${at}.creative`), `${at}.creative.wasteFlags`, 16).map((flag, flagIndex) =>
      assertString(flag, `${at}.creative.wasteFlags[${flagIndex}]`, { max: 64 }));
    const creativeBoolean = (key) => {
      const value = requireOwn(creative, key, `${at}.creative`);
      if (value !== null && typeof value !== 'boolean') {
        fail(ERROR_CODES.SCHEMA_INVALID, `${at}.creative.${key} must be a boolean or null`);
      }
      return value;
    };
    const notes = requireOwn(creative, 'notes', `${at}.creative`);
    if (notes !== null && typeof notes !== 'string') {
      fail(ERROR_CODES.SCHEMA_INVALID, `${at}.creative.notes must be a string or null`);
    }
    return {
      shotId,
      description: description === null ? null : assertString(description, `${at}.description`, { max: MAX_TEXT }),
      scene: {
        setting: requireEnum(scene, 'setting', SETTINGS, `${at}.scene`),
        environment: requireOwn(scene, 'environment', `${at}.scene`) === null
          ? null
          : assertString(scene.environment, `${at}.scene.environment`, { max: 300 }),
        confidence: assertConfidence(requireOwn(scene, 'confidence', `${at}.scene`), `${at}.scene.confidence`),
      },
      objects,
      actions,
      camera: {
        shotSize: requireEnum(camera, 'shotSize', SHOT_SIZES, `${at}.camera`),
        angle: requireEnum(camera, 'angle', ANGLES, `${at}.camera`),
        movement: requireEnum(camera, 'movement', MOVEMENTS, `${at}.camera`),
        stability: requireEnum(camera, 'stability', STABILITY, `${at}.camera`),
        confidence: assertConfidence(requireOwn(camera, 'confidence', `${at}.camera`), `${at}.camera.confidence`),
      },
      creative: {
        suitableForOpening: creativeBoolean('suitableForOpening'),
        containsKeyEvent: creativeBoolean('containsKeyEvent'),
        suitableForEmotion: creativeBoolean('suitableForEmotion'),
        suitableForTransition: creativeBoolean('suitableForTransition'),
        wasteFlags: flags,
        notes: notes === null ? null : assertString(notes, `${at}.creative.notes`, { max: 300 }),
        confidence: assertConfidence(requireOwn(creative, 'confidence', `${at}.creative`), `${at}.creative.confidence`),
      },
      confidence: assertConfidence(patch.confidence, `${at}.confidence`),
    };
  });
  const overall = assertObject(requireOwn(raw, 'overall', 'provider'), 'provider.overall');
  const summary = requireOwn(overall, 'summary', 'provider.overall');
  if (summary !== null && typeof summary !== 'string') {
    fail(ERROR_CODES.SCHEMA_INVALID, 'provider.overall.summary must be a string or null');
  }
  return {
    segments: normalized,
    overall: {
      summary: summary === null ? null : assertString(summary, 'provider.overall.summary', { max: 1200 }),
      confidence: assertConfidence(requireOwn(overall, 'confidence', 'provider.overall'), 'provider.overall.confidence'),
    },
    missingShotIds: localUnderstanding.sceneSegments
      .map((shot) => shot.shotId)
      .filter((shotId) => !seen.has(shotId)),
  };
}
