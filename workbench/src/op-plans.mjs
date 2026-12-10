/**
 * Command planning: semantic request -> workbench wire ops + expectations.
 *
 * Each planner runs three phases against the authoritative timeline:
 *   1. pre-validation against the current project (ids, media, tracks, bounds),
 *   2. a step list of real FreeCut wire ops,
 *   3. exact post-state expectations used by verification after the workbench
 *      action layer has run. A mismatch aborts the commit, so a clamped or
 *      ignored edit can never be persisted as if it succeeded.
 *
 * The conversion helpers here mirror the workbench's own frame math for *bound
 * checks only*. They never mutate state.
 */
import { ERROR_CODES, OPERATION_TYPES } from './command-schema.mjs';
import { linkedClipIds } from './timeline-v1.mjs';

const DEFAULT_MIN_DURATION_FRAMES = 1;

export function planFailure(code, message, detail) {
  return { ok: false, code, message, detail };
}

function clipById(timeline, id) {
  return timeline.clips.find((clip) => clip.id === id) ?? null;
}

function trackById(timeline, id) {
  return timeline.tracks.find((track) => track.id === id) ?? null;
}

/** Mirror of the workbench's `timelineToSourceFrames` (round). Bounds only. */
export function mirrorTimelineToSourceFrames(timelineFrames, speed, projectFps, sourceFps) {
  return Math.round((timelineFrames / projectFps) * sourceFps * (speed || 1));
}

/** Mirror of the workbench's `sourceToTimelineFrames` (floor). Bounds only. */
export function mirrorSourceToTimelineFrames(sourceFrames, speed, sourceFps, projectFps) {
  return Math.floor((sourceFrames / (speed || 1) / sourceFps) * projectFps);
}

function mediaDurationFrames(metadata, projectFps) {
  const sourceFps = Number.isInteger(metadata?.fps) && metadata.fps > 0 ? metadata.fps : projectFps;
  const durationSeconds = Number.isFinite(metadata?.duration) ? metadata.duration : 0;
  return { sourceFps, frames: Math.max(1, Math.round(durationSeconds * sourceFps)) };
}

function check(name, passed, detail) {
  return { name, passed: Boolean(passed), detail };
}

function expectClip(timeline, id, fields) {
  const clip = clipById(timeline, id);
  const checks = [];
  if (!clip) {
    return { checks: [check(`clip:${id}:exists`, false, { id })] };
  }
  checks.push(check(`clip:${id}:exists`, true, { id }));
  if (fields.startFrame !== undefined) {
    checks.push(
      check(`clip:${id}:startFrame`, clip.timeline.startFrame === fields.startFrame, {
        expected: fields.startFrame,
        actual: clip.timeline.startFrame,
      }),
    );
  }
  if (fields.durationFrames !== undefined) {
    checks.push(
      check(`clip:${id}:durationFrames`, clip.timeline.durationFrames === fields.durationFrames, {
        expected: fields.durationFrames,
        actual: clip.timeline.durationFrames,
      }),
    );
  }
  if (fields.mediaId !== undefined) {
    checks.push(check(`clip:${id}:mediaId`, clip.mediaId === fields.mediaId, {
      expected: fields.mediaId,
      actual: clip.mediaId,
    }));
  }
  if (fields.trackId !== undefined) {
    checks.push(check(`clip:${id}:trackId`, clip.trackId === fields.trackId, {
      expected: fields.trackId,
      actual: clip.trackId,
    }));
  }
  if (fields.sourceInFrame !== undefined && fields.sourceInFrame !== null) {
    checks.push(
      check(`clip:${id}:sourceInFrame`, clip.source?.inFrame === fields.sourceInFrame, {
        expected: fields.sourceInFrame,
        actual: clip.source?.inFrame ?? null,
      }),
    );
  }
  if (fields.sourceOutFrame !== undefined && fields.sourceOutFrame !== null) {
    checks.push(
      check(`clip:${id}:sourceOutFrame`, clip.source?.outFrame === fields.sourceOutFrame, {
        expected: fields.sourceOutFrame,
        actual: clip.source?.outFrame ?? null,
      }),
    );
  }
  if (fields.volumeDb !== undefined) {
    checks.push(
      check(`clip:${id}:volumeDb`, Math.abs((clip.volumeDb ?? 0) - fields.volumeDb) < 1e-6, {
        expected: fields.volumeDb,
        actual: clip.volumeDb,
      }),
    );
  }
  return { checks };
}

