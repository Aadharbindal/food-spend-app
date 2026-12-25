import AsyncStorage from '@react-native-async-storage/async-storage';

import type * as FakeFiles from './testing/fakeFiles';
import type * as Intake from './shareIntake';
import type * as Queue from './uploadQueue';

const mockFiles = jest.requireActual<typeof FakeFiles>('./testing/fakeFiles');
const { disk } = mockFiles;
jest.mock('expo-file-system', () => mockFiles.fileSystemModule);

/** What Android handed over last, as expo-sharing keeps it until it is cleared. */
const mockShare = { payloads: [] as { value: string; mimeType: string; content: string }[] };
const SHARE_CACHE = 'file://cache/expo-sharing/';
const mockSharing = {
  getSharedPayloads: jest.fn(() =>
    mockShare.payloads.map(({ value, mimeType }) => ({ value, mimeType, shareType: 'file' })),
  ),
  getResolvedSharedPayloadsAsync: jest.fn(),
  clearSharedPayloads: jest.fn(),
};
jest.mock('expo-sharing', () => mockSharing);
/** Node's own; its types are not part of the app. */
const { createHash } = jest.requireActual<{
  createHash(name: string): { update(data: Uint8Array): { digest(): Uint8Array } };
}>('node:crypto');
const mockSha256 = (data: Uint8Array) =>
  Promise.resolve(Uint8Array.from(createHash('sha256').update(data).digest()).buffer);
