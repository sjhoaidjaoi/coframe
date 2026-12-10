import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(here, '..', '..')
const upstreamRoot = path.join(repositoryRoot, '.tools', 'freecut-upstream')
const require = createRequire(path.join(upstreamRoot, 'package.json'))
const { chromium } = require('playwright')

const url = process.env.R001_UI_URL ?? 'http://127.0.0.1:5173/'
const outputDirectory = path.join(repositoryRoot, '.tools', 'r00.1-r1', 'ui-e2e')
fs.mkdirSync(outputDirectory, { recursive: true })
const sampleMedia = path.join(
  repositoryRoot,
  '.tools',
  'phase-07-1',
  'input',
  'legacy-travel-b.mp4',
)
const sampleMediaBase64 = fs.readFileSync(sampleMedia).toString('base64')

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

const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  acceptDownloads: true,
})
await context.addInitScript(
  ({ fileName, fileBase64 }) => {
    const binary = atob(fileBase64)
    const bytes = new Uint8Array(binary.length)
    for (let index = 0; index < binary.length; index += 1) {
      bytes[index] = binary.charCodeAt(index)
    }
    const sampleFile = new File([bytes], fileName, {
      type: 'video/mp4',
      lastModified: 1_765_000_000_000,
    })
    const sampleHandle = {
      kind: 'file',
      name: fileName,
      getFile: async () => sampleFile,
      isSameEntry: async (other) => other === sampleHandle,
      queryPermission: async () => 'granted',
      requestPermission: async () => 'granted',
    }

  Object.defineProperty(window, 'showDirectoryPicker', {
    configurable: true,
    value: async () => {
      const root = await navigator.storage.getDirectory()
      const handle = await root.getDirectoryHandle('coframe-r001-r1-ui', { create: true })
      Object.defineProperties(handle, {
        queryPermission: {
          configurable: true,
          value: async () => 'granted',
        },
        requestPermission: {
          configurable: true,
          value: async () => 'granted',
        },
      })
      return handle
    },
  })
    Object.defineProperty(window, 'showOpenFilePicker', {
      configurable: true,
      value: async () => [sampleHandle],
    })
  },
  { fileName: path.basename(sampleMedia), fileBase64: sampleMediaBase64 },
)

const page = await context.newPage()
const consoleErrors = []
const pageErrors = []
const modelRequests = []
page.on('console', (message) => {
  if (message.type() === 'error') consoleErrors.push(message.text())
})
page.on('pageerror', (error) => pageErrors.push(error.message))
page.on('request', (request) => {
  if (/huggingface\.co|\.onnx(?:\?|$)|\.safetensors(?:\?|$)/i.test(request.url())) {
    modelRequests.push(request.url())
  }
})

const evidence = {
  schema_version: 'coframe.r001-r1-ui-e2e/v1',
  url,
  startedAt: new Date().toISOString(),
  stages: [],
  states: [],
  consoleErrors,
  pageErrors,
  modelRequests,
  screenshots: [],
}

async function snapshot(name) {
  const screenshotPath = path.join(outputDirectory, `${name}.png`)
  await page.screenshot({ path: screenshotPath, fullPage: true })
  evidence.screenshots.push(screenshotPath)
  evidence.stages.push({
    name,
    url: page.url(),
    title: await page.title(),
    text: (await page.locator('body').innerText()).slice(0, 5000),
  })
}

