import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..', '..')
const ffmpeg = path.join(root, '.tools', 'ffmpeg', '9.1', 'bin', 'ffmpeg.exe')
const ffprobe = path.join(root, '.tools', 'ffmpeg', '9.1', 'bin', 'ffprobe.exe')

const pairs = [
  {
    name: 'travel-old-vs-r1',
    left: '.tools/r00.1/artifacts/r001-travel-1080p.mp4',
    right: '.tools/r00.1-r1/artifacts/r001-r1-travel-1080p.mp4',
    atSeconds: 5,
  },
  {
    name: 'campus-old-vs-r1',
    left: '.tools/r00.1/artifacts/r001-campus-1080p.mp4',
    right: '.tools/r00.1-r1/artifacts/r001-r1-campus-1080p.mp4',
    atSeconds: 5,
  },
  {
    name: 'vertical-old-vs-r1',
    left: '.tools/r00.1/artifacts/r001-voice-music-1080x1920.mp4',
    right: '.tools/r00.1-r1/artifacts/r001-r1-voice-music-1080x1920.mp4',
    atSeconds: 5,
  },
]

const previewPairs = [
  {
    name: 'travel-preview-vs-r1',
    left: '.tools/r00.1/color-compare/travel-preview-5s.png',
    right: '.tools/r00.1-r1/color-compare/travel-r1-export-5s.png',
  },
  {
    name: 'campus-preview-vs-r1',
    left: '.tools/r00.1/color-compare/campus-preview-5s.png',
    right: '.tools/r00.1-r1/color-compare/campus-r1-export-5s.png',
  },
  {
    name: 'vertical-preview-vs-r1',
    left: '.tools/r00.1/color-compare/vertical-preview-5s.png',
    right: '.tools/r00.1-r1/color-compare/vertical-r1-export-5s.png',
  },
]

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    cwd: root,
    encoding: options.encoding ?? 'utf8',
    maxBuffer: options.maxBuffer ?? 32 * 1024 * 1024,
  })
  if (result.status !== 0) {
    throw new Error(`${path.basename(command)} failed: ${String(result.stderr)}`)
  }
  return options.encoding === 'buffer'
    ? result.stdout
    : `${String(result.stdout ?? '')}${String(result.stderr ?? '')}`
}

function metrics(left, right) {
  const common = [
    '-hide_banner',
    '-i',
    path.resolve(root, left),
    '-i',
    path.resolve(root, right),
  ]
  const ssimText = run(ffmpeg, [...common, '-lavfi', '[0:v][1:v]ssim', '-f', 'null', 'NUL'])
  const psnrText = run(ffmpeg, [...common, '-lavfi', '[0:v][1:v]psnr', '-f', 'null', 'NUL'])
  const ssim = Number(/All:([0-9.]+)/.exec(ssimText)?.[1])
  const psnrRaw = /average:([^\s]+)/.exec(psnrText)?.[1]
  const psnrDb =
    psnrRaw === 'inf'
      ? 'inf'
      : psnrRaw === undefined
        ? null
        : Number(psnrRaw)
  return { ssim, psnrDb }
}

function mediaPairMetrics(item) {
  const leftTemp = path.join(root, '.tools', 'r00.1-r1', 'color-compare', `${item.name}-left.png`)
  const rightTemp = path.join(root, '.tools', 'r00.1-r1', 'color-compare', `${item.name}-right.png`)
  for (const [source, target] of [
    [item.left, leftTemp],
    [item.right, rightTemp],
  ]) {
    run(ffmpeg, [
      '-v',
      'error',
      '-y',
      '-i',
      path.resolve(root, source),
      '-ss',
      String(item.atSeconds),
      '-frames:v',
      '1',
      target,
    ])
  }
  return { ...metrics(leftTemp, rightTemp), leftFrame: leftTemp, rightFrame: rightTemp }
}

function probe(file) {
  return JSON.parse(
    run(ffprobe, [
      '-v',
      'error',
      '-show_entries',
      'stream=width,height,pix_fmt,color_range,color_space,color_transfer,color_primaries',
      '-of',
      'json',
      path.resolve(root, file),
    ]),
  ).streams[0]
}

