#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const OUTPUT = path.join(ROOT, '.tools', 'r00.2-r1', 'repair-evidence', 'supply-chain');
fs.mkdirSync(OUTPUT, { recursive: true });

function sha256(file) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

function git(cwd, args) {
  const result = spawnSync('git', args, { cwd, encoding: 'utf8' });
  if (result.status !== 0) throw new Error(`git ${args.join(' ')} failed in ${cwd}: ${result.stderr}`);
  return result.stdout.trim();
}

function readJson(file) {
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
}

function licenseSpdx(file) {
  if (!file || !fs.existsSync(file)) return null;
  const text = fs.readFileSync(file, 'utf8');
  if (/MIT License/i.test(text) || /Permission is hereby granted, free of charge/i.test(text)) return 'MIT';
  if (/Apache License\s+Version 2\.0/i.test(text)) return 'Apache-2.0';
  if (/GNU GENERAL PUBLIC LICENSE\s+Version 3/i.test(text)) return 'GPL-3.0-only';
  if (/ISC/i.test(text)) return 'ISC';
  return null;
}

const sources = [
  {
    name: 'FreeCut',
    directory: '.tools/freecut-upstream',
    fixedCommit: '5ceeeb388eef5423640b7db157706274bf1b8165',
    role: 'Unique writable timeline/runtime base',
    modifications: 'Not modified in this repair. Preserve existing local dirty/untracked worktree as evidence.',
  },
  {
    name: 'MakeMyClip Editor',
    directory: '.tools/makemyclip-editor-upstream',
    fixedCommit: 'a64efe20dab55a426213d4cc2e1a76776e10020f',
    role: 'Protocol/revision/reconcile semantics reference only',
    modifications: 'No source copied or modified. CoFrame implementations are independent.',
  },
  {
    name: 'OpenCut Classic',
    directory: '.tools/opencut-classic-upstream',
    fixedCommit: 'cf5e79e919144200294fb9fed22a222592a0aeea',
    role: 'Time-base and command-stack semantics reference only',
    modifications: 'No source copied or modified. CoFrame implementations are independent.',
  },
];

const sourceManifest = [];
for (const source of sources) {
  const dir = path.join(ROOT, source.directory);
  const licenseFile = path.join(dir, 'LICENSE');
  const noticeFile = path.join(dir, 'NOTICE');
  const actualCommit = fs.existsSync(dir) ? git(dir, ['rev-parse', 'HEAD']) : null;
  const spdx = licenseSpdx(licenseFile);
  sourceManifest.push({
    project: source.name,
    directory: source.directory,
    fixedCommit: source.fixedCommit,
    actualCommit,
    commitVerified: actualCommit === source.fixedCommit,
    licenseFile: fs.existsSync(licenseFile) ? path.relative(ROOT, licenseFile) : null,
    licenseSha256: fs.existsSync(licenseFile) ? sha256(licenseFile) : null,
    noticeFile: fs.existsSync(noticeFile) ? path.relative(ROOT, noticeFile) : null,
    spdx,
    role: source.role,
    modifications: source.modifications,
    distributionObligation: 'Retain the upstream copyright and license text with any distributed copies or substantial portions; make local modifications available where required.',
    status: actualCommit === source.fixedCommit && spdx ? 'REVIEW_READY' : 'BLOCKED',
  });
}

const freecutRoot = path.join(ROOT, '.tools', 'freecut-upstream');
const lockFile = path.join(freecutRoot, 'package-lock.json');
const lock = readJson(lockFile);
const components = [];
const unresolvedLicenses = [];
if (lock?.packages) {
  for (const [key, value] of Object.entries(lock.packages)) {
    if (!key) continue;
    const packageFile = path.join(freecutRoot, key, 'package.json');
    const installed = readJson(packageFile);
    const license = installed?.license ?? value.license ?? null;
    const name = installed?.name ?? value.name ?? path.basename(key);
    const version = installed?.version ?? value.version ?? null;
    if (!license) unresolvedLicenses.push({ name, version, package: key, reason: 'license-not-found-in-install-tree-or-lockfile' });
    components.push({
      type: 'library',
      name,
      version: version ?? 'unknown',
      bomRef: `npm:${name}@${version ?? 'unknown'}`,
      purl: `pkg:npm/${encodeURIComponent(name)}@${encodeURIComponent(version ?? 'unknown')}`,
      licenses: license ? [{ license: typeof license === 'string' ? { id: license } : { name: JSON.stringify(license) } }] : [],
      properties: [
        { name: 'coframe.installPath', value: key },
        { name: 'coframe.installedTreePresent', value: String(fs.existsSync(path.join(freecutRoot, key))) },
        { name: 'coframe.lockfile', value: 'package-lock.json' },
      ],
    });
  }
}