async function captureEditorState(name, extra = {}) {
  const state = await page.evaluate(() => {
    const playhead = document.querySelector('[data-timeline-playhead="ruler"]')
    const playheadRect = playhead?.getBoundingClientRect()
    const items = Array.from(
      document.querySelectorAll('[data-timeline-item][data-item-id]'),
      (element) => {
        const rect = element.getBoundingClientRect()
        return {
          id: element.getAttribute('data-item-id'),
          startFrame: element.getAttribute('data-timeline-start-frame'),
          durationFrames: element.getAttribute('data-timeline-duration-frames'),
          selected: element.getAttribute('data-selected') === 'true',
          x: rect.x,
          y: rect.y,
          width: rect.width,
          height: rect.height,
        }
      },
    )
    const bodyText = document.body.innerText
    const times = bodyText.match(/\d{2}:\d{2}:\d{2}(?::\d{2})?/g) ?? []
    return {
      url: location.href,
      playheadX: playheadRect?.x ?? null,
      times,
      items,
    }
  })
  evidence.states.push({ name, ...state, ...extra })
  return { ...state, ...extra }
}

async function waitForTimelineItemCount(expected, timeout = 30_000) {
  await page.waitForFunction(
    (count) => document.querySelectorAll('[data-timeline-item][data-item-id]').length === count,
    expected,
    { timeout },
  )
}

function assertCondition(condition, message) {
  if (!condition) throw new Error(message)
}

