/** Sending one invoice PDF: `POST /v1/invoices`, a multipart body with the field `file`. */
import type { File } from 'expo-file-system';
import { z } from 'zod';

import type { components } from '@/types/api';

import { apiFetch } from './api';
import { appGate } from './appGate';
import { ApiError, isApiErrorCode, type ApiErrorCode } from './errors';

type InvoiceOut = components['schemas']['InvoiceOut'];
type Answer = Pick<InvoiceOut, 'invoice_id' | 'status' | 'error_code' | 'order_id' | 'duplicate'>;

const answerSchema: z.ZodType<Answer> = z.object({
  invoice_id: z.string().min(1),
  status: z.enum(['parsed', 'needs_review', 'failed']),
  error_code: z
    .custom<NonNullable<Answer['error_code']>>(
      (value) => typeof value === 'string' && isApiErrorCode(value),
    )
    .nullable(),
  order_id: z.string().min(1).nullable(),
  duplicate: z.boolean(),
});

/**
 * 5 MB over a slow connection, and the parsing, which the answer waits for. The time the user takes
 * for a consent the API asks for in between does not count.
 */
const UPLOAD_LIMIT_MS = 120_000;
/** An earlier try of the same file may still be parsed: how often, and how many times, to ask. */
const IN_PROGRESS = { every: 5_000, times: 12 };

export type Uploaded = { invoiceId: string; orderId: string | null; duplicate: boolean };

/** Sends the PDF as `sender`, and never as anybody else. Throws an `ApiError`, also for an invoice the parser could not read. */
export async function uploadInvoice(
  pdf: File,
  sender: string,
  signal: AbortSignal,
): Promise<Uploaded> {
  for (let tries = 1; ; tries += 1) {
    try {
      return await sendOnce(pdf, sender, signal);
    } catch (error) {
      const inProgress = error instanceof ApiError && error.code === 'upload_in_progress';
      if (!inProgress || tries === IN_PROGRESS.times) throw error;
      await wait(IN_PROGRESS.every, signal);
    }
  }
}

async function sendOnce(pdf: File, sender: string, signal: AbortSignal): Promise<Uploaded> {
  const limit = new AbortController();
  const stop = () => limit.abort();
  if (signal.aborted) stop();
  signal.addEventListener('abort', stop);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const time = () => {
    clearTimeout(timer);
    if (!appGate.read().consentRequired) timer = setTimeout(stop, UPLOAD_LIMIT_MS);
  };
  time();
  const stopTiming = appGate.subscribe(time);
  try {
    const body = new FormData();
    // Named after the copy: the file's own name never leaves the phone.
    body.append('file', pdf);
    const answer = await apiFetch('/v1/invoices', {
      schema: answerSchema,
      method: 'POST',
      body,
      sender,
      signal: limit.signal,
    });
    if (answer.status === 'failed') throw unreadable(answer.error_code);
    return {
      invoiceId: answer.invoice_id,
      orderId: answer.order_id,
      duplicate: answer.duplicate,
    };
  } catch (error) {
    // Anything else is a connection that was lost, or was too slow, halfway.
    throw error instanceof ApiError ? error : new ApiError('network', 0);
  } finally {
    stopTiming();
    clearTimeout(timer);
    signal.removeEventListener('abort', stop);
  }
}

/** The API took the file but could not parse it. */
function unreadable(code: ApiErrorCode | null): ApiError {
  return new ApiError(code ?? 'pdf_unprocessable', 200);
}

/** Resolves after `ms`, or at once when `signal` aborts. */
function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(timer);
      signal.removeEventListener('abort', done);
      resolve();
    };
    const timer = setTimeout(done, ms);
    signal.addEventListener('abort', done);
    if (signal.aborted) done();
  });
}
