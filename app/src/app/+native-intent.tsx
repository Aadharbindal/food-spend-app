import type { NativeIntent } from 'expo-router';

import { expectNewShare, isShareLink, takeShare } from '@/lib/shareIntake';

/**
 * A share opens the app with a link that names no screen. The files go into the upload queue, also
 * before the sign-in, and the app's own screens open the upload when they may show
 * (features/upload/useUploads). Any other link goes where it says.
 */
export const redirectSystemPath: NonNullable<NativeIntent['redirectSystemPath']> = ({
  path,
  initial,
}) => {
  if (!isShareLink(path)) return path;
  if (initial) return '/';
  expectNewShare();
  void takeShare();
  return null; // Stay on the screen that is open.
};
