import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(here, '..', '..')
const upstreamRoot = path.join(repositoryRoot, '.tools', 'freecut-upstream')
const require = createRequire(path.join(upstreamRoot, 'package.json'))
const { chromium } = require('playwright')

const url = process.argv[2] ?? 'http://127.0.0.1:4173/'
const screenshot = process.argv[3]
const action = process.env.R001_UI_ACTION ?? 'none'
const startedAt = performance.now()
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
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const consoleErrors = []
  const pageErrors = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => pageErrors.push(error.message))
  const response = await page.goto(url, { waitUntil: 'networkidle', timeout: 60_000 })
  await page.waitForTimeout(1500)
  if (action === 'start') {
    const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first()
    if ((await start.count()) === 0) throw new Error('Start editor link not found')
    await start.click()
    await page.waitForTimeout(1500)
  }
  const navigation = await page.evaluate(() => {
    const entry = performance.getEntriesByType('navigation')[0]
    return entry
      ? {
          domContentLoadedMs: entry.domContentLoadedEventEnd,
          loadMs: entry.loadEventEnd,
          transferSize: entry.transferSize,
          decodedBodySize: entry.decodedBodySize,
        }
      : null
  })
  const visible = await page.evaluate(() => ({
    title: document.title,
    headings: [...document.querySelectorAll('h1,h2')]
      .map((element) => element.textContent?.trim())
      .filter(Boolean),
    buttons: [...document.querySelectorAll('button')]
      .map((element) => element.textContent?.trim())
      .filter(Boolean),
    bodyText: document.body.innerText.replace(/\s+/g, ' ').trim().slice(0, 2000),
  }))
  if (screenshot) {
    const outputPath = path.resolve(repositoryRoot, screenshot)
    fs.mkdirSync(path.dirname(outputPath), { recursive: true })
    await page.screenshot({ path: outputPath, fullPage: true })
  }
  process.stdout.write(
    `${JSON.stringify(
      {
        schema_version: 'coframe.r001-ui-smoke/v1',
        url,
        action,
        httpStatus: response?.status() ?? null,
        wallTimeMs: Math.round((performance.now() - startedAt) * 100) / 100,
        navigation,
        visible,
        screenshot: screenshot ?? null,
        consoleErrors,
        pageErrors,
      },
      null,
      2,
    )}\n`,
  )
} finally {
  await browser.close()
}
