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
import {
  BATCH_REF_PATTERN,
  ERROR_CODES,
  buildResult,
  validateCommand,
  validateOperationParams,
} from './command-schema.mjs';
import { EDIT_STATE_HASH_VERSION, authoritativeEditStateHash } from './edit-state-hash.mjs';
import { appendFileDurable } from './durable-fs.mjs';
import { FreeCutBridge } from './freecut-bridge.mjs';
import {
  DEFAULT_AI_PRINCIPAL,
  authorizeCommand,
  ownerAuditPath,
  ownerAuditRecord,
} from './principal.mjs';
import {
  createLocks,
  describeConflicts,
  emptyLockSet,
  normalizeLockSet,
  postEditConflicts,
  preflightConflicts,
  releaseLocks,
} from './lock-set.mjs';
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
  RecoveryAuthorizationError,
  appendRecoveryAudit,
  buildRecoveryPlan,
  consumeRecoveryNonce,
  isRecoveryNonceUsed,
  recoveryGrantDigest,
  recoveryPlanDigest,
  verifyRecoveryGrant,
} from './recovery-authorization.mjs';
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

/**
 * Fold any audit append failure (including an injected fault) into one
 * explicit, phase-tagged error. Recovery must never mistake a missing audit
 * record for success.
 */
function auditFailure(phase, error) {
  if (error?.code === ERROR_CODES.RECOVERY_AUDIT_FAILED) return error;
  return new RecoveryAuthorizationError(
    ERROR_CODES.RECOVERY_AUDIT_FAILED,
    `the recovery ${phase} audit record could not be persisted; recovery must not continue`,
    {
      phase,
      causeCode: error?.code ?? error?.name ?? null,
    },
  );
}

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
    lockConflicts: extra.lockConflicts ?? null,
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
  #principal;

  constructor({
    workspaceRoot,
    freecutRoot,
    bridge,
    ownsBridge = false,
    now = () => Date.now(),
    faultHook = null,
    lock = {},
    principal = DEFAULT_AI_PRINCIPAL,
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
    // R00.2.5-T02-R1: the trusted caller context is bound here by the host entry.
    // It is never read from the command; omitting it means "AI, least privilege".
    this.#principal = principal;
  }

  get principal() {
    return { channel: this.#principal.channel, actor: this.#principal.actor, keyId: this.#principal.keyId ?? null };
  }

  static async create({ workspaceRoot, freecutRoot, build = false, headless = true, now, faultHook, lock, principal }) {
    const bridge = await FreeCutBridge.open({ freecutRoot, build, headless });
    return new EditCommandExecutor({
      workspaceRoot,
      freecutRoot,
      bridge,
      ownsBridge: true,
      now,
      faultHook,
      lock,
      principal,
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
   * Lock-protected, owner-authorized recovery entry (R00.2.5-T02-R2).
   *
   * Recovery is the only write that can resolve a damaged/legacy history, so it
   * is deliberately NOT reachable from the AI entry and NOT gated by a fixed
   * confirmation string. The caller must be the trusted owner principal and must
   * present a grant signed over the live recovery plan; the nonce is consumed
   * under the same project lock, then the attempt, outcome and state transition
   * are appended to `coframe/recovery-audit.jsonl`.
   *
   * Audit ordering is fail-closed (R2.1):
   *   lock -> plan -> grant -> nonce -> strict "started" -> recovery writes.
   * If "started" cannot be persisted, the recovery never starts even though the
   * one-time nonce is already burned. If the recovery succeeds but "succeeded"
   * cannot be persisted, the caller gets `RECOVERY_COMPLETED_AUDIT_INCOMPLETE`
   * instead of an unconditional success.
   */
  async recover(projectId, { authorization = null, reason = 'explicit-recover' } = {}) {
    if (!this.#principal || this.#principal.channel !== 'owner' || !this.#principal.key) {
      throw new RecoveryAuthorizationError(
        ERROR_CODES.RECOVERY_REQUIRES_OWNER,
        'recovery is an owner-only write; the AI entry and automation principals cannot recover or migrate',
      );
    }
    const lock = await acquireProjectLock(this.#workspaceRoot, projectId, {
      commandId: 'recover',
      ...this.#lockOptions,
    });
    let plan = null;
    let planDigest = null;
    try {
      plan = buildRecoveryPlan(this.#workspaceRoot, projectId);
      planDigest = recoveryPlanDigest(plan);
      const beforeState = {
        revision: plan.projectRevision,
        stateFile: plan.state.exists ? 'present' : 'missing',
        journals: plan.journals.length,
      };
      const nonce = typeof authorization?.nonce === 'string' ? authorization.nonce : null;
      const verification = verifyRecoveryGrant({
        principal: this.#principal,
        plan,
        grant: authorization,
        workspaceRoot: this.#workspaceRoot,
        projectId,
        now: this.#now(),
        nonceAlreadyUsed: nonce !== null && isRecoveryNonceUsed(this.#workspaceRoot, projectId, nonce),
      });
      const auditBase = {
        type: 'recovery',
        result: null,
        operator: typeof authorization?.operator === 'string' ? authorization.operator : this.#principal.actor,
        keyId: this.#principal.keyId,
        nonce,
        grantDigest: recoveryGrantDigest(authorization),
        planDigest,
        reason,
        beforeState,
        afterState: null,
        failureReason: null,
      };
      if (!verification.ok) {
        this.#appendRecoveryAuditSafely(projectId, {
          ...auditBase,
          result: 'rejected',
          failureReason: `${verification.code}: ${verification.message}`,
        });
        throw new RecoveryAuthorizationError(verification.code, verification.message, {
          planDigest,
          grantDigest: auditBase.grantDigest,
        });
      }
      // Single use: consume the nonce before any recovery write. A crash after
      // this point burns the grant instead of leaving it replayable.
      consumeRecoveryNonce(this.#workspaceRoot, projectId, authorization, { at: new Date().toISOString() });
      // No reliable "started" record means no recovery write at all. This is
      // deliberately after nonce consumption: losing the grant is acceptable,
      // resuming without an audit trail is not.
      try {
        this.#fault('recovery-audit-started');
        appendRecoveryAudit(this.#workspaceRoot, projectId, {
          ...auditBase,
          grantDigest: verification.grantDigest,
          result: 'started',
        });
      } catch (error) {
        throw auditFailure('started', error);
      }
      let report;
      let loaded;
      try {
        report = reconcileLocked(this.#workspaceRoot, projectId, {
          faultHook: (point) => this.#fault(point),
        });
        const document = loadProjectDocument(this.#workspaceRoot, projectId);
        loaded = loadEditState(this.#workspaceRoot, projectId, document.project, {
          reason: 'explicit-recover',
          faultHook: (point) => this.#fault(point),
        });
      } catch (error) {
        try {
          this.#fault('recovery-audit-failed');
          appendRecoveryAudit(this.#workspaceRoot, projectId, {
            ...auditBase,
            grantDigest: verification.grantDigest,
            result: 'failed',
            failureReason: `${error.code ?? error.name ?? 'ERROR'}: ${error.message}`,
          });
        } catch (auditError) {
          throw new RecoveryAuthorizationError(
            ERROR_CODES.RECOVERY_AUDIT_FAILED,
            `recovery failed (${error.code ?? error.name ?? 'ERROR'}) and the failed audit record could not be persisted`,
            {
              phase: 'failed',
              recoveryCode: error.code ?? error.name ?? null,
              causeCode: auditError.code ?? auditError.name ?? null,
            },
          );
        }
        throw error;
      }
      const afterState = {
        revision: loaded.state.revision,
        status: loaded.state.recoveryUnverified ? 'recovery-unverified' : 'ok',
        recoveryConflict: loaded.state.recoveryConflict ?? false,
      };
      const result = {
        ...report,
        revision: loaded.state.revision,
        recovered: report.recovered,
        migrated: loaded.migrated,
        recoveryUnverified: loaded.state.recoveryUnverified ?? false,
        legacyHistoryUnverifiable: loaded.state.legacyHistoryUnverifiable ?? false,
        recoveryConflict: loaded.state.recoveryConflict ?? false,
        migrationConflict: loaded.state.migrationConflict ?? false,
        authorization: {
          action: authorization.action,
          operator: authorization.operator,
          keyId: authorization.keyId,
          nonce: authorization.nonce,
          planDigest: verification.planDigest,
          grantDigest: verification.grantDigest,
        },
      };
      try {
        this.#fault('recovery-audit-succeeded');
        appendRecoveryAudit(this.#workspaceRoot, projectId, {
          ...auditBase,
          grantDigest: verification.grantDigest,
          result: 'succeeded',
          afterState,
        });
      } catch (error) {
        // The recovery writes already happened. Never report this as a plain
        // success: the caller must be able to tell an unrecorded success apart
        // from a recovery that never ran.
        return {
          ...result,
          status: 'recovery-completed-audit-incomplete',
          code: ERROR_CODES.RECOVERY_COMPLETED_AUDIT_INCOMPLETE,
          message:
            'recovery completed, but the final audit record could not be persisted; treat the recovery as unverified',
          audit: {
            persisted: false,
            phase: 'succeeded',
            errorCode: error.code ?? error.name ?? null,
            causeCode: error.details?.causeCode ?? null,
          },
          authorization: { ...result.authorization, auditComplete: false },
        };
      }
      return {
        ...result,
        status: 'recovered',
      };
    } finally {
      releaseProjectLock(this.#workspaceRoot, projectId, lock.token);
    }
  }

  #appendRecoveryAuditSafely(projectId, record) {
    try {
      appendRecoveryAudit(this.#workspaceRoot, projectId, record);
    } catch {
      // A rejected attempt has no recovery write to gate; do not let the audit
      // append mask the authorization error. Started/failed/succeeded records
      // above are strict and never use this helper.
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

    // 0. Authority, decided by the trusted host context — not by the envelope.
    //    A command that claims a human source from the AI channel never reaches
    //    the lock layer, and an owner-channel command must carry a grant signed
    //    with the owner key for exactly this content.
    const authority = authorizeCommand(command, this.#principal, { now: this.#now() });
    if (!authority.ok) {
      const denied = rejection(command, authority.code, authority.message, {
        durationMs: this.#now() - startedAt,
      });
      this.#logRejection(command, denied, null);
      return denied;
    }
    if (authority.audit) {
      try {
        appendFileDurable(
          this.#workspaceRoot,
          ownerAuditPath(this.#workspaceRoot, command.projectId),
          `${JSON.stringify(ownerAuditRecord(authority.audit, { projectId: command.projectId }))}\n`,
        );
      } catch (error) {
        return rejection(command, ERROR_CODES.WRITE_FAILED, `owner authorization audit could not be recorded: ${error.message}`, {
          durationMs: this.#now() - startedAt,
        });
      }
    }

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

    // 3a. LockSet. A damaged lock set fails closed: an edit must never run while
    //     the set of human-approved objects cannot be read.
    let lockSet;
    try {
      lockSet = normalizeLockSet(state.locks);
    } catch (error) {
      const result = rejection(command, ERROR_CODES.LOCK_SET_INVALID, error.message, {
        revisionBefore: state.revision,
        revisionAfter: state.revision,
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
      this.#logRejection(command, result, state);
      return result;
    }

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

    // 5b. R00.2.5-T02 dispatch. Lock mutations and multi-operation batches share
    //     the same lock, journal, ledger and idempotency machinery as a single
    //     edit; they only differ in what they compute before the commit.
    if (command.operationType === 'lockItems' || command.operationType === 'unlockItems') {
      return this.#executeLockMutation(command, {
        document,
        state,
        lockSet,
        timeline,
        observedHash,
        startedAt,
        fingerprint,
        fingerprintVersion,
        oplog,
      });
    }
    if (command.operationType === 'batchEdit') {
      return this.#executeBatch(command, {
        document,
        state,
        lockSet,
        timeline,
        projectFps,
        mediaMetadata,
        observedHash,
        startedAt,
        fingerprint,
        fingerprintVersion,
        oplog,
      });
    }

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

    // 7b. Lock enforcement, before the first FreeCut action runs. Only an
    //     explicitly authorised human override (validated in command-schema) may
    //     pass this point with a conflicting lock.
    const overriding = command.force === true;
    if (!overriding) {
      const conflicts = preflightConflicts({
        locks: lockSet,
        timeline,
        operationType: command.operationType,
        params: command.params,
      });
      if (conflicts.length > 0) {
        const result = rejection(command, ERROR_CODES.LOCKED_RANGE_CONFLICT, describeConflicts(conflicts), {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          verification: {
            passed: false,
            checks: conflicts.map((entry) => ({ name: `lock:${entry.reason}`, passed: false, detail: entry.detail })),
          },
          lockConflicts: conflicts,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        });
        this.#logRejection(command, result, state);
        return result;
      }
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

    // 9b. Lock enforcement after every action ran: a side effect that rewrote a
    //     locked object (neighbour trim, transition, re-layout) is caught here,
    //     before the project document is touched.
    if (overriding) {
      checks.push({
        name: 'locks:overridden-by-human',
        passed: true,
        detail: { overrideReason: command.overrideReason, actor: command.source.actor, tool: command.source.tool },
      });
    } else {
      const conflicts = postEditConflicts({
        locks: lockSet,
        beforeTimeline: timeline,
        afterTimeline: running.timeline,
      });
      if (conflicts.length > 0) {
        const result = rejection(command, ERROR_CODES.LOCKED_RANGE_CONFLICT, describeConflicts(conflicts), {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          verification: {
            passed: false,
            checks: [
              ...checks,
              ...conflicts.map((entry) => ({ name: `lock:${entry.reason}`, passed: false, detail: entry.detail })),
            ],
          },
          lockConflicts: conflicts,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        });
        this.#logRejection(command, result, state);
        return result;
      }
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

  /** Mirror of the single-command source-window resolver, bound to one timeline. */
  #sourceDurationFramesFn(timeline, projectFps, mediaMetadata) {
    return (clipId) => {
      const clip = timeline.clips.find((entry) => entry.id === clipId);
      if (!clip?.mediaId) return null;
      const metadata = mediaMetadata(clip.mediaId);
      if (!metadata) return null;
      const fps = Number.isInteger(metadata.fps) && metadata.fps > 0 ? metadata.fps : projectFps;
      const duration = Number.isFinite(metadata.duration) ? metadata.duration : 0;
      return Math.max(1, Math.round(duration * fps));
    };
  }

  /**
   * Replace `@opId.clipIds[.n]` references with real ids produced by an earlier
   * operation of the same batch. Anything unresolvable is an error, never a
   * literal string that would silently reach the edit layer.
   */
  #resolveBatchParams(value, results, ref) {
    if (typeof value === 'string') {
      const match = BATCH_REF_PATTERN.exec(value);
      if (!match) return value;
      const [, opId, field, index] = match;
      const produced = results.get(opId);
      if (!produced) throw new Error(`unresolved reference "${value}" (${ref ?? 'params'})`);
      const list = produced[field] ?? [];
      const position = index === undefined ? 0 : Number(index);
      const id = list[position];
      if (!id) {
        throw new Error(
          `reference "${value}" cannot be resolved: operation "${opId}" produced ${list.length} ${field} entry(ies)`,
        );
      }
      return id;
    }
    if (Array.isArray(value)) return value.map((entry) => this.#resolveBatchParams(entry, results, ref));
    if (value && typeof value === 'object') {
      const out = {};
      for (const [key, entry] of Object.entries(value)) {
        out[key] = this.#resolveBatchParams(entry, results, ref ?? key);
      }
      return out;
    }
    return value;
  }

  /**
   * Lock mutations (human-only, enforced in command-schema). The timeline does
   * not change, so the project step is journaled with equal before/after hashes
   * and the journal treats it as "already after"; only the sidecar (which owns
   * the LockSet), the op log and the ledger are written.
   */
  async #executeLockMutation(command, ctx) {
    const { document, state, lockSet, timeline, observedHash, startedAt, fingerprint, fingerprintVersion } = ctx;
    const projectId = command.projectId;
    const now = this.#now();
    let outcome;
    if (command.operationType === 'lockItems') {
      outcome = createLocks(lockSet, command.params.items, {
        timeline,
        actor: command.source.actor,
        source: command.source.kind,
        reason: command.params.reason ?? command.reason,
        now,
      });
    } else {
      outcome = releaseLocks(lockSet, command.params);
    }
    if (!outcome.ok) {
      const result = rejection(command, ERROR_CODES[outcome.code] ?? ERROR_CODES.LOCK_SET_INVALID, outcome.message, {
        revisionBefore: state.revision,
        revisionAfter: state.revision,
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
      this.#logRejection(command, result, state);
      return result;
    }

    const txnId = `txn-${process.pid}-${now}-${Math.random().toString(36).slice(2, 8)}`;
    const executedAt = new Date().toISOString();
    const checks = [
      {
        name: 'lockSet:durable',
        passed: true,
        detail: {
          lockCount: outcome.locks.entries.length,
          created: outcome.created?.map((entry) => entry.lockId) ?? [],
          skipped: outcome.skipped ?? [],
          released: outcome.released ?? [],
        },
      },
    ];
    const result = buildResult(command, {
      status: 'applied',
      code: ERROR_CODES.OK,
      message: `${command.operationType} applied (${outcome.locks.entries.length} lock(s) active)`,
      revisionBefore: state.revision,
      revisionAfter: state.revision + 1,
      affected: { clipIds: [], linkedClipIds: [] },
      verification: { passed: true, checks },
      inverse: null,
      durationMs: this.#now() - startedAt,
      fingerprint,
      fingerprintVersion,
      txnId,
      executedAt,
    });

    const nextState = {
      ...recordApplied(state, command, result, { fingerprint, txnId }),
      revision: state.revision + 1,
      authoritativeHash: observedHash,
      timelineHash: observedHash,
      hashVersion: EDIT_STATE_HASH_VERSION,
      updatedAt: executedAt,
      locks: outcome.locks,
    };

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
        stateHash: observedHash,
        hashVersion: EDIT_STATE_HASH_VERSION,
        affected: { clipIds: [], linkedClipIds: [] },
        inverse: null,
        verification: { passed: true, checks },
        result,
        locksAfter: outcome.locks,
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

    const txn = {
      schemaVersion: 'coframe.txn-journal/v2',
      txnId,
      projectId,
      commandId: command.commandId,
      createdAt: executedAt,
      state: 'prepared',
      hashVersion: EDIT_STATE_HASH_VERSION,
      projectHashBefore: observedHash,
      projectHashAfter: observedHash,
      revisionBefore: state.revision,
      revisionAfter: nextState.revision,
      steps: [
        {
          kind: 'project',
          document: document.project,
          projectHashBefore: observedHash,
          projectHashAfter: observedHash,
        },
        { kind: 'sidecar', document: nextState },
        { kind: 'oplog', entries: oplogEntries },
        { kind: 'ledger', entry: buildLedgerEntry({ command, fingerprint, result, txnId }) },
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

  /**
   * Atomic multi-operation edit (R00.2.5-T02).
   *
   * Every operation is planned and executed against the *running* timeline, so a
   * later operation may address a clip an earlier one created — either by an
   * explicit `@opId.clipIds.n` reference or by the real id the action layer
   * returned. Nothing is written to disk until every operation has been applied
   * and verified; then one journaled transaction commits project + media links +
   * sidecar + op log + ledger, exactly like a single command. A failure at any
   * point writes nothing at all, so a rejected batch leaves no partial timeline.
   */
  async #executeBatch(command, ctx) {
    const {
      document,
      state,
      lockSet,
      timeline,
      projectFps,
      mediaMetadata,
      observedHash,
      startedAt,
      fingerprint,
      fingerprintVersion,
      oplog,
    } = ctx;
    const projectId = command.projectId;
    const { batchId, operations } = command.params;

    // A batchId is the durable identity of one atomic intent. Reusing it for a
    // retry requires reusing the commandId (which replays earlier); a different
    // commandId claiming the same batchId is refused instead of being executed
    // twice or silently replayed as someone else's result.
    const priorBatch = oplog.entries.find(
      (entry) => entry?.type === 'command-applied' && entry.batch?.batchId === batchId,
    );
    if (priorBatch) {
      const result = rejection(
        command,
        ERROR_CODES.DUPLICATE_COMMAND,
        `batchId "${batchId}" was already committed by command "${priorBatch.commandId}"; reuse the original commandId for an idempotent retry`,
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

    const overriding = command.force === true;
    const running = { project: document.project, timeline, projectFps };
    const results = new Map();
    const appliedOps = [];
    const allMediaIds = new Set();
    const aggregate = { clipIds: [], linkedClipIds: [] };
    const checks = [];

    const failAt = (index, opId, operationType, code, message, extra = {}) => {
      const result = rejection(command, code, `batch "${batchId}" operation ${index + 1}/${operations.length} (${opId} ${operationType}): ${message}`, {
        revisionBefore: state.revision,
        revisionAfter: state.revision,
        verification: {
          passed: false,
          checks: [
            ...checks,
            { name: `batch:op:${opId}`, passed: false, detail: { index, operationType, code, message } },
          ],
        },
        ...extra,
        durationMs: this.#now() - startedAt,
        fingerprint,
        fingerprintVersion,
      });
      this.#logRejection(command, result, state);
      return result;
    };

    for (const op of operations) {
      let resolved;
      try {
        resolved = this.#resolveBatchParams(op.params, results);
      } catch (error) {
        return failAt(op.index, op.opId, op.operationType, ERROR_CODES.BATCH_INVALID, error.message);
      }
      const normalized = validateOperationParams(op.operationType, resolved);
      if (!normalized.ok) {
        return failAt(op.index, op.opId, op.operationType, normalized.code, normalized.message);
      }
      const params = normalized.value;

      if (!overriding) {
        const conflicts = preflightConflicts({
          locks: lockSet,
          timeline: running.timeline,
          operationType: op.operationType,
          params,
        });
        if (conflicts.length > 0) {
          return failAt(op.index, op.opId, op.operationType, ERROR_CODES.LOCKED_RANGE_CONFLICT, describeConflicts(conflicts), {
            lockConflicts: conflicts,
          });
        }
      }

      if (op.operationType === 'addClip') {
        const mediaId = params.mediaId;
        if (!mediaExists(this.#workspaceRoot, mediaId) || !mediaMetadata(mediaId)) {
          return failAt(
            op.index,
            op.opId,
            op.operationType,
            ERROR_CODES.MEDIA_NOT_FOUND,
            `media "${mediaId}" is not present in the workspace`,
          );
        }
      }

      const sourceDurationFrames = this.#sourceDurationFramesFn(running.timeline, projectFps, mediaMetadata);
      const planned = planCommand(
        // Nested planning needs a stable per-operation identity: addText derives
        // its text clip id from the command id, so two subtitles in one batch
        // must not collide.
        { commandId: `${command.commandId}.${op.opId}`, operationType: op.operationType, params },
        { timeline: running.timeline, projectFps, mediaMetadata, sourceDurationFrames },
      );
      if (!planned.ok) {
        return failAt(op.index, op.opId, op.operationType, planned.code, planned.message);
      }

      const stepResults = [];
      const mediaPayload = planned.mediaIds
        .map((mediaId) => ({ mediaId, metadata: mediaMetadata(mediaId) }))
        .filter((entry) => entry.metadata);

      for (const [stepIndex, step] of planned.steps.entries()) {
        let built;
        try {
          built = step({ project: running.project, timeline: running.timeline, projectFps, stepResults });
        } catch (error) {
          if (error instanceof FaultInjectionError) throw error;
          return failAt(
            op.index,
            op.opId,
            op.operationType,
            ERROR_CODES.APPLY_FAILED,
            `step ${stepIndex + 1} planning failed: ${error.message}`,
          );
        }
        if (!built || built.ops.length === 0) {
          stepResults.push({ results: [], note: built?.note ?? '' });
          continue;
        }
        let applied;
        try {
          applied = await this.#bridge.apply({ project: running.project, ops: built.ops, media: mediaPayload });
        } catch (error) {
          if (error instanceof FaultInjectionError) throw error;
          return failAt(
            op.index,
            op.opId,
            op.operationType,
            ERROR_CODES.APPLY_FAILED,
            `workbench action layer rejected step ${stepIndex + 1}: ${error.message}`,
          );
        }
        const failed = (applied.results ?? []).filter((entry) => !entry.ok);
        if (failed.length > 0) {
          return failAt(
            op.index,
            op.opId,
            op.operationType,
            ERROR_CODES.APPLY_FAILED,
            `workbench action layer reported failure: ${failed.map((entry) => `${entry.op}: ${entry.error ?? 'unknown'}`).join('; ')}`,
          );
        }
        running.project = applied.project;
        running.timeline = toTimelineV1(applied.project);
        stepResults.push({ results: applied.results ?? [], note: built.note });
      }

      const opChecks = planned.verify({
        finalProject: running.project,
        finalTimeline: running.timeline,
        stepResults,
      });
      const failedChecks = opChecks.filter((entry) => !entry.passed);
      if (failedChecks.length > 0) {
        return failAt(
          op.index,
          op.opId,
          op.operationType,
          ERROR_CODES.VERIFICATION_FAILED,
          `post-state verification failed: ${failedChecks.map((entry) => entry.name).join(', ')}`,
        );
      }

      const affected = planned.affected();
      results.set(op.opId, affected);
      for (const clipId of affected.clipIds) aggregate.clipIds.push(clipId);
      for (const clipId of affected.linkedClipIds) aggregate.linkedClipIds.push(clipId);
      for (const mediaId of planned.mediaIds) allMediaIds.add(mediaId);
      checks.push(
        ...opChecks.map((entry) => ({
          ...entry,
          name: `op${op.index + 1}:${op.opId}:${entry.name}`,
        })),
      );
      appliedOps.push({
        index: op.index,
        opId: op.opId,
        operationType: op.operationType,
        params,
        affected,
        checks: opChecks.map((entry) => entry.name),
      });
    }

    // One post-edit LockSet pass over the whole batch: indirect damage from any
    // operation is attributed to the batch, not to whichever op happened to touch it.
    if (overriding) {
      checks.push({
        name: 'locks:overridden-by-human',
        passed: true,
        detail: { overrideReason: command.overrideReason, actor: command.source.actor, tool: command.source.tool },
      });
    } else {
      const conflicts = postEditConflicts({ locks: lockSet, beforeTimeline: timeline, afterTimeline: running.timeline });
      if (conflicts.length > 0) {
        const result = rejection(command, ERROR_CODES.LOCKED_RANGE_CONFLICT, `batch "${batchId}" rejected: ${describeConflicts(conflicts)}`, {
          revisionBefore: state.revision,
          revisionAfter: state.revision,
          verification: {
            passed: false,
            checks: [
              ...checks,
              ...conflicts.map((entry) => ({ name: `lock:${entry.reason}`, passed: false, detail: entry.detail })),
            ],
          },
          lockConflicts: conflicts,
          durationMs: this.#now() - startedAt,
          fingerprint,
          fingerprintVersion,
        });
        this.#logRejection(command, result, state);
        return result;
      }
    }

    // Out-of-band check: refuse to commit over an edit that landed while the
    // batch was running (browser manual save, another process).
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
    if (authoritativeEditStateHash(currentDocument) !== observedHash) {
      const result = rejection(
        command,
        ERROR_CODES.CONCURRENT_MODIFICATION,
        'the project document changed while the batch was running (manual save or another writer); refusing to overwrite that edit',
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

    const txnId = `txn-${process.pid}-${this.#now()}-${Math.random().toString(36).slice(2, 8)}`;
    const executedAt = new Date().toISOString();
    const committedProject = { ...running.project, updatedAt: this.#now() };
    const nextHash = authoritativeEditStateHash(committedProject);
    const result = buildResult(command, {
      status: 'applied',
      code: ERROR_CODES.OK,
      message: `batchEdit "${batchId}" applied atomically (${operations.length} operations)`,
      revisionBefore: state.revision,
      revisionAfter: state.revision + 1,
      affected: aggregate,
      verification: { passed: true, checks },
      // A batch is undone by replaying the per-operation inverse list recorded in
      // the op log; it is deliberately not collapsed into one pseudo operation.
      inverse: null,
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

    const mediaLinks = computeMediaLinks(this.#workspaceRoot, projectId, [...allMediaIds]);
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
        affected: aggregate,
        inverse: null,
        verification: { passed: true, checks },
        result,
        // Batch identity + per-operation audit trail (duplicate detection, review).
        batch: { batchId, operations: appliedOps },
        lockOverride: overriding
          ? { actor: command.source.actor, reason: command.overrideReason, at: executedAt }
          : null,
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
        { kind: 'ledger', entry: buildLedgerEntry({ command, fingerprint, result, txnId }) },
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
