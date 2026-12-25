/**
 * The one picture all sheets of a paper scene are cut from: invented invoices, the phone with its
 * list of orders, and the small helper cells (paper's reverse, a shadow, white). Drawn once, on
 * the processor, then only sampled. Every name, address and number here is made up.
 */
import {
  ClipOp,
  FilterMode,
  MipmapMode,
  PaintStyle,
  Skia,
  TileMode,
  type SkCanvas,
  type SkImage,
  type SkTypeface,
} from '@shopify/react-native-skia';

import { alpha, tokens } from '../tokens';
import type { AtlasCell, PaperAtlas } from './paperMesh';
import { CELLS, REDACTIONS, type PaperScene } from './paperScenes';
import { grainEffect } from './shaders';

/** Pages are laid out on this grid (A4 at 1024 wide) and scaled into their atlas cell. */
export const PAGE = { width: 1024, height: 1413 };
/** Space round each cell, so that a sheet's edge never picks up its neighbour. */
const GUTTER = 8;
const HELPER = 128;
type Box = [x: number, y: number, width: number, height: number];
/** The phone's outline on its page. */
const PHONE = { frame: [150, 6, 724, 1400] as Box, corner: 110 };

const { paper } = tokens.color;

export type PaperFonts = { medium: SkTypeface; bold: SkTypeface };

type Invoice = {
  number: string;
  date: string;
  restaurant: string;
  lines: [item: string, amount: string][];
  total: string;
};

const INVOICES: Invoice[] = [
  {
    number: 'No. 7741129',
    date: '18 Dec 2026',
    restaurant: 'Dum Pukht House',
    lines: [
      ['Paneer Butter Masala', '339.00'],
      ['Butter Naan x 2', '98.00'],
      ['Delivery fee', '29.00'],
      ['Platform fee', '10.00'],
      ['Packaging', '14.60'],
      ['Taxes', '35.40'],
      ['Discount', '-40.00'],
    ],
    total: '486.00',
  },
  {
    number: 'No. 7739802',
    date: '22 Dec 2026',
    restaurant: 'Brew Lab',
    lines: [
      ['Cold Coffee', '181.00'],
      ['Delivery fee', '21.00'],
      ['Platform fee', '10.00'],
    ],
    total: '212.00',
  },
  {
    number: 'No. 7702214',
    date: '14 Dec 2026',
    restaurant: 'Mishra Snacks',
    lines: [
      ['Samosa x 4', '152.00'],
      ['Delivery fee', '17.00'],
      ['Platform fee', '10.00'],
      ['Taxes', '11.00'],
    ],
    total: '190.00',
  },
];
/** An invented customer. Every line must fit under its bar in `REDACTIONS`. */
export const CUSTOMER = {
  lines: ['Rahul Sharma', 'Flat 12, Green Park, Jaipur', '98290 00000'],
  x: 72,
  size: 33,
};
const ORDER_TOTALS = ['₹486', '₹212', '₹298', '₹312'];

function fill(color: string) {
  const paint = Skia.Paint();
  paint.setAntiAlias(true);
  paint.setStyle(PaintStyle.Fill);
  paint.setColor(Skia.Color(color));
  return paint;
}

function box(canvas: SkCanvas, [x, y, width, height]: Box, color: string, radius = 0) {
  canvas.drawRRect(Skia.RRectXY(Skia.XYWHRect(x, y, width, height), radius, radius), fill(color));
}

type TextStyle = { size?: number; bold?: boolean; color?: string; right?: boolean };

function writer(canvas: SkCanvas, fonts: PaperFonts) {
  return (
    text: string,
    x: number,
    y: number,
    { size = 30, bold = false, color = paper.ink, right = false }: TextStyle = {},
  ) => {
    const font = Skia.Font(bold ? fonts.bold : fonts.medium, size);
    const width = right
      ? font.getGlyphWidths(font.getGlyphIDs(text)).reduce((sum, glyph) => sum + glyph, 0)
      : 0;
    canvas.drawText(text, x - width, y, fill(color), font);
  };
}

