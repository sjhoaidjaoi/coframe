#!/usr/bin/env node
/**
 * CoFrame standard-media quality check (R00.2.5-T02, task A-09).
 *
 * Probes every original in a standard media library, decodes it end to end and
 * measures black / frozen / blurred stretches with FFmpeg. The output is
 * evidence for a *human* review: the script never admits an asset to the
 * library by itself, it only says PASS_CANDIDATE, REVIEW_REQUIRED or FAILED.
 *
 * Usage:
 *   node tools/media-quality-check.mjs [--library <dir>] [--ffmpeg <exe>]
 *        [--ffprobe <exe>] [--out <file>] [--previews] [--strict]
 *
 * Defaults: --library media_data/acceptance/HEBTU-Campus-V1
 *           --out     <library>/quality-report.json
 */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..');
const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.mkv', '.m4v', '.avi']);

function parseArgs(argv) {
  const out = { previews: false, strict: false };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    const next = () => {
      index += 1;
      if (index >= argv.length) throw new Error(`${arg} requires a value`);
      return argv[index];
    };
    if (arg === '--library') out.library = next();
    else if (arg === '--ffmpeg') out.ffmpeg = next();
    else if (arg === '--ffprobe') out.ffprobe = next();
    else if (arg === '--out') out.out = next();
    else if (arg === '--previews') out.previews = true;
    else if (arg === '--strict') out.strict = true;
    else throw new Error(`unknown argument ${arg}`);
  }
  return out;
}

function firstExisting(candidates) {
  return candidates.find((candidate) => candidate && fs.existsSync(candidate)) ?? null;
}

function resolveTools(args) {
  const bundled = path.join(REPO_ROOT, '.tools', 'ffmpeg', '9.1', 'bin');
  const ffmpeg = firstExisting([args.ffmpeg, process.env.FFMPEG_PATH, path.join(bundled, 'ffmpeg.exe'), path.join(bundled, 'ffmpeg'), 'ffmpeg']);
  const ffprobe = firstExisting([args.ffprobe, process.env.FFPROBE_PATH, path.join(bundled, 'ffprobe.exe'), path.join(bundled, 'ffprobe'), 'ffprobe']);
  if (!ffmpeg || !ffprobe) {
    throw new Error('ffmpeg/ffprobe not found; pass --ffmpeg/--ffprobe or install the bundled .tools/ffmpeg build');
  }
  return { ffmpeg, ffprobe };
}

function run(tool, args) {
  const result = spawnSync(tool, args, { encoding: 'utf8', maxBuffer: 256 * 1024 * 1024 });
  return {
    status: result.status,
    stdout: result.stdout ?? '',
    stderr: result.stderr ?? '',
    error: result.error ? String(result.error.message) : null,
  };
}

function sha256(file) {
  const hash = createHash('sha256');
  const fd = fs.openSync(file, 'r');
  try {
    const buffer = Buffer.allocUnsafe(4 * 1024 * 1024);
    let read = 0;
    while ((read = fs.readSync(fd, buffer, 0, buffer.length, null)) > 0) hash.update(buffer.subarray(0, read));
  } finally {
    fs.closeSync(fd);
  }
  return hash.digest('hex');
}

function probe(ffprobe, file) {
  const result = run(ffprobe, ['-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', file]);
  if (result.status !== 0) return { ok: false, error: (result.stderr || result.error || 'ffprobe failed').trim() };
  const parsed = JSON.parse(result.stdout);
  const streams = parsed.streams ?? [];
  const video = streams.find((stream) => stream.codec_type === 'video') ?? null;
  const audio = streams.find((stream) => stream.codec_type === 'audio') ?? null;
  const fpsRaw = video?.avg_frame_rate ?? video?.r_frame_rate ?? '0/0';
  const [num, den] = fpsRaw.split('/').map((value) => Number(value));
  return {
    ok: true,
    durationSeconds: Number(parsed.format?.duration ?? 0),
    bitrateBps: Number(parsed.format?.bit_rate ?? 0),
    sizeBytes: Number(parsed.format?.size ?? 0),
    formatName: parsed.format?.format_name ?? null,
    video: video
      ? {
          codec: video.codec_name ?? null,
          width: video.width ?? null,
          height: video.height ?? null,
          fps: den > 0 ? Number((num / den).toFixed(3)) : null,
          pixFmt: video.pix_fmt ?? null,
          colorSpace: video.color_space ?? null,
          colorRange: video.color_range ?? null,
          profile: video.profile ?? null,
          frames: video.nb_frames ?? null,
        }
      : null,
    audio: audio
      ? { codec: audio.codec_name ?? null, sampleRate: Number(audio.sample_rate ?? 0), channels: audio.channels ?? null }
      : null,
  };
}

