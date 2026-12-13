/**
 * FFmpeg/FFprobe boundary.
 *
 * All child processes are invoked with an argument array. Their stdout/stderr
 * are redirected to regular files, never pipes: the Windows sandbox used by
 * CoFrame rejects named-pipe stdio capture. No shell is involved, so media
 * paths, filter strings and model data cannot become shell syntax.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { ERROR_CODES, UnderstandingError, understandingError } from './errors.mjs';

const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi']);

export function resolveToolPaths({ repoRoot, env = process.env } = {}) {
  const ffmpegOverride = env.COFRAME_FFMPEG_PATH ? path.resolve(env.COFRAME_FFMPEG_PATH) : null;
  const ffprobeOverride = env.COFRAME_FFPROBE_PATH ? path.resolve(env.COFRAME_FFPROBE_PATH) : null;
  const bundled = repoRoot ? path.join(repoRoot, '.tools', 'ffmpeg', '9.1', 'bin') : null;
  const ffmpeg = ffmpegOverride ?? (bundled && fs.existsSync(path.join(bundled, 'ffmpeg.exe'))
    ? path.join(bundled, 'ffmpeg.exe')
    : bundled && fs.existsSync(path.join(bundled, 'ffmpeg'))
      ? path.join(bundled, 'ffmpeg')
      : 'ffmpeg');
  const ffprobe = ffprobeOverride ?? (bundled && fs.existsSync(path.join(bundled, 'ffprobe.exe'))
    ? path.join(bundled, 'ffprobe.exe')
    : bundled && fs.existsSync(path.join(bundled, 'ffprobe'))
      ? path.join(bundled, 'ffprobe')
      : 'ffprobe');
  return { ffmpeg, ffprobe };
}

function temporaryDirectory() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-understanding-'));
}

function cleanup(directory) {
  try {
    fs.rmSync(directory, { recursive: true, force: true });
  } catch {
    // Best-effort cleanup only. A leftover temp directory is never project data.
  }
}

function abortError(signal) {
  const reason = signal?.reason;
  if (reason instanceof Error) return reason;
  const error = new Error('analysis cancelled');
  error.name = 'AbortError';
  error.code = 'ABORT_ERR';
  return error;
}

/**
 * Run one tool. Returns {exitCode, signal, stdout, stderr}. A non-zero exit is
 * reported to the caller, which decides whether it is a media error or a bug.
 */
export async function runTool(executable, args, {
  cwd,
  signal,
  timeoutMs = 120000,
  stdoutFile = true,
  label = path.basename(executable),
} = {}) {
  if (signal?.aborted) throw abortError(signal);
  const temp = temporaryDirectory();
  const outPath = path.join(temp, 'stdout.bin');
  const errPath = path.join(temp, 'stderr.txt');
  const outFd = fs.openSync(outPath, 'wx');
  const errFd = fs.openSync(errPath, 'wx');
  let child;
  let timedOut = false;
  let timer;
  try {
    child = spawn(executable, args, {
      cwd,
      windowsHide: true,
      shell: false,
      stdio: ['ignore', outFd, errFd],
    });
  } catch (error) {
    fs.closeSync(outFd);
    fs.closeSync(errFd);
    cleanup(temp);
    throw new UnderstandingError(ERROR_CODES.FFMPEG_NOT_FOUND, `${label} could not be started: ${error.message}`, {
      executable,
    });
  }
  fs.closeSync(outFd);
  fs.closeSync(errFd);

  const terminated = new Promise((resolve, reject) => {
    child.once('error', (error) => {
      reject(new UnderstandingError(ERROR_CODES.FFMPEG_NOT_FOUND, `${label} failed to start: ${error.message}`, {
        executable,
      }));
    });
    child.once('close', (code, closeSignal) => resolve({ code, closeSignal }));
    child.once('exit', () => {
      // `close` follows once the redirected files are closed.
    });
  });

  const kill = () => {
    if (!child.killed) {
      try {
        child.kill('SIGKILL');
      } catch {
        // The process may already be gone.
      }
    }
  };

  const onAbort = () => kill();
  signal?.addEventListener('abort', onAbort, { once: true });
  if (timeoutMs > 0) {
    timer = setTimeout(() => {
      timedOut = true;
      kill();
    }, timeoutMs);
    timer.unref?.();
  }
  try {
    const { code, closeSignal } = await terminated;
    if (signal?.aborted) throw abortError(signal);
    if (timedOut) {
      throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, `${label} timed out after ${timeoutMs} ms`, {
        executable,
        timeoutMs,
      });
    }
    const stdout = stdoutFile ? fs.readFileSync(outPath) : Buffer.alloc(0);
    const stderr = fs.readFileSync(errPath, 'utf8');
    return { exitCode: code, signal: closeSignal, stdout, stderr };
  } finally {
    signal?.removeEventListener('abort', onAbort);
    if (timer) clearTimeout(timer);
    cleanup(temp);
  }
}

