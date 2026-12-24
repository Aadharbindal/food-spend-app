import { Redirect } from 'expo-router';
import type { ComponentType } from 'react';

/**
 * Development-only gallery of the design system (M3 Task 7): open `thaali:///__gallery` on a
 * development build. A release build sends the route home, and Metro drops the gallery module
 * from the bundle because the `require` sits behind `__DEV__`. Nothing links here.
 */
export default function GalleryRoute() {
  if (!__DEV__) return <Redirect href="/" />;
  // A plain require behind __DEV__ is what lets Metro drop the module from release bundles; an
  // import statement would always bundle it.
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { Gallery } = require('@/ui/gallery/Gallery') as { Gallery: ComponentType };
  return <Gallery />;
}
