/**
 * CoFrame edit command executor (R00.2-R1).
 *
 * Real execution chain:
 *
 *   validate -> project lock -> journal reconcile -> project + media access
 *   checks -> state load (fail closed on damage) -> idempotency ledger ->
 *   revision check -> FreeCut wire ops through the real timeline action layer ->
 *   post-state verification -> pre-commit out-of-band check -> journaled commit
 *
 * Guarantees that R00.2-R1 adds on top of R00.2.4:
 *
 * - Idempotency is decided by a content fingerprint, not by id/key equality.
 *   Same id + same key + different params is a conflict, never a replay.
 * - A damaged sidecar or op log stops the command instead of resetting
 *   revision to 0.
 * - The commit is a write-ahead journal applied under a per-project lock, so a
 *   crash mid-commit is recoverable and repeated recovery is idempotent.
 * - If the project document changed after it was read (manual browser save,
 *   another process), the command is refused rather than overwriting that edit.
 */
import fs from 'node:fs';
import { ERROR_CODES, buildResult, validateCommand } from './command-schema.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from './edit-state-hash.mjs';
import { FreeCutBridge } from './freecut-bridge.mjs';
import {
  FINGERPRINT_VERSION,
  buildLedgerEntry,
  buildLedgerIndex,
  buildReplayResult,
  readLedger,
  requestFingerprint,
  resolveIdempotency,
} from './idempotency.mjs';
import {
  JournalError,
  acquireProjectLock,
  applyTransaction,
  markCommitted,
  reconcileLocked,
  releaseProjectLock,
  writeJournal,
} from './journal.mjs';
import { planCommand } from './op-plans.mjs';
import {
  EditStateError,
  appendOpLog,
  loadEditState,
  readOpLogStrict,
  readStateSummary,
  recordApplied,
} from './state-store.mjs';
import { toTimelineV1 } from './timeline-v1.mjs';
import { computeMediaLinks, loadProjectDocument, mediaExists, readMediaMetadata } from './workspace.mjs';

/** Thrown by an injected fault. Never converted into a command result. */
export class FaultInjectionError extends Error {
  constructor(point) {
    super(`fault injected at ${point}`);
    this.name = 'FaultInjectionError';
    this.point = point;
  }
}

function rejection(command, code, message, extra = {}) {
  return buildResult(command, {
    status: 'rejected',
    code,
    message,
    revisionBefore: extra.revisionBefore ?? null,
    revisionAfter: extra.revisionAfter ?? null,
    affected: extra.affected ?? { clipIds: [], linkedClipIds: [] },
    verification: extra.verification ?? { passed: false, checks: [] },
    durationMs: extra.durationMs ?? null,
    fingerprint: extra.fingerprint ?? null,
    fingerprintVersion: extra.fingerprintVersion ?? null,
  });
}

export class EditCommandExecutor {
  #workspaceRoot;
  #freecutRoot;
  #bridge;
  #ownsBridge;
  #now;
  #faultHook;
  #lockOptions;

  constructor({
    workspaceRoot,
    freecutRoot,
    bridge,
    ownsBridge = false,
    now = () => Date.now(),
    faultHook = null,
    lock = {},
  }) {
    if (!workspaceRoot) throw new Error('workspaceRoot is required');
    if (!freecutRoot) throw new Error('freecutRoot is required');
    this.#workspaceRoot = workspaceRoot;
    this.#freecutRoot = freecutRoot;
    this.#bridge = bridge ?? null;
    this.#ownsBridge = ownsBridge;
    this.#now = now;
    this.#faultHook = faultHook;
    this.#lockOptions = { ttlMs: 60_000, waitMs: 0, ...lock };
  }

  static async create({ workspaceRoot, freecutRoot, build = false, headless = true, now, faultHook, lock }) {
    const bridge = await FreeCutBridge.open({ freecutRoot, build, headless });
    return new EditCommandExecutor({
      workspaceRoot,
      freecutRoot,
      bridge,
      ownsBridge: true,
      now,
      faultHook,
      lock,
    });
  }