function requireSuccess(result, code, label, detail = {}) {
  if (result.exitCode !== 0) {
    throw new UnderstandingError(code, `${label} exited with code ${result.exitCode}`, {
      ...detail,
      stderrTail: result.stderr.slice(-2000),
    });
  }
  return result;
}

export function hashFile(file, { signal, chunkBytes = 1024 * 1024 } = {}) {
  const hash = createHash('sha256');
  const handle = fs.openSync(file, 'r');
  const buffer = Buffer.allocUnsafe(chunkBytes);
  try {
    let position = 0;
    for (;;) {
      if (signal?.aborted) throw abortError(signal);
      const bytes = fs.readSync(handle, buffer, 0, buffer.length, position);
      if (bytes === 0) break;
      hash.update(buffer.subarray(0, bytes));
      position += bytes;
    }
    return hash.digest('hex');
  } finally {
    fs.closeSync(handle);
  }
}

function streamIsAttachedImage(stream) {
  return stream?.disposition?.attached_pic === 1;
}

function parseRate(value) {
  if (typeof value !== 'string') return 0;
  const [numerator, denominator] = value.split('/').map(Number);
  if (Number.isFinite(numerator) && Number.isFinite(denominator) && denominator !== 0) {
    return numerator / denominator;
  }
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : 0;
}

function parseRotation(stream) {
  for (const sideData of stream?.side_data_list ?? []) {
    if (Number.isFinite(sideData.rotation)) return Math.round(sideData.rotation);
  }
  const tag = stream?.tags?.rotate;
  return tag && Number.isFinite(Number(tag)) ? Math.round(Number(tag)) : 0;
}

export async function probeMedia(file, { ffprobe, repoRoot, signal } = {}) {
  const tools = resolveToolPaths({ repoRoot });
  const executable = ffprobe ?? tools.ffprobe;
  const result = await runTool(executable, [
    '-v', 'error',
    '-print_format', 'json',
    '-show_format',
    '-show_streams',
    file,
  ], { signal, timeoutMs: 60000, label: 'ffprobe' });
  requireSuccess(result, ERROR_CODES.MEDIA_PROBE_FAILED, 'ffprobe', { file });
  let parsed;
  try {
    parsed = JSON.parse(result.stdout.toString('utf8'));
  } catch (error) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_PROBE_FAILED, `ffprobe returned invalid JSON: ${error.message}`, { file });
  }
  const streams = Array.isArray(parsed.streams) ? parsed.streams : [];
  const video = streams.find((stream) => stream.codec_type === 'video' && !streamIsAttachedImage(stream));
  const audio = streams.find((stream) => stream.codec_type === 'audio');
  if (!video) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_CORRUPT, 'media has no decodable video stream', { file });
  }
  const durationSeconds = Number(parsed.format?.duration ?? video.duration);
  const frameRate = parseRate(video.avg_frame_rate) || parseRate(video.r_frame_rate);
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_CORRUPT, 'media duration is missing or zero', { file });
  }
  if (!Number.isFinite(frameRate) || frameRate <= 0) {
    throw new UnderstandingError(ERROR_CODES.MEDIA_CORRUPT, 'media frame rate is missing or zero', { file });
  }
  const fileBytes = fs.statSync(file).size;
  if (fileBytes === 0) throw new UnderstandingError(ERROR_CODES.MEDIA_EMPTY, 'media file is empty', { file });
  return {
    durationMs: Math.round(durationSeconds * 1000),
    durationSeconds,
    width: Math.round(Number(video.width)),
    height: Math.round(Number(video.height)),
    frameRate: Math.round(frameRate * 1000) / 1000,
    rotation: parseRotation(video),
    videoCodec: video.codec_name ?? null,
    audioCodec: audio?.codec_name ?? null,
    hasAudio: Boolean(audio),
    sampleRate: audio?.sample_rate ? Number(audio.sample_rate) : null,
    channels: audio?.channels ? Number(audio.channels) : null,
    fileBytes,
    formatName: parsed.format?.format_name ?? null,
    bitrate: Number(parsed.format?.bit_rate ?? 0) || null,
  };
}

