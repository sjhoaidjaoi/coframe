/**
 * R1.6: prove that structured commands change the REAL rendered output.
 *
 * R00.2.4 evidence was two MP4 files with different SHA256 that decoded to
 * 170/170 identical frames: the manual continuation only split a clip, which
 * does not change a single visible pixel. This script instead performs edits
 * that must change the picture and the audio, exports real MP4 files through
 * the real editor UI, and measures the difference.
 *
 * Phases:
 *   A. build a baseline project with the six real tools (real FreeCut action layer)
 *   B. apply a visible change (remove a real clip, drop the music by 30 dB)
 *   C. export BEFORE and AFTER through the real editor, plus a manual edit on
 *      the AFTER project with save + reopen + a third export
 *   D. measure frame and audio differences with ffprobe/ffmpeg
 *
 * Usage:
 *   node scripts/r00_2_r1/render_change_verification.mjs [--url http://127.0.0.1:4174/]
 *   node scripts/r00_2_r1/render_change_verification.mjs --analyze-only
 *
 * `--analyze-only` re-measures the MP4 files already exported by a full run and
 * re-derives the expected change from the recorded project documents.
 */
import { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { COMMAND_SCHEMA_VERSION } from '../../workbench/src/command-schema.mjs';
import { EditCommandExecutor } from '../../workbench/src/executor.mjs';
import { FreeCutBridge } from '../../workbench/src/freecut-bridge.mjs';
import { toTimelineV1 } from '../../workbench/src/timeline-v1.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const UPSTREAM = path.join(REPO_ROOT, '.tools', 'freecut-upstream');
const require = createRequire(path.join(UPSTREAM, 'package.json'));
const { chromium } = require('playwright');

const args = process.argv.slice(2);
const urlIndex = args.indexOf('--url');
const BASE_URL = urlIndex >= 0 ? args[urlIndex + 1] : 'http://127.0.0.1:4174/';

const ROOT = path.resolve(
  process.env.COFRAME_R1_WORKSPACE_ROOT ?? path.join(REPO_ROOT, '.tools', 'r00.2-r1'),
);
const WORKSPACE = path.join(ROOT, 'workspace');
const SOURCE_WORKSPACE = path.join(REPO_ROOT, '.tools', 'r00.2', 'workspace');
const ARTIFACTS = path.join(ROOT, 'artifacts');
const EVIDENCE_DIR = path.join(ROOT, 'evidence');
const SCREENSHOTS = path.join(ROOT, 'ui');
for (const dir of [ARTIFACTS, EVIDENCE_DIR, SCREENSHOTS]) fs.mkdirSync(dir, { recursive: true });

const FFMPEG = path.join(REPO_ROOT, '.tools', 'ffmpeg', '9.1', 'bin', 'ffmpeg.exe');
const FFPROBE = path.join(REPO_ROOT, '.tools', 'ffmpeg', '9.1', 'bin', 'ffprobe.exe');

const VIDEO_MEDIA = 'hoian-arrival';
const MUSIC_MEDIA = 'music-light-audio';
const ORIGINAL_ARTIFACT_SHA256 = Object.freeze({
  'r1-before.mp4': '0b944a3dfaaeb0757d914e8d7a6465f3701f891fb67ed0ec8d46de8f83e22b4b',
  'r1-after-commands.mp4': '0005a0409d90b7373b51a313b1f0729a6cc4dbf3d8375de6a05bb479e8171e00',
  'r1-after-manual.mp4': '2a981c30d659c05dd4b8f8c3b6194169815c281217b890c712aebbb1551e144a',
});

const evidence = {
  schema_version: 'coframe.r002-r1-render-change/v1',
  startedAt: new Date().toISOString(),
  url: BASE_URL,
  commands: [],
  timelines: {},
  exports: [],
  comparisons: {},
  assertions: [],
  result: 'FAIL',
  failure: null,
};

function assert(condition, message) {
  evidence.assertions.push({ message, passed: Boolean(condition) });
  if (!condition) throw new Error(message);
}

function run(binary, argv) {
  const result = spawnSync(binary, argv, { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  return { status: result.status, stdout: result.stdout ?? '', stderr: result.stderr ?? '' };
}

function fileSha256(file) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

// ---------------------------------------------------------------- phase A/B
function ensureWorkspace() {
  fs.mkdirSync(path.join(WORKSPACE, 'projects'), { recursive: true });
  const mediaDir = path.join(WORKSPACE, 'media');
  if (!fs.existsSync(mediaDir)) {
    fs.cpSync(path.join(SOURCE_WORKSPACE, 'media'), mediaDir, { recursive: true });
  }
}

function seedProject(projectId) {
  const dir = path.join(WORKSPACE, 'projects', projectId);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const project = {
    id: projectId,
    name: `R1 Render ${projectId}`,
    description: 'R00.2-R1 render change verification',
    createdAt: Date.now(),
    updatedAt: Date.now(),
    duration: 0,
    schemaVersion: 15,
    metadata: { width: 1920, height: 1080, fps: 30 },
    timeline: {
      tracks: [
        { id: 'track-v1', name: 'V1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 0, kind: 'video', syncLock: true, volume: 0, items: [] },
        { id: 'track-a1', name: 'A1', height: 100, locked: false, visible: true, muted: false, solo: false, order: 1, kind: 'audio', syncLock: true, volume: 0, items: [] },
        { id: 'track-a2', name: 'A2', height: 100, locked: false, visible: true, muted: false, solo: false, order: 2, kind: 'audio', syncLock: true, volume: 0, items: [] },
      ],
      items: [],
      currentFrame: 0,
      zoomLevel: 1,
      transitions: [],
      keyframes: [],
      masterBusDb: 0,
    },
  };
  fs.writeFileSync(path.join(dir, 'project.json'), JSON.stringify(project, null, 2));
  fs.writeFileSync(
    path.join(dir, 'media-links.json'),
    JSON.stringify({ version: '1.0', mediaIds: [{ id: VIDEO_MEDIA, addedAt: Date.now() }, { id: MUSIC_MEDIA, addedAt: Date.now() + 1 }] }, null, 2),
  );
  return dir;
}

let seq = 0;
function command(projectId, operationType, params, expectedRevision) {
  seq += 1;
  return {
    schemaVersion: COMMAND_SCHEMA_VERSION,
    commandId: `r1-render-cmd-${String(seq).padStart(3, '0')}`,
    projectId,
    expectedRevision,
    operationType,
    params,
    source: { kind: 'ai', actor: 'r00.2-r1-render-verification', tool: 'render_change_verification' },
    idempotencyKey: `r1-render-idem-${String(seq).padStart(3, '0')}`,
  };
}

async function buildProjects() {
  ensureWorkspace();
  const projectId = 'r1-render';
  seedProject(projectId);
  const bridge = await FreeCutBridge.open({ freecutRoot: UPSTREAM });
  const executor = new EditCommandExecutor({ workspaceRoot: WORKSPACE, freecutRoot: UPSTREAM, bridge });
  try {
    const results = [];
    const addA = await executor.execute(
      command(projectId, 'addClip', { mediaId: VIDEO_MEDIA, startFrame: 0, sourceInFrame: 0, sourceOutFrame: 90 }, 0),
    );
    results.push(addA);
    const addB = await executor.execute(
      command(projectId, 'addClip', { mediaId: VIDEO_MEDIA, startFrame: 90, sourceInFrame: 300, sourceOutFrame: 390 }, 1),
    );
    results.push(addB);
    const addMusic = await executor.execute(
      command(projectId, 'addClip', { mediaId: MUSIC_MEDIA, trackId: 'track-a2', startFrame: 0 }, 2),
    );
    results.push(addMusic);
    for (const result of results) assert(result.status === 'applied', `baseline command failed: ${result.message}`);

    const beforeDoc = JSON.parse(fs.readFileSync(path.join(WORKSPACE, 'projects', projectId, 'project.json'), 'utf8'));
    evidence.timelines.before = toTimelineV1(beforeDoc);
    fs.writeFileSync(path.join(EVIDENCE_DIR, 'before-project.json'), JSON.stringify(beforeDoc, null, 2));

    // Visible change: delete the second clip (picture + its linked audio) and
    // pull the music down by 30 dB.
    const removeB = await executor.execute(
      command(projectId, 'removeClip', { itemIds: addB.affected.clipIds }, 3),
    );
    results.push(removeB);
    assert(removeB.status === 'applied', `removeClip failed: ${removeB.message}`);

    const musicClipId = addMusic.affected.clipIds[0];
    const volume = await executor.execute(command(projectId, 'setVolume', { itemId: musicClipId, volumeDb: -30 }, 4));
    results.push(volume);
    assert(volume.status === 'applied', `setVolume failed: ${volume.message}`);

    const afterDoc = JSON.parse(fs.readFileSync(path.join(WORKSPACE, 'projects', projectId, 'project.json'), 'utf8'));
    evidence.timelines.after = toTimelineV1(afterDoc);
    fs.writeFileSync(path.join(EVIDENCE_DIR, 'after-project.json'), JSON.stringify(afterDoc, null, 2));
    evidence.commands = results.map((result) => ({
      commandId: result.commandId,
      operationType: result.operationType,
      status: result.status,
      code: result.code,
      revisionBefore: result.revisionBefore,
      revisionAfter: result.revisionAfter,
      affected: result.affected,
    }));
    return { projectId, beforeDoc, afterDoc, musicClipId, removedClipIds: addB.affected.clipIds };
  } finally {
    await bridge.close();
  }
}

// ------------------------------------------------------------------ phase C
const openBrowsers = new Set();

async function exportVariant({ variant, doc, manualEdit }) {
  const projectId = `r1-render-${variant}`;
  const variantDoc = { ...doc, id: projectId, name: `R1 Render ${variant}` };
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--enable-unsafe-webgpu', '--enable-features=Vulkan', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
  });
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
  openBrowsers.add(browser);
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

  const opfsDir = `coframe-r1-${variant}`;
  await page.addInitScript((dir) => {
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
    { target: `projects/${projectId}/project.json`, text: JSON.stringify(variantDoc, null, 2) },
    {
      target: `projects/${projectId}/media-links.json`,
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
    evidence.workspaceConnect = evidence.workspaceConnect ?? [];
    for (let attempt = 1; attempt <= 4; attempt += 1) {
      const pick = page.getByRole('button', { name: /选择文件夹|Choose folder/i }).first();
      const visible = (await pick.count()) > 0 && (await pick.isVisible().catch(() => false));
      if (visible) {
        await pick.click().catch((error) => {
          evidence.workspaceConnect.push({ variant, phase, attempt, clickError: error.message.split('\n')[0] });
        });
      }
      await page.waitForTimeout(4_000);
      const { picker, bodyText } = await isPickerScreen();
      evidence.workspaceConnect.push({
        variant,
        phase,
        attempt,
        url: page.url(),
        pickButtonVisible: visible,
        stillOnPicker: picker,
        bodySnippet: bodyText.slice(0, 600),
        consoleErrors: consoleErrors.slice(-5),
      });
      if (!picker) return true;
    }
    return false;
  };

  const connected = await connectWorkspace('initial');
  await page.waitForURL(/\/projects(?:\/|$)/, { timeout: 60_000 }).catch((error) => {
    evidence.projectListWaitError = error.message.split('\n')[0];
  });
  await page.waitForTimeout(1_500);

  const card = page.getByText(variantDoc.name, { exact: false }).first();
  let openedViaCard = true;
  try {
    await card.waitFor({ timeout: 30_000 });
    await card.click();
    await card.dblclick().catch(() => {});
    await page.waitForURL(/\/editor\//, { timeout: 20_000 });
  } catch (error) {
    openedViaCard = false;
    const bodyText = await page.locator('body').innerText().catch(() => '');
    await page.screenshot({ path: path.join(SCREENSHOTS, `${variant}-00-projects-fallback.png`), fullPage: true }).catch(() => {});
    evidence.projectListFallback = {
      variant,
      connected,
      reason: error.message.split('\n')[0],
      bodyText: bodyText.slice(0, 1200),
    };
    await page.goto(new URL(`/editor/${projectId}`, BASE_URL).toString(), { waitUntil: 'networkidle', timeout: 120_000 });
    if (!(await connectWorkspace('after-fallback-goto'))) {
      await page.screenshot({ path: path.join(SCREENSHOTS, `${variant}-00b-still-picker.png`), fullPage: true }).catch(() => {});
    }
  }
  evidence.openedViaCard = evidence.openedViaCard ?? {};
  evidence.openedViaCard[variant] = openedViaCard;
  await page.waitForFunction(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length > 0, undefined, {
    timeout: 90_000,
  });
  await page.waitForTimeout(6_000);

  const itemCount = await page.evaluate(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length);
  await page.screenshot({ path: path.join(SCREENSHOTS, `${variant}-01-editor.png`), fullPage: true });

  async function exportVideo(name) {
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
    const target = path.join(ARTIFACTS, `${name}.mp4`);
    await download.saveAs(target);
    // The completion dialog is modal and Escape does NOT close it: close it explicitly,
    // otherwise every later click on the timeline is swallowed by the overlay.
    const close = dialog.getByRole('button', { name: /^关闭$|^Close$/i }).first();
    if ((await close.count()) > 0) await close.click().catch(() => {});
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => {});
    await page.keyboard.press('Escape').catch(() => {});
    await page.waitForTimeout(800);
    return target;
  }

  const exported = [];
  if (!manualEdit) {
    exported.push({ role: variant, file: await exportVideo(`r1-${variant}`) });
  } else {
    exported.push({ role: `${variant}-commands`, file: await exportVideo(`r1-${variant}-commands`) });

    // Manual continuation: split at the playhead, save, reload, reopen.
    const readOpfsProject = async () =>
      page.evaluate(
        async ({ dir, id }) => {
          const root = await navigator.storage.getDirectory();
          const workspace = await root.getDirectoryHandle(dir, { create: false });
          const projects = await workspace.getDirectoryHandle('projects', { create: false });
          const projectDir = await projects.getDirectoryHandle(id, { create: false });
          const handle = await projectDir.getFileHandle('project.json', { create: false });
          const doc = JSON.parse(await (await handle.getFile()).text());
          return {
            itemCount: doc.timeline?.items?.length ?? 0,
            items: (doc.timeline?.items ?? []).map((item) => ({
              id: item.id,
              type: item.type,
              trackId: item.trackId,
              from: item.from,
              durationInFrames: item.durationInFrames,
              mediaId: item.mediaId ?? null,
              label: item.label ?? null,
            })),
          };
        },
        { dir: opfsDir, id: projectId },
      );

    await page.waitForTimeout(1_000);
    const openDialogs = await page.getByRole('dialog').count();
    assert(openDialogs === 0, `manual editing requires a closed dialog (found ${openDialogs})`);
    const splitAttempts = [];
    let afterSplit = itemCount;
    for (const fraction of [0.6, 0.4, 0.3]) {
      const target = page
        .locator('[data-timeline-item][data-item-id]')
        .filter({ hasNot: page.locator('[data-timeline-item-type="audio"]') })
        .first();
      const box = await target.boundingBox();
      const rulerBox = await page.locator('.timeline-ruler').first().boundingBox();
      if (!box || !rulerBox) throw new Error('editor timeline geometry not available');
      // select + focus the clip, then move the playhead onto it
      await page.mouse.click(box.x + box.width * fraction, box.y + box.height / 2);
      await page.waitForTimeout(300);
      await page.mouse.click(box.x + box.width * fraction, rulerBox.y + rulerBox.height / 2);
      await page.waitForTimeout(600);
      await page.keyboard.press('Alt+c');
      await page.waitForTimeout(1_500);
      afterSplit = await page.evaluate(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length);
      splitAttempts.push({ fraction, itemCount: afterSplit });
      if (afterSplit > itemCount) break;
    }
    await page.screenshot({ path: path.join(SCREENSHOTS, `${variant}-02-manual-split.png`), fullPage: true });
    assert(
      afterSplit > itemCount,
      `manual split did not change the timeline (${afterSplit} vs ${itemCount}); attempts ${JSON.stringify(splitAttempts)}`,
    );

    const save = page.getByRole('button', { name: /保存项目|Save project/i }).first();
    if ((await save.count()) > 0) await save.click();
    else await page.keyboard.press('Control+s');
    await page.waitForTimeout(2_500);
    const savedDoc = await readOpfsProject();

    await page.reload({ waitUntil: 'networkidle', timeout: 120_000 });
    await page.waitForTimeout(3_000);
    if ((await isPickerScreen()).picker) await connectWorkspace('after-reload');
    await page.waitForTimeout(2_000);
    if (/\/projects/.test(page.url())) {
      const cardAgain = page.getByText(variantDoc.name, { exact: false }).first();
      await cardAgain.waitFor({ timeout: 60_000 });
      await cardAgain.dblclick().catch(() => {});
      await page.waitForURL(/\/editor\//, { timeout: 30_000 });
    }
    await page.waitForFunction(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length > 0, undefined, {
      timeout: 90_000,
    });
    await page.waitForTimeout(5_000);
    const reopened = await page.evaluate(() => document.querySelectorAll('[data-timeline-item][data-item-id]').length);
    await page.screenshot({ path: path.join(SCREENSHOTS, `${variant}-03-reopened.png`), fullPage: true });
    evidence.manualContinuation = {
      variant,
      itemCountBeforeSplit: itemCount,
      splitAttempts,
      itemCountAfterSplit: afterSplit,
      savedItemCount: savedDoc.itemCount,
      savedItems: savedDoc.items,
      itemCountAfterReopen: reopened,
      persisted: reopened === afterSplit && savedDoc.itemCount === afterSplit,
    };
    assert(savedDoc.itemCount === afterSplit, `manual edit was not written to disk (${savedDoc.itemCount} vs ${afterSplit})`);
    assert(reopened === afterSplit, `manual edit did not persist (${reopened} vs ${afterSplit})`);

    // The manual edit must be a pure subdivision: no new media, no lost or
    // invented duration, no empty items.
    const durationByTrack = (items) =>
      items.reduce((accumulator, item) => {
        accumulator[item.trackId] = (accumulator[item.trackId] ?? 0) + item.durationInFrames;
        return accumulator;
      }, {});
    const beforeManual = durationByTrack(variantDoc.timeline.items);
    const afterManual = durationByTrack(savedDoc.items);
    const allowedSources = new Set(variantDoc.timeline.items.map((item) => `${item.trackId}|${item.mediaId ?? ''}`));
    const unexpectedSources = savedDoc.items.filter(
      (item) => !allowedSources.has(`${item.trackId}|${item.mediaId ?? ''}`),
    );
    const emptyItems = savedDoc.items.filter((item) => !(item.durationInFrames > 0));
    evidence.manualContinuation.durationByTrackBefore = beforeManual;
    evidence.manualContinuation.durationByTrackAfter = afterManual;
    evidence.manualContinuation.unexpectedSources = unexpectedSources;
    assert(
      JSON.stringify(beforeManual) === JSON.stringify(afterManual),
      `manual split must preserve per-track duration (${JSON.stringify(beforeManual)} vs ${JSON.stringify(afterManual)})`,
    );
    assert(unexpectedSources.length === 0, `manual edit introduced unexpected media (${unexpectedSources.length})`);
    assert(emptyItems.length === 0, `manual edit produced empty items (${emptyItems.length})`);
    exported.push({ role: `${variant}-manual`, file: await exportVideo(`r1-${variant}-manual`) });
  }

  await browser.close();
  openBrowsers.delete(browser);
  return { variant, itemCount, exported, consoleErrors };
}

// ------------------------------------------------------------------ phase D
function probe(file) {
  const result = run(FFPROBE, ['-v', 'error', '-count_frames', '-print_format', 'json', '-show_format', '-show_streams', file]);
  const parsed = JSON.parse(result.stdout);
  const video = parsed.streams.find((stream) => stream.codec_type === 'video');
  const audio = parsed.streams.find((stream) => stream.codec_type === 'audio');
  return {
    durationSeconds: Number(parsed.format.duration),
    videoCodec: video?.codec_name,
    width: video?.width,
    height: video?.height,
    fps: video?.avg_frame_rate,
    frames: Number(video?.nb_read_frames ?? 0),
    audioCodec: audio?.codec_name,
    audioSampleRate: Number(audio?.sample_rate),
    audioChannels: audio?.channels,
  };
}

function psnr(left, right, seconds) {
  const argv = ['-hide_banner', '-nostats'];
  if (seconds) argv.push('-t', String(seconds));
  argv.push('-i', left);
  if (seconds) argv.push('-t', String(seconds));
  argv.push('-i', right, '-lavfi', '[0:v][1:v]psnr', '-f', 'null', '-');
  const result = run(FFMPEG, argv);
  const match = /average:([0-9.]+|inf)/.exec(result.stderr);
  return match ? (match[1] === 'inf' ? Infinity : Number(match[1])) : null;
}

function volume(file) {
  const result = run(FFMPEG, ['-hide_banner', '-nostats', '-i', file, '-af', 'volumedetect', '-vn', '-f', 'null', '-']);
  const mean = /mean_volume: (-?[0-9.]+) dB/.exec(result.stderr);
  const max = /max_volume: (-?[0-9.]+) dB/.exec(result.stderr);
  return { meanDb: mean ? Number(mean[1]) : null, maxDb: max ? Number(max[1]) : null };
}

function frameHashes(file) {
  const result = run(FFMPEG, ['-hide_banner', '-nostats', '-i', file, '-map', '0:v:0', '-f', 'framemd5', '-']);
  return result.stdout
    .split('\n')
    .filter((line) => line && !line.startsWith('#'))
    .map((line) => line.split(',').at(-1).trim());
}

function blackIntervals(file) {
  const result = run(FFMPEG, [
    '-hide_banner',
    '-nostats',
    '-i',
    file,
    '-vf',
    'blackdetect=d=0.1:pix_th=0.10',
    '-an',
    '-f',
    'null',
    '-',
  ]);
  const intervals = [];
  const pattern = /black_start:([0-9.]+) black_end:([0-9.]+) black_duration:([0-9.]+)/g;
  let match = pattern.exec(result.stderr);
  while (match) {
    intervals.push({ start: Number(match[1]), end: Number(match[2]), duration: Number(match[3]) });
    match = pattern.exec(result.stderr);
  }
  return intervals;
}

function psnrLabel(value) {
  if (value === null) return null;
  return value === Infinity ? 'inf' : value;
}

// ------------------------------------------------------------------- driver
const ANALYZE_ONLY = args.includes('--analyze-only');
const previousEvidence = (() => {
  const file = path.join(EVIDENCE_DIR, 'render-change-verification.json');
  if (!ANALYZE_ONLY || !fs.existsSync(file)) return null;
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
})();

let failure = null;
try {
  let beforeDoc;
  let afterDoc;
  if (ANALYZE_ONLY) {
    if (!previousEvidence) throw new Error('--analyze-only requires an existing evidence file from a full run');
    beforeDoc = JSON.parse(fs.readFileSync(path.join(EVIDENCE_DIR, 'before-project.json'), 'utf8'));
    afterDoc = JSON.parse(fs.readFileSync(path.join(EVIDENCE_DIR, 'after-project.json'), 'utf8'));
    Object.assign(evidence, {
      commands: previousEvidence.commands ?? [],
      timelines: previousEvidence.timelines ?? {},
      exports: previousEvidence.exports ?? [],
      consoleErrors: previousEvidence.consoleErrors ?? {},
      workspaceConnect: previousEvidence.workspaceConnect,
      openedViaCard: previousEvidence.openedViaCard,
      manualContinuation: previousEvidence.manualContinuation,
      projectListFallback: previousEvidence.projectListFallback,
    });
    evidence.mode = 'analyze-only: re-measures the REAL MP4 files exported by the previous full run';
    evidence.previousRun = {
      startedAt: previousEvidence.startedAt,
      finishedAt: previousEvidence.finishedAt,
      result: previousEvidence.result,
      failure: previousEvidence.failure?.message ?? null,
    };
  } else {
    const built = await buildProjects();
    beforeDoc = built.beforeDoc;
    afterDoc = built.afterDoc;
    evidence.timelines.beforeItemCount = beforeDoc.timeline.items.length;
    evidence.timelines.afterItemCount = afterDoc.timeline.items.length;

    const before = await exportVariant({ variant: 'before', doc: beforeDoc, manualEdit: false });
    const after = await exportVariant({ variant: 'after', doc: afterDoc, manualEdit: true });
    evidence.exports = [...before.exported, ...after.exported].map((entry) => ({
      ...entry,
      file: path.relative(REPO_ROOT, entry.file),
      bytes: fs.statSync(entry.file).size,
    }));
    evidence.consoleErrors = { before: before.consoleErrors, after: after.consoleErrors };
  }

  const beforeFile = path.join(ARTIFACTS, 'r1-before.mp4');
  const afterFile = path.join(ARTIFACTS, 'r1-after-commands.mp4');
  const manualFile = path.join(ARTIFACTS, 'r1-after-manual.mp4');
  for (const file of [beforeFile, afterFile, manualFile]) {
    if (!fs.existsSync(file)) throw new Error(`missing exported artifact: ${file}`);
  }

  // Expected change, derived from the real project documents (never hardcoded).
  const afterIds = new Set(afterDoc.timeline.items.map((item) => item.id));
  const removedItems = beforeDoc.timeline.items.filter((item) => !afterIds.has(item.id));
  const removedVideo = removedItems.filter((item) => item.type === 'video');
  const expectedStartFrame = Math.min(...removedVideo.map((item) => item.from));
  const expectedEndFrame = Math.max(...removedVideo.map((item) => item.from + item.durationInFrames));
  const expectedFrames = expectedEndFrame - expectedStartFrame;
  const fps = Number(beforeDoc.metadata?.fps ?? 30);
  const volumeChanges = afterDoc.timeline.items
    .map((item) => {
      const before = beforeDoc.timeline.items.find((candidate) => candidate.id === item.id);
      return before && before.volume !== item.volume
        ? { itemId: item.id, label: item.label, volumeBefore: before.volume, volumeAfter: item.volume }
        : null;
    })
    .filter(Boolean);
  evidence.expectedChange = {
    removedItems: removedItems.map((item) => ({
      id: item.id,
      type: item.type,
      trackId: item.trackId,
      from: item.from,
      durationInFrames: item.durationInFrames,
      label: item.label,
    })),
    removedFrameRange: { startFrame: expectedStartFrame, endFrameExclusive: expectedEndFrame, frames: expectedFrames },
    removedSeconds: { start: expectedStartFrame / fps, end: expectedEndFrame / fps },
    volumeChanges,
    frameCountNote:
      'the composition length is driven by the 34 s music track (1020 frames), so removing a video clip does not change the total frame count; the removed range must become empty instead',
  };

  evidence.comparisons.before = { probe: probe(beforeFile), volume: volume(beforeFile), black: blackIntervals(beforeFile) };
  evidence.comparisons.afterCommands = {
    probe: probe(afterFile),
    volume: volume(afterFile),
    black: blackIntervals(afterFile),
  };
  evidence.comparisons.afterManual = { probe: probe(manualFile), volume: volume(manualFile), black: blackIntervals(manualFile) };

  const headPsnr = psnr(beforeFile, afterFile, 3);
  const fullPsnr = psnr(beforeFile, afterFile, null);
  const beforeHashes = frameHashes(beforeFile);
  const afterHashes = frameHashes(afterFile);
  const manualHashes = frameHashes(manualFile);

  const differingIndices = [];
  for (let index = 0; index < Math.min(beforeHashes.length, afterHashes.length); index += 1) {
    if (beforeHashes[index] !== afterHashes[index]) differingIndices.push(index);
  }
  const manualDifferingIndices = [];
  for (let index = 0; index < Math.min(afterHashes.length, manualHashes.length); index += 1) {
    if (afterHashes[index] !== manualHashes[index]) manualDifferingIndices.push(index);
  }
  const firstDiff = differingIndices[0] ?? null;
  const lastDiff = differingIndices.at(-1) ?? null;
  const contiguous = firstDiff !== null && differingIndices.length === lastDiff - firstDiff + 1;

  evidence.comparisons.delta = {
    headPsnrDb: psnrLabel(headPsnr),
    fullPsnrDb: psnrLabel(fullPsnr),
    framesBefore: beforeHashes.length,
    framesAfterCommands: afterHashes.length,
    framesAfterManual: manualHashes.length,
    differingFramesBeforeVsAfter: differingIndices.length,
    differingFrameRange: { first: firstDiff, last: lastDiff, contiguous },
    differingFramesAfterVsManual: manualDifferingIndices.length,
    audioMeanDeltaDb:
      evidence.comparisons.afterCommands.volume.meanDb - evidence.comparisons.before.volume.meanDb,
    blackStartBeforeSeconds: evidence.comparisons.before.black[0]?.start ?? null,
    blackStartAfterSeconds: evidence.comparisons.afterCommands.black[0]?.start ?? null,
  };

  assert(differingIndices.length > 0, 'the command edit must change decoded frames, not only the file hash');
  assert(
    differingIndices.length === expectedFrames,
    `the number of changed frames must equal the removed clip length (${differingIndices.length} vs ${expectedFrames})`,
  );
  assert(
    firstDiff === expectedStartFrame && lastDiff === expectedEndFrame - 1,
    `changed frames must cover exactly the removed clip range (${firstDiff}..${lastDiff} vs ${expectedStartFrame}..${expectedEndFrame - 1})`,
  );
  assert(contiguous, 'the changed frames must form one contiguous range, i.e. no unexpected extra changes');
  assert(
    headPsnr !== null && headPsnr >= 30,
    `the untouched head must stay visually identical (psnr ${psnrLabel(headPsnr)})`,
  );
  assert(
    evidence.comparisons.delta.audioMeanDeltaDb < -3,
    `the music volume change must be audible in the export (delta ${evidence.comparisons.delta.audioMeanDeltaDb} dB)`,
  );
  const expectedBlackStartAfter = expectedStartFrame / fps;
  const expectedBlackStartBefore = expectedEndFrame / fps;
  assert(
    evidence.comparisons.delta.blackStartAfterSeconds !== null &&
      Math.abs(evidence.comparisons.delta.blackStartAfterSeconds - expectedBlackStartAfter) <= 0.25,
    `the removed clip range must be empty in the AFTER export (black from ${evidence.comparisons.delta.blackStartAfterSeconds}s, expected ~${expectedBlackStartAfter}s)`,
  );
  assert(
    evidence.comparisons.delta.blackStartBeforeSeconds !== null &&
      Math.abs(evidence.comparisons.delta.blackStartBeforeSeconds - expectedBlackStartBefore) <= 0.25,
    `the BEFORE export must still show the removed clip (black only from ${evidence.comparisons.delta.blackStartBeforeSeconds}s, expected ~${expectedBlackStartBefore}s)`,
  );
  assert(manualDifferingIndices.length === 0, 'a manual split must not change any rendered frame');
  assert(
    evidence.comparisons.afterManual.probe.frames === evidence.comparisons.afterCommands.probe.frames,
    'a manual split must not change the frame count',
  );
  for (const [label, comparison] of [
    ['before', evidence.comparisons.before],
    ['after-commands', evidence.comparisons.afterCommands],
    ['after-manual', evidence.comparisons.afterManual],
  ]) {
    assert(comparison.probe.videoCodec === 'h264', `${label} video codec must remain h264`);
    assert(comparison.probe.audioCodec === 'aac', `${label} audio codec must remain aac`);
    assert(
      comparison.probe.width === 1920 && comparison.probe.height === 1080,
      `${label} dimensions must remain 1920x1080`,
    );
  }
  for (const file of [beforeFile, afterFile, manualFile]) {
    assert(
      fileSha256(file) === ORIGINAL_ARTIFACT_SHA256[path.basename(file)],
      `${path.basename(file)} must match the recorded original SHA-256`,
    );
  }
  evidence.result = 'PASS';
} catch (error) {
  failure = error;
  evidence.failure = { message: error.message, stack: error.stack };
} finally {
  for (const browser of openBrowsers) {
    await browser.close().catch(() => {});
  }
  openBrowsers.clear();
  evidence.finishedAt = new Date().toISOString();
  fs.writeFileSync(path.join(EVIDENCE_DIR, 'render-change-verification.json'), JSON.stringify(evidence, null, 2));
}

if (failure) {
  console.error(`render change verification failed: ${failure.message}`);
  if (failure.stack) console.error(failure.stack);
  process.exitCode = 1;
} else {
  console.log(JSON.stringify({ result: evidence.result, delta: evidence.comparisons.delta, exports: evidence.exports }, null, 2));
}
