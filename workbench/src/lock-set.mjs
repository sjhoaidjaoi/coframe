/**
 * CoFrame LockSet (R00.2.5-T02).
 *
 * A lock is *human review state*: the owner has looked at a clip (or a time
 * range) and declared it finished. From that moment on an AI edit that would
 * change it — directly or as a side effect of another operation — must be
 * refused as a whole. Only a human command may take, release or override a lock.
 *
 * Storage: the LockSet lives inside the authoritative revision sidecar
 * (`edit-state.json` -> `locks`). That is deliberate. The sidecar is written by
 * the same journaled transaction as the timeline, so a batch that fails
 * verification can never leave a half-updated lock state behind, and a crash is
 * repaired by the existing reconcile path instead of a second recovery protocol.
 *
 * This module is pure: no filesystem, no FreeCut, no clock of its own.
 */
import { createHash } from 'node:crypto';

export const LOCK_SET_SCHEMA_VERSION = 'coframe.lock-set/v1';

/** Human review verdicts an entry may carry. */
export const LOCK_KINDS = Object.freeze(['video', 'audio', 'image', 'text', 'range']);

export class LockSetError extends Error {
  constructor(code, message, detail = {}) {
    super(message);
    this.name = 'LockSetError';
    this.code = code;
    this.detail = detail;
  }
}

export function emptyLockSet() {
  return { schemaVersion: LOCK_SET_SCHEMA_VERSION, entries: [] };
}

function isObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/** Deterministic, content-addressed lock id: the same target always yields the same id. */
export function lockIdFor(target) {
  const key = target.itemId
    ? `item:${target.itemId}`
    : `range:${target.trackId}:${target.startFrame}:${target.endFrame}`;
  return `lock-${createHash('sha256').update(key).digest('hex').slice(0, 16)}`;
}

export function lockTargetKey(lock) {
  return lock.itemId ? `item:${lock.itemId}` : `range:${lock.trackId}:${lock.startFrame}:${lock.endFrame}`;
}

