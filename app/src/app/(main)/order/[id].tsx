import { useLocalSearchParams } from 'expo-router';
import { z } from 'zod';

import { ScreenError } from '@/features/errors/ErrorScreens';
import { OrderGone } from '@/features/orders/OrderGone';
import { OrderScreen } from '@/features/orders/OrderScreen';

export { ScreenError as ErrorBoundary };

/** One order. A link from outside may carry anything as the ID. */
export default function OrderRoute() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return z.guid().safeParse(id).success ? <OrderScreen id={id} /> : <OrderGone />;
}
