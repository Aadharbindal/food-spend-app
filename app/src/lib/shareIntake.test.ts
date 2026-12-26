import AsyncStorage from '@react-native-async-storage/async-storage';

import type * as FakeFiles from './testing/fakeFiles';
import { gate, settlePromises, type Gate } from './testing/gate';
import { news } from './testing/news';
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
/** While set, no file is read to its end. */
const mockHashing = { waits: null as Promise<void> | null };
jest.mock('expo-crypto', () => ({
  randomUUID: () => crypto.randomUUID(),
  digest: async (_: string, data: Uint8Array) => {
    await mockHashing.waits;
    return mockSha256(data);
  },
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
}));
jest.mock('@react-native-async-storage/async-storage', () =>
  jest.requireActual('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);
/** Whose session is on the phone, restored or not. */
const mockPhone = { userId: null as string | null };
jest.mock('./supabase', () => ({
  supabase: {},
  storedUserId: () => Promise.resolve(mockPhone.userId),
}));

type Unsaved = { hash: string; userId: string };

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
/** The user's session is on the phone and restored. */
const signIn = (userId: string) => {
  mockPhone.userId = userId;
  queue.claimQueue(userId);
  intake.claimShares(userId);
};
const names = () => queue.readQueue().items.map(({ name }) => name);
const errors = () => queue.readQueue().items.map(({ error }) => error?.code);
const pdfs = () =>
  disk.under('file://document/upload-queue/').filter((uri) => uri.endsWith('.pdf'));

/** What expo-sharing makes of the share: a copy of each file in its cache. */
const resolved = () =>
  mockShare.payloads.map(({ value, mimeType, content }, index) => {
    const originalName = value.slice(value.lastIndexOf('/') + 1);
    const contentUri = disk.put(`${SHARE_CACHE}${index}/${originalName}`, content);
    return { value, mimeType, shareType: 'file', contentUri, originalName };
  });

beforeEach(async () => {
  mockHashing.waits = null;
  mockPhone.userId = null;
  await AsyncStorage.clear();
  disk.reset();
  share();
  mockSharing.getResolvedSharedPayloadsAsync
    .mockReset()
    .mockImplementation(() => Promise.resolve(resolved()));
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
  expect(intake.readShareNews()).toEqual(news({ added: 2 }));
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
  expect(intake.readShareNews()).toEqual(news({ unusable: 1 }));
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
    mockPhone.userId = 'user-a';
    // The activity is made again from the intent it was first opened with.
    share(pdf('a.pdf'));
    await intake.takeShare();
    signIn('user-a');
    expect(names()).toEqual(['a.pdf']);
    expect(intake.readShareNews()).toEqual(news({ known: 1 }));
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
    signIn(changed ? 'user-b' : 'user-a');
    share(pdf('x.pdf'));
    await intake.takeShare();
    expect(names()).toEqual(before);
    expect(intake.readShareNews()).toEqual(news({ known: 1 }));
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
    expect(intake.readShareNews()).toEqual(news({ unreadable: 1 }));
  });

  it.each([
    ['not announced', false, news({ unreadable: 2 })],
    ['announced as new', true, news({ unusable: 1 })],
  ])('when nothing of it can be read any more, %s', async (_, isNew, told) => {
    share(pdf('a.pdf'), pdf('b.pdf'));
    await intake.takeShare();
    restart();
    share(pdf('a.pdf'), pdf('b.pdf'));
    if (isNew) intake.expectNewShare();
    mockSharing.getResolvedSharedPayloadsAsync.mockRejectedValueOnce(new Error('gone'));
    await intake.takeShare();
    expect(names()).toEqual([]);
    expect(intake.readShareNews()).toEqual(told);
    expect(mockShare.payloads).toEqual([]);
  });

  it('but another invoice at the same address is taken', async () => {
    share(pdf('invoice.pdf'));
    await intake.takeShare();
    restart();
    share(pdf('invoice.pdf', 'application/pdf', '%PDF-1.7 the next order'));
    await intake.takeShare();
    expect(names()).toEqual(['invoice.pdf', 'invoice.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 1 }));
  });

  it('and of several files only the ones it knows are left out', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    restart();
    signIn('user-a');
    share(pdf('a.pdf'), pdf('b.pdf'));
    await intake.takeShare();
    expect(names()).toEqual(['a.pdf', 'b.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 1, known: 1 }));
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

describe('an old share that Android hands over by itself', () => {
  /** user-a's invoice is in; then Android closes the app and opens it with the same share. */
  async function handOverAgain(stored: string | null): Promise<void> {
    signIn('user-a');
    share(pdf('a.pdf'));
    await intake.takeShare();
    if (stored === null) queue.releaseQueue();
    restart();
    mockPhone.userId = stored;
    share(pdf('a.pdf'));
    await intake.takeShare();
  }

  it('is told to the user it was stored for, once their session is restored', async () => {
    await handOverAgain('user-a');
    expect(intake.readShareNews()).toBeNull();
    const listener = jest.fn();
    intake.subscribeShareNews(listener);
    signIn('user-a');
    expect(listener).toHaveBeenCalled();
    expect(intake.readShareNews()).toEqual(news({ known: 1 }));
    // The same object each time, or React would render without end.
    expect(intake.readShareNews()).toBe(intake.readShareNews());
  });

  it('is not told to somebody else who signs in instead', async () => {
    await handOverAgain('user-a');
    signIn('user-b');
    expect(intake.readShareNews()).toBeNull();
  });

  it('is not told to the next user after a sign-out', async () => {
    await handOverAgain('user-a');
    signIn('user-a');
    queue.releaseQueue();
    signIn('user-b');
    expect(intake.readShareNews()).toBeNull();
  });

  it.each(['user-a', 'user-b'])('is told to nobody when nobody was stored (%s)', async (next) => {
    await handOverAgain(null);
    signIn(next);
    expect(names()).toEqual([]);
    expect(intake.readShareNews()).toBeNull();
  });

  it('does not keep what else came in from the user who signs in', async () => {
    await handOverAgain('user-a');
    share(pdf('b.pdf'));
    intake.expectNewShare();
    await intake.takeShare();
    signIn('user-b');
    expect(intake.readShareNews()).toEqual(news({ added: 1 }));
  });
});

it('forgets what was told, and keeps what came in since', async () => {
  share(pdf('a.pdf'));
  await intake.takeShare();
  const told = intake.readShareNews();
  share(pdf('b.pdf'));
  await intake.takeShare();
  intake.forgetShareNews(told);
  expect(intake.readShareNews()).toEqual(news({ added: 1 }));
  intake.forgetShareNews(intake.readShareNews());
  expect(intake.readShareNews()).toBeNull();
  intake.forgetShareNews(told);
  expect(intake.readShareNews()).toBeNull();
});

describe('the user changes while a share is being taken', () => {
  /** Each holds one step open. */
  const steps: [string, (held: Gate) => void][] = [
    [
      'expo-sharing copies it',
      ({ shut }) =>
        mockSharing.getResolvedSharedPayloadsAsync.mockImplementationOnce(() => {
          const payloads = resolved();
          return shut.then(() => payloads);
        }),
    ],
    ['its files are read', ({ shut }) => (mockHashing.waits = shut)],
    ['its files are copied into the queue', ({ shut }) => (disk.copyWaits = shut)],
  ];
  const nextUser = (userId: string) => () => {
    queue.releaseQueue();
    queue.claimQueue(userId);
  };
  const changes: [string, () => void][] = [
    ['another user signs in', nextUser('user-b')],
    ['another user takes over', () => queue.claimQueue('user-b')],
    ['the user signs out', () => queue.releaseQueue()],
    ['the same user signs out and in again', nextUser('user-a')],
  ];

  async function takeWhile(hold: (held: Gate) => void, meanwhile: () => void): Promise<void> {
    const held = gate();
    hold(held);
    share(pdf('a.pdf'), pdf('b.pdf'));
    const taking = intake.takeShare();
    await settlePromises();
    meanwhile();
    held.open();
    await taking;
  }

  describe.each(steps)('while %s', (_step, hold) => {
    it.each(changes)('keeps nothing when %s', async (_, meanwhile) => {
      queue.claimQueue('user-a');
      await takeWhile(hold, meanwhile);
      expect(names()).toEqual([]);
      expect(pdfs()).toEqual([]);
      expect(disk.under(SHARE_CACHE)).toEqual([]);
      expect(intake.readShareNews()).toBeNull();

      // Android can still hand it over again: not to the next user either.
      restart();
      queue.claimQueue('user-b');
      share(pdf('a.pdf'), pdf('b.pdf'));
      await intake.takeShare();
      expect(names()).toEqual([]);
    });

    it('keeps nothing when somebody has signed in and out again', async () => {
      await takeWhile(hold, () => {
        queue.claimQueue('user-a');
        nextUser('user-b')();
      });
      expect(names()).toEqual([]);
      expect(pdfs()).toEqual([]);
    });

    it('gives it to the first user who signs in, as on a cold start', async () => {
      await takeWhile(hold, () => queue.claimQueue('user-a'));
      expect(queue.readQueue().items).toMatchObject([
        { name: 'a.pdf', owner: 'user-a' },
        { name: 'b.pdf', owner: 'user-a' },
      ]);
      expect(pdfs()).toHaveLength(2);
      expect(intake.readShareNews()).toMatchObject({ added: 2 });
    });

    it('keeps it for the user whose session turns out to have ended', async () => {
      await takeWhile(hold, () => {
        queue.claimQueue('user-a');
        queue.suspendQueue();
      });
      expect(queue.readQueue().items).toMatchObject([{ owner: 'user-a' }, { owner: 'user-a' }]);
      queue.claimQueue('user-b');
      expect(names()).toEqual([]);
      expect(intake.readShareNews()).toBeNull();
    });
  });

  it('nor keeps a second share that came in before the change', async () => {
    queue.claimQueue('user-a');
    const held = gate();
    mockHashing.waits = held.shut;
    share(pdf('a.pdf'));
    const taking = intake.takeShare();
    await settlePromises();
    share(pdf('b.pdf'));
    intake.expectNewShare();
    nextUser('user-b')();
    held.open();
    await taking;
    expect(names()).toEqual([]);
    expect(pdfs()).toEqual([]);
    expect(mockShare.payloads).toEqual([]);
  });

  it('but keeps one that the next user shares, also of the same file', async () => {
    queue.claimQueue('user-a');
    const held = gate();
    mockHashing.waits = held.shut;
    share(pdf('a.pdf'));
    const taking = intake.takeShare();
    await settlePromises();
    nextUser('user-b')();
    share(pdf('a.pdf'));
    intake.expectNewShare();
    held.open();
    await taking;
    expect(queue.readQueue().items).toMatchObject([{ name: 'a.pdf', owner: 'user-b' }]);
    expect(intake.readShareNews()).toEqual(news({ added: 1 }));
  });
});

describe('a share that comes in while another is being taken', () => {
  async function shareDuring(second: ReturnType<typeof pdf>): Promise<void> {
    const taking = intake.takeShare();
    await settlePromises(0);
    share(second);
    intake.expectNewShare();
    void intake.takeShare();
    await taking;
  }

  it('is taken when it has the same address and other content', async () => {
    share(pdf('invoice.pdf'));
    await shareDuring(pdf('invoice.pdf', 'application/pdf', '%PDF-1.7 the next order'));
    expect(names()).toEqual(['invoice.pdf', 'invoice.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 2 }));
    expect(mockShare.payloads).toEqual([]);
  });

  it('is not taken twice when it is the same share, announced late', async () => {
    share(pdf('a.pdf'));
    await shareDuring(pdf('a.pdf'));
    expect(names()).toEqual(['a.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 1 }));
  });

  it('no longer counts a file as known once it is taken after all', async () => {
    share(pdf('a.pdf'), pdf('b.pdf'));
    await intake.takeShare();
    restart();
    signIn('user-a');
    share(pdf('a.pdf'), pdf('b.pdf'));
    await shareDuring(pdf('a.pdf'));
    expect(names()).toEqual(['a.pdf', 'b.pdf', 'a.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 1, known: 1 }));
  });

  it('does not hide that files of the first were known', async () => {
    share(pdf('a.pdf'));
    await intake.takeShare();
    restart();
    signIn('user-a');
    share(pdf('a.pdf'));
    await shareDuring(pdf('b.pdf'));
    expect(names()).toEqual(['a.pdf', 'b.pdf']);
    expect(intake.readShareNews()).toEqual(news({ added: 1, known: 1 }));
  });
});

describe('a file that did not fit on the phone', () => {
  async function shareWithoutRoom(): Promise<void> {
    mockPhone.userId = 'user-a';
    queue.claimQueue('user-a');
    share(pdf('a.pdf'));
    disk.free = 3;
    await intake.takeShare();
    expect(errors()).toEqual(['storage_full']);
    disk.free = 1024 ** 3;
  }

  it('is taken when it is shared again', async () => {
    await shareWithoutRoom();
    restart();
    // A cold start: the session is not restored yet.
    share(pdf('a.pdf'));
    await intake.takeShare();
    queue.claimQueue('user-a');
    expect(errors()).toContain(undefined);
    expect(pdfs()).toHaveLength(1);
    // Now it was added, so it is known like any other.
    restart();
    signIn('user-a');
    share(pdf('a.pdf'));
    await intake.takeShare();
    expect(intake.readShareNews()).toEqual(news({ known: 1 }));
  });

  it('is taken again also when the restored session was not claimed yet', async () => {
    mockPhone.userId = 'user-a';
    share(pdf('a.pdf'));
    disk.free = 3;
    await intake.takeShare();
    expect(errors()).toEqual(['storage_full']);
    disk.free = 1024 ** 3;
    restart();
    queue.claimQueue('user-a');
    share(pdf('a.pdf'));
    await intake.takeShare();
    expect(errors()).toContain(undefined);
    expect(pdfs()).toHaveLength(1);
  });

  it('leaves no user id on the phone after a sign-out, also during a share', async () => {
    const stored = async () =>
      JSON.stringify(await AsyncStorage.multiGet([...(await AsyncStorage.getAllKeys())]));
    await shareWithoutRoom();
    expect(await stored()).toContain('user-a');
    const held = gate();
    mockHashing.waits = held.shut;
    share(pdf('b.pdf'));
    const taking = intake.takeShare();
    await settlePromises();
    queue.releaseQueue();
    intake.forgetUnsaved();
    held.open();
    await taking;
    expect(await stored()).not.toContain('user-a');
  });

  it('is forgotten when another user takes over, whose own entries stay', async () => {
    const whose = async () =>
      (JSON.parse((await AsyncStorage.getItem('shared-files-unsaved')) ?? '[]') as Unsaved[]).map(
        ({ userId }) => userId,
      );
    await shareWithoutRoom();
    expect(await whose()).toEqual(['user-a']);
    // The session of user-a ended by itself.
    queue.suspendQueue();
    mockPhone.userId = 'user-b';
    queue.claimQueue('user-b');
    share(pdf('b.pdf'));
    disk.free = 3;
    // Both at once: neither undoes the other.
    const taking = intake.takeShare();
    intake.claimShares('user-b');
    await taking;
    expect(await whose()).toEqual(['user-b']);
    intake.claimShares('user-b');
    await settlePromises();
    expect(await whose()).toEqual(['user-b']);
  });

  it.each([
    ['another user', 'user-b'],
    ['nobody', null],
  ])('but not when %s is signed in by then', async (_, userId) => {
    await shareWithoutRoom();
    // The session ended while the app was closed, so nothing here was told.
    restart();
    mockPhone.userId = userId;
    share(pdf('a.pdf'));
    await intake.takeShare();
    queue.claimQueue('user-b');
    expect(names()).toEqual([]);
    expect(pdfs()).toEqual([]);
  });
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
  signIn(next);
  share(...many);
  await intake.takeShare();
  expect(names()).toEqual([]);
  expect(intake.readShareNews()).toEqual(news({ known: 100 }));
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
  expect(intake.isShareLink('spendish://expo-sharing')).toBe(true);
  expect(intake.isShareLink('spendish://expo-sharing?x=1')).toBe(true);
  expect(intake.isShareLink('/order/1')).toBe(false);
  expect(intake.isShareLink('spendish://order?from=spendish://expo-sharing')).toBe(false);
});
