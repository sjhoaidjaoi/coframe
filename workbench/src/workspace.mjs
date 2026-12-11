/**
 * Workspace access for the CoFrame edit command layer.
 *
 * Workspace layout is FreeCut's own (see the fixed upstream
 * `headless/lib/workspace.mjs`): `projects/{projectId}/project.json`,
 * `media/{mediaId}/{source file}`, `media/{mediaId}/metadata.json`,
 * `projects/{projectId}/media-links.json`.
 *
 * Every path component is validated before it is used, so a command cannot
 * escape the workspace root through ids.
 */
import fs from 'node:fs';
import path from 'node:path';
import {
  assertContained,
  assertSafeDirectoryPath,
  ensureSafeDirectory,
  readRegularFile,
  writeFileAtomic,
} from './durable-fs.mjs';

const SAFE_COMPONENT = /^[A-Za-z0-9._:-]{1,128}$/;
const NON_SOURCE_NAMES = new Set(['metadata.json', 'thumbnail.jpg', 'thumbnail.meta.json', 'source.link.json', 'cache']);

export function assertComponent(value, label) {
  if (typeof value !== 'string' || !SAFE_COMPONENT.test(value) || value === '.' || value === '..') {
    throw new Error(`${label} is not a safe workspace path component: ${JSON.stringify(value)}`);
  }
  return value;
}

export function workspacePaths(workspaceRoot) {
  const root = path.resolve(workspaceRoot);
  return {
    root,
    projects: assertContained(root, path.join(root, 'projects'), 'projects directory'),
    media: assertContained(root, path.join(root, 'media'), 'media directory'),
    projectDir: (projectId) =>
      assertContained(
        root,
        path.join(root, 'projects', assertComponent(projectId, 'projectId')),
        'project directory',
      ),
    projectFile: (projectId) =>
      assertContained(
        root,
        path.join(root, 'projects', assertComponent(projectId, 'projectId'), 'project.json'),
        'project file',
      ),
    mediaLinksFile: (projectId) =>
      assertContained(
        root,
        path.join(root, 'projects', assertComponent(projectId, 'projectId'), 'media-links.json'),
        'media-links file',
      ),
    mediaDir: (mediaId) =>
      assertContained(root, path.join(root, 'media', assertComponent(mediaId, 'mediaId')), 'media directory'),
  };
}

export function projectExists(workspaceRoot, projectId) {
  return fs.existsSync(workspacePaths(workspaceRoot).projectFile(projectId));
}

export function loadProjectDocument(workspaceRoot, projectId) {
  const paths = workspacePaths(workspaceRoot);
  assertSafeDirectoryPath(workspaceRoot, paths.projectDir(projectId), { allowMissing: true });
  const file = paths.projectFile(projectId);
  if (!fs.existsSync(file)) {
    const error = new Error(`project "${projectId}" not found in workspace`);
    error.code = 'PROJECT_NOT_FOUND';
    throw error;
  }
  const raw = readRegularFile(file, { allowMissing: false, maxBytes: 256 * 1024 * 1024, label: 'project document' }).toString('utf8');
  let project;
  try {
    project = JSON.parse(raw);
  } catch (cause) {
    const error = new Error(`project "${projectId}" project.json is not valid JSON: ${cause.message}`);
    error.code = 'PROJECT_STATE_UNREADABLE';
    throw error;
  }
  return { project, projectFile: file };
}

/** Atomic project write: temp file in the same directory, then rename. */
export function writeProjectDocument(workspaceRoot, projectId, project) {
  const file = workspacePaths(workspaceRoot).projectFile(projectId);
  writeFileAtomic(workspaceRoot, file, JSON.stringify(project, null, 2));
  return file;
}

export function readMediaMetadata(workspaceRoot, mediaId) {
  const file = path.join(workspacePaths(workspaceRoot).mediaDir(mediaId), 'metadata.json');
  if (!fs.existsSync(file)) return null;
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
}

export function mediaExists(workspaceRoot, mediaId) {
  const dir = workspacePaths(workspaceRoot).mediaDir(mediaId);
  if (!fs.existsSync(dir)) return false;
  return fs.readdirSync(dir, { withFileTypes: true }).some((entry) => entry.isFile() && !NON_SOURCE_NAMES.has(entry.name));
}

export function listMediaIds(workspaceRoot) {
  const dir = workspacePaths(workspaceRoot).media;
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort();
}

/**
 * Compute the media-links document a commit should write, without writing it.
 * The commit layer needs the full document so it can be journaled and applied
 * atomically with the other files.
 */
export function computeMediaLinks(workspaceRoot, projectId, mediaIds) {
  const file = workspacePaths(workspaceRoot).mediaLinksFile(projectId);
  let links = { version: '1.0', mediaIds: [] };
  if (fs.existsSync(file)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
      if (parsed && Array.isArray(parsed.mediaIds)) links = parsed;
    } catch {
      // A corrupt link file is rebuilt from the timeline below rather than trusted.
    }
  }
  const known = new Set(links.mediaIds.map((entry) => (typeof entry === 'string' ? entry : entry?.id)));
  const added = [];
  let stamp = Date.now();
  for (const mediaId of mediaIds) {
    if (!mediaId || known.has(mediaId)) continue;
    links.mediaIds.push({ id: mediaId, addedAt: stamp++ });
    known.add(mediaId);
    added.push(mediaId);
  }
  return { document: links, added, changed: added.length > 0 };
}

/**
 * Make sure a media id is associated with the project, mirroring the app's
 * `projects/{id}/media-links.json`. Without this the workbench media library
 * would not surface media the timeline already references.
 *
 * Direct-write variant kept for callers that are not inside a transaction.
 * The executor uses `computeMediaLinks` + the journal instead.
 */
export function ensureMediaLinked(workspaceRoot, projectId, mediaIds) {
  const { document, added, changed } = computeMediaLinks(workspaceRoot, projectId, mediaIds);
  if (changed) {
    const file = workspacePaths(workspaceRoot).mediaLinksFile(projectId);
    ensureSafeDirectory(workspaceRoot, path.dirname(file));
    writeFileAtomic(workspaceRoot, file, JSON.stringify(document, null, 2));
  }
  return added;
}
