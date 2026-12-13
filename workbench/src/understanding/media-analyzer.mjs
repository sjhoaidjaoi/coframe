/**
 * Local, read-only single-video analysis.
 *
 * This is intentionally deterministic and CPU-only: hash, ffprobe metadata,
 * shot cuts, representative JPEG frames, lightweight frame statistics and an
 * audio loudness/silence summary. It never claims scene semantics it cannot
 * prove; semantic labels are supplied later by an authorized model provider.
 */
import fs from 'node:fs';
import path from 'node:path';
import { assertContained, ensureSafeDirectory, readRegularFile } from '../durable-fs.mjs';
import { assertComponent, mediaExists, readMediaMetadata, workspacePaths } from '../workspace.mjs';
import { createLocalUnderstanding, validateUnderstanding } from './contracts.mjs';
import { ERROR_CODES, UnderstandingError, isAbortError } from './errors.mjs';
import {
  analyzeAudio,
  detectShotCuts,
  extractKeyframe,
  extractStatsFrame,
  hashFile,
  listVideoFiles,
  probeMedia,
  resolveToolPaths,
} from './ffmpeg.mjs';
import { analysisPaths, assertSafeKeyframeRelative, saveUnderstanding, writeJob } from './store.mjs';

const MAX_VIDEO_BYTES = 8 * 1024 * 1024 * 1024;
const MAX_SHOTS = 120;
const PROGRESS_STAGES = Object.freeze({
  hash: 8,
  probe: 18,
  scenes: 30,
  keyframesStart: 36,
  keyframesEnd: 78,
  audio: 94,
  persist: 100,
});

function throwIfAborted(signal) {
  if (!signal?.aborted) return;
  const error = new Error('analysis cancelled');
  error.name = 'AbortError';
  error.code = 'ABORT_ERR';
  throw error;
}

function report(onProgress, stage, percent, message) {
  if (typeof onProgress !== 'function') return;
  onProgress({ stage, percent: Math.max(0, Math.min(100, Math.round(percent))), message });
}

export function resolveMediaSource(workspaceRoot, projectId, assetId) {
  assertComponent(projectId, 'projectId');
  assertComponent(assetId, 'assetId');
  if (!mediaExists(workspaceRoot, assetId)) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_NOT_FOUND, `media "${assetId}" has no source file`);
  }
  const mediaDir = workspacePaths(workspaceRoot).mediaDir(assetId);
  const metadata = readMediaMetadata(workspaceRoot, assetId);
  const preferred = metadata?.fileName && path.basename(metadata.fileName) === metadata.fileName
    ? path.join(mediaDir, metadata.fileName)
    : null;
  let file = preferred && fs.existsSync(preferred) ? preferred : null;
  if (!file) {
    const candidates = listVideoFiles(mediaDir);
    if (candidates.length === 0) {
      throw new UnderstandingError(ERROR_CODES.MEDIA_NOT_FOUND, `media "${assetId}" has no supported video file`);
    }
    file = candidates.sort((a, b) => fs.statSync(b).size - fs.statSync(a).size)[0];
  }
  assertContained(mediaDir, file, 'media source');
  const stat = fs.lstatSync(file);
  if (stat.isSymbolicLink()) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_NOT_FOUND, 'media source must not be a symbolic link', { file });
  }
  if (!stat.isFile()) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_NOT_FOUND, 'media source is not a regular file', { file });
  }
  if (stat.size === 0) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_EMPTY, 'media source file is empty', { file });
  }
  if (stat.size > MAX_VIDEO_BYTES) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_TOO_LARGE, 'media source exceeds the 8 GiB safety limit', {
      file,
      bytes: stat.size,
    });
  }
  return { file, metadata, stat };
}

function colorfulness(red, green, blue) {
  const rg = red - green;
  const yb = 0.5 * (red + green) - blue;
  return Math.min(1, Math.sqrt((rg * rg + yb * yb) / (255 * 255)) / 1.2);
}

