import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import { cleanName, forgetName, readName, saveName } from './profileName';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

beforeEach(() => secureItems.clear());

it('keeps the name of a user, and that they skipped it', async () => {
  expect(await readName('a')).toEqual({ asked: false, name: null });
  await saveName('a', 'Asha');
  expect(await readName('a')).toEqual({ asked: true, name: 'Asha' });
  await saveName('a', null);
  expect(await readName('a')).toEqual({ asked: true, name: null });
});

it('never gives one user the name of another, and forgets', async () => {
  await saveName('a', 'Asha');
  expect(await readName('b')).toEqual({ asked: false, name: null });
  await forgetName();
  expect(secureItems.size).toBe(0);
});

it('asks again when what is kept cannot be read', async () => {
  secureItems.set('spendish-name', 'not json');
  expect(await readName('a')).toEqual({ asked: false, name: null });
});

it('cleans what was typed', () => {
  expect(cleanName('  Asha   Rao ')).toBe('Asha Rao');
  expect(cleanName('   ')).toBeNull();
});
