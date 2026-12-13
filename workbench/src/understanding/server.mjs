/**
 * Minimal read-only workbench for CoFrameClipUnderstanding/v1.
 *
 * The server is loopback-only, has no upload endpoint, and serves the existing
 * FreeCut editor in an iframe next to a read-only understanding panel. It never
 * writes project, timeline or edit-command data.
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { assertContained, readRegularFile } from '../durable-fs.mjs';
import { assertComponent, listMediaIds, loadProjectDocument, readMediaMetadata, workspacePaths } from '../workspace.mjs';
import { loadProviderConfig, describeProvider } from './provider.mjs';
import { loadLatestUnderstanding, readJob, resolveKeyframeFile } from './store.mjs';
import { hashFile } from './ffmpeg.mjs';
import { resolveMediaSource } from './media-analyzer.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEB_ROOT = path.join(HERE, 'web');
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
};

function json(response, status, body) {
  const payload = JSON.stringify(body);
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(payload),
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
  });
  response.end(payload);
}

function errorBody(code, message) {
  return { error: { code, message } };
}

function projectTitle(project, projectId) {
  const candidate = project?.title ?? project?.name ?? project?.projectName ?? project?.meta?.title;
  return typeof candidate === 'string' && candidate.trim() ? candidate.trim().slice(0, 160) : projectId;
}

function listProjects(workspaceRoot) {
  const projectsDir = workspacePaths(workspaceRoot).projects;
  if (!fs.existsSync(projectsDir)) return [];
  return fs.readdirSync(projectsDir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && /^[A-Za-z0-9._:-]{1,128}$/.test(entry.name))
    .map((entry) => {
      try {
        const { project } = loadProjectDocument(workspaceRoot, entry.name);
        return { projectId: entry.name, title: projectTitle(project, entry.name) };
      } catch {
        return { projectId: entry.name, title: entry.name, unreadable: true };
      }
    })
    .sort((a, b) => a.projectId.localeCompare(b.projectId));
}

function assetRows(workspaceRoot, projectId) {
  assertComponent(projectId, 'projectId');
  loadProjectDocument(workspaceRoot, projectId);
  return listMediaIds(workspaceRoot).map((assetId) => {
    const metadata = readMediaMetadata(workspaceRoot, assetId) ?? {};
    let latest = null;
    let job = null;
    try {
      const loaded = loadLatestUnderstanding(workspaceRoot, projectId, assetId);
      if (loaded) {
        latest = {
          sourceHash: loaded.document.sourceHash,
          status: loaded.document.status,
          semanticStatus: loaded.document.semanticStatus,
          provider: loaded.document.provider,
          createdAt: loaded.document.createdAt,
          updatedAt: loaded.document.updatedAt,
          segmentCount: loaded.document.sceneSegments.length,
        };
      }
    } catch {
      latest = { status: 'unreadable' };
    }
    try {
      job = readJob(workspaceRoot, projectId, assetId);
    } catch {
      job = null;
    }
    return {
      assetId,
      fileName: typeof metadata.fileName === 'string' ? metadata.fileName : null,
      durationMs: Number.isFinite(Number(metadata.durationMs)) ? Number(metadata.durationMs) : null,
      width: Number.isFinite(Number(metadata.width)) ? Number(metadata.width) : null,
      height: Number.isFinite(Number(metadata.height)) ? Number(metadata.height) : null,
      bytes: Number.isFinite(Number(metadata.bytes)) ? Number(metadata.bytes) : null,
      latest,
      job,
    };
  });
}

async function understandingResponse(workspaceRoot, projectId, assetId, verify) {
  const loaded = loadLatestUnderstanding(workspaceRoot, projectId, assetId);
  const job = readJob(workspaceRoot, projectId, assetId);
  if (!loaded) {
    return { analysis: null, job, stale: null };
  }
  let stale = null;
  let staleReason = null;
  if (verify) {
    try {
      const source = resolveMediaSource(workspaceRoot, projectId, assetId);
      const actualHash = hashFile(source.file);
      stale = actualHash !== loaded.document.sourceHash;
      staleReason = stale ? 'source_hash_changed' : null;
    } catch {
      stale = null;
      staleReason = 'freshness_check_unavailable';
    }
  }
  return { analysis: loaded.document, job, stale, staleReason };
}

function sendStatic(response, relative) {
  const file = assertContained(WEB_ROOT, path.join(WEB_ROOT, relative), 'web asset');
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    json(response, 404, errorBody('NOT_FOUND', 'not found'));
    return;
  }
  const contentType = MIME[path.extname(file).toLowerCase()] ?? 'application/octet-stream';
  const body = fs.readFileSync(file);
  response.writeHead(200, {
    'content-type': contentType,
    'content-length': body.length,
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
    'content-security-policy': "default-src 'self'; img-src 'self' data:; frame-src http: https:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'",
  });
  response.end(body);
}

export function createUnderstandingServer({
  workspaceRoot,
  repoRoot,
  defaultProjectId = null,
  freecutUrl = 'http://127.0.0.1:5173',
  env = process.env,
}) {
  const root = path.resolve(workspaceRoot);
  const freecut = new URL(freecutUrl);
  if (!['http:', 'https:'].includes(freecut.protocol) || freecut.username || freecut.password) {
    throw new Error('freecut URL must be http(s) without credentials');
  }
  let providerStatus = null;
  try {
    providerStatus = describeProvider(loadProviderConfig({ repoRoot, env }));
  } catch (error) {
    providerStatus = { enabled: false, error: error.code ?? 'CONFIG_INVALID' };
  }

  const server = http.createServer(async (request, response) => {
    try {
      if (request.method !== 'GET' && request.method !== 'HEAD') {
        json(response, 405, errorBody('METHOD_NOT_ALLOWED', 'read-only server'));
        return;
      }
      const url = new URL(request.url, 'http://127.0.0.1');
      if (url.pathname === '/' || url.pathname === '/index.html') {
        sendStatic(response, 'understanding.html');
        return;
      }
      if (url.pathname === '/understanding.css' || url.pathname === '/understanding.js') {
        sendStatic(response, url.pathname.slice(1));
        return;
      }
      if (url.pathname === '/api/health') {
        json(response, 200, { ok: true, service: 'coframe-understanding', version: 'mvp-02.1' });
        return;
      }
      if (url.pathname === '/api/config') {
        json(response, 200, {
          freecutUrl: freecut.toString(),
          defaultProjectId,
          provider: providerStatus,
        });
        return;
      }
      if (url.pathname === '/api/projects') {
        json(response, 200, { projects: listProjects(root) });
        return;
      }
      if (url.pathname === '/api/assets') {
        const projectId = url.searchParams.get('project');
        if (!projectId) {
          json(response, 400, errorBody('INVALID_ARGUMENT', 'project is required'));
          return;
        }
        json(response, 200, { projectId, assets: assetRows(root, projectId) });
        return;
      }
      if (url.pathname === '/api/understanding') {
        const projectId = url.searchParams.get('project');
        const assetId = url.searchParams.get('asset');
        if (!projectId || !assetId) {
          json(response, 400, errorBody('INVALID_ARGUMENT', 'project and asset are required'));
          return;
        }
        const payload = await understandingResponse(root, projectId, assetId, url.searchParams.get('verify') === '1');
        json(response, payload.analysis ? 200 : 404, payload);
        return;
      }
      if (url.pathname === '/api/keyframe') {
        const projectId = url.searchParams.get('project');
        const assetId = url.searchParams.get('asset');
        const sourceHash = url.searchParams.get('hash');
        const relativePath = url.searchParams.get('path');
        if (!projectId || !assetId || !sourceHash || !relativePath) {
          json(response, 400, errorBody('INVALID_ARGUMENT', 'project, asset, hash and path are required'));
          return;
        }
        const file = resolveKeyframeFile(root, projectId, assetId, sourceHash, relativePath);
        const body = readRegularFile(file, { allowMissing: false, maxBytes: 4 * 1024 * 1024, label: 'keyframe' });
        response.writeHead(200, {
          'content-type': 'image/jpeg',
          'content-length': body.length,
          'cache-control': 'private, max-age=300',
          'x-content-type-options': 'nosniff',
        });
        response.end(body);
        return;
      }
      json(response, 404, errorBody('NOT_FOUND', 'not found'));
    } catch (error) {
      const status = error?.code === 'PATH_UNSAFE' || error?.code === 'INVALID_ARGUMENT'
        ? 400
        : error?.code === 'KEYFRAME_NOT_FOUND' || error?.code === 'MEDIA_NOT_FOUND'
          ? 404
          : 500;
      json(response, status, errorBody(error.code ?? 'INTERNAL_ERROR', String(error.message ?? error).slice(0, 300)));
    }
  });
  server.on('clientError', (_error, socket) => {
    socket.end('HTTP/1.1 400 Bad Request\r\n\r\n');
  });
  return server;
}
