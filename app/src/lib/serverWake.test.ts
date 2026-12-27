import { act, renderHook } from '@testing-library/react-native';

import {
  ASK_AGAIN_MS,
  AWAKE_FOR_MS,
  GIVE_UP_AFTER_MS,
  SLOW_AFTER_MS,
  useServerStarting,
  wakeServer,
} from './serverWake';

const fetchMock = jest.fn<Promise<Response>, [string, RequestInit]>();
globalThis.fetch = fetchMock as unknown as typeof fetch;

let answer: (status: number) => Promise<void>;
let fail: () => Promise<void>;
/** Each test starts a day after the one before, when no earlier answer counts any more. */
let today = Date.parse('2026-12-27T12:00:00Z');

beforeEach(() => {
  today += 24 * 60 * 60_000;
  jest.useFakeTimers({ now: today });
  fetchMock.mockReset();
  fetchMock.mockImplementation(
    () =>
      new Promise((resolve, reject) => {
        answer = (status) => act(async () => resolve({ status } as Response));
        fail = () => act(async () => reject(new TypeError('Network request failed')));
      }),
  );
});
afterEach(async () => {
  await fail(); // ends a request that the test left open
  jest.useRealTimers();
});

const pass = (ms: number) => act(() => jest.advanceTimersByTimeAsync(ms));

it('asks for a sign of life once, with the app version', async () => {
  wakeServer();
  wakeServer();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0] ?? [];
  expect(url).toMatch(/\/v1\/health$/);
  expect(new Headers(init?.headers).get('X-App-Version')).toMatch(/^\d+\.\d+\.\d+$/);
  await answer(200);
});

it('does not ask again within ten minutes of an answer', async () => {
  wakeServer();
  await answer(200);
  await pass(AWAKE_FOR_MS - 1);
  wakeServer();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await pass(1);
  wakeServer();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it('asks again after a server that cannot be reached', async () => {
  wakeServer();
  await fail();
  wakeServer();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it('goes on asking while the host says that the server is not up, and says it is starting', async () => {
  const { result } = await renderHook(() => useServerStarting());
  wakeServer();
  await answer(502);
  wakeServer(); // it is already being woken
  await pass(ASK_AGAIN_MS - 1);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(result.current).toBe(true);
  await pass(1);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  await answer(200);
  expect(result.current).toBe(false);
  wakeServer();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it('gives up on a server that does not come up', async () => {
  const { result } = await renderHook(() => useServerStarting());
  fetchMock.mockResolvedValue({ status: 502 } as Response);
  wakeServer();
  await pass(GIVE_UP_AFTER_MS);
  expect(result.current).toBe(false);
  const asked = fetchMock.mock.calls.length;
  await pass(GIVE_UP_AFTER_MS);
  expect(fetchMock).toHaveBeenCalledTimes(asked);
});

it('says the server is starting only while it takes long', async () => {
  const { result } = await renderHook(() => useServerStarting());
  wakeServer();
  await pass(SLOW_AFTER_MS - 1);
  expect(result.current).toBe(false);
  await pass(1);
  expect(result.current).toBe(true);
  await answer(200);
  expect(result.current).toBe(false);
});

it('is quiet when the server answers quickly', async () => {
  const { result } = await renderHook(() => useServerStarting());
  wakeServer();
  await answer(200);
  await pass(SLOW_AFTER_MS);
  expect(result.current).toBe(false);
});

it('stops saying so when the server cannot be reached', async () => {
  const { result } = await renderHook(() => useServerStarting());
  wakeServer();
  await pass(SLOW_AFTER_MS);
  await fail();
  expect(result.current).toBe(false);
});