components.unshift({
  type: 'application',
  name: 'CoFrame Workbench',
  version: '0.2.0',
  bomRef: 'coframe-workbench-0.2.0',
  licenses: [{ license: { id: 'NOASSERTION' } }],
  properties: [
    { name: 'coframe.scope', value: 'R00.2-R1 first-party source and tests' },
    { name: 'coframe.externalRuntimeDependencies', value: 'none in workbench/package.json' },
  ],
});

const freecutPackage = readJson(path.join(freecutRoot, 'package.json'));
const sbom = {
  bomFormat: 'CycloneDX',
  specVersion: '1.5',
  serialNumber: `urn:uuid:${createHash('sha256').update(`${lockFile}:${sha256(lockFile)}`).digest('hex').replace(/^(.{8})(.{4})(.{4})(.{4})(.{12}).*$/, '$1-$2-$3-$4-$5')}`,
  version: 1,
  metadata: {
    timestamp: new Date().toISOString(),
    component: {
      type: 'application',
      name: freecutPackage?.name ?? 'freecut',
      version: freecutPackage?.version ?? '0.0.0',
      licenses: [{ license: { id: sourceManifest[0].spdx ?? 'NOASSERTION' } }],
    },
    properties: [
      { name: 'coframe.freecut.commit', value: sourceManifest[0].actualCommit ?? 'missing' },
      { name: 'coframe.freecut.lockfile', value: path.relative(ROOT, lockFile) },
      { name: 'coframe.freecut.lockfile.sha256', value: fs.existsSync(lockFile) ? sha256(lockFile) : null },
      { name: 'coframe.generated.from', value: 'actual package-lock.json plus installed node_modules/package.json' },
    ],
  },
  components,
};

const boundaries = [
  {
    owner: 'CoFrame first-party',
    files: ['workbench/src/*.mjs', 'workbench/tests/*.mjs', 'scripts/r00_2_r1/*.mjs'],
    source: 'Original implementation for this repository; no upstream code copy.',
  },
  {
    owner: 'FreeCut',
    files: ['.tools/freecut-upstream/**'],
    source: `Fixed upstream commit ${sourceManifest[0].actualCommit}; existing local changes are preserved and are not modified by this repair.`,
  },
  {
    owner: 'MakeMyClip/OpenCut reference',
    files: ['docs/coframe-v2/r002.1-fusion-matrix.md'],
    source: 'Semantic reference only; runtime/source remains outside the first-party tree.',
  },
];

const status = sourceManifest.every((entry) => entry.status === 'REVIEW_READY') && components.length > 0 && unresolvedLicenses.length === 0
  ? 'REVIEW_READY'
  : 'BLOCKED';
const report = {
  schemaVersion: 'coframe.supply-chain-audit/v1',
  generatedAt: new Date().toISOString(),
  status,
  statusMeaning: 'REVIEW_READY is evidence completeness, not a legal conclusion. BLOCKED means at least one source or dependency license could not be determined.',
  sources: sourceManifest,
  boundaries,
  dependencyEvidence: {
    lockfile: path.relative(ROOT, lockFile),
    lockfileSha256: fs.existsSync(lockFile) ? sha256(lockFile) : null,
    installedPackages: components.length - 1,
    unresolvedLicenses,
  },
  sbom: path.relative(ROOT, path.join(OUTPUT, 'freecut-sbom.cdx.json')),
};

fs.writeFileSync(path.join(OUTPUT, 'third-party-licenses.json'), `${JSON.stringify(report, null, 2)}\n`);
fs.writeFileSync(path.join(OUTPUT, 'freecut-sbom.cdx.json'), `${JSON.stringify(sbom, null, 2)}\n`);
const markdown = [
  '# R00.2-R1 Third-Party Source and License Audit',
  '',
  `Status: \`${status}\``,
  '',
  '| Project | Commit | SPDX | Role | Status |',
  '| --- | --- | --- | --- | --- |',
  ...sourceManifest.map((entry) => `| ${entry.project} | \`${entry.actualCommit}\` | \`${entry.spdx ?? 'NOASSERTION'}\` | ${entry.role} | ${entry.status} |`),
  '',
  `SBOM components from actual lockfile/install tree: **${components.length - 1}**`,
  '',
  `Unresolved dependency licenses: **${unresolvedLicenses.length}**`,
  '',
  'This file is an evidence manifest, not a legal conclusion. Missing licenses remain blocked and are listed in `third-party-licenses.json`.',
  '',
].join('\n');
fs.writeFileSync(path.join(OUTPUT, 'THIRD-PARTY-LICENSES.md'), markdown);
process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
