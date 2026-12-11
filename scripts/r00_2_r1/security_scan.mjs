#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const OUTPUT = path.join(ROOT, '.tools', 'r00.2-r1', 'repair-evidence', 'security');
fs.mkdirSync(OUTPUT, { recursive: true });

function filesUnder(directory) {
  if (!fs.existsSync(directory)) return [];
  const found = [];
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) found.push(...filesUnder(file));
    else if (entry.isFile() && ['.mjs', '.js', '.ts', '.tsx'].includes(path.extname(entry.name))) found.push(file);
  }
  return found;
}

const targets = [
  ...filesUnder(path.join(ROOT, 'workbench', 'src')),
  ...filesUnder(path.join(ROOT, 'workbench', 'bin')),
  ...filesUnder(path.join(ROOT, 'scripts', 'r00_2_r1')),
];
const unique = [...new Set(targets)].sort();
const syntax = [];
for (const file of unique.filter((value) => path.extname(value) === '.mjs')) {
  const result = spawnSync(process.execPath, ['--check', file], { encoding: 'utf8' });
  syntax.push({ file: path.relative(ROOT, file), exitCode: result.status, stderr: result.stderr.trim() });
}

const patterns = [
  {
    id: 'DYNAMIC_CODE_EXECUTION',
    regex: /\b(?:eval\s*\(|new\s+Function\s*\()/g,
  },
  {
    id: 'SHELL_STRING_EXECUTION',
    regex: /\b(?:execSync|exec)\s*\(\s*[`'"]/g,
  },
  {
    id: 'UNREVIEWED_NETWORK_API',
    regex: /\b(?:fetch\s*\(|https?\.request\s*\(|WebSocket\s*\()/g,
  },
  {
    id: 'POSSIBLE_SECRET_LITERAL',
    regex: /\b(?:api[_-]?key|secret|password|token)\b\s*[:=]\s*['"][^'"]{12,}['"]/gi,
  },
];
const findings = [];
for (const file of unique) {
  const text = fs.readFileSync(file, 'utf8');
  for (const pattern of patterns) {
    pattern.regex.lastIndex = 0;
    let match;
    while ((match = pattern.regex.exec(text))) {
      const line = text.slice(0, match.index).split(/\r?\n/).length;
      findings.push({
        rule: pattern.id,
        file: path.relative(ROOT, file),
        line,
        excerpt: text.split(/\r?\n/)[line - 1]?.trim().slice(0, 180) ?? '',
      });
    }
  }
}

const syntaxFailures = syntax.filter((entry) => entry.exitCode !== 0);
const report = {
  schemaVersion: 'coframe.security-static-scan/v1',
  generatedAt: new Date().toISOString(),
  status: syntaxFailures.length === 0 && findings.length === 0 ? 'PASS_WITH_BOUNDARY' : 'NEEDS_FIX',
  scope: unique.map((file) => path.relative(ROOT, file)),
  tools: {
    node: process.version,
    syntaxCheck: 'node --check',
    patternScanner: 'repository-local deterministic source scan',
  },
  syntax,
  findings,
  dependencyVulnerabilityAudit: {
    status: 'NOT_EVALUATED',
    reason: 'No repository-local npm command is available in this execution environment; no network install was attempted.',
  },
  boundary: 'Static source checks do not replace dependency advisory scanning, runtime penetration testing or owner security acceptance.',
};

const output = path.join(OUTPUT, 'static-security-scan.json');
fs.writeFileSync(output, `${JSON.stringify(report, null, 2)}\n`);
process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
process.exitCode = report.status === 'NEEDS_FIX' ? 2 : 0;