export function computeFrameQuality(bytes, width, height, durationMs) {
  const pixels = width * height;
  if (bytes.length !== pixels * 3) {
    throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, 'frame statistics buffer has an unexpected size');
  }
  const luma = new Float32Array(pixels);
  let sum = 0;
  let sumSquares = 0;
  let clippedHighlights = 0;
  let clippedShadows = 0;
  let colorSum = 0;
  for (let index = 0; index < pixels; index += 1) {
    const offset = index * 3;
    const red = bytes[offset];
    const green = bytes[offset + 1];
    const blue = bytes[offset + 2];
    const value = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255;
    luma[index] = value;
    sum += value;
    sumSquares += value * value;
    if (red >= 250 && green >= 250 && blue >= 250) clippedHighlights += 1;
    if (red <= 5 && green <= 5 && blue <= 5) clippedShadows += 1;
    colorSum += colorfulness(red, green, blue);
  }
  const brightness = sum / pixels;
  const variance = Math.max(0, sumSquares / pixels - brightness * brightness);
  const contrast = Math.min(1, Math.sqrt(variance) / 0.35);
  let laplacianSquares = 0;
  let count = 0;
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const index = y * width + x;
      const value = 4 * luma[index] - luma[index - 1] - luma[index + 1] - luma[index - width] - luma[index + width];
      laplacianSquares += value * value;
      count += 1;
    }
  }
  const laplacianVariance = count > 0 ? laplacianSquares / count : 0;
  const sharpness = Math.min(1, laplacianVariance / 0.02);
  const flags = [];
  if (brightness < 0.12) flags.push('too_dark');
  if (brightness > 0.9) flags.push('too_bright');
  if (contrast < 0.12) flags.push('low_contrast');
  if (sharpness < 0.12) flags.push('blurry');
  if (durationMs < 800) flags.push('short_shot');
  if (clippedHighlights / pixels > 0.35) flags.push('overexposed');
  if (clippedShadows / pixels > 0.35) flags.push('underexposed');
  const penalty = flags.reduce((total, flag) => total + ({
    too_dark: 25,
    too_bright: 18,
    low_contrast: 12,
    blurry: 26,
    short_shot: 15,
    overexposed: 14,
    underexposed: 14,
  }[flag] ?? 0), 0);
  return {
    score: Math.max(0, Math.min(100, Math.round(100 - penalty - (1 - sharpness) * 8 - (1 - contrast) * 6))),
    brightness: Math.round(brightness * 1000) / 1000,
    contrast: Math.round(contrast * 1000) / 1000,
    sharpness: Math.round(sharpness * 1000) / 1000,
    colorfulness: Math.round((colorSum / pixels) * 1000) / 1000,
    clippedHighlights: Math.round((clippedHighlights / pixels) * 1000) / 1000,
    clippedShadows: Math.round((clippedShadows / pixels) * 1000) / 1000,
    flags,
  };
}

function emptySemanticSegment(shot, keyframe, quality, evidence) {
  return {
    shotId: shot.shotId,
    startMs: shot.startMs,
    endMs: shot.endMs,
    keyframe,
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
    quality,
    semanticSource: 'not_run',
    confidence: 0,
    evidence,
  };
}

/**
 * Analyze one workspace media asset.
 *
 * `force` ignores an existing analysis for the same hash (a manual
 * re-analysis). A changed source hash always lands in a new hash directory.
 */
