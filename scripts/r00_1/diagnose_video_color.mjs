import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(here, '..', '..')
const upstreamRoot = path.join(repositoryRoot, '.tools', 'freecut-upstream')
const require = createRequire(path.join(upstreamRoot, 'package.json'))
const { chromium } = require('playwright')
const { startHarness } = await import(
  pathToFileURL(path.join(upstreamRoot, 'headless', 'lib', 'render-core.mjs')).href
)

const harness = await startHarness({})
const browser = await chromium.launch({
  channel: 'chrome',
  headless: true,
  args: [
    '--enable-unsafe-webgpu',
    '--enable-features=Vulkan',
    '--ignore-gpu-blocklist',
    '--use-angle=d3d11',
  ],
})

try {
  const page = await browser.newPage()
  await page.goto(harness.harnessUrl, { waitUntil: 'load', timeout: 60_000 })
  const result = await page.evaluate(async () => {
    const width = 320
    const height = 180
    const canvas = new OffscreenCanvas(width, height)
    const context = canvas.getContext('2d')
    context.fillStyle = '#ff0000'
    context.fillRect(0, 0, width / 2, height)
    context.fillStyle = '#00ff00'
    context.fillRect(width / 2, 0, width / 2, height)
    const rgba = new Uint8Array(context.getImageData(0, 0, width, height).data)

    const frameSpecs = [
      {
        id: 'canvas-default',
        create: () => new VideoFrame(canvas, { timestamp: 0, duration: 40_000 }),
      },
      {
        id: 'rgba-explicit-full',
        create: () =>
          new VideoFrame(rgba, {
            format: 'RGBA',
            codedWidth: width,
            codedHeight: height,
            timestamp: 0,
            duration: 40_000,
            colorSpace: {
              primaries: 'bt709',
              transfer: 'iec61966-2-1',
              matrix: 'rgb',
              fullRange: true,
            },
          }),
      },
      {
        id: 'rgba-explicit-limited',
        create: () =>
          new VideoFrame(rgba, {
            format: 'RGBA',
            codedWidth: width,
            codedHeight: height,
            timestamp: 0,
            duration: 40_000,
            colorSpace: {
              primaries: 'bt709',
              transfer: 'iec61966-2-1',
              matrix: 'rgb',
              fullRange: false,
            },
          }),
      },
    ]

    const results = []
    for (const spec of frameSpecs) {
      const encoder = new VideoEncoder({
        output: (chunk, metadata) => {
          results.push({
            id: spec.id,
            chunkType: chunk.type,
            byteLength: chunk.byteLength,
            decoderConfig: metadata.decoderConfig
              ? {
                  codec: metadata.decoderConfig.codec,
                  codedWidth: metadata.decoderConfig.codedWidth,
                  codedHeight: metadata.decoderConfig.codedHeight,
                  colorSpace: metadata.decoderConfig.colorSpace ?? null,
                }
              : null,
          })
        },
        error: (error) => {
          results.push({ id: spec.id, error: String(error) })
        },
      })
      encoder.configure({
        codec: 'avc1.640028',
        width,
        height,
        bitrate: 2_000_000,
        framerate: 25,
        latencyMode: 'quality',
      })
      const frame = spec.create()
      const inputColorSpace = frame.colorSpace.toJSON()
      encoder.encode(frame, { keyFrame: true })
      frame.close()
      await encoder.flush()
      encoder.close()
      const output = results.findLast((entry) => entry.id === spec.id && !entry.error)
      if (output) output.inputColorSpace = inputColorSpace
    }
    return results
  })
  process.stdout.write(
    `${JSON.stringify(
      {
        schema_version: 'coframe.r001-video-color-diagnostic/v1',
        browser: { name: 'Google Chrome', version: browser.version() },
        result,
      },
      null,
      2,
    )}\n`,
  )
} finally {
  await browser.close()
  await harness.closeServers()
}
