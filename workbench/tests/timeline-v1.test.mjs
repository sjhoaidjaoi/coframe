import assert from 'node:assert/strict';
import test from 'node:test';
import {
  TIMELINE_SCHEMA_VERSION,
  canonicalJson,
  linkedClipIds,
  projectRate,
  timelineStateHash,
  toTimelineV1,
} from '../src/timeline-v1.mjs';
import { framesToUs } from '../src/time.mjs';

function fixtureProject() {
  return {
    id: 'p1',
    name: 'Fixture',
    schemaVersion: 15,
    updatedAt: 1000,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: [
        { id: 'v1', name: 'V1', kind: 'video', order: 0, volume: 0 },
        { id: 'a1', name: 'A1', kind: 'audio', order: 1, volume: 0 },
      ],
      items: [
        {
          id: 'clip-v',
          type: 'video',
          trackId: 'v1',
          from: 0,
          durationInFrames: 90,
          mediaId: 'm1',
          linkedGroupId: 'g1',
          sourceStart: 15,
          sourceEnd: 105,
          sourceFps: 30,
          speed: 1,
          volume: 0,
        },
        {
          id: 'clip-a',
          type: 'audio',
          trackId: 'a1',
          from: 0,
          durationInFrames: 90,
          mediaId: 'm1',
          linkedGroupId: 'g1',
          sourceStart: 15,
          sourceEnd: 105,
          sourceFps: 30,
          speed: 1,
          volume: -3,
        },
      ],
      transitions: [
        { id: 't1', type: 'crossfade', leftClipId: 'clip-v', rightClipId: 'clip-v', startFrame: 60, durationInFrames: 20 },
      ],
      currentFrame: 42,
      zoomLevel: 2,
      masterBusDb: 0,
      keyframes: [],
    },
  };
}

test('project rate prefers an explicit rational over integer fps', () => {
  const project = fixtureProject();
  assert.deepEqual(projectRate(project), { num: 30, den: 1 });
  project.metadata = { ...project.metadata, fpsRational: { num: 30000, den: 1001 } };
  assert.deepEqual(projectRate(project), { num: 30000, den: 1001 });
  assert.throws(() => projectRate({ metadata: {} }), /fps/);
});

test('timeline projection exposes canonical microsecond time and source windows', () => {
  const timeline = toTimelineV1(fixtureProject(), { revision: 3, stateHash: 'sha256:abc' });
  assert.equal(timeline.schemaVersion, TIMELINE_SCHEMA_VERSION);
  assert.equal(timeline.timeBase.unit, 'microsecond');
  assert.equal(timeline.project.canvas.width, 1920);
  assert.equal(timeline.clips.length, 2);
  const video = timeline.clips.find((clip) => clip.id === 'clip-v');
  assert.equal(video.timeline.startUs, 0);
  assert.equal(video.timeline.durationUs, 3_000_000);
  assert.equal(video.timeline.endUs, framesToUs(90, { num: 30, den: 1 }));
  assert.equal(video.source.inFrame, 15);
  assert.equal(video.source.outFrame, 105);
  assert.equal(video.source.inUs, 500_000);
  assert.deepEqual(video.transitionIds, ['t1']);
  assert.equal(timeline.revision.value, 3);
  assert.deepEqual(timeline.linkedGroups, [
    { id: 'g1', clipIds: ['clip-a', 'clip-v'], kinds: ['audio', 'video'], mediaIds: ['m1'] },
  ]);
  assert.equal(timeline.extensions['freecut.project'].currentFrame, 42);
});

test('linked lookup returns the whole group', () => {
  const timeline = toTimelineV1(fixtureProject());
  assert.deepEqual(linkedClipIds(timeline, 'clip-v'), ['clip-a', 'clip-v']);
  assert.deepEqual(linkedClipIds(timeline, 'missing'), []);
});

test('state hash is stable and ignores volatile editor state', () => {
  const a = timelineStateHash(fixtureProject());
  const changedUi = fixtureProject();
  changedUi.timeline.currentFrame = 999;
  changedUi.timeline.zoomLevel = 8;
  changedUi.updatedAt = 999_999;
  assert.equal(timelineStateHash(changedUi), a);

  const edited = fixtureProject();
  edited.timeline.items[0].from = 1;
  assert.notEqual(timelineStateHash(edited), a);
});

test('canonicalJson sorts object keys so digests are deterministic', () => {
  assert.equal(canonicalJson({ b: 1, a: [2, { d: 4, c: 3 }] }), canonicalJson({ a: [2, { c: 3, d: 4 }], b: 1 }));
});

test('non-integer project rate projects frames onto exact rational instants', () => {
  const project = fixtureProject();
  project.metadata = { width: 1920, height: 1080, fps: 30, fpsRational: { num: 30000, den: 1001 } };
  project.timeline.items = project.timeline.items.map((item) => ({ ...item, sourceFps: 30000 / 1001 }));
  const timeline = toTimelineV1(project);
  const video = timeline.clips.find((clip) => clip.id === 'clip-v');
  assert.equal(video.timeline.durationUs, framesToUs(90, { num: 30000, den: 1001 }));
  // 90 frames at 30000/1001 is 3.003s, not 3.000s — the difference is the proof
  // that the rational rate is honoured instead of being rounded to 30 fps.
  assert.equal(video.timeline.durationUs, 3_003_000);
});
