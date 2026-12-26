/** Lets a test send the app to the background and back. */
import { AppState, type AppStateStatus } from 'react-native';

/** Takes over `AppState`'s listeners until `jest.restoreAllMocks()`. */
export function mockAppState() {
  const listeners = new Set<(state: AppStateStatus) => void>();
  jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
    listeners.add(listener);
    return { remove: () => listeners.delete(listener) } as unknown as ReturnType<
      typeof AppState.addEventListener
    >;
  });
  return {
    listeners,
    change: (state: AppStateStatus) => listeners.forEach((listener) => listener(state)),
  };
}