/** Resolve the video / audio track a new clip may land on. */
function resolvePlacementTrack(timeline, trackId, kind) {
  if (trackId) {
    const track = trackById(timeline, trackId);
    if (!track) return { ok: false, ...planFailure(ERROR_CODES.TRACK_NOT_FOUND, `track "${trackId}" does not exist`) };
    if ((track.kind ?? 'video') !== kind) {
      return {
        ok: false,
        ...planFailure(ERROR_CODES.TRACK_NOT_FOUND, `track "${trackId}" is not a ${kind} track`),
      };
    }
    return { ok: true, trackId: track.id };
  }
  const candidates = timeline.tracks
    .filter((track) => (track.kind ?? 'video') === kind)
    .sort((a, b) => (kind === 'video' ? a.order - b.order : b.order - a.order));
  return { ok: true, trackId: candidates[0]?.id ?? null };
}

function planAddClip(command, ctx) {
  const { params } = command;
  const { timeline, projectFps, mediaMetadata } = ctx;
  const metadata = mediaMetadata(params.mediaId);
  if (!metadata) {
    return planFailure(
      ERROR_CODES.MEDIA_NOT_FOUND,
      `media "${params.mediaId}" has no metadata.json in the workspace`,
    );
  }
  const mediaKind = metadata.mimeType?.startsWith('audio/')
    ? 'audio'
    : metadata.mimeType?.startsWith('image/')
      ? 'image'
      : 'video';
  const placement = resolvePlacementTrack(timeline, params.trackId, mediaKind === 'audio' ? 'audio' : 'video');
  if (!placement.ok) return placement;

  const { sourceFps, frames: sourceDurationFrames } = mediaDurationFrames(metadata, projectFps);
  const hasSourceRange = params.sourceInFrame !== undefined && params.sourceOutFrame !== undefined;
  if (hasSourceRange && params.sourceOutFrame > sourceDurationFrames) {
    return planFailure(
      ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS,
      `sourceOutFrame ${params.sourceOutFrame} exceeds media duration of ${sourceDurationFrames} source frames`,
      { sourceDurationFrames },
    );
  }
  const sourceInFrame = hasSourceRange ? params.sourceInFrame : 0;
  const sourceOutFrame = hasSourceRange ? params.sourceOutFrame : sourceDurationFrames;
  const naturalDuration = Math.max(
    DEFAULT_MIN_DURATION_FRAMES,
    mirrorSourceToTimelineFrames(sourceOutFrame - sourceInFrame, 1, sourceFps, projectFps),
  );
  if (
    hasSourceRange &&
    params.durationInFrames !== undefined &&
    Math.abs(params.durationInFrames - naturalDuration) > 1
  ) {
    return planFailure(
      ERROR_CODES.TIMELINE_RANGE_INVALID,
      `durationInFrames ${params.durationInFrames} is inconsistent with the requested source range (${naturalDuration} frames)`,
    );
  }
  const requestedDuration = params.durationInFrames ?? naturalDuration;
  if (requestedDuration <= 0) {
    return planFailure(ERROR_CODES.TIMELINE_RANGE_INVALID, 'resolved duration must be > 0 frames');
  }

  const expected = {
    mediaId: params.mediaId,
    mediaKind,
    startFrame: params.startFrame,
    durationFrames: requestedDuration,
    sourceInFrame,
    sourceOutFrame,
    expectsAudio: mediaKind === 'video' && Boolean(metadata.audioCodec),
    needsSourceWindowUpdate: hasSourceRange,
    created: [],
  };

  const steps = [
    () => ({
      note: 'place the media as a clip through the workbench addClip action',
      ops: [
        {
          op: 'addClip',
          mediaId: params.mediaId,
          from: params.startFrame,
          ...(placement.trackId ? { trackId: placement.trackId } : {}),
          durationInFrames: requestedDuration,
        },
      ],
    }),
    (running) => {
      const created = createdFromResults(running.stepResults);
      expected.created = created;
      if (!hasSourceRange) return { ops: [], note: 'no explicit source window requested' };
      const visual = created.find((entry) =>
        mediaKind === 'audio' ? entry.type === 'audio' : entry.type === 'video' || entry.type === 'image',
      );
      if (!visual) return { ops: [], note: 'no clip created' };
      const ops = [
        { op: 'updateItem', id: visual.id, updates: { sourceStart: sourceInFrame, sourceEnd: sourceOutFrame } },
      ];
      // Keep the linked audio companion on the same source window, so video and
      // audio cannot silently drift apart when a clip is placed from a handle.
      for (const entry of created) {
        if (entry.type !== 'audio') continue;
        ops.push({ op: 'updateItem', id: entry.id, updates: { sourceStart: sourceInFrame, sourceEnd: sourceOutFrame } });
      }
      return { note: `set source window [${sourceInFrame}, ${sourceOutFrame}) on the created clip(s)`, ops };
    },
  ];

  const verify = ({ finalTimeline }) => {
    const checks = [];
    const visualEntry = expected.created.find((entry) =>
      expected.mediaKind === 'audio'
        ? entry.type === 'audio'
        : entry.type === 'video' || entry.type === 'image',
    );
    const visual = visualEntry ? clipById(finalTimeline, visualEntry.id) : null;
    checks.push(check('addClip:clip-created', Boolean(visual), { created: expected.created, kind: expected.mediaKind }));
    if (visual) {
      checks.push(
        ...expectClip(finalTimeline, visual.id, {
          startFrame: expected.startFrame,
          durationFrames: expected.durationFrames,
          mediaId: expected.mediaId,
          sourceInFrame: expected.sourceInFrame,
          sourceOutFrame: expected.sourceOutFrame,
        }).checks,
      );
      const group = visual.linkedGroupId
        ? finalTimeline.linkedGroups.find((entry) => entry.id === visual.linkedGroupId)
        : null;
      if (expected.expectsAudio) {
        checks.push(
          check('addClip:audio-companion-linked', Boolean(group && group.clipIds.length >= 2), {
            group: group ?? null,
          }),
        );
        const audio = group
          ? finalTimeline.clips.find(
              (clip) => group.clipIds.includes(clip.id) && clip.kind === 'audio',
            )
          : null;
        checks.push(
          check(
            'addClip:audio-companion-aligned',
            Boolean(audio) &&
              audio.timeline.startFrame === expected.startFrame &&
              audio.timeline.durationFrames === expected.durationFrames &&
              audio.source?.inFrame === expected.sourceInFrame &&
              audio.source?.outFrame === expected.sourceOutFrame,
            { audio: audio ?? null },
          ),
        );
      } else {
        checks.push(check('addClip:no-audio-expected', !group || group.clipIds.length === 1, { group }));
      }
      const overlap = finalTimeline.clips.some(
        (clip) =>
          clip.id !== visual.id &&
          clip.trackId === visual.trackId &&
          clip.timeline.startFrame < visual.timeline.endFrame &&
          visual.timeline.startFrame < clip.timeline.endFrame,
      );
      checks.push(check('addClip:no-track-overlap', !overlap, { trackId: visual.trackId }));
    }
    return checks;
  };

  const inverse = () => ({
    operationType: 'removeClip',
    params: { itemIds: expected.created.map((entry) => entry.id), linked: false },
    note: 'remove the clips created by this addClip',
  });

  return {
    ok: true,
    steps,
    verify,
    inverse,
    affected: () => {
      const ids = expected.created.map((entry) => entry.id);
      return { clipIds: ids, linkedClipIds: ids };
    },
    mediaIds: [params.mediaId],
  };
}

