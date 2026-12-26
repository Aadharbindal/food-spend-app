import { useLocalSearchParams } from 'expo-router';

import { ScreenError } from '@/features/errors/ErrorScreens';
import { DishScreen } from '@/features/orders/DishScreen';

export { ScreenError as ErrorBoundary };

/** One dish, by the key its spellings share (`dishKey`). A link may carry none, or several. */
export default function DishRoute() {
  const { dish } = useLocalSearchParams<{ dish?: string | string[] }>();
  return <DishScreen dish={typeof dish === 'string' ? dish : ''} />;
}
