/**
 * Durable filesystem primitives shared by the CoFrame control layer.
 *
 * The control layer handles append-only ledgers, write-ahead journals and
 * project locks. Those mechanisms only remain useful if every writer agrees on
 * path containment, symlink rejection, atomic replacement, fsync ordering and
 * strict JSONL parsing.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { canonicalJson } from './timeline-v1.mjs';

export class DurableFsError extends Error {
  constructor(code, message, detail = {}) {
    super(message);
    this.name = 'DurableFsError';
    this.code = code;
    this.detail = detail;
  }
}

export function sha256Buffer(value) {
  return createHash('sha256').update(value).digest('hex');
}

export function sha256Text(value) {
  return sha256Buffer(Buffer.from(value, 'utf8'));
}

export function canonicalRecordHash(value) {
  // Hash exactly the JSON representation that will be appended. In-memory
  // objects can contain `undefined` values which JSON serialization drops.
  const normalized = JSON.parse(JSON.stringify(value));
  return `sha256:${sha256Text(canonicalJson(normalized))}`;
}

export function uniqueSuffix() {
  return `${process.pid}-${Date.now()}-${randomBytes(6).toString('hex')}`;
}

function resolvedRoot(root) {
  if (typeof root !== 'string' || root.length === 0) {
    throw new DurableFsError('PATH_INVALID', 'filesystem root must be a non-empty string');
  }
  return path.resolve(root);
}

export function isContained(root, target) {
  const base = resolvedRoot(root);
  const candidate = path.resolve(target);
  const relative = path.relative(base, candidate);
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
}

export function assertContained(root, target, label = 'path') {
  if (!isContained(root, target)) {
    throw new DurableFsError('PATH_ESCAPE', `${label} escapes its trusted root`, {
      root: resolvedRoot(root),
      target: path.resolve(target),
    });
  }
  return path.resolve(target);
}

export function lstatOrNull(file) {
  try {
    return fs.lstatSync(file);
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

function normalizedForCompare(value) {
  const resolved = path.resolve(value);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

export function pathsReferToSameLocation(a, b) {
  return normalizedForCompare(a) === normalizedForCompare(b);
}

/**
 * Resolve the real path of an existing entry.
 *
 * Returns null only when the entry genuinely does not exist. When the host
 * cannot answer (a filesystem filter driver, a sandboxed runner, an unsupported
 * reparse point), this throws instead of pretending the path is plain: an
 * unverifiable path is never written through. `fs.realpathSync.native` is used
 * because it asks the operating system instead of reimplementing link walking.
 */
export function realPathOrNull(file, label = 'path') {
  try {
    return fs.realpathSync.native(file);
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return null;
    throw new DurableFsError('PATH_UNVERIFIABLE', `${label} real path cannot be verified (${error.code})`, {
      file,
      code: error.code,
    });
  }
}

/**
 * Verify that `target` and every existing component below `root` resolves to
 * itself, and that the trusted root itself is not redirected.
 *
 * This is the check that `lstat().isSymbolicLink()` cannot provide: a Windows
 * junction can be reported as a plain directory by some filesystem
 * virtualisation layers, yet its real path still points somewhere else. Any
 * component whose real path differs from its lexical path is refused, so no
 * write can be redirected outside the workspace.
 */
export function assertRealPathContained(root, target, label = 'path') {
  const base = resolvedRoot(root);
  const baseReal = realPathOrNull(base, `${label} root`);
  if (baseReal === null) {
    throw new DurableFsError('FILE_NOT_FOUND', `${label} root does not exist`, { root: base });
  }
  if (!pathsReferToSameLocation(baseReal, base)) {
    throw new DurableFsError('PATH_ESCAPE', `${label} root resolves to a different real path`, {
      root: base,
      realPath: baseReal,
    });
  }
  const resolved = assertContained(base, target, label);
  const relative = path.relative(base, resolved);
  if (relative === '') return { path: resolved, realPath: baseReal };
  let current = base;
  for (const segment of relative.split(path.sep)) {
    if (segment === '' || segment === '.') continue;
    current = path.join(current, segment);
    const real = realPathOrNull(current, label);
    if (real === null) {
      throw new DurableFsError('FILE_NOT_FOUND', `${label} component does not exist`, { file: current });
    }
    if (!pathsReferToSameLocation(real, current)) {
      throw new DurableFsError('PATH_ESCAPE', `${label} passes through a link or reparse point`, {
        root: base,
        component: current,
        realPath: real,
      });
    }
  }
  return { path: resolved, realPath: current };
}

