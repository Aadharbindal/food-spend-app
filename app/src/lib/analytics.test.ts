import { track } from './analytics';

describe('track', () => {
  it('sends nothing in M3: no fetch, no return value', () => {
    const fetchSpy = jest.spyOn(globalThis, 'fetch').mockImplementation();
    expect(track('upload_started', { source: 'picker', count: 1, retry: false })).toBeUndefined();
    expect(track('home_viewed')).toBeUndefined();
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