export async function analyzeClip({
  workspaceRoot,
  projectId,
  assetId,
  repoRoot,
  signal,
  force = false,
  onProgress,
  tools,
}) {
  const root = path.resolve(workspaceRoot);
  const { file, metadata } = resolveMediaSource(root, projectId, assetId);
  const effectiveTools = tools ?? resolveToolPaths({ repoRoot });
  writeJob(root, projectId, assetId, { status: 'running', stage: 'hash', percent: 1, message: 'hashing source' });
  report(onProgress, 'hash', 1, 'hashing source');
  throwIfAborted(signal);
  const sourceHash = hashFile(file, { signal });
  report(onProgress, 'hash', PROGRESS_STAGES.hash, 'source hash computed');

  const paths = analysisPaths(root, projectId, assetId, sourceHash);
  if (!force && fs.existsSync(paths.analysisFile)) {
    try {
      const existing = validateUnderstanding(JSON.parse(readRegularFile(paths.analysisFile, {
        allowMissing: false,
        maxBytes: 16 * 1024 * 1024,
        label: 'cached understanding analysis',
      }).toString('utf8')));
      if (existing.sourceHash === sourceHash && existing.schemaVersion === 'CoFrameClipUnderstanding/v1') {
        for (const segment of existing.sceneSegments) {
          assertSafeKeyframeRelative(segment.keyframe.relativePath);
        }
        report(onProgress, 'cached', 100, 'loaded cached analysis');
        writeJob(root, projectId, assetId, {
          status: 'succeeded',
          stage: 'cached',
          percent: 100,
          sourceHash,
          message: 'cached analysis',
        });
        return { document: existing, cached: true, sourceFile: file, sourceHash, metadata };
      }
    } catch (error) {
      // A corrupt cache is not authority; fall through and regenerate. An
      // unsafe keyframe path, however, is a security rejection, not corruption.
      if (error?.code === ERROR_CODES.KEYFRAME_NOT_FOUND) throw error;
    }
  }

  throwIfAborted(signal);
  writeJob(root, projectId, assetId, {
    status: 'running',
    stage: 'probe',
    percent: PROGRESS_STAGES.probe,
    message: 'probing media',
  });
  report(onProgress, 'probe', PROGRESS_STAGES.probe, 'probing media');
  const probe = await probeMedia(file, { ffprobe: effectiveTools.ffprobe, repoRoot, signal });
  throwIfAborted(signal);

  report(onProgress, 'scenes', PROGRESS_STAGES.scenes, 'detecting shots');
  writeJob(root, projectId, assetId, {
    status: 'running',
    stage: 'scenes',
    percent: PROGRESS_STAGES.scenes,
    sourceHash,
  });
  const shots = await detectShotCuts(file, {
    ffmpeg: effectiveTools.ffmpeg,
    repoRoot,
    durationMs: probe.durationMs,
    signal,
  });
  if (shots.length > MAX_SHOTS) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_TOO_LARGE, `shot count ${shots.length} exceeds ${MAX_SHOTS}`);
  }

  ensureSafeDirectory(root, paths.directory);
  ensureSafeDirectory(root, paths.keyframesDirectory);
  const evidenceReferences = [];
  const segments = [];
  // Keep transient frame data inside the analysis directory. Besides avoiding
  // system-temp ACL surprises on Windows, the frames are guaranteed to be on
  // the same volume as the project and are removed in the finally block.
  const temp = fs.mkdtempSync(path.join(paths.directory, '.quality-'));
  try {
    for (let index = 0; index < shots.length; index += 1) {
      throwIfAborted(signal);
      const shot = shots[index];
      const midpoint = Math.round((shot.startMs + shot.endMs) / 2);
      const relativePath = `keyframes/${shot.shotId}.jpg`;
      const outputFile = assertContained(paths.directory, path.join(paths.directory, relativePath), 'keyframe output');
      const keyframeInfo = await extractKeyframe(file, outputFile, midpoint, {
        ffmpeg: effectiveTools.ffmpeg,
        repoRoot,
        signal,
      });
      const percent = PROGRESS_STAGES.keyframesStart
        + ((index + 1) / shots.length) * (PROGRESS_STAGES.keyframesEnd - PROGRESS_STAGES.keyframesStart);
      report(onProgress, 'keyframes', percent, `extracted keyframe ${index + 1}/${shots.length}`);
      writeJob(root, projectId, assetId, {
        status: 'running',
        stage: 'keyframes',
        percent,
        sourceHash,
        message: `keyframe ${index + 1}/${shots.length}`,
      });
      const statsFile = path.join(temp, `${shot.shotId}.rgb`);
      const frame = await extractStatsFrame(file, statsFile, midpoint, {
        ffmpeg: effectiveTools.ffmpeg,
        repoRoot,
        signal,
      });
      const quality = computeFrameQuality(frame.bytes, frame.width, frame.height, shot.endMs - shot.startMs);
      const shotEvidence = `ev-shot-${shot.shotId}`;
      const keyframeEvidence = `ev-keyframe-${shot.shotId}`;
      const qualityEvidence = `ev-quality-${shot.shotId}`;
      const evidenceEnd = Math.min(probe.durationMs, midpoint + 1);
      evidenceReferences.push(
        {
          id: shotEvidence,
          type: 'local_shot',
          assetId,
          startMs: shot.startMs,
          endMs: shot.endMs,
          shotId: shot.shotId,
          keyframeId: null,
          source: 'ffmpeg scene-change detection (threshold 0.32)',
          description: `locally detected shot ${shot.shotId}`,
        },
        {
          id: keyframeEvidence,
          type: 'local_keyframe',
          assetId,
          startMs: midpoint,
          endMs: evidenceEnd,
          shotId: shot.shotId,
          keyframeId: `kf-${shot.shotId}`,
          source: relativePath,
          description: `representative JPEG frame at ${midpoint} ms`,
        },
        {
          id: qualityEvidence,
          type: 'local_quality',
          assetId,
          startMs: midpoint,
          endMs: evidenceEnd,
          shotId: shot.shotId,
          keyframeId: `kf-${shot.shotId}`,
          source: 'local 160x90 RGB frame statistics',
          description: 'brightness/contrast/sharpness/colour measurements; not a semantic judgement',
        },
      );
      segments.push(emptySemanticSegment(
        shot,
        {
          id: `kf-${shot.shotId}`,
          relativePath,
          timeMs: midpoint,
          width: keyframeInfo.width,
          height: keyframeInfo.height,
          bytes: keyframeInfo.bytes,
          sha256: keyframeInfo.sha256,
        },
        quality,
        [shotEvidence, keyframeEvidence, qualityEvidence],
      ));
    }
  } finally {
    try {
      fs.rmSync(temp, { recursive: true, force: true });
    } catch {
      // Temp cleanup is best-effort.
    }
  }

  throwIfAborted(signal);
  report(onProgress, 'audio', PROGRESS_STAGES.audio, 'analyzing audio');
  writeJob(root, projectId, assetId, {
    status: 'running',
    stage: 'audio',
    percent: PROGRESS_STAGES.audio,
    sourceHash,
  });
  const audioSummary = await analyzeAudio(file, {
    ffmpeg: effectiveTools.ffmpeg,
    repoRoot,
    hasAudio: probe.hasAudio,
    sampleRate: probe.sampleRate,
    channels: probe.channels,
    audioCodec: probe.audioCodec,
    durationMs: probe.durationMs,
    signal,
  });
  throwIfAborted(signal);

  const createdAt = new Date().toISOString();
  const document = createLocalUnderstanding({
    projectId,
    assetId,
    sourceHash,
    media: {
      durationMs: probe.durationMs,
      width: probe.width,
      height: probe.height,
      frameRate: probe.frameRate,
      hasAudio: probe.hasAudio,
      videoCodec: probe.videoCodec,
      audioCodec: probe.audioCodec,
      rotation: probe.rotation,
      fileName: path.basename(file),
      fileBytes: probe.fileBytes,
    },
    segments,
    audioSummary,
    evidenceReferences,
    createdAt,
  });
  report(onProgress, 'persist', PROGRESS_STAGES.persist, 'saving analysis');
  const saved = saveUnderstanding(root, document);
  writeJob(root, projectId, assetId, {
    status: 'succeeded',
    stage: 'complete',
    percent: 100,
    sourceHash,
    message: 'local analysis complete',
  });
  return {
    document: saved.document,
    cached: false,
    sourceFile: file,
    sourceHash,
    metadata,
    probe,
  };
}

/**
 * Mark a failed or cancelled job without touching a previously saved analysis.
 */
export function recordAnalysisFailure(workspaceRoot, projectId, assetId, error, { sourceHash = null } = {}) {
  const cancelled = isAbortError(error);
  return writeJob(workspaceRoot, projectId, assetId, {
    status: cancelled ? 'cancelled' : 'failed',
    stage: cancelled ? 'cancelled' : 'failed',
    percent: 0,
    sourceHash,
    errorCode: cancelled ? ERROR_CODES.ANALYSIS_CANCELLED : (error?.code ?? 'ANALYSIS_FAILED'),
    errorMessage: error?.message ?? String(error),
  });
}
