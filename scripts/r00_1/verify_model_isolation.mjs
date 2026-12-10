import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(here, '..', '..')
const upstreamRoot = path.join(repositoryRoot, '.tools', 'freecut-upstream')
const require = createRequire(path.join(upstreamRoot, 'package.json'))
const { chromium } = require('playwright')

const forbiddenPatterns = [
  /musicgen/i,
  /clap[-_.]?htsat/i,
  /lfm2?\.?5[-_.]?vl/i,
  /supertonic[-_.]?3/i,
  /moss[-_.]?tts.*\.(?:onnx|bin|safetensors|gguf)$/i,
]
const distRoot = path.join(upstreamRoot, 'dist')
const files = []
for (const entry of fs.readdirSync(distRoot, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile()) continue
  const absolute = path.join(entry.parentPath ?? entry.path, entry.name)
  files.push({
    relativePath: path.relative(distRoot, absolute).replaceAll('\\', '/'),
    byteSize: fs.statSync(absolute).size,
  })
}

const weightFiles = files.filter((entry) =>
  /\.(?:onnx|bin|safetensors|gguf|pt|pth)$/i.test(entry.relativePath),
)
const forbiddenWeights = weightFiles.filter((entry) =>
  forbiddenPatterns.some((pattern) => pattern.test(entry.relativePath)),
)
const allowedBundledWeights = weightFiles.filter((entry) =>
  entry.relativePath.includes('/anime4k_'),
)

const packageJson = JSON.parse(fs.readFileSync(path.join(upstreamRoot, 'package.json'), 'utf8'))
const policySource = fs.readFileSync(
  path.join(upstreamRoot, 'src/config/model-policy.ts'),
  'utf8',
)
const guards = {
  musicgenService: fs
    .readFileSync(path.join(upstreamRoot, 'src/features/editor/services/musicgen-service.ts'), 'utf8')
    .includes('assertModelAllowed(MODEL_POLICY_IDS.musicgenSmall)'),
  clapScoring: fs
    .readFileSync(
      path.join(upstreamRoot, 'src/features/timeline/utils/filler-audio-confidence.ts'),
      'utf8',
    )
    .includes('isModelAllowed(MODEL_POLICY_IDS.clap)'),
  lfmWorker: fs
    .readFileSync(
      path.join(upstreamRoot, 'src/infrastructure/analysis/lfm-scene-worker.ts'),
      'utf8',
    )
    .includes('assertModelAllowed(MODEL_POLICY_IDS.lfm25Vl)'),
  supertonic: fs
    .readFileSync(
      path.join(upstreamRoot, 'src/features/editor/services/supertonic-tts-service.ts'),
      'utf8',
    )
    .includes('isModelAllowed(MODEL_POLICY_IDS.supertonic3)'),
  moss: fs
    .readFileSync(path.join(upstreamRoot, 'src/features/editor/services/moss-tts-service.ts'), 'utf8')
    .includes('isModelAllowed(MODEL_POLICY_IDS.mossTts)'),
}

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: [
    '--enable-unsafe-webgpu',
    '--enable-features=Vulkan',
    '--ignore-gpu-blocklist',
    '--use-angle=d3d11',
  ],
})
const externalModelRequests = []
try {
  const page = await browser.newPage()
  page.on('request', (request) => {
    const url = request.url()
    if (/huggingface\.co|cdn-lfs|\.onnx(?:\?|$)|\.safetensors(?:\?|$)/i.test(url)) {
      externalModelRequests.push(url)
    }
  })
  await page.goto('http://127.0.0.1:4174/', { waitUntil: 'networkidle', timeout: 60_000 })
  const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first()
  if ((await start.count()) > 0) {
    await start.click()
    await page.waitForTimeout(1_000)
  }
} finally {
  await browser.close()
}

const report = {
  schema_version: 'coframe.r001-r1-model-isolation/v1',
  generated_at_utc: new Date().toISOString(),
  mode: 'coframe',
  scripts: {
    dev: packageJson.scripts['dev:coframe'],
    build: packageJson.scripts['build:coframe'],
    preview: packageJson.scripts['preview:coframe'],
  },
  policy: {
    hasMusicGenNonCommercialBlock: policySource.includes(
      "[MODEL_POLICY_IDS.musicgenSmall]: 'BLOCKED_NONCOMMERCIAL'",
    ),
    hasClapUnverifiedBlock: policySource.includes(
      "[MODEL_POLICY_IDS.clap]: 'UNVERIFIED_LICENSE'",
    ),
    hasLfmReviewBlock: policySource.includes(
      "[MODEL_POLICY_IDS.lfm25Vl]: 'POLICY_REVIEW_REQUIRED'",
    ),
    guards,
  },
  productionAssets: {
    totalFiles: files.length,
    weightFileCount: weightFiles.length,
    forbiddenWeightCount: forbiddenWeights.length,
    forbiddenWeights,
    allowedBundledWeights,
  },
  browserStartup: {
    previewUrl: 'http://127.0.0.1:4174/',
    externalModelRequestCount: externalModelRequests.length,
    externalModelRequests,
  },
}

const failed =
  forbiddenWeights.length > 0 ||
  externalModelRequests.length > 0 ||
  !Object.values(report.policy).every((value) =>
    typeof value === 'boolean' ? value : Object.values(value).every(Boolean),
  )

process.stdout.write(`${JSON.stringify({ ...report, result: failed ? 'FAIL' : 'PASS' }, null, 2)}\n`)
if (failed) process.exitCode = 1
