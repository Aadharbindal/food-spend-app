import type * as FakeFiles from './testing/fakeFiles';
import type * as Queue from './uploadQueue';

/** The phone's files: they outlive the "restarts" below. */
const mockFiles = jest.requireActual<typeof FakeFiles>('./testing/fakeFiles');
const { disk } = mockFiles;
/** The user of the session on the phone, and what the API answers. */
const mockPhone = { userId: 'user-a' as string | null };
const mockSession = () =>
  mockPhone.userId === null
    ? null
    : { access_token: `token-${mockPhone.userId}`, user: { id: mockPhone.userId } };
const mockRefresh = jest.fn();
const mockFetch = jest.fn();

jest.mock('expo-file-system', () => mockFiles.fileSystemModule);
jest.mock('expo-crypto', () => ({ randomUUID: () => crypto.randomUUID() }));
jest.mock('./supabase', () => ({
  storedUserId: () => Promise.resolve(mockPhone.userId),
  supabase: {
    auth: {
      getSession: () => Promise.resolve({ data: { session: mockSession() }, error: null }),
      refreshSession: () => mockRefresh() as unknown,
    },
  },
}));

const FOLDER = 'file://document/upload-queue/';
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const NOW = Date.parse('2026-12-25T10:00:00Z');

let queue: typeof Queue;

/** The app starts again: its memory is gone, the phone's files are not. */
function restart(): void {
  jest.resetModules();
  queue = jest.requireActual<typeof Queue>('./uploadQueue');
}

/** The phone loses its connection, or has it back. */
function connection(online: boolean): void {
  const { onlineManager } =
    jest.requireActual<typeof import('@tanstack/react-query')>('@tanstack/react-query');
  onlineManager.setOnline(online);
}

/** Lets everything that waits for no timer finish. */
async function settle(turns = 50): Promise<void> {
  for (let turn = 0; turn < turns; turn += 1) await new Promise<void>((done) => setImmediate(done));
}
/** The clock moves on by `ms`, in steps, so that what one timer starts can set the next. */
async function pass(ms = 0): Promise<void> {
  await settle();
  const step = Math.max(5_000, Math.ceil(ms / 60));
  for (let left = ms; left > 0; left -= step) {
    await jest.advanceTimersByTimeAsync(Math.min(step, left));
    await settle();
  }
}
const items = () => queue.readQueue().items;
const states = () => items().map(({ state }) => state);
const pdfs = () => disk.under(FOLDER).filter((uri) => uri.endsWith('.pdf'));

const file = (name: string, content = `%PDF-1.7 ${name}`) => ({
  uri: disk.put(`file://picked/${name}`, content),
  name,
});

const answer = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers });
const invoice = (n: number, more: object = {}) => ({
  invoice_id: `invoice-${n}`,
  status: 'parsed',
  error_code: null,
  review_reasons: [],
  order_id: `order-${n}`,
  duplicate: false,
  ...more,
});
const added = (n: number) => answer(201, invoice(n));
/** The same answer to every request. Each gets its own response: a body can be read only once. */
const always = (make: () => Response) =>
  mockFetch.mockImplementation(() => Promise.resolve(make()));
const refused = (status: number, code: string, headers?: Record<string, string>) =>
  answer(status, { error: { code, message: 'm', request_id: 'req-1' } }, headers);

/** What was sent, by its text: read when it is sent, as the copy is deleted afterwards. */
let sent: string[] = [];
class RecordingFormData {
  append(name: string, value: { textSync(): string }) {
    expect(name).toBe('file');
    sent.push(value.textSync());
  }
}

async function open(userId = 'user-a') {
  mockPhone.userId = userId;
  queue.claimQueue(userId);
  queue.start();
  await pass();
}

const realFormData = globalThis.FormData;
const realFetch = globalThis.fetch;

beforeEach(() => {
  jest.useFakeTimers({ now: NOW, doNotFake: ['nextTick', 'setImmediate', 'queueMicrotask'] });
  mockPhone.userId = 'user-a';
  mockFetch.mockReset();
  mockRefresh
    .mockReset()
    .mockImplementation(() => Promise.resolve({ data: { session: mockSession() }, error: null }));
  globalThis.FormData = RecordingFormData as unknown as typeof FormData;
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  sent = [];
  disk.reset();
  restart();
});
afterEach(() => {
  jest.useRealTimers();
  globalThis.FormData = realFormData;
  globalThis.fetch = realFetch;
});

