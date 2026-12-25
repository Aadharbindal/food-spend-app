import * as IntentLauncher from 'expo-intent-launcher';
import { AppState } from 'react-native';

import { apiFetchBytes } from './api';
import { ApiError } from './errors';
import { clearPdfCache, keepPdfCacheClear, NoPdfViewer, openOriginalPdf } from './pdfCache';
import { mockAppState } from './testing/appState';

/** The phone's cache folder, in memory: path to content. */
const mockFiles = new Map<string, Uint8Array>();
const mockDisk = { full: false, locked: false };
type MockPart = string | { uri: string };
jest.mock('expo-file-system', () => {
  const join = (parts: MockPart[]) =>
    parts.map((part) => (typeof part === 'string' ? part : part.uri)).join('/');
  class Directory {
    uri: string;
    constructor(...parts: MockPart[]) {
      this.uri = join(parts);
    }
    get exists() {
      return [...mockFiles.keys()].some((path) => path.startsWith(`${this.uri}/`));
    }
    create() {}
    delete() {
      if (mockDisk.locked) throw new Error('locked');
      for (const path of [...mockFiles.keys()]) {
        if (path.startsWith(`${this.uri}/`)) mockFiles.delete(path);
      }
    }
  }
  class File {
    uri: string;
    constructor(...parts: MockPart[]) {
      this.uri = join(parts);
    }
    get contentUri() {
      return this.uri.replace('file://', 'content://');
    }
    write(content: Uint8Array) {
      mockFiles.set(this.uri, content);
      return mockDisk.full ? Promise.reject(new Error('disk full')) : Promise.resolve();
    }
  }
  return { Directory, File, Paths: { cache: 'file://cache' } };
});
// Native too: the test runtime's Web Crypto stands in for it.
jest.mock('expo-crypto', () => ({ randomUUID: () => crypto.randomUUID() }));
jest.mock('expo-intent-launcher', () => ({ startActivityAsync: jest.fn() }));
jest.mock('./api', () => ({ apiFetchBytes: jest.fn() }));

const startActivity = jest.mocked(IntentLauncher.startActivityAsync);
const fetchBytes = jest.mocked(apiFetchBytes);
const PDF = new Uint8Array([0x25, 0x50, 0x44, 0x46]);
const INVOICE = '6f1c1a52-0000-4000-8000-000000000001';

const appIs = (state: typeof AppState.currentState) => {
  AppState.currentState = state;
};

beforeEach(() => {
  mockFiles.clear();
  Object.assign(mockDisk, { full: false, locked: false });
  appIs('active');
  fetchBytes.mockReset().mockResolvedValue(PDF);
  startActivity.mockReset().mockResolvedValue({ resultCode: 0 });
});

describe('openOriginalPdf', () => {
  it('writes the PDF to cache, opens it through a content URI, and clearPdfCache deletes it', async () => {
    await expect(openOriginalPdf(INVOICE)).resolves.toBe(true);

    expect(fetchBytes).toHaveBeenCalledWith(`/v1/invoices/${INVOICE}/pdf`);
    expect([...mockFiles.values()]).toEqual([PDF]);
    const [action, params] = startActivity.mock.calls[0] ?? [];
    expect(action).toBe('android.intent.action.VIEW');
    // Flag 1 lets the viewer read this one file.
    expect(params).toMatchObject({ type: 'application/pdf', flags: 1 });
    expect(params?.data).toMatch(/^content:\/\/cache\//);

    clearPdfCache();
    expect(mockFiles.size).toBe(0);
  });

  it('never names the cached file after the original file name', async () => {
    await openOriginalPdf(INVOICE);
    await openOriginalPdf(INVOICE);
    const paths = [...mockFiles.keys()];
    // A folder of its own each time, always the same plain name in it.
    expect(new Set(paths).size).toBe(2);
    paths.forEach((path) => {
      expect(path).toMatch(/^file:\/\/cache\/original-pdf\/[0-9a-f-]{36}\/invoice\.pdf$/);
      expect(path).not.toContain(INVOICE);
    });
  });

  it('keeps no copy when no app can open it', async () => {
    // As expo-modules-core words an exception that has no code of its own.
    startActivity.mockRejectedValue(
      new Error('android.content.ActivityNotFoundException: No Activity found to handle Intent'),
    );
    await expect(openOriginalPdf(INVOICE)).rejects.toBeInstanceOf(NoPdfViewer);
    expect(mockFiles.size).toBe(0);
  });

  it('does not blame a missing viewer for another failure, and leaves an open copy alone', async () => {
    await openOriginalPdf(INVOICE);
    const already = new Error('IntentLauncher activity is already started.');
    startActivity.mockRejectedValue(already);
    await expect(openOriginalPdf(INVOICE)).rejects.toBe(already);
    expect(mockFiles.size).toBe(1);
  });

  it('keeps no part of a copy that could not be written', async () => {
    mockDisk.full = true;
    await expect(openOriginalPdf(INVOICE)).rejects.toThrow('disk full');
    expect(mockFiles.size).toBe(0);
    expect(startActivity).not.toHaveBeenCalled();
  });

  it('writes and opens nothing once the screen is gone or the app is in the background', async () => {
    await expect(openOriginalPdf(INVOICE, () => false)).resolves.toBe(false);
    appIs('background');
    await expect(openOriginalPdf(INVOICE)).resolves.toBe(false);
    expect(mockFiles.size).toBe(0);
    expect(startActivity).not.toHaveBeenCalled();
  });

  it('passes on why the API refused', async () => {
    fetchBytes.mockRejectedValue(new ApiError('not_found', 404));
    await expect(openOriginalPdf(INVOICE)).rejects.toMatchObject({ code: 'not_found' });
  });
});

describe('keepPdfCacheClear', () => {
  it('clears at once and on every return to the foreground, until stopped', async () => {
    const app = mockAppState();
    mockFiles.set('file://cache/original-pdf/a/invoice.pdf', PDF);
    const stop = keepPdfCacheClear();
    expect(mockFiles.size).toBe(0);

    mockFiles.set('file://cache/original-pdf/b/invoice.pdf', PDF);
    app.change('background'); // The viewer is reading it now.
    expect(mockFiles.size).toBe(1);
    app.change('active');
    expect(mockFiles.size).toBe(0);

    stop();
    expect(app.listeners.size).toBe(0);
    jest.restoreAllMocks();
  });

  it('is fine with an empty cache, and with a copy that cannot be deleted yet', () => {
    expect(clearPdfCache).not.toThrow();
    mockFiles.set('file://cache/original-pdf/a/invoice.pdf', PDF);
    mockDisk.locked = true;
    expect(clearPdfCache).not.toThrow();
  });
});
