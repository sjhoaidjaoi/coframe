/**
 * Typed errors for the MVP-02.1 understanding pipeline.
 *
 * Every error surfaced by this module carries a stable machine code and an
 * optional `detail` object. Detail must never contain credentials or raw model
 * responses; the provider redacts those before constructing an error.
 */
export class UnderstandingError extends Error {
  constructor(code, message, detail = {}) {
    super(message);
    this.name = 'UnderstandingError';
    this.code = code;
    this.detail = detail;
  }
}

export function understandingError(code, message, detail) {
  return new UnderstandingError(code, message, detail);
}

export function isAbortError(error) {
  return error?.name === 'AbortError' || error?.code === 'ABORT_ERR';
}

export const ERROR_CODES = Object.freeze({
  INVALID_ARGUMENT: 'INVALID_ARGUMENT',
  SCHEMA_INVALID: 'SCHEMA_INVALID',
  TIMESTAMP_OUT_OF_RANGE: 'TIMESTAMP_OUT_OF_RANGE',
  SHOT_NOT_FOUND: 'SHOT_NOT_FOUND',
  KEYFRAME_NOT_FOUND: 'KEYFRAME_NOT_FOUND',
  KEYFRAME_INTEGRITY: 'KEYFRAME_INTEGRITY',
  KEYFRAME_TOO_LARGE: 'KEYFRAME_TOO_LARGE',
  MEDIA_NOT_FOUND: 'MEDIA_NOT_FOUND',
  MEDIA_EMPTY: 'MEDIA_EMPTY',
  MEDIA_TOO_LARGE: 'MEDIA_TOO_LARGE',
  MEDIA_PROBE_FAILED: 'MEDIA_PROBE_FAILED',
  MEDIA_CORRUPT: 'MEDIA_CORRUPT',
  FFMPEG_NOT_FOUND: 'FFMPEG_NOT_FOUND',
  FFMPEG_FAILED: 'FFMPEG_FAILED',
  ANALYSIS_CANCELLED: 'ANALYSIS_CANCELLED',
  EXTERNAL_MODEL_DISABLED: 'EXTERNAL_MODEL_DISABLED',
  EXTERNAL_MODEL_NOT_CONFIGURED: 'EXTERNAL_MODEL_NOT_CONFIGURED',
  EXTERNAL_CONSENT_REQUIRED: 'EXTERNAL_CONSENT_REQUIRED',
  PROVIDER_AUTH_FAILED: 'PROVIDER_AUTH_FAILED',
  PROVIDER_RATE_LIMITED: 'PROVIDER_RATE_LIMITED',
  PROVIDER_TIMEOUT: 'PROVIDER_TIMEOUT',
  PROVIDER_CANCELLED: 'PROVIDER_CANCELLED',
  PROVIDER_HTTP_ERROR: 'PROVIDER_HTTP_ERROR',
  PROVIDER_INVALID_RESPONSE: 'PROVIDER_INVALID_RESPONSE',
  PROVIDER_UNAVAILABLE: 'PROVIDER_UNAVAILABLE',
  PROVIDER_RETRY_EXHAUSTED: 'PROVIDER_RETRY_EXHAUSTED',
  STORE_WRITE_FAILED: 'STORE_WRITE_FAILED',
  STORE_READ_FAILED: 'STORE_READ_FAILED',
  STORE_IDENTITY_MISMATCH: 'STORE_IDENTITY_MISMATCH',
});
