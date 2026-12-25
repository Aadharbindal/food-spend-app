import { useIsFocused } from 'expo-router';
import { ScrollView, StyleSheet } from 'react-native';

import { useGyroTilt } from '../motion/useGyroTilt';
import { tokens } from '../tokens';
import { DishCard, type DishCardProps } from './DishCard';

export type DishRailProps = {
  /** The dishes the user spent most on, the first one first. */
  dishes: Omit<DishCardProps, 'rank' | 'tilt'>[];
};

/** The top dishes side by side, scrolling sideways (approved Home sample). */
export function DishRail({ dishes }: DishRailProps) {
  // One listener for the whole rail: every card slides with the same tilt.
  const { tiltY } = useGyroTilt(useIsFocused());
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.rail}
    >
      {dishes.map((dish, index) => (
        <DishCard key={`${index}-${dish.name}`} {...dish} rank={index + 1} tilt={tiltY} />
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({ rail: { gap: tokens.space.sm } });
