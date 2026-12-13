import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { analyzeSingleClip } from '../src/understanding/service.mjs';
import {
  loadLatestUnderstanding,
  resolveKeyframeFile,
  saveUnderstanding,
} from '../src/understanding/store.mjs';
import { createUnderstandingServer } from '../src/understanding/server.mjs';
import { resolveToolPaths } from '../src/understanding/ffmpeg.mjs';
import {
  REPO_ROOT,
  cleanupWorkspace,
  localDocument,
  makeWorkspace,
  sha256File,
} from './understanding-helpers.mjs';
import { validateUnderstanding } from '../src/understanding/contracts.mjs';

const tools = resolveToolPaths({ repoRoot: REPO_ROOT });
const env = { COFRAME_EXTERNAL_MODEL_ENABLED: 'false' };

async function analyze(workspace) {
  return analyzeSingleClip({
    workspaceRoot: workspace.root,
    projectId: workspace.projectId,
    assetId: workspace.assetId,
    repoRoot: REPO_ROOT,
    requestExternal: false,
    env,
    tools,
  });
}

test('store: save and reload preserve analysis and leave edit state untouched', async () => {
  const workspace = makeWorkspace();
  const stateFile = path.join(workspace.projectDir, 'coframe', 'edit-state.json');
  const timelineFile = path.join(workspace.projectDir, 'coframe', 'timeline.json');
  fs.writeFileSync(stateFile, '{"editState":"do-not-touch"}');
  fs.writeFileSync(timelineFile, '{"schemaVersion":"CoFrameTimeline/v1"}');
  const stateHash = sha256File(stateFile);
  const timelineHash = sha256File(timelineFile);
  const sourceHash = sha256File(workspace.source);
  try {
    const result = await analyze(workspace);
    const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
    assert.equal(loaded.document.sourceHash, sourceHash);
    assert.equal(loaded.document.assetId, workspace.assetId);
    assert.equal(loaded.stale, false);
    assert.equal(loaded.document.sceneSegments.length, result.document.sceneSegments.length);
    assert.equal(sha256File(workspace.source), sourceHash);
    assert.equal(sha256File(stateFile), stateHash);
    assert.equal(sha256File(timelineFile), timelineHash);
    assert.equal(fs.readFileSync(stateFile, 'utf8'), '{"editState":"do-not-touch"}');
    assert.equal(fs.readFileSync(timelineFile, 'utf8'), '{"schemaVersion":"CoFrameTimeline/v1"}');
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('store: a corrupt manifest fails closed instead of pretending there is no analysis', () => {
  const workspace = makeWorkspace();
  try {
    const doc = validateUnderstanding(localDocument());
    saveUnderstanding(workspace.root, doc, {
      projectId: doc.projectId,
      assetId: doc.assetId,
      sourceHash: doc.sourceHash,
    });
    const latest = path.join(
      workspace.root,
      'projects',
      workspace.projectId,
      'coframe',
      'understanding',
      workspace.assetId,
      'latest.json',
    );
    fs.writeFileSync(latest, '{bad json');
    assert.throws(
      () => loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId),
      (error) => error.code === 'STORE_READ_FAILED',
    );
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('store: keyframe resolution rejects traversal and absolute paths', () => {
  const workspace = makeWorkspace();
  try {
    const hash = sha256File(workspace.source);
    assert.throws(
      () => resolveKeyframeFile(workspace.root, workspace.projectId, workspace.assetId, hash, '../../../project.json'),
      (error) => error.code === 'KEYFRAME_NOT_FOUND',
    );
    assert.throws(
      () => resolveKeyframeFile(workspace.root, workspace.projectId, workspace.assetId, hash, path.resolve(workspace.root, 'project.json')),
      (error) => error.code === 'KEYFRAME_NOT_FOUND',
    );
  } finally {
    cleanupWorkspace(workspace);
  }
});

test('server: read-only UI/API exposes analysis and keyframe, rejects mutation and traversal', async () => {
  const workspace = makeWorkspace();
  await analyze(workspace);
  const loaded = loadLatestUnderstanding(workspace.root, workspace.projectId, workspace.assetId);
  const server = createUnderstandingServer({
    workspaceRoot: workspace.root,
    repoRoot: REPO_ROOT,
    defaultProjectId: workspace.projectId,
    env,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const root = await fetch(`${base}/`);
    assert.equal(root.status, 200);
    assert.match(await root.text(), /CoFrame/);
    assert.match(root.headers.get('content-security-policy') ?? '', /default-src 'self'/);

    const config = await fetch(`${base}/api/config`).then((response) => response.json());
    assert.equal(config.provider.enabled, false);
    assert.equal(config.defaultProjectId, workspace.projectId);

    const analysis = await fetch(`${base}/api/understanding?project=${workspace.projectId}&asset=${workspace.assetId}&verify=1`);
    assert.equal(analysis.status, 200);
    const body = await analysis.json();
    assert.equal(body.stale, false);
    assert.equal(body.analysis.assetId, workspace.assetId);
    assert.equal(body.analysis.sceneSegments.length, 1);

    const keyframePath = loaded.document.sceneSegments[0].keyframe.relativePath;
    const image = await fetch(`${base}/api/keyframe?project=${workspace.projectId}&asset=${workspace.assetId}&hash=${loaded.document.sourceHash}&path=${encodeURIComponent(keyframePath)}`);
    assert.equal(image.status, 200);
    assert.equal(image.headers.get('content-type'), 'image/jpeg');
    assert.equal((await image.arrayBuffer()).byteLength, loaded.document.sceneSegments[0].keyframe.bytes);

    const traversal = await fetch(`${base}/api/keyframe?project=${workspace.projectId}&asset=${workspace.assetId}&hash=${loaded.document.sourceHash}&path=../../../project.json`);
    assert.equal(traversal.status, 404);

    const post = await fetch(`${base}/api/understanding`, { method: 'POST', body: '{}' });
    assert.equal(post.status, 405);

    const upload = await fetch(`${base}/api/upload`, { method: 'POST', body: '{}' });
    assert.equal(upload.status, 405);
  } finally {
    server.closeAllConnections?.();
    await new Promise((resolve) => server.close(resolve));
    cleanupWorkspace(workspace);
  }
});