function detectFilter(ffmpeg, file, filterArgs) {
  const result = run(ffmpeg, ['-hide_banner', '-nostats', '-i', file, '-an', '-vf', filterArgs, '-f', 'null', '-']);
  return { status: result.status, log: `${result.stdout}\n${result.stderr}` };
}

function parseBlack(log) {
  const intervals = [];
  const pattern = /black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)/g;
  let match = pattern.exec(log);
  while (match) {
    intervals.push({ start: Number(match[1]), end: Number(match[2]), duration: Number(match[3]) });
    match = pattern.exec(log);
  }
  return intervals;
}

function parseBlur(log) {
  const values = [];
  const pattern = /blur=([\d.]+)/g;
  let match = pattern.exec(log);
  while (match) {
    values.push(Number(match[1]));
    match = pattern.exec(log);
  }
  return values;
}

function parseFreeze(log) {
  const intervals = [];
  const pattern = /freeze_start:\s*([\d.]+)[\s\S]*?freeze_duration:\s*([\d.]+)/g;
  let match = pattern.exec(log);
  while (match) {
    intervals.push({ start: Number(match[1]), duration: Number(match[2]) });
    match = pattern.exec(log);
  }
  return intervals;
}

function median(values) {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}

function extractPreviews(ffmpeg, file, dir, durationSeconds) {
  fs.mkdirSync(dir, { recursive: true });
  const stamps = [0.1, 0.33, 0.66, 0.9].map((ratio) => Math.max(0, durationSeconds * ratio));
  const frames = [];
  for (const [index, stamp] of stamps.entries()) {
    const target = path.join(dir, `frame-${index + 1}-${stamp.toFixed(2)}s.jpg`);
    const result = run(ffmpeg, ['-hide_banner', '-nostats', '-y', '-ss', stamp.toFixed(3), '-i', file, '-frames:v', '1', '-q:v', '3', target]);
    if (result.status === 0 && fs.existsSync(target)) frames.push(target);
  }
  return frames;
}