function rawRgb(file, atSeconds = 0) {
  const info = probe(file)
  const bytes = run(
    ffmpeg,
    [
      '-v',
      'error',
      '-ss',
      String(atSeconds),
      '-i',
      path.resolve(root, file),
      '-frames:v',
      '1',
      '-f',
      'rawvideo',
      '-pix_fmt',
      'rgb24',
      '-',
    ],
    { encoding: 'buffer', maxBuffer: info.width * info.height * 3 + 1024 * 1024 },
  )
  return { info, bytes, width: info.width, height: info.height }
}

function patchMean(frame, x, y, size = 32) {
  const values = [0, 0, 0]
  const left = Math.max(0, x - Math.floor(size / 2))
  const top = Math.max(0, y - Math.floor(size / 2))
  for (let py = top; py < Math.min(frame.height, top + size); py += 1) {
    for (let px = left; px < Math.min(frame.width, left + size); px += 1) {
      const offset = (py * frame.width + px) * 3
      values[0] += frame.bytes[offset]
      values[1] += frame.bytes[offset + 1]
      values[2] += frame.bytes[offset + 2]
    }
  }
  const count = size * size
  return {
    r: Math.round((values[0] / count) * 100) / 100,
    g: Math.round((values[1] / count) * 100) / 100,
    b: Math.round((values[2] / count) * 100) / 100,
  }
}

const patchCoordinates = [
  ['black', 160, 270],
  ['shadow-16', 480, 270],
  ['mid-gray', 800, 270],
  ['highlight-192', 1120, 270],
  ['highlight-240', 1440, 270],
  ['white', 1760, 270],
  ['red', 160, 810],
  ['green', 480, 810],
  ['blue', 800, 810],
  ['yellow', 1120, 810],
  ['cyan', 1440, 810],
  ['magenta', 1760, 810],
]

function colorChartResult(name, source, rendered) {
  const sourceFrame = rawRgb(source)
  const renderedFrame = rawRgb(rendered)
  const patches = patchCoordinates.map(([label, x, y]) => {
    const sourceRgb = patchMean(sourceFrame, x, y)
    const renderedRgb = patchMean(renderedFrame, x, y)
    const delta = ['r', 'g', 'b'].map((channel) => renderedRgb[channel] - sourceRgb[channel])
    return {
      label,
      sourceRgb,
      renderedRgb,
      delta,
      maxAbsDelta: Math.max(...delta.map(Math.abs)),
    }
  })
  return {
    name,
    source,
    rendered,
    sourceProbe: sourceFrame.info,
    renderedProbe: renderedFrame.info,
    patches,
    maxAbsChannelDelta: Math.max(...patches.map((patch) => patch.maxAbsDelta)),
    meanAbsChannelDelta:
      Math.round(
        (patches.reduce(
          (sum, patch) =>
            sum + patch.delta.reduce((channelSum, value) => channelSum + Math.abs(value), 0) / 3,
          0,
        ) /
          patches.length) *
          100,
      ) / 100,
  }
}

const result = {
  schema_version: 'coframe.r001-r1-color-fidelity/v1',
  generated_at_utc: new Date().toISOString(),
  oldVersusR1: pairs.map((item) => ({ name: item.name, ...mediaPairMetrics(item) })),
  previewVersusR1: previewPairs.map((item) => ({ name: item.name, ...metrics(item.left, item.right) })),
  colorCharts: [
    colorChartResult(
      'limited-source-vs-r1',
      '.tools/r00.1-r1/color-sources/color-chart-limited.mp4',
      '.tools/r00.1-r1/color-sources/color-chart-limited-rendered.mp4',
    ),
    colorChartResult(
      'full-source-vs-r1',
      '.tools/r00.1-r1/color-sources/color-chart-full.mp4',
      '.tools/r00.1-r1/color-sources/color-chart-full-rendered.mp4',
    ),
  ],
}

const outputPath = path.join(root, 'docs/coframe-v2/evidence/r001-r1-color-fidelity.json')
fs.mkdirSync(path.dirname(outputPath), { recursive: true })
fs.writeFileSync(outputPath, `${JSON.stringify(result, null, 2)}\n`)
process.stdout.write(`${JSON.stringify(result, null, 2)}\n`)
