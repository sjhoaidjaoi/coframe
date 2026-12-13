import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {
  assertExternalConsent,
  createExternalProvider,
  loadProviderConfig,
  mergeSemanticResult,
  selectKeyframes,
} from '../src/understanding/provider.mjs';
import { validateProviderOutput, validateUnderstanding } from '../src/understanding/contracts.mjs';
import {
  analysisPaths,
  loadLatestUnderstanding,
  readVerifiedKeyframe,
  resolveVerifiedKeyframe,
  saveUnderstanding,
  understandingRoots,
} from '../src/understanding/store.mjs';
import { analyzeClip } from '../src/understanding/media-analyzer.mjs';
import { analyzeSingleClip } from '../src/understanding/service.mjs';
import { resolveToolPaths } from '../src/understanding/ffmpeg.mjs';
import {
  REPO_ROOT,
  cleanupWorkspace,
  fixture,
  localDocument,
  makeWorkspace,
  providerPayload,
  sha256File,
} from './understanding-helpers.mjs';

const tools = resolveToolPaths({ repoRoot: REPO_ROOT });
const SECRET = 'coframe-safety-test-secret-8d2f';
const HASH = (buffer) => crypto.createHash('sha256').update(buffer).digest('hex');

function baseEnv(overrides = {}) {
  return {
    COFRAME_EXTERNAL_MODEL_ENABLED: 'true',
    COFRAME_MODEL_PROVIDER: 'openai-compatible',
    COFRAME_MODEL_ID: 'mock-vision-model',
    COFRAME_MODEL_BASE_URL: 'http://127.0.0.1:9/v1',
    COFRAME_MODEL_API_KEY: SECRET,
    COFRAME_MODEL_TIMEOUT_MS: '2000',
    COFRAME_MODEL_MAX_RETRIES: '0',
    ...overrides,
  };
}

function providerConfig(overrides = {}) {
  return {
    ...loadProviderConfig({ repoRoot: REPO_ROOT, env: baseEnv() }),
    externalEnabled: true,
    hasApiKey: true,
    ...overrides,
  };
}

function verifiedFrame({ id = 'kf-shot-0001', shotId = 'shot-0001', overrides = {} } = {}) {
  const file = fixture('keyframe.jpg');
  const bytes = fs.readFileSync(file);
  return {
    id,
    shotId,
    file,
    root: REPO_ROOT,
    expectedBytes: bytes.length,
    sha256: HASH(bytes),
    bytes,
    timeMs: 500,
    startMs: 0,
    endMs: 1000,
    ...overrides,
  };
}

const FULL_CONSENT = Object.freeze({
  authorized: true,
  purpose: 'directed safety test',
  dataTypes: ['keyframes', 'prompt'],
});

function payload() {
  return structuredClone(providerPayload());
}

function providerResult(overrides = {}) {
  return {
    providerId: 'mock',
    modelId: 'mock-vision-model',
    requestId: 'mock-request',
    latencyMs: 1,
    usage: null,
    outbound: {
      dataTypes: ['keyframes', 'prompt'],
      keyframeIds: ['kf-shot-0001'],
      shotIds: ['shot-0001'],
      imageBytes: 1,
      purpose: 'single_clip_semantic_understanding',
      ...overrides,
    },
  };
}

function expectInvalid(mutator) {
  const value = payload();
  mutator(value);
  assert.throws(() => validateProviderOutput(value, validateUnderstanding(localDocument())), (error) => (
    error.code === 'SCHEMA_INVALID' || error.code === 'PROVIDER_INVALID_RESPONSE'
  ));
}

function writeMaliciousCache(workspace, mutate) {
  const sourceHash = sha256File(workspace.source);
  const document = localDocument();
  document.sourceHash = sourceHash;
  document.sceneSegments[0].keyframe.bytes = 1;
  mutate(document);
  const paths = analysisPaths(workspace.root, workspace.projectId, workspace.assetId, sourceHash);
  fs.mkdirSync(path.join(paths.directory, 'keyframes'), { recursive: true });
  fs.writeFileSync(paths.analysisFile, JSON.stringify(document, null, 2));
  return { sourceHash, document };
}

