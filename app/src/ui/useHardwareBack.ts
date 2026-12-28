import { useIsFocused } from 'expo-router';
import { useEffect } from 'react';
import { BackHandler } from 'react-native';

/** What the phone's own Back does while this screen is the open one; undefined leaves it alone. */
export function useHardwareBack(onBack: (() => void) | undefined): void {
  const focused = useIsFocused();
  useEffect(() => {
    if (onBack === undefined || !focused) return;
    const back = BackHandler.addEventListener('hardwareBackPress', () => {
      onBack();
      return true;
    });
    return () => back.remove();
  }, [onBack, focused]);
}
