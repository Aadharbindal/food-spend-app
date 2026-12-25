/** Private folders in the app's cache, for files that must not stay on the phone. */
import { randomUUID } from 'expo-crypto';
import { Directory, Paths } from 'expo-file-system';

/** Deletes the folder. What cannot be deleted now is tried again on the next clearing. */
export function dropFolder(folder: Directory): void {
  try {
    if (folder.exists) folder.delete();
  } catch {
    // See above.
  }
}

export function cacheFolder(name: string) {
  const whole = () => new Directory(Paths.cache, name);
  return {
    /** A new folder of its own for one file, so that the file can have a plain name. */
    make(): Directory {
      const folder = new Directory(whole(), randomUUID());
      folder.create({ intermediates: true });
      return folder;
    },
    clear: () => dropFolder(whole()),
  };
}
