import type { components } from '@/types/api';

import { formatDate } from './format';

/** Every code the API returns (generated from api/openapi.json). */
export type ApiErrorCode = components['schemas']['ApiErrorCode'];

/**
 * The codes the client adds: `network` (no response), `unexpected` (bad response), and what can go
 * wrong with a file before it is sent.
 */
const CLIENT_CODES = ['network', 'unexpected', 'file_unavailable', 'storage_full'] as const;
type ClientErrorCode = (typeof CLIENT_CODES)[number];

export type ErrorCode = ApiErrorCode | ClientErrorCode;

/** What the screen offers next. */
export type ErrorAction = 'retry' | 'choose_another' | 'sign_in' | 'update' | 'wait' | 'none';

export type ErrorCopy = { title: string; body: string; action: ErrorAction };

/** The one error type `apiFetch` throws. */
export class ApiError extends Error {
  override readonly name = 'ApiError';
  readonly code: ErrorCode;
  /** The HTTP status; 0 when no response arrived. */
  readonly status: number;
  /** The API's request ID, for support; never holds user data. */
  readonly requestId?: string;
  /** From `Retry-After` on a 429. */
  readonly retryAfterSeconds?: number;

  constructor(
    code: ErrorCode,
    status: number,
    details: { requestId?: string; retryAfterSeconds?: number } = {},
  ) {
    // The message names the code only: it may reach logs, so it carries no response text.
    super(`${code} (${status})`);
    this.code = code;
    this.status = status;
    if (details.requestId !== undefined) this.requestId = details.requestId;
    if (details.retryAfterSeconds !== undefined) {
      this.retryAfterSeconds = details.retryAfterSeconds;
    }
  }
}

type CopyFor = ErrorCopy | ((error: ApiError, now: number) => ErrorCopy);

const somethingWentWrong = (error: ApiError): ErrorCopy => ({
  title: 'Something went wrong',
  body:
    error.requestId === undefined
      ? 'Try again in a moment.'
      : `Try again in a moment. If it keeps happening, share request ID ${error.requestId}.`,
  action: 'retry',
});

/**
 * The English copy for every code. A `Record` over the generated union, so a code the backend
 * adds fails the type check here until it has copy.
 */
const COPY: Record<ErrorCode, CopyFor> = {
  // The parser's codes: the file is the problem, so the way out is another file.
  not_supported_invoice: {
    title: 'This isn’t a supported invoice',
    body: 'Upload the PDF of a Zomato invoice or order summary, or of a Swiggy or Toing bill or “order delivered” email.',
    action: 'choose_another',
  },
  unsupported_invoice_type: {
    title: 'We can’t read this kind of invoice yet',
    body: 'Upload the invoice or the order summary that lists your food.',
    action: 'choose_another',
  },
  image_pdf_unsupported: {
    title: 'This PDF is a scan',
    body: 'Download the invoice from the food app as a PDF and upload that.',
    action: 'choose_another',
  },
  pdf_unprocessable: {
    title: 'This PDF couldn’t be read',
    body: 'Download the invoice again and upload the new file.',
    action: 'choose_another',
  },
  password_protected_pdf: {
    title: 'This PDF has a password',
    body: 'Upload a copy of the invoice without a password.',
    action: 'choose_another',
  },
  file_too_large: {
    title: 'This file is too large',
    body: 'Invoices up to 5 MB can be uploaded.',
    action: 'choose_another',
  },
  too_many_pages: {
    title: 'This PDF has too many pages',
    body: 'Upload the invoice of a single order.',
    action: 'choose_another',
  },
  not_a_pdf: {
    title: 'This file isn’t a PDF',
    body: 'Choose the invoice’s PDF file.',
    action: 'choose_another',
  },
  file_unavailable: {
    title: 'This file couldn’t be opened',
    body: 'It may have been moved or deleted. Choose it again.',
    action: 'choose_another',
  },
  storage_full: {
    title: 'Your phone is out of space',
    body: 'Free up some space, then choose this file again.',
    action: 'choose_another',
  },
  // Session, consent and version.
  unauthorized: {
    title: 'You’ve been signed out',
    body: 'Sign in again to continue.',
    action: 'sign_in',
  },
  reauth_required: {
    title: 'Confirm it’s you',
    body: 'Sign in again to continue. This keeps your account safe.',
    action: 'sign_in',
  },
  // The app answers this code by showing the consent screen, then retrying (spec 7.4).
  consent_required: {
    title: 'Review the privacy notice',
    body: 'Accept the current privacy notice to continue.',
    action: 'none',
  },
  app_update_required: {
    title: 'Update the app',
    body: 'This version of the app is no longer supported. Update it to continue.',
    action: 'update',
  },
  // Wait and retry.
  rate_limited: (error, now) => ({
    title: 'Too many requests for now',
    body:
      error.retryAfterSeconds === undefined
        ? 'Try again later.'
        : `Try again at ${formatDate(
            new Date(now + error.retryAfterSeconds * 1000).toISOString(),
            'minute',
          )}.`,
    action: 'wait',
  }),
  upload_in_progress: {
    title: 'Already uploading',
    body: 'This file is already being uploaded. It will show up in a moment.',
    action: 'wait',
  },
  try_later: {
    title: 'Not possible right now',
    body: 'Try again in a few minutes.',
    action: 'retry',
  },
  invoice_processing: {
    title: 'Still being processed',
    body: 'This invoice is still being processed. Try again in a moment.',
    action: 'retry',
  },
  validation_error: {
    title: 'Something didn’t look right',
    body: 'Check what you entered and try again.',
    action: 'retry',
  },
  // Gone.
  not_found: {
    title: 'Not found',
    body: 'It may have been deleted.',
    action: 'none',
  },
  pdf_not_available: {
    title: 'The PDF is no longer kept',
    body: 'Invoice PDFs are kept for a limited time. The order details are still here.',
    action: 'none',
  },
  // Failures.
  network: {
    title: 'Can’t reach Spendish',
    body: 'Check your connection and try again.',
    action: 'retry',
  },
  internal_error: somethingWentWrong,
  unexpected: somethingWentWrong,
};

/** True when `value` is an error code this version of the app has copy for. */
export function isErrorCode(value: string): value is ErrorCode {
  return Object.prototype.hasOwnProperty.call(COPY, value);
}

/** True when `value` is one of the API's error codes. */
export function isApiErrorCode(value: string): value is ApiErrorCode {
  return isErrorCode(value) && !(CLIENT_CODES as readonly string[]).includes(value);
}

/**
 * Whether a status is the host's own answer for a server that is not up, such as one that is still
 * waking. Our API never sends these.
 */
export function isServerDown(status: number): boolean {
  return status === 502 || status === 503 || status === 504;
}

/** Any thrown value as an `ApiError`: what is not one is `unexpected`, and its text is dropped. */
export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError('unexpected', 0);
}

/** What happened and what to do about it, in one text: for a message next to a control. */
export function describeError(error: unknown): string {
  const { title, body } = errorCopy(toApiError(error));
  return `${title}. ${body}`;
}

/** The copy a screen shows for `error`. `now` (epoch ms) is the clock for `Retry-After` times. */
export function errorCopy(error: ApiError, now: number = Date.now()): ErrorCopy {
  const copy = COPY[error.code];
  return typeof copy === 'function' ? copy(error, now) : copy;
}
