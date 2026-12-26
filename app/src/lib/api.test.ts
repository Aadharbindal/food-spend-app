import { z } from 'zod';

import { apiDownload, apiFetch, apiFetchBytes, type Transport } from './api';
import { appGate } from './appGate';
import { config } from './config';
import { ApiError } from './errors';
import { DEFAULT_TIMEOUT_MS } from './timeout';

// The Supabase client is replaced by its two auth calls apiFetch uses.
const mockGetSession = jest.fn();
const mockRefreshSession = jest.fn();
const mockStoredUserId = jest.fn();
jest.mock('./supabase', () => ({
  storedUserId: () => mockStoredUserId(),
  supabase: {
    auth: {
      getSession: () => mockGetSession(),
      refreshSession: () => mockRefreshSession(),
    },
  },
}));

const fetchMock = jest.fn<Promise<Response>, [string, RequestInit]>();
globalThis.fetch = fetchMock as unknown as typeof fetch;

const ok = z.object({ ok: z.literal(true) });

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

function errorBody(code: string, requestId = 'req-1') {
  return { error: { code, message: 'safe message', request_id: requestId } };
}

function sessionWith(token: string | null, userId = 'user-a') {
  const session = token === null ? null : { access_token: token, user: { id: userId } };
  return { data: { session }, error: null };
}

/** From now on this user (or nobody) is the one signed in on the phone. */
function signedInAs(userId: string | null, token = `token-of-${userId}`): void {
  const session = sessionWith(userId === null ? null : token, userId ?? undefined);
  mockStoredUserId.mockResolvedValue(userId);
  mockGetSession.mockResolvedValue(session);
  mockRefreshSession.mockResolvedValue(
    userId === null ? { ...session, error: new Error('no session') } : session,
  );
}

/** The request headers of the nth fetch call. */
function headersOf(call: number): Headers {
  return new Headers(fetchMock.mock.calls[call]?.[1].headers);
}

async function caught(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
  throw new Error('expected an ApiError');
}

beforeEach(() => {
  jest.clearAllMocks();
  appGate.reset();
  signedInAs('user-a', 'token-1');
  mockRefreshSession.mockImplementation(() => {
    signedInAs('user-a', 'token-2');
    return Promise.resolve(sessionWith('token-2'));
  });
});

