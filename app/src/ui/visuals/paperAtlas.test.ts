/** @jest-environment ./jest.skia-env.js */
import { Skia, type SkCanvas, type SkTypeface } from '@shopify/react-native-skia';

import { drawSheets, recordPaper } from './drawSheets';
import { CUSTOMER, drawPaperAtlas, PAGE } from './paperAtlas';
import { dropScene, guideScene, REDACTIONS, redactScene, stackScene } from './paperScenes';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);
const { readFileSync } = jest.requireActual<{ readFileSync: (path: string) => Uint8Array }>('fs');

function font(name: string): SkTypeface {
  const bytes = new Uint8Array(readFileSync(`assets/fonts/${name}.ttf`));
  const typeface = Skia.Typeface.MakeFreeTypeFaceFromData(Skia.Data.fromBytes(bytes));
  if (!typeface) throw new Error(`cannot read ${name}`);
  return typeface;
}
const FONTS = { medium: font('Geist-Medium'), bold: font('Geist-Bold') };

describe('the paper pictures', () => {
  it.each([
    ['redact', redactScene(1, 1)],
    ['stack', stackScene(1)],
    ['guide', guideScene(4.5, 1)],
    ['drop', dropScene(0.4, 1, 5)],
  ] as const)('the %s scene has a page for every sheet, inside the picture', (scene, sheets) => {
    const picture = drawPaperAtlas(scene, FONTS, []);
    if (!picture) throw new Error('nothing drawn');
    const { image, atlas } = picture;
    for (const { cell } of sheets) expect(atlas.sheets[cell]).toBeDefined();
    for (const cell of [...atlas.sheets, atlas.back, atlas.gloss, atlas.shadow]) {
      expect(cell.x + cell.width).toBeLessThanOrEqual(image.width());
      expect(cell.y + cell.height).toBeLessThanOrEqual(image.height());
    }
  });

  it('names the button on the phone as Zomato does', () => {
    const surface = Skia.Surface.Make(1, 1);
    if (!surface) throw new Error('nothing to draw on');
    const canvas = Object.getPrototypeOf(surface.getCanvas()) as SkCanvas;
    const write = jest.spyOn(canvas, 'drawText');
    drawPaperAtlas('guide', FONTS, []);
    const words = write.mock.calls.map(([text]) => text);
    expect(words).toContain('Invoice');
    expect(words).not.toContain('Get invoice');
    write.mockRestore();
  });

  it('hides the whole of every personal line under its black bar', () => {
    const text = Skia.Font(FONTS.medium, CUSTOMER.size);
    const over = CUSTOMER.lines.map((line, index) => {
      const widths = text.getGlyphWidths(text.getGlyphIDs(line));
      const end = CUSTOMER.x + widths.reduce((sum, width) => sum + width, 0);
      const bar = REDACTIONS[index];
      return bar ? (bar.left + bar.width) * PAGE.width - end : -Infinity;
    });
    expect(Math.min(...over)).toBeGreaterThanOrEqual(8);
  });

  it('draws the sheets of a scene onto a canvas, and nothing for none', () => {
    const picture = drawPaperAtlas('stack', FONTS, []);
    const surface = Skia.Surface.Make(36, 30);
    if (!picture || !surface) throw new Error('nothing drawn');
    const canvas = surface.getCanvas();
    const draw = jest.spyOn(canvas, 'drawVertices');
    const view = { width: 36, height: 30, zoom: 1.5 };
    drawSheets(canvas, [], view, picture);
    expect(draw).not.toHaveBeenCalled();
    drawSheets(canvas, stackScene(1), view, picture);
    expect(draw).toHaveBeenCalledTimes(1);
  });

  it('records one moment of a scene as a picture', () => {
    const picture = drawPaperAtlas('redact', FONTS, []);
    if (!picture) throw new Error('nothing drawn');
    const moment = { at: 1, seconds: 1, total: 0 };
    const recorded = recordPaper('redact', moment, { width: 36, height: 30, zoom: 1.5 }, picture);
    expect(recorded.serialize()?.length).toBeGreaterThan(100);
  });
});