/** Turn raw metrics into a review verdict. Thresholds are heuristics, never a pass/fail by themselves. */
function verdictOf(asset, requirements) {
  const reasons = [];
  if (!asset.probe) return { verdict: 'FAILED', reasons: ['probe failed'] };
  const { video } = asset.probe;
  if (!video) return { verdict: 'FAILED', reasons: ['no video stream'] };
  if (video.width < requirements.minimumWidth || video.height < requirements.minimumHeight) {
    reasons.push(`resolution ${video.width}x${video.height} is below ${requirements.minimumWidth}x${requirements.minimumHeight}`);
  }
  if (!(video.fps >= requirements.minimumFps)) reasons.push(`fps ${video.fps} is below ${requirements.minimumFps}`);
  if (!(asset.probe.durationSeconds >= requirements.minimumDurationSecondsPerClip)) {
    reasons.push(`duration ${asset.probe.durationSeconds.toFixed(2)}s is below ${requirements.minimumDurationSecondsPerClip}s`);
  }
  if (asset.decode.status !== 0) reasons.push('decode pass reported errors');
  if (reasons.length > 0) return { verdict: 'FAILED', reasons };
  if (asset.metrics.blackIntervals.length > 0) reasons.push(`black intervals: ${asset.metrics.blackIntervals.length}`);
  if (asset.metrics.freezeIntervals.length > 0) reasons.push(`frozen intervals: ${asset.metrics.freezeIntervals.length}`);
  if (asset.metrics.blurMedian !== null && asset.metrics.blurMedian >= 0.5) {
    reasons.push(`median blur score ${asset.metrics.blurMedian} needs a visual check against a reference frame`);
  }
  return { verdict: reasons.length > 0 ? 'REVIEW_REQUIRED' : 'PASS_CANDIDATE', reasons };
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const library = path.resolve(args.library ?? path.join(REPO_ROOT, 'media_data', 'acceptance', 'HEBTU-Campus-V1'));
  const manifestPath = path.join(library, 'manifest.json');
  const manifest = fs.existsSync(manifestPath) ? JSON.parse(fs.readFileSync(manifestPath, 'utf8')) : null;
  const requirements = {
    minimumWidth: 1920,
    minimumHeight: 1080,
    minimumFps: 24,
    minimumDurationSecondsPerClip: 5,
    ...(manifest?.requirements ?? {}),
  };
  const tools = resolveTools(args);
  const originals = path.join(library, 'originals');
  const files = fs.existsSync(originals)
    ? fs.readdirSync(originals).filter((name) => VIDEO_EXTENSIONS.has(path.extname(name).toLowerCase())).sort()
    : [];
  const assets = [];
  for (const name of files) {
    const file = path.join(originals, name);
    const assetId = name.replace(/\.[^.]+$/, '');
    const probeResult = probe(tools.ffprobe, file);
    const asset = {
      assetId,
      fileName: name,
      absolutePath: file,
      sizeBytes: fs.statSync(file).size,
      sha256: sha256(file),
      probe: probeResult.ok ? probeResult : null,
      probeError: probeResult.ok ? null : probeResult.error,
      decode: { status: null },
      metrics: { blackIntervals: [], freezeIntervals: [], blurSamples: 0, blurMedian: null },
      previews: [],
      reviewedByHuman: false,
    };
    if (probeResult.ok) {
      const decode = run(tools.ffmpeg, ['-hide_banner', '-nostats', '-v', 'error', '-i', file, '-f', 'null', '-']);
      asset.decode = { status: decode.status, stderr: (decode.stderr || '').trim().slice(0, 4000) };
      const black = detectFilter(tools.ffmpeg, file, 'blackdetect=d=0.5:pix_th=0.10');
      asset.metrics.blackIntervals = parseBlack(black.log);
      const freeze = detectFilter(tools.ffmpeg, file, 'freezedetect=n=0.002:d=1');
      asset.metrics.freezeIntervals = parseFreeze(freeze.log);
      const blur = detectFilter(tools.ffmpeg, file, 'blurdetect=low=0.1:high=0.5');
      const blurValues = parseBlur(blur.log);
      asset.metrics.blurSamples = blurValues.length;
      asset.metrics.blurMedian = median(blurValues);
      if (args.previews) {
        asset.previews = extractPreviews(tools.ffmpeg, file, path.join(library, 'previews', assetId), probeResult.durationSeconds);
      }
    }
    const { verdict, reasons } = verdictOf(asset, requirements);
    asset.quality = { verdict, reasons, reviewedByHuman: false };
    assets.push(asset);
    console.log(`${name}: ${verdict}${reasons.length ? ` (${reasons.join('; ')})` : ''}`);
  }
  const totalDuration = assets.reduce((sum, asset) => sum + (asset.probe?.durationSeconds ?? 0), 0);
  const report = {
    schemaVersion: 'coframe.media-quality-report/v1',
    libraryId: manifest?.libraryId ?? path.basename(library),
    generatedAt: new Date().toISOString(),
    tools: { ffmpeg: tools.ffmpeg, ffprobe: tools.ffprobe },
    requirements,
    summary: {
      originalCount: assets.length,
      totalDurationSeconds: Number(totalDuration.toFixed(3)),
      passCandidates: assets.filter((asset) => asset.quality.verdict === 'PASS_CANDIDATE').length,
      reviewRequired: assets.filter((asset) => asset.quality.verdict === 'REVIEW_REQUIRED').length,
      failed: assets.filter((asset) => asset.quality.verdict === 'FAILED').length,
      meetsMinimumAssetCount: assets.length >= (requirements.minimumAssets ?? 8),
      meetsMinimumDuration: totalDuration >= (requirements.minimumTotalDurationSeconds ?? 90),
      libraryState: manifest?.state ?? 'UNKNOWN',
    },
    note: 'Automatic verdicts are triage only. A human must watch every clip and record reviewedByHuman before an asset enters the library.',
    assets,
  };
  const outFile = path.resolve(args.out ?? path.join(library, 'quality-report.json'));
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  console.log('');
  console.log(`report: ${outFile}`);
  console.log(
    `originals=${report.summary.originalCount} duration=${report.summary.totalDurationSeconds}s ` +
      `pass=${report.summary.passCandidates} review=${report.summary.reviewRequired} failed=${report.summary.failed} ` +
      `minAssets=${report.summary.meetsMinimumAssetCount} minDuration=${report.summary.meetsMinimumDuration}`,
  );
  if (args.strict) {
    const unmet = !report.summary.meetsMinimumAssetCount || !report.summary.meetsMinimumDuration || report.summary.failed > 0;
    process.exit(unmet ? 1 : 0);
  }
}

main();
