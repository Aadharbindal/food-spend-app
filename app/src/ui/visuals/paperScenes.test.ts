import {
  dropScene,
  guideEnd,
  guideScene,
  guideSeconds,
  redactScene,
  redactShare,
  sheetsAt,
  sheetsGone,
  stackScene,
} from './paperScenes';

/** How much of the page (from the left) each black bar covers. */
const barWidths = (share: number) =>
  redactScene(0, share)
    .slice(1)
    .map(({ part }) => (part ? part.right - part.left : 0));

describe('redact', () => {
  it('draws the name, address and phone bars one after another', () => {
    expect(barWidths(0)).toEqual([]);
    expect(barWidths(0.5)).toHaveLength(2);
    const done = barWidths(1);
    expect(done).toHaveLength(3);
    // The bar under way is still shorter than it will be.
    expect(barWidths(0.5)[1]).toBeLessThan(done[1] as number);
    expect(barWidths(0.5)[0]).toBeCloseTo(done[0] as number);
  });

  it('starts clear, ends covered and starts again', () => {
    expect(redactShare(0)).toBe(0);
    expect(redactShare(4)).toBe(1);
    expect(redactShare(9.5)).toBe(0);
  });
});

describe('stack', () => {
  it('fans three different invoices, each casting a shadow on those behind', () => {
    const sheets = stackScene(0);
    expect(new Set(sheets.map(({ cell }) => cell)).size).toBe(3);
    const farthest = sheets.reduce((best, sheet) => (sheet.z < best.z ? sheet : best));
    expect(sheets.filter(({ shadow }) => !shadow)).toEqual([farthest]);
  });
});

describe('guide', () => {
  const phone = (seconds: number) => guideScene(seconds, 0).find(({ dark }) => dark);
  const invoice = (seconds: number) => guideScene(seconds, 0).find(({ dark }) => !dark);

  it('picks the order, takes its invoice out of the phone, then hands it over', () => {
    expect(phone(0.9)?.cell).not.toBe(phone(guideEnd(0))?.cell);
    expect(invoice(guideEnd(0))?.alpha).toBe(0);
    expect(invoice(guideEnd(1))?.alpha).toBe(1);
    expect(invoice(guideEnd(1))?.z).toBeGreaterThan(phone(guideEnd(1))?.z ?? 0);
    expect(phone(guideEnd(2))?.alpha).toBeLessThan(0.2);
    expect(invoice(guideEnd(2))?.alpha).toBe(1);
  });

  it('plays a chosen step and holds at its end, or loops through all three', () => {
    expect(guideSeconds(1, 0)).toBeGreaterThan(guideEnd(0));
    expect(guideSeconds(1, 60)).toBe(guideEnd(1));
    expect(guideSeconds(undefined, 2)).toBe(2);
    expect(guideSeconds(undefined, 12)).toBeLessThan(2);
    // A step out of range is the nearest real one.
    expect(guideSeconds(9, 60)).toBe(guideEnd(2));
  });
});

describe('drop', () => {
  it('drops one sheet per file and leaves the rest waiting', () => {
    const lowest = (gone: number) => Math.min(...dropScene(gone, 0, 3).map(({ y }) => y));
    expect(dropScene(0, 0, 3)).toHaveLength(3);
    expect(lowest(0.6)).toBeLessThan(lowest(0));
    expect(dropScene(1, 0, 3)).toHaveLength(2);
    expect(dropScene(3, 0, 3)).toHaveLength(0);
  });

  it('never draws more than five sheets, however many files there are', () => {
    expect(dropScene(0, 0, 40).length).toBeLessThanOrEqual(5);
    expect(dropScene(20, 0, 40).length).toBeLessThanOrEqual(5);
  });

  it('loops through a pile on its own', () => {
    expect(sheetsGone(0, 5)).toBe(0);
    expect(sheetsGone(3.5, 5)).toBeCloseTo(2);
    expect(sheetsGone(1000, 5)).toBeLessThanOrEqual(7);
  });
});

it('draws the falling sheet over the whole pile, never through it', () => {
  const sheets = dropScene(0.45, 0, 5);
  const [falling, ...waiting] = [...sheets].reverse();
  expect(falling?.nearer).toBeGreaterThan(0.5);
  expect(waiting.every(({ nearer = 0 }) => nearer === 0)).toBe(true);
});

it('poses each scene from the numbers the worker is sent', () => {
  const moment = { at: 0.6, seconds: 2, total: 3 };
  expect(sheetsAt('redact', moment)).toEqual(redactScene(2, 0.6));
  expect(sheetsAt('stack', moment)).toEqual(stackScene(2));
  expect(sheetsAt('guide', moment)).toEqual(guideScene(0.6, 2));
  expect(sheetsAt('drop', moment)).toEqual(dropScene(0.6, 2, 3));
});