describe('uploading', () => {
  it('uploads one at a time in order', async () => {
    await open();
    let release = (_: Response) => undefined as void;
    mockFetch.mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
    mockFetch.mockResolvedValueOnce(added(2)).mockResolvedValueOnce(added(3));
    await queue.enqueue([file('a'), file('b'), file('c')]);
    await pass();
    expect(states()).toEqual(['uploading', 'queued', 'queued']);
    expect(mockFetch).toHaveBeenCalledTimes(1);

    release(added(1));
    await pass();
    expect(states()).toEqual(['done', 'done', 'done']);
    expect(sent).toEqual(['%PDF-1.7 a', '%PDF-1.7 b', '%PDF-1.7 c']);
    expect(items().map(({ orderId }) => orderId)).toEqual(['order-1', 'order-2', 'order-3']);
  });

  it('a duplicate (200 with the stored result) counts as done', async () => {
    await open();
    always(() => answer(200, invoice(1, { duplicate: true })));
    await queue.enqueue([file('a')]);
    await pass();
    expect(items()[0]).toMatchObject({ state: 'done', orderId: 'order-1', duplicate: true });
  });

  it('gets through 100 files, starting twice makes no second worker', async () => {
    await open();
    let running = 0;
    let most = 0;
    mockFetch.mockImplementation(async () => {
      most = Math.max(most, ++running);
      await Promise.resolve();
      running -= 1;
      return added(1);
    });
    await queue.enqueue(Array.from({ length: 100 }, (_, n) => file(`f${n}`)));
    queue.start();
    queue.start();
    await settle(5_000);
    expect(mockFetch).toHaveBeenCalledTimes(100);
    expect(most).toBe(1);
    // One answer for each, so whoever counts them can read the orders again in batches.
    expect(queue.readQueue().answers).toBe(100);
    expect(states().every((state) => state === 'done')).toBe(true);
    expect(pdfs()).toEqual([]);
  });

  it('waits for the user who has it, and never starts before the app is open', async () => {
    await queue.enqueue([file('a')]);
    queue.claimQueue('user-a');
    await pass(HOUR);
    expect(mockFetch).not.toHaveBeenCalled();
  });
});

