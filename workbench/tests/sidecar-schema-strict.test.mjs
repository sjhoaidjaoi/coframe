import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { authoritativeEditStateHash } from '../src/edit-state-hash.mjs';
import { inspectStateFile } from '../src/state-store.mjs';
import { createWorkspace } from './helpers/workspace.mjs';

function validV2(projectId, project) {
  const hash = authoritativeEditStateHash(project);
  return {
    schemaVersion: 'coframe.edit-state/v2',
    projectId,
    revision: 3,
    hashVersion: 'coframe.edit-state-hash/v2',
    authoritativeHash: hash,
    timelineHash: hash,
    initializedAt: '2026-12-10T00:00:00.000Z',
    updatedAt: '2026-12-10T00:00:01.000Z',
    lastCommandId: null,
    appliedCommands: [],
    externalChangeCount: 0,
    recoveryUnverified: false,
    legacyHistoryUnverifiable: false,
    migrationConflict: false,
    recoveryConflict: false,
  };
}

function inspectTemporary(value) {
  const dir = fs.mkdtempSync(path.join(process.env.TEMP ?? process.env.TMP ?? '.', 'coframe-schema-'));
  const file = path.join(dir, 'edit-state.json');
  fs.writeFileSync(file, JSON.stringify(value, null, 2));
  return inspectStateFile(file);
}

test('v2 missing authoritativeHash or hashVersion is invalid-schema, never legacy', () => {
  const { projectId, project } = createWorkspace();
  const missingHash = validV2(projectId, project);
  delete missingHash.authoritativeHash;
  assert.equal(inspectTemporary(missingHash).status, 'invalid-schema');

  const missingVersion = validV2(projectId, project);
  delete missingVersion.hashVersion;
  assert.equal(inspectTemporary(missingVersion).status, 'invalid-schema');
});

test('v2 rejects wrong hash version, malformed hash and invalid counters', () => {
  const { projectId, project } = createWorkspace();
  for (const mutate of [
    (value) => { value.hashVersion = 'coframe.edit-state-hash/v1'; },
    (value) => { value.authoritativeHash = 'sha256:not-hex'; },
    (value) => { value.revision = -1; },
    (value) => { value.updatedAt = 'not-a-date'; },
    (value) => { value.externalChangeCount = -1; },
  ]) {
    const value = validV2(projectId, project);
    mutate(value);
    assert.equal(inspectTemporary(value).status, 'invalid-schema');
  }
});

test('only the explicit coframe.edit-state/v1 schema enters legacy classification', () => {
  const { projectId } = createWorkspace();
  const result = inspectTemporary({
    schemaVersion: 'coframe.edit-state/v1',
    projectId,
    revision: 7,
    timelineHash: 'sha256:legacy',
    appliedCommands: [],
  });
  assert.equal(result.status, 'legacy');

  const future = inspectTemporary({
    schemaVersion: 'coframe.edit-state/v3',
    projectId,
    revision: 7,
    timelineHash: 'sha256:legacy',
    appliedCommands: [],
  });
  assert.equal(future.status, 'invalid-schema');
});

test('external media bytes do not change the project edit-state hash', () => {
  const { root, projectId, project } = createWorkspace();
  const before = authoritativeEditStateHash(project);
  const media = path.join(root, 'media', 'm-video', 'clip.mp4');
  const original = fs.readFileSync(media);
  fs.writeFileSync(media, Buffer.concat([original, Buffer.from('changed-media-bytes')]));
  assert.equal(authoritativeEditStateHash(project), before);
});

test('unknown future project fields remain covered by the edit-state hash', () => {
  const { project } = createWorkspace();
  const before = authoritativeEditStateHash(project);
  const changed = structuredClone(project);
  changed.timeline.futureEditingField = { enabled: true };
  assert.notEqual(authoritativeEditStateHash(changed), before);
});
