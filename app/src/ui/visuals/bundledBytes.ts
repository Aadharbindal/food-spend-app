/**
 * The bytes of a file bundled with the app. Where that file is depends on the build:
 * - in development Metro serves it, so it has an http address;
 * - in a release build the packager turns it into an Android resource, known only by name, which
 *   expo-file-system copies out by that name;
 * - otherwise it is a plain file.
 */
import { File, Paths } from 'expo-file-system';
import { copyAsync } from 'expo-file-system/legacy';
import { Image } from 'react-native';

/** Numbers the copies, so loads that overlap never share one (or delete each other's). */
let copies = 0;

export async function bundledBytes(module: number): Promise<Uint8Array> {
  const uri = Image.resolveAssetSource(module)?.uri;
  if (!uri) throw new Error('unknown bundled file');
  if (uri.startsWith('file:')) return new File(uri).bytes();

  const copy = new File(Paths.cache, `bundled-${module}-${copies++}`);
  if (copy.exists) copy.delete();
  try {
    if (/^https?:/.test(uri)) await File.downloadFileAsync(uri, copy);
    else await copyAsync({ from: uri, to: copy.uri });
    return await copy.bytes();
  } finally {
    if (copy.exists) copy.delete();
  }
}
