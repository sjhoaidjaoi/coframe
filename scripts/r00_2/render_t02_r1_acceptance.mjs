/**
 * R00.2.5-T02-R1: real workbench acceptance for the HEBTU campus projects.
 *
 * For every project built by scripts/r00_2/build_t02_r1_workspace.mjs this
 * script opens the ACTUAL FreeCut workbench in Chrome, loads the real project
 * from OPFS, takes a timeline screenshot, (for the batch project) performs one
 * real manual timeline edit, saves, reloads and verifies persistence, then
 * exports a real MP4 through the export dialog.
 *
 * Output:
 *   media_data/acceptance/HEBTU-Campus-V1/renders/HEBTU-0X-*.mp4
 *   .tools/r00.2.5-t02-r1/evidence/{renders.json, ui/*.png}
 *
 * Usage: node scripts/r00_2/render_t02_r1_acceptance.mjs [--url ...] [--only heb04-batch-edit]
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
const argValue = (name, fallback) => {
  const index = args.indexOf(name);
  return index >= 0 ? args[index + 1] : fallback;
};
const BASE_URL = argValue('--url', 'http://127.0.0.1:4174/');
const ONLY = argValue('--only', null);

const ROOT = path.join(REPO_ROOT, '.tools', 'r00.2.5-t02-r1');
const WORKSPACE = path.join(ROOT, 'workspace');
const EVIDENCE = path.join(ROOT, 'evidence');
const SHOTS = path.join(EVIDENCE, 'ui');
const RENDERS = path.join(REPO_ROOT, 'media_data', 'acceptance', 'HEBTU-Campus-V1', 'renders');
for (const dir of [EVIDENCE, SHOTS, RENDERS]) fs.mkdirSync(dir, { recursive: true });

const MEDIA_ID = 'hebtu-campus-aerial';
const MEDIA_FILE = 'hebtu-campus-aerial.mp4';

const PROJECTS = [
  { id: 'heb01-baseline', file: 'HEBTU-01-baseline', label: 'HEBTU-01 baseline' },
  { id: 'heb02-text', file: 'HEBTU-02-text', label: 'HEBTU-02 text' },
  { id: 'heb03-transition', file: 'HEBTU-03-transition', label: 'HEBTU-03 transition' },
  { id: 'heb04-batch-edit', file: 'HEBTU-04-batch-edit', label: 'HEBTU-04 batch edit', manualEdit: true },
  { id: 'heb05-locked-edit', file: 'HEBTU-05-locked-edit', label: 'HEBTU-05 locked edit' },
].filter((entry) => !ONLY || entry.id === ONLY);

const evidence = {
  schemaVersion: 'coframe.t02r1-renders/v1',
  startedAt: new Date().toISOString(),
  url: BASE_URL,
  note: 'Real FreeCut workbench UI export from OPFS-loaded CoFrame command-layer projects (no FFmpeg stitching).',
  projects: {},
};

// Accumulate per-project runs so `--only` runs never erase earlier evidence.
try {
  const previous = JSON.parse(fs.readFileSync(path.join(EVIDENCE, 'renders.json'), 'utf8'));
  if (previous?.projects) evidence.projects = previous.projects;
} catch {
  /* first run */
}

async function readProjectInOpfs({ dirName, target }) {
  const root = await navigator.storage.getDirectory();
  const segments = target.split('/');
  const name = segments.pop();
  let handle = await root.getDirectoryHandle(dirName, { create: true });
  for (const segment of segments) handle = await handle.getDirectoryHandle(segment);
  const file = await (await handle.getFileHandle(name)).getFile();
  return file.text();
}

async function connectWorkspace(page) {
  const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first();
  if ((await start.count()) > 0) await start.click().catch(() => {});
  for (let attempt = 1; attempt <= 4; attempt += 1) {
    const pick = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first();
    const visible = (await pick.count()) > 0 && (await pick.isVisible().catch(() => false));
    if (visible) await pick.click().catch(() => {});
    await page.waitForTimeout(3_000);
    const body = await page.locator('body').innerText().catch(() => '');
    if (!/选择你的工作区文件夹|Choose your workspace/i.test(body)) return true;
  }
  return false;
}

async function exportProject(page, dialogTimeoutMs = 900_000) {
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
  const startedAt = Date.now();
  await dialog.getByRole('button', { name: /^导出视频$|^Export Video$/i }).last().click();
  await dialog.getByRole('heading', { name: /导出完成|Export complete/i }).waitFor({ timeout: dialogTimeoutMs });
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 180_000 }),
    dialog.getByRole('button', { name: /^下载$|^Download$/i }).click(),
  ]);
  return { download, seconds: (Date.now() - startedAt) / 1000 };
}