function assertComponentIsReal(current, label) {
  const real = realPathOrNull(current, label);
  if (real === null) {
    throw new DurableFsError('PATH_UNVERIFIABLE', `${label} exists but its real path is unavailable`, {
      file: current,
    });
  }
  if (!pathsReferToSameLocation(real, current)) {
    throw new DurableFsError('PATH_ESCAPE', `${label} resolves to a different real path`, {
      component: current,
      realPath: real,
    });
  }
  return real;
}

export function assertRegularFile(file, { allowMissing = false, label = 'file' } = {}) {
  const stat = lstatOrNull(file);
  if (!stat) {
    if (allowMissing) return null;
    throw new DurableFsError('FILE_NOT_FOUND', `${label} does not exist`, { file });
  }
  if (stat.isSymbolicLink()) {
    throw new DurableFsError('SYMLINK_REJECTED', `${label} must not be a symbolic link`, { file });
  }
  if (!stat.isFile()) {
    throw new DurableFsError('NOT_REGULAR_FILE', `${label} must be a regular file`, { file });
  }
  return stat;
}

/**
 * Create a trusted directory tree without following an existing symlink or
 * non-directory component.
 */
export function ensureSafeDirectory(root, directory) {
  const base = resolvedRoot(root);
  const target = assertContained(base, directory, 'directory');
  const baseStat = lstatOrNull(base);
  if (baseStat?.isSymbolicLink()) {
    throw new DurableFsError('SYMLINK_REJECTED', 'workspace root must not be a symbolic link', { root: base });
  }
  if (baseStat && !baseStat.isDirectory()) {
    throw new DurableFsError('NOT_DIRECTORY', 'workspace root must be a directory', { root: base });
  }
  if (!baseStat) fs.mkdirSync(base, { recursive: false, mode: 0o700 });

  assertComponentIsReal(base, 'workspace root');

  const relative = path.relative(base, target);
  if (relative === '') return target;
  let current = base;
  for (const segment of relative.split(path.sep)) {
    if (segment === '' || segment === '.') continue;
    current = path.join(current, segment);
    const stat = lstatOrNull(current);
    if (stat?.isSymbolicLink()) {
      throw new DurableFsError('SYMLINK_REJECTED', 'directory component must not be a symbolic link', {
        file: current,
      });
    }
    if (stat && !stat.isDirectory()) {
      throw new DurableFsError('NOT_DIRECTORY', 'directory component is not a directory', { file: current });
    }
    if (!stat) fs.mkdirSync(current, { mode: 0o700 });
    // Re-check after creation: a fresh directory must also resolve to itself.
    // A junction/reparse point that reports itself as a plain directory is
    // caught here even though lstat() above saw a directory.
    assertComponentIsReal(current, 'directory component');
  }
  return target;
}

/** Validate an existing directory path without creating or repairing it. */
export function assertSafeDirectoryPath(root, directory, { allowMissing = true } = {}) {
  const base = resolvedRoot(root);
  const target = assertContained(base, directory, 'directory');
  const baseStat = lstatOrNull(base);
  if (!baseStat) {
    if (allowMissing) return null;
    throw new DurableFsError('FILE_NOT_FOUND', 'directory root does not exist', { directory: base });
  }
  if (baseStat.isSymbolicLink()) {
    throw new DurableFsError('SYMLINK_REJECTED', 'workspace root must not be a symbolic link', { root: base });
  }
  if (!baseStat.isDirectory()) {
    throw new DurableFsError('NOT_DIRECTORY', 'workspace root must be a directory', { root: base });
  }
  assertComponentIsReal(base, 'workspace root');
  const relative = path.relative(base, target);
  if (relative === '') return base;
  let current = base;
  for (const segment of relative.split(path.sep)) {
    if (segment === '' || segment === '.') continue;
    current = path.join(current, segment);
    const stat = lstatOrNull(current);
    if (!stat) {
      if (allowMissing) return null;
      throw new DurableFsError('FILE_NOT_FOUND', 'directory does not exist', { directory: current });
    }
    if (stat.isSymbolicLink()) {
      throw new DurableFsError('SYMLINK_REJECTED', 'directory component must not be a symbolic link', { directory: current });
    }
    if (!stat.isDirectory()) {
      throw new DurableFsError('NOT_DIRECTORY', 'path component is not a directory', { directory: current });
    }
    assertComponentIsReal(current, 'directory component');
  }
  return target;
}