jest.mock('expo-crypto', () => ({
  randomUUID: () => crypto.randomUUID(),
  digest: (_: string, data: Uint8Array) => mockSha256(data),
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
}));
jest.mock('@react-native-async-storage/async-storage', () =>
  jest.requireActual('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);
jest.mock('./supabase', () => ({ supabase: {}, storedUserId: () => Promise.resolve(null) }));

let intake: typeof Intake;
let queue: typeof Queue;
/** The app starts again; what is on the phone stays. */
function restart(): void {
  jest.resetModules();
  // The same storage for both, as on a phone.
  jest.doMock('@react-native-async-storage/async-storage', () => AsyncStorage);
  intake = jest.requireActual<typeof Intake>('./shareIntake');
  queue = jest.requireActual<typeof Queue>('./uploadQueue');
}

const pdf = (name: string, mimeType = 'application/pdf', content = `%PDF-1.7 ${name}`) => ({
  value: `content://files/${name}`,
  mimeType,
  content,
});
const share = (...payloads: (typeof mockShare)['payloads']) => {
  mockShare.payloads = payloads;
};
const names = () => queue.readQueue().items.map(({ name }) => name);
const errors = () => queue.readQueue().items.map(({ error }) => error?.code);
const pdfs = () =>
  disk.under('file://document/upload-queue/').filter((uri) => uri.endsWith('.pdf'));

beforeEach(async () => {
  await AsyncStorage.clear();
  disk.reset();
  share();
  mockSharing.getResolvedSharedPayloadsAsync.mockReset().mockImplementation(() =>
    Promise.resolve(
      mockShare.payloads.map(({ value, mimeType, content }, index) => {
        const originalName = value.slice(value.lastIndexOf('/') + 1);
        const contentUri = disk.put(`${SHARE_CACHE}${index}/${originalName}`, content);
        return { value, mimeType, shareType: 'file', contentUri, originalName };
      }),
    ),
  );
  mockSharing.clearSharedPayloads.mockReset().mockImplementation(() => {
    share();
    disk.under(SHARE_CACHE).forEach((uri) => disk.files.delete(uri));
  });
  restart();
});

it('accepts application/pdf and octet-stream with %PDF- magic', async () => {
  share(pdf('a.pdf'), pdf('b', 'application/octet-stream'));
  await intake.takeShare();
  expect(names()).toEqual(['a.pdf', 'b']);
  expect(errors()).toEqual([undefined, undefined]);
  expect(pdfs()).toHaveLength(2);
  expect(intake.readShareNews()).toEqual({ added: 2, skipped: 0 });
  // Its own copies are in the queue: none is left in the cache.
  expect(disk.under(SHARE_CACHE)).toEqual([]);
});

it('accepts several files in one share', async () => {
  share(pdf('a.pdf'), pdf('b.pdf'), pdf('c.pdf'));
  await intake.takeShare();
  expect(names()).toEqual(['a.pdf', 'b.pdf', 'c.pdf']);
});

it('rejects a shared file without the %PDF- magic and deletes its cache copy', async () => {
  share(pdf('photo.pdf', 'application/octet-stream', 'JFIF'));
  await intake.takeShare();
  expect(errors()).toEqual(['not_a_pdf']);
  expect(pdfs()).toEqual([]);
  expect(disk.under(SHARE_CACHE)).toEqual([]);
});

it('clears the cache after a copy that failed', async () => {
  share(pdf('a.pdf'));
  disk.full = true;
  await intake.takeShare();
  expect(errors()).toEqual(['file_unavailable']);
  expect(disk.under(SHARE_CACHE)).toEqual([]);
});

it.each([
  ['only text', () => Promise.resolve([{ contentUri: null, originalName: null }])],
  ['a web page', () => Promise.resolve([{ contentUri: 'https://x.in', originalName: 'x' }])],
  ['something it does not know', () => Promise.resolve('?')],
  ['nothing that can be read', () => Promise.reject(new Error('no'))],
])('says there was no file in a share of %s, and clears it', async (_, resolved) => {
  share(pdf('a.pdf'));
  mockSharing.getResolvedSharedPayloadsAsync.mockImplementation(resolved);
  await intake.takeShare();
  expect(names()).toEqual([]);
  expect(intake.readShareNews()).toEqual({ added: 0, skipped: 0 });
  expect(mockSharing.clearSharedPayloads).toHaveBeenCalled();
});

it('does nothing without a share, or on a build that cannot receive one', async () => {
  await intake.takeShare();
  mockSharing.getSharedPayloads.mockImplementationOnce(() => {
    throw new Error('not in this build');
  });
  await intake.takeShare();
  expect(names()).toEqual([]);
  expect(intake.readShareNews()).toBeNull();
});

describe('one share is taken once', () => {
  it('when it is asked for twice at the same time, and on each return to the app', async () => {
    share(pdf('a.pdf'));
    await Promise.all([intake.takeShare(), intake.takeShare()]);
    await intake.takeShare();
    expect(names()).toEqual(['a.pdf']);
  });

  it('when Android hands it over again after a restart, and says so', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    restart();
    // The activity is made again from the intent it was first opened with.
    share(pdf('a.pdf'));
    await intake.takeShare();
    queue.claimQueue('user-a');
    expect(names()).toEqual(['a.pdf']);
    expect(intake.readShareNews()).toEqual({ added: 0, skipped: 1 });
    expect(mockShare.payloads).toEqual([]);
  });

  it.each([
    ['the same user', false],
    ['another user', true],
  ])('when it is an older one that comes back, to %s', async (_, changed) => {
    queue.claimQueue('user-a');
    share(pdf('x.pdf'));
    await intake.takeShare();
    share(pdf('y.pdf'));
    intake.expectNewShare();
    await intake.takeShare();
    if (changed) queue.releaseQueue();
    const before = changed ? [] : names();

    restart(); // Android closed the app; the first intent is what it opens it with again.
    queue.claimQueue(changed ? 'user-b' : 'user-a');
    share(pdf('x.pdf'));
    await intake.takeShare();
    expect(names()).toEqual(before);
    expect(intake.readShareNews()).toEqual({ added: 0, skipped: 1 });
  });

  it('when its files can no longer be read', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    restart();
    share(pdf('a.pdf'));
    // expo-sharing names a copy it could not make.
    mockSharing.getResolvedSharedPayloadsAsync.mockResolvedValueOnce([
      { contentUri: `${SHARE_CACHE}0/a.pdf`, originalName: 'a.pdf' },
    ]);
    await intake.takeShare();
    queue.claimQueue('user-a');
    expect(names()).toEqual(['a.pdf']);
    expect(intake.readShareNews()).toEqual({ added: 0, skipped: 1 });
  });

  it('but another invoice at the same address is taken', async () => {
    share(pdf('invoice.pdf'));
    await intake.takeShare();
    restart();
    share(pdf('invoice.pdf', 'application/pdf', '%PDF-1.7 the next order'));
    await intake.takeShare();
    expect(names()).toEqual(['invoice.pdf', 'invoice.pdf']);
    expect(intake.readShareNews()).toEqual({ added: 1, skipped: 0 });
  });

  it('and of several files only the ones it knows are left out', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    restart();
    share(pdf('a.pdf'), pdf('b.pdf'));
    await intake.takeShare();
    expect(names()).toEqual(['a.pdf', 'b.pdf']);
    expect(intake.readShareNews()).toEqual({ added: 1, skipped: 1 });
  });

  it('but the same file shared anew while the app is running is taken', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    share(pdf('a.pdf'));
    intake.expectNewShare();
    await intake.takeShare();
    expect(names()).toEqual(['a.pdf', 'a.pdf']);
  });

  it('and one that arrives while another is being taken is not lost', async () => {
    share(pdf('a.pdf'));
    const first = intake.takeShare();
    share(pdf('b.pdf'));
    await first;
    expect(names()).toEqual(['a.pdf', 'b.pdf']);
  });
});

