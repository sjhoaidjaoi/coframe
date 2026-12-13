import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  analyzeClip,
  resolveMediaSource,
} from '../src/understanding/media-analyzer.mjs';
import { resolveToolPaths } from '../src/understanding/ffmpeg.mjs';
import { verifyUnderstandingFreshness } from '../src/understanding/store.mjs';
import {
  REPO_ROOT,
  cleanupWorkspace,
  makeWorkspace,
  sha256File,
} from './understanding-helpers.mjs';

const tools = resolveToolPaths({ repoRoot: REPO_ROOT });

test('local: real MP4 yields hash, media, shot, keyframe, quality and audio', async () => {
  const workspace = makeWorkspace();
  const before = sha256File(workspace.source);
  try {
    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    const document = result.document;
    assert.equal(document.schemaVersion, 'CoFrameClipUnderstanding/v1');
    assert.equal(document.status, 'local_only');
    assert.equal(document.semanticStatus, 'not_run');
    assert.equal(document.sourceHash, before);
    assert.equal(document.media.durationMs >= 2900 && document.media.durationMs <= 3100, true);
    assert.equal(document.media.width, 320);
    assert.equal(document.media.height, 180);
    assert.equal(document.media.frameRate >= 23 && document.media.frameRate <= 25, true);
    assert.equal(document.media.hasAudio, true);
    assert.equal(document.sceneSegments.length, 1);
    assert.equal(document.sceneSegments[0].startMs, 0);
    assert.equal(document.sceneSegments[0].endMs, document.media.durationMs);
    assert.equal(document.sceneSegments[0].quality.score >= 0, true);
    assert.equal(document.audioSummary.hasAudio, true);
    assert.equal(document.audioSummary.asr.status, 'not_run');
    assert.equal(document.evidenceReferences.length >= 3, true);
    assert.equal(sha256File(workspace.source), before, 'source video must never be modified');

    const frameFile = path.join(
      workspace.root,
      'projects',
      workspace.projectId,
      'coframe',
      'understanding',
      workspace.assetId,
      document.sourceHash,
      document.sceneSegments[0].keyframe.relativePath,
    );
    assert.equal(fs.existsSync(frameFile), true);
    assert.equal(fs.readFileSync(frameFile)[0], 0xff);
    assert.equal(fs.readFileSync(frameFile)[1], 0xd8);

    const cached = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    assert.equal(cached.cached, true);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('local: no-audio, portrait and different frame rate are supported', async () => {
  for (const fixtureName of ['silent-2s.mp4', 'portrait-2s.mp4']) {
    const workspace = makeWorkspace({ fixtureName });
    try {
      const result = await analyzeClip({
        workspaceRoot: workspace.root,
        projectId: workspace.projectId,
        assetId: workspace.assetId,
        repoRoot: REPO_ROOT,
        tools,
      });
      assert.equal(result.document.media.hasAudio, false);
      assert.equal(result.document.audioSummary.hasAudio, false);
      assert.equal(result.document.sceneSegments.length >= 1, true);
      if (fixtureName === 'portrait-2s.mp4') {
        assert.equal(result.document.media.width, 180);
        assert.equal(result.document.media.height, 320);
      }
    } finally {
      cleanupWorkspace(workspace);
    }
  }
});

test('local: 1080p keyframe records its real scaled JPEG dimensions', async () => {
  const workspace = makeWorkspace({ fixtureName: 'fullhd-1s.mp4' });
  try {
    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    assert.equal(result.document.media.width, 1920);
    assert.equal(result.document.media.height, 1080);
    assert.equal(result.document.sceneSegments[0].keyframe.width, 960);
    assert.equal(result.document.sceneSegments[0].keyframe.height, 540);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('local: real scene cuts become multiple bounded shots', async () => {
  const workspace = makeWorkspace({ fixtureName: 'cuts-3s.mp4' });
  try {
    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    const shots = result.document.sceneSegments;
    assert.equal(shots.length >= 3, true, `expected >=3 shots, got ${shots.length}`);
    assert.equal(shots[0].startMs, 0);
    assert.equal(shots.at(-1).endMs, result.document.media.durationMs);
    for (const shot of shots) {
      assert.equal(shot.startMs < shot.endMs, true);
      assert.equal(shot.endMs <= result.document.media.durationMs, true);
    }
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('local: corrupt and empty files fail with typed errors, not fabricated data', async () => {
  const corrupt = makeWorkspace();
  const empty = makeWorkspace();
  try {
    fs.writeFileSync(corrupt.source, 'this is not an mp4 at all');
    await assert.rejects(analyzeClip({
      workspaceRoot: corrupt.root,
      projectId: corrupt.projectId,
      assetId: corrupt.assetId,
      repoRoot: REPO_ROOT,
      tools,
    }), (error) => ['MEDIA_PROBE_FAILED', 'MEDIA_CORRUPT', 'FFMPEG_FAILED'].includes(error.code));

    fs.writeFileSync(empty.source, '');
    assert.throws(() => resolveMediaSource(empty.root, empty.projectId, empty.assetId), (error) => error.code === 'MEDIA_EMPTY');
  } finally {
    cleanupWorkspace(corrupt);
    cleanupWorkspace(empty);
  }
});

test('local: cancellation and changed source hash are observable', async () => {
  const workspace = makeWorkspace();
  try {
    const controller = new AbortController();
    controller.abort();
    await assert.rejects(analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      signal: controller.signal,
      tools,
    }), (error) => error.name === 'AbortError' || error.code === 'ABORT_ERR');

    const result = await analyzeClip({
      workspaceRoot: workspace.root,
      projectId: workspace.projectId,
      assetId: workspace.assetId,
      repoRoot: REPO_ROOT,
      tools,
    });
    const fresh = verifyUnderstandingFreshness(
      workspace.root,
      workspace.projectId,
      workspace.assetId,
      workspace.source,
    );
    assert.equal(fresh.stale, false);

    fs.copyFileSync(path.join(REPO_ROOT, 'workbench', 'tests', 'fixtures', 'cuts-3s.mp4'), workspace.source);
    const stale = verifyUnderstandingFreshness(
      workspace.root,
      workspace.projectId,
      workspace.assetId,
      workspace.source,
    );
    assert.equal(stale.stale, true);
    assert.equal(stale.staleReason, 'source_hash_changed');
    assert.notEqual(stale.actualHash, result.document.sourceHash);
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('local: missing media is a typed error', () => {
  const workspace = makeWorkspace();
  try {
    fs.rmSync(workspace.source, { force: true });
    assert.throws(() => resolveMediaSource(workspace.root, workspace.projectId, workspace.assetId), (error) => error.code === 'MEDIA_NOT_FOUND');
  } finally {
    cleanupWorkspace(workspace);
  }
});
