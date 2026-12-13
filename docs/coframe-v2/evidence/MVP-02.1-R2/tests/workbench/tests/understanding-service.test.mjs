import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { analyzeSingleClip } from '../src/understanding/service.mjs';
import { loadLatestUnderstanding, readJob } from '../src/understanding/store.mjs';
import { resolveToolPaths } from '../src/understanding/ffmpeg.mjs';
import {
  REPO_ROOT,
  cleanupWorkspace,
  makeWorkspace,
  providerPayload,
  sha256File,
} from './understanding-helpers.mjs';

const tools = resolveToolPaths({ repoRoot: REPO_ROOT });

function env(overrides = {}) {
  return {
    COFRAME_EXTERNAL_MODEL_ENABLED: 'true',
    COFRAME_MODEL_ID: 'fake-vision-model',
    COFRAME_MODEL_BASE_URL: 'http://127.0.0.1:9/v1',
    COFRAME_MODEL_API_KEY: 'fake-key-not-used',
    COFRAME_MODEL_TIMEOUT_MS: '2000',
    COFRAME_MODEL_MAX_RETRIES: '0',
    ...overrides,
  };
}

function fakeProvider({ fail = null, payload = providerPayload() } = {}) {
  return {
    id: 'openai-compatible',
    modelId: 'fake-vision-model',
    external: true,
    async analyze({ local, keyframes }) {
      if (fail) throw fail;
      return {
        raw: payload,
        requestId: 'fake-request-1',
        latencyMs: 5,
        usage: { total_tokens: 30 },
        stats: { requests: 1, retries: 0, successes: 1, failures: 0 },
        outbound: {
          dataTypes: ['keyframes', 'prompt'],
          keyframeIds: keyframes.map((frame) => frame.id),
          keyframeCount: keyframes.length,
          imageBytes: keyframes.reduce((sum, frame) => sum + frame.expectedBytes, 0),
          purpose: 'single_clip_semantic_understanding',
        },
        local: local.assetId,
      };
    },
  };
}

test('service: local-only run never calls an external provider', async () => {
  const workspace = makeWorkspace();
  const sentinel = path.join(workspace.projectDir, 'coframe', 'edit-state.json');
  fs.writeFileSync(sentinel, '{"sentinel":true}');
  try {
    const result = await analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: false,
      providerFactory: () => { throw new Error('provider must not be constructed'); },
      env: env(),
      tools,
    });
    assert.equal(result.semantic.status, 'not_run');
    assert.equal(result.document.semanticStatus, 'not_run');
    assert.equal(fs.readFileSync(sentinel, 'utf8'), '{"sentinel":true}');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('service: externally-authorized run persists a complete, evidence-bound result', async () => {
  const workspace = makeWorkspace();
  try {
    const result = await analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: { authorized: true, purpose: 'unit test semantic analysis', dataTypes: ['keyframes', 'prompt'] },
      providerFactory: () => fakeProvider(),
      env: env(),
      tools,
    });
    assert.equal(result.document.semanticStatus, 'complete');
    assert.equal(result.document.provider.modelId, 'fake-vision-model');
    assert.equal(result.document.externalTransfer.enabled, true);
    assert.equal(result.document.externalTransfer.authorized, true);
    assert.equal(result.document.externalTransfer.dataTypes.includes('keyframes'), true);
    assert.equal(result.semantic.status, 'complete');
    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(loaded.document.overallSummary, 'A short indoor scene.');
    assert.equal(loaded.document.sceneSegments[0].objects[0].label, 'person');
    const modelEvidence = loaded.document.evidenceReferences.find((ref) => ref.type === 'model_observation' && ref.shotId === loaded.document.sceneSegments[0].shotId);
    assert.ok(modelEvidence);
    assert.ok(loaded.document.sceneSegments[0].evidence.includes(modelEvidence.id));

    const cached = await analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: false,
      providerFactory: () => { throw new Error('provider must not be constructed'); },
      env: env(),
      tools,
    });
    assert.equal(cached.semantic.status, 'complete');
    assert.equal(cached.semantic.reason, 'existing_analysis');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('service: missing consent fails closed, keeps local analysis and records no transfer', async () => {
  const workspace = makeWorkspace();
  try {
    await assert.rejects(analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: null,
      providerFactory: () => fakeProvider(),
      env: env(),
      tools,
    }), (error) => error.code === 'EXTERNAL_CONSENT_REQUIRED' && error.localAnalysisSaved === true);

    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(loaded.document.semanticStatus, 'failed');
    assert.equal(loaded.document.externalTransfer.enabled, false);
    assert.equal(loaded.document.externalTransfer.authorized, false);
    assert.equal(loaded.document.sceneSegments.length, 1);
    assert.equal(readJob(workspace.root, workspace.projectId, workspace.assetId).status, 'failed');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('service: provider failure preserves local result and records the attempted transfer', async () => {
  const workspace = makeWorkspace();
  try {
    const failure = Object.assign(new Error('provider timed out'), { code: 'PROVIDER_TIMEOUT', requestId: 'req-failed' });
    await assert.rejects(analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: { authorized: true, purpose: 'failure path test', dataTypes: ['keyframes', 'prompt'] },
      providerFactory: () => fakeProvider({ fail: failure }),
      env: env(),
      tools,
    }), (error) => error.code === 'PROVIDER_TIMEOUT' && error.localAnalysisSaved === true);

    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(loaded.document.semanticStatus, 'failed');
    assert.equal(loaded.document.status, 'partial');
    assert.equal(loaded.document.provider.error.code, 'PROVIDER_TIMEOUT');
    assert.equal(loaded.document.externalTransfer.enabled, true);
    assert.equal(loaded.document.externalTransfer.authorized, true);
    assert.equal(loaded.document.externalTransfer.keyframeIds.length, 1);
    assert.equal(loaded.document.sceneSegments.length, 1);
    assert.equal(loaded.document.sceneSegments[0].description, null);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('service: external gate disabled is a typed failure and never constructs a provider', async () => {
  const workspace = makeWorkspace();
  try {
    await assert.rejects(analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: true,
      consent: { authorized: true, purpose: 'disabled test', dataTypes: ['keyframes', 'prompt'] },
      providerFactory: () => { throw new Error('must not construct'); },
      env: env({ COFRAME_EXTERNAL_MODEL_ENABLED: 'false' }),
      tools,
    }), (error) => error.code === 'EXTERNAL_MODEL_DISABLED');
    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(loaded.document.externalTransfer.enabled, false);
    assert.equal(loaded.document.semanticStatus, 'failed');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('service: corrupt source records a failed job and does not touch project state', async () => {
  const workspace = makeWorkspace();
  const stateFile = path.join(workspace.projectDir, 'coframe', 'edit-state.json');
  fs.writeFileSync(stateFile, '{"timeline":"unchanged"}');
  const before = sha256File(stateFile);
  try {
    fs.writeFileSync(workspace.source, 'not a video');
    await assert.rejects(analyzeSingleClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      requestExternal: false,
      env: env(),
      tools,
    }));
    const job = readJob(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(job.status, 'failed');
    assert.ok(job.errorCode);
    assert.equal(sha256File(stateFile), before);
    assert.equal(fs.readFileSync(stateFile, 'utf8'), '{"timeline":"unchanged"}');
  } finally {
    cleanupWorkspace(workspace);
  }
});
