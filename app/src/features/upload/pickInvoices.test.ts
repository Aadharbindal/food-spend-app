/** The picker with the real queue behind it: whose files are they after a long choice? */
import { act, renderHook } from '@testing-library/react-native';
import { getDocumentAsync, type DocumentPickerResult } from 'expo-document-picker';

import { disk } from '@/lib/testing/fakeFiles';
import { claimQueue, readQueue, releaseQueue, suspendQueue } from '@/lib/uploadQueue';

import { usePicker } from './pickInvoices';

jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);
jest.mock('expo-crypto', () => ({ randomUUID: () => crypto.randomUUID() }));
jest.mock('expo-document-picker', () => ({ getDocumentAsync: jest.fn() }));
jest.mock('@/lib/supabase', () => ({ supabase: {}, storedUserId: () => Promise.resolve(null) }));

const picker = jest.mocked(getDocumentAsync);

/** Opens the picker, does `meanwhile` behind it, then chooses a PDF. */
async function pickWhile(meanwhile: () => void): Promise<void> {
  let choose = (_: DocumentPickerResult) => undefined as void;
  picker.mockImplementation(() => new Promise((resolve) => (choose = resolve)));
  const { result } = await renderHook(() => usePicker());
  await act(() => result.current.pick());
  meanwhile();
  const uri = disk.put('file://picked/a.pdf', '%PDF-1.7 a');
  await act(async () => {
    choose({ canceled: false, assets: [{ uri, name: 'a.pdf', lastModified: 0 }] });
    for (let turn = 0; turn < 20; turn += 1) await Promise.resolve();
  });
}
const owners = () => readQueue().items.map(({ owner }) => owner);
const pdfs = () => disk.under('file://document/').filter((uri) => uri.endsWith('.pdf'));

beforeEach(() => {
  releaseQueue();
  disk.reset();
  claimQueue('user-a');
});

it('adds the files for the user who opened it', async () => {
  await pickWhile(() => undefined);
  expect(owners()).toEqual(['user-a']);
});

it.each<[string, () => void]>([
  [
    'another user has signed in',
    () => {
      releaseQueue();
      claimQueue('user-b');
    },
  ],
  ['another user has taken over', () => claimQueue('user-b')],
  ['the user has signed out', () => releaseQueue()],
  [
    'the same user has signed out and in again',
    () => {
      releaseQueue();
      claimQueue('user-a');
    },
  ],
])('keeps nothing when %s behind it', async (_, meanwhile) => {
  await pickWhile(meanwhile);
  expect(owners()).toEqual([]);
  expect(pdfs()).toEqual([]);
});

it('keeps them for the same user when the session ended by itself behind it', async () => {
  await pickWhile(() => suspendQueue());
  expect(owners()).toEqual(['user-a']);
  claimQueue('user-b');
  expect(owners()).toEqual([]);
  expect(pdfs()).toEqual([]);
});
