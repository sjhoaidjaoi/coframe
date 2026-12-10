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

  const capabilities = await page.evaluate(async () => {
    const gpu = navigator.gpu ?? null
    let webgpu = { available: Boolean(gpu), adapter: null }
    if (gpu) {
      try {
        const adapter = await gpu.requestAdapter()
        webgpu = {
          available: Boolean(adapter),
          adapter: adapter
            ? {
                vendor: adapter.info?.vendor ?? null,
                architecture: adapter.info?.architecture ?? null,
                device: adapter.info?.device ?? null,
                description: adapter.info?.description ?? null,
              }
            : null,
          isFallbackAdapter: adapter?.isFallbackAdapter ?? null,
        }
      } catch (error) {
        webgpu.error = String(error)
      }
    }

    async function encodeOne(config) {
      if (typeof VideoEncoder === 'undefined') return { supported: false, encoded: false }
      try {
        const support = await VideoEncoder.isConfigSupported(config)
        if (!support.supported) return { supported: false, encoded: false }
        let chunks = 0
        const encoder = new VideoEncoder({
          output: () => {
            chunks += 1
          },
          error: () => {},
        })
        encoder.configure(config)
        const canvas = new OffscreenCanvas(config.width, config.height)
        const context = canvas.getContext('2d')
        context.fillStyle = '#087f78'
        context.fillRect(0, 0, config.width, config.height)
        const frame = new VideoFrame(canvas, { timestamp: 0, duration: 33_333 })
        encoder.encode(frame, { keyFrame: true })
        frame.close()
        await encoder.flush()
        encoder.close()
        return { supported: true, encoded: chunks > 0, chunks }
      } catch (error) {
        return { supported: false, encoded: false, error: String(error) }
      }
    }

    const base = { width: 320, height: 180, bitrate: 1_000_000, framerate: 30 }
    const codecs = {
      avc: await encodeOne({ ...base, codec: 'avc1.42001f' }),
      hevc: await encodeOne({ ...base, codec: 'hvc1.1.6.L93.B0' }),
      vp9: await encodeOne({ ...base, codec: 'vp09.00.10.08' }),
      av1: await encodeOne({ ...base, codec: 'av01.0.04M.08' }),
    }

    let opfs = { api: false, writeReadDelete: false }
    if (navigator.storage?.getDirectory) {
      opfs.api = true
      try {
        const root = await navigator.storage.getDirectory()
        const name = `.r001-opfs-${crypto.randomUUID()}`
        const handle = await root.getFileHandle(name, { create: true })
        const writable = await handle.createWritable()
        await writable.write('coframe-r001')
        await writable.close()
        opfs.writeReadDelete = (await (await handle.getFile()).text()) === 'coframe-r001'
        await root.removeEntry(name)
      } catch (error) {
        opfs.error = String(error)
      }
    }

    return {
      userAgent: navigator.userAgent,
      language: navigator.language,
      secureContext: window.isSecureContext,
      crossOriginIsolated: window.crossOriginIsolated,
      webgpu,
      webcodecs: {
        videoEncoder: typeof VideoEncoder !== 'undefined',
        videoDecoder: typeof VideoDecoder !== 'undefined',
        encodedCodecs: codecs,
      },
      fileSystemAccess: {
        showDirectoryPicker: typeof window.showDirectoryPicker === 'function',
        showOpenFilePicker: typeof window.showOpenFilePicker === 'function',
      },
      opfs,
      worker: typeof Worker !== 'undefined',
      offscreenCanvas: typeof OffscreenCanvas !== 'undefined',
      indexedDb: typeof indexedDB !== 'undefined',
    }
  })

  process.stdout.write(
    `${JSON.stringify(
      {
        schema_version: 'coframe.r001-browser-capabilities/v1',
        browser: {
          name: 'Google Chrome',
          version: browser.version(),
          channel: 'chrome',
          headless: true,
        },
        capabilities,
      },
      null,
      2,
    )}\n`,
  )
} finally {
  await browser.close()
  await harness.closeServers()
}