function createdFromResults(stepResults) {
  const created = [];
  for (const step of stepResults) {
    const results = Array.isArray(step?.results) ? step.results : [];
    for (const entry of results) {
      if (!entry?.ok) continue;
      const list = entry.detail?.created;
      if (Array.isArray(list)) {
        for (const item of list) {
          if (item && typeof item.id === 'string') created.push({ id: item.id, type: item.type });
        }
      }
    }
  }
  return created;
}

function planMoveClip(command, ctx) {
  const { params } = command;
  const { timeline } = ctx;
  const anchor = clipById(timeline, params.itemId);
  if (!anchor) return planFailure(ERROR_CODES.ITEM_NOT_FOUND, `clip "${params.itemId}" does not exist`);
  if (params.trackId) {
    const track = trackById(timeline, params.trackId);
    if (!track) return planFailure(ERROR_CODES.TRACK_NOT_FOUND, `track "${params.trackId}" does not exist`);
    const anchorKind = anchor.kind === 'audio' ? 'audio' : 'video';
    if ((track.kind ?? 'video') !== anchorKind) {
      return planFailure(ERROR_CODES.TRACK_NOT_FOUND, `clip "${anchor.id}" cannot move to a ${track.kind} track`);
    }
  }
  const delta = params.startFrame - anchor.timeline.startFrame;
  const ids = params.linked ? linkedClipIds(timeline, anchor.id) : [anchor.id];
  const members = ids.map((id) => clipById(timeline, id)).filter(Boolean);
  for (const member of members) {
    if (member.timeline.startFrame + delta < 0) {
      return planFailure(ERROR_CODES.TIMELINE_RANGE_INVALID, `moving clip "${member.id}" would start before frame 0`);
    }
  }
  const expected = members.map((member) => ({
    id: member.id,
    startFrame: member.timeline.startFrame + delta,
    durationFrames: member.timeline.durationFrames,
    trackId: member.id === anchor.id && params.trackId ? params.trackId : member.trackId,
  }));

  return {
    ok: true,
    steps: [
      () => ({
        note: `move ${members.length} linked clip(s) by ${delta} frames`,
        ops: expected.map((entry) => ({
          op: 'moveItem',
          id: entry.id,
          from: entry.startFrame,
          ...(entry.trackId !== clipById(timeline, entry.id).trackId ? { trackId: entry.trackId } : {}),
        })),
      }),
    ],
    verify: ({ finalTimeline }) => {
      const checks = [];
      for (const entry of expected) {
        checks.push(...expectClip(finalTimeline, entry.id, {
          startFrame: entry.startFrame,
          durationFrames: entry.durationFrames,
          trackId: entry.trackId,
        }).checks);
      }
      return checks;
    },
    inverse: () => ({
      operationType: 'moveClip',
      params: {
        itemId: anchor.id,
        startFrame: anchor.timeline.startFrame,
        trackId: anchor.trackId,
        linked: params.linked,
      },
      note: 'move the clip(s) back to their previous start frame',
    }),
    affected: () => ({
      clipIds: [anchor.id],
      linkedClipIds: ids,
    }),
    mediaIds: [],
  };
}

