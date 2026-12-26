import { Image, StyleSheet, type ImageSourcePropType } from 'react-native';

/**
 * A photo that fills its parent and is cropped to cover it (dish photos in cards and under
 * the upload-done tile). The size is set as 100% width and height: on the device an
 * Image sized only by `absoluteFill` drew at its own pixel size and showed a zoomed-in corner.
 * Decoration: the surrounding view carries the label.
 */
export function Photo({ source }: { source: ImageSourcePropType }) {
  return (
    <Image
      testID="photo"
      source={source}
      style={styles.fill}
      resizeMode="cover"
      // Android fades a photo in by default, which shows as a blank frame first.
      fadeDuration={0}
      accessibilityElementsHidden
      importantForAccessibility="no"
    />
  );
}

const styles = StyleSheet.create({
  fill: { position: 'absolute', top: 0, left: 0, width: '100%', height: '100%' },
});
