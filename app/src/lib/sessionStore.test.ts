import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';

import { LargeSecureStore } from './sessionStore';

jest.mock('@react-native-async-storage/async-storage', () =>
  jest.requireActual('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

// SecureStore is native: an in-memory map stands in for the Android Keystore-backed store.
const mockSecure = new Map<string, string>();
jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async (key: string) => mockSecure.get(key) ?? null),
  setItemAsync: jest.fn(async (key: string, value: string) => void mockSecure.set(key, value)),
  deleteItemAsync: jest.fn(async (key: string) => void mockSecure.delete(key)),
}));

// expo-crypto is native too: the test runtime's Web Crypto stands in for it.
jest.mock('expo-crypto', () => ({
  getRandomBytes: (count: number) => globalThis.crypto.getRandomValues(new Uint8Array(count)),
}));

const KEY = 'sb-127-auth-token';
const SESSION = JSON.stringify({
  access_token: 'header.payload.signature',
  refresh_token: 'refresh-token-value',
  user: { id: '00000000-0000-0000-0000-000000000001', email: 'someone@example.com' },
});

beforeEach(async () => {
  mockSecure.clear();
  await AsyncStorage.clear();
  jest.clearAllMocks();
});

describe('LargeSecureStore', () => {
  it('stores the session encrypted and the key in SecureStore', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);

    // A 256-bit key, hex encoded, lives in SecureStore only.
    expect(SecureStore.setItemAsync).toHaveBeenCalledTimes(1);
    const [secureKey, aesKey] = (SecureStore.setItemAsync as jest.Mock).mock.calls[0] as [
      string,
      string,
    ];
    expect(secureKey).not.toBe(KEY);
    expect(aesKey).toMatch(/^[0-9a-f]{64}$/);
    // The ciphertext lives in AsyncStorage, and it never holds the key.
    const blob = await AsyncStorage.getItem(KEY);
    expect(blob).not.toBeNull();
    expect(blob).not.toContain(aesKey);

    expect(await store.getItem(KEY)).toBe(SESSION);
  });

  it('the stored blob is not the plain JSON', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);
    const first = await AsyncStorage.getItem(KEY);
    await store.setItem(KEY, SESSION);
    const second = await AsyncStorage.getItem(KEY);

    for (const blob of [first, second]) {
      expect(blob).not.toContain('access_token');
      expect(blob).not.toContain('someone@example.com');
      expect(() => JSON.parse(blob ?? '')).toThrow();
    }
    // A fresh random IV per write: the same session never encrypts to the same blob.
    expect(first).not.toBe(second);
    // The key is made once and reused.
    expect(SecureStore.setItemAsync).toHaveBeenCalledTimes(1);
    expect(await store.getItem(KEY)).toBe(SESSION);
  });

  it('makes one key when two first writes start together', async () => {
    const store = new LargeSecureStore();
    await Promise.all([store.setItem(KEY, SESSION), store.setItem(KEY, SESSION)]);
    expect(SecureStore.setItemAsync).toHaveBeenCalledTimes(1);
    expect(await store.getItem(KEY)).toBe(SESSION);
  });

  it('returns null when nothing is stored', async () => {
    expect(await new LargeSecureStore().getItem(KEY)).toBeNull();
  });

  it('returns null when the key is gone, as after a reinstall that kept AsyncStorage', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);
    mockSecure.clear();
    expect(await store.getItem(KEY)).toBeNull();
  });

  it('treats a stored key that is not 64 hex characters as no session', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);
    const [entry] = [...mockSecure.keys()];
    for (const badKey of ['abc', 'Z'.repeat(64), '0'.repeat(63)]) {
      mockSecure.set(entry ?? '', badKey);
      await expect(store.getItem(KEY)).resolves.toBeNull();
    }
    // The blob cannot be read without its key, so it is dropped; the next write makes a new key.
    expect(await AsyncStorage.getItem(KEY)).toBeNull();
    await store.setItem(KEY, SESSION);
    expect(mockSecure.get(entry ?? '')).toMatch(/^[0-9a-f]{64}$/);
    expect(await store.getItem(KEY)).toBe(SESSION);
  });

  it('drops a blob it cannot read instead of handing back garbage', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);
    await AsyncStorage.setItem(KEY, 'not-a-blob');
    expect(await store.getItem(KEY)).toBeNull();
    expect(await AsyncStorage.getItem(KEY)).toBeNull();
  });

  it('removes both the blob and its key', async () => {
    const store = new LargeSecureStore();
    await store.setItem(KEY, SESSION);
    await store.removeItem(KEY);
    expect(await AsyncStorage.getItem(KEY)).toBeNull();
    expect(mockSecure.size).toBe(0);
    expect(await store.getItem(KEY)).toBeNull();
  });
});