export async function detectShotCuts(file, {
  ffmpeg,
  repoRoot,
  durationMs,
  threshold = 0.32,
  minShotMs = 600,
  signal,
} = {}) {
  const executable = ffmpeg ?? resolveToolPaths({ repoRoot }).ffmpeg;
  const filter = `select=gt(scene\\,${threshold}),showinfo`;
  const result = await runTool(executable, [
    '-hide_banner',
    '-nostdin',
    '-v', 'info',
    '-i', file,
    '-an',
    '-vf', filter,
    '-f', 'null',
    '-',
  ], {
    signal,
    timeoutMs: Math.max(120000, Math.ceil(durationMs / 1000) * 3000),
    label: 'ffmpeg scene detection',
  });
  requireSuccess(result, ERROR_CODES.FFMPEG_FAILED, 'ffmpeg scene detection', { file });
  const cuts = [];
  const expression = /pts_time:([0-9]+(?:\.[0-9]+)?)/g;
  let match;
  while ((match = expression.exec(result.stderr)) !== null) {
    const timeMs = Math.round(Number(match[1]) * 1000);
    if (Number.isFinite(timeMs) && timeMs > minShotMs && timeMs < durationMs - minShotMs) {
      cuts.push(timeMs);
    }
  }
  const unique = [...new Set(cuts)].sort((a, b) => a - b);
  const boundaries = [0];
  for (const cut of unique) {
    if (cut - boundaries.at(-1) >= minShotMs) boundaries.push(cut);
  }
  if (durationMs - boundaries.at(-1) >= minShotMs) boundaries.push(durationMs);
  if (boundaries.length === 1) boundaries.push(durationMs);
  return boundaries.slice(1).map((endMs, index) => ({
    shotId: `shot-${String(index + 1).padStart(4, '0')}`,
    startMs: boundaries[index],
    endMs,
  }));
}

function jpegDimensions(file) {
  const bytes = fs.readFileSync(file);
  if (bytes.length < 4 || bytes[0] !== 0xff || bytes[1] !== 0xd8) {
    throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, 'keyframe is not a JPEG image', { file });
  }
  let offset = 2;
  while (offset + 9 < bytes.length) {
    if (bytes[offset] !== 0xff) {
      offset += 1;
      continue;
    }
    const marker = bytes[offset + 1];
    offset += 2;
    if (marker === 0xd8 || marker === 0xd9) continue;
    if (marker >= 0xd0 && marker <= 0xd7) continue;
    const length = bytes.readUInt16BE(offset);
    if (length < 2 || offset + length > bytes.length) break;
    // SOF0..SOF15 except DHT/JPG/DAC carry the frame dimensions.
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      return {
        height: bytes.readUInt16BE(offset + 3),
        width: bytes.readUInt16BE(offset + 5),
      };
    }
    offset += length;
  }
  throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, 'keyframe has no readable JPEG dimensions', { file });
}

export async function extractKeyframe(file, outputFile, timeMs, {
  ffmpeg,
  repoRoot,
  maxWidth = 960,
  signal,
} = {}) {
  const executable = ffmpeg ?? resolveToolPaths({ repoRoot }).ffmpeg;
  const result = await runTool(executable, [
    '-hide_banner',
    '-nostdin',
    '-v', 'error',
    '-ss', (timeMs / 1000).toFixed(3),
    '-i', file,
    '-frames:v', '1',
    '-vf', `scale='min(${maxWidth},iw)':-2`,
    '-q:v', '3',
    '-y',
    outputFile,
  ], { signal, timeoutMs: 60000, label: 'ffmpeg keyframe' });
  requireSuccess(result, ERROR_CODES.FFMPEG_FAILED, 'ffmpeg keyframe', { file, timeMs });
  const stat = fs.statSync(outputFile);
  if (stat.size === 0) throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, 'keyframe is empty', { file, timeMs });
  return { bytes: stat.size, sha256: hashFile(outputFile), ...jpegDimensions(outputFile) };
}

