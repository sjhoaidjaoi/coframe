import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';
import {
  assertExternalConsent,
  createExternalProvider,
  loadProviderConfig,
} from '../src/understanding/provider.mjs';
import { REPO_ROOT, fixture, localDocument, providerPayload } from './understanding-helpers.mjs';
import { validateUnderstanding } from '../src/understanding/contracts.mjs';

const SECRET = 'coframe-test-secret-do-not-print-7f3a';

function keyframe() {
  const file = fixture('keyframe.jpg');
  const bytes = fs.readFileSync(file);
  return {
    id: 'kf-shot-0001',
    shotId: 'shot-0001',
    file,
    expectedBytes: bytes.length,
    sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
    bytes,
  };
}

const CONSENT = Object.freeze({
  authorized: true,
  purpose: 'test',
  dataTypes: ['keyframes', 'prompt'],
});

function baseEnv(port, overrides = {}) {
  return {
    COFRAME_EXTERNAL_MODEL_ENABLED: 'true',
    COFRAME_MODEL_PROVIDER: 'openai-compatible',
    COFRAME_MODEL_ID: 'test-vision-model',
    COFRAME_MODEL_BASE_URL: `http://127.0.0.1:${port}/v1`,
    COFRAME_MODEL_API_KEY: SECRET,
    COFRAME_MODEL_TIMEOUT_MS: '3000',
    COFRAME_MODEL_MAX_RETRIES: '1',
    ...overrides,
  };
}

async function withMockServer(handlerFactory, fn) {
  const state = { handler: null, requests: [] };
  const server = http.createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const body = Buffer.concat(chunks).toString('utf8');
    state.requests.push({ url: request.url, headers: request.headers, body });
    if (state.handler) {
      await state.handler(request, response, body);
    } else {
      response.writeHead(500).end('no handler');
    }
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  state.handler = handlerFactory(port);
  try {
    await fn({ port, state });
  } finally {
    server.closeAllConnections?.();
    await new Promise((resolve) => server.close(resolve));
  }
}

function json(response, status, payload) {
  response.writeHead(status, { 'content-type': 'application/json' });
  response.end(JSON.stringify(payload));
}

function chat(content) {
  return {
    choices: [{ message: { content } }],
    usage: { prompt_tokens: 10, completion_tokens: 20, total_tokens: 30 },
  };
}

function makeProvider(port, envOverrides = {}, configOverrides = {}) {
  const env = baseEnv(port, envOverrides);
  const config = { ...loadProviderConfig({ repoRoot: REPO_ROOT, env }), ...configOverrides };
  return createExternalProvider(config, {
    env,
    sleep: async () => {},
  });
}

test('provider: default configuration is disabled and cannot call out', () => {
  const config = loadProviderConfig({ repoRoot: REPO_ROOT, env: {} });
  assert.equal(config.externalEnabled, false);
  assert.throws(() => assertExternalConsent(config, {
    authorized: true,
    purpose: 'test',
    dataTypes: ['keyframes', 'prompt'],
  }), /disabled/);
});

test('provider: credentials in a config file are rejected', () => {
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-provider-config-'));
  fs.mkdirSync(path.join(repo, 'workbench'), { recursive: true });
  fs.writeFileSync(path.join(repo, 'workbench', 'understanding.provider.json'), JSON.stringify({
    provider: 'openai-compatible',
    apiKey: 'leaked',
  }));
  assert.throws(() => loadProviderConfig({ repoRoot: repo, env: {} }), /must not contain "apiKey"/);
  fs.rmSync(repo, { recursive: true, force: true });
});

test('provider: HTTPS is required for a non-loopback endpoint', () => {
  assert.throws(() => loadProviderConfig({
    repoRoot: REPO_ROOT,
    env: baseEnv(443, { COFRAME_MODEL_BASE_URL: 'http://example.com/v1' }),
  }), /HTTPS/);
});

