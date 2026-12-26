import { Text } from './primitives/Text';

export function SectionTitle({ children }: { children: string }) {
  return (
    <Text variant="h2" weight="bold" accessibilityRole="header">
      {children}
    </Text>
  );
}