function planSplitClip(command, ctx) {
  const { params } = command;
  const { timeline } = ctx;
  const anchor = clipById(timeline, params.itemId);
  if (!anchor) return planFailure(ERROR_CODES.ITEM_NOT_FOUND, `clip "${params.itemId}" does not exist`);
  const ids = params.linked ? linkedClipIds(timeline, anchor.id) : [anchor.id];
  const members = ids.map((id) => clipById(timeline, id)).filter(Boolean);
  for (const member of members) {
    const { startFrame, durationFrames } = member.timeline;
    if (params.frame <= startFrame || params.frame >= startFrame + durationFrames) {
      return planFailure(
        ERROR_CODES.SPLIT_OUT_OF_RANGE,
        `split frame ${params.frame} is outside clip "${member.id}" (${startFrame}..${startFrame + durationFrames})`,
      );
    }
    if (member.transitionIds.length > 0) {
      const transitionZones = timeline.transitions.filter(
        (transition) => member.transitionIds.includes(transition.id),
      );
      for (const zone of transitionZones) {
        const overlapsSplit =
          params.frame > zone.startFrame && params.frame < zone.startFrame + zone.durationFrames;
        if (overlapsSplit) {
          return planFailure(
            ERROR_CODES.SPLIT_OUT_OF_RANGE,
            `split frame ${params.frame} falls inside transition "${zone.id}"; the workbench would refuse it`,
          );
        }
      }
    }
  }
  const expected = {
    leftIds: members.map((member) => member.id),
    leftFrames: Object.fromEntries(members.map((member) => [member.id, params.frame - member.timeline.startFrame])),
    rightFrames: Object.fromEntries(
      members.map((member) => [member.id, member.timeline.startFrame + member.timeline.durationFrames - params.frame]),
    ),
    siblingIds: ids.slice(),
    rightIds: [],
  };

  return {
    ok: true,
    steps: [
      () => ({
        note: `split ${members.length} linked clip(s) at frame ${params.frame}`,
        ops: [{ op: 'split', id: anchor.id, frame: params.frame }],
      }),
    ],
    verify: ({ finalTimeline, stepResults }) => {
      const checks = [];
      const splitDetail = stepResults[0]?.results?.find((entry) => entry.ok)?.detail ?? {};
      if (typeof splitDetail.leftId === 'string') expected.leftIds = [splitDetail.leftId];
      if (typeof splitDetail.rightId === 'string') expected.rightIds = [splitDetail.rightId];
      checks.push(check('splitClip:left-id-returned', typeof splitDetail.leftId === 'string', splitDetail));
      checks.push(check('splitClip:right-id-returned', typeof splitDetail.rightId === 'string', splitDetail));
      const left = splitDetail.leftId ? clipById(finalTimeline, splitDetail.leftId) : null;
      const right = splitDetail.rightId ? clipById(finalTimeline, splitDetail.rightId) : null;
      checks.push(check('splitClip:left-clip-present', Boolean(left), { leftId: splitDetail.leftId ?? null }));
      checks.push(check('splitClip:right-clip-present', Boolean(right), { rightId: splitDetail.rightId ?? null }));
      if (left && right) {
        checks.push(
          check('splitClip:durations-add-up', left.timeline.durationFrames + right.timeline.durationFrames === anchor.timeline.durationFrames, {
            left: left.timeline.durationFrames,
            right: right.timeline.durationFrames,
            original: anchor.timeline.durationFrames,
          }),
        );
        checks.push(check('splitClip:left-start-preserved', left.timeline.startFrame === anchor.timeline.startFrame, {
          expected: anchor.timeline.startFrame,
          actual: left.timeline.startFrame,
        }));
        checks.push(check('splitClip:right-start-at-frame', right.timeline.startFrame === params.frame, {
          expected: params.frame,
          actual: right.timeline.startFrame,
        }));
        checks.push(
          check('splitClip:media-identity-preserved', left.mediaId === anchor.mediaId && right.mediaId === anchor.mediaId, {
            mediaId: anchor.mediaId,
          }),
        );
      }
      if (params.linked) {
        const groups = new Map();
        for (const clip of finalTimeline.clips) {
          if (!clip.linkedGroupId) continue;
          if (!groups.has(clip.linkedGroupId)) groups.set(clip.linkedGroupId, []);
          groups.get(clip.linkedGroupId).push(clip);
        }
        const splitGroups = [...groups.values()].filter((clips) =>
          clips.some((clip) => clip.id === splitDetail.leftId || clip.id === splitDetail.rightId),
        );
        checks.push(check('splitClip:linked-group-split', splitGroups.every((clips) => clips.length >= 2), {
          groups: splitGroups.length,
        }));
        const audioSplit = finalTimeline.clips.some(
          (clip) =>
            clip.kind === 'audio' &&
            clip.timeline.startFrame === params.frame &&
            clip.mediaId === anchor.mediaId,
        );
        checks.push(check('splitClip:linked-audio-split-at-frame', anchor.mediaId ? audioSplit : true, {
          frame: params.frame,
        }));
      }
      return checks;
    },
    inverse: () => ({
      operationType: 'removeClip',
      params: { itemIds: expected.rightIds, linked: false },
      note: 'remove the right-hand halves created by this split; the left halves keep their source window',
      restore: { leftIds: expected.leftIds, frame: params.frame },
    }),
    affected: () => ({ clipIds: [anchor.id], linkedClipIds: ids }),
    mediaIds: [],
  };
}