  get workspaceRoot() {
    return this.#workspaceRoot;
  }

  async close() {
    if (this.#ownsBridge && this.#bridge) await this.#bridge.close();
  }

  #fault(point) {
    if (this.#faultHook) this.#faultHook(point);
  }

  /** Read-only state summary. Performs no initialization, migration or repair. */
  readState(projectId) {
    const { project } = loadProjectDocument(this.#workspaceRoot, projectId);
    return readStateSummary(this.#workspaceRoot, projectId, project);
  }

  /**
   * Lock-protected recovery/migration entry. Reconcile first, then load the
   * state so a valid legacy sidecar is migrated and a damaged state is recovered
   * under the same lock.
   */
  async recover(projectId) {
    const lock = await acquireProjectLock(this.#workspaceRoot, projectId, {
      commandId: 'recover',
      ...this.#lockOptions,
    });
    try {
      const report = reconcileLocked(this.#workspaceRoot, projectId, {
        faultHook: (point) => this.#fault(point),
      });
      const document = loadProjectDocument(this.#workspaceRoot, projectId);
      const loaded = loadEditState(this.#workspaceRoot, projectId, document.project, {
        reason: 'explicit-recover',
        faultHook: (point) => this.#fault(point),
      });
      return {
        ...report,
        revision: loaded.state.revision,
        recovered: report.recovered,
        migrated: loaded.migrated,
        recoveryUnverified: loaded.state.recoveryUnverified ?? false,
        legacyHistoryUnverifiable: loaded.state.legacyHistoryUnverifiable ?? false,
        recoveryConflict: loaded.state.recoveryConflict ?? false,
        migrationConflict: loaded.state.migrationConflict ?? false,
      };
    } finally {
      releaseProjectLock(this.#workspaceRoot, projectId, lock.token);
    }
  }

  #mediaMetadataResolver() {
    return (mediaId) => readMediaMetadata(this.#workspaceRoot, mediaId);
  }

  #logRejection(command, result, state) {
    try {
      appendOpLog(this.#workspaceRoot, command.projectId, {
        type: 'command-rejected',
        commandId: command.commandId,
        idempotencyKey: command.idempotencyKey,
        operationType: command.operationType,
        fingerprint: result.fingerprint ?? null,
        revision: state?.revision ?? null,
        code: result.code,
        message: result.message,
        at: new Date().toISOString(),
      });
    } catch {
      // Never let audit logging mask the original rejection.
    }
  }

  /**
   * Execute one EditCommand/v1 JSON envelope.
   * @returns {Promise<object>} EditResult/v1
   */
  async execute(rawCommand) {
    const startedAt = this.#now();

    const validated = validateCommand(rawCommand);
    if (!validated.ok) {
      return rejection(rawCommand ?? null, validated.code, validated.message, {
        durationMs: this.#now() - startedAt,
      });
    }
    const command = validated.command;
    const fingerprint = requestFingerprint(command);

    let lock;
    try {
      lock = await acquireProjectLock(this.#workspaceRoot, command.projectId, {
        commandId: command.commandId,
        ...this.#lockOptions,
      });
    } catch (error) {
      const code = error instanceof JournalError
        ? ERROR_CODES[error.code] ?? ERROR_CODES.LOCK_UNAVAILABLE
        : ERROR_CODES.JOURNAL_ERROR;
      return rejection(command, code, error.message, {
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion: FINGERPRINT_VERSION,
      });
    }

    try {
      return await this.#executeLocked(command, fingerprint, startedAt);
    } finally {
      releaseProjectLock(this.#workspaceRoot, command.projectId, lock.token);
    }
  }

  async #executeLocked(command, fingerprint, startedAt) {
    const projectId = command.projectId;
    const fingerprintVersion = FINGERPRINT_VERSION;
    this.#fault('after-lock');

