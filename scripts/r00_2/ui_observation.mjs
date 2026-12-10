/**
 * R00.2.4 UI observation: open the command-produced project in the real editor,
 * prove the structured edits are visible, continue editing by hand, undo/redo,
 * save, reload and reopen.
 *
 * The workspace folder is backed by the browser's real OPFS directory and seeded
 * from the on-disk R00.2 workspace, so the app's genuine workspace-fs code paths
 * load exactly the project.json the command layer wrote.
 *
 * Usage:
 *   node scripts/r00_2/ui_observation.mjs [--url http://127.0.0.1:4174/]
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
const url = urlIndex >= 0 ? args[urlIndex + 1] : 'http://127.0.0.1:4174/';
const WORKSPACE = path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace');
const PROJECT_ID = 'r002-command-demo';
const PROJECT_NAME = 'R00.2 Command Demo';
const OUT_DIR = path.join(REPO_ROOT, '.tools', 'r00.2', 'ui-observation');
fs.mkdirSync(OUT_DIR, { recursive: true });

const projectPath = path.join(WORKSPACE, 'projects', PROJECT_ID, 'project.json');
const linksPath = path.join(WORKSPACE, 'projects', PROJECT_ID, 'media-links.json');
const startedProject = JSON.parse(fs.readFileSync(projectPath, 'utf8'));
const startedItemCount = (startedProject.timeline.items ?? []).length;

const evidence = {
  schema_version: 'coframe.r002-ui-observation/v1',
  url,
  startedAt: new Date().toISOString(),
  projectId: PROJECT_ID,
  startedItemCount,
  stages: [],
  states: [],
  consoleErrors: [],
  pageErrors: [],
  screenshots: [],
  result: 'FAIL',
  failure: null,
};

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: ['--enable-unsafe-webgpu', '--enable-features=Vulkan', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
});
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
const page = await context.newPage();
page.on('console', (message) => {
  if (message.type() === 'error') evidence.consoleErrors.push(message.text());
});
page.on('pageerror', (error) => evidence.pageErrors.push(error.message));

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

await page.addInitScript(() => {
  Object.defineProperty(window, 'showDirectoryPicker', {
    configurable: true,
    value: async () => {
      const root = await navigator.storage.getDirectory();
      const handle = await root.getDirectoryHandle('coframe-r002-ui', { create: true });
      Object.defineProperties(handle, {
        queryPermission: { configurable: true, value: async () => 'granted' },
        requestPermission: { configurable: true, value: async () => 'granted' },
      });
      return handle;
    },
  });
});

async function snapshot(name) {
  const screenshotPath = path.join(OUT_DIR, `${name}.png`);
  await page.screenshot({ path: screenshotPath, fullPage: true });
  evidence.screenshots.push(path.relative(REPO_ROOT, screenshotPath));
  const text = await page.locator('body').innerText().catch(() => '');
  evidence.stages.push({ name, url: page.url(), at: new Date().toISOString(), text: text.slice(0, 1200) });
}

async function editorState(name) {
  const state = await page.evaluate(() => {
    const items = Array.from(document.querySelectorAll('[data-timeline-item][data-item-id]'), (element) => ({
      id: element.getAttribute('data-item-id'),
      startFrame: Number(element.getAttribute('data-timeline-start-frame')),
      durationFrames: Number(element.getAttribute('data-timeline-duration-frames')),
      kind: element.getAttribute('data-timeline-item-type') ?? null,
    }));
    return { url: location.href, itemCount: items.length, items };
  });
  evidence.states.push({ name, ...state });
  return state;
}

async function waitForItemCount(expected, timeout = 30_000) {
  await page.waitForFunction(
    (count) => document.querySelectorAll('[data-timeline-item][data-item-id]').length === count,
    expected,
    { timeout },
  );
}

async function ensureWorkspaceRoot({ expectProjects }) {
  const pick = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first();
  if ((await pick.count()) > 0) {
    await pick.click();
    await page.waitForTimeout(1_000);
  }
  // The gate unmounts once a folder is active; on a reload of an editor route
  // the app resumes the editor instead of the project list.
  await page
    .waitForFunction(() => !document.body.innerText.includes('选择你的工作区文件夹'), { timeout: 30_000 })
    .catch(() => {});
  if (expectProjects) {
    await page.waitForURL(/\/projects(?:\/|$)/, { timeout: 30_000 });
  }
  await page.waitForTimeout(1_500);
}

async function openProject() {
  const card = page.getByText(PROJECT_NAME, { exact: false }).first();
  await card.waitFor({ timeout: 30_000 });
  await card.click();
  await page.waitForTimeout(500);
  // The card opens on double-click or Enter; the hover overlay button is also
  // probed, and a direct route visit is the last resort.
  await card.dblclick().catch(() => {});
  try {
    await page.waitForURL(/\/editor\//, { timeout: 12_000 });
  } catch {
    await page.keyboard.press('Enter');
    try {
      await page.waitForURL(/\/editor\//, { timeout: 12_000 });
    } catch {
      await page.goto(new URL(`/editor/${PROJECT_ID}`, url).toString(), { waitUntil: 'networkidle', timeout: 60_000 });
      await page.waitForURL(/\/editor\//, { timeout: 20_000 });
    }
  }
  await page.waitForTimeout(8_000);
}

async function seedOpfs() {
  const textFiles = [
    { target: `projects/${PROJECT_ID}/project.json`, source: projectPath },
    { target: `projects/${PROJECT_ID}/media-links.json`, source: linksPath },
    { target: 'media/hoian-arrival/metadata.json', source: path.join(WORKSPACE, 'media', 'hoian-arrival', 'metadata.json') },
    { target: 'media/music-light-audio/metadata.json', source: path.join(WORKSPACE, 'media', 'music-light-audio', 'metadata.json') },
  ];
  const mediaFiles = [
    { target: 'media/hoian-arrival/hoian-market-arrival.mp4', source: path.join(WORKSPACE, 'media', 'hoian-arrival', 'hoian-market-arrival.mp4') },
    { target: 'media/music-light-audio/music-light-v2.wav', source: path.join(WORKSPACE, 'media', 'music-light-audio', 'music-light-v2.wav') },
  ];

  await page.evaluate(async ({ texts, media }) => {
    const root = await navigator.storage.getDirectory();
    const workspace = await root.getDirectoryHandle('coframe-r002-ui', { create: true });
    const resolveDir = async (segments, create) => {
      let handle = workspace;
      for (const segment of segments) handle = await handle.getDirectoryHandle(segment, { create });
      return handle;
    };
    const writeText = async (target, text) => {
      const segments = target.split('/');
      const name = segments.pop();
      const dir = await resolveDir(segments, true);
      const fileHandle = await dir.getFileHandle(name, { create: true });
      const writable = await fileHandle.createWritable();
      await writable.write(text);
      await writable.close();
    };
    const writeBinary = async (target, source, size) => {
      const segments = target.split('/');
      const name = segments.pop();
      const dir = await resolveDir(segments, true);
      const fileHandle = await dir.getFileHandle(name, { create: true });
      const writable = await fileHandle.createWritable();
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
  }, {
    texts: textFiles.map((entry) => ({ target: entry.target, text: fs.readFileSync(entry.source, 'utf8') })),
    media: mediaFiles,
  });
}

let failure = null;
try {
  await page.goto(url, { waitUntil: 'networkidle', timeout: 90_000 });
  await seedOpfs();
  await snapshot('01-landing-seeded');

  const start = page.getByRole('link', { name: /开始使用|Get Started/i }).first();
  if ((await start.count()) > 0) await start.click();
  await ensureWorkspaceRoot({ expectProjects: true });
  await snapshot('02-projects-with-command-project');

  await openProject();
  const opened = await editorState('03-opened');
  assert(opened.itemCount === startedItemCount, `editor shows ${opened.itemCount} items, command layer wrote ${startedItemCount}`);
  await snapshot('03-editor-command-timeline');

  // Manual continuation: split a clip at a new frame with the keyboard shortcut.
  const target = page.locator('[data-timeline-item][data-item-id]').filter({ hasNot: page.locator('[data-timeline-item-type="audio"]') }).first();
  const box = await target.boundingBox();
  const ruler = page.locator('.timeline-ruler').first();
  const rulerBox = await ruler.boundingBox();
  assert(Boolean(box && rulerBox), 'editor timeline geometry not available');
  await page.mouse.click(box.x + box.width * 0.6, rulerBox.y + rulerBox.height / 2);
  await page.waitForTimeout(500);
  await page.keyboard.press('Alt+c');
  await page.waitForTimeout(1_500);
  const afterSplit = await editorState('04-manual-split');
  assert(afterSplit.itemCount > startedItemCount, `manual split should add timeline items (got ${afterSplit.itemCount})`);
  await snapshot('04-manual-split');

  await page.keyboard.press('Control+z');
  await page.waitForTimeout(1_200);
  const afterUndo = await editorState('05-undo');
  assert(afterUndo.itemCount === startedItemCount, `undo should return to ${startedItemCount} items (got ${afterUndo.itemCount})`);

  await page.keyboard.press('Control+Shift+z');
  await page.waitForTimeout(1_200);
  const afterRedo = await editorState('06-redo');
  assert(afterRedo.itemCount === afterSplit.itemCount, `redo should restore ${afterSplit.itemCount} items (got ${afterRedo.itemCount})`);
  await snapshot('06-redo-restored');

  const save = page.getByRole('button', { name: /保存项目|Save project/i }).first();
  if ((await save.count()) > 0) await save.click();
  else await page.keyboard.press('Control+s');
  await page.waitForTimeout(2_500);
  await snapshot('07-saved');

  await page.reload({ waitUntil: 'networkidle', timeout: 90_000 });
  await page.waitForTimeout(2_000);
  const startAgain = page.getByRole('link', { name: /开始使用|Get Started/i }).first();
  if ((await startAgain.count()) > 0) await startAgain.click();
  await ensureWorkspaceRoot({ expectProjects: false });
  if (/\/projects/.test(page.url())) {
    await openProject();
  } else {
    await page.waitForTimeout(8_000);
  }
  const reopened = await editorState('08-reloaded-reopened');
  assert(reopened.itemCount === afterSplit.itemCount, `reload should persist ${afterSplit.itemCount} items (got ${reopened.itemCount})`);
  await snapshot('08-reloaded-reopened');

  // Persist the UI-saved document back to disk under a new project id so the
  // manual continuation itself can be rendered and compared outside the browser.
  const savedText = await page.evaluate(async (projectId) => {
    const root = await navigator.storage.getDirectory();
    const workspace = await root.getDirectoryHandle('coframe-r002-ui');
    const projects = await workspace.getDirectoryHandle('projects');
    const projectDir = await projects.getDirectoryHandle(projectId);
    const file = await projectDir.getFileHandle('project.json');
    return (await file.getFile()).text();
  }, PROJECT_ID);
  const continuedId = 'r002-ui-continued';
  const continuedDir = path.join(WORKSPACE, 'projects', continuedId);
  fs.mkdirSync(continuedDir, { recursive: true });
  const savedProject = JSON.parse(savedText);
  savedProject.id = continuedId;
  savedProject.name = 'R00.2 Command Demo (UI continued)';
  fs.writeFileSync(path.join(continuedDir, 'project.json'), JSON.stringify(savedProject, null, 2));
  fs.writeFileSync(path.join(continuedDir, 'media-links.json'), fs.readFileSync(linksPath, 'utf8'));
  evidence.savedProject = {
    projectId: continuedId,
    projectFile: path.relative(REPO_ROOT, path.join(continuedDir, 'project.json')),
    itemCount: (savedProject.timeline.items ?? []).length,
  };

  evidence.results = {
    openedItemCount: opened.itemCount,
    manualSplitItemCount: afterSplit.itemCount,
    undoItemCount: afterUndo.itemCount,
    redoItemCount: afterRedo.itemCount,
    reloadedItemCount: reopened.itemCount,
    persisted: true,
  };
  evidence.result = 'PASS';
} catch (error) {
  failure = error;
  evidence.failure = { message: error.message, stack: error.stack };
  try {
    await snapshot('99-failure');
  } catch {
    // ignore snapshot failure
  }
} finally {
  evidence.finishedAt = new Date().toISOString();
  evidence.unexpectedConsoleErrors = evidence.consoleErrors.filter(
    (text) => !/VideoSample|ExportRenderWorker|favicon/.test(text),
  );
  fs.writeFileSync(path.join(REPO_ROOT, '.tools', 'r00.2', 'evidence', 'ui-observation.json'), JSON.stringify(evidence, null, 2));
  await browser.close();
}

if (failure) {
  console.error(`UI observation failed: ${failure.message}`);
  if (failure.stack) console.error(failure.stack);
  process.exitCode = 1;
} else {
  console.log(JSON.stringify({ result: evidence.result, results: evidence.results, screenshots: evidence.screenshots }, null, 2));
}