function writeIdentityCache(workspace, { mutateDocument, mutateManifest } = {}) {
  const sourceHash = sha256File(workspace.source);
  const document = localDocument();
  document.sourceHash = sourceHash;
  mutateDocument?.(document);
  const roots = understandingRoots(workspace.root, workspace.projectId, workspace.assetId);
  const directory = roots.analysisDir(sourceHash);
  fs.mkdirSync(path.join(directory, 'keyframes'), { recursive: true });
  fs.writeFileSync(roots.analysisFile(sourceHash), JSON.stringify(document, null, 2));
  const manifest = {
    schemaVersion: 'CoFrameClipUnderstanding/v1',
    projectId: workspace.projectId,
    assetId: workspace.assetId,
    sourceHash,
    analysisVersion: document.analysisVersion,
    status: document.status,
    semanticStatus: document.semanticStatus,
    relativePath: `${sourceHash}/analysis.json`,
    updatedAt: document.updatedAt,
  };
  mutateManifest?.(manifest);
  fs.writeFileSync(roots.latestFile, JSON.stringify(manifest, null, 2));
  return { sourceHash, document, roots };
}

// A. Cache and keyframe path safety -------------------------------------------------

test('A01: cached analysis with a traversing keyframe path is not trusted', async () => {
  const workspace = makeWorkspace();
  try {
    writeMaliciousCache(workspace, (document) => {
      document.sceneSegments[0].keyframe.relativePath = '../outside.jpg';
    });
    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    assert.equal(result.cached, false);
    assert.equal(result.document.sceneSegments[0].keyframe.relativePath.startsWith('keyframes/'), true);
    assert.equal(result.document.sceneSegments[0].keyframe.relativePath.includes('..'), false);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A02: a keyframe path outside the understanding directory is rejected', () => {
  const workspace = makeWorkspace();
  try {
    const document = validateUnderstanding(localDocument());
    const segment = document.sceneSegments[0];
    assert.throws(() => resolveVerifiedKeyframe(workspace.root, document, {
      ...segment,
      keyframe: { ...segment.keyframe, relativePath: '../outside.jpg' },
    }, {
      identity: { projectId: document.projectId, assetId: document.assetId, sourceHash: document.sourceHash },
    }), (error) => error.code === 'KEYFRAME_NOT_FOUND');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A03: a symlink to an external JPEG is rejected', (t) => {
  const workspace = makeWorkspace();
  try {
    const outside = path.join(workspace.root, 'outside.jpg');
    fs.copyFileSync(fixture('keyframe.jpg'), outside);
    const document = validateUnderstanding(localDocument());
    document.sourceHash = sha256File(workspace.source);
    const paths = analysisPaths(workspace.root, workspace.projectId, workspace.assetId, document.sourceHash);
    fs.mkdirSync(path.join(paths.directory, 'keyframes'), { recursive: true });
    const file = path.join(paths.directory, 'keyframes', 'test.jpg');
    try {
      fs.symlinkSync(outside, file, 'file');
    } catch (error) {
      t.skip(`symlink creation is unavailable: ${error.code}`);
      return;
    }
    const bytes = fs.readFileSync(outside);
    assert.throws(() => readVerifiedKeyframe({
      root: workspace.root,
      file,
      expectedBytes: bytes.length,
      sha256: HASH(bytes),
    }), (error) => error.code === 'KEYFRAME_NOT_FOUND' || error.code === 'KEYFRAME_INTEGRITY');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A04: a junction to an external directory is rejected', (t) => {
  if (process.platform !== 'win32') {
    t.skip('junction test is Windows-specific');
    return;
  }
  const workspace = makeWorkspace();
  try {
    const outside = path.join(workspace.root, 'outside-dir');
    fs.mkdirSync(outside);
    const document = validateUnderstanding(localDocument());
    document.sourceHash = sha256File(workspace.source);
    const paths = analysisPaths(workspace.root, workspace.projectId, workspace.assetId, document.sourceHash);
    fs.mkdirSync(path.join(paths.directory, 'keyframes'), { recursive: true });
    const file = path.join(paths.directory, 'keyframes', 'test.jpg');
    try {
      fs.symlinkSync(outside, file, 'junction');
    } catch (error) {
      t.skip(`junction creation is unavailable: ${error.code}`);
      return;
    }
    assert.throws(() => readVerifiedKeyframe({
      root: workspace.root,
      file,
      expectedBytes: 1,
      sha256: 'a'.repeat(64),
    }), (error) => error.code === 'KEYFRAME_NOT_FOUND' || error.code === 'KEYFRAME_INTEGRITY');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A05: real size above maxImageBytes is rejected even when document bytes are small', () => {
  const workspace = makeWorkspace();
  try {
    const file = path.join(workspace.root, 'large.jpg');
    fs.writeFileSync(file, Buffer.alloc(64, 0xff));
    assert.throws(() => readVerifiedKeyframe({
      root: workspace.root,
      file,
      expectedBytes: 4,
      sha256: HASH(fs.readFileSync(file)),
    }, { maxBytes: 16 }), (error) => error.code === 'KEYFRAME_TOO_LARGE');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A06: a SHA-256 mismatch between file and document is rejected', () => {
  const workspace = makeWorkspace();
  try {
    const file = path.join(workspace.root, 'changed.jpg');
    fs.writeFileSync(file, Buffer.alloc(16, 0xff));
    assert.throws(() => readVerifiedKeyframe({
      root: workspace.root,
      file,
      expectedBytes: 16,
      sha256: 'b'.repeat(64),
    }), (error) => error.code === 'KEYFRAME_INTEGRITY');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A07: malicious cache cannot send an external JPEG to a provider', async () => {
  const workspace = makeWorkspace();
  try {
    writeMaliciousCache(workspace, (document) => {
      document.sceneSegments[0].keyframe.relativePath = '../outside.jpg';
    });
    const external = path.join(workspace.root, 'outside.jpg');
    fs.writeFileSync(external, Buffer.concat([fs.readFileSync(fixture('keyframe.jpg')), Buffer.from('external-copy')]));
    let fetchCount = 0;
    let receivedPaths = [];
    const sentHashes = [];
    const providerFactory = (config, options) => {
      const provider = createExternalProvider(config, {
        ...options,
        fetchImpl: async (url, init) => {
          fetchCount += 1;
          const body = JSON.parse(init.body);
          for (const item of body.messages[0].content) {
            if (item.type === 'image_url') {
              sentHashes.push(HASH(Buffer.from(item.image_url.url.split(',')[1], 'base64')));
            }
          }
          return new Response(JSON.stringify({
            choices: [{ message: { content: JSON.stringify(providerPayload()) } }],
          }), { status: 200, headers: { 'content-type': 'application/json' } });
        },
      });
      const analyze = provider.analyze.bind(provider);
      return {
        ...provider,
        analyze: async (args) => {
          receivedPaths = args.keyframes.map((frame) => frame.file);
          return analyze(args);
        },
      };
    };
    const result = await analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: FULL_CONSENT,
      providerFactory,
      env: baseEnv(),
      tools,
    });
    assert.equal(fetchCount, 1);
    assert.equal(result.document.semanticStatus, 'complete');
    assert.equal(receivedPaths.length > 0, true);
    for (const file of receivedPaths) {
      assert.equal(path.relative(workspace.root, file).startsWith('..'), false);
    }
    const legalHashes = new Set(result.document.sceneSegments.map((segment) => segment.keyframe.sha256));
    assert.equal(sentHashes.length > 0, true);
    for (const hash of sentHashes) assert.equal(legalHashes.has(hash), true);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A08: a normal cache still hits', async () => {
  const workspace = makeWorkspace();
  try {
    const first = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    assert.equal(first.cached, false);
    const second = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    assert.equal(second.cached, true);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A09: a normal keyframe still reads', async () => {
  const workspace = makeWorkspace();
  try {
    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    const frame = resolveVerifiedKeyframe(workspace.root, result.document, result.document.sceneSegments[0], {
      maxBytes: 2 * 1024 * 1024,
      identity: {
        projectId: result.document.projectId,
        assetId: result.document.assetId,
        sourceHash: result.document.sourceHash,
      },
    });
    assert.equal(Buffer.isBuffer(frame.bytes), true);
    assert.equal(frame.bytes.length, frame.expectedBytes);
  } finally {
    cleanupWorkspace(workspace);
  }
});

// B. Consent and request shape ------------------------------------------------------

test('B01: prompt-only consent is rejected', () => {
  assert.throws(() => assertExternalConsent(providerConfig(), {
    ...FULL_CONSENT,
    dataTypes: ['prompt'],
  }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
});

test('B02: keyframes-only consent is rejected', () => {
  assert.throws(() => assertExternalConsent(providerConfig(), {
    ...FULL_CONSENT,
    dataTypes: ['keyframes'],
  }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
});

test('B03: full consent builds a mock request with images and prompt', async () => {
  const calls = [];
  const provider = createExternalProvider(providerConfig(), {
    env: baseEnv(),
    sleep: async () => {},
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          choices: [{ message: { content: JSON.stringify(providerPayload()) } }],
          usage: {},
        }),
      };
    },
  });
  const result = await provider.analyze({
    local: validateUnderstanding(localDocument()),
    keyframes: [verifiedFrame()],
    signal: new AbortController().signal,
    consent: FULL_CONSENT,
  });
  assert.equal(calls.length, 1);
  assert.equal(result.outbound.dataTypes.length, 2);
  assert.equal(calls[0].options.body.includes('data:image/jpeg;base64,'), true);
  assert.equal(calls[0].options.body.includes('Shot list'), true);
});

test('B04: a provider configuration with an insufficient allowed range is rejected', () => {
  assert.throws(() => assertExternalConsent(providerConfig({ allowedDataTypes: ['prompt'] }), FULL_CONSENT),
    (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
});

test('B05: no fetch happens when consent is missing', async () => {
  let calls = 0;
  const provider = createExternalProvider(providerConfig(), {
    env: baseEnv(),
    sleep: async () => {},
    fetchImpl: async () => { calls += 1; throw new Error('must not be called'); },
  });
  await assert.rejects(provider.analyze({
    local: validateUnderstanding(localDocument()),
    keyframes: [verifiedFrame()],
    signal: new AbortController().signal,
    consent: { ...FULL_CONSENT, dataTypes: ['prompt'] },
  }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
  assert.equal(calls, 0);
});

test('B06: consent fields not present in the actual request are rejected', () => {
  assert.throws(() => assertExternalConsent(providerConfig({ allowedDataTypes: ['keyframes', 'prompt'] }), {
    ...FULL_CONSENT,
    dataTypes: ['keyframes', 'prompt', 'audio'],
  }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
});

test('B07: API key never appears in provider errors', async () => {
  const provider = createExternalProvider(providerConfig(), {
    env: baseEnv(),
    sleep: async () => {},
    fetchImpl: async () => ({
      ok: false,
      status: 401,
      headers: { get: () => null },
      text: async () => `bad ${SECRET}`,
    }),
  });
  await assert.rejects(provider.analyze({
    local: validateUnderstanding(localDocument()),
    keyframes: [verifiedFrame()],
    signal: new AbortController().signal,
    consent: FULL_CONSENT,
  }), (error) => {
    assert.equal(String(error.message).includes(SECRET), false);
    assert.equal(error.message.includes('[REDACTED]'), true);
    return true;
  });
});

test('B08: cancellation after dispatch does not retry', async () => {
  let calls = 0;
  const controller = new AbortController();
  const provider = createExternalProvider(providerConfig({ maxRetries: 2 }), {
    env: baseEnv(),
    sleep: async () => {},
    fetchImpl: async (url, options) => {
      calls += 1;
      return new Promise((resolve, reject) => {
        options.signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })), { once: true });
      });
    },
  });
  const pending = provider.analyze({
    local: validateUnderstanding(localDocument()),
    keyframes: [verifiedFrame()],
    signal: controller.signal,
    consent: FULL_CONSENT,
  });
  setTimeout(() => controller.abort(), 20);
  await assert.rejects(pending, (error) => error.code === 'PROVIDER_CANCELLED');
  assert.equal(calls, 1);
});

test('B09: default external transfer remains disabled', () => {
  const config = loadProviderConfig({ repoRoot: REPO_ROOT, env: {} });
  assert.equal(config.externalEnabled, false);
  assert.throws(() => assertExternalConsent(config, FULL_CONSENT), /disabled/);
});

// C. Strict model semantics ----------------------------------------------------------

test('C01: shotId + confidence only is rejected', () => {
  const value = { segments: [{ shotId: 'shot-0001', confidence: 0.5 }], overall: { summary: null, confidence: 0.5 } };
  assert.throws(() => validateProviderOutput(value, validateUnderstanding(localDocument())), /scene/);
});

test('C02: a missing scene is rejected', () => {
  expectInvalid((value) => { delete value.segments[0].scene; });
});

test('C03: a missing camera is rejected', () => {
  expectInvalid((value) => { delete value.segments[0].camera; });
});

test('C04: missing objects or actions are rejected', () => {
  expectInvalid((value) => { delete value.segments[0].objects; });
  expectInvalid((value) => { delete value.segments[0].actions; });
});

test('C05: an illegal enum value is rejected instead of converted to unknown', () => {
  expectInvalid((value) => { value.segments[0].scene.setting = 'kitchen'; });
});

test('C06: explicit unknown values are accepted', () => {
  const value = payload();
  const segment = value.segments[0];
  segment.description = null;
  segment.scene = { setting: 'unknown', environment: null, confidence: 0 };
  segment.objects = [];
  segment.actions = [];
  segment.camera = {
    shotSize: 'unknown',
    angle: 'unknown',
    movement: 'unknown',
    stability: 'unknown',
    confidence: 0,
  };
  segment.creative = {
    suitableForOpening: null,
    containsKeyEvent: null,
    suitableForEmotion: null,
    suitableForTransition: null,
    wasteFlags: [],
    notes: null,
    confidence: 0,
  };
  value.overall = { summary: null, confidence: 0 };
  const validated = validateProviderOutput(value, validateUnderstanding(localDocument()));
  assert.equal(validated.segments[0].scene.setting, 'unknown');
  assert.equal(validated.segments[0].camera.movement, 'unknown');
  assert.deepEqual(validated.segments[0].objects, []);
});

test('C07: a partial shot response remains partial', () => {
  const local = validateUnderstanding(localDocument({ shots: 2 }));
  const value = providerPayload();
  const validated = validateProviderOutput(value, local);
  const merged = mergeSemanticResult(local, validated, providerResult());
  assert.equal(merged.semanticStatus, 'partial');
  assert.equal(merged.sceneSegments[1].semanticSource, 'not_run');
});

test('C08: a complete response is complete', () => {
  const local = validateUnderstanding(localDocument());
  const merged = mergeSemanticResult(local, validateProviderOutput(payload(), local), providerResult());
  assert.equal(merged.semanticStatus, 'complete');
  assert.equal(merged.sceneSegments[0].semanticSource, 'external_model');
});

test('C09: all-unknown explicit semantics are recorded as uncertain, not invented facts', () => {
  const local = validateUnderstanding(localDocument());
  const value = payload();
  const segment = value.segments[0];
  segment.description = null;
  segment.scene = { setting: 'unknown', environment: null, confidence: 0 };
  segment.objects = [];
  segment.actions = [];
  segment.camera = { shotSize: 'unknown', angle: 'unknown', movement: 'unknown', stability: 'unknown', confidence: 0 };
  segment.creative = {
    suitableForOpening: null,
    containsKeyEvent: null,
    suitableForEmotion: null,
    suitableForTransition: null,
    wasteFlags: [],
    notes: null,
    confidence: 0,
  };
  value.overall = { summary: null, confidence: 0 };
  const merged = mergeSemanticResult(local, validateProviderOutput(value, local), providerResult());
  assert.equal(merged.sceneSegments[0].scene.setting, 'unknown');
  assert.equal(merged.sceneSegments[0].description, null);
  assert.equal(merged.sceneSegments[0].objects.length, 0);
  assert.equal(merged.cameraMovement.length, 0);
});

// D. Evidence-bound shot acceptance -------------------------------------------------

test('D01: a shot without a supplied frame is rejected', () => {
  const local = validateUnderstanding(localDocument({ shots: 2 }));
  const value = providerPayload('shot-0002');
  assert.throws(() => validateProviderOutput(value, local, { allowedShotIds: ['shot-0001'] }), (error) => (
    error.code === 'PROVIDER_INVALID_RESPONSE' && /visual evidence/.test(error.message)
  ));
});

test('D02: unsent shots stay not_run and make the result partial', () => {
  const local = validateUnderstanding(localDocument({ shots: 3 }));
  const validated = validateProviderOutput(providerPayload('shot-0001'), local, { allowedShotIds: ['shot-0001', 'shot-0003'] });
  const merged = mergeSemanticResult(local, validated, providerResult());
  assert.equal(merged.semanticStatus, 'partial');
  assert.equal(merged.sceneSegments[1].semanticSource, 'not_run');
  assert.deepEqual(validated.missingShotIds, ['shot-0002', 'shot-0003']);
});

test('D03: keyframe selection covers the whole clip duration', () => {
  const frames = [0, 1000, 2000, 3000, 4000].map((timeMs, index) => ({
    id: `kf-${index}`,
    shotId: `shot-${index}`,
    timeMs,
  }));
  const selected = selectKeyframes(frames, 3);
  assert.equal(selected.length, 3);
  assert.equal(selected[0].timeMs, 0);
  assert.equal(selected.at(-1).timeMs, 4000);
});

test('D04: keyframe selection is deterministic', () => {
  const frames = [4000, 0, 2000, 1000, 3000].map((timeMs, index) => ({
    id: `kf-${index}`,
    shotId: `shot-${index}`,
    timeMs,
  }));
  assert.deepEqual(selectKeyframes(frames, 3), selectKeyframes(frames, 3));
});

test('D05: maxKeyframes is respected', () => {
  const frames = Array.from({ length: 10 }, (_, index) => ({
    id: `kf-${index}`,
    shotId: `shot-${index}`,
    timeMs: index * 1000,
  }));
  assert.equal(selectKeyframes(frames, 4).length, 4);
  assert.equal(selectKeyframes(frames, 1).length, 1);
});

// E. Transfer audit state -----------------------------------------------------------

function fakeAnalyzer({
  fail = null,
  onDispatch = null,
  outbound = null,
  requestId = 'mock-request',
  raw = providerPayload(),
} = {}) {
  return {
    id: 'openai-compatible',
    modelId: 'mock-vision-model',
    external: true,
    async analyze({ keyframes, onDispatch: dispatch }) {
      dispatch?.({ requestId, dataTypes: ['keyframes', 'prompt'] });
      onDispatch?.();
      if (fail) throw fail;
      return {
        raw,
        requestId,
        latencyMs: 1,
        usage: null,
        stats: { requests: 1, retries: 0, successes: 1, failures: 0 },
        outbound: outbound ?? {
          dataTypes: ['keyframes', 'prompt'],
          keyframeIds: keyframes.map((frame) => frame.id),
          shotIds: keyframes.map((frame) => frame.shotId),
          imageBytes: keyframes.reduce((sum, frame) => sum + frame.expectedBytes, 0),
          purpose: 'single_clip_semantic_understanding',
        },
      };
    },
  };
}

async function runService(workspace, providerFactory) {
  return analyzeSingleClip({
    workspaceRoot: workspace.root,
    projectId: workspace.projectId,
    assetId: workspace.assetId,
    repoRoot: REPO_ROOT,
    requestExternal: true,
    consent: FULL_CONSENT,
    providerFactory,
    env: baseEnv(),
    tools,
  });
}

test('E01: keyframe read failure before dispatch is FAILED_BEFORE_DISPATCH', async () => {
  const workspace = makeWorkspace();
  try {
    const sourceHash = sha256File(workspace.source);
    const document = localDocument();
    document.sourceHash = sourceHash;
    saveUnderstanding(workspace.root, document, {
      projectId: document.projectId,
      assetId: document.assetId,
      sourceHash,
    });
    await assert.rejects(runService(workspace, () => fakeAnalyzer()), (error) => (
      error.code === 'KEYFRAME_NOT_FOUND' || error.code === 'KEYFRAME_INTEGRITY'
    ));
    const loaded = JSON.parse(fs.readFileSync(
      analysisPaths(workspace.root, workspace.projectId, workspace.assetId, sourceHash).analysisFile,
      'utf8',
    ));
    assert.equal(loaded.externalTransfer.state, 'FAILED_BEFORE_DISPATCH');
    assert.equal(loaded.externalTransfer.occurredAt, null);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('E02: consent failure is NOT_STARTED and never dispatches', async () => {
  const workspace = makeWorkspace();
  try {
    await assert.rejects(analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: null,
      providerFactory: () => fakeAnalyzer(),
      env: baseEnv(),
      tools,
    }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED');
    const loaded = JSON.parse(fs.readFileSync(
      analysisPaths(workspace.root, workspace.projectId, workspace.assetId, sha256File(workspace.source)).analysisFile,
      'utf8',
    ));
    assert.equal(loaded.externalTransfer.state, 'NOT_STARTED');
    assert.equal(loaded.externalTransfer.occurredAt, null);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('E03: timeout after dispatch is OUTCOME_UNKNOWN', async () => {
  const workspace = makeWorkspace();
  try {
    const failure = Object.assign(new Error('provider timed out'), { code: 'PROVIDER_TIMEOUT', requestId: 'req-timeout' });
    await assert.rejects(runService(workspace, () => fakeAnalyzer({ fail: failure })), (error) => (
      error.code === 'PROVIDER_TIMEOUT'
    ));
    const loaded = JSON.parse(fs.readFileSync(
      analysisPaths(workspace.root, workspace.projectId, workspace.assetId, sha256File(workspace.source)).analysisFile,
      'utf8',
    ));
    assert.equal(loaded.externalTransfer.state, 'OUTCOME_UNKNOWN');
    assert.equal(loaded.externalTransfer.occurredAt !== null, true);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('E04: a successful response records RESPONSE_RECEIVED', async () => {
  const workspace = makeWorkspace();
  try {
    const result = await runService(workspace, () => fakeAnalyzer());
    assert.equal(result.document.externalTransfer.state, 'RESPONSE_RECEIVED');
    assert.equal(result.document.semanticStatus, 'complete');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('E05: cancellation does not fabricate a successful transfer state', async () => {
  const workspace = makeWorkspace();
  try {
    const failure = Object.assign(new Error('provider cancelled'), { name: 'AbortError', code: 'PROVIDER_CANCELLED' });
    await assert.rejects(runService(workspace, () => fakeAnalyzer({ fail: failure })), (error) => (
      error.code === 'PROVIDER_CANCELLED'
    ));
    const loaded = JSON.parse(fs.readFileSync(
      analysisPaths(workspace.root, workspace.projectId, workspace.assetId, sha256File(workspace.source)).analysisFile,
      'utf8',
    ));
    assert.notEqual(loaded.externalTransfer.state, 'RESPONSE_RECEIVED');
    assert.notEqual(loaded.status, 'complete');
  } finally {
    cleanupWorkspace(workspace);
  }
});

// R2 A. Cache identity binding -------------------------------------------------------

test('A10: a cached document from another project is rejected', async () => {
  const workspace = makeWorkspace();
  try {
    writeIdentityCache(workspace, {
      mutateDocument: (document) => {
        document.projectId = 'other-project';
      },
    });
    await assert.rejects(analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    }), (error) => error.code === 'STORE_IDENTITY_MISMATCH');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A11: a cached document for another asset is rejected', async () => {
  const workspace = makeWorkspace();
  try {
    writeIdentityCache(workspace, {
      mutateDocument: (document) => {
        document.assetId = 'other-asset';
      },
    });
    await assert.rejects(analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    }), (error) => error.code === 'STORE_IDENTITY_MISMATCH');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A12: a manifest for another project or asset is rejected', async () => {
  const workspace = makeWorkspace();
  try {
    writeIdentityCache(workspace, {
      mutateManifest: (manifest) => {
        manifest.projectId = 'other-project';
        manifest.assetId = 'other-asset';
      },
    });
    await assert.rejects(analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    }), (error) => error.code === 'STORE_IDENTITY_MISMATCH');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A13: a cross-project cache causes zero provider fetches', async () => {
  const workspace = makeWorkspace();
  try {
    writeIdentityCache(workspace, {
      mutateDocument: (document) => {
        document.projectId = 'other-project';
      },
    });
    let providerCalls = 0;
    await assert.rejects(runService(workspace, () => {
      providerCalls += 1;
      return fakeAnalyzer();
    }), (error) => error.code === 'STORE_IDENTITY_MISMATCH');
    assert.equal(providerCalls, 0);
    assert.equal(fs.existsSync(path.join(workspace.root, 'projects', 'other-project')), false);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A14: a cross-asset cache causes zero provider fetches', async () => {
  const workspace = makeWorkspace();
  try {
    writeIdentityCache(workspace, {
      mutateDocument: (document) => {
        document.assetId = 'other-asset';
      },
    });
    let providerCalls = 0;
    await assert.rejects(runService(workspace, () => {
      providerCalls += 1;
      return fakeAnalyzer();
    }), (error) => error.code === 'STORE_IDENTITY_MISMATCH');
    assert.equal(providerCalls, 0);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('A15: normal cache and normal external request remain unaffected', async () => {
  const workspace = makeWorkspace();
  try {
    await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    let fetchCount = 0;
    const providerFactory = (config, options) => createExternalProvider(config, {
      ...options,
      fetchImpl: async () => {
        fetchCount += 1;
        return new Response(JSON.stringify({
          choices: [{ message: { content: JSON.stringify(providerPayload()) } }],
        }), { status: 200, headers: { 'content-type': 'application/json' } });
      },
    });
    const result = await runService(workspace, providerFactory);
    assert.equal(fetchCount, 1);
    assert.equal(result.cached, true);
    assert.equal(result.document.semanticStatus, 'complete');
  } finally {
    cleanupWorkspace(workspace);
  }
});

// R2 B. Repeated semantic analysis ---------------------------------------------------

function payloadForShots(shotIds) {
  const base = providerPayload();
  return {
    ...base,
    segments: shotIds.map((shotId) => ({ ...structuredClone(base.segments[0]), shotId })),
  };
}

test('B10: the same clip can be semantically analyzed twice', async () => {
  const workspace = makeWorkspace();
  try {
    const first = await runService(workspace, () => fakeAnalyzer({ requestId: 'request-one' }));
    const second = await runService(workspace, () => fakeAnalyzer({ requestId: 'request-two' }));
    assert.equal(first.document.semanticStatus, 'complete');
    assert.equal(second.document.semanticStatus, 'complete');
    assert.equal(new Set(second.document.evidenceReferences.map((ref) => ref.id)).size, second.document.evidenceReferences.length);
    assert.equal(new Set(second.document.sceneSegments[0].evidence).size, second.document.sceneSegments[0].evidence.length);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('B11: repeated merge does not create duplicate model evidence ids', () => {
  const local = validateUnderstanding(localDocument());
  const validated = validateProviderOutput(payload(), local, { allowedShotIds: ['shot-0001'] });
  const first = validateUnderstanding(mergeSemanticResult(local, validated, providerResult()));
  const second = validateUnderstanding(mergeSemanticResult(first, validated, providerResult()));
  assert.equal(new Set(second.evidenceReferences.map((ref) => ref.id)).size, second.evidenceReferences.length);
  assert.equal(new Set(second.sceneSegments[0].evidence).size, second.sceneSegments[0].evidence.length);
  assert.equal(second.evidenceReferences.filter((ref) => ref.type === 'model_observation').length, 1);
});

test('B12: a second partial analysis clears stale model semantics for unsent shots', () => {
  const local = validateUnderstanding(localDocument({ shots: 3 }));
  const allShotIds = local.sceneSegments.map((segment) => segment.shotId);
  const full = validateProviderOutput(payloadForShots(allShotIds), local, { allowedShotIds: allShotIds });
  const first = validateUnderstanding(mergeSemanticResult(local, full, providerResult({
    shotIds: allShotIds,
    keyframeIds: local.sceneSegments.map((segment) => segment.keyframe.id),
  })));
  assert.equal(first.semanticStatus, 'complete');
  const partial = validateProviderOutput(payloadForShots(['shot-0001']), first, { allowedShotIds: ['shot-0001'] });
  const second = validateUnderstanding(mergeSemanticResult(first, partial, providerResult({ requestId: 'partial-two' })));
  assert.equal(second.semanticStatus, 'partial');
  assert.equal(second.sceneSegments[1].semanticSource, 'not_run');
  assert.equal(second.sceneSegments[1].description, null);
  assert.deepEqual(second.sceneSegments[1].objects, []);
  const types = new Map(second.evidenceReferences.map((ref) => [ref.id, ref.type]));
  for (const id of second.sceneSegments[1].evidence) assert.notEqual(types.get(id), 'model_observation');
  assert.equal(second.sceneSegments[0].semanticSource, 'external_model');
});

test('B13: a second provider failure preserves local analysis and timeline', async () => {
  const workspace = makeWorkspace();
  try {
    const first = await runService(workspace, () => fakeAnalyzer({ requestId: 'request-ok' }));
    const timeline = path.join(workspace.projectDir, 'coframe', 'timeline.json');
    fs.mkdirSync(path.dirname(timeline), { recursive: true });
    fs.writeFileSync(timeline, JSON.stringify({ schemaVersion: 'CoFrameTimeline/v1', revision: 7 }));
    const timelineHash = sha256File(timeline);
    const failing = {
      id: 'openai-compatible',
      modelId: 'mock-vision-model',
      external: true,
      async analyze() {
        throw Object.assign(new Error('mock provider unavailable'), { code: 'PROVIDER_UNAVAILABLE' });
      },
    };
    await assert.rejects(runService(workspace, () => failing), (error) => error.code === 'PROVIDER_UNAVAILABLE');
    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId).document;
    assert.equal(loaded.sceneSegments[0].description, first.document.sceneSegments[0].description);
    assert.equal(loaded.semanticStatus, 'failed');
    assert.equal(sha256File(timeline), timelineHash);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('B14: a saved and reopened project can be analyzed again', async () => {
  const workspace = makeWorkspace();
  try {
    await runService(workspace, () => fakeAnalyzer({ requestId: 'request-save' }));
    const reopened = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(reopened.document.semanticStatus, 'complete');
    const again = await runService(workspace, () => fakeAnalyzer({ requestId: 'request-reopen' }));
    assert.equal(again.document.semanticStatus, 'complete');
  } finally {
    cleanupWorkspace(workspace);
  }
});
