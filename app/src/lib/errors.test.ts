import openapi from '../../../api/openapi.json';

import {
  ApiError,
  describeError,
  errorCopy,
  isApiErrorCode,
  isErrorCode,
  type ApiErrorCode,
} from './errors';

/**
 * The ApiErrorCode enum that src/types/api.ts is generated from. api.ts holds it as a type
 * only (nothing to iterate at run time), and the gate's freshness check keeps api.ts equal to
 * this document, so a code the backend adds fails here until it has copy. errors.ts also maps
 * the generated union with a `Record`, so the type check fails on it too.
 */
function generatedErrorCodes(): string[] {
  return openapi.components.schemas.ApiErrorCode.enum;
}

const ACTIONS = ['retry', 'choose_another', 'sign_in', 'update', 'wait', 'none'];
const NOW = Date.parse('2026-12-18T15:30:00Z'); // 9:00 PM in India

describe('errorCopy', () => {
  it('maps every ApiErrorCode in api.ts to copy', () => {
    const codes = generatedErrorCodes();
    expect(codes.length).toBeGreaterThan(10);
    for (const code of codes) {
      expect(isApiErrorCode(code)).toBe(true);
      const copy = errorCopy(new ApiError(code as ApiErrorCode, 400));
      expect(copy.title.trim()).not.toBe('');
      expect(copy.body.trim()).not.toBe('');
      expect(ACTIONS).toContain(copy.action);
    }
  });

  it('has copy for the codes the app adds, which are not the API’s', () => {
    for (const code of ['network', 'unexpected', 'file_unavailable', 'storage_full'] as const) {
      expect(isErrorCode(code)).toBe(true);
      expect(isApiErrorCode(code)).toBe(false);
    }
    expect(isErrorCode('toString')).toBe(false);
  });

  it('says when to try again on rate_limited, in India time, for any endpoint', () => {
    const error = new ApiError('rate_limited', 429, { retryAfterSeconds: 720 });
    expect(errorCopy(error, NOW)).toEqual({
      title: 'Too many requests for now',
      body: 'Try again at 18 Dec · 9:12 PM.',
      action: 'wait',
    });
  });

  it('falls back to "later" when rate_limited has no Retry-After', () => {
    expect(errorCopy(new ApiError('rate_limited', 429), NOW).body).toBe('Try again later.');
  });

  it('shows the request ID and a retry on unexpected and internal errors', () => {
    for (const code of ['unexpected', 'internal_error'] as const) {
      const copy = errorCopy(new ApiError(code, 500, { requestId: 'req-123' }));
      expect(copy.action).toBe('retry');
      expect(copy.body).toContain('req-123');
    }
    expect(errorCopy(new ApiError('unexpected', 502)).body).not.toContain('ID');
  });

  it('says the app cannot reach Spendish on network errors', () => {
    expect(errorCopy(new ApiError('network', 0))).toEqual({
      title: 'Can’t reach Spendish',
      body: 'Check your connection and try again.',
      action: 'retry',
    });
  });

  it('asks to sign in, update or retry where those fix the problem', () => {
    expect(errorCopy(new ApiError('unauthorized', 401)).action).toBe('sign_in');
    expect(errorCopy(new ApiError('reauth_required', 403)).action).toBe('sign_in');
    expect(errorCopy(new ApiError('app_update_required', 426)).action).toBe('update');
    expect(errorCopy(new ApiError('network', 0)).action).toBe('retry');
    expect(errorCopy(new ApiError('not_a_pdf', 415)).action).toBe('choose_another');
  });
});

describe('ApiError', () => {
  it('is an Error that carries its code, status and details', () => {
    const error = new ApiError('rate_limited', 429, { requestId: 'r', retryAfterSeconds: 5 });
    expect(error).toBeInstanceOf(Error);
    expect(error.name).toBe('ApiError');
    expect(error.message).toBe('rate_limited (429)');
    expect(error).toMatchObject({ code: 'rate_limited', status: 429, requestId: 'r' });
    expect(error.retryAfterSeconds).toBe(5);
  });

  it('rejects strings that are not API error codes', () => {
    expect(isApiErrorCode('network')).toBe(false);
    expect(isApiErrorCode('toString')).toBe(false);
  });
});

describe('describeError', () => {
  it('says what happened and what to do in one text', () => {
    expect(describeError(new ApiError('network', 0))).toBe(
      'Can’t reach Spendish. Check your connection and try again.',
    );
  });

  it('shows nothing of an error that is not ours', () => {
    expect(describeError(new Error('secret detail'))).toBe(
      'Something went wrong. Try again in a moment.',
    );
  });
});
