import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { applyTransaction, missingAppendSteps, writeJournal } from '../src/journal.mjs';
import { createWorkspace } from './helpers/workspace.mjs';
import { makeTransaction } from './helpers/r1-fixtures.mjs';

function setup() {
  const workspace = createWorkspace();
  const target = structuredClone(workspace.project);
  target.timeline.masterBusDb = -2;
  const txn = makeTransaction(workspace.project, target);
  writeJournal(workspace.root, workspace.projectId, txn);
  const coframe = path.join(workspace.root, 'projects', workspace.projectId, 'coframe');
  const oplogStep = txn.steps.find((step) => step.kind === 'oplog');
  const ledgerStep = txn.steps.find((step) => step.kind === 'ledger');
  const entries = oplogStep.entries.map((entry, index) => ({ ...entry, txnId: txn.txnId, seq: index }));
  const ledger = path.join(coframe, 'idempotency.jsonl');
  fs.writeFileSync(ledger, `${JSON.stringify({ ...ledgerStep.entry, txnId: txn.txnId })}\n`);
  return {
    ...workspace,
    txn,
    coframe,
    oplog: path.join(coframe, 'oplog.jsonl'),
    entries,
  };
}

test('a torn tail matched to a journal record is quarantined and completed', () => {
  const f = setup();
  const full = `${JSON.stringify(f.entries[1])}\n`;
  const torn = full.slice(0, Math.floor(full.length / 2));
  fs.writeFileSync(f.oplog, `${JSON.stringify(f.entries[0])}\n${torn}`);
  const missing = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.deepEqual(missing.keys, [`${f.txn.txnId}:1`]);
  applyTransaction(f.root, f.projectId, f.txn, { only: ['oplog', 'ledger'] });
  const text = fs.readFileSync(f.oplog, 'utf8');
  assert.ok(text.endsWith('\n'));
  const parsed = text.trim().split('\n').map((line) => JSON.parse(line));
  assert.equal(parsed.length, 2);
  assert.equal(parsed[1].seq, 1);
  const evidence = fs.readdirSync(f.coframe).filter((name) => name.includes('.torn.') && name.endsWith('.quarantine'));
  assert.equal(evidence.length, 1);
  assert.equal(fs.readFileSync(path.join(f.coframe, evidence[0]), 'utf8'), torn);
});

test('an unverifiable torn tail is preserved and blocks append', () => {
  const f = setup();
  const original = '{"unrelated":"partial"';
  fs.writeFileSync(f.oplog, original);
  assert.throws(
    () => missingAppendSteps(f.root, f.projectId, f.txn),
    (error) => error.code === 'JSONL_TORN_TAIL_UNVERIFIABLE',
  );
  assert.equal(fs.readFileSync(f.oplog, 'utf8'), original);
});

test('middle corruption and malformed terminated lines fail without repair', () => {
  const f = setup();
  const original = `${JSON.stringify(f.entries[0])}\nnot-json\n${JSON.stringify(f.entries[1])}\n`;
  fs.writeFileSync(f.oplog, original);
  assert.throws(
    () => missingAppendSteps(f.root, f.projectId, f.txn),
    (error) => error.code === 'JOURNAL_APPEND_CONFLICT',
  );
  assert.equal(fs.readFileSync(f.oplog, 'utf8'), original);

  fs.writeFileSync(f.oplog, `${JSON.stringify(f.entries[0])}\nnot-json\n`);
  assert.throws(
    () => missingAppendSteps(f.root, f.projectId, f.txn),
    (error) => error.code === 'JOURNAL_APPEND_CONFLICT',
  );
});

test('a real child process exit after a partial append remains repairable exactly once', () => {
  const f = setup();
  const full = `${JSON.stringify(f.entries[1])}\n`;
  const prefix = full.slice(0, Math.floor(full.length / 3));
  const script = [
    "const fs=require('node:fs');",
    "const file=process.argv[1];",
    "const bytes=Buffer.from(process.argv[2],'utf8');",
    "const offset=Number(process.argv[3]);",
    "const fd=fs.openSync(file,'a');",
    "fs.writeSync(fd,bytes.subarray(offset));",
    "fs.closeSync(fd);",
    "process.exit(137);",
  ].join('');
  const split = Math.floor(prefix.length / 2);
  fs.writeFileSync(f.oplog, `${JSON.stringify(f.entries[0])}\n${prefix.slice(0, split)}`);
  const child = spawnSync(process.execPath, ['-e', script, f.oplog, prefix, split], { encoding: 'utf8' });
  assert.equal(child.status, 137);

  const first = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.deepEqual(first.keys, [`${f.txn.txnId}:1`]);
  applyTransaction(f.root, f.projectId, f.txn, { only: ['oplog', 'ledger'] });
  const second = missingAppendSteps(f.root, f.projectId, f.txn);
  assert.equal(second.count, 0);
  assert.equal(fs.readFileSync(f.oplog, 'utf8').trim().split('\n').length, 2);
});
