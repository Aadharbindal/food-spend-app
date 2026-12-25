import { onlineManager, QueryObserver } from '@tanstack/react-query';

import { ApiError } from './errors';
import { createQueryClient, shouldRetry } from './queryClient';

describe('shouldRetry', () => {
  it.each([
    [0, new ApiError('network', 0), true],
    [1, new ApiError('internal_error', 500), true],
    [2, new ApiError('network', 0), false],
    [0, new ApiError('unauthorized', 401), false],
    [0, new ApiError('consent_required', 403), false],
    [0, new Error('a bug'), false],
  ])('after %i failures with %p: %p', (failures, error, expected) => {
    expect(shouldRetry(failures, error)).toBe(expected);
  });

  it('is what the app’s queries use, and mutations never retry by themselves', () => {
    const { queries, mutations } = createQueryClient().getDefaultOptions();
    expect(queries?.retry).toBe(shouldRetry);
    expect(mutations?.retry).toBeUndefined();
  });
});

it('a read without a connection fails instead of waiting, and runs again once it is back', async () => {
  onlineManager.setOnline(false);
  const client = createQueryClient();
  client.mount(); // As its provider does.
  const read = jest.fn(() => Promise.reject<number>(new ApiError('network', 0)));
  const options = { queryKey: ['orders'], queryFn: read, retry: false };
  const observer = new QueryObserver(client, options);
  const leave = observer.subscribe(() => undefined);
  await new Promise((next) => setTimeout(next, 0));
  expect(observer.getCurrentResult()).toMatchObject({ isError: true, isFetching: false });

  read.mockResolvedValue(1);
  onlineManager.setOnline(true);
  await new Promise((next) => setTimeout(next, 0));
  expect(observer.getCurrentResult().data).toBe(1);
  leave();
  client.unmount();
  client.clear();
});
