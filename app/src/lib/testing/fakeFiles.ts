/**
 * A stand-in for `expo-file-system`: the phone's files, in memory, by URI. Use it from a test
 * file's own factory:
 * `jest.mock('expo-file-system', () => jest.requireActual('./testing/fakeFiles').fileSystemModule)`.
 */
type Part = string | { uri: string };

const files = new Map<string, Uint8Array>();
const FREE = 1024 ** 3;

export const disk = {
  files,
  free: FREE,
  /** Every write and copy fails, as on a full disk. */
  full: false,
  /** A copy does not finish before this resolves. */
  copyWaits: null as Promise<void> | null,
  reset(): void {
    files.clear();
    disk.free = FREE;
    disk.full = false;
    disk.copyWaits = null;
  },
  /** Puts a file somewhere on the phone and returns its URI. */
  put(uri: string, content: string): string {
    files.set(uri, new TextEncoder().encode(content));
    return uri;
  },
  /** The URIs under a folder. */
  under: (folder: string) => [...files.keys()].filter((uri) => uri.startsWith(folder)),
};

const join = (parts: Part[]) =>
  parts.map((part) => (typeof part === 'string' ? part : part.uri)).join('/');

class FakeFile {
  uri: string;
  readonly type = 'application/pdf';
  constructor(...parts: Part[]) {
    this.uri = join(parts);
  }
  get name() {
    return this.uri.slice(this.uri.lastIndexOf('/') + 1);
  }
  get exists() {
    return files.has(this.uri);
  }
  get size() {
    return files.get(this.uri)?.length ?? 0;
  }
  private content(): Uint8Array {
    const content = files.get(this.uri);
    if (content === undefined) throw new Error('no such file');
    return content;
  }
  textSync() {
    return new TextDecoder().decode(this.content());
  }
  bytes() {
    return Promise.resolve(this.content());
  }
  writeSync(content: string) {
    if (disk.full) throw new Error('disk full');
    disk.put(this.uri, content);
  }
  async copy(to: FakeFile) {
    const content = this.content();
    // A copy that fails half way leaves a part behind.
    files.set(to.uri, disk.full ? content.slice(0, 1) : content);
    await disk.copyWaits;
    if (disk.full) throw new Error('disk full');
  }
  moveSync(to: FakeFile) {
    files.set(to.uri, this.content());
    files.delete(this.uri);
    this.uri = to.uri;
  }
  delete() {
    if (!files.delete(this.uri)) throw new Error('no such file');
  }
  open() {
    const content = this.content();
    return {
      readBytes: (length: number) => Promise.resolve(content.slice(0, length)),
      close: () => undefined,
    };
  }
}

class FakeDirectory {
  readonly uri: string;
  constructor(...parts: Part[]) {
    this.uri = join(parts);
  }
  create() {}
  get exists() {
    return disk.under(`${this.uri}/`).length > 0;
  }
  list() {
    return disk.under(`${this.uri}/`).map((uri) => new FakeFile(uri));
  }
}

export const fileSystemModule = {
  File: FakeFile,
  Directory: FakeDirectory,
  FileMode: { ReadOnly: 'r' },
  Paths: {
    cache: 'file://cache',
    document: 'file://document',
    get availableDiskSpace() {
      return disk.free;
    },
  },
};
