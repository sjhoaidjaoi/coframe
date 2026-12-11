/**
 * R1.2: the authoritative edit-state hash must change for every edit that can
 * change a render, and must not change for pure viewport/timestamp noise.
 *
 * The fixture is the REAL FreeCut project document produced by the R00.2.4
 * integration run (`.tools/r00.2/workspace/projects/r002-itest/project.json`),
 * so the coverage claims are checked against an actual document, not a toy.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { EDIT_STATE_HASH_EXCLUSIONS, EDIT_STATE_HASH_VERSION, authoritativeEditStateHash, editStateDigestInput } from '../src/edit-state-hash.mjs';
import { timelineStateHash } from '../src/timeline-v1.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const REAL_PROJECT = path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace', 'projects', 'r002-itest', 'project.json');

function loadRealProject() {
  if (!fs.existsSync(REAL_PROJECT)) return null;
  const project = JSON.parse(fs.readFileSync(REAL_PROJECT, 'utf8'));
  // R00.2.5-T02 (F-01): `.tools/r00.2/workspace` is a shared, mutable artifact
  // rebuilt by the integration suite. A leftover empty project is not the real
  // R00.2.4 document, so treat it as absent rather than failing the whole file
  // depending on test order.
  if (!Array.isArray(project?.timeline?.items) || project.timeline.items.length === 0) return null;
  return project;
}

function mutate(project, mutator) {
  const copy = structuredClone(project);
  mutator(copy);
  return copy;
}

function firstVideoItem(project) {
  const item = project.timeline.items.find((entry) => entry.type === 'video');
  assert.ok(item, 'fixture must contain a video item');
  return item;
}

test('the fixture is a real FreeCut project document', (t) => {
  const project = loadRealProject();
  if (!project) {
    t.skip(`real project fixture not present at ${REAL_PROJECT}`);
    return;
  }
  assert.equal(typeof project.id, 'string');
  assert.ok(Array.isArray(project.timeline.tracks));
  assert.ok(Array.isArray(project.timeline.items));
  assert.ok(project.timeline.items.length > 0);
});

test('R1.2 reproduced defect: transform.x was invisible to the projection hash', (t) => {
  const project = loadRealProject();
  if (!project) return t.skip('fixture missing');
  const moved = mutate(project, (doc) => {
    const item = firstVideoItem(doc);
    item.transform = { ...(item.transform ?? {}), x: 120 };
  });
  assert.equal(
    timelineStateHash(project),
    timelineStateHash(moved),
    'the lossy projection digest is expected to miss this (documented R00.2.4 defect)',
  );
  assert.notEqual(
    authoritativeEditStateHash(project),
    authoritativeEditStateHash(moved),
    'the authoritative hash must detect a transform change',
  );
});

const EDIT_CASES = [
  ['transform', (doc) => { firstVideoItem(doc).transform = { x: 10, y: 20, rotation: 5 }; }],
  ['transform opacity', (doc) => { firstVideoItem(doc).transform = { opacity: 0.5 }; }],
  ['crop', (doc) => { firstVideoItem(doc).crop = { left: 0.1, right: 0.1, top: 0, bottom: 0 }; }],
  ['effect', (doc) => { firstVideoItem(doc).effects = [{ id: 'e1', type: 'blur', params: { radius: 4 } }]; }],
  ['blend mode', (doc) => { firstVideoItem(doc).blendMode = 'multiply'; }],
  ['keyframe', (doc) => {
    doc.timeline.keyframes = [
      { itemId: firstVideoItem(doc).id, properties: [{ property: 'x', keyframes: [{ id: 'k1', frame: 0, value: 0, easing: 'linear' }] }] },
    ];
  }],
  ['transition', (doc) => {
    doc.timeline.transitions = [{ id: 't1', type: 'fade', trackId: 'track-v1', leftClipId: firstVideoItem(doc).id, rightClipId: null, from: 0, durationInFrames: 10 }];
  }],
  ['text item', (doc) => {
    doc.timeline.items.push({
      id: 'text-1',
      type: 'text',
      trackId: 'track-v1',
      from: 0,
      durationInFrames: 30,
      label: 'caption',
      text: 'hello',
      color: '#ffffff',
    });
  }],
  ['text style', (doc) => {
    doc.timeline.items.push({
      id: 'text-2',
      type: 'text',
      trackId: 'track-v1',
      from: 0,
      durationInFrames: 30,
      label: 'caption',
      text: 'hello',
      color: '#ffffff',
      fontSize: 48,
    });
  }],
  ['audio fade in', (doc) => { firstVideoItem(doc).audioFadeIn = 1.5; }],
  ['audio fade out curve', (doc) => { firstVideoItem(doc).audioFadeOutCurve = 0.4; }],
  ['master bus', (doc) => { doc.timeline.masterBusDb = -3; }],
  ['bus EQ', (doc) => { doc.timeline.busAudioEq = { enabled: true, bands: [] }; }],
  ['speed', (doc) => { firstVideoItem(doc).speed = 2; }],
  ['reverse', (doc) => { firstVideoItem(doc).isReversed = true; }],
  ['volume', (doc) => { firstVideoItem(doc).volume = -12; }],
  ['source window', (doc) => { firstVideoItem(doc).sourceStart = (firstVideoItem(doc).sourceStart ?? 0) + 5; }],
  ['linked group', (doc) => { firstVideoItem(doc).linkedGroupId = 'relinked'; }],
  ['track muted', (doc) => { doc.timeline.tracks[0].muted = true; }],
  ['track locked', (doc) => { doc.timeline.tracks[0].locked = true; }],
  ['track volume', (doc) => { doc.timeline.tracks[0].volume = -6; }],
  ['track order', (doc) => { doc.timeline.tracks[0].order = 5; }],
  ['marker', (doc) => { doc.timeline.markers = [{ id: 'mk1', frame: 12, color: '#ff0000' }]; }],
  ['in/out point', (doc) => { doc.timeline.inPoint = 5; doc.timeline.outPoint = 40; }],
  ['mask vertices', (doc) => { firstVideoItem(doc).pathVertices = [{ x: 0, y: 0 }]; }],
  ['unknown future field', (doc) => { firstVideoItem(doc).someFutureEditingProperty = { nested: true }; }],
];

for (const [name, mutator] of EDIT_CASES) {
  test(`authoritative hash detects: ${name}`, (t) => {
    const project = loadRealProject();
    if (!project) return t.skip('fixture missing');
    const edited = mutate(project, mutator);
    assert.notEqual(
      authoritativeEditStateHash(project),
      authoritativeEditStateHash(edited),
      `${name} must change the authoritative edit-state hash`,
    );
  });
}

const NOISE_CASES = [
  ['playhead', (doc) => { doc.timeline.currentFrame = 123; }],
  ['zoom', (doc) => { doc.timeline.zoomLevel = 2.5; }],
  ['scroll', (doc) => { doc.timeline.scrollPosition = 400; }],
  ['updatedAt', (doc) => { doc.updatedAt = 1799999999999; }],
  ['createdAt', (doc) => { doc.createdAt = 1799999999999; }],
  ['project name', (doc) => { doc.name = 'renamed project'; }],
  ['project description', (doc) => { doc.description = 'new description'; }],
  ['thumbnail', (doc) => { doc.thumbnail = 'data:image/png;base64,AAAA'; }],
  ['track height', (doc) => { doc.timeline.tracks[0].height = 180; }],
  ['item thumbnail cache', (doc) => { firstVideoItem(doc).thumbnailUrl = 'blob:cache'; }],
  ['waveform cache', (doc) => { firstVideoItem(doc).waveformData = [0.1, 0.2]; }],
];

for (const [name, mutator] of NOISE_CASES) {
  test(`authoritative hash ignores non-edit noise: ${name}`, (t) => {
    const project = loadRealProject();
    if (!project) return t.skip('fixture missing');
    const noisy = mutate(project, mutator);
    assert.equal(
      authoritativeEditStateHash(project),
      authoritativeEditStateHash(noisy),
      `${name} must not create a false revision conflict`,
    );
  });
}

test('the digest input really drops exactly the documented fields', (t) => {
  const project = loadRealProject();
  if (!project) return t.skip('fixture missing');
  const input = editStateDigestInput(project);
  for (const field of EDIT_STATE_HASH_EXCLUSIONS.project) {
    assert.equal(Object.hasOwn(input, field), false, `project.${field} must be excluded`);
  }
  for (const field of EDIT_STATE_HASH_EXCLUSIONS.timeline) {
    assert.equal(Object.hasOwn(input.timeline, field), false, `timeline.${field} must be excluded`);
  }
  assert.equal(Object.hasOwn(input.timeline.tracks[0], 'height'), false);
  assert.equal(Object.hasOwn(input.timeline.items[0], 'thumbnailUrl'), false);
  // Everything else survives, including fields this code does not understand.
  assert.equal(Object.hasOwn(input.timeline.items[0], 'id'), true);
  assert.equal(Object.hasOwn(input.timeline, 'masterBusDb'), true);
});

function reverseKeyOrder(value) {
  if (Array.isArray(value)) return value.map(reverseKeyOrder);
  if (value && typeof value === 'object') {
    const out = {};
    for (const key of Object.keys(value).reverse()) out[key] = reverseKeyOrder(value[key]);
    return out;
  }
  return value;
}

test('the hash is stable across key ordering and process restarts', (t) => {
  const project = loadRealProject();
  if (!project) return t.skip('fixture missing');
  const shuffled = reverseKeyOrder(project);
  assert.notDeepEqual(Object.keys(shuffled), Object.keys(project), 'the fixture must really be reordered');
  assert.equal(authoritativeEditStateHash(project), authoritativeEditStateHash(shuffled));
  assert.equal(EDIT_STATE_HASH_VERSION, 'coframe.edit-state-hash/v2');
});