test('provider: successful response sends only keyframe images plus prompt', async () => {
  await withMockServer(() => (request, response) => {
    json(response, 200, chat(JSON.stringify(providerPayload())));
  }, async ({ port, state }) => {
    const provider = makeProvider(port);
    const result = await provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    });
    assert.equal(result.raw.segments[0].shotId, 'shot-0001');
    assert.equal(result.requestId.length > 10, true);
    assert.equal(result.outbound.dataTypes.includes('keyframes'), true);
    assert.equal(result.outbound.keyframeIds[0], 'kf-shot-0001');
    assert.equal(state.requests.length, 1);
    assert.equal(state.requests[0].url, '/v1/chat/completions');
    assert.equal(state.requests[0].headers.authorization, `Bearer ${SECRET}`);
    assert.ok(state.requests[0].body.includes('data:image/jpeg;base64,'));
    assert.ok(state.requests[0].body.includes('Shot list'));
    assert.ok(!state.requests[0].body.includes('ftyp'));
    assert.ok(!state.requests[0].body.includes('source.mp4'));
    assert.equal(result.stats.successes, 1);
  });
});

test('provider: 401 is classified, redacted and not retried', async () => {
  await withMockServer(() => (request, response) => {
    response.writeHead(401, { 'content-type': 'text/plain' });
    response.end(`invalid key ${SECRET}`);
  }, async ({ port, state }) => {
    const provider = makeProvider(port);
    await assert.rejects(provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    }), (error) => {
      assert.equal(error.code, 'PROVIDER_AUTH_FAILED');
      assert.equal(error.status, 401);
      assert.equal(String(error.message).includes(SECRET), false);
      assert.ok(String(error.message).includes('[REDACTED]'));
      return true;
    });
    assert.equal(state.requests.length, 1);
  });
});

test('provider: transient 500 is retried once and then succeeds', async () => {
  await withMockServer(() => {
    let count = 0;
    return (request, response) => {
      count += 1;
      if (count === 1) {
        response.writeHead(500).end('temporary');
        return;
      }
      json(response, 200, chat(JSON.stringify(providerPayload())));
    };
  }, async ({ port, state }) => {
    const provider = makeProvider(port);
    const result = await provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    });
    assert.equal(state.requests.length, 2);
    assert.equal(result.stats.retries, 1);
    assert.equal(result.stats.requests, 2);
  });
});

test('provider: exhausted retry budget is classified', async () => {
  await withMockServer(() => (request, response) => {
    response.writeHead(503).end('unavailable');
  }, async ({ port, state }) => {
    const provider = makeProvider(port);
    await assert.rejects(provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    }), (error) => {
      assert.equal(error.code, 'PROVIDER_RETRY_EXHAUSTED');
      assert.match(error.message, /retry budget exhausted/);
      return true;
    });
    assert.equal(state.requests.length, 2);
  });
});

test('provider: timeout and caller cancellation are separate outcomes', async () => {
  await withMockServer(() => async (request, response) => {
    await new Promise((resolve) => setTimeout(resolve, 1800));
    if (!response.destroyed) json(response, 200, chat(JSON.stringify(providerPayload())));
  }, async ({ port }) => {
    const provider = makeProvider(port, { COFRAME_MODEL_TIMEOUT_MS: '1000' });
    await assert.rejects(provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    }), (error) => error.code === 'PROVIDER_TIMEOUT');

    const controller = new AbortController();
    const cancelled = provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: controller.signal,
      consent: CONSENT,
    });
    setTimeout(() => controller.abort(), 50);
    await assert.rejects(cancelled, (error) => error.code === 'PROVIDER_CANCELLED');
  });
});

test('provider: invalid JSON and missing fields are rejected at the boundary', async () => {
  await withMockServer(() => {
    let count = 0;
    return (request, response) => {
      count += 1;
      if (count === 1) json(response, 200, chat('this is not json'));
      else json(response, 200, chat(JSON.stringify({ segments: [] })));
    };
  }, async ({ port }) => {
    const provider = makeProvider(port);
    await assert.rejects(provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    }), /invalid JSON/);
    await assert.rejects(provider.analyze({
      local: validateUnderstanding(localDocument()),
      keyframes: [keyframe()],
      signal: new AbortController().signal,
      consent: CONSENT,
    }), /no segments/);
  });
});
