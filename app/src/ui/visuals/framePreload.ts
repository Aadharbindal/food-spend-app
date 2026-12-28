/**
 * Reads the frames of a visual that is about to show, so it does not have to wait for them. The
 * bytes are kept until the visual takes them.
 */
import { bundledBytes } from './bundledBytes';

const ahead = new Map<number, Promise<Uint8Array | null>>();

export function preloadFrames(module: number): void {
  if (ahead.has(module)) return;
  // The visual reads the file itself then, and says so if that fails too.
  ahead.set(
    module,
    bundledBytes(module).catch(() => null),
  );
}

export async function frameBytes(module: number): Promise<Uint8Array> {
  const kept = ahead.get(module);
  ahead.delete(module);
  return (await kept) ?? bundledBytes(module);
}
