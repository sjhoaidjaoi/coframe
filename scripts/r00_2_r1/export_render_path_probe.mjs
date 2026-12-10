/**
 * R1.7 evidence: record the ACTUAL export render path and fallback reason.
 *
 * Upstream FreeCut (`render-pipeline.ts`) returns `{ renderPath, fallbackReason }`
 * and `use-render-queue-runner.ts` puts them on a wide log event, but the wide
 * event is emitted with `console.info` and the production build defaults the
 * logger level to WARN (2), so the value never reaches the export metadata or
 * the console. Nothing in the exported file records which path was used.
 *
 * This probe does NOT modify upstream code. It observes the real worker
 * protocol from the page:
 *   - wraps `window.Worker` and records every message/error the export worker
 *     posts back (the fallback is signalled by `{type:'error', error:'WORKER_REQUIRES_MAIN_THREAD:*'}`)
 *   - probes worker-scope capability (`OfflineAudioContext`, `OffscreenCanvas`, ...)
 *     from a real module worker, which is the exact condition
 *     `export-render.worker.ts:111` tests
 *   - performs one REAL export through the editor UI and saves the MP4
 *
 * Usage:
 *   node scripts/r00_2_r1/export_render_path_probe.mjs [--url http://127.0.0.1:4174/]
 */
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const UPSTREAM = path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const require = createRequire(path.join(UPSTREAM, 'package.json'));
const { chromium } = require('playwright');

const args = process.argv.slice(2);
const urlIndex = args.indexOf('--url');
const BASE_URL = urlIndex >= 0 ? args[urlIndex + 1] : 'http://127.0.0.1:4174/';

const ROOT = path.join(REPO_ROOT, '.tools', 'r00.2-r1');
const SOURCE_WORKSPACE = path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace');
const ARTIFACTS = path.join(ROOT, 'artifacts');
const EVIDENCE_DIR = path.join(ROOT, 'evidence');
const SCREENSHOTS = path.join(ROOT, 'ui');
for (const dir of [ARTIFACTS, EVIDENCE_DIR, SCREENSHOTS]) fs.mkdirSync(dir, { recursive: true });

const VIDEO_MEDIA = 'hoian-arrival';
const MUSIC_MEDIA = 'music-light-audio';
const PROJECT_ID = 'r1-renderpath-probe';
const PROJECT_NAME = 'R1 RenderPath probe';

const evidence = {
  schema_version: 'coframe.r002-r1-export-render-path/v1',
  startedAt: new Date().toISOString(),
  url: BASE_URL,
  method:
    'page-level Worker wrapper + real UI export; upstream FreeCut source is NOT modified',
  upstreamFacts: {
    workerGuard: 'src/runtime/renderer/workers/export-render.worker.ts:110-113',
    fallbackDecision: 'src/runtime/renderer/render-pipeline.ts:283-300',
    eventSink: 'src/features/export/hooks/use-render-queue-runner.ts:116-132',
    note:
      'renderPath/fallbackReason are only attached to a wide log event that the production build suppresses (logger default level = WARN), and are not written into export metadata.',
  },
  workerEvents: [],
  workerScopeCapabilities: null,
};

let failure = null;
const openBrowsers = new Set();

