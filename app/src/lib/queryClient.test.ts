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