export function fsyncDirectory(directory) {
  let handle;
  try {
    handle = fs.openSync(directory, fs.constants.O_RDONLY);
    fs.fsyncSync(handle);
    return true;
  } catch (error) {
    // Directory fsync is not available on every Windows filesystem. File fsync
    // and atomic rename still provide the strongest portable guarantee.
    if (['EINVAL', 'EPERM', 'EISDIR', 'ENOTSUP', 'EBADF'].includes(error.code)) return false;
    throw error;
  } finally {
    if (handle !== undefined) fs.closeSync(handle);
  }
}

export function readRegularFile(file, { maxBytes = 64 * 1024 * 1024, allowMissing = true, label = 'file' } = {}) {
  const stat = assertRegularFile(file, { allowMissing, label });
  if (!stat) return null;
  if (stat.size > maxBytes) {
    throw new DurableFsError('FILE_TOO_LARGE', `${label} exceeds the ${maxBytes}-byte safety limit`, {
      file,
      bytes: stat.size,
      maxBytes,
    });
  }
  const handle = fs.openSync(file, 'r');
  try {
    const opened = fs.fstatSync(handle);
    if (!opened.isFile() || opened.dev !== stat.dev || opened.ino !== stat.ino) {
      throw new DurableFsError('FILE_CHANGED', `${label} changed while it was being opened`, { file });
    }
    return fs.readFileSync(handle);
  } finally {
    fs.closeSync(handle);
  }
}

/**
 * Read at most the final `maxBytes` of a regular file.
 *
 * Append-only files can legitimately grow past the whole-file safety limit of
 * `readRegularFile`. A decision that only depends on the file's last byte (for
 * example "does it end with a newline?") must never require loading the rest, or
 * an unbounded ledger becomes permanently unappendable.
 */
export function readFileTail(file, { maxBytes = 4096, allowMissing = true, label = 'file' } = {}) {
  if (!Number.isInteger(maxBytes) || maxBytes <= 0) {
    throw new DurableFsError('PATH_INVALID', 'tail read requires a positive byte count', { maxBytes });
  }
  const stat = assertRegularFile(file, { allowMissing, label });
  if (!stat) return { exists: false, bytes: 0, tail: Buffer.alloc(0) };
  const length = Math.min(maxBytes, stat.size);
  const tail = Buffer.alloc(length);
  const handle = fs.openSync(file, 'r');
  try {
    const opened = fs.fstatSync(handle);
    if (!opened.isFile() || opened.dev !== stat.dev || opened.ino !== stat.ino) {
      throw new DurableFsError('FILE_CHANGED', `${label} changed while it was being opened`, { file });
    }
    if (length > 0) fs.readSync(handle, tail, 0, length, stat.size - length);
  } finally {
    fs.closeSync(handle);
  }
  return { exists: true, bytes: stat.size, tail };
}

/**
 * True when appending text to `file` needs no separator first. A missing or empty
 * file counts as "already terminated": the appended record starts a new file.
 */
export function appendNeedsNewlineSeparator(file) {
  const { exists, bytes, tail } = readFileTail(file, { maxBytes: 1, allowMissing: true, label: 'append tail' });
  if (!exists || bytes === 0) return false;
  return tail[0] !== 0x0a;
}