    // 1. Complete any interrupted commit before reading anything.
    try {
      reconcileLocked(this.#workspaceRoot, projectId);
    } catch (error) {
      return rejection(command, ERROR_CODES.RECOVERY_FAILED, `journal recovery failed: ${error.message}`, {
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
    }

    // 2. Project document.
    let document;
    try {
      document = loadProjectDocument(this.#workspaceRoot, projectId);
    } catch (error) {
      return rejection(command, ERROR_CODES[error.code] ?? ERROR_CODES.PROJECT_NOT_FOUND, error.message, {
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
    }
    if (document.project.id && document.project.id !== projectId) {
      return rejection(
        command,
        ERROR_CODES.PROJECT_STATE_UNREADABLE,
        `project directory "${projectId}" contains a document with id "${document.project.id}"`,
        { durationMs: this.#now() - startedAt, fingerprint, fingerprintVersion },
      );
    }

    // 3. Sidecar state: damaged state fails closed.
    let loaded;
    try {
      loaded = loadEditState(this.#workspaceRoot, projectId, document.project);
    } catch (error) {
      const code =
        error instanceof EditStateError && error.code === 'STATE_CORRUPTED'
          ? ERROR_CODES.STATE_CORRUPTED
          : ERROR_CODES.PROJECT_STATE_UNREADABLE;
      return rejection(command, code, error.message, {
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
    }
    const { state } = loaded;
    const observedHash = loaded.hash;

    // 3b. Op-log integrity. A torn final line is tolerated (that append never
    //     completed and the transaction is not committed); corruption anywhere
    //     else stops the command instead of hiding history.
    const oplog = readOpLogStrict(this.#workspaceRoot, projectId);
    const oplogCorruption = oplog.corruptLines.filter((line) => !line.tornTail);
    if (oplogCorruption.length > 0) {
      return rejection(
        command,
        ERROR_CODES.STATE_CORRUPTED,
        `op log for "${projectId}" has ${oplogCorruption.length} unreadable line(s); refusing to continue`,
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
    }
    // A torn final op-log record is not rejected here: only the transaction that
    // wrote it can prove its origin, and applyTransaction re-proves it against
    // the journal step before any byte is touched. Anything it cannot prove
    // there is refused byte-identically.
    const tornOplogPending = Boolean(oplog.tail?.invalid);

    // 4. Idempotency ledger (authoritative, unbounded).
    const ledger = readLedger(this.#workspaceRoot, projectId);
    const hardCorruption = ledger.corruptLines.filter((line) => !line.tornTail);
    if (hardCorruption.length > 0) {
      return rejection(
        command,
        ERROR_CODES.STATE_CORRUPTED,
        `idempotency ledger for "${projectId}" has ${hardCorruption.length} unreadable line(s); refusing to continue`,
        { durationMs: this.#now() - startedAt, fingerprint, fingerprintVersion, revisionBefore: state.revision, revisionAfter: state.revision },
      );
    }
    if (ledger.tail?.invalid) {
      return rejection(
        command,
        ERROR_CODES.JSONL_TORN_TAIL_UNVERIFIABLE,
        'idempotency ledger ends with an unterminated record that no journal could verify; owner review is required',
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
    }
    const ledgerIndex = buildLedgerIndex(ledger.entries);
    if (ledgerIndex.duplicateCommandIds.length > 0 || ledgerIndex.duplicateIdempotencyKeys.length > 0) {
      return rejection(
        command,
        ERROR_CODES.IDEMPOTENCY_HISTORY_UNVERIFIABLE,
        'idempotency ledger contains duplicate command identity and cannot be indexed safely',
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
    }

    const decision = resolveIdempotency({ index: ledgerIndex, command, fingerprint });
    if (decision.kind === 'replay') {
      return buildReplayResult(decision.entry, command, { durationMs: this.#now() - startedAt });
    }
    if (decision.kind === 'conflict') {
      const unverifiable = ['legacy-record-unverifiable', 'result-unavailable', 'ambiguous-history'].includes(
        decision.reason,
      );
      const result = rejection(
        command,
        unverifiable ? ERROR_CODES.IDEMPOTENCY_HISTORY_UNVERIFIABLE : ERROR_CODES.DUPLICATE_COMMAND,
        `idempotency conflict (${decision.reason}): commandId="${command.commandId}" key="${command.idempotencyKey}"`,
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
      this.#logRejection(command, result, state);
      return result;
    }

    // Write gate is intentionally after safe replay. Existing verified results
    // remain replayable, but no new edit may run in an uncertain state.
    const gateReasons = [];
    if (state.recoveryConflict) gateReasons.push('recoveryConflict');
    if (state.migrationConflict) gateReasons.push('migrationConflict');
    // A torn op-log tail whose only audit reason is `oplog-incomplete` may be
    // repaired by the very transaction that wrote it: applyTransaction proves
    // the torn bytes against the journal step before touching the file. Every
    // other uncertainty keeps the write gate closed.
    const auditReasons = loaded.historyAudit?.reasons ?? [];
    const tornOnlyUnverified =
      Boolean(tornOplogPending) &&
      auditReasons.length > 0 &&
      auditReasons.every((reason) => reason === 'oplog-incomplete');
    if (state.recoveryUnverified && !tornOnlyUnverified) gateReasons.push('recoveryUnverified');
    if (state.legacyHistoryUnverifiable) gateReasons.push('legacyHistoryUnverifiable');
    if (gateReasons.length > 0) {
      const result = rejection(
        command,
        state.recoveryConflict || state.migrationConflict
          ? ERROR_CODES.OWNER_REVIEW_REQUIRED
          : ERROR_CODES.RECOVERY_REQUIRED,
        `new edits are blocked pending owner verification (${gateReasons.join(', ')})`,
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
      this.#logRejection(command, result, state);
      return result;
    }

    // 5. Revision check.
    if (command.expectedRevision !== state.revision) {
      const result = rejection(
        command,
        ERROR_CODES.REVISION_CONFLICT,
        `expected revision ${command.expectedRevision} but the project is at revision ${state.revision}${loaded.drift ? ' (timeline changed outside the command layer)' : ''}`,
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
      this.#logRejection(command, result, state);
      return result;
    }

    const timeline = toTimelineV1(document.project, { revision: state.revision, stateHash: observedHash });
    const projectFps = timeline.project.rate.num / timeline.project.rate.den;
    const mediaMetadata = this.#mediaMetadataResolver();

    // 6. Media access check.
    if (command.operationType === 'addClip') {
      const mediaId = command.params.mediaId;
      if (!mediaExists(this.#workspaceRoot, mediaId) || !mediaMetadata(mediaId)) {
        const result = rejection(command, ERROR_CODES.MEDIA_NOT_FOUND, `media "${mediaId}" is not present in the workspace`, {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        });
        this.#logRejection(command, result, state);
        return result;
      }
    }

    const sourceDurationFrames = (clipId) => {
      const clip = timeline.clips.find((entry) => entry.id === clipId);
      if (!clip?.mediaId) return null;
      const metadata = mediaMetadata(clip.mediaId);
      if (!metadata) return null;
      const fps = Number.isInteger(metadata.fps) && metadata.fps > 0 ? metadata.fps : projectFps;
      const duration = Number.isFinite(metadata.duration) ? metadata.duration : 0;
      return Math.max(1, Math.round(duration * fps));
    };

    // 7. Plan against the real timeline.
    const planned = planCommand(command, { timeline, projectFps, mediaMetadata, sourceDurationFrames });
    if (!planned.ok) {
      const result = rejection(command, planned.code, planned.message, {
        revisionBefore: state.revision,
        revisionAfter: state.revision,
        verification: { passed: false, checks: [{ name: 'plan', passed: false, detail: planned.detail ?? null }] },
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
      this.#logRejection(command, result, state);
      return result;
    }

    // 8. Drive the real FreeCut action layer.
    const running = { project: document.project, timeline, projectFps, stepResults: [] };
    const mediaPayload = planned.mediaIds
      .map((mediaId) => ({ mediaId, metadata: mediaMetadata(mediaId) }))
      .filter((entry) => entry.metadata);

    for (const [index, step] of planned.steps.entries()) {
      let built;
      try {
        built = step(running);
      } catch (error) {
        if (error instanceof FaultInjectionError) throw error;
        const result = rejection(command, ERROR_CODES.APPLY_FAILED, `step ${index + 1} planning failed: ${error.message}`, {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        });
        this.#logRejection(command, result, state);
        return result;
      }
      if (!built || built.ops.length === 0) {
        running.stepResults.push({ results: [], note: built?.note ?? '' });
        continue;
      }
      let applied;
      try {
        applied = await this.#bridge.apply({ project: running.project, ops: built.ops, media: mediaPayload });
      } catch (error) {
        if (error instanceof FaultInjectionError) throw error;
        const result = rejection(
          command,
          ERROR_CODES.APPLY_FAILED,
          `workbench action layer rejected step ${index + 1}: ${error.message}`,
          { revisionBefore: state.revision, revisionAfter: state.revision, durationMs: this.#now() - startedAt, fingerprint, fingerprintVersion },
        );
        this.#logRejection(command, result, state);
        return result;
      }
      const failed = (applied.results ?? []).filter((entry) => !entry.ok);
      if (failed.length > 0) {
        const result = rejection(
          command,
          ERROR_CODES.APPLY_FAILED,
          `workbench action layer reported failure: ${failed.map((entry) => `${entry.op}: ${entry.error ?? 'unknown'}`).join('; ')}`,
          {
            revisionBefore: state.revision,
            revisionAfter: state.revision,
            verification: {
              passed: false,
              checks: failed.map((entry) => ({ name: `step:${entry.op}`, passed: false, detail: entry.error ?? null })),
            },
            durationMs: this.#now() - startedAt,
            fingerprint,
            fingerprintVersion,
          },
        );
        this.#logRejection(command, result, state);
        return result;
      }
      running.project = applied.project;
      running.timeline = toTimelineV1(applied.project);
      running.stepResults.push({ results: applied.results ?? [], note: built.note });
    }

    // 9. Post-state verification.
    const checks = planned.verify({
      finalProject: running.project,
      finalTimeline: running.timeline,
      stepResults: running.stepResults,
    });
    const failedChecks = checks.filter((entry) => !entry.passed);
    if (failedChecks.length > 0) {
      const clampedTrim =
        command.operationType === 'trimClip' && failedChecks.some((entry) => entry.name === 'trimClip:not-clamped');
      const pushedPlacement =
        command.operationType === 'addClip' && failedChecks.some((entry) => entry.name.endsWith(':startFrame'));
      const code = clampedTrim
        ? ERROR_CODES.TRIM_CLAMPED
        : pushedPlacement
          ? ERROR_CODES.TIMELINE_RANGE_INVALID
          : ERROR_CODES.VERIFICATION_FAILED;
      const hint = pushedPlacement
        ? 'the requested start frame overlaps an existing clip on the target track, so the workbench pushed the clip elsewhere; choose a free frame or another track'
        : '';
      const result = rejection(
        command,
        code,
        `post-state verification failed: ${failedChecks.map((entry) => entry.name).join(', ')}${hint ? ` — ${hint}` : ''}`,
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          verification: { passed: false, checks },
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
      this.#logRejection(command, result, state);
      return result;
    }

    // 10. Pre-commit out-of-band check: refuse to overwrite an edit that landed
    //     after we read the document (manual browser save, other process).
    this.#fault('before-precommit');
    let currentDocument;
    try {
      currentDocument = loadProjectDocument(this.#workspaceRoot, projectId).project;
    } catch (error) {
      return rejection(command, ERROR_CODES.PROJECT_STATE_UNREADABLE, `project became unreadable: ${error.message}`, {
        revisionBefore: state.revision,
        revisionAfter: state.revision,
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
    }
    const currentHash = authoritativeEditStateHash(currentDocument);
    if (currentHash !== observedHash) {      const result = rejection(
        command,
        ERROR_CODES.CONCURRENT_MODIFICATION,
        'the project document changed after it was read (manual save or another writer); refusing to overwrite that edit',
        {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          verification: { passed: true, checks },
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        },
      );
      this.#logRejection(command, result, state);
      return result;
    }

    this.#fault('after-precommit');

    // 11. Build the full result first: the ledger must store the exact envelope
    //     a replay has to return.
    const txnId = `txn-${process.pid}-${this.#now()}-${Math.random().toString(36).slice(2, 8)}`;
    const executedAt = new Date().toISOString();
    const committedProject = { ...running.project, updatedAt: this.#now() };
    const nextHash = authoritativeEditStateHash(committedProject);
    const result = buildResult(command, {
      status: 'applied',
      code: ERROR_CODES.OK,
      message: `${command.operationType} applied`,
      revisionBefore: state.revision,
      revisionAfter: state.revision + 1,
      affected: planned.affected(),
      verification: { passed: true, checks },
      inverse: planned.inverse?.() ?? null,
      durationMs: this.#now() - startedAt,
      fingerprint,
      fingerprintVersion,
      txnId,
      executedAt,
    });

    const nextState = {
      ...recordApplied(state, command, result, { fingerprint, txnId }),
      revision: state.revision + 1,
      authoritativeHash: nextHash,
      timelineHash: nextHash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      updatedAt: executedAt,
    };

    const mediaLinks = computeMediaLinks(this.#workspaceRoot, projectId, planned.mediaIds);
    const ledgerEntry = buildLedgerEntry({ command, fingerprint, result, txnId });
    const oplogEntries = [
      {
        type: 'command-applied',
        schemaVersion: command.schemaVersion,
        commandId: command.commandId,
        idempotencyKey: command.idempotencyKey,
        operationType: command.operationType,
        fingerprint,
        fingerprintVersion,
        source: command.source,
        params: command.params,
        revisionBefore: state.revision,
        revisionAfter: nextState.revision,
        stateHash: nextHash,
        hashVersion: EDIT_STATE_HASH_VERSION,
        affected: planned.affected(),
        inverse: planned.inverse?.() ?? null,
        verification: { passed: true, checks },
        result,
        at: executedAt,
      },
      {
        type: 'command-result',
        commandId: command.commandId,
        status: result.status,
        code: result.code,
        at: executedAt,
      },
    ];

    // 12. Write-ahead journal, then apply it. A crash anywhere after the
    //     journal is durable is repaired by reconcile() on the next run.
    const txn = {
      schemaVersion: 'coframe.txn-journal/v2',
      txnId,
      projectId,
      commandId: command.commandId,
      createdAt: executedAt,
      state: 'prepared',
      hashVersion: EDIT_STATE_HASH_VERSION,
      projectHashBefore: observedHash,
      projectHashAfter: nextHash,
      revisionBefore: state.revision,
      revisionAfter: nextState.revision,
      steps: [
        {
          kind: 'project',
          document: committedProject,
          projectHashBefore: observedHash,
          projectHashAfter: nextHash,
        },
        { kind: 'media-links', document: mediaLinks.document },
        { kind: 'sidecar', document: nextState },
        { kind: 'oplog', entries: oplogEntries },
        { kind: 'ledger', entry: ledgerEntry },
      ],
    };

    this.#fault('before-journal');
    writeJournal(this.#workspaceRoot, projectId, txn);
    this.#fault('after-journal');
    applyTransaction(this.#workspaceRoot, projectId, txn, { faultHook: (point) => this.#fault(point) });
    markCommitted(this.#workspaceRoot, projectId, txn);
    this.#fault('before-response');

    return result;
  }
}

/** Read a command JSON file, rejecting anything that is not a single object. */
export function readCommandFile(file) {
  if (!fs.existsSync(file)) {
    const error = new Error(`command file not found: ${file}`);
    error.code = 'COMMAND_INVALID';
    throw error;
  }
  const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (Array.isArray(parsed)) {
    const error = new Error('command file must contain one command object, not an array');
    error.code = 'COMMAND_INVALID';
    throw error;
  }
  return parsed;
}
