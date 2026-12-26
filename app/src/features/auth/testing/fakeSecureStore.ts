/** A stand-in for `expo-secure-store`: what the app keeps on the phone, in memory. */
export const secureItems = new Map<string, string>();

export const secureStoreModule = {
  getItemAsync: (key: string) => Promise.resolve(secureItems.get(key) ?? null),
  setItemAsync: (key: string, value: string) => {
    secureItems.set(key, value);
    return Promise.resolve();
  },
  deleteItemAsync: (key: string) => {
    secureItems.delete(key);
    return Promise.resolve();
  },
};