/** Durable same-directory temp+rename. The destination symlink is replaced, never followed. */export function writeFileAtomic(root, file, contents, { mode = 0o600 } = {}) {
  const target = assertContained(root, file, 'atomic file');
  const parent = path.dirname(target);
  ensureSafeDirectory(root, parent);
  const temp = path.join(parent, `.${path.basename(target)}.tmp-${uniqueSuffix()}`);
  let handle;
  try {
    handle = fs.openSync(temp, 'wx', mode);
    fs.writeFileSync(handle, contents);
    fs.fsyncSync(handle);
    fs.closeSync(handle);
    handle = undefined;
    // The directory may have been swapped for a junction between creating the
    // temp file and publishing it. Re-prove the parent and the temp file right
    // before the rename, and refuse rather than rename through a redirection.
    assertRealPathContained(root, parent, 'atomic file directory');
    const tempReal = realPathOrNull(temp, 'atomic temp file');
    if (tempReal === null || !pathsReferToSameLocation(tempReal, temp)) {
      throw new DurableFsError('PATH_ESCAPE', 'atomic temp file no longer resolves inside the trusted root', {
        temp,
        realPath: tempReal,
      });
    }
    const destination = lstatOrNull(target);
    if (destination?.isSymbolicLink()) {
      throw new DurableFsError('SYMLINK_REJECTED', 'atomic destination must not be a symbolic link', {
        file: target,
      });
    }
    fs.renameSync(temp, target);
    fsyncDirectory(parent);
    return target;
  } finally {
    if (handle !== undefined) fs.closeSync(handle);
    try {
      fs.unlinkSync(temp);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
}

/** Append bytes and fsync them before returning. */
export function appendFileDurable(root, file, contents) {  const target = assertContained(root, file, 'append file');
  ensureSafeDirectory(root, path.dirname(target));
  assertRealPathContained(root, path.dirname(target), 'append file directory');
  const stat = assertRegularFile(target, { allowMissing: true, label: 'append file' });
  const handle = fs.openSync(target, stat ? 'a' : 'wx', 0o600);
  try {
    fs.writeFileSync(handle, contents);
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  fsyncDirectory(path.dirname(target));
  return target;
}

/**
 * Copy bytes to a unique quarantine file using exclusive create and fsync.
 */
export function quarantineBytes(root, directory, prefix, bytes) {
  const safeDir = ensureSafeDirectory(root, directory);
  const target = path.join(safeDir, `${prefix}.${uniqueSuffix()}.quarantine`);
  const handle = fs.openSync(target, 'wx', 0o600);
  try {
    fs.writeFileSync(handle, bytes);
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  fsyncDirectory(safeDir);
  return { path: target, bytes: bytes.length, sha256: sha256Buffer(bytes) };
}

export function quarantineFile(root, file, directory, prefix) {
  const bytes = readRegularFile(file, { allowMissing: false, label: 'quarantine source' });
  return quarantineBytes(root, directory, prefix, bytes);
}

/**
 * Strict JSONL parser. It never drops a malformed line.
 *
 * `tail.invalid` is true only for an unterminated final non-empty segment that
 * cannot be parsed as JSON. A malformed line terminated by a newline is hard
 * corruption, not a torn tail.
 */
export function parseJsonLines(file, { maxBytes = 256 * 1024 * 1024, maxLineBytes = 16 * 1024 * 1024 } = {}) {
  const bytes = readRegularFile(file, { maxBytes, allowMissing: true, label: 'JSONL file' });
  if (bytes === null) {
    return {
      exists: false,
      bytes: 0,
      entries: [],
      issues: [],
      tail: null,
      endedWithNewline: false,
      lastValidOffset: 0,
    };
  }
  const text = bytes.toString('utf8');
  const entries = [];
  const issues = [];
  const segments = text.split('\n');
  let offset = 0;
  let lastValidOffset = 0;
  let tail = null;

  for (let index = 0; index < segments.length; index += 1) {
    const raw = segments[index];
    const terminated = index < segments.length - 1;
    const lineNumber = index + 1;
    const lineBytes = Buffer.byteLength(raw, 'utf8');
    const lineEnd = offset + lineBytes + (terminated ? 1 : 0);
    if (lineBytes > maxLineBytes) {
      issues.push({
        kind: 'line-too-large',
        line: lineNumber,
        offset,
        bytes: lineBytes,
        terminated,
      });
    } else if (raw.trim().length > 0) {
      try {
        const value = JSON.parse(raw);
        if (!value || typeof value !== 'object' || Array.isArray(value)) {
          issues.push({
            kind: 'non-object-json',
            line: lineNumber,
            offset,
            bytes: lineBytes,
            terminated,
            raw,
          });
        } else {
          entries.push({ value, line: lineNumber, offset, raw });
          lastValidOffset = lineEnd;
        }
      } catch {
        if (!terminated) {
          const tailBytes = bytes.subarray(offset);
          tail = {
            line: lineNumber,
            offset,
            bytes: tailBytes.length,
            raw,
            sha256: sha256Buffer(tailBytes),
            invalid: true,
          };
        } else {
          issues.push({
            kind: 'malformed-terminated-line',
            line: lineNumber,
            offset,
            bytes: lineBytes,
            terminated,
            raw,
          });
        }
      }
    }
    offset = lineEnd;
  }

  return {
    exists: true,
    bytes: bytes.length,
    entries,
    issues,
    tail,
    endedWithNewline: bytes.length === 0 || bytes.at(-1) === 0x0a,
    lastValidOffset,
    raw: bytes,
  };
}

/**
 * Prove — without writing anything — that a torn tail is the prefix of exactly
 * one expected record and that the record is part of the expected set.
 *
 * Callers use this in their read-only preflight phase so that an unprovable tail
 * is rejected before any file in the transaction is modified.
 */
export function assertTornTailProvable(parsed, expectedEntries, keyOf) {
  if (!parsed.tail?.invalid) return null;
  const expected = expectedEntries.map((entry) => `${JSON.stringify(entry)}\n`);
  const rawTail = parsed.raw.subarray(parsed.tail.offset);
  const matches = expected.filter((line) => line.startsWith(rawTail.toString('utf8')));
  if (matches.length !== 1) {
    throw new DurableFsError(
      'JSONL_TORN_TAIL_UNVERIFIABLE',
      'torn JSONL tail cannot be matched to exactly one expected journal record',
      { tail: { ...parsed.tail, raw: undefined }, matches: matches.length },
    );
  }
  const expectedValue = JSON.parse(matches[0]);
  if (!expectedEntries.some((entry) => keyOf(entry) === keyOf(expectedValue))) {
    throw new DurableFsError('JSONL_TORN_TAIL_UNVERIFIABLE', 'matched record has no expected key');
  }
  return { record: expectedValue, bytes: rawTail.length, sha256: parsed.tail.sha256 };
}

/**
 * Quarantine and remove a torn tail only after a caller has proven that the
 * suffix belongs to an expected record. Callers must hold the project lock.
 */
export function quarantineAndTruncateTornTail(root, file, parsed, expectedEntries, keyOf) {
  const provable = assertTornTailProvable(parsed, expectedEntries, keyOf);
  if (!provable) return null;
  const rawTail = parsed.raw.subarray(parsed.tail.offset);
  const quarantined = quarantineBytes(root, path.dirname(file), `${path.basename(file)}.torn`, rawTail);
  const handle = fs.openSync(file, 'r+');
  try {
    fs.ftruncateSync(handle, parsed.tail.offset);
    fs.fsyncSync(handle);
  } finally {
    fs.closeSync(handle);
  }
  fsyncDirectory(path.dirname(file));
  return { quarantined, provable };
}

/**
 * Recovery entry point for a JSONL file whose ONLY defect is an unprovable-or-
 * provable torn tail. Corruption before the tail is refused outright: no
 * automatic repair is ever attempted for middle damage. When the tail cannot be
 * matched to exactly one expected record the file is left byte-for-byte intact
 * and `JSONL_TORN_TAIL_UNVERIFIABLE` is raised, so callers fail closed.
 */
export function repairProvableTornTail(root, file, expectedEntries, keyOf) {
  const parsed = parseJsonLines(file);
  if (parsed.issues.length > 0) {
    throw new DurableFsError('JSONL_HARD_CORRUPTION', 'JSONL file has corruption before its tail; refusing automatic repair', {
      file,
      issues: parsed.issues.slice(0, 5),
    });
  }
  if (!parsed.tail?.invalid) return { repaired: false, quarantined: null, provable: null };
  const result = quarantineAndTruncateTornTail(root, file, parsed, expectedEntries, keyOf);
  return { repaired: true, quarantined: result.quarantined, provable: result.provable };
}
