import { z } from 'zod';

import type { components } from '@/types/api';

import { appGate } from './appGate';
import { config } from './config';
import { ApiError, isApiErrorCode, type ApiErrorCode } from './errors';
import { withNoStore } from './noStore';
import { signedInUserId } from './session';
import { supabase } from './supabase';
import { signalOrTimeout } from './timeout';

/**
 * The typed client for the app's FastAPI backend: every write goes through it (spec 7.3).
 *
 * Each request carries the user's access token and `X-App-Version` (the API answers 426
 * `app_update_required` to an old or missing version). A 401 refreshes the session once and
 * retries; if that does not help while the phone still holds the user's session, it counts as a
 * lost connection, not as a sign-out. Every failure is an `ApiError`; a success is checked against
 * the caller's zod schema, so a screen never renders a body the API did not promise.
 *
 * This is also the one place that answers 403 `consent_required` and 426 `app_update_required`,
 * for queries, mutations and anything else: the first waits for the user's consent and sends the
 * request once more, the second shows the update screen.
 *
 * A request belongs to the user who made it. It is only ever sent with that user's token, and the
 * answer to a user who has left since opens no screen and is not followed by another try.
 */
export type ApiInit<T> = RequestInit & {
  schema: z.ZodType<T>;
  /** Whose request it is, when that was settled earlier; otherwise whoever is signed in now. */
  sender?: string;
};

const REQUEST_ID_HEADER = 'X-Request-ID';

/** The API's error body (`errors.py`), checked against the generated type. */
const errorBodySchema: z.ZodType<components['schemas']['ErrorResponse']> = z.object({
  error: z.object({
    code: z.custom<ApiErrorCode>((value) => typeof value === 'string' && isApiErrorCode(value)),
    message: z.string(),
    request_id: z.string(),
  }),
});

export function apiFetch<T>(path: string, init: ApiInit<T>): Promise<T> {
  const { schema, sender, ...request } = init;
  return exchange(path, request, (response) => parseSuccess(response, schema), { sender });
}

/** The bytes of a file the API serves, with everything `apiFetch` does around a request. */
export function apiFetchBytes(path: string): Promise<Uint8Array> {
  return exchange(path, {}, async (response) => {
    try {
      return new Uint8Array(await response.arrayBuffer());
    } catch {
      // The connection dropped, or the time ran out, before the whole file was here.
      throw new ApiError('network', 0);
    }
  });
}

/** Sends a request and gives its response; `fetch`, unless the body goes somewhere else. */
export type Transport = (url: string, init: TransportInit) => Promise<Response>;
export type TransportInit = RequestInit & { headers: Headers; signal: AbortSignal };

/**
 * Has `transport` put the body of a GET where it belongs, e.g. straight into a file, with
 * everything `apiFetch` does around a request. The transport gives a failure's body in its
 * response. There is no time limit but the transport's own: `signal` ends it.
 */
export function apiDownload(
  path: string,
  transport: Transport,
  signal: AbortSignal,
): Promise<void> {
  return exchange(path, { signal }, () => Promise.resolve(), { transport });
}

/** What a successful response is turned into. */
type Read<T> = (response: Response) => Promise<T>;

/** The user a request belongs to; null when nobody was signed in. */
type Sender = string | null;

type Options = { sender?: string | undefined; transport?: Transport };

async function exchange<T>(
  path: string,
  request: RequestInit,
  read: Read<T>,
  { sender: owner, transport = fetch }: Options = {},
): Promise<T> {
  // From the phone's storage, not the client: at a start without a connection the client has no
  // session for a while, but the user is known.
  const sender = owner ?? (await signedInUserId());
  const session = await currentSession();
  const same = (session === null || session.user.id === sender) && (await isStillHere(sender));
  if (!same) throw new ApiError('unauthorized', 401);
  const attempt = async (token: string | null) => {
    const response = await answerTo((next) => send(path, request, next, transport), sender, token);
    return read(response);
  };
  try {
    return await attempt(session?.access_token ?? null);
  } catch (error) {
    if (!(await consentGivenFor(sender, error))) throw error;
    const token = await tokenOf(sender);
    if (token === null) throw error;
    return attempt(token);
  }
}

