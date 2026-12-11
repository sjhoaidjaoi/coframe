/**
 * R00.2.5-T01: addText / addTransition contract and planner tests.
 *
 * These tests exercise the real CoFrame planners against projected timelines
 * (the same `toTimelineV1` output the executor plans with), so a wrong handle
 * check, a silently clamped duration or a missing projection field fails here
 * before any browser is involved.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { COMMAND_SCHEMA_VERSION, ERROR_CODES, validateCommand } from '../src/command-schema.mjs';
import { planCommand } from '../src/op-plans.mjs';
import { toTimelineV1 } from '../src/timeline-v1.mjs';

const TRACK_V1 = {
  id: 'track-v1',
  name: 'V1',
  height: 100,
  locked: false,
  visible: true,
  muted: false,
  solo: false,
  order: 0,
  kind: 'video',
  syncLock: true,
  volume: 0,
  items: [],
};

function baseProject({ items = [], transitions = [] } = {}) {
  return {
    id: 'p1',
    name: 'T01 fixture',
    description: '',
    createdAt: 1796000000000,
    updatedAt: 1796000000000,
    duration: 0,
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: [TRACK_V1],
      items,
      transitions,
      currentFrame: 0,
      zoomLevel: 1,
      keyframes: [],
      masterBusDb: 0,
    },
  };
}

function videoClip({ id, from, durationInFrames, sourceStart = from, sourceEnd = from + durationInFrames }) {
  return {
    id,
    type: 'video',
    trackId: 'track-v1',
    from,
    durationInFrames,
    mediaId: 'm-video',
    sourceStart,
    sourceEnd,
    sourceFps: 30,
    speed: 1,
    volume: 0,
    label: id,
  };
}

function ctxFor(project) {
  return {
    timeline: toTimelineV1(project),
    projectFps: 30,
    mediaMetadata: () => ({ fps: 30, duration: 30, mimeType: 'video/mp4' }),
    sourceDurationFrames: () => 900,
  };
}

function command(operationType, params) {
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: `cmd-${operationType}`,
    projectId: 'p1',
    expectedRevision: 0,
    operationType,
    params,
    source: { kind: 'ai', actor: 't01-test', tool: 'node:test' },
    idempotencyKey: `idem-${operationType}`,
  };
}

function validated(operationType, params) {
  const result = validateCommand(command(operationType, params));
  assert.equal(result.ok, true, `${operationType} should validate: ${result.message}`);
  return result.command;
}

function projectWithItem(item) {
  const project = baseProject({ items: [videoClip({ id: 'c1', from: 0, durationInFrames: 45 }), item] });
  return project;
}

test('addText normalizes text content, timing and real FreeCut style fields', () => {
  const ok = validated('addText', {
    text: '旅行中的第一站',
    startFrame: 10,
    durationInFrames: 60,
    fontSize: 72,
    color: '#ffcc00',
    textAlign: 'center',
    verticalAlign: 'bottom',
    fontWeight: 'bold',
  });
  assert.equal(ok.params.text, '旅行中的第一站');
  assert.equal(ok.params.startFrame, 10);
  assert.equal(ok.params.trackId, undefined);

  const multilingual = validated('addText', { text: '多语言 mixed 文本', startFrame: 0, durationInFrames: 1 });
  assert.equal(multilingual.params.text, '多语言 mixed 文本');
});

test('addText rejects empty text, illegal timing and unknown style values', () => {
  const cases = [
    [{ text: '', startFrame: 0, durationInFrames: 10 }, ERROR_CODES.TEXT_INVALID],
    [{ text: '   ', startFrame: 0, durationInFrames: 10 }, ERROR_CODES.TEXT_INVALID],
    [{ text: 'x', startFrame: -1, durationInFrames: 10 }, ERROR_CODES.TIMELINE_RANGE_INVALID],
    [{ text: 'x', startFrame: 0, durationInFrames: 0 }, ERROR_CODES.TIMELINE_RANGE_INVALID],
    [{ text: 'x', startFrame: 0, durationInFrames: 10, color: 'red' }, ERROR_CODES.TEXT_INVALID],
    [{ text: 'x', startFrame: 0, durationInFrames: 10, textAlign: 'justify' }, ERROR_CODES.TEXT_INVALID],
    [{ text: 'x', startFrame: 0, durationInFrames: 10, fontSize: 0 }, ERROR_CODES.TEXT_INVALID],
  ];
  for (const [params, code] of cases) {
    const result = validateCommand(command('addText', params));
    assert.equal(result.ok, false, JSON.stringify(params));
    assert.equal(result.code, code, JSON.stringify(params));
  }
});

test('addText planner puts text on a free window of an existing video track', () => {
  const project = baseProject();
  const planned = planCommand(
    validated('addText', { text: '开场字幕', startFrame: 5, durationInFrames: 40 }),
    ctxFor(project),
  );
  assert.equal(planned.ok, true, planned.message);
  assert.equal(planned.steps.length, 1);
  const step = planned.steps[0]({ project, timeline: toTimelineV1(project), stepResults: [] });
  assert.equal(step.ops.length, 2);
  assert.equal(step.ops[0].op, 'addText');
  assert.equal(step.ops[0].id, 'text-cmd-addText');
  assert.equal(step.ops[0].from, 5);
  assert.equal(step.ops[0].durationInFrames, 40);
  assert.equal(step.ops[0].trackId, 'track-v1');
  assert.equal(step.ops[1].op, 'updateItem');
  assert.equal(step.ops[1].id, 'text-cmd-addText');
  assert.deepEqual(step.ops[1].updates, { from: 5, durationInFrames: 40, trackId: 'track-v1' });

  const finalProject = baseProject({
    items: [
      {
        id: 'text-cmd-addText',
        type: 'text',
        trackId: 'track-v1',
        from: 5,
        durationInFrames: 40,
        label: 'Text',
        text: '开场字幕',
        color: '#ffffff',
        fontSize: 80,
      },
    ],
  });
  const checks = planned.verify({ finalTimeline: toTimelineV1(finalProject), stepResults: [] });
  assert.equal(checks.every((entry) => entry.passed), true, JSON.stringify(checks.filter((c) => !c.passed)));
  assert.deepEqual(planned.inverse().params.itemIds, ['text-cmd-addText']);
});

test('addText planner creates an overlay track when the window is occupied', () => {
  const project = baseProject({ items: [videoClip({ id: 'c1', from: 0, durationInFrames: 45 })] });
  const planned = planCommand(
    validated('addText', { text: '开场字幕', startFrame: 5, durationInFrames: 40 }),
    ctxFor(project),
  );
  assert.equal(planned.ok, true, planned.message);
  assert.equal(planned.steps.length, 2);
  const trackStep = planned.steps[0]();
  assert.equal(trackStep.ops.length, 1);
  assert.equal(trackStep.ops[0].op, 'addTrack');
  assert.equal(trackStep.ops[0].kind, 'video');
  assert.equal(trackStep.ops[0].order, -1);

  const overlay = {
    id: 'track-overlay',
    name: 'V2',
    height: 100,
    locked: false,
    visible: true,
    muted: false,
    solo: false,
    order: -1,
    kind: 'video',
    syncLock: true,
    volume: 0,
    items: [],
  };
  const runningProject = {
    ...project,
    timeline: { ...project.timeline, tracks: [overlay, ...project.timeline.tracks] },
  };
  const textStep = planned.steps[1]({
    project: runningProject,
    timeline: toTimelineV1(runningProject),
    stepResults: [],
  });
  assert.equal(textStep.ops[0].trackId, 'track-overlay');
  assert.deepEqual(textStep.ops[1].updates, {
    from: 5,
    durationInFrames: 40,
    trackId: 'track-overlay',
  });

  const finalProject = {
    ...project,
    timeline: {
      ...project.timeline,
      tracks: [overlay, ...project.timeline.tracks],
      items: [
        ...project.timeline.items,
        {
          id: 'text-cmd-addText',
          type: 'text',
          trackId: 'track-overlay',
          from: 5,
          durationInFrames: 40,
          text: '开场字幕',
          color: '#ffffff',
          fontSize: 80,
        },
      ],
    },
  };
  const checks = planned.verify({ finalTimeline: toTimelineV1(finalProject), stepResults: [] });
  assert.equal(checks.every((entry) => entry.passed), true, JSON.stringify(checks.filter((c) => !c.passed)));
  assert.match(planned.inverse().note, /empty overlay track/);
});

test('addText rejects an explicitly occupied video track window', () => {
  const project = baseProject({ items: [videoClip({ id: 'c1', from: 0, durationInFrames: 45 })] });
  const planned = planCommand(
    validated('addText', { text: 'x', startFrame: 5, durationInFrames: 10, trackId: 'track-v1' }),
    ctxFor(project),
  );
  assert.equal(planned.ok, false);
  assert.equal(planned.code, ERROR_CODES.TIMELINE_RANGE_INVALID);
});

test('addText verification fails if the text content was not applied', () => {
  const project = baseProject({ items: [videoClip({ id: 'c1', from: 0, durationInFrames: 45 })] });
  const planned = planCommand(validated('addText', { text: '期望文字', startFrame: 5, durationInFrames: 40 }), ctxFor(project));
  const wrong = projectWithItem({
    id: 'text-cmd-addText',
    type: 'text',
    trackId: 'track-v1',
    from: 5,
    durationInFrames: 40,
    text: '别的文字',
    fontSize: 80,
    color: '#ffffff',
  });
  const checks = planned.verify({ finalTimeline: toTimelineV1(wrong), stepResults: [] });
  const content = checks.find((entry) => entry.name === 'addText:content');
  assert.equal(content.passed, false);
});

test('addTransition normalizes crossfade and rejects unsupported types or geometry', () => {
  const ok = validated('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10 });
  assert.equal(ok.params.type, 'crossfade');
  assert.equal(ok.params.alignment, 0.5);
  assert.equal(ok.params.presentation, undefined);

  assert.equal(
    validateCommand(command('addTransition', { leftClipId: 'c1', rightClipId: 'c1', durationInFrames: 10 })).code,
    ERROR_CODES.TRANSITION_INVALID,
  );
  assert.equal(
    validateCommand(command('addTransition', { leftClipId: 'c1', rightClipId: 'c2', type: 'dissolve', durationInFrames: 10 }))
      .code,
    ERROR_CODES.TRANSITION_INVALID,
  );
  assert.equal(
    validateCommand(command('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10, alignment: 2 }))
      .code,
    ERROR_CODES.TRANSITION_INVALID,
  );
  assert.equal(
    validateCommand(
      command('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10, presentation: 'sparkles' }),
    ).code,
    ERROR_CODES.TRANSITION_INVALID,
  );
});

test('addTransition planner computes the cut-centred window and verifies it', () => {
  const project = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 45, sourceStart: 0, sourceEnd: 45 }),
      videoClip({ id: 'c2', from: 45, durationInFrames: 35, sourceStart: 45, sourceEnd: 80 }),
    ],
  });
  const planned = planCommand(
    validated('addTransition', {
      leftClipId: 'c1',
      rightClipId: 'c2',
      durationInFrames: 10,
      alignment: 0.5,
      presentation: 'fade',
    }),
    ctxFor(project),
  );
  assert.equal(planned.ok, true, planned.message);
  const step = planned.steps[0]();
  assert.equal(step.ops[0].op, 'addTransition');
  assert.equal(step.ops[0].durationInFrames, 10);

  const finalProject = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 45, sourceStart: 0, sourceEnd: 45 }),
      videoClip({ id: 'c2', from: 45, durationInFrames: 35, sourceStart: 45, sourceEnd: 80 }),
    ],
    transitions: [
      {
        id: 'tr-1',
        leftClipId: 'c1',
        rightClipId: 'c2',
        trackId: 'track-v1',
        type: 'crossfade',
        durationInFrames: 10,
        alignment: 0.5,
        presentation: 'fade',
        timing: 'linear',
      },
    ],
  });
    const finalTimeline = toTimelineV1(finalProject);
    assert.equal(finalTimeline.transitions[0].startFrame, 40, 'projection must expose the cut-centred start');
  const checks = planned.verify({ finalTimeline, stepResults: [] });
  assert.equal(checks.every((entry) => entry.passed), true, JSON.stringify(checks.filter((c) => !c.passed)));
  assert.deepEqual(planned.inverse().params, { transitionId: 'tr-1' });
});

test('addTransition refuses non-adjacent clips, missing handles and clamped durations', () => {
  const gapProject = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 45 }),
      videoClip({ id: 'c2', from: 60, durationInFrames: 20, sourceStart: 60, sourceEnd: 80 }),
    ],
  });
  const gap = planCommand(
    validated('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10 }),
    ctxFor(gapProject),
  );
  assert.equal(gap.ok, false);
  assert.equal(gap.code, ERROR_CODES.TRANSITION_INVALID);

  const noHeadProject = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 45 }),
      videoClip({ id: 'c2', from: 45, durationInFrames: 35, sourceStart: 0, sourceEnd: 35 }),
    ],
  });
  const noHeadCtx = ctxFor(noHeadProject);
  const noHead = planCommand(
    validated('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10 }),
    noHeadCtx,
  );
  assert.equal(noHead.ok, false);
  assert.equal(noHead.code, ERROR_CODES.TRANSITION_HANDLE_INSUFFICIENT);

  const shortProject = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 6 }),
      videoClip({ id: 'c2', from: 6, durationInFrames: 6, sourceStart: 6, sourceEnd: 12 }),
    ],
  });
  const tooLong = planCommand(
    validated('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 6 }),
    ctxFor(shortProject),
  );
  assert.equal(tooLong.ok, false);
  assert.equal(tooLong.code, ERROR_CODES.TRANSITION_INVALID);
  assert.equal(tooLong.detail.maxByClipDuration, 5);

  const existingProject = baseProject({
    items: [
      videoClip({ id: 'c1', from: 0, durationInFrames: 45 }),
      videoClip({ id: 'c2', from: 45, durationInFrames: 35, sourceStart: 45, sourceEnd: 80 }),
    ],
    transitions: [{ id: 'tr-1', leftClipId: 'c1', rightClipId: 'c2', type: 'crossfade', durationInFrames: 10 }],
  });
  const duplicate = planCommand(
    validated('addTransition', { leftClipId: 'c1', rightClipId: 'c2', durationInFrames: 10 }),
    ctxFor(existingProject),
  );
  assert.equal(duplicate.ok, false);
  assert.equal(duplicate.code, ERROR_CODES.TRANSITION_EXISTS);
});

test('text and transition state enter the edit-state projection digest', () => {
  const withText = toTimelineV1(
    baseProject({
      items: [
        videoClip({ id: 'c1', from: 0, durationInFrames: 45 }),
        { id: 'text-1', type: 'text', trackId: 'track-v1', from: 0, durationInFrames: 30, text: 'A', fontSize: 60 },
      ],
    }),
  );
  const withOtherText = toTimelineV1(
    baseProject({
      items: [
        videoClip({ id: 'c1', from: 0, durationInFrames: 45 }),
        { id: 'text-1', type: 'text', trackId: 'track-v1', from: 0, durationInFrames: 30, text: 'B', fontSize: 60 },
      ],
    }),
  );
  assert.equal(withText.clips.find((c) => c.id === 'text-1').text.content, 'A');
  assert.notDeepEqual(
    withText.clips.find((c) => c.id === 'text-1').text,
    withOtherText.clips.find((c) => c.id === 'text-1').text,
  );
});