describe('what stops the queue', () => {
  it('pauses on 429 until Retry-After and resumes', async () => {
    await open();
    mockFetch.mockResolvedValueOnce(refused(429, 'rate_limited', { 'Retry-After': '720' }));
    always(() => added(1));
    await queue.enqueue([file('a'), file('b')]);
    await pass();
    expect(queue.readQueue().pausedUntil).toEqual(new Date(NOW + 720_000));
    expect(states()).toEqual(['queued', 'queued']);
    // Coming back to the app does not cut the wait short.
    queue.start();
    await pass(719_000);
    expect(mockFetch).toHaveBeenCalledTimes(1);

    await pass(1_000);
    expect(queue.readQueue().pausedUntil).toBeNull();
    expect(states()).toEqual(['done', 'done']);
  });

  it('refreshes once on 401 and keeps the queue when the refresh fails', async () => {
    await open();
    mockFetch.mockResolvedValueOnce(refused(401, 'unauthorized')).mockResolvedValueOnce(added(1));
    always(() => refused(401, 'unauthorized'));
    // As in the real client: a refused refresh takes the session off the phone.
    mockRefresh.mockResolvedValueOnce({ data: { session: mockSession() }, error: null });
    mockRefresh.mockImplementation(() => {
      mockPhone.userId = null;
      return Promise.resolve({ data: { session: null }, error: new Error('refused') });
    });
    await queue.enqueue([file('a'), file('b'), file('c')]);
    await pass();
    expect(mockRefresh).toHaveBeenCalledTimes(2); // One for each file it was refused on.
    expect(states()).toEqual(['done', 'queued', 'queued']);
    expect(queue.readQueue().stoppedBy).toMatchObject({ code: 'unauthorized' });
    expect(pdfs()).toHaveLength(2);
    const calls = mockFetch.mock.calls.length;
    await pass(HOUR);
    expect(mockFetch).toHaveBeenCalledTimes(calls);

    // The session is over; the same user signs in again.
    queue.suspendQueue();
    mockFetch.mockReset();
    always(() => added(2));
    await open();
    expect(states()).toEqual(['done', 'done', 'done']);
  });

  it('goes on by itself when a 401 was only a token that could not be renewed yet', async () => {
    await open();
    mockFetch.mockResolvedValueOnce(refused(401, 'unauthorized'));
    mockRefresh.mockResolvedValueOnce({ data: { session: null }, error: new Error('offline') });
    always(() => answer(200, invoice(1, { duplicate: true })));
    await queue.enqueue([file('a')]);
    await pass();
    expect(states()).toEqual(['queued']);
    expect(queue.readQueue().stoppedBy).toMatchObject({ code: 'network', status: 401 });
    // Refused, so it cannot be what made the invoice a duplicate.
    expect(queue.readQueue().items[0]?.unansweredSince).toBeNull();
    await pass(5_000);
    expect(states()).toEqual(['done']);
  });

  it('waits without a connection and goes on by itself', async () => {
    await open();
    mockFetch.mockRejectedValue(new TypeError('Network request failed'));
    await queue.enqueue([file('a')]);
    await pass(20_000);
    expect(states()).toEqual(['queued']);
    expect(queue.readQueue().stoppedBy).toMatchObject({ code: 'network' });
    expect(pdfs()).toHaveLength(1);

    mockFetch.mockReset();
    always(() => added(1));
    await pass(MINUTE);
    expect(states()).toEqual(['done']);
    expect(queue.readQueue().stoppedBy).toBeNull();
  });

  it('tries at once when the connection returns', async () => {
    await open();
    mockFetch.mockRejectedValue(new TypeError('Network request failed'));
    await queue.enqueue([file('a')]);
    // By now it waits a minute between two tries.
    await pass(3 * MINUTE);
    connection(false);
    mockFetch.mockReset();
    always(() => added(1));
    connection(true);
    await pass();
    expect(states()).toEqual(['done']);
  });

  it('keeps to a pause the API asked for when the connection returns', async () => {
    await open();
    mockFetch.mockResolvedValueOnce(refused(429, 'rate_limited', { 'Retry-After': '720' }));
    always(() => added(1));
    await queue.enqueue([file('a')]);
    await pass();
    connection(false);
    connection(true);
    await pass();
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(states()).toEqual(['queued']);
    await pass(720_000);
    expect(states()).toEqual(['done']);
  });

  it('a connection that returns does not hurry a server that fails', async () => {
    await open();
    always(() => refused(500, 'internal_error'));
    await queue.enqueue([file('a')]);
    await pass();
    connection(false);
    connection(true);
    await pass();
    expect(mockFetch).toHaveBeenCalledTimes(1);
    // Nor does it start the growing waits over: 5 s, and then still 10 s.
    await pass(5_000);
    expect(mockFetch).toHaveBeenCalledTimes(2);
    await pass(5_000);
    expect(mockFetch).toHaveBeenCalledTimes(2);
    await pass(5_000);
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });

  it('tries at once when the user comes back to the app', async () => {
    await open();
    mockFetch.mockRejectedValueOnce(new TypeError('offline'));
    always(() => added(1));
    await queue.enqueue([file('a')]);
    await pass();
    queue.start();
    await pass();
    expect(states()).toEqual(['done']);
  });

  it('gives a slow upload time, then treats it as no connection', async () => {
    await open();
    mockFetch.mockImplementation(
      (_: string, { signal }: { signal: AbortSignal }) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener('abort', () => reject(new Error('aborted')));
        }),
    );
    await queue.enqueue([file('a')]);
    await pass(MINUTE);
    expect(states()).toEqual(['uploading']);
    await pass(MINUTE);
    expect(queue.readQueue().stoppedBy).toMatchObject({ code: 'network' });
  });

  it('stops, with its files, when the app is too old', async () => {
    await open();
    always(() => refused(426, 'app_update_required'));
    await queue.enqueue([file('a'), file('b')]);
    await pass(HOUR);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(states()).toEqual(['queued', 'queued']);
  });

  it('waits for the consent the API asks for, then sends the file again', async () => {
    await open();
    const { appGate } = jest.requireActual<typeof import('./appGate')>('./appGate');
    mockFetch.mockResolvedValueOnce(refused(403, 'consent_required'));
    always(() => added(1));
    await queue.enqueue([file('a')]);
    await pass();
    expect(appGate.read().consentRequired).toBe(true);
    expect(states()).toEqual(['uploading']);
    appGate.consentGiven();
    await pass();
    expect(states()).toEqual(['done']);
  });

  it('does not take the time spent on the consent for a lost connection', async () => {
    await open();
    const { appGate } = jest.requireActual<typeof import('./appGate')>('./appGate');
    mockFetch.mockResolvedValueOnce(refused(403, 'consent_required'));
    // Like the real one, it fails when it is called with a signal that was aborted.
    mockFetch.mockImplementation((_: string, { signal }: { signal: AbortSignal }) =>
      signal.aborted ? Promise.reject(new Error('aborted')) : Promise.resolve(added(1)),
    );
    await queue.enqueue([file('a')]);
    await pass(10 * MINUTE);
    appGate.consentGiven();
    await pass();
    expect(states()).toEqual(['done']);
    expect(mockFetch).toHaveBeenCalledTimes(2);
  });

  it('asks again while an earlier try of the same file is still being read (409)', async () => {
    await open();
    mockFetch
      .mockResolvedValueOnce(refused(409, 'upload_in_progress'))
      .mockResolvedValueOnce(answer(200, invoice(1, { duplicate: true })));
    await queue.enqueue([file('a')]);
    await pass(MINUTE);
    expect(states()).toEqual(['done']);
  });

  it('gives up on a 409 that stays', async () => {
    await open();
    mockFetch.mockImplementation(() => Promise.resolve(refused(409, 'upload_in_progress')));
    await queue.enqueue([file('a')]);
    await pass(5 * MINUTE);
    expect(items()[0]).toMatchObject({ state: 'failed', error: { code: 'upload_in_progress' } });
  });
});

