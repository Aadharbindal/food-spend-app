import { Redirect } from 'expo-router';
import type { ComponentType } from 'react';

/**
 * Development-only gallery of the design system (M3 Task 7): open `thaali:///__gallery` on a
 * development build. A release build sends the route home. Nothing links here.
 */
export default function GalleryRoute() {
  if (__DEV__) {
    // The require sits inside the `__DEV__` block on purpose: a release build folds the block
    // away, so Metro never sees the require and the gallery stays out of the bundle (checked with
    // `npx expo export`). An import statement would always bundle it.
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { Gallery } = require('@/ui/gallery/Gallery') as { Gallery: ComponentType };
    return <Gallery />;
  }
  return <Redirect href="/" />;
}
