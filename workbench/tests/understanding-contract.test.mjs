import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createLocalUnderstanding,
  validateProviderOutput,
  validateUnderstanding,
} from '../src/understanding/contracts.mjs';
import { mergeSemanticResult } from '../src/understanding/provider.mjs';
import { localDocument, providerPayload } from './understanding-helpers.mjs';

test('contract: local document validates and preserves unknown semantics', () => {
  const document = validateUnderstanding(localDocument({ shots: 2 }));
  assert.equal(document.schemaVersion, 'CoFrameClipUnderstanding/v1');
  assert.equal(document.sceneSegments.length, 2);
  assert.equal(document.sceneSegments[0].scene.setting, 'unknown');
  assert.equal(document.sceneSegments[0].confidence, 0);
  assert.equal(document.semanticStatus, 'not_run');
});

test('contract: createLocalUnderstanding requires evidence references to exist', () => {
  const base = localDocument();
  assert.throws(() => createLocalUnderstanding({
    projectId: base.projectId,
    assetId: base.assetId,
    sourceHash: base.sourceHash,
    media: base.media,
    segments: base.sceneSegments,
    audioSummary: base.audioSummary,
    evidenceReferences: [],
  }), /missing evidence/);
});

test('contract: provider output may only reference local shots and local time ranges', () => {
  const local = validateUnderstanding(localDocument());
  const good = validateProviderOutput(providerPayload(), local);
  assert.equal(good.segments[0].actions[0].startMs, 100);
  assert.equal(good.segments[0].actions[0].endMs, 800);
  assert.equal(good.missingShotIds.length, 0);

  const invented = providerPayload('shot-9999');
  assert.throws(() => validateProviderOutput(invented, local), /invented shotId/);

  const outside = providerPayload();
  outside.segments[0].actions[0].endOffsetMs = 5000;
  assert.throws(() => validateProviderOutput(outside, local), /startOffsetMs|endOffsetMs|within/);

  const inverted = providerPayload();
  inverted.segments[0].actions[0].startOffsetMs = 800;
  inverted.segments[0].actions[0].endOffsetMs = 100;
  assert.throws(() => validateProviderOutput(inverted, local), /start < end/);
});

test('contract: missing model fields are rejected instead of silently invented', () => {
  const local = validateUnderstanding(localDocument());
  const missingConfidence = providerPayload();
  delete missingConfidence.segments[0].confidence;
  assert.throws(() => validateProviderOutput(missingConfidence, local), /confidence/);

  const missingShot = providerPayload();
  delete missingShot.segments[0].shotId;
  assert.throws(() => validateProviderOutput(missingShot, local), /shotId/);

  assert.throws(() => validateProviderOutput({ segments: [] }, local), /no segments/);
});

test('contract: merge binds every semantic claim to model evidence and local shot time', () => {
  const local = validateUnderstanding(localDocument());
  const validated = validateProviderOutput(providerPayload(), local);
  const merged = validateUnderstanding(mergeSemanticResult(local, validated, {
    providerId: 'openai-compatible',
    modelId: 'test-model',
    requestId: 'req-1',
    latencyMs: 12,
    usage: { total_tokens: 10 },
    outbound: {
      dataTypes: ['keyframes', 'prompt'],
      keyframeIds: ['kf-shot-0001'],
      imageBytes: 1329,
      purpose: 'single_clip_semantic_understanding',
    },
  }));
  assert.equal(merged.status, 'complete');
  assert.equal(merged.semanticStatus, 'complete');
  assert.equal(merged.provider.requestId, 'req-1');
  assert.equal(merged.externalTransfer.bytes, 1329);
  assert.equal(merged.sceneSegments[0].actions[0].startMs >= 0, true);
  assert.equal(merged.sceneSegments[0].actions[0].endMs <= 1000, true);
  const modelEvidence = merged.evidenceReferences.find((ref) => ref.type === 'model_observation' && ref.shotId === 'shot-0001');
  assert.ok(modelEvidence);
  assert.match(modelEvidence.id, /^ev-model-.+-shot-0001$/);
  assert.ok(merged.sceneSegments[0].evidence.includes(modelEvidence.id));
  assert.deepEqual(merged.sceneSegments[0].objects[0].evidence, [modelEvidence.id]);
  assert.equal(merged.sceneSegments[0].creative.notes, 'opinion only');
});

test('contract: partial model response is marked partial, never complete', () => {
  const local = validateUnderstanding(localDocument({ shots: 2 }));
  const validated = validateProviderOutput(providerPayload('shot-0001'), local);
  assert.deepEqual(validated.missingShotIds, ['shot-0002']);
  const merged = validateUnderstanding(mergeSemanticResult(local, validated, {
    providerId: 'openai-compatible',
    modelId: 'test-model',
    requestId: 'req-2',
    latencyMs: 12,
    usage: null,
    outbound: {
      dataTypes: ['keyframes', 'prompt'],
      keyframeIds: ['kf-shot-0001'],
      imageBytes: 100,
      purpose: 'single_clip_semantic_understanding',
    },
  }));
  assert.equal(merged.status, 'partial');
  assert.equal(merged.semanticStatus, 'partial');
  assert.equal(merged.sceneSegments[1].semanticSource, 'not_run');
});

test('contract: invalid keyframe paths and escaped evidence are rejected', () => {
  const badPath = localDocument();
  badPath.sceneSegments[0].keyframe.relativePath = '../escape.jpg';
  assert.throws(() => validateUnderstanding(badPath), /contained relative path/);

  const badEvidence = localDocument();
  badEvidence.sceneSegments[0].evidence.push('ev-unknown');
  assert.throws(() => validateUnderstanding(badEvidence), /missing evidence/);

  const outOfRange = localDocument();
  outOfRange.sceneSegments[0].endMs = 999999;
  assert.throws(() => validateUnderstanding(outOfRange), /within \[0, 1000\]|duration/);
});
