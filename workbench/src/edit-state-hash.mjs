/**
 * Authoritative edit-state fingerprint (R00.2-R1).
 *
 * `timelineStateHash` in `timeline-v1.mjs` is a digest of the *lossy* AI-facing
 * projection: it only sees the fields CoFrameTimeline/v1 exposes. An independent
 * review reproduced that editing `items[].transform.x` in a real FreeCut project
 * document left that digest unchanged, which silently defeats revision
 * protection: two different edit states would share one revision.
 *
 * This module fingerprints the **whole FreeCut project document** instead, with
 * an explicit, documented exclusion list for fields that carry no edit meaning
 * (playhead, view zoom/scroll, timestamps, derived preview caches). Everything
 * else — including fields this code has never heard of — is covered, so a new
 * upstream editing property cannot silently escape concurrency protection.
 *
 * It is still read-only: the FreeCut document remains the single writable
 * timeline (ADR-014). Nothing here writes.
 */
import { createHash } from 'node:crypto';
import { canonicalJson } from './timeline-v1.mjs';

export const EDIT_STATE_HASH_VERSION = 'coframe.edit-state-hash/v2';

/**
 * Exclusion rules. A key is dropped only when it appears at the documented
 * parent context. Anything not listed here is INCLUDED.
 */
export const EDIT_STATE_HASH_EXCLUSIONS = Object.freeze({
  // Project-level metadata with no render/edit meaning.
  project: Object.freeze(['createdAt', 'updatedAt', 'name', 'description', 'thumbnail', 'thumbnailId']),
  // Playhead and viewport state.
  timeline: Object.freeze(['currentFrame', 'zoomLevel', 'scrollPosition']),
  // Editor lane height (layout only).
  track: Object.freeze(['height']),
  // Derived caches that are regenerated from media, never authored.
  item: Object.freeze(['thumbnailUrl', 'waveformData']),
});

/**
 * Why each exclusion is safe (audited against the fixed FreeCut commit
 * 5ceeeb388eef5423640b7db157706274bf1b8165):
 *
 * - createdAt / updatedAt: timestamps. `updatedAt` is rewritten on every save.
 * - name / description: project labelling; renaming is not a timeline edit and
 *   never changes preview or export output. Recorded as an explicit contract.
 * - thumbnail / thumbnailId: derived cover image.
 * - timeline.currentFrame / zoomLevel / scrollPosition: playhead and viewport.
 * - tracks[].height: editor lane height; does not participate in rendering.
 * - items[].thumbnailUrl / items[].waveformData: derived caches.
 *
 * Everything else is covered, including: track state (locked/muted/solo/
 * visible/volume/syncLock/audioEq/order/parentTrackId), item geometry and
 * source window, transform + transformParent, crop, cornerPin, masks, effects,
 * motionModifiers/motionLayers, blendMode, text and text style fields,
 * transcriptCaptions, audio volume/fades/fade curves/pitch/EQ/ducking,
 * video fades, speed/isReversed/reverseConform*, transitions, keyframes,
 * markers, in/out points, masterBusDb, busAudioEq and nested compositions.
 */
function isExcluded(parentPath, key) {
  const parent = parentPath.length > 0 ? parentPath[parentPath.length - 1] : null;
  if (parentPath.length === 0) return EDIT_STATE_HASH_EXCLUSIONS.project.includes(key);
  if (parent === 'timeline') return EDIT_STATE_HASH_EXCLUSIONS.timeline.includes(key);
  if (parent === 'tracks') return EDIT_STATE_HASH_EXCLUSIONS.track.includes(key);
  if (parent === 'items') return EDIT_STATE_HASH_EXCLUSIONS.item.includes(key);
  return false;
}

function sanitize(node, parentPath) {
  if (Array.isArray(node)) return node.map((entry) => sanitize(entry, parentPath));
  if (node && typeof node === 'object') {
    const out = {};
    for (const key of Object.keys(node).sort()) {
      if (isExcluded(parentPath, key)) continue;
      out[key] = sanitize(node[key], [...parentPath, key]);
    }
    return out;
  }
  return node;
}

/**
 * The exact object that is hashed. Exposed so tests and audit documents can
 * assert what is covered instead of trusting a comment.
 *
 * The input is normalized through a JSON round-trip first: an in-memory
 * document may carry `undefined` values that `JSON.stringify` drops when it is
 * written to disk. Hashing the in-memory shape would then disagree with the
 * stored document and manufacture a phantom revision conflict.
 */
export function editStateDigestInput(project) {
  if (!project || typeof project !== 'object') throw new TypeError('project must be an object');
  const normalized = JSON.parse(JSON.stringify(project));
  return sanitize(normalized, []);
}

/**
 * Authoritative digest of the edit state.
 * @returns {string} `sha256:<hex>`
 */
export function authoritativeEditStateHash(project) {
  const input = editStateDigestInput(project);
  return `sha256:${createHash('sha256').update(canonicalJson(input)).digest('hex')}`;
}

/** True when a stored hash string was produced by this version. */
export function isAuthoritativeHash(value) {
  return typeof value === 'string' && value.startsWith('sha256:') && value.length === 71;
}