async function prepareOpfs(page, projectId) {
  const dir = `coframe-t02r1-${projectId}`;
  const mediaSource = path.join(WORKSPACE, 'media', MEDIA_ID, MEDIA_FILE);
  const metadata = fs.readFileSync(path.join(WORKSPACE, 'media', MEDIA_ID, 'metadata.json'), 'utf8');
  const project = fs.readFileSync(path.join(WORKSPACE, 'projects', projectId, 'project.json'), 'utf8');
  const links = fs.readFileSync(path.join(WORKSPACE, 'projects', projectId, 'media-links.json'), 'utf8');

  await page.addInitScript(
    ({ dirName }) => {
      Object.defineProperty(window, 'showDirectoryPicker', {
        configurable: true,
        value: async () => {
          const root = await navigator.storage.getDirectory();
          const handle = await root.getDirectoryHandle(dirName, { create: true });
          Object.defineProperties(handle, {
            queryPermission: { configurable: true, value: async () => 'granted' },
            requestPermission: { configurable: true, value: async () => 'granted' },
          });
          return handle;
        },
      });
    },
    { dirName: dir },
  );

  await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 120_000 });
  await page.exposeFunction('__fileSize', (filePath) => fs.statSync(filePath).size);
  await page.exposeFunction('__readChunk', (filePath, offset, length) => {
    const fd = fs.openSync(filePath, 'r');
    try {
      const buffer = Buffer.alloc(length);
      const read = fs.readSync(fd, buffer, 0, length, offset);
      return buffer.subarray(0, read).toString('base64');
    } finally {
      fs.closeSync(fd);
    }
  });
  await page.evaluate(
    async ({ dirName, target, texts, mediaPath }) => {
      const root = await navigator.storage.getDirectory();
      const workspace = await root.getDirectoryHandle(dirName, { create: true });
      const resolve = async (segments) => {
        let handle = workspace;
        for (const segment of segments) handle = await handle.getDirectoryHandle(segment, { create: true });
        return handle;
      };
      const writeText = async (path, text) => {
        const segments = path.split('/');
        const name = segments.pop();
        const handle = await resolve(segments);
        const writable = await (await handle.getFileHandle(name, { create: true })).createWritable();
        await writable.write(text);
        await writable.close();
      };
      for (const entry of texts) await writeText(entry.path, entry.text);
      const segments = target.split('/');
      const name = segments.pop();
      const handle = await resolve(segments);
      const writable = await (await handle.getFileHandle(name, { create: true })).createWritable();
      const size = await window.__fileSize(mediaPath);
      const chunk = 4 * 1024 * 1024;
      for (let offset = 0; offset < size; offset += chunk) {
        const base64 = await window.__readChunk(mediaPath, offset, Math.min(chunk, size - offset));
        const binary = atob(base64);
        const bytes = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
        await writable.write(bytes);
      }
      await writable.close();
    },
    {
      dirName: dir,
      target: `media/${MEDIA_ID}/${MEDIA_FILE}`,
      mediaPath: mediaSource,
      texts: [
        { path: `media/${MEDIA_ID}/metadata.json`, text: metadata },
        { path: `projects/${projectId}/project.json`, text: project },
        { path: `projects/${projectId}/media-links.json`, text: links },
      ],
    },
  );
  const reader = { dirName: dir, target: `projects/${projectId}/project.json` };
  return { dir, readProject: () => page.evaluate(readProjectInOpfs, reader) };
}

async function summarize(projectJson) {
  const doc = JSON.parse(projectJson);
  const items = doc.timeline.items ?? [];
  return {
    updatedAt: doc.updatedAt,
    clips: items.length,
    starts: items.map((item) => ({ id: item.id, from: item.from, durationInFrames: item.durationInFrames, trackId: item.trackId })),
  };
}

const openBrowsers = new Set();
let browser = null;