function signedTrimAmount(edge, change, frames) {
  if (edge === 'start') return change === 'shrink' ? frames : -frames;
  return change === 'shrink' ? -frames : frames;
}

function planTrimClip(command, ctx) {
  const { params } = command;
  const { timeline, projectFps } = ctx;
  const anchor = clipById(timeline, params.itemId);
  if (!anchor) return planFailure(ERROR_CODES.ITEM_NOT_FOUND, `clip "${params.itemId}" does not exist`);
  const ids = params.linked ? linkedClipIds(timeline, anchor.id) : [anchor.id];
  const members = ids.map((id) => clipById(timeline, id)).filter(Boolean);
  const amount = signedTrimAmount(params.edge, params.change, params.frames);
  const expected = members.map((member) => {
    const startDelta = params.edge === 'start' ? amount : 0;
    const durationDelta = params.edge === 'start' ? -amount : amount;
    const sourceRate = member.source?.fps ?? { num: projectFps, den: 1 };
    const sourceFpsNumber = sourceRate.num / sourceRate.den;
    const sourceDelta = mirrorTimelineToSourceFrames(Math.abs(amount), member.speed ?? 1, projectFps, sourceFpsNumber) * Math.sign(amount);
    return {
      id: member.id,
      startFrame: member.timeline.startFrame + startDelta,
      durationFrames: member.timeline.durationFrames + durationDelta,
      sourceInFrame:
        params.edge === 'start' && member.source ? member.source.inFrame + sourceDelta : member.source?.inFrame ?? null,
      sourceOutFrame:
        params.edge === 'end' && member.source ? member.source.outFrame + sourceDelta : member.source?.outFrame ?? null,
    };
  });

  for (const entry of expected) {
    if (entry.startFrame < 0) {
      return planFailure(ERROR_CODES.TIMELINE_RANGE_INVALID, `trim would move clip "${entry.id}" before frame 0`);
    }
    if (entry.durationFrames < DEFAULT_MIN_DURATION_FRAMES) {
      return planFailure(
        ERROR_CODES.TIMELINE_RANGE_INVALID,
        `trim would leave clip "${entry.id}" with ${entry.durationFrames} frames`,
      );
    }
    const source = clipById(timeline, entry.id)?.source;
    if (!source) continue;
    if (entry.sourceInFrame !== null && entry.sourceInFrame < 0) {
      return planFailure(
        ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS,
        `extending clip "${entry.id}" start by ${params.frames} frames needs more source frames before ${source.inFrame}`,
        { sourceInFrame: source.inFrame },
      );
    }
    if (entry.sourceOutFrame !== null && entry.sourceInFrame !== null) {
      if (entry.sourceOutFrame <= entry.sourceInFrame) {
        return planFailure(
          ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS,
          `trim would invert the source range of clip "${entry.id}"`,
        );
      }
      const mediaFrames = ctx.sourceDurationFrames(entry.id);
      if (mediaFrames !== null && entry.sourceOutFrame > mediaFrames) {
        return planFailure(
          ERROR_CODES.SOURCE_RANGE_OUT_OF_BOUNDS,
          `extending clip "${entry.id}" end by ${params.frames} frames exceeds the ${mediaFrames}-frame source`,
          { mediaFrames },
        );
      }
    }
  }

  const expectedById = Object.fromEntries(expected.map((entry) => [entry.id, entry]));

  return {
    ok: true,
    steps: [
      () => ({
        note: `${params.change} ${params.edge} of ${members.length} linked clip(s) by ${params.frames} frames`,
        ops: [{
          op: params.edge === 'start' ? 'trimStart' : 'trimEnd',
          id: anchor.id,
          amount,
        }],
      }),
    ],
    verify: ({ finalTimeline }) => {
      const checks = [];
      const anchorExpected = expectedById[anchor.id];
      const actual = clipById(finalTimeline, anchor.id);
      checks.push(check('trimClip:anchor-present', Boolean(actual), { id: anchor.id }));
      if (actual) {
        checks.push(...expectClip(finalTimeline, anchor.id, {
          startFrame: anchorExpected.startFrame,
          durationFrames: anchorExpected.durationFrames,
        }).checks);
        if (anchor.source) {
          checks.push(...expectClip(finalTimeline, anchor.id, {
            sourceInFrame: anchorExpected.sourceInFrame,
            sourceOutFrame: anchorExpected.sourceOutFrame,
          }).checks);
        }
        checks.push(
          check('trimClip:not-clamped', actual.timeline.durationFrames === anchorExpected.durationFrames, {
            expected: anchorExpected.durationFrames,
            actual: actual.timeline.durationFrames,
            hint: 'a difference means the workbench clamped the trim at a source or neighbour boundary',
          }),
        );
      }
      if (params.linked) {
        for (const id of ids) {
          if (id === anchor.id) continue;
          const memberExpected = expectedById[id];
          const memberActual = clipById(finalTimeline, id);
          checks.push(check(`trimClip:linked:${id}:present`, Boolean(memberActual), { id }));
          if (memberActual && memberExpected) {
            checks.push(check(`trimClip:linked:${id}:synced`, memberActual.timeline.startFrame === memberExpected.startFrame && memberActual.timeline.durationFrames === memberExpected.durationFrames, {
              expected: memberExpected,
              actual: { startFrame: memberActual.timeline.startFrame, durationFrames: memberActual.timeline.durationFrames },
            }));
          }
        }
      }
      return checks;
    },
    inverse: () => ({
      operationType: 'trimClip',
      params: {
        itemId: anchor.id,
        edge: params.edge,
        change: params.change === 'shrink' ? 'extend' : 'shrink',
        frames: params.frames,
        linked: params.linked,
      },
      note: 'apply the opposite trim to restore the previous duration',
    }),
    affected: () => ({ clipIds: [anchor.id], linkedClipIds: ids }),
    mediaIds: [],
  };
}

