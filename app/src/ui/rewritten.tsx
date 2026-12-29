import { Fragment, type ReactNode } from 'react';

import { amountsHidden } from '@/lib/amountsHidden';

type ScreenLayout = { route: { name: string }; children: ReactNode };

/**
 * For a navigator's `screenLayout`: a screen is built anew when "Hide amounts" changes, because an
 * amount is written where it is drawn and nothing else would write it again.
 * @param except the screen that follows the setting by itself, or holds such screens
 */
export function rewrittenScreens(except: string) {
  // The navigator calls this as a function, so what uses hooks has to be a component of its own.
  return function layout({ route, children }: ScreenLayout) {
    return route.name === except ? <>{children}</> : <Rewritten>{children}</Rewritten>;
  };
}

function Rewritten({ children }: { children: ReactNode }) {
  return <Fragment key={String(amountsHidden.use())}>{children}</Fragment>;
}
