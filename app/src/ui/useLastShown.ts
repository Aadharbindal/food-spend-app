import { useState } from 'react';

/** The value, or while it is null the last one that was not: what a closing sheet still shows. */
export function useLastShown<T>(value: T | null): T | null {
  const [shown, setShown] = useState<T | null>(value);
  if (value !== null && value !== shown) setShown(value);
  return value ?? shown;
}