function drawInvoice(canvas: SkCanvas, fonts: PaperFonts, invoice: Invoice, redacted: boolean) {
  const write = writer(canvas, fonts);
  const quiet = { size: 26, color: paper.quiet };
  box(canvas, [0, 0, PAGE.width, PAGE.height], paper.page);
  write('Tax invoice', 72, 132, { size: 62, bold: true });
  write(invoice.number, 952, 120, { size: 28, color: paper.quiet, right: true });
  write(invoice.date, 952, 158, { size: 28, color: paper.quiet, right: true });
  box(canvas, [72, 196, 880, 4], paper.ink);
  write(invoice.restaurant, 72, 262, { size: 38, bold: true });
  write('Customer', 72, 346, quiet);
  CUSTOMER.lines.forEach((line, index) =>
    write(line, CUSTOMER.x, 396 + index * 52, { size: CUSTOMER.size }),
  );
  if (redacted) {
    for (const { left, top, width, height } of REDACTIONS) {
      const bar: [number, number, number, number] = [
        left * PAGE.width,
        top * PAGE.height,
        width * PAGE.width,
        height * PAGE.height,
      ];
      box(canvas, bar, paper.redaction, 8);
    }
  }
  box(canvas, [72, 560, 880, 2], paper.rule);
  write('Item', 72, 612, quiet);
  write('Amount', 952, 612, { ...quiet, right: true });
  invoice.lines.forEach(([item, amount], index) => {
    const y = 682 + index * 66;
    write(item, 72, y, { size: 35, bold: index < 2 });
    write(amount, 952, y, { size: 35, bold: index < 2, right: true });
    box(canvas, [72, y + 24, 880, 2], paper.ruleSoft);
  });
  box(canvas, [72, 1160, 880, 4], paper.ink);
  write('Total paid', 72, 1236, { size: 48, bold: true });
  write(`₹${invoice.total}`, 952, 1236, { size: 48, bold: true, right: true });
  write('This is a computer generated invoice.', 72, 1336, { size: 24, color: paper.faint });

  const grain = Skia.Paint();
  grain.setShader(grainEffect.makeShader([]));
  canvas.drawRect(Skia.XYWHRect(0, 0, PAGE.width, PAGE.height), grain);
}

/** A plain phone with a list of orders: our own drawing, no other app's look. */
function drawPhone(canvas: SkCanvas, fonts: PaperFonts, photos: SkImage[], chosen: number | null) {
  const write = writer(canvas, fonts);
  const { bone, ink } = tokens.color;
  box(canvas, PHONE.frame, paper.phoneRim, PHONE.corner);
  box(canvas, [164, 20, 696, 1372], paper.phoneBezel, 98);
  box(canvas, [182, 38, 660, 1336], paper.phoneScreen, 82);
  write('Your orders', 232, 170, { size: 54, bold: true, color: bone });
  ORDER_TOTALS.forEach((total, index) => {
    const y = 226 + index * 268;
    const picked = index === chosen;
    box(canvas, [214, y, 596, 238], picked ? bone : paper.phoneRow, 44);
    const photo = photos[index];
    if (photo) {
      const side = 190;
      const scale = Math.max(side / photo.width(), side / photo.height());
      const [width, height] = [side / scale, side / scale];
      canvas.save();
      const frame = Skia.XYWHRect(238, y + 24, side, side);
      canvas.clipRRect(Skia.RRectXY(frame, 32, 32), ClipOp.Intersect, true);
      canvas.drawImageRectOptions(
        photo,
        Skia.XYWHRect((photo.width() - width) / 2, (photo.height() - height) / 2, width, height),
        frame,
        FilterMode.Linear,
        MipmapMode.Linear,
      );
      canvas.restore();
    }
    write(total, 462, y + 106, { size: 50, bold: true, color: picked ? ink : bone });
    if (picked) {
      box(canvas, [462, y + 140, 250, 58], ink, 22);
      write('Get invoice', 500, y + 181, { size: 32, bold: true, color: bone });
    } else {
      box(canvas, [462, y + 140, 210, 20], paper.phoneLine, 10);
    }
  });
}