export async function extractStatsFrame(file, outputFile, timeMs, {
  ffmpeg,
  repoRoot,
  width = 160,
  height = 90,
  signal,
} = {}) {
  const executable = ffmpeg ?? resolveToolPaths({ repoRoot }).ffmpeg;
  const result = await runTool(executable, [
    '-hide_banner',
    '-nostdin',
    '-v', 'error',
    '-ss', (timeMs / 1000).toFixed(3),
    '-i', file,
    '-frames:v', '1',
    '-vf', `scale=${width}:${height},format=rgb24`,
    '-f', 'rawvideo',
    '-y',
    outputFile,
  ], { signal, timeoutMs: 60000, label: 'ffmpeg quality frame' });
  requireSuccess(result, ERROR_CODES.FFMPEG_FAILED, 'ffmpeg quality frame', { file, timeMs });
  const bytes = fs.readFileSync(outputFile);
  const expected = width * height * 3;
  if (bytes.length !== expected) {
    throw new UnderstandingError(ERROR_CODES.FFMPEG_FAILED, 'quality frame has an unexpected size', {
      file,
      timeMs,
      expected,
      actual: bytes.length,
    });
  }
  return { bytes, width, height };
}

export async function analyzeAudio(file, {
  ffmpeg,
  repoRoot,
  hasAudio,
  sampleRate,
  channels,
  audioCodec,
  durationMs,
  signal,
} = {}) {
  if (!hasAudio) {
    return {
      hasAudio: false,
      codec: null,
      sampleRate: null,
      channels: null,
      meanDbfs: null,
      maxDbfs: null,
      silenceRatio: null,
      asr: { status: 'not_run', reason: 'no_audio_track' },
    };
  }
  const executable = ffmpeg ?? resolveToolPaths({ repoRoot }).ffmpeg;
  const result = await runTool(executable, [
    '-hide_banner',
    '-nostdin',
    '-v', 'info',
    '-i', file,
    '-vn',
    '-af', 'silencedetect=noise=-35dB:d=0.5,volumedetect',
    '-f', 'null',
    '-',
  ], {
    signal,
    timeoutMs: Math.max(60000, Math.ceil(durationMs / 1000) * 1000),
    label: 'ffmpeg audio analysis',
  });
  requireSuccess(result, ERROR_CODES.FFMPEG_FAILED, 'ffmpeg audio analysis', { file });
  const meanMatch = /mean_volume:\s*(-?[0-9.]+)\s*dB/.exec(result.stderr);
  const maxMatch = /max_volume:\s*(-?[0-9.]+)\s*dB/.exec(result.stderr);
  const silenceDurations = [...result.stderr.matchAll(/silence_duration:\s*([0-9.]+)/g)]
    .map((match) => Number(match[1]))
    .filter(Number.isFinite);
  const silenceSeconds = silenceDurations.reduce((total, value) => total + value, 0);
  return {
    hasAudio: true,
    codec: audioCodec ?? null,
    sampleRate: sampleRate ?? null,
    channels: channels ?? null,
    meanDbfs: meanMatch ? Number(meanMatch[1]) : null,
    maxDbfs: maxMatch ? Number(maxMatch[1]) : null,
    silenceRatio: Math.min(1, Math.round((silenceSeconds / (durationMs / 1000)) * 1000) / 1000),
    asr: { status: 'not_run', reason: 'local_asr_not_part_of_mvp_02_1' },
  };
}

export function listVideoFiles(directory) {
  if (!fs.existsSync(directory)) return [];
  return fs.readdirSync(directory, { withFileTypes: true })
    .filter((entry) => entry.isFile() && VIDEO_EXTENSIONS.has(path.extname(entry.name).toLowerCase()))
    .map((entry) => path.join(directory, entry.name));
}
