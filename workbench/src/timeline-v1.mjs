/**
 * CoFrameTimeline/v1 projection adapter.
 *
 * The authoritative edit state stays the FreeCut project document plus its real
 * timeline action layer (see ADR-014). This module only *reads* that document and
 * projects it into the versioned CoFrameTimeline/v1 shape with canonical
 * microsecond time, stable ids, explicit media linkage and explicit source
 * in/out. It never writes and never mutates the FreeCut document.
 *
 * `timelineStateHash` produces the deterministic digest used for revision
 * bookkeeping and external-change detection.
 */
import { createHash } from 'node:crypto';
import { framesToUs, isRational, rational, rationalToNumber, usToFrames } from './time.mjs';

export const TIMELINE_SCHEMA_VERSION = 'coframe.timeline/v1';

const CLIP_KINDS = new Set(['video', 'audio', 'image', 'text', 'subtitle']);

function requireTimeline(project) {
  if (!project || typeof project !== 'object') throw new TypeError('project must be an object');
  if (!project.timeline || typeof project.timeline !== 'object') {
    throw new TypeError('project.timeline is missing');
  }
  return project.timeline;
}

/** Canonical project frame rate: integer `metadata.fps` or explicit rational. */
export function projectRate(project) {
  const metadata = project?.metadata ?? {};
  if (isRational(metadata.fpsRational)) return rational(metadata.fpsRational.num, metadata.fpsRational.den);
  const fps = metadata.fps;
  if (!Number.isInteger(fps) || fps <= 0) {
    throw new TypeError('project.metadata.fps must be a positive integer or metadata.fpsRational must be set');
  }
  return rational(fps, 1);
}