/** What each of a scene's pages shows, in the order of `CELLS`. */
function pagesOf(
  scene: PaperScene,
  fonts: PaperFonts,
  photos: SkImage[],
): ((canvas: SkCanvas) => void)[] {
  const invoice = (index: number, redacted: boolean) => (canvas: SkCanvas) =>
    drawInvoice(canvas, fonts, INVOICES[index] as Invoice, redacted);
  switch (scene) {
    case 'redact':
      return [invoice(0, false), invoice(0, true)];
    case 'guide':
      return [
        (canvas) => drawPhone(canvas, fonts, photos, null),
        (canvas) => drawPhone(canvas, fonts, photos, 0),
        invoice(0, false),
      ];
    default:
      return Array.from({ length: CELLS.invoices }, (_, index) => invoice(index, false));
  }
}

export type PaperPicture = { image: SkImage; atlas: PaperAtlas };

/** Draws a scene's atlas. Null only when the phone is out of memory for it. */
export function drawPaperAtlas(
  scene: PaperScene,
  fonts: PaperFonts,
  photos: SkImage[],
): PaperPicture | null {
  const pages = pagesOf(scene, fonts, photos);
  const width = tokens.size.paper.page;
  const scale = width / PAGE.width;
  const height = Math.round(PAGE.height * scale);
  const sheets: AtlasCell[] = pages.map((_, index) => ({
    x: GUTTER + index * (width + GUTTER * 2),
    y: GUTTER,
    width,
    height,
  }));
  const helper = (index: number): AtlasCell => ({
    x: GUTTER + index * (HELPER + GUTTER * 2),
    y: height + GUTTER * 3,
    width: HELPER,
    height: HELPER,
  });
  const atlas: PaperAtlas = { sheets, back: helper(0), gloss: helper(1), shadow: helper(2) };

  const surface = Skia.Surface.Make(
    pages.length * (width + GUTTER * 2),
    height + HELPER + GUTTER * 4,
  );
  if (!surface) return null;
  const canvas = surface.getCanvas();
  pages.forEach((draw, index) => {
    const cell = sheets[index] as AtlasCell;
    canvas.save();
    canvas.translate(cell.x, cell.y);
    canvas.scale(scale, scale);
    draw(canvas);
    canvas.restore();
  });
  // Filled into the gutter, so the page's reverse has no pale rim.
  const [spill, side] = [GUTTER / 2, HELPER + GUTTER];
  box(canvas, [atlas.back.x - spill, atlas.back.y - spill, side, side], paper.back);
  // The gloss covers the phone and nothing else: its outline, squeezed into the small cell.
  canvas.save();
  canvas.translate(atlas.gloss.x, atlas.gloss.y);
  canvas.scale(HELPER / PAGE.width, HELPER / PAGE.height);
  box(canvas, PHONE.frame, tokens.color.white, PHONE.corner);
  canvas.restore();
  drawShadow(canvas, atlas.shadow);
  const image = surface.makeImageSnapshot();
  surface.dispose();
  return { image, atlas };
}

/** A dark blot that is solid in the middle and gone at the edges. */
function drawShadow(canvas: SkCanvas, { x, y, width, height }: AtlasCell) {
  const paint = Skia.Paint();
  const blur = width / 8;
  paint.setColor(Skia.Color(alpha(tokens.color.black, 1)));
  paint.setImageFilter(Skia.ImageFilter.MakeBlur(blur, blur, TileMode.Decal, null));
  const inset = blur * 2;
  canvas.drawRect(
    Skia.XYWHRect(x + inset, y + inset, width - inset * 2, height - inset * 2),
    paint,
  );
}