try {
  const doc = JSON.parse(fs.readFileSync(path.join(EVIDENCE_DIR, 'after-project.json'), 'utf8'));
  const variantDoc = { ...doc, id: PROJECT_ID, name: PROJECT_NAME };

  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--enable-unsafe-webgpu', '--enable-features=Vulkan', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
  });
  openBrowsers.add(browser);
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
  const page = await context.newPage();
  const consoleErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`));

  await page.exposeFunction('__coframeFileSize', (filePath) => fs.statSync(filePath).size);
  await page.exposeFunction('__coframeReadChunk', (filePath, offset, length) => {
    const fd = fs.openSync(filePath, 'r');
    try {
      const buffer = Buffer.alloc(length);
      const read = fs.readSync(fd, buffer, 0, length, offset);
      return buffer.subarray(0, read).toString('base64');
    } finally {
      fs.closeSync(fd);
    }
  });

  const opfsDir = 'coframe-r1-renderpath';
  await page.addInitScript((dir) => {
    // 1) observe every worker created by the app, without changing behaviour
    const events = [];
    window.__coframeWorkerEvents = events;
    const NativeWorker = window.Worker;
    window.Worker = class extends NativeWorker {
      constructor(scriptURL, options) {
        super(scriptURL, options);
        const url = typeof scriptURL === 'string' ? scriptURL : String(scriptURL?.href ?? scriptURL);
        const record = (entry) => {
          events.push({ url, at: Date.now(), ...entry });
        };
        this.addEventListener('message', (event) => {
          const data = event.data;
          if (!data || typeof data !== 'object') return;
          if (data.type === 'progress') return;
          record({
            kind: 'message',
            type: data.type,
            error: data.error ?? null,
            requestId: data.requestId ?? null,
          });
        });
        this.addEventListener('error', (event) => {
          record({ kind: 'error', message: event.message ?? null, filename: event.filename ?? null });
        });
      }
    };

    // 2) deterministic workspace handle (OPFS directory)
    Object.defineProperty(window, 'showDirectoryPicker', {
      configurable: true,
      value: async () => {
        const root = await navigator.storage.getDirectory();
        const handle = await root.getDirectoryHandle(dir, { create: true });
        Object.defineProperties(handle, {
          queryPermission: { configurable: true, value: async () => 'granted' },
          requestPermission: { configurable: true, value: async () => 'granted' },
        });
        return handle;
      },
    });
  }, opfsDir);

  const mediaSources = [
    {
      target: `media/${VIDEO_MEDIA}/hoian-market-arrival.mp4`,
      source: path.join(SOURCE_WORKSPACE, 'media', VIDEO_MEDIA, 'hoian-market-arrival.mp4'),
    },
    {
      target: `media/${MUSIC_MEDIA}/music-light-v2.wav`,
      source: path.join(SOURCE_WORKSPACE, 'media', MUSIC_MEDIA, 'music-light-v2.wav'),
    },
  ];
  const textSources = [
    { target: `projects/${PROJECT_ID}/project.json`, text: JSON.stringify(variantDoc, null, 2) },
    {
      target: `projects/${PROJECT_ID}/media-links.json`,
      text: fs.readFileSync(path.join(SOURCE_WORKSPACE, 'projects', 'r002-command-demo', 'media-links.json'), 'utf8'),
    },
    {
      target: `media/${VIDEO_MEDIA}/metadata.json`,
      text: fs.readFileSync(path.join(SOURCE_WORKSPACE, 'media', VIDEO_MEDIA, 'metadata.json'), 'utf8'),
    },
    {
      target: `media/${MUSIC_MEDIA}/metadata.json`,
      text: fs.readFileSync(path.join(SOURCE_WORKSPACE, 'media', MUSIC_MEDIA, 'metadata.json'), 'utf8'),
    },
  ];

  await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 120_000 });
  await page.evaluate(
    async ({ dir, texts, media }) => {
      const root = await navigator.storage.getDirectory();
      const workspace = await root.getDirectoryHandle(dir, { create: true });
      const resolveDir = async (segments) => {
        let handle = workspace;
        for (const segment of segments) handle = await handle.getDirectoryHandle(segment, { create: true });
        return handle;
      };
      const writeText = async (target, text) => {
        const segments = target.split('/');
        const name = segments.pop();
        const handle = await resolveDir(segments);
        const file = await handle.getFileHandle(name, { create: true });
        const writable = await file.createWritable();
        await writable.write(text);
        await writable.close();
      };
      const writeBinary = async (target, source, size) => {
        const segments = target.split('/');
        const name = segments.pop();
        const handle = await resolveDir(segments);
        const file = await handle.getFileHandle(name, { create: true });
        const writable = await file.createWritable();
        const chunkSize = 4 * 1024 * 1024;
        for (let offset = 0; offset < size; offset += chunkSize) {
          const base64 = await window.__coframeReadChunk(source, offset, Math.min(chunkSize, size - offset));
          const binary = atob(base64);
          const bytes = new Uint8Array(binary.length);
          for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
          await writable.write(bytes);
        }
        await writable.close();
      };
      for (const entry of texts) await writeText(entry.target, entry.text);
      for (const entry of media) {
        const size = await window.__coframeFileSize(entry.source);
        await writeBinary(entry.target, entry.source, size);
      }
    },
    { dir: opfsDir, texts: textSources, media: mediaSources },
  );

  const isPickerScreen = async () => {
    const bodyText = await page.locator('body').innerText().catch(() => '');
    return { picker: /选择你的工作区文件夹|Choose your workspace/i.test(bodyText), bodyText };
  };

  const connectWorkspace = async (phase) => {
    const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first();
    if ((await start.count()) > 0) await start.click();
    for (let attempt = 1; attempt <= 4; attempt += 1) {
      const pick = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first();
      const visible = (await pick.count()) > 0 && (await pick.isVisible().catch(() => false));
      if (visible) await pick.click().catch(() => {});
      await page.waitForTimeout(4_000);
      const { picker, bodyText } = await isPickerScreen();
      evidence.workspaceConnect = evidence.workspaceConnect ?? [];
      evidence.workspaceConnect.push({ phase, attempt, url: page.url(), pickButtonVisible: visible, stillOnPicker: picker, bodySnippet: bodyText.slice(0, 400) });
      if (!picker) return true;
    }
    return false;
  };

  await connectWorkspace('initial');
  await page.waitForURL(/\/projects(?:\/|$)/, { timeout: 60_000 }).catch(() => {});
  await page.waitForTimeout(1_500);

  const card = page.getByText(PROJECT_NAME, { exact: false }).first();
  try {
    await card.waitFor({ timeout: 30_000 });
    await card.click();
    await card.dblclick().catch(() => {});
    await page.waitForURL(/\/editor\//, { timeout: 20_000 });
  } catch {
    await page.goto(new URL(`/editor/${PROJECT_ID}`, BASE_URL).toString(), { waitUntil: 'networkidle', timeout: 120_000 });
    await connectWorkspace('after-fallback-goto');
  }
  await page.waitForFunction(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length > 0, undefined, {
    timeout: 90_000,
  });
  await page.waitForTimeout(6_000);

  // Worker-scope capability probe (same condition the export worker tests).
  evidence.workerScopeCapabilities = await page.evaluate(async () => {
    const source = `
      self.onmessage = () => {
        self.postMessage({
          OfflineAudioContext: typeof OfflineAudioContext,
          AudioContext: typeof AudioContext,
          OffscreenCanvas: typeof OffscreenCanvas,
          VideoDecoder: typeof VideoDecoder,
          AudioEncoder: typeof AudioEncoder,
          createImageBitmap: typeof createImageBitmap,
          document: typeof document,
        });
      };
    `;
    const url = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }));
    const worker = new Worker(url);
    const result = await new Promise((resolve) => {
      worker.onmessage = (event) => resolve(event.data);
      worker.postMessage('probe');
      setTimeout(() => resolve({ timeout: true }), 5_000);
    });
    worker.terminate();
    URL.revokeObjectURL(url);
    return {
      ...result,
      mainThreadOfflineAudioContext: typeof OfflineAudioContext,
      userAgent: navigator.userAgent,
    };
  });

  // Real UI export.
  const exportStartedAt = Date.now();
  await page.getByRole('button', { name: /^导出$|^Export$/i }).first().click();
  await page.getByRole('menuitem', { name: /导出视频|Export video/i }).click();
  const dialog = page.getByRole('dialog');
  await dialog.waitFor({ state: 'visible', timeout: 60_000 });
  await page.waitForFunction(
    () =>
      Array.from(document.querySelectorAll('button')).some(
        (button) => /^(导出视频|Export Video)$/i.test(button.textContent?.trim() ?? '') && !button.disabled,
      ),
    undefined,
    { timeout: 120_000 },
  );
  await dialog.getByRole('button', { name: /^导出视频$|^Export Video$/i }).last().click();
  await dialog.getByRole('heading', { name: /导出完成|Export complete/i }).waitFor({ timeout: 600_000 });
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 120_000 }),
    dialog.getByRole('button', { name: /^下载$|^Download$/i }).click(),
  ]);
  const target = path.join(ARTIFACTS, 'r1-renderpath-probe.mp4');
  await download.saveAs(target);
  const exportSeconds = (Date.now() - exportStartedAt) / 1000;
  await page.keyboard.press('Escape').catch(() => {});
  await page.screenshot({ path: path.join(SCREENSHOTS, 'renderpath-probe-export.png'), fullPage: true }).catch(() => {});

  const workerEvents = await page.evaluate(() => window.__coframeWorkerEvents ?? []);
  evidence.workerEvents = workerEvents;
  const fallbackEvents = workerEvents.filter((entry) =>
    typeof entry.error === 'string' &&
    (entry.error.startsWith('WORKER_REQUIRES_MAIN_THREAD:') ||
      entry.error.startsWith('WORKER_UNAVAILABLE') ||
      entry.error.startsWith('EXPORT_WORKER_RUNTIME_ERROR:')),
  );
  const exportWorkerEvents = workerEvents.filter((entry) => /export-render/.test(entry.url ?? ''));
  const completedInWorker = exportWorkerEvents.some((entry) => entry.type === 'complete');

  evidence.export = {
    file: path.relative(REPO_ROOT, target),
    bytes: fs.statSync(target).size,
    exportSeconds,
  };
  evidence.observed = {
    exportWorkerCreated: exportWorkerEvents.length > 0,
    exportWorkerMessageTypes: [...new Set(exportWorkerEvents.map((entry) => entry.type ?? entry.kind))],
    completedInWorker,
    fallbackEvents,
    renderPath: completedInWorker ? 'worker' : fallbackEvents.length > 0 ? 'main-thread' : 'unknown',
    fallbackReason: fallbackEvents[0]?.error ?? null,
  };
  evidence.consoleErrors = consoleErrors.slice(-20);
  evidence.result = evidence.observed.renderPath === 'unknown' ? 'INCONCLUSIVE' : 'RECORDED';

  await browser.close();
  openBrowsers.delete(browser);
} catch (error) {
  failure = error;
  evidence.failure = { message: error.message, stack: error.stack };
} finally {
  for (const browser of openBrowsers) await browser.close().catch(() => {});
  openBrowsers.clear();
  evidence.finishedAt = new Date().toISOString();
  fs.writeFileSync(path.join(EVIDENCE_DIR, 'export-render-path.json'), JSON.stringify(evidence, null, 2));
}

if (failure) {
  console.error(`export render path probe failed: ${failure.message}`);
  if (failure.stack) console.error(failure.stack);
  process.exitCode = 1;
} else {
  console.log(JSON.stringify({ result: evidence.result, observed: evidence.observed, export: evidence.export }, null, 2));
}
