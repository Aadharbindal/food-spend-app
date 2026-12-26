import { createDownloadResumable } from 'expo-file-system/legacy';

import { downloadTo } from './download';
import { disk } from './testing/fakeFiles';

jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('./testing/fakeFiles')>('./testing/fakeFiles')
      .fileSystemModule,
);
const mockDownload = jest.fn();
const mockCancel = jest.fn(() => Promise.resolve());
jest.mock('expo-file-system/legacy', () => ({
  createDownloadResumable: jest.fn(() => ({
    downloadAsync: () => mockDownload(),
    cancelAsync: () => mockCancel(),
  })),
}));

const FILE = 'file://cache/data-export/a/spendish-data.json';
const URL = 'http://127.0.0.1/v1/me/export';
const send = (signal = new AbortController().signal) =>
  downloadTo(FILE)(URL, { headers: new Headers({ Authorization: 'Bearer token-1' }), signal });

beforeEach(() => {
  disk.reset();
  mockDownload.mockReset().mockResolvedValue({ uri: FILE, status: 200, headers: {} });
  mockCancel.mockClear();
});

it('streams to the file with the request’s headers, and gives no body', async () => {
  const response = await send();
  expect(createDownloadResumable).toHaveBeenCalledWith(URL, FILE, {
    headers: { authorization: 'Bearer token-1' },
  });
  expect(response.ok).toBe(true);
  expect(await response.text()).toBe('');
});

it('gives a failure’s status, headers and body', async () => {
  disk.put(FILE, '{"error":{}}');
  mockDownload.mockResolvedValue({ uri: FILE, status: 429, headers: { 'Retry-After': '60' } });
  const response = await send();
  expect(response.status).toBe(429);
  expect(response.headers.get('Retry-After')).toBe('60');
  expect(await response.text()).toBe('{"error":{}}');
});

it('stops the download when the request is aborted, and starts none after that', async () => {
  const controller = new AbortController();
  mockDownload.mockImplementation(async () => {
    controller.abort();
    return undefined;
  });
  await expect(send(controller.signal)).rejects.toThrow('cancelled');
  expect(mockCancel).toHaveBeenCalledTimes(1);

  await expect(send(controller.signal)).rejects.toThrow('cancelled');
  expect(mockDownload).toHaveBeenCalledTimes(1);
});

it('tells a full phone from a lost connection', async () => {
  mockDownload.mockRejectedValueOnce(new Error('write failed: ENOSPC (No space left on device)'));
  await expect(send()).rejects.toMatchObject({ code: 'storage_full' });
  const lost = new Error('unexpected end of stream');
  mockDownload.mockRejectedValueOnce(lost);
  await expect(send()).rejects.toBe(lost);
});