it('keeps a share from before the sign-in for whoever signs in', async () => {
  share(pdf('a.pdf'));
  await intake.takeShare();
  restart();
  queue.claimQueue('user-b');
  expect(queue.readQueue().items).toMatchObject([{ name: 'a.pdf', owner: 'user-b' }]);
});

it('remembers hashes and nothing else, and not without end', async () => {
  const old = Array.from({ length: 500 }, (_, n) => `old-${n}`);
  share(pdf('Rahul.pdf'));
  await intake.takeShare();
  const [hash] = JSON.parse((await AsyncStorage.getItem('shared-files')) ?? '[]') as string[];
  expect(hash).toMatch(/^[0-9a-f]{64}$/);

  await AsyncStorage.setItem('shared-files', JSON.stringify(old));
  share(pdf('Rahul.pdf'));
  await intake.takeShare();
  // The oldest one made room.
  expect(JSON.parse((await AsyncStorage.getItem('shared-files')) ?? '[]')).toEqual([
    ...old.slice(1),
    hash,
  ]);
});

it.each([
  ['the same user', 'user-a'],
  ['another user', 'user-b'],
])('takes none of a hundred files again after a later share, for %s', async (_, next) => {
  const many = Array.from({ length: 100 }, (_file, n) => pdf(`${n}.pdf`));
  queue.claimQueue('user-a');
  share(...many);
  await intake.takeShare();
  share(pdf('later.pdf'));
  intake.expectNewShare();
  await intake.takeShare();
  expect(names()).toHaveLength(101);
  queue.releaseQueue(); // Signed out, so whatever is on the list below was taken again.

  restart();
  queue.claimQueue(next);
  share(...many);
  await intake.takeShare();
  expect(names()).toEqual([]);
  expect(intake.readShareNews()).toEqual({ added: 0, skipped: 100 });
});

it('takes a share when its list of hashes cannot be read', async () => {
  await AsyncStorage.setItem('shared-files', '{');
  share(pdf('a.pdf'));
  await intake.takeShare();
  expect(names()).toEqual(['a.pdf']);
});

it('empties the cache of a share that was cut off, though none is waiting', async () => {
  disk.put(`${SHARE_CACHE}0/Rahul.pdf`, '%PDF-');
  await intake.takeShare();
  expect(disk.under(SHARE_CACHE)).toEqual([]);
});

it('leaves the cache alone while a share is being copied', async () => {
  share(pdf('a.pdf'));
  const taking = intake.takeShare();
  void intake.takeShare(); // The user comes back to the app meanwhile.
  expect(mockSharing.clearSharedPayloads).not.toHaveBeenCalled();
  await taking;
  expect(errors()).toEqual([undefined]);
});

it('knows the link Android opens the app with for a share', () => {
  expect(intake.isShareLink('thaali://expo-sharing')).toBe(true);
  expect(intake.isShareLink('thaali://expo-sharing?x=1')).toBe(true);
  expect(intake.isShareLink('/order/1')).toBe(false);
  expect(intake.isShareLink('thaali://order?from=thaali://expo-sharing')).toBe(false);
});