function numberOf(value, fallback = 0) {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function sourceRateFor(item, projectR) {
  const sourceFps = item.sourceFps;
  if (Number.isInteger(sourceFps) && sourceFps > 0) return rational(sourceFps, 1);
  return projectR;
}

function clipKind(item) {
  const kind = typeof item.type === 'string' ? item.type : 'unknown';
  return CLIP_KINDS.has(kind) ? kind : kind;
}

function projectClip(item, projectR, tracksById) {
  const startFrame = numberOf(item.from);
  const durationFrames = numberOf(item.durationInFrames);
  const startUs = framesToUs(startFrame, projectR);
  const durationUs = framesToUs(durationFrames, projectR);
  const sourceR = sourceRateFor(item, projectR);
  const hasSource = Number.isFinite(item.sourceStart) || Number.isFinite(item.sourceEnd);
  const sourceInFrame = hasSource ? numberOf(item.sourceStart) : null;
  const sourceOutFrame = hasSource ? numberOf(item.sourceEnd) : null;
  const track = tracksById.get(item.trackId);
  const kind = clipKind(item);

  return {
    id: item.id,
    kind,
    trackId: item.trackId,
    trackKind: track?.kind ?? 'video',
    label: item.label ?? '',
    mediaId: item.mediaId ?? null,
    linkedGroupId: item.linkedGroupId ?? null,
    // R00.2.5-T01: text content and style are authoritative state, so they are
    // part of the projection (and therefore of the edit-state hash).
    ...(kind === 'text'
      ? {
          text: {
            content: item.text ?? '',
            fontSize: numberOf(item.fontSize, 80),
            fontFamily: item.fontFamily ?? null,
            fontWeight: item.fontWeight ?? null,
            textAlign: item.textAlign ?? null,
            verticalAlign: item.verticalAlign ?? null,
            color: item.color ?? null,
          },
        }
      : {}),
    timeline: {
      startFrame,
      startUs,
      durationFrames,
      durationUs,
      endFrame: startFrame + durationFrames,
      endUs: framesToUs(startFrame + durationFrames, projectR),
    },
    source: hasSource
      ? {
          fps: { num: sourceR.num, den: sourceR.den },
          inFrame: sourceInFrame,
          outFrame: sourceOutFrame,
          durationFrames:
            sourceInFrame !== null && sourceOutFrame !== null ? sourceOutFrame - sourceInFrame : null,
          inUs: sourceInFrame !== null ? framesToUs(sourceInFrame, sourceR) : null,
          outUs: sourceOutFrame !== null ? framesToUs(sourceOutFrame, sourceR) : null,
        }
      : null,
    speed: numberOf(item.speed, 1),
    volumeDb: numberOf(item.volume, 0),
    transitionIds: [],
  };
}

function projectTransition(transition, projectR, clipsById) {
  const durationFrames = numberOf(transition.durationInFrames);
  const alignment = numberOf(transition.alignment, 0.5);
  let startFrame;
  if (Number.isFinite(transition.startFrame)) {
    startFrame = transition.startFrame;
  } else if (Number.isFinite(transition.from)) {
    startFrame = transition.from;
  } else {
    // FreeCut stores the cut-centred window implicitly: the transition starts
    // `floor(duration * alignment)` frames before the cut.
    const left = clipsById.get(transition.leftClipId);
    const cut = left ? left.timeline.startFrame + left.timeline.durationFrames : 0;
    startFrame = cut - Math.floor(durationFrames * Math.min(1, Math.max(0, alignment)));
  }
  return {
    id: transition.id,
    type: transition.type ?? 'unknown',
    trackId: transition.trackId ?? null,
    leftClipId: transition.leftClipId ?? null,
    rightClipId: transition.rightClipId ?? null,
    alignment,
    presentation: transition.presentation ?? null,
    startFrame,
    startUs: framesToUs(startFrame, projectR),
    durationFrames,
    durationUs: framesToUs(durationFrames, projectR),
  };
}

/** Group clips that share a FreeCut `linkedGroupId` into explicit linked groups. */
export function linkedGroupsFromClips(clips) {
  const groups = new Map();
  for (const clip of clips) {
    if (!clip.linkedGroupId) continue;
    const existing = groups.get(clip.linkedGroupId);
    if (existing) existing.clipIds.push(clip.id);
    else groups.set(clip.linkedGroupId, { id: clip.linkedGroupId, clipIds: [clip.id] });
  }
  return [...groups.values()]
    .map((group) => {
      const members = clips.filter((clip) => group.clipIds.includes(clip.id));
      return {
        id: group.id,
        clipIds: [...group.clipIds].sort(),
        kinds: [...new Set(members.map((clip) => clip.kind))].sort(),
        mediaIds: [...new Set(members.map((clip) => clip.mediaId).filter(Boolean))].sort(),
      };
    })
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

/**
 * Project a FreeCut project document into CoFrameTimeline/v1.
 * @param {object} project FreeCut project document (authoritative).
 * @param {{revision?: number, stateHash?: string}} [meta]
 */
export function toTimelineV1(project, meta = {}) {
  const timeline = requireTimeline(project);
  const rate = projectRate(project);
  const tracks = Array.isArray(timeline.tracks) ? timeline.tracks : [];
  const tracksById = new Map(tracks.map((track) => [track.id, track]));
  const items = Array.isArray(timeline.items) ? timeline.items : [];
  const clips = items
    .map((item) => projectClip(item, rate, tracksById))
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const clipsById = new Map(clips.map((clip) => [clip.id, clip]));
  const transitions = (Array.isArray(timeline.transitions) ? timeline.transitions : [])
    .map((transition) => projectTransition(transition, rate, clipsById))
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

  const clipById = new Map(clips.map((clip) => [clip.id, clip]));
  const transitionIdsByClip = new Map();
  for (const transition of transitions) {
    for (const clipId of [transition.leftClipId, transition.rightClipId]) {
      if (!clipId || !clipById.has(clipId)) continue;
      if (!transitionIdsByClip.has(clipId)) transitionIdsByClip.set(clipId, new Set());
      transitionIdsByClip.get(clipId).add(transition.id);
    }
  }
  for (const [clipId, ids] of transitionIdsByClip) {
    clipById.get(clipId).transitionIds = [...ids].sort();
  }

  return {
    schemaVersion: TIMELINE_SCHEMA_VERSION,
    project: {
      id: project.id,
      name: project.name ?? '',
      canvas: {
        width: numberOf(project.metadata?.width, 0),
        height: numberOf(project.metadata?.height, 0),
      },
      rate: { num: rate.num, den: rate.den },
      rateNumber: rationalToNumber(rate),
      sourceDocument: {
        schema: 'freecut.project',
        schemaVersion: project.schemaVersion ?? null,
        updatedAt: project.updatedAt ?? null,
      },
    },
    timeBase: { unit: 'microsecond', ticksPerSecond: 1_000_000 },
    tracks: tracks
      .map((track) => ({
        id: track.id,
        name: track.name ?? '',
        kind: track.kind ?? 'video',
        order: numberOf(track.order),
        locked: Boolean(track.locked),
        muted: Boolean(track.muted),
        visible: track.visible !== false,
        volumeDb: numberOf(track.volume, 0),
      }))
      .sort((a, b) => a.order - b.order || (a.id < b.id ? -1 : 1)),
    clips,
    transitions,
    linkedGroups: linkedGroupsFromClips(clips),
    revision: { value: meta.revision ?? null, stateHash: meta.stateHash ?? null },
    extensions: {
      'freecut.project': {
        currentFrame: numberOf(timeline.currentFrame),
        zoomLevel: numberOf(timeline.zoomLevel, 1),
        masterBusDb: numberOf(timeline.masterBusDb, 0),
      },
    },
  };
}

/** Stable canonical JSON (sorted object keys, arrays ordered by caller). */
export function canonicalJson(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value ?? null);
  if (Array.isArray(value)) return `[${value.map((entry) => canonicalJson(entry)).join(',')}]`;
  const keys = Object.keys(value).sort();
  return `{${keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(',')}}`;
}

/**
 * Digest of the edit-relevant timeline state. Excludes volatile editor UI
 * fields (current frame, zoom, updatedAt) so those never look like edits.
 */
export function timelineStateHash(project) {
  const timeline = toTimelineV1(project);
  const digestInput = {
    // Only edit-relevant identity: a rename or an updatedAt bump is not an edit.
    project: {
      id: timeline.project.id,
      canvas: timeline.project.canvas,
      rate: timeline.project.rate,
    },
    tracks: timeline.tracks,
    clips: timeline.clips,
    transitions: timeline.transitions,
    linkedGroups: timeline.linkedGroups,
  };
  return `sha256:${createHash('sha256').update(canonicalJson(digestInput)).digest('hex')}`;
}

/** Convenience lookup helper used by command planning and verification. */
export function clipsByGroup(timelineV1, groupId) {
  return timelineV1.clips.filter((clip) => clip.linkedGroupId === groupId);
}

/** Look up a media clip's linked sibling ids (including itself). */
export function linkedClipIds(timelineV1, clipId) {
  const clip = timelineV1.clips.find((entry) => entry.id === clipId);
  if (!clip) return [];
  if (!clip.linkedGroupId) return [clip.id];
  return timelineV1.clips
    .filter((entry) => entry.linkedGroupId === clip.linkedGroupId)
    .map((entry) => entry.id);
}

/** Convert a canonical microsecond instant to the project frame grid. */
export function usToProjectFrame(us, timelineV1) {
  return usToFrames(us, rational(timelineV1.project.rate.num, timelineV1.project.rate.den));
}