/** Stable string form of a value (sorted object keys, array order preserved). */
export function canonicalJson(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map((entry) => canonicalJson(entry)).join(',')}]`;
  const keys = Object.keys(value).sort();
  return `{${keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(',')}}`;
}

/**
 * Validate a persisted LockSet. Unknown *entries* are refused rather than
 * silently dropped: a damaged lock set must not degrade into "nothing is locked".
 */
export function normalizeLockSet(raw) {
  if (raw === undefined || raw === null) return emptyLockSet();
  if (!isObject(raw)) throw new LockSetError('LOCK_SET_INVALID', 'lock set must be an object');
  if (raw.schemaVersion !== LOCK_SET_SCHEMA_VERSION) {
    throw new LockSetError(
      'LOCK_SET_INVALID',
      `lock set schemaVersion must be "${LOCK_SET_SCHEMA_VERSION}" (received ${JSON.stringify(raw.schemaVersion)})`,
    );
  }
  if (!Array.isArray(raw.entries)) throw new LockSetError('LOCK_SET_INVALID', 'lock set entries must be an array');
  const seen = new Set();
  const entries = raw.entries.map((entry, index) => {
    if (!isObject(entry)) throw new LockSetError('LOCK_SET_INVALID', `lock entry ${index} must be an object`);
    if (typeof entry.lockId !== 'string' || entry.lockId.length === 0) {
      throw new LockSetError('LOCK_SET_INVALID', `lock entry ${index} has no lockId`);
    }
    if (seen.has(entry.lockId)) {
      throw new LockSetError('LOCK_SET_INVALID', `duplicate lockId "${entry.lockId}"`);
    }
    seen.add(entry.lockId);
    if (entry.scope === 'item') {
      if (typeof entry.itemId !== 'string' || entry.itemId.length === 0) {
        throw new LockSetError('LOCK_SET_INVALID', `item lock "${entry.lockId}" has no itemId`);
      }
    } else if (entry.scope === 'range') {
      if (typeof entry.trackId !== 'string' || entry.trackId.length === 0) {
        throw new LockSetError('LOCK_SET_INVALID', `range lock "${entry.lockId}" has no trackId`);
      }
      if (!Number.isInteger(entry.startFrame) || !Number.isInteger(entry.endFrame) || entry.endFrame <= entry.startFrame) {
        throw new LockSetError('LOCK_SET_INVALID', `range lock "${entry.lockId}" has an invalid frame range`);
      }
    } else {
      throw new LockSetError('LOCK_SET_INVALID', `lock "${entry.lockId}" has an unknown scope ${JSON.stringify(entry.scope)}`);
    }
    if (!LOCK_KINDS.includes(entry.kind)) {
      throw new LockSetError('LOCK_SET_INVALID', `lock "${entry.lockId}" has an unknown kind ${JSON.stringify(entry.kind)}`);
    }
    if (typeof entry.lockedAt !== 'string' || Number.isNaN(Date.parse(entry.lockedAt))) {
      throw new LockSetError('LOCK_SET_INVALID', `lock "${entry.lockId}" has no valid lockedAt timestamp`);
    }
    return entry;
  });
  return { schemaVersion: LOCK_SET_SCHEMA_VERSION, entries };
}

function clipSnapshot(clip) {
  return {
    mediaId: clip.mediaId ?? null,
    trackId: clip.trackId ?? null,
    kind: clip.kind ?? 'video',
    timeline: {
      startFrame: clip.timeline?.startFrame ?? null,
      endFrame: clip.timeline?.endFrame ?? null,
      durationFrames: clip.timeline?.durationFrames ?? null,
    },
    source: clip.source ? { inFrame: clip.source.inFrame ?? null, outFrame: clip.source.outFrame ?? null } : null,
    volumeDb: clip.volumeDb ?? null,
  };
}

function findClip(timeline, id) {
  return timeline.clips.find((clip) => clip.id === id) ?? null;
}

/**
 * Turn one validated `lockItems` request into LockSet entries.
 * Locking an already locked target is a no-op (`skipped`), never a duplicate.
 */
export function createLocks(state, items, { timeline, actor, source, reason, now }) {
  const lockedAt = new Date(now).toISOString();
  const created = [];
  const skipped = [];
  for (const item of items) {
    const lockId = lockIdFor(item);
    const existing = state.entries.find((entry) => entry.lockId === lockId);
    if (existing) {
      skipped.push({ lockId, reason: 'already-locked' });
      continue;
    }
    if (item.itemId !== undefined) {
      const clip = findClip(timeline, item.itemId);
      if (!clip) {
        return {
          ok: false,
          code: 'ITEM_NOT_FOUND',
          message: `cannot lock "${item.itemId}": the item does not exist in the project timeline`,
        };
      }
      created.push({
        lockId,
        scope: 'item',
        itemId: item.itemId,
        kind: clip.kind === 'audio' ? 'audio' : clip.kind === 'text' ? 'text' : clip.kind === 'image' ? 'image' : 'video',
        lockType: `item:${clip.kind ?? 'video'}`,
        snapshot: clipSnapshot(clip),
        lockedAt,
        lockedBy: actor,
        lockSource: source,
        note: reason ?? null,
      });
      continue;
    }
    const track = timeline.tracks.find((entry) => entry.id === item.trackId);
    if (!track) {
      return {
        ok: false,
        code: 'TRACK_NOT_FOUND',
        message: `cannot lock a range on "${item.trackId}": the track does not exist`,
      };
    }
    created.push({
      lockId,
      scope: 'range',
      trackId: item.trackId,
      startFrame: item.startFrame,
      endFrame: item.endFrame,
      kind: 'range',
      lockType: `range:${track.kind ?? 'video'}`,
      snapshot: { trackId: item.trackId, startFrame: item.startFrame, endFrame: item.endFrame },
      lockedAt,
      lockedBy: actor,
      lockSource: source,
      note: reason ?? null,
    });
  }
  return {
    ok: true,
    created,
    skipped,
    locks: { schemaVersion: LOCK_SET_SCHEMA_VERSION, entries: [...state.entries, ...created] },
  };
}

/** Remove locks by id (or all of them). Unknown ids are reported, never ignored. */
export function releaseLocks(state, { lockIds, all }) {
  if (all) {
    return { ok: true, released: state.entries.map((entry) => entry.lockId), locks: emptyLockSet() };
  }
  const missing = lockIds.filter((id) => !state.entries.some((entry) => entry.lockId === id));
  if (missing.length > 0) {
    return { ok: false, code: 'LOCK_NOT_FOUND', message: `unknown lockId(s): ${missing.join(', ')}` };
  }
  const remove = new Set(lockIds);
  return {
    ok: true,
    released: [...remove],
    locks: { schemaVersion: LOCK_SET_SCHEMA_VERSION, entries: state.entries.filter((entry) => !remove.has(entry.lockId)) },
  };
}

function referencedIds(operationType, params) {
  const ids = new Set();
  switch (operationType) {
    case 'moveClip':
    case 'splitClip':
    case 'trimClip':
    case 'setVolume':
      ids.add(params.itemId);
      break;
    case 'removeClip':
      for (const id of params.itemIds ?? []) ids.add(id);
      break;
    case 'addTransition':
      ids.add(params.leftClipId);
      ids.add(params.rightClipId);
      break;
    default:
      break;
  }
  return ids;
}

function clipRange(clip, trackId, startFrame) {
  const duration = clip?.timeline?.durationFrames ?? 0;
  return {
    trackId: trackId ?? clip?.trackId ?? null,
    startFrame,
    endFrame: startFrame + Math.max(1, duration),
  };
}

/** The timeline span one operation intends to write, or null when it writes nothing positional. */
function operationRange(operationType, params, timeline) {
  switch (operationType) {
    case 'addClip':
    case 'addText': {
      const start = params.startFrame;
      const end = start + Math.max(1, params.durationInFrames ?? 1);
      const trackId = params.trackId ?? null;
      return { trackId, startFrame: start, endFrame: end };
    }
    case 'moveClip': {
      const clip = findClip(timeline, params.itemId);
      return clipRange(clip, params.trackId, params.startFrame);
    }
    case 'splitClip':
    case 'trimClip':
    case 'setVolume': {
      const clip = findClip(timeline, params.itemId);
      return clip ? clipRange(clip, clip.trackId, clip.timeline.startFrame) : null;
    }
    case 'removeClip': {
      const ranges = (params.itemIds ?? [])
        .map((id) => findClip(timeline, id))
        .filter(Boolean)
        .map((clip) => clipRange(clip, clip.trackId, clip.timeline.startFrame));
      return ranges.length === 0 ? null : ranges;
    }
    case 'addTransition': {
      const left = findClip(timeline, params.leftClipId);
      const right = findClip(timeline, params.rightClipId);
      if (!left || !right) return null;
      return {
        trackId: left.trackId,
        startFrame: Math.max(0, right.timeline.startFrame - params.durationInFrames),
        endFrame: right.timeline.startFrame + params.durationInFrames,
      };
    }
    default:
      return null;
  }
}

function overlaps(a, b) {
  if (!a || !b) return false;
  if (a.trackId && b.trackId && a.trackId !== b.trackId) return false;
  return a.startFrame < b.endFrame && b.startFrame < a.endFrame;
}

function asRangeList(range) {
  if (!range) return [];
  return Array.isArray(range) ? range : [range];
}

/**
 * Pre-flight conflicts: does the requested operation, by its own params, touch a
 * locked object? Checked before anything is written so the batch is refused
 * before the first FreeCut action runs.
 */
export function preflightConflicts({ locks, timeline, operationType, params }) {
  const conflicts = [];
  const ids = referencedIds(operationType, params);
  const ranges = asRangeList(operationRange(operationType, params, timeline));
  for (const lock of locks.entries) {
    if (lock.scope === 'item') {
      if (ids.has(lock.itemId)) {
        conflicts.push({
          code: 'LOCKED_RANGE_CONFLICT',
          lockId: lock.lockId,
          reason: 'direct',
          itemId: lock.itemId,
          operationType,
          detail: `${operationType} targets "${lock.itemId}", which is locked (${lock.lockType}, locked ${lock.lockedAt})`,
        });
        continue;
      }
      const clip = findClip(timeline, lock.itemId);
      if (!clip) continue;
      const lockedRange = clipRange(clip, clip.trackId, clip.timeline.startFrame);
      for (const range of ranges) {
        if (overlaps(range, lockedRange)) {
          conflicts.push({
            code: 'LOCKED_RANGE_CONFLICT',
            lockId: lock.lockId,
            reason: 'overlap',
            itemId: lock.itemId,
            operationType,
            detail: `${operationType} would write frames ${range.startFrame}-${range.endFrame} which overlap locked clip "${lock.itemId}" (${lockedRange.startFrame}-${lockedRange.endFrame})`,
          });
          break;
        }
      }
      continue;
    }
    for (const range of ranges) {
      if (overlaps(range, { trackId: lock.trackId, startFrame: lock.startFrame, endFrame: lock.endFrame })) {
        conflicts.push({
          code: 'LOCKED_RANGE_CONFLICT',
          lockId: lock.lockId,
          reason: 'locked-range',
          trackId: lock.trackId,
          operationType,
          detail: `${operationType} would write frames ${range.startFrame}-${range.endFrame} on track "${lock.trackId}", which is inside a locked range (${lock.startFrame}-${lock.endFrame})`,
        });
        break;
      }
    }
  }
  return conflicts;
}

/**
 * Post-edit conflicts: after every operation ran, compare the locked objects
 * against the timeline the transaction started from. This is what catches
 * *indirect* damage — a transition, a neighbouring trim or a re-layout that
 * silently rewrites a locked clip.
 */
export function postEditConflicts({ locks, beforeTimeline, afterTimeline }) {
  const conflicts = [];
  for (const lock of locks.entries) {
    if (lock.scope === 'item') {
      const before = findClip(beforeTimeline, lock.itemId);
      if (!before) continue;
      const after = findClip(afterTimeline, lock.itemId);
      if (!after) {
        conflicts.push({
          code: 'LOCKED_RANGE_CONFLICT',
          lockId: lock.lockId,
          reason: 'indirect-deleted',
          itemId: lock.itemId,
          detail: `locked item "${lock.itemId}" no longer exists after this edit`,
        });
        continue;
      }
      if (canonicalJson(after) !== canonicalJson(before)) {
        conflicts.push({
          code: 'LOCKED_RANGE_CONFLICT',
          lockId: lock.lockId,
          reason: 'indirect-changed',
          itemId: lock.itemId,
          detail: `locked item "${lock.itemId}" changed as a side effect of this edit`,
          before: canonicalJson(before),
          after: canonicalJson(after),
        });
      }
      continue;
    }
    const window = { trackId: lock.trackId, startFrame: lock.startFrame, endFrame: lock.endFrame };
    const pick = (timeline) =>
      timeline.clips
        .filter((clip) => clip.trackId === lock.trackId && overlaps(clipRange(clip, clip.trackId, clip.timeline.startFrame), window))
        .map((clip) => ({ id: clip.id, canonical: canonicalJson(clip) }));
    const before = pick(beforeTimeline);
    const after = pick(afterTimeline);
    const beforeIds = before.map((entry) => entry.id).sort().join(',');
    const afterIds = after.map((entry) => entry.id).sort().join(',');
    if (beforeIds !== afterIds) {
      conflicts.push({
        code: 'LOCKED_RANGE_CONFLICT',
        lockId: lock.lockId,
        reason: 'locked-range-membership',
        trackId: lock.trackId,
        startFrame: lock.startFrame,
        endFrame: lock.endFrame,
        detail: `the set of clips inside locked range ${lock.startFrame}-${lock.endFrame} on track "${lock.trackId}" changed`,
        before: beforeIds,
        after: afterIds,
      });
      continue;
    }
    for (const entry of before) {
      const current = after.find((candidate) => candidate.id === entry.id);
      if (current && current.canonical !== entry.canonical) {
        conflicts.push({
          code: 'LOCKED_RANGE_CONFLICT',
          lockId: lock.lockId,
          reason: 'locked-range-content',
          itemId: entry.id,
          trackId: lock.trackId,
          startFrame: lock.startFrame,
          endFrame: lock.endFrame,
          detail: `clip "${entry.id}" inside locked range ${lock.startFrame}-${lock.endFrame} changed`,
        });
      }
    }
  }
  return conflicts;
}

/** Compact one-line explanation used in command results and logs. */
export function describeConflicts(conflicts) {
  return conflicts.map((entry) => `${entry.code}: ${entry.detail}`).join('; ');
}
