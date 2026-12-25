import { alpha, shadow, tokens } from './tokens';

/** WCAG 2.x relative luminance of a `#rrggbb` colour. */
function luminance(hex: string): number {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!match) throw new Error(`not an opaque #rrggbb colour: ${hex}`);
  const [r, g, b] = match.slice(1).map((part) => {
    const channel = parseInt(part, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(foreground: string, background: string): number {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a) as [
    number,
    number,
  ];
  return (light + 0.05) / (dark + 0.05);
}

describe('tokens', () => {
  it('has exactly the agreed groups and colour names', () => {
    expect(Object.keys(tokens).sort()).toEqual(
      ['color', 'font', 'motion', 'radius', 'size', 'space'].sort(),
    );
    expect(Object.keys(tokens.color).sort()).toEqual(
      [
        'ink',
        'graphite',
        'emerald',
        'red',
        'bone',
        'muted',
        'dim',
        'glassFrom',
        'glassTo',
        'glassBorder',
        'emeraldLight',
        'emeraldDeep',
        'onEmerald',
        'redLight',
        'redOnTint',
        'sheetFrom',
        'sheetTo',
        'grabber',
        'skeleton',
        'skeletonHighlight',
        'plate',
        'plateRim',
        'plateEdge',
        'paper',
        'chart',
        'moneyBar',
        'heat',
        'black',
        'white',
      ].sort(),
    );
  });

  it('uses the approved v3 palette', () => {
    expect(tokens.color).toMatchObject({
      ink: '#0A0A0B',
      graphite: '#16181B',
      emerald: '#2EE59D',
      red: '#FF4D5E',
      bone: '#F4F4F2',
      muted: '#8B8F96',
      dim: '#5E636B',
      glassFrom: 'rgba(255,255,255,0.075)',
      glassTo: 'rgba(255,255,255,0.02)',
      glassBorder: 'rgba(255,255,255,0.085)',
      emeraldLight: '#3BF0A8',
      emeraldDeep: '#1FC47F',
      onEmerald: '#04140C',
      redLight: '#FF6372',
      redOnTint: '#FF6B79',
      sheetFrom: '#17181B',
      sheetTo: '#111214',
      grabber: '#3A3D43',
      skeleton: '#141518',
      skeletonHighlight: '#202227',
      plate: '#1C1E22',
      plateRim: '#2C2F35',
      plateEdge: '#121316',
      black: '#000000',
      white: '#FFFFFF',
    });
  });

  it.each([
    ['bone', 'ink'],
    ['muted', 'ink'],
    ['emerald', 'ink'],
    ['red', 'ink'],
    ['bone', 'graphite'],
    ['muted', 'graphite'],
    // Button labels: on both ends of the primary gradient, and ink on the danger gradient.
    ['onEmerald', 'emeraldLight'],
    ['onEmerald', 'emeraldDeep'],
    ['ink', 'redLight'],
    ['ink', 'red'],
    // Red text on a red-tinted chip, which sits on the app background.
    ['redOnTint', 'ink'],
    ['bone', 'sheetFrom'],
    ['muted', 'sheetTo'],
    // The heaviest calendar days.
    ['onEmerald', 'emerald'],
    ['onEmerald', 'red'],
  ] as const)('text colour %s on %s meets WCAG AA (4.5:1)', (foreground, background) => {
    expect(contrast(tokens.color[foreground], tokens.color[background])).toBeGreaterThanOrEqual(
      4.5,
    );
  });

  it('keeps the day numbers readable on every calendar colour', () => {
    const { heat, muted, bone, onEmerald } = tokens.color;
    expect(contrast(muted, heat.empty)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(bone, heat.low)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(onEmerald, heat.middle)).toBeGreaterThanOrEqual(4.5);
  });

  it('builds a boxShadow value from a shadow token with shadow()', () => {
    expect(shadow('button', tokens.color.emerald)).toBe('0 10px 28px rgba(46,229,157,0.28)');
  });

  it('tints a token with alpha() and rejects anything but #rrggbb and 0-1', () => {
    expect(alpha(tokens.color.emerald, 0.12)).toBe('rgba(46,229,157,0.12)');
    expect(alpha(tokens.color.black, 1)).toBe('rgba(0,0,0,1)');
    expect(() => alpha(tokens.color.glassFrom, 0.5)).toThrow(RangeError);
    expect(() => alpha(tokens.color.red, 1.5)).toThrow(RangeError);
  });

  it('names Geist as the only font family, with every bundled weight', () => {
    expect(tokens.font.family).toBe('Geist');
    expect(Object.values(tokens.font.weight).sort()).toEqual(['400', '500', '600', '700', '800']);
  });

  it('keeps motion durations positive whole milliseconds and curves as four numbers', () => {
    for (const ms of Object.values(tokens.motion.duration)) {
      expect(Number.isInteger(ms) && ms > 0).toBe(true);
    }
    for (const curve of Object.values(tokens.motion.easing)) {
      expect(curve).toHaveLength(4);
    }
  });
});