describe('a server that fails', () => {
  const badGateway = () => new Response('<html>Bad gateway</html>', { status: 502 });
  const five = () => ['a', 'b', 'c', 'd', 'e'].map((name) => file(name));

  it('gets a file through a failure that passes', async () => {
    await open();
    mockFetch
      .mockResolvedValueOnce(badGateway())
      .mockResolvedValueOnce(refused(500, 'internal_error'));
    always(() => added(1));
    await queue.enqueue([file('a')]);
    await pass();
    expect(states()).toEqual(['queued']);
    expect(queue.readQueue().stoppedBy).toMatchObject({ status: 502 });
    await pass(MINUTE);
    expect(states()).toEqual(['done']);
    expect(queue.readQueue().stoppedBy).toBeNull();
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });

  it('gives a sleeping server the minutes it needs to wake up', async () => {
    await open();
    always(badGateway);
    await queue.enqueue([file('a')]);
    await pass(3 * MINUTE);
    expect(states()).toEqual(['queued']);
    always(() => added(1));
    await pass(MINUTE);
    expect(states()).toEqual(['done']);
  });

  it('fails a file that our own server fails on three times', async () => {
    await open();
    always(() => refused(500, 'internal_error'));
    await queue.enqueue([file('a')]);
    await pass(MINUTE);
    expect(states()).toEqual(['failed']);
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });

  it('an outage stops the queue after two files, and one press resumes everything', async () => {
    await open();
    always(badGateway);
    await queue.enqueue(five());
    await pass(HOUR);
    expect(mockFetch).toHaveBeenCalledTimes(16); // Eight tries for each of two files.
    expect(states()).toEqual(['failed', 'failed', 'queued', 'queued', 'queued']);
    expect(queue.readQueue().stoppedBy).toMatchObject({ status: 502 });
    expect(pdfs()).toHaveLength(5);

    always(() => added(1));
    queue.retryAll();
    await pass();
    expect(states()).toEqual(['done', 'done', 'done', 'done', 'done']);
  });

  it('fails one file alone when only that one breaks the server', async () => {
    await open();
    mockFetch.mockImplementation(() =>
      Promise.resolve(sent.at(-1)?.endsWith(' b') ? badGateway() : added(1)),
    );
    await queue.enqueue(five());
    await pass(HOUR);
    expect(states()).toEqual(['done', 'failed', 'done', 'done', 'done']);
    expect(queue.readQueue().stoppedBy).toBeNull();
  });

  it('is not stopped once every file has its answer', async () => {
    await open();
    always(badGateway);
    await queue.enqueue([file('a'), file('b')]);
    await pass(HOUR);
    expect(states()).toEqual(['failed', 'failed']);
    expect(queue.readQueue().stoppedBy).toBeNull();
  });
});

