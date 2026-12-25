import { copyAsync } from 'expo-file-system/legacy';
import { File } from 'expo-file-system';
import { Image } from 'react-native';

import { bundledBytes } from './bundledBytes';

/** The phone's files by address. */
const mockFiles = new Map<string, Uint8Array>();
jest.mock('expo-file-system', () => {
  class MockFile {
    uri: string;
    static downloadFileAsync = jest.fn(async (from: string, to: MockFile) => {
      mockFiles.set(to.uri, new Uint8Array([1, from.length]));
    });
    constructor(...parts: string[]) {
      this.uri = parts.join('/');
    }
    get exists() {
      return mockFiles.has(this.uri);
    }
    delete() {
      mockFiles.delete(this.uri);
    }
    async bytes() {
      const bytes = mockFiles.get(this.uri);
      if (!bytes) throw new Error('no such file');
      return bytes;
    }
  }
  return { File: MockFile, Paths: { cache: 'file:///cache' } };
});
jest.mock('expo-file-system/legacy', () => ({
  copyAsync: jest.fn(async ({ to }: { to: string }) => {
    mockFiles.set(to, new Uint8Array([2]));
  }),
}));

function bundledAt(uri: string) {
  jest.spyOn(Image, 'resolveAssetSource').mockReturnValue({ uri, width: 0, height: 0, scale: 1 });
}

beforeEach(() => {
  mockFiles.clear();
  jest.clearAllMocks();
});

describe('bundledBytes', () => {
  it('downloads the file from Metro in development', async () => {
    bundledAt('http://localhost:8081/assets/kadhai.frames');
    expect((await bundledBytes(5))[0]).toBe(1);
    expect(File.downloadFileAsync).toHaveBeenCalledTimes(1);
  });

  it('copies the Android resource out by its name in a release build', async () => {
    bundledAt('assets_visuals_kadhai');
    expect((await bundledBytes(5))[0]).toBe(2);
    expect(copyAsync).toHaveBeenCalledWith(
      expect.objectContaining({ from: 'assets_visuals_kadhai' }),
    );
  });

  it('serves two loads of the same file at once without one deleting the other’s copy', async () => {
    bundledAt('assets_visuals_kadhai');
    let finishSecond: () => void = () => undefined;
    const slowly = new Promise<void>((resolve) => (finishSecond = resolve));
    jest
      .mocked(copyAsync)
      .mockImplementationOnce(async ({ to }) => void mockFiles.set(to, new Uint8Array([2])))
      .mockImplementationOnce(async ({ to }) => {
        mockFiles.set(to, new Uint8Array([2]));
        await slowly;
      });
    const first = bundledBytes(5);
    const second = bundledBytes(5);
    await first;
    finishSecond();
    expect((await second)[0]).toBe(2);
    expect(mockFiles.size).toBe(0);
  });

  it('reads a plain file where it is', async () => {
    mockFiles.set('file:///data/kadhai.frames', new Uint8Array([3]));
    bundledAt('file:///data/kadhai.frames');
    expect((await bundledBytes(5))[0]).toBe(3);
    expect(mockFiles.size).toBe(1);
  });

  it('leaves no copy behind, even when it fails', async () => {
    bundledAt('assets_visuals_kadhai');
    await bundledBytes(5);
    expect(mockFiles.size).toBe(0);
    jest.mocked(copyAsync).mockRejectedValueOnce(new Error('no space'));
    await expect(bundledBytes(5)).rejects.toThrow('no space');
    expect(mockFiles.size).toBe(0);
  });
});
