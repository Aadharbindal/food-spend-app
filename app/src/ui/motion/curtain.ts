/**
 * Whether something opaque hides the whole app: the opening film (features/launch). What moves in
 * the app waits for it, so nothing has moved unseen, and the film has the phone to itself.
 */
import { createContext, use } from 'react';

export const CurtainContext = createContext(false);

export function useCovered(): boolean {
  return use(CurtainContext);
}
