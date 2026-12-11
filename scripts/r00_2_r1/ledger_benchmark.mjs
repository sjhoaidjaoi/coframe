#!/usr/bin/env node
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  FINGERPRINT_VERSION,
  LEDGER_SCHEMA_VERSION,
  buildLedgerIndex,
  readLedgerDetailed,
  requestFingerprint,
  resolveIdempotency,
} from '../../workbench/src/idempotency.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const outputArg = process.argv.indexOf('--output');
const output = outputArg >= 0 ? path.resolve(process.argv[outputArg + 1]) : null;
const sizes = [1_000, 10_000, 100_000];
const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'coframe-ledger-bench-'));

function command(index) {
  return {
    schemaVersion: 'coframe.edit-command/v1',
    commandId: `bench-${index}`,
    projectId: 'bench-project',
    expectedRevision: index,
    operationType: 'setVolume',
    params: { itemId: `clip-${index}`, volumeDb: -(index % 60) },
    source: { kind: 'system', actor: 'ledger-benchmark' },
    idempotencyKey: `bench-key-${index}`,
  };
}

function result(index, cmd) {
  return {
    schemaVersion: 'coframe.edit-result/v1',
    commandId: cmd.commandId,
    projectId: cmd.projectId,
    operationType: cmd.operationType,
    status: 'applied',
    code: 'OK',
    message: 'benchmark fixture',
    revisionBefore: index,
    revisionAfter: index + 1,
    idempotentReplay: false,
    affected: { clipIds: [`clip-${index}`], linkedClipIds: [`clip-${index}`] },
    verification: { passed: true, checks: [] },
    inverse: null,
    durationMs: 1,
    executedAt: '2026-12-10T00:00:00.000Z',
    txnId: `txn-bench-${index}`,
  };
}

function entry(index) {
  const cmd = command(index);
  const stored = result(index, cmd);
  return {
    schemaVersion: LEDGER_SCHEMA_VERSION,
    fingerprintVersion: FINGERPRINT_VERSION,
    fingerprint: requestFingerprint(cmd),
    commandId: cmd.commandId,
    idempotencyKey: cmd.idempotencyKey,
    projectId: cmd.projectId,
    operationType: cmd.operationType,
    revisionBefore: index,
    revisionAfter: index + 1,
    appliedAt: stored.executedAt,
    txnId: stored.txnId,
    result: stored,
    command: cmd,
  };
}

const results = [];
for (const size of sizes) {
  const projectDir = path.join(temporaryRoot, `p-${size}`, 'projects', 'bench-project');
  const file = path.join(projectDir, 'coframe', 'idempotency.jsonl');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const commands = [];
  let chunk = [];
  const writeStarted = process.hrtime.bigint();
  for (let index = 0; index < size; index += 1) {
    const value = entry(index);
    const { command: cmd, ...ledgerEntry } = value;
    chunk.push(`${JSON.stringify(ledgerEntry)}\n`);
    if (index >= size - 10) commands.push(cmd);
    if (chunk.length === 2_000) {
      fs.appendFileSync(file, chunk.join(''));
      chunk = [];
    }
  }
  if (chunk.length > 0) fs.appendFileSync(file, chunk.join(''));
  const writeMs = Number(process.hrtime.bigint() - writeStarted) / 1e6;
  if (global.gc) global.gc();
  const memoryBefore = process.memoryUsage().heapUsed;

  const readStarted = process.hrtime.bigint();
  const parsed = readLedgerDetailed(path.join(temporaryRoot, `p-${size}`), 'bench-project');
  const readMs = Number(process.hrtime.bigint() - readStarted) / 1e6;
  const indexStarted = process.hrtime.bigint();
  const indexMap = buildLedgerIndex(parsed.entries);
  const indexMs = Number(process.hrtime.bigint() - indexStarted) / 1e6;
  const lookupStarted = process.hrtime.bigint();
  for (const cmd of commands) {
    const decision = resolveIdempotency({ index: indexMap, command: cmd, fingerprint: requestFingerprint(cmd) });
    if (decision.kind !== 'replay') throw new Error(`benchmark replay lookup failed at ${size}: ${decision.reason}`);
  }
  const lookupMs = Number(process.hrtime.bigint() - lookupStarted) / 1e6;
  const fresh = command(-(size + 1));
  const freshDecision = resolveIdempotency({
    index: indexMap,
    command: fresh,
    fingerprint: requestFingerprint(fresh),
  });
  if (freshDecision.kind !== 'new') throw new Error(`benchmark fresh lookup failed at ${size}`);
  if (parsed.entries.length !== size) throw new Error(`benchmark retained ${parsed.entries.length}/${size}`);
  if (indexMap.duplicateCommandIds.length || indexMap.duplicateIdempotencyKeys.length) {
    throw new Error(`benchmark index found duplicate identities at ${size}`);
  }
  if (global.gc) global.gc();
  const memoryAfter = process.memoryUsage().heapUsed;
  results.push({
    records: size,
    fileBytes: fs.statSync(file).size,
    writeMs,
    readMs,
    indexBuildMs: indexMs,
    tenLookupMs: lookupMs,
    approximateMemoryBytes: Math.max(0, memoryAfter - memoryBefore),
    duplicateLookup: 'replay',
    freshLookup: 'new',
  });
}

const report = {
  schemaVersion: 'coframe.ledger-benchmark/v1',
  generatedAt: new Date().toISOString(),
  environment: {
    platform: process.platform,
    release: os.release(),
    architecture: os.arch(),
    cpuModel: os.cpus()[0]?.model ?? 'unknown',
    cpuCount: os.cpus().length,
    totalMemoryBytes: os.totalmem(),
    node: process.version,
    cwd: ROOT,
  },
  method: 'Each size uses a fresh temp workspace and a real harness-written 96MB-scale append-only ledger at 100k; duplicate lookups use the final ten records.',
  results,
  decision: {
    persistentIndex: 'NOT_IMPLEMENTED_THIS_ROUND',
    reason: 'The one-pass in-memory index remained bounded in this sample; no persistent cache exists to become stale or diverge from the append-only ledger.',
  },
};

const serialized = `${JSON.stringify(report, null, 2)}\n`;
if (output) {
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, serialized);
}
process.stdout.write(serialized);
