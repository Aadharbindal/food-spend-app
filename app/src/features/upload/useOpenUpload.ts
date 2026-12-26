import { router, useNavigationContainerRef } from 'expo-router';
import { useCallback } from 'react';

/** As much of the navigation state as is needed here. */
type Screens = {
  index?: number;
  routes: readonly { name: string; state?: Screens }[];
};

/** The names of the open screens, the one on top last. */
function openScreens({ routes, index = routes.length - 1 }: Screens): string[] {
  return routes
    .slice(0, index + 1)
    .flatMap(({ name, state }) => (state ? openScreens(state) : [name]));
}

/**
 * Opens the upload screen, which is in the stack once at most: one that is open is gone back to,
 * and the summary of the last upload makes way for it. So Close and Back lead to what was there
 * before the uploads.
 */
export function useOpenUpload(): () => void {
  const navigation = useNavigationContainerRef();
  return useCallback(() => {
    const open = navigation.isReady() ? openScreens(navigation.getRootState()) : [];
    if (open.includes('upload')) router.dismissTo('/upload');
    else if (open.at(-1) === 'upload-done') router.replace('/upload');
    else router.navigate('/upload');
  }, [navigation]);
}