describe('files that fail', () => {
  it('a failed item keeps its error copy and can be retried', async () => {
    await open();
    for (let n = 0; n < 3; n += 1) mockFetch.mockResolvedValueOnce(refused(500, 'internal_error'));
    always(() => added(2));
    await queue.enqueue([file('a'), file('b')]);
    await pass(MINUTE);
    const [first] = items();
    expect(states()).toEqual(['failed', 'done']);
    expect(first?.error).toMatchObject({ code: 'internal_error', requestId: 'req-1' });

    expect(mockFetch).toHaveBeenCalledTimes(4);

    // The error is still there after a restart (which also sets the count of `fetch` back to 0).
    restart();
    await open();
    expect(items()[0]?.error).toMatchObject({ code: 'internal_error', requestId: 'req-1' });

    queue.retry(first?.id ?? '');
    queue.retry(first?.id ?? '');
    await pass();
    expect(states()).toEqual(['done', 'done']);
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });

  it.each([
    [413, 'file_too_large'],
    [415, 'not_a_pdf'],
  ])('a file refused with %i is not kept', async (status, code) => {
    await open();
    always(() => refused(status, code));
    await queue.enqueue([file('a')]);
    await pass();
    expect(items()[0]).toMatchObject({ state: 'failed', error: { code } });
    expect(pdfs()).toEqual([]);
    queue.retry(items()[0]?.id ?? '');
    expect(states()).toEqual(['failed']);
  });

  it.each([201, 200])(
    'an invoice the parser could not read (%i) is a failed file',
    async (status) => {
      await open();
      always(() =>
        answer(status, {
          ...invoice(1, { status: 'failed', error_code: 'password_protected_pdf', order_id: null }),
          duplicate: status === 200,
        }),
      );
      await queue.enqueue([file('a')]);
      await pass();
      expect(items()[0]).toMatchObject({
        state: 'failed',
        error: { code: 'password_protected_pdf' },
      });
    },
  );

  it('refuses what is not a PDF or too large before uploading, and goes on with the rest', async () => {
    await open();
    always(() => added(1));
    const large = `%PDF-${'x'.repeat(5 * 1024 * 1024)}`;
    await queue.enqueue([file('photo.pdf', 'JFIF'), file('big.pdf', large), file('ok.pdf')]);
    await pass();
    expect(items().map(({ error }) => error?.code)).toEqual([
      'not_a_pdf',
      'file_too_large',
      undefined,
    ]);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(pdfs()).toEqual([]);
  });

  it.each<[string, string, () => void]>([
    ['is gone', 'file_unavailable', () => disk.files.clear()],
    ['does not fit on the phone', 'storage_full', () => (disk.free = 3)],
    ['fills the phone while it is copied', 'storage_full', () => (disk.full = true)],
  ])('says so when a file %s', async (_, code, spoil) => {
    await open();
    const picked = file('a');
    spoil();
    if (disk.full) disk.free = 100;
    await queue.enqueue([picked]);
    expect(items()[0]).toMatchObject({ state: 'failed', error: { code } });
    expect(pdfs()).toEqual([]);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('a stored copy that has gone missing fails alone', async () => {
    await queue.enqueue([file('a'), file('b')]);
    disk.files.delete(pdfs()[0] ?? '');
    always(() => added(2));
    await open();
    expect(states()).toEqual(['failed', 'done']);
    expect(items()[0]?.error?.code).toBe('file_unavailable');
  });
});

describe('across restarts', () => {
  it('survives a restart: a queue reloaded from storage resumes from the first unfinished item', async () => {
    await open();
    mockFetch.mockResolvedValueOnce(added(1)).mockReturnValueOnce(new Promise(() => undefined));
    await queue.enqueue([file('a'), file('b'), file('c')]);
    await pass();
    expect(states()).toEqual(['done', 'uploading', 'queued']);

    restart(); // Killed in the middle of `b`.
    sent = [];
    mockFetch.mockReset().mockResolvedValueOnce(answer(200, invoice(2, { duplicate: true })));
    mockFetch.mockResolvedValueOnce(added(3));
    await open();
    expect(states()).toEqual(['done', 'done', 'done']);
    expect(sent).toEqual(['%PDF-1.7 b', '%PDF-1.7 c']);
    // `b` may have gone through before: only the server's times can tell (see batchResult).
    expect(items().map(({ unansweredSince }) => unansweredSince)).toEqual([null, NOW, null]);
  });

  it('starts empty from a record it cannot read, and leaves no file behind', async () => {
    await queue.enqueue([file('a')]);
    disk.put(`${FOLDER}queue.json`, '{"items": [');
    restart();
    await open();
    expect(items()).toEqual([]);
    expect(pdfs()).toEqual([]);
  });

  it('deletes what was abandoned for 24 hours', async () => {
    await queue.enqueue([file('a')]);
    restart();
    jest.setSystemTime(NOW + 24 * HOUR);
    await open();
    expect(items()).toEqual([]);
    expect(pdfs()).toEqual([]);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('deletes what was abandoned with nobody signed in', async () => {
    mockPhone.userId = null;
    await queue.enqueue([file('a')]);
    restart();
    queue.sweepQueue();
    expect(pdfs()).toHaveLength(1);
    jest.setSystemTime(NOW + 24 * HOUR);
    // The app is opened, or comes back; nobody signs in.
    queue.sweepQueue();
    expect(items()).toEqual([]);
    expect(pdfs()).toEqual([]);
  });

  it('sweeps up a copy that is on no list, but none in use', async () => {
    await open();
    mockFetch.mockReturnValue(new Promise(() => undefined));
    await queue.enqueue([file('sending')]);
    await pass();
    disk.put(`${FOLDER}left-behind.pdf`, '%PDF-');
    const copying = queue.enqueue([file('b')]);
    expect(pdfs()).toHaveLength(3);
    // A day later the first is still on its way, and the second has only just been copied.
    jest.setSystemTime(NOW + 24 * HOUR);
    queue.sweepQueue();
    expect(pdfs()).toHaveLength(2);
    await copying;
    expect(pdfs()).toHaveLength(2);
    expect(states()).toEqual(['uploading', 'queued']);
  });

  it('keeps no original name in a path', async () => {
    await queue.enqueue([file('Rahul Sharma.pdf')]);
    expect(pdfs()).toHaveLength(1);
    expect(pdfs()[0]).toMatch(/^file:\/\/document\/upload-queue\/[0-9a-f-]{36}\.pdf$/);
    expect(items()[0]?.name).toBe('Rahul Sharma.pdf');
  });
});

describe('deleting copies', () => {
  it("deletes each file's copy after done or cancel", async () => {
    await open();
    mockFetch.mockResolvedValueOnce(added(1)).mockReturnValue(new Promise(() => undefined));
    await queue.enqueue([file('a'), file('b'), file('c')]);
    await pass();
    expect(pdfs()).toHaveLength(2);

    const [, uploading, waiting] = items();
    queue.cancel(waiting?.id ?? '');
    queue.cancel(waiting?.id ?? '');
    expect(pdfs()).toHaveLength(1);
    const { signal } = mockFetch.mock.calls[1]?.[1] as { signal: AbortSignal };
    queue.cancel(uploading?.id ?? '');
    expect(signal.aborted).toBe(true);
    expect(pdfs()).toEqual([]);
    expect(states()).toEqual(['done']);
  });

  it('an answer to a cancelled file changes nothing, and the next one goes on', async () => {
    await open();
    let release = (_: Response) => undefined as void;
    mockFetch.mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
    always(() => added(2));
    await queue.enqueue([file('a'), file('b')]);
    await pass();
    queue.cancel(items()[0]?.id ?? '');
    release(added(1));
    await pass();
    expect(items().map(({ orderId }) => orderId)).toEqual(['order-2']);
  });
});

describe('whose files they are', () => {
  it('gives files from before the sign-in to the next user who signs in', async () => {
    mockPhone.userId = null;
    await queue.enqueue([file('a')]);
    restart();
    always(() => added(1));
    await open('user-b');
    expect(states()).toEqual(['done']);
    expect(
      (mockFetch.mock.calls[0]?.[1] as { headers: Headers }).headers.get('Authorization'),
    ).toBe('Bearer token-user-b');
  });

  it('deletes the queue and its files on sign-out', async () => {
    await open();
    mockFetch.mockReturnValue(new Promise(() => undefined));
    await queue.enqueue([file('a'), file('b')]);
    await pass();
    const { signal } = mockFetch.mock.calls[0]?.[1] as { signal: AbortSignal };
    queue.releaseQueue();
    expect(signal.aborted).toBe(true);
    expect(items()).toEqual([]);
    expect(pdfs()).toEqual([]);

    mockFetch.mockClear();
    await open('user-b');
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('never uploads a file under another account', async () => {
    await open();
    mockFetch.mockRejectedValue(new TypeError('offline'));
    await queue.enqueue([file('of-a')]);
    await pass();
    // The session of A ends by itself; B shares a file, then signs in.
    queue.suspendQueue();
    mockPhone.userId = null;
    await queue.enqueue([file('of-b')]);
    mockFetch.mockReset();
    always(() => added(1));
    sent = [];
    await open('user-b');
    expect(sent).toEqual(['%PDF-1.7 of-b']);
    expect(items().map(({ name }) => name)).toEqual(['of-b']);
    expect(pdfs()).toEqual([]);
  });

  it('drops the rest of a batch, and what is copied of it, when its user has gone', async () => {
    queue.claimQueue('user-a');
    const adding = queue.enqueue([file('a'), file('b'), file('c')]);
    for (let turn = 0; turn < 100 && items().length === 0; turn += 1) await Promise.resolve();
    expect(items()).toHaveLength(1);
    queue.releaseQueue();
    queue.claimQueue('user-b');
    expect(await adding).toEqual([]);
    expect(items()).toEqual([]);
    expect(pdfs()).toEqual([]);
    expect(queue.readQueue().adding).toBe(false);
  });

  it('sends nothing while the session on the phone is not the owner’s', async () => {
    queue.claimQueue('user-a');
    await queue.enqueue([file('a')]);
    mockPhone.userId = 'user-b';
    queue.start();
    await pass();
    expect(mockFetch).not.toHaveBeenCalled();
    expect(states()).toEqual(['queued']);
  });
});

describe('batches', () => {
  it('hands over what is finished once, and keeps what failed', async () => {
    await open();
    always(() => added(1));
    await queue.enqueue([file('a'), file('b', 'no')]);
    await pass();
    queue.finishBatch();
    expect(queue.readQueue().lastBatch).toMatchObject({
      done: [{ name: 'a' }],
      failed: [{ name: 'b' }],
    });
    expect(states()).toEqual(['failed']);
    // The next pick starts a new list: what cannot be tried again goes.
    await queue.enqueue([file('c')]);
    expect(items().map(({ name }) => name)).toEqual(['c']);
  });

  it('keeps what is done and not summed up yet when more is added', async () => {
    await open();
    always(() => added(1));
    await queue.enqueue([file('a'), file('b', 'no')]);
    await pass();
    await queue.enqueue([file('c')]);
    await pass();
    expect(states()).toEqual(['done', 'failed', 'done']);
  });

  it('is not finished while files are still being copied', async () => {
    await open();
    always(() => added(1));
    const copying = queue.enqueue([file('a')]);
    expect(queue.isFinished(queue.readQueue())).toBe(false);
    await copying;
    await pass();
    expect(queue.isFinished(queue.readQueue())).toBe(true);
  });
});
