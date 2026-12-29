import { bundledBytes } from './bundledBytes';
import { frameBytes, preloadFrames } from './framePreload';

jest.mock('./bundledBytes', () => ({ bundledBytes: jest.fn() }));

const read = jest.mocked(bundledBytes);
const bytes = new Uint8Array(4);
beforeEach(() => read.mockReset().mockResolvedValue(bytes));

it('reads a file ahead once, and keeps it only until it is used', async () => {
  preloadFrames(1);
  preloadFrames(1);
  expect(await frameBytes(1)).toBe(bytes);
  expect(read).toHaveBeenCalledTimes(1);
  await frameBytes(1);
  expect(read).toHaveBeenCalledTimes(2);
});

it('reads a file again that could not be read ahead', async () => {
  read.mockRejectedValueOnce(new Error('full'));
  preloadFrames(2);
  await Promise.resolve();
  expect(await frameBytes(2)).toBe(bytes);
});
