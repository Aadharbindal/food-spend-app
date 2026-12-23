import AsyncStorage from '@react-native-async-storage/async-storage';
import * as aesjs from 'aes-js';
import { getRandomBytes } from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

/**
 * Session storage for Supabase Auth, after the Supabase Expo guide's `LargeSecureStore`.
 *
 * A Supabase session (access token, refresh token, user) is larger than SecureStore's value
 * limit, so only a 256-bit AES key lives in SecureStore (Android Keystore backed). The session
 * itself is encrypted with that key (AES-CTR, a fresh random IV on every write) and the
 * ciphertext is kept in AsyncStorage. Removing an item removes its key too, so a signed-out
 * session cannot be decrypted from a leftover blob.
 *
 * Blob format: `v1:<iv hex>:<ciphertext hex>`.
 */
const KEY_BYTES = 32;
const IV_BYTES = 16;
const BLOB = /^v1:([0-9a-f]{32}):((?:[0-9a-f]{2})*)$/;

/** The SecureStore entry that holds the AES key for `key` (SecureStore allows `[A-Za-z0-9._-]`). */
function keyEntry(key: string): string {
  return `${key.replace(/[^A-Za-z0-9._-]/g, '_')}.aes-key`;
}

/** The AES key stored as hex, or null when it is not a 256-bit key this store wrote. */
function parseKey(hex: string | null): Uint8Array | null {
  return hex !== null && /^[0-9a-f]{64}$/.test(hex) ? aesjs.utils.hex.toBytes(hex) : null;
}

function cipher(aesKey: Uint8Array, iv: Uint8Array): aesjs.ModeOfOperation.ModeOfOperationCTR {
  return new aesjs.ModeOfOperation.ctr(aesKey, new aesjs.Counter(iv));
}

export class LargeSecureStore {
  async getItem(key: string): Promise<string | null> {
    const [blob, hexKey] = await Promise.all([
      AsyncStorage.getItem(key),
      SecureStore.getItemAsync(keyEntry(key)),
    ]);
    if (blob === null) return null;
    const aesKey = parseKey(hexKey);

    const parts = BLOB.exec(blob);
    if (aesKey === null || parts === null) {
      // Unreadable (no valid key, or not a blob this store wrote): drop it, so Supabase sees no
      // session rather than junk. The next write makes a fresh key.
      await AsyncStorage.removeItem(key);
      return null;
    }
    const iv = aesjs.utils.hex.toBytes(parts[1] ?? '');
    const encrypted = aesjs.utils.hex.toBytes(parts[2] ?? '');
    const decrypted = cipher(aesKey, iv).decrypt(encrypted);
    return aesjs.utils.utf8.fromBytes(decrypted);
  }

  async setItem(key: string, value: string): Promise<void> {
    const aesKey = await this.keyFor(key);
    const iv = getRandomBytes(IV_BYTES);
    const encrypted = cipher(aesKey, iv).encrypt(aesjs.utils.utf8.toBytes(value));
    const blob = `v1:${aesjs.utils.hex.fromBytes(iv)}:${aesjs.utils.hex.fromBytes(encrypted)}`;
    await AsyncStorage.setItem(key, blob);
  }

  async removeItem(key: string): Promise<void> {
    await Promise.all([AsyncStorage.removeItem(key), SecureStore.deleteItemAsync(keyEntry(key))]);
  }

  /**
   * The AES key for `key`, made (and kept in SecureStore) on the first write. Writes that start
   * together share one lookup, so two first writes can never each make (and lose) a key.
   */
  private keyFor(key: string): Promise<Uint8Array> {
    const inFlight = this.keyLookups.get(key);
    if (inFlight !== undefined) return inFlight;
    const pending = this.loadOrCreateKey(key).finally(() => this.keyLookups.delete(key));
    this.keyLookups.set(key, pending);
    return pending;
  }

  private readonly keyLookups = new Map<string, Promise<Uint8Array>>();

  private async loadOrCreateKey(key: string): Promise<Uint8Array> {
    const stored = parseKey(await SecureStore.getItemAsync(keyEntry(key)));
    if (stored !== null) return stored;
    const fresh = getRandomBytes(KEY_BYTES);
    await SecureStore.setItemAsync(keyEntry(key), aesjs.utils.hex.fromBytes(fresh));
    return fresh;
  }
}