let failure = null
try {
  await page.goto(url, { waitUntil: 'networkidle', timeout: 60_000 })
  await snapshot('01-landing')

  const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first()
  if ((await start.count()) === 0) throw new Error('Start editor link not found')
  await start.click()
  await page.getByRole('heading', { name: /选择你的工作区文件夹|Choose your workspace folder/i }).waitFor()
  await snapshot('02-workspace-gate')

  const pick = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first()
  if ((await pick.count()) === 0) throw new Error('Workspace folder button not found')
  await pick.click()
  await page.waitForURL(/\/projects(?:\/|$)/, { timeout: 30_000 })
  await page.waitForTimeout(1_500)
  await snapshot('03-projects')

  const createFirst = page.getByText(/创建第一个项目|Create your first project/i).first()
  if ((await createFirst.count()) === 0) throw new Error('Create-first-project control not found')
  await createFirst.click()
  await page.waitForURL(/\/projects\/new/, { timeout: 30_000 })
  await page.waitForTimeout(1_000)
  await snapshot('04-new-project')

  await page
    .getByPlaceholder(/输入项目名称|Enter project name/i)
    .fill('R00.1-R1 UI E2E')
  await page.getByRole('button', { name: /^创建项目$|^Create project$/i }).click()
  await page.waitForURL(/\/editor\//, { timeout: 30_000 })
  await page.waitForTimeout(10_000)
  await snapshot('05-editor')

  const importButton = page.getByRole('button', { name: /^导入$|^Import$/i }).first()
  if ((await importButton.count()) === 0) throw new Error('Media import button not found')
  await importButton.click()
  await page.getByText('legacy-travel-b.mp4', { exact: true }).first().waitFor({
    timeout: 90_000,
  })
  await page.waitForTimeout(2_000)
  await snapshot('06-media-imported')

  const mediaCard = page.locator('[data-media-id] [draggable="true"]').first()
  if ((await mediaCard.count()) === 0) throw new Error('Draggable media card not found')
  const videoTrackContent = page.locator('[data-timeline-track-content-layer="true"]').first()
  if ((await videoTrackContent.count()) === 0) {
    throw new Error('Video timeline track content layer not found')
  }
  const sourceBox = await mediaCard.boundingBox()
  const targetBox = await videoTrackContent.boundingBox()
  if (!sourceBox || !targetBox) throw new Error('Could not measure drag source or timeline track')
  evidence.dragGeometry = { sourceBox, targetBox }
  await mediaCard.dragTo(videoTrackContent, {
    targetPosition: {
      x: Math.min(220, Math.max(24, targetBox.width * 0.35)),
      y: targetBox.height / 2,
    },
    timeout: 30_000,
  })
  const timelineItem = page.locator('[data-timeline-item][data-item-id]').first()
  await timelineItem.waitFor({ timeout: 30_000 })
  await page.waitForTimeout(2_000)
  await snapshot('07-timeline-drop')
  const dropped = await captureEditorState('timeline-dropped')
  assertCondition(dropped.items.length === 2, 'Expected linked video and audio timeline items')

  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  })
  const beforePlayback = await captureEditorState('playback-before')
  await page.keyboard.press('Space')
  await page.waitForTimeout(1_500)
  const duringPlayback = await captureEditorState('playback-running')
  await page.keyboard.press('Space')
  await page.waitForTimeout(500)
  const afterPause = await captureEditorState('playback-paused')
  assertCondition(
    beforePlayback.playheadX !== null &&
      duringPlayback.playheadX !== null &&
      duringPlayback.playheadX > beforePlayback.playheadX + 8,
    'Playback did not advance the playhead',
  )
  assertCondition(
    afterPause.playheadX !== null && afterPause.playheadX >= duringPlayback.playheadX - 2,
    'Pause did not preserve the playhead position',
  )
  await snapshot('08-playback-paused')

  const rulerBox = await page.locator('.timeline-ruler').first().boundingBox()
  if (!rulerBox) throw new Error('Could not measure timeline ruler')
  const scrubStartX = rulerBox.x + rulerBox.width * 0.28
  const scrubEndX = rulerBox.x + rulerBox.width * 0.58
  const scrubY = rulerBox.y + rulerBox.height / 2
  await page.mouse.move(scrubStartX, scrubY)
  await page.mouse.down()
  await page.mouse.move(scrubEndX, scrubY, { steps: 18 })
  await page.mouse.up()
  await page.waitForTimeout(500)
  const scrubbed = await captureEditorState('scrubbed')
  assertCondition(
    afterPause.playheadX !== null &&
      scrubbed.playheadX !== null &&
      Math.abs(scrubbed.playheadX - afterPause.playheadX) > 20,
    'Ruler scrub did not move the playhead',
  )
  await snapshot('09-scrubbed')

  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  })
  await page.keyboard.press('Alt+c')
  await waitForTimelineItemCount(4)
  const split = await captureEditorState('split')
  assertCondition(split.items.length === 4, 'Split did not produce four linked timeline items')
  await snapshot('10-split')

  const firstItem = page.locator('[data-timeline-item][data-item-id]').first()
  const firstItemId = await firstItem.getAttribute('data-item-id')
  if (!firstItemId) throw new Error('Timeline item has no stable ID')
  const trimItem = page.locator(
    `[data-timeline-item][data-item-id="${firstItemId.replaceAll('"', '\\"')}"]`,
  )
  const trimBeforeBox = await trimItem.boundingBox()
  if (!trimBeforeBox) throw new Error('Could not measure trim target')
  const trimAmount = Math.min(52, trimBeforeBox.width * 0.2)
  const trimEdgeX = trimBeforeBox.x + trimBeforeBox.width - 2
  const trimY = trimBeforeBox.y + trimBeforeBox.height / 2
  await page.mouse.move(trimEdgeX, trimY)
  await page.waitForTimeout(350)
  await page.mouse.down()
  await page.mouse.move(trimEdgeX - trimAmount, trimY, { steps: 16 })
  await page.mouse.up()
  await page.waitForTimeout(600)
  const trimAfterBox = await trimItem.boundingBox()
  if (!trimAfterBox) throw new Error('Trim target disappeared')
  const trimmed = await captureEditorState('trimmed', {
    trimBeforeWidth: trimBeforeBox.width,
    trimAfterWidth: trimAfterBox.width,
  })
  assertCondition(
    trimAfterBox.width < trimBeforeBox.width - 4,
    'Real mouse trim gesture did not shorten the clip',
  )
  await snapshot('11-trimmed')

  await page.keyboard.press('Control+z')
  await page.waitForTimeout(600)
  const undoTrim = await captureEditorState('undo-trim')
  const undoTrimItem = undoTrim.items.find((item) => item.id === firstItemId)
  assertCondition(
    !!undoTrimItem && undoTrimItem.width > trimAfterBox.width + 4,
    'Undo did not restore the trimmed clip width',
  )

  await page.keyboard.press('Control+z')
  await waitForTimelineItemCount(2)
  const undoSplit = await captureEditorState('undo-split')
  assertCondition(undoSplit.items.length === 2, 'Undo did not restore the pre-split item count')

  await page.keyboard.press('Control+Shift+z')
  await waitForTimelineItemCount(4)
  const redoSplit = await captureEditorState('redo-split')
  assertCondition(redoSplit.items.length === 4, 'Redo did not restore the split')
  await snapshot('12-undo-redo')

  const audioItem = page
    .locator('[data-timeline-item][data-item-id]')
    .filter({ has: page.getByRole('button', { name: /调整剪辑音量|Adjust clip volume/i }) })
    .first()
  if ((await audioItem.count()) === 0) throw new Error('Audio clip volume control not found')
  const audioItemId = await audioItem.getAttribute('data-item-id')
  if (!audioItemId) throw new Error('Audio timeline item has no stable ID')
  const readVolumeLineY = () =>
    page.evaluate((itemId) => {
      const element = document.querySelector(`[data-timeline-item][data-item-id="${itemId}"]`)
      if (!element) return null
      const raw = getComputedStyle(element).getPropertyValue('--timeline-audio-volume-line-y').trim()
      const value = Number.parseFloat(raw)
      return Number.isFinite(value) ? value : null
    }, audioItemId)
  const volumeLineYBefore = await readVolumeLineY()
  await audioItem.click({ position: { x: 20, y: 30 } })
  const volumeHandle = page
    .getByRole('button', { name: /调整剪辑音量|Adjust clip volume/i })
    .first()
  await volumeHandle.waitFor({ state: 'attached', timeout: 15_000 })
  const volumeBox = await volumeHandle.boundingBox()
  if (!volumeBox) throw new Error('Could not measure audio volume line')
  await page.mouse.move(volumeBox.x + volumeBox.width / 2, volumeBox.y + volumeBox.height / 2)
  await page.waitForTimeout(300)
  await page.mouse.down()
  await page.mouse.move(
    volumeBox.x + volumeBox.width / 2,
    volumeBox.y + volumeBox.height / 2 - 20,
    { steps: 10 },
  )
  await page.mouse.up()
  await page.waitForTimeout(400)
  const volumeLineYAfter = await readVolumeLineY()
  const volumeAdjusted = await captureEditorState('volume-adjusted', {
    volumeLineYBefore,
    volumeLineYAfter,
  })
  assertCondition(
    volumeAdjusted.volumeLineYBefore !== null &&
      volumeAdjusted.volumeLineYAfter !== null &&
      Math.abs(volumeAdjusted.volumeLineYAfter - volumeAdjusted.volumeLineYBefore) > 1,
    'Volume drag did not change the persisted volume line',
  )
  await snapshot('13-volume-adjusted')

  await page.getByRole('button', { name: /保存项目|Save project/i }).first().click()
  await page.waitForTimeout(1_500)
  await snapshot('14-saved')
  const editorUrl = page.url()

  await page.reload({ waitUntil: 'networkidle', timeout: 60_000 })
  const chooseFolder = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first()
  if ((await chooseFolder.count()) > 0 && (await chooseFolder.isVisible())) {
    await chooseFolder.click()
  }
  await page.waitForURL(/\/editor\//, { timeout: 30_000 })
  await waitForTimelineItemCount(4, 60_000)
  await page.waitForTimeout(2_000)
  const restored = await captureEditorState('reloaded-and-restored', { editorUrl })
  assertCondition(restored.items.length === 4, 'Project did not restore four timeline items')
  await snapshot('15-reloaded')

  await page.getByRole('button', { name: /^导出$|^Export$/i }).first().click()
  await page.getByRole('menuitem', { name: /导出视频|Export video/i }).click()
  const exportDialog = page.getByRole('dialog')
  await exportDialog.waitFor({ state: 'visible', timeout: 30_000 })
  await page.getByRole('heading', { name: /^导出$|^Export$/i }).waitFor({ timeout: 30_000 })
  await snapshot('16-export-settings')
  await page.waitForFunction(
    () =>
      Array.from(document.querySelectorAll('button')).some(
        (button) =>
          /^(导出视频|Export Video)$/i.test(button.textContent?.trim() ?? '') && !button.disabled,
      ),
    undefined,
    { timeout: 90_000 },
  )
  const exportAction = exportDialog
    .getByRole('button', { name: /^导出视频$|^Export Video$/i })
    .last()
  await exportAction.click()
  await exportDialog
    .getByRole('heading', { name: /导出完成|Export complete/i })
    .waitFor({ timeout: 300_000 })
  await snapshot('17-export-complete')
  const exportCompleteText = await exportDialog.innerText()
  evidence.uiExport = { text: exportCompleteText }

  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 60_000 }),
    exportDialog.getByRole('button', { name: /^下载$|^Download$/i }).click(),
  ])
  const uiExportPath = path.join(outputDirectory, 'ui-workbench-export.mp4')
  await download.saveAs(uiExportPath)
  const uiExportStat = fs.statSync(uiExportPath)
  evidence.uiExport.download = {
    suggestedFilename: download.suggestedFilename(),
    path: uiExportPath,
    byteSize: uiExportStat.size,
  }
  assertCondition(uiExportStat.size > 10_000, 'UI export download was unexpectedly small')
} catch (error) {
  failure = error instanceof Error ? `${error.stack ?? error.message}` : String(error)
  await snapshot('99-failure').catch(() => {})
} finally {
  const knownHarnessPageErrorPattern =
    /NotReadableError: The requested file could not be read.*reference to a file was acquired/i
  const knownRuntimeConsolePatterns = [
    /A VideoSample was garbage collected without first being closed/i,
    /WORKER_REQUIRES_MAIN_THREAD:audio-context/i,
  ]
  evidence.diagnostics = {
    automationHarnessLimitedPageErrors: pageErrors.filter((message) =>
      knownHarnessPageErrorPattern.test(message),
    ),
    unexpectedPageErrors: pageErrors.filter(
      (message) => !knownHarnessPageErrorPattern.test(message),
    ),
    knownRuntimeWarnings: consoleErrors.filter((message) =>
      knownRuntimeConsolePatterns.some((pattern) => pattern.test(message)),
    ),
    unexpectedConsoleErrors: consoleErrors.filter(
      (message) =>
        !knownRuntimeConsolePatterns.some((pattern) => pattern.test(message)) &&
        !knownHarnessPageErrorPattern.test(message) &&
        !/\[WorkspaceFS:Media\].*NotReadableError/i.test(message) &&
        !/\[App\] Unhandled promise rejection: NotReadableError/i.test(message),
    ),
  }
  if (!failure && evidence.diagnostics.unexpectedPageErrors.length > 0) {
    failure = `Unexpected page errors: ${evidence.diagnostics.unexpectedPageErrors.join(' | ')}`
  }
  if (!failure && evidence.diagnostics.unexpectedConsoleErrors.length > 0) {
    failure = `Unexpected console errors: ${evidence.diagnostics.unexpectedConsoleErrors.join(' | ')}`
  }
  evidence.finishedAt = new Date().toISOString()
  evidence.result = failure ? 'FAIL' : 'PASS'
  evidence.failure = failure
  const resultPath = path.join(outputDirectory, 'result.json')
  fs.writeFileSync(resultPath, `${JSON.stringify(evidence, null, 2)}\n`)
  process.stdout.write(`${JSON.stringify({ ...evidence, resultPath }, null, 2)}\n`)
  await browser.close()
}

if (failure) process.exitCode = 1
