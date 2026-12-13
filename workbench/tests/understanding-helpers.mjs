import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { workspacePaths } from '../src/workspace.mjs';

export const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(TEST_DIR, '..', '..');
export const FIXTURES = path.join(TEST_DIR, 'fixtures');
export const FFMPEG_ROOT = path.join(REPO_ROOT, '.tools', 'ffmpeg', '9.1');
export const TEST_TMP_ROOT = path.join(REPO_ROOT, '.tools', 'mvp-02.1', 'test-tmp');

export function fixture(name) {
  return path.join(FIXTURES, name);
}

export function sha256File(file) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

export function makeWorkspace({ fixtureName = 'synthetic-3s.mp4', assetId = 'clip-1', projectId = 'p1', sourceName = 'source.mp4' } = {}) {
  fs.mkdirSync(TEST_TMP_ROOT, { recursive: true });
  const root = fs.mkdtempSync(path.join(TEST_TMP_ROOT, 'coframe-understanding-'));
  const paths = workspacePaths(root);
  fs.mkdirSync(path.join(paths.projects, projectId, 'coframe'), { recursive: true });
  fs.mkdirSync(path.join(root, 'media', assetId), { recursive: true });
  const project = {
    schemaVersion: 'CoFrameProject/v15',
    id: projectId,
    title: 'Understanding test project',
    createdAt: '2026-12-13T00:00:00.000Z',
    updatedAt: '2026-12-13T00:00:00.000Z',
  };
  fs.writeFileSync(path.join(paths.projects, projectId, 'project.json'), JSON.stringify(project, null, 2));
  fs.copyFileSync(fixture(fixtureName), path.join(root, 'media', assetId, sourceName));
  return {
    root,
    projectId,
    assetId,
    projectDir: path.join(paths.projects, projectId),
    source: path.join(root, 'media', assetId, sourceName),
  };
}

export function cleanupWorkspace(workspace) {
  fs.rmSync(workspace.root, { recursive: true, force: true, maxRetries: 3 });
}

export function localDocument({ shots = 1 } = {}) {
  const evidenceReferences = [];
  const sceneSegments = [];
  for (let index = 0; index < shots; index += 1) {
    const shotId = `shot-${String(index + 1).padStart(4, '0')}`;
    const startMs = index * 1000;
    const endMs = startMs + 1000;
    const keyframeId = `kf-${shotId}`;
    evidenceReferences.push(
      {
        id: `ev-shot-${shotId}`,
        type: 'local_shot',
        assetId: 'clip-1',
        startMs,
        endMs,
        shotId,
        keyframeId: null,
        source: 'test',
        description: 'test shot',
      },
      {
        id: `ev-keyframe-${shotId}`,
        type: 'local_keyframe',
        assetId: 'clip-1',
        startMs: startMs + 500,
        endMs: startMs + 501,
        shotId,
        keyframeId,
        source: 'keyframes/test.jpg',
        description: 'test keyframe',
      },
    );
    sceneSegments.push({
      shotId,
      startMs,
      endMs,
      keyframe: {
        id: keyframeId,
        relativePath: 'keyframes/test.jpg',
        timeMs: startMs + 500,
        width: 64,
        height: 36,
        bytes: 1329,
        sha256: 'a'.repeat(64),
      },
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
      quality: null,
      semanticSource: 'not_run',
      confidence: 0,
      evidence: [`ev-shot-${shotId}`, `ev-keyframe-${shotId}`],
    });
  }
  return {
    schemaVersion: 'CoFrameClipUnderstanding/v1',
    analysisVersion: 'coframe.understanding/1.0.0',
    projectId: 'p1',
    assetId: 'clip-1',
    sourceHash: 'b'.repeat(64),
    status: 'local_only',
    semanticStatus: 'not_run',
    media: {
      durationMs: shots * 1000,
      width: 64,
      height: 36,
      frameRate: 24,
      hasAudio: false,
      videoCodec: 'h264',
      audioCodec: null,
      rotation: 0,
      fileName: 'source.mp4',
      fileBytes: 1000,
    },
    sceneSegments,
    detectedObjects: [],
    actionDescriptions: [],
    cameraMovement: [],
    audioSummary: { hasAudio: false, codec: null, sampleRate: null, channels: null, meanDbfs: null, maxDbfs: null, silenceRatio: null, asr: { status: 'not_run' } },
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
      dataTypes: [],
      keyframeIds: [],
      purpose: null,
      bytes: 0,
      occurredAt: null,
    },
    createdAt: '2026-12-13T00:00:00.000Z',
    updatedAt: '2026-12-13T00:00:00.000Z',
  };
}

export function providerPayload(shotId = 'shot-0001') {
  return {
    segments: [
      {
        shotId,
        description: 'A person walks across a room.',
        scene: { setting: 'indoor', environment: 'living room', confidence: 0.8 },
        objects: [{ label: 'person', count: 1, confidence: 0.9, uncertain: false }],
        actions: [{
          description: 'walking',
          startOffsetMs: 100,
          endOffsetMs: 800,
          confidence: 0.7,
          continuity: 'continuous',
          uncertain: false,
        }],
        camera: {
          shotSize: 'medium',
          angle: 'eye_level',
          movement: 'handheld',
          stability: 'slight_shake',
          confidence: 0.6,
        },
        creative: {
          suitableForOpening: true,
          containsKeyEvent: true,
          suitableForEmotion: false,
          suitableForTransition: false,
          wasteFlags: [],
          notes: 'opinion only',
          confidence: 0.5,
        },
        confidence: 0.75,
      },
    ],
    overall: { summary: 'A short indoor scene.', confidence: 0.7 },
  };
}