function planRemoveClip(command, ctx) {
  const { params } = command;
  const { timeline } = ctx;
  const missing = params.itemIds.filter((id) => !clipById(timeline, id));
  if (missing.length > 0) {
    return planFailure(ERROR_CODES.ITEM_NOT_FOUND, `clip(s) not found: ${missing.join(', ')}`, { missing });
  }
  const removed = new Set(params.itemIds);
  if (params.linked) {
    for (const id of params.itemIds) {
      for (const linkedId of linkedClipIds(timeline, id)) removed.add(linkedId);
    }
  }
  const snapshots = timeline.clips
    .filter((clip) => removed.has(clip.id))
    .map((clip) => ({
      id: clip.id,
      kind: clip.kind,
      trackId: clip.trackId,
      startFrame: clip.timeline.startFrame,
      durationFrames: clip.timeline.durationFrames,
      sourceInFrame: clip.source?.inFrame ?? null,
      sourceOutFrame: clip.source?.outFrame ?? null,
      mediaId: clip.mediaId,
      linkedGroupId: clip.linkedGroupId,
      volumeDb: clip.volumeDb,
    }));
  const affectedTransitionIds = timeline.transitions
    .filter((transition) => removed.has(transition.leftClipId) || removed.has(transition.rightClipId))
    .map((transition) => transition.id);

  return {
    ok: true,
    steps: [
      () => ({
        note: `remove ${removed.size} clip(s) atomically`,
        ops: [{ op: 'removeItems', ids: [...removed] }],
      }),
    ],
    verify: ({ finalTimeline }) => {
      const checks = [];
      for (const id of removed) {
        checks.push(check(`removeClip:${id}:gone`, !clipById(finalTimeline, id), { id }));
      }
      const dangling = finalTimeline.transitions.filter(
        (transition) => removed.has(transition.leftClipId) || removed.has(transition.rightClipId),
      );
      checks.push(check('removeClip:no-dangling-transitions', dangling.length === 0, { dangling }));
      const remainingOverlap = finalTimeline.clips.some((left, index) =>
        finalTimeline.clips.some(
          (right, otherIndex) =>
            otherIndex > index &&
            left.trackId === right.trackId &&
            left.timeline.startFrame < right.timeline.endFrame &&
            right.timeline.startFrame < left.timeline.endFrame,
        ),
      );
      checks.push(check('removeClip:no-new-overlap', !remainingOverlap, {}));
      return checks;
    },
    inverse: () => ({
      operationType: 'restoreSnapshot',
      params: { clips: snapshots },
      note: 'recovery snapshot: re-add these clip snapshots if the removal must be reversed',
      removedTransitionIds: affectedTransitionIds,
    }),
    affected: () => ({ clipIds: params.itemIds, linkedClipIds: [...removed] }),
    mediaIds: [],
  };
}

