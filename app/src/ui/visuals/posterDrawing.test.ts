/** @jest-environment ./jest.skia-env.js */
import { Skia, type SkImage, type SkTypeface } from '@shopify/react-native-skia';

import { drawPoster } from './posterDrawing';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);

const { readFileSync, writeFileSync } = jest.requireActual<{
  readFileSync: (path: string) => Uint8Array;
  writeFileSync: (path: string, bytes: Uint8Array) => void;
}>('fs');

const read = (path: string) => Skia.Data.fromBytes(new Uint8Array(readFileSync(`assets/${path}`)));
const picture = (path: string) => Skia.Image.MakeImageFromEncoded(read(path)) as SkImage;
const fonts = Skia.TypefaceFontProvider.Make();
for (const face of ['Medium', 'SemiBold', 'Bold', 'ExtraBold']) {
  const typeface = Skia.Typeface.MakeFreeTypeFaceFromData(read(`fonts/Geist-${face}.ttf`));
  fonts.registerFont(typeface as SkTypeface, 'Geist');
}
const PARTS = {
  fonts,
  plate: picture('visuals/budget.webp'),
  logo: picture('visuals/logo.webp'),
  photo: picture('dishes/biryani.webp'),
};
const WORDS = {
  title: 'December',
  about: '7 orders from 5 places',
  dish: 'Chicken Biryani',
  times: 'ordered 3 times',
};
/** What a band of the picture holds, to compare one with another. */
const band = (image: SkImage | null, top: number, height: number): string =>
  String(image?.readPixels(0, top, { ...image.getImageInfo(), width: 1080, height }));
/** Whether they are the same, without printing millions of numbers when they are not. */
const same = (one: string, other: string): boolean => one === other;

it('is a picture of 1080 by 1350 with what it is given on it', () => {
  const full = drawPoster(WORDS, PARTS);
  expect([full?.width(), full?.height()]).toEqual([1080, 1350]);
  if (process.env.POSTER_OUT && full) writeFileSync(process.env.POSTER_OUT, full.encodeToBytes());

  const noDish = drawPoster({ ...WORDS, dish: null, times: null }, { ...PARTS, photo: null });
  // The same words over the plate, another plate, and nothing where the dish was named.
  expect(same(band(noDish, 60, 180), band(full, 60, 180))).toBe(true);
  expect(same(band(noDish, 500, 200), band(full, 500, 200))).toBe(false);
  expect(same(band(noDish, 1010, 150), band(full, 1010, 150))).toBe(false);
});

it('keeps a very long name inside the picture', () => {
  const image = drawPoster({ ...WORDS, dish: 'Very long name of a dish '.repeat(5) }, PARTS);
  const pixels = image?.readPixels(0, 1010, { ...image.getImageInfo(), width: 50, height: 70 });
  const light = [...(pixels as Uint8Array)].filter((_, index) => index % 4 === 0);
  expect(Math.max(...light)).toBeLessThan(80);
});