/** The API's yes to the request, sent again with a new token where the first was refused. */
async function answerTo(
  sendWith: (token: string | null) => Promise<Response>,
  sender: Sender,
  token: string | null,
): Promise<Response> {
  let response = await sendWith(token);
  if (response.status === 401) {
    const refreshed = await refreshedToken(sender);
    // The retry re-sends request.body: strings and FormData can be sent twice, a one-shot
    // stream body cannot.
    if (refreshed !== null) response = await sendWith(refreshed);
  }

  if (!response.ok) {
    const error = await errorFrom(response);
    if (error.code === 'app_update_required' && (await isStillHere(sender))) {
      appGate.requireUpdate();
    }
    // The token could not be renewed yet, for want of a connection: the user is not signed out.
    if (response.status === 401 && sender !== null && (await isStillHere(sender))) {
      throw new ApiError('network', 401, error);
    }
    throw error;
  }
  return response;
}

/** Whether the request failed for want of a consent and its user has given it since. */
async function consentGivenFor(sender: Sender, error: unknown): Promise<boolean> {
  const needsConsent = error instanceof ApiError && error.code === 'consent_required';
  if (!needsConsent || sender === null || !(await isStillHere(sender))) return false;
  return appGate.requireConsent();
}

async function isStillHere(sender: Sender): Promise<boolean> {
  return (await signedInUserId()) === sender;
}

async function currentSession() {
  const { data } = await supabase.auth.getSession();
  return data.session;
}

/** The sender's access token, or null when the session on the phone is no longer theirs. */
async function tokenOf(sender: Sender): Promise<string | null> {
  const session = await currentSession();
  return session !== null && session.user.id === sender ? session.access_token : null;
}

/** A new token for the sender, or null when the session cannot be refreshed or is not theirs. */
async function refreshedToken(sender: Sender): Promise<string | null> {
  const { error } = await supabase.auth.refreshSession();
  // Read again: someone else may have signed in during the refresh.
  return error === null ? tokenOf(sender) : null;
}

async function send(
  path: string,
  request: RequestInit,
  token: string | null,
  transport: Transport,
): Promise<Response> {
  // The API says `no-store` with the user's data, but not with its errors.
  const headers = withNoStore(request.headers);
  headers.set('Accept', 'application/json');
  headers.set('X-App-Version', config.appVersion);
  if (token !== null) headers.set('Authorization', `Bearer ${token}`);
  try {
    // Each attempt gets its own timeout, unless the caller manages cancellation itself.
    const signal = signalOrTimeout(request.signal);
    return await transport(`${config.apiUrl}${path}`, { ...request, headers, signal });
  } catch (error) {
    // A caller that aborts gets its own abort back, not an error to show, and a transport can say
    // itself what went wrong. Anything else, a timeout included, means the API could not be reached.
    if (request.signal?.aborted === true || error instanceof ApiError) throw error;
    throw new ApiError('network', 0);
  }
}

async function errorFrom(response: Response): Promise<ApiError> {
  const parsed = errorBodySchema.safeParse(await readJson(response));
  if (!parsed.success) {
    return new ApiError('unexpected', response.status, requestIdOf(response));
  }
  const { code, request_id: requestId } = parsed.data.error;
  const retryAfterSeconds =
    response.status === 429 ? retryAfter(response.headers.get('Retry-After')) : undefined;
  return new ApiError(code, response.status, {
    requestId,
    ...(retryAfterSeconds === undefined ? {} : { retryAfterSeconds }),
  });
}

async function parseSuccess<T>(response: Response, schema: z.ZodType<T>): Promise<T> {
  const text = await response.text();
  let body: unknown;
  try {
    // An empty body (204) is `undefined`, so a caller expecting none passes `z.undefined()`.
    body = text === '' ? undefined : JSON.parse(text);
  } catch {
    throw new ApiError('unexpected', response.status, requestIdOf(response));
  }
  const parsed = schema.safeParse(body);
  if (!parsed.success) throw new ApiError('unexpected', response.status, requestIdOf(response));
  return parsed.data;
}

/** The JSON body, or undefined when there is none or it is not JSON. */
async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

function requestIdOf(response: Response): { requestId?: string } {
  const id = response.headers.get(REQUEST_ID_HEADER);
  return id === null ? {} : { requestId: id };
}

/** `Retry-After` as whole seconds; the API sends only that form (`errors.rate_limited`). */
function retryAfter(header: string | null): number | undefined {
  return header !== null && /^\d+$/.test(header.trim()) ? Number(header.trim()) : undefined;
}