describe('apiFetch', () => {
  it('sends Authorization and X-App-Version on every request', async () => {
    fetchMock.mockResolvedValue(json(200, { ok: true }));

    await expect(apiFetch('/v1/health', { schema: ok })).resolves.toEqual({ ok: true });

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe(`${config.apiUrl}/v1/health`);
    expect(init?.method).toBeUndefined();
    const headers = headersOf(0);
    expect(headers.get('Authorization')).toBe('Bearer token-1');
    expect(headers.get('X-App-Version')).toBe(config.appVersion);
    expect(headers.get('Accept')).toBe('application/json');
    expect(headers.get('Cache-Control')).toBe('no-store');
  });

  it('keeps the caller’s method, body and headers', async () => {
    fetchMock.mockResolvedValue(json(200, { ok: true }));
    await apiFetch('/v1/consent', {
      schema: ok,
      method: 'POST',
      body: '{}',
      headers: { 'Content-Type': 'application/json' },
    });
    const init = fetchMock.mock.calls[0]?.[1];
    expect(init).toMatchObject({ method: 'POST', body: '{}' });
    expect(init).not.toHaveProperty('schema');
    expect(headersOf(0).get('Content-Type')).toBe('application/json');
  });

  it('sends nothing for a sender who is not the one signed in', async () => {
    signedInAs('user-b');
    const error = await caught(apiFetch('/v1/health', { schema: ok, sender: 'user-a' }));
    expect(error.code).toBe('unauthorized');
    signedInAs(null);
    await caught(apiFetch('/v1/health', { schema: ok, sender: 'user-a' }));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('sends no Authorization when signed out', async () => {
    signedInAs(null);
    fetchMock.mockResolvedValue(json(200, { ok: true }));
    await apiFetch('/v1/health', { schema: ok });
    expect(headersOf(0).has('Authorization')).toBe(false);
    expect(headersOf(0).get('X-App-Version')).toBe(config.appVersion);
  });

  it('refreshes once on 401 then retries', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, errorBody('unauthorized')))
      .mockResolvedValueOnce(json(200, { ok: true }));

    await expect(apiFetch('/v1/health', { schema: ok })).resolves.toEqual({ ok: true });

    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(headersOf(1).get('Authorization')).toBe('Bearer token-2');
  });

  it('a 401 that stays while the session is on the phone is a lost connection', async () => {
    fetchMock.mockResolvedValue(json(401, errorBody('unauthorized', 'req-2')));

    const error = await caught(apiFetch('/v1/health', { schema: ok }));

    expect(error).toMatchObject({ code: 'network', status: 401, requestId: 'req-2' });
    expect(mockRefreshSession).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does not retry when the refresh fails, and does not call the user signed out', async () => {
    mockRefreshSession.mockResolvedValue({
      data: { session: null },
      error: new Error('refresh failed'),
    });
    fetchMock.mockResolvedValue(json(401, errorBody('unauthorized')));

    const error = await caught(apiFetch('/v1/health', { schema: ok }));

    expect(error.code).toBe('network');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('is unauthorized once the refresh has ended the session', async () => {
    mockRefreshSession.mockImplementation(() => {
      signedInAs(null);
      return Promise.resolve({ data: { session: null }, error: new Error('revoked') });
    });
    fetchMock.mockResolvedValue(json(401, errorBody('unauthorized')));
    expect(await caught(apiFetch('/v1/health', { schema: ok }))).toMatchObject({
      code: 'unauthorized',
      status: 401,
    });
  });

  it('throws ApiError with code and request_id from the error body', async () => {
    fetchMock.mockResolvedValue(json(404, errorBody('not_found', 'req-404')));

    const error = await caught(apiFetch('/v1/me/export', { schema: ok }));

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'not_found', status: 404, requestId: 'req-404' });
    expect(error.retryAfterSeconds).toBeUndefined();
    expect(mockRefreshSession).not.toHaveBeenCalled();
  });

  it('reads Retry-After into retryAfterSeconds on 429', async () => {
    fetchMock.mockResolvedValue(json(429, errorBody('rate_limited'), { 'Retry-After': '120' }));

    const error = await caught(apiFetch('/v1/invoices', { schema: ok, method: 'POST' }));

    expect(error).toMatchObject({ code: 'rate_limited', status: 429, retryAfterSeconds: 120 });
  });

  it('ignores a Retry-After that is not a whole number of seconds', async () => {
    fetchMock.mockResolvedValue(
      json(429, errorBody('rate_limited'), { 'Retry-After': 'Wed, 21 Oct 2026 07:28:00 GMT' }),
    );
    const error = await caught(apiFetch('/v1/invoices', { schema: ok }));
    expect(error.retryAfterSeconds).toBeUndefined();
  });

  it("rejects a response that fails its zod schema as 'unexpected'", async () => {
    fetchMock.mockResolvedValue(json(200, { ok: 'yes' }, { 'X-Request-ID': 'req-bad' }));

    const error = await caught(apiFetch('/v1/health', { schema: ok }));

    expect(error).toMatchObject({ code: 'unexpected', status: 200, requestId: 'req-bad' });
  });

  it('treats a body that is not JSON as unexpected', async () => {
    fetchMock.mockResolvedValue(new Response('<html>', { status: 200 }));
    expect((await caught(apiFetch('/v1/health', { schema: ok }))).code).toBe('unexpected');
  });

  it('treats an error without the API error body as unexpected, keeping its status', async () => {
    fetchMock.mockResolvedValue(
      new Response('Bad gateway', { status: 502, headers: { 'X-Request-ID': 'req-502' } }),
    );
    const error = await caught(apiFetch('/v1/health', { schema: ok }));
    expect(error).toMatchObject({ code: 'unexpected', status: 502, requestId: 'req-502' });
  });

  it('treats an unknown error code as unexpected', async () => {
    fetchMock.mockResolvedValue(json(418, errorBody('teapot', 'req-418')));
    const error = await caught(apiFetch('/v1/health', { schema: ok }));
    expect(error).toMatchObject({ code: 'unexpected', status: 418 });
  });

  it('passes an empty 204 body to the schema as undefined', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(
      apiFetch('/v1/orders/1', { schema: z.undefined(), method: 'DELETE' }),
    ).resolves.toBeUndefined();
  });

  it('throws network when the request never reaches the API', async () => {
    fetchMock.mockRejectedValue(new TypeError('Network request failed'));
    const error = await caught(apiFetch('/v1/health', { schema: ok }));
    expect(error).toMatchObject({ code: 'network', status: 0 });
    expect(error.requestId).toBeUndefined();
  });

  it('lets a caller’s abort through unchanged', async () => {
    const controller = new AbortController();
    controller.abort();
    const abort = new DOMException('Aborted', 'AbortError');
    fetchMock.mockRejectedValue(abort);
    await expect(apiFetch('/v1/health', { schema: ok, signal: controller.signal })).rejects.toBe(
      abort,
    );
    // The caller's own signal is used as given: no default timeout replaces it.
    expect(fetchMock.mock.calls[0]?.[1].signal).toBe(controller.signal);
  });

  it('applies a 30 s timeout when the caller passes no signal', async () => {
    const timeout = jest.spyOn(AbortSignal, 'timeout');
    fetchMock.mockResolvedValue(json(200, { ok: true }));

    await apiFetch('/v1/health', { schema: ok });

    expect(DEFAULT_TIMEOUT_MS).toBe(30_000);
    expect(timeout).toHaveBeenCalledWith(DEFAULT_TIMEOUT_MS);
    expect(fetchMock.mock.calls[0]?.[1].signal).toBe(timeout.mock.results[0]?.value);
    timeout.mockRestore();
  });

  it('reports a timed-out request as network', async () => {
    // A signal that has already timed out stands in for 30 s passing.
    const timedOut = AbortSignal.abort(new DOMException('signal timed out', 'TimeoutError'));
    const timeout = jest.spyOn(AbortSignal, 'timeout').mockReturnValue(timedOut);
    // React Native's fetch rejects an aborted request with an AbortError.
    fetchMock.mockRejectedValue(new DOMException('Aborted', 'AbortError'));

    const error = await caught(apiFetch('/v1/health', { schema: ok }));

    expect(error).toMatchObject({ code: 'network', status: 0 });
    timeout.mockRestore();
  });

  it('is sent again for a user whose session was refreshed only after it started', async () => {
    mockGetSession.mockResolvedValueOnce(sessionWith(null));
    fetchMock
      .mockResolvedValueOnce(json(401, errorBody('unauthorized')))
      .mockResolvedValueOnce(json(200, { ok: true }));
    await expect(apiFetch('/v1/orders/1', { schema: ok })).resolves.toEqual({ ok: true });
    expect(headersOf(1).get('Authorization')).toBe('Bearer token-2');
  });
});

