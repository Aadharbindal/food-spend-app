/** The picture of a month that the user sends to friends: drawn on the phone, as the file is. */
import {
  BlurStyle,
  ClipOp,
  FilterMode,
  MipmapMode,
  Skia,
  TextAlign,
  type SkCanvas,
  type SkImage,
  type SkTypefaceFontProvider,
} from '@shopify/react-native-skia';

import { alpha, tokens } from '../tokens';

export type PosterWords = {
  title: string;
  about: string;
  dish: string | null;
  times: string | null;
};
export type PosterParts = {
  /** Geist, under its own name. */
  fonts: SkTypefaceFontProvider;
  plate: SkImage;
  logo: SkImage;
  /** Null when no photo fits the dish: the plate stays empty. */
  photo: SkImage | null;
};

const { poster } = tokens.size;
const { width, height } = poster.file;
const { bone, reading, muted, ink, emerald, black } = tokens.color;
const { extrabold, bold, semibold, medium } = tokens.font.weight;

/** Null only when the phone has no memory for it. */
export function drawPoster(words: PosterWords, parts: PosterParts): SkImage | null {
  const surface = Skia.Surface.Make(width, height);
  if (!surface) return null;
  const canvas = surface.getCanvas();
  drawLight(canvas);
  drawPlate(canvas, parts);
  const write = (text: string | null, line: Line) => {
    if (text !== null) drawLine(canvas, parts.fonts, text, line);
  };
  write(words.title, { ...poster.title, weight: extrabold, color: bone });
  write(words.about, { ...poster.about, weight: medium, color: reading });
  write(words.dish, { ...poster.dish, weight: bold, color: bone });
  write(words.times, { ...poster.times, weight: medium, color: muted });
  drawBrand(canvas, parts);
  const image = surface.makeImageSnapshot();
  surface.dispose();
  return image;
}

const middle = { x: width / 2, y: poster.plate.top + poster.plate.size / 2 };

function drawLight(canvas: SkCanvas): void {
  canvas.drawColor(Skia.Color(ink));
  drawBlurred(canvas, { y: middle.y, radius: 400, blur: 125, color: alpha(emerald, 0.16) });
  drawBlurred(canvas, { y: middle.y, radius: 330, blur: 60, color: alpha(emerald, 0.2) });
}

type Blurred = { y: number; radius: number; blur: number; color: string };

function drawBlurred(canvas: SkCanvas, { y, radius, blur, color }: Blurred): void {
  const paint = Skia.Paint();
  paint.setColor(Skia.Color(color));
  paint.setMaskFilter(Skia.MaskFilter.MakeBlur(BlurStyle.Normal, blur, true));
  canvas.drawCircle(middle.x, y, radius, paint);
}

function drawPlate(canvas: SkCanvas, { plate, photo }: PosterParts): void {
  const { size, dish } = poster.plate;
  const shade = { radius: size * 0.47, blur: 34, color: alpha(black, 0.75) };
  drawBlurred(canvas, { y: middle.y + 34, ...shade });
  drawCovering(canvas, plate, size);
  if (photo === null) return;
  canvas.save();
  const round = Skia.Path.Circle(middle.x, middle.y, (size * dish) / 2);
  canvas.clipPath(round, ClipOp.Intersect, true);
  drawCovering(canvas, photo, size * dish);
  canvas.restore();
}

/** The picture round the middle of the plate, over a square of this size and cut to it. */
function drawCovering(canvas: SkCanvas, image: SkImage, size: number): void {
  const [wide, high] = [image.width(), image.height()];
  const side = Math.min(wide, high);
  canvas.drawImageRectOptions(
    image,
    Skia.XYWHRect((wide - side) / 2, (high - side) / 2, side, side),
    Skia.XYWHRect(middle.x - size / 2, middle.y - size / 2, size, size),
    FilterMode.Linear,
    MipmapMode.Linear,
    Skia.Paint(),
  );
}

type Line = { fontSize: number; top: number; weight: string; color: string };

/**
 * One line in the middle, cut short with dots when it does not fit. A paragraph, as that finds
 * another of the phone's fonts for what Geist cannot write: Hindi, or an emoji in a dish's name.
 */
function lineOf(fonts: SkTypefaceFontProvider, text: string, { fontSize, weight, color }: Line) {
  const builder = Skia.ParagraphBuilder.Make(
    { textAlign: TextAlign.Center, maxLines: 1, ellipsis: '…' },
    fonts,
  );
  builder.pushStyle({
    color: Skia.Color(color),
    fontFamilies: [tokens.font.family],
    fontSize,
    fontStyle: { weight: Number(weight) },
    letterSpacing: fontSize * -0.03,
  });
  return builder.addText(text).build();
}

function drawLine(canvas: SkCanvas, fonts: SkTypefaceFontProvider, text: string, line: Line): void {
  const paragraph = lineOf(fonts, text, line);
  paragraph.layout(width - 2 * poster.side);
  paragraph.paint(canvas, poster.side, line.top);
}

/** The logo with the app's name, together in the middle. */
function drawBrand(canvas: SkCanvas, { fonts, logo }: PosterParts): void {
  const { logo: size, top, fontSize } = poster.brand;
  const name = lineOf(fonts, 'Spendish', { fontSize, top, weight: semibold, color: bone });
  name.layout(width);
  const long = name.getLongestLine();
  const left = (width - size - long) / 2;
  canvas.drawImageRectOptions(
    logo,
    Skia.XYWHRect(0, 0, logo.width(), logo.height()),
    Skia.XYWHRect(left, top + (name.getHeight() - size) / 2, size, size),
    FilterMode.Linear,
    MipmapMode.Linear,
    Skia.Paint(),
  );
  // It is laid out over the whole width, centred: moved so that it begins after the logo.
  name.paint(canvas, left + size - (width - long) / 2, top);
}
