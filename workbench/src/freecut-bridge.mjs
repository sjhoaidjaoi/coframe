/**
 * Bridge to the fixed FreeCut workbench's real timeline action layer.
 *
 * The workbench already exposes `window.freecut.editProject`, which hydrates the
 * real domain stores from a project document, drives the real timeline action
 * modules (the same ones the editor UI calls), and serializes the result back.
 * CoFrame reuses that entry instead of mutating store state directly.
 *
 * One browser page is kept open for the lifetime of a session so a multi-command
 * run does not pay a browser launch per command. The page is disposable: nothing
 * is persisted until the command layer commits the returned document to disk.
 */
import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

function resolveFreecutRoot(freecutRoot) {
  if (!freecutRoot) throw new Error('freecutRoot is required');
  return path.resolve(freecutRoot);
}

export class FreeCutBridge {
  #browser = null;
  #context = null;
  #page = null;
  #closeServers = null;
  #root = null;

  constructor({ freecutRoot }) {
    this.#root = resolveFreecutRoot(freecutRoot);
    this.pageErrors = [];
    this.consoleErrors = [];
    this.applied = 0;
  }

  get page() {
    if (!this.#page) throw new Error('FreeCut bridge page is not open');
    return this.#page;
  }

  static async open({ freecutRoot, build = false, headless = true, timeoutMs = 60_000 }) {
    const bridge = new FreeCutBridge({ freecutRoot });
    await bridge.#open({ build, headless, timeoutMs });
    return bridge;
  }

  async #open({ build, headless, timeoutMs }) {
    const fs = await import('node:fs');
    const renderCore = path.join(this.#root, 'headless', 'lib', 'render-core.mjs');
    if (!fs.existsSync(renderCore)) {
      throw new Error(`FreeCut harness not found at ${renderCore}`);
    }
    const { startHarness } = await import(pathToFileURL(renderCore).href);
    const { harnessUrl, closeServers } = await startHarness({ build });
    this.#closeServers = closeServers;
    const require = createRequire(path.join(this.#root, 'package.json'));
    const { chromium } = require('playwright');
    this.#browser = await chromium.launch({ channel: 'chrome', headless });
    this.#context = await this.#browser.newContext();
    const page = await this.#context.newPage();
    page.on('pageerror', (error) => this.pageErrors.push(String(error?.message ?? error)));
    page.on('console', (message) => {
      if (message.type() !== 'error') return;
      const text = message.text();
      if (text.includes('favicon')) return;
      this.consoleErrors.push(text);
    });
    await page.goto(harnessUrl, { waitUntil: 'load', timeout: timeoutMs });
    await page.waitForFunction(() => Boolean(window.freecut?.ready), { timeout: timeoutMs });
    this.#page = page;
  }

  /**
   * Apply one batch of FreeCut wire ops to a project document in the workbench.
   * @param {{project: object, ops: object[], media?: Array<{mediaId: string, metadata: object}>}} input
   */
  async apply({ project, ops, media }) {
    if (!Array.isArray(ops) || ops.length === 0) throw new Error('apply requires at least one op');
    this.applied += 1;
    return this.page.evaluate(
      (payload) => window.freecut.editProject(payload),
      { project, ops, media: media ?? [] },
    );
  }

  async close() {
    if (this.#browser) await this.#browser.close().catch(() => {});
    if (this.#closeServers) await Promise.resolve(this.#closeServers()).catch(() => {});
    this.#browser = null;
    this.#context = null;
    this.#page = null;
    this.#closeServers = null;
  }
}