function planSetVolume(command, ctx) {
  const { params } = command;
  const { timeline } = ctx;
  const clip = clipById(timeline, params.itemId);
  if (!clip) return planFailure(ERROR_CODES.ITEM_NOT_FOUND, `clip "${params.itemId}" does not exist`);
  const previous = clip.volumeDb ?? 0;
  return {
    ok: true,
    steps: [
      () => ({
        note: `set volume of ${clip.id} to ${params.volumeDb} dB`,
        ops: [{ op: 'updateItem', id: clip.id, updates: { volume: params.volumeDb } }],
      }),
    ],
    verify: ({ finalTimeline }) => expectClip(finalTimeline, clip.id, { volumeDb: params.volumeDb }).checks,
    inverse: () => ({
      operationType: 'setVolume',
      params: { itemId: clip.id, volumeDb: previous },
      note: 'restore the previous gain',
    }),
    affected: () => ({ clipIds: [clip.id], linkedClipIds: linkedClipIds(timeline, clip.id) }),
    mediaIds: [],
  };
}

const PLANNERS = {
  addClip: planAddClip,
  moveClip: planMoveClip,
  splitClip: planSplitClip,
  trimClip: planTrimClip,
  removeClip: planRemoveClip,
  setVolume: planSetVolume,
};

/** Plan a validated command against the current timeline. */
export function planCommand(command, ctx) {
  if (!OPERATION_TYPES.includes(command.operationType)) {
    return planFailure(ERROR_CODES.UNSUPPORTED_OPERATION, `unsupported operation ${command.operationType}`);
  }
  return PLANNERS[command.operationType](command, ctx);
}