const never = new AbortController().signal;

describe.each<[string, () => Promise<unknown>]>([
  ['apiDownload', () => apiDownload('/v1/me/export', fetchMock, never)],
  ['apiFetch', () => apiFetch('/v1/orders/1', { schema: ok })],
  ['apiFetchBytes', () => apiFetchBytes('/v1/invoices/1/pdf')],
])('%s: a request belongs to the user who made it', (_name, request) => {
  const gone: [string, string | null][] = [
    ['another user signed in', 'user-b'],
    ['the user signed out', null],
  ];
  /** The API refuses the request, and by the time its answer arrives `next` is signed in. */
  function refusedAfter(next: string | null, status: number, code: string): void {
    fetchMock.mockImplementationOnce(() => {
      signedInAs(next);
      return Promise.resolve(json(status, errorBody(code)));
    });
    fetchMock.mockResolvedValue(json(200, { ok: true }));
  }

  it.each(gone)('a 401 that comes after %s is not sent again', async (_, next) => {
    refusedAfter(next, 401, 'unauthorized');
    const error = await caught(request());
    expect(error).toMatchObject({ code: 'unauthorized', status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(gone)('a 403 that comes after %s asks nobody and is not sent again', async (_, next) => {
    refusedAfter(next, 403, 'consent_required');
    const outcome = caught(request());
    await new Promise<void>((resolve) => setTimeout(resolve, 0));
    expect(appGate.read().consentRequired).toBe(false);
    appGate.consentGiven();
    expect(await outcome).toMatchObject({ code: 'consent_required' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(gone)('a 426 that comes after %s opens no update screen', async (_, next) => {
    refusedAfter(next, 426, 'app_update_required');
    await caught(request());
    expect(appGate.read().updateRequired).toBe(false);
  });

  it.each(gone)('a consent given after %s does not send it again', async (_, next) => {
    fetchMock.mockResolvedValue(json(403, errorBody('consent_required')));
    const outcome = caught(request());
    await new Promise<void>((resolve) => setTimeout(resolve, 0));
    expect(appGate.read().consentRequired).toBe(true);
    signedInAs(next);
    appGate.consentGiven();
    expect(await outcome).toMatchObject({ code: 'consent_required' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(gone)('is never sent when %s before the client had a token', async (_, next) => {
    mockGetSession.mockImplementationOnce(() => {
      signedInAs(next);
      return mockGetSession();
    });
    fetchMock.mockResolvedValue(json(200, { ok: true }));
    const error = await caught(request());
    expect(error.code).toBe('unauthorized');
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('apiDownload', () => {
  const download = (transport: Transport, signal = never) =>
    apiDownload('/v1/me/export', transport, signal);

  it('hands the transport the address, the headers and the signal of the request', async () => {
    const transport = jest.fn<Promise<Response>, Parameters<Transport>>(() =>
      Promise.resolve(new Response(null, { status: 200 })),
    );
    await download(transport);
    const [url, init] = transport.mock.calls[0] ?? [];
    expect(url).toBe(`${config.apiUrl}/v1/me/export`);
    expect(init?.headers.get('Authorization')).toBe('Bearer token-1');
    expect(init?.headers.get('X-App-Version')).toBe(config.appVersion);
    expect(init?.signal).toBe(never);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('refreshes once on 401, and waits for a consent, as apiFetch does', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, errorBody('unauthorized')))
      .mockResolvedValueOnce(json(403, errorBody('consent_required')))
      .mockResolvedValueOnce(new Response(null, { status: 200 }));
    const done = download(fetchMock);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(appGate.read().consentRequired).toBe(true);
    appGate.consentGiven();
    await expect(done).resolves.toBeUndefined();
    expect(headersOf(1).get('Authorization')).toBe('Bearer token-2');
  });

  it('says why it failed: the API’s answer, no connection, or a full phone', async () => {
    fetchMock.mockResolvedValueOnce(json(429, errorBody('rate_limited'), { 'Retry-After': '60' }));
    expect(await caught(download(fetchMock))).toMatchObject({
      code: 'rate_limited',
      retryAfterSeconds: 60,
    });
    fetchMock.mockRejectedValueOnce(new Error('connection lost'));
    expect(await caught(download(fetchMock))).toMatchObject({ code: 'network' });
    fetchMock.mockRejectedValueOnce(new ApiError('storage_full', 0));
    expect(await caught(download(fetchMock))).toMatchObject({ code: 'storage_full' });
  });
});

describe('apiFetchBytes', () => {
  const PDF = new Uint8Array([0x25, 0x50, 0x44, 0x46]);
  const pdf = () => new Response(PDF, { status: 200 });

  it('returns the bytes of the body, with the headers every request has', async () => {
    fetchMock.mockResolvedValue(pdf());
    await expect(apiFetchBytes('/v1/invoices/1/pdf')).resolves.toEqual(PDF);
    expect(headersOf(0).get('Authorization')).toBe('Bearer token-1');
    expect(headersOf(0).get('X-App-Version')).toBe(config.appVersion);
  });

  it('refreshes once on 401, as apiFetch does', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, errorBody('unauthorized')))
      .mockResolvedValueOnce(pdf());
    await expect(apiFetchBytes('/v1/invoices/1/pdf')).resolves.toEqual(PDF);
    expect(headersOf(1).get('Authorization')).toBe('Bearer token-2');
  });

  it('waits for a consent and asks again, as apiFetch does', async () => {
    fetchMock
      .mockResolvedValueOnce(json(403, errorBody('consent_required')))
      .mockResolvedValueOnce(pdf());
    const bytes = apiFetchBytes('/v1/invoices/1/pdf');
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(appGate.read().consentRequired).toBe(true);
    appGate.consentGiven();
    await expect(bytes).resolves.toEqual(PDF);
  });

  it('throws the API error, and network when the connection drops halfway', async () => {
    fetchMock.mockResolvedValueOnce(json(404, errorBody('not_found', 'req-9')));
    expect(await caught(apiFetchBytes('/v1/invoices/1/pdf'))).toMatchObject({
      code: 'not_found',
      requestId: 'req-9',
    });
    const cut = pdf();
    jest.spyOn(cut, 'arrayBuffer').mockRejectedValue(new TypeError('connection lost'));
    fetchMock.mockResolvedValueOnce(cut);
    expect(await caught(apiFetchBytes('/v1/invoices/1/pdf'))).toMatchObject({ code: 'network' });
  });
});