try {
  browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--enable-unsafe-webgpu', '--enable-features=Vulkan', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
  });
  openBrowsers.add(browser);

  for (const project of PROJECTS) {
    const record = { id: project.id, label: project.label, stages: {} };
    evidence.projects[project.id] = record;
    let context = null;
    try {
      context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
      const page = await context.newPage();
      const consoleErrors = [];
      page.on('console', (message) => {
        if (message.type() === 'error') consoleErrors.push(message.text());
      });
      page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`));

      const opfs = await prepareOpfs(page, project.id);
      record.stages.connected = await connectWorkspace(page);
      await page.goto(new URL(`/editor/${project.id}`, BASE_URL).toString(), { waitUntil: 'networkidle', timeout: 120_000 });
      await connectWorkspace(page);
      await page.waitForFunction(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length > 0, undefined, {
        timeout: 90_000,
      });
      await page.waitForTimeout(4_000);
      record.stages.opened = { url: page.url(), items: await page.locator('[data-timeline-item][data-item-id]').count() };
      await page.screenshot({ path: path.join(SHOTS, `${project.id}-editor.png`), fullPage: true }).catch(() => {});

      if (project.manualEdit) {
        const before = await summarize(await opfs.readProject());
        const enumerate = () =>
          page.evaluate(() =>
            Array.from(document.querySelectorAll('[data-timeline-item][data-item-id]')).map((element) => {
              const rect = element.getBoundingClientRect();
              return {
                id: element.getAttribute('data-item-id'),
                x: rect.x,
                y: rect.y,
                width: rect.width,
                height: rect.height,
                text: (element.textContent ?? '').slice(0, 60),
              };
            }),
          );
        const candidates = await enumerate();
        const isMedia = (entry) => /\.(mp4|mov|wav|mp3)/i.test(entry.text);
        // Scroll the timeline to its end so the last clip is inside the viewport.
        await page.evaluate(() => {
          let node = document.querySelector('[data-timeline-item][data-item-id]');
          while (node) {
            if (node.scrollWidth > node.clientWidth + 100) {
              node.scrollLeft = node.scrollWidth;
              return;
            }
            node = node.parentElement;
          }
        });
        await page.waitForTimeout(1_000);
        const scrolled = await enumerate();
        const lastMedia = scrolled
          .filter((entry) => entry.width >= 60 && entry.height >= 40 && isMedia(entry))
          .sort((left, right) => left.x - right.x)
          .at(-1);
        let dragged = false;
        let method = null;
        let dragTarget = null;
        if (lastMedia) {
          dragTarget = { id: lastMedia.id, text: lastMedia.text, x: lastMedia.x, width: lastMedia.width };
          await page.mouse.click(lastMedia.x + lastMedia.width / 2, lastMedia.y + lastMedia.height / 2);
          await page.waitForTimeout(600);
          for (const key of ['Delete', 'Backspace']) {
            await page.keyboard.press(key);
            await page.waitForTimeout(1_500);
            const state = await summarize(await opfs.readProject());
            if (state.clips < before.clips) {
              dragged = true;
              method = `delete-key:${key}`;
              break;
            }
          }
        }
        void candidates;
        await page.keyboard.press('Control+s').catch(() => {});
        await page.waitForTimeout(2_000);
        const after = await summarize(await opfs.readProject());
        if (!dragged && after.clips < before.clips) {
          dragged = true;
          method = method ?? 'ui-keyboard-delete';
        }
        await page.screenshot({ path: path.join(SHOTS, `${project.id}-manual-edit.png`), fullPage: true }).catch(() => {});
        await page.reload({ waitUntil: 'networkidle', timeout: 120_000 });
        await connectWorkspace(page);
        await page.waitForFunction(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length > 0, undefined, {
          timeout: 90_000,
        });
        await page.waitForTimeout(3_000);
        const afterReload = await summarize(await opfs.readProject());
        await page.screenshot({ path: path.join(SHOTS, `${project.id}-reopened.png`), fullPage: true }).catch(() => {});
        record.manualEdit = {
          draggedItem: dragged,
          method,
          dragTarget,
          before,
          after,
          afterReload,
          changedOnDisk: JSON.stringify(before.starts) !== JSON.stringify(after.starts),
          persistedAfterReload: JSON.stringify(after.starts) === JSON.stringify(afterReload.starts),
          changedItems: after.starts.filter((entry, index) => JSON.stringify(entry) !== JSON.stringify(before.starts[index])),
        };
      }

      const { download, seconds } = await exportProject(page);
      const stem = project.file ?? project.id;
      const target = path.join(RENDERS, `${stem}.mp4`);
      await download.saveAs(target);
      await page.screenshot({ path: path.join(SHOTS, `${project.id}-exported.png`), fullPage: true }).catch(() => {});
      record.file = stem;
      record.export = {
        file: path.relative(REPO_ROOT, target),
        bytes: fs.statSync(target).size,
        seconds,
        renderWorkerFallbackObserved: consoleErrors.some((text) => /WORKER_REQUIRES_MAIN_THREAD/.test(text)),
      };
      record.consoleErrors = consoleErrors.slice(-10);
      record.status = 'OK';
    } catch (error) {
      record.status = 'FAILED';
      record.failure = { message: error.message, stack: error.stack };
    } finally {
      await context?.close().catch(() => {});
    }
  }
} catch (error) {
  evidence.failure = { message: error.message, stack: error.stack };
} finally {
  for (const instance of openBrowsers) await instance.close().catch(() => {});
  openBrowsers.clear();
  evidence.finishedAt = new Date().toISOString();
  fs.writeFileSync(path.join(EVIDENCE, 'renders.json'), JSON.stringify(evidence, null, 2));
}

const failed = Object.values(evidence.projects).filter((entry) => entry.status !== 'OK');
console.log(
  JSON.stringify(
    {
      ok: failed.length === 0 && !evidence.failure,
      rendered: Object.entries(evidence.projects).map(([id, entry]) => ({
        id,
        status: entry.status,
        file: entry.export?.file ?? null,
        seconds: entry.export?.seconds ?? null,
        manualEdit: entry.manualEdit
          ? { changed: entry.manualEdit.changedOnDisk, persisted: entry.manualEdit.persistedAfterReload }
          : null,
        failure: entry.failure?.message ?? null,
      })),
    },
    null,
    2,
  ),
);
process.exitCode = failed.length === 0 && !evidence.failure ? 0 : 1;
