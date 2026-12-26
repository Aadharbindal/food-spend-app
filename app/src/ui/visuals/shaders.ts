/**
 * The live-drawn parts of the realistic look (spec 5.2), as SkSL: steam over hot food, the water
 * under the upload-done tile, the glossy money bar, and the table of the opening film. Ported from the approved sample
 * (docs/design/m3/render3d/), whose numbers they keep.
 *
 * Positions are in dp, y down (Skia's canvas); each `main` turns them into the sample's own space.
 * Colours that mean something (the app background, the bar's parts) arrive as uniforms built from
 * the tokens; the small RGB constants left here are light, not palette.
 */
import { Skia, type SkRuntimeEffect } from '@shopify/react-native-skia';

/** Smooth value noise and its four-octave sum. `fall` is 1 up to `a`, 0 from `b` on. */
const NOISE = `
float h(float2 p) {
  float3 q = fract(float3(p.xyx) * .1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
float n(float2 p) {
  float2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(mix(h(i), h(i + float2(1, 0)), f.x), mix(h(i + float2(0, 1)), h(i + float2(1, 1)), f.x), f.y);
}
float fb(float2 p) {
  float a = .5, s = 0.;
  for (int i = 0; i < 4; i++) {
    s += a * n(p);
    p = float2(1.6 * p.x - 1.2 * p.y, 1.2 * p.x + 1.6 * p.y);
    a *= .5;
  }
  return s;
}
float fall(float a, float b, float x) { return 1. - smoothstep(a, b, x); }
`;

/**
 * `look(at)`: the turning object at a point of its picture (pixels), `ahead` frames after the
 * decoded one. Written once here for each picture a shader looks into. The motion map under the picture (framePack.ts) says where each part comes from,
 * so in-between moments are the same sharp picture, moved.
 */
const lookInto = (name: string, sheet: string, ahead: string) => `
uniform shader ${sheet};
uniform float ${ahead};
float4 ${name}(float2 at) {
  float2 cell = clamp(at / size * map.yz, float2(.5), map.yz - .5);
  float right = ${sheet}.eval(cell + float2(0, map.x)).g;
  float down = ${sheet}.eval(cell + float2(map.y, map.x)).g;
  float2 motion = (float2(right, down) * 255. - 128.) / 127. * reach;
  return float4(${sheet}.eval(clamp(at + motion * ${ahead}, float2(.5), size - .5)));
}`;

const LOOK = `
uniform float2 size;       // the picture, in pixels
uniform float3 map;        // the map's top edge and its panels' width and height
uniform float reach;
${lookInto('look', 'sheet', 'ahead')}
`;

const BOWL = `
${LOOK}
uniform float4 box; // where the picture goes: x, y, width, height
half4 main(float2 xy) {
  float2 at = (xy - box.xy) / box.zw;
  float edge = length(at * 2. - 1.);
  // Fades into the app's background, so no frame shows round the scene.
  float a = 1. - clamp((edge - .84) / .16, 0., 1.);
  if (a <= 0.) return half4(0);
  return half4(half3(look(at * size).rgb) * a, a);
}`;

const STEAM = `
uniform float2 R; // canvas size
uniform float t;  // seconds
${NOISE}
// Thin sheets of warped noise that rise, widen and fade.
float wisp(float2 q, float x0, float sd, float sp) {
  float y = q.y, T = mod(t, 900.) * sp + sd * 7.;
  float bend = (fb(float2(y * 2.1 - T * .55, sd * 3.)) - .47) * (.08 + y * .62);
  float w = .030 + y * .115;
  float dx = (q.x - x0 - bend) / w;
  float2 c = float2(dx * .75 + sd * 9., y * 3.4 - T);
  c += 1.5 * float2(fb(c * .7 + sd), fb(c * .7 + sd + 4.7)) - .7;
  float d = 1. - abs(2. * fb(c) - 1.);
  d = pow(max(d, 0.), 3.2); // ridges read as curling threads
  return d * exp(-dx * dx * 1.1) * smoothstep(0., .13, y) * fall(.34, .92, y + .14 * n(float2(T * .4, sd)));
}
half4 main(float2 xy) {
  float2 v = float2(xy.x / R.x, 1. - xy.y / R.y);
  float2 q = float2(v.x - .5, (v.y - .10) * R.y / R.x);
  float a = wisp(q, -.15, 1.3, .42) * .85 + wisp(q, .02, 2.7, .50) + wisp(q, .17, 4.1, .38) * .8;
  a = 1. - exp(-a * .62);
  a *= fall(.3, .5, abs(q.x));
  return half4(half3(.97, .965, .95) * a, a) * .62;
}`;

const WATER = `
${LOOK}
${lookInto('lookLast', 'last', 'aheadLast')}
uniform float fresh;  // how far this frame's light has taken over from the last one's
uniform float2 R;     // canvas size
uniform float3 box;   // the tile's centre and half size
uniform float4 bg;    // the app background
uniform float t, land, al, sheen, rich; // rich 0: no lit crests, glints or sparks (low RAM)
${NOISE}
float4 tileAt(float2 p) {
  float2 u = (p - box.xy) / box.z * .5 + .5;
  if (u.x < 0. || u.y < 0. || u.x > 1. || u.y > 1.) return float4(0);
  float4 now = look(u * size);
  // Both show the tile in the same place, so its edges stay sharp and only the light dissolves.
  return (fresh < 1. ? mix(lookLast(u * size), now, fresh) : now) * al;
}
half4 main(float2 p) {
  float W = R.x;
  float3 col = bg.rgb;
  float hz = .30 * W, base = .765 * W; // horizon and the point under the tile
  if (p.y > hz) {
    float dz = (base - hz) / (p.y - hz);
    float2 P = float2((p.x - W * .5) / W * dz, (dz - 1.) * (base - hz) / W * 1.9);
    float r = length(P);
    float2 dir = P / max(r, 1e-3);
    float s = 0., cr = 0.;
    // Steady rings, plus one strong ring when the tile lands.
    float k = 52.;
    float ph = k * r - t * 3.1;
    float e = exp(-r * 3.) * smoothstep(.02, .16, r) * al;
    s += cos(ph) * e * .75;
    cr += pow(max(0., sin(ph)), 5.) * e;
    float c = land * .55;
    float ring = (r - c) / .075;
    float g = exp(-ring * ring) * exp(-land * 1.15);
    s += cos(k * .8 * (r - c)) * g * 2.6;
    cr += g * 1.25;
    s += (fb(P * float2(11., 20.) + t * .22) - .47) * .6 * exp(-r * 1.1);
    float2 off = float2(dir.x * s * 15., s * 20.) * W / 370.;
    float2 m = float2(p.x, 2. * (base + .012 * W) - p.y) + off;
    float4 a = tileAt(m);
    float depth = (p.y - base) / (W * .36);
    a *= smoothstep(base - .01 * W, base + .05 * W, p.y + off.y * .5);
    col += a.rgb * .62 * exp(-max(depth, 0.) * 2.1);
    float near = smoothstep(hz, hz + .30 * W, p.y) * fall(R.y - .16 * W, R.y, p.y);
    col += float3(.10, .86, .52) * cr * near * .55 * rich;
    col += float3(.75, 1., .90) * pow(max(0., s * .5 * dot(dir, float2(-.35, .94)) + .18), 6.) * near * 2.2 * rich;
    col += float3(.05, .42, .25) * exp(-r * 7.) * near * al * .55;
    col *= 1. - .55 * exp(-r * r * 70.) * al;
  }
  // A few sparks drifting up out of the water.
  if (rich > 0.) {
    for (int i = 0; i < 16; i++) {
      float f = float(i), u = fract(t * (.05 + .035 * h(float2(f, 3.))) + h(float2(f, 9.)));
      float2 q = float2(W * (.5 + (h(float2(f, 1.)) - .5) * .86 + .03 * sin(t * .7 + f)), base + .06 * W - u * W * .74);
      float z = (.7 + 1.3 * h(float2(f, 5.))) * W / 370.;
      col += float3(.25, 1., .65) * exp(-dot(p - q, p - q) / (z * z)) * sin(u * 3.14) * .8 * al;
    }
  }
  float4 a = tileAt(p);
  float L = dot(a.rgb, float3(.3, .6, .1));
  float band = (p.x - box.x) * .9 + (p.y - box.y) * .45 - (sheen * 3.2 - 1.6) * box.z;
  a.rgb += a.a * float3(.8, 1., .92) * exp(-band * band / (box.z * box.z * .018)) * .55 * smoothstep(.05, .3, L);
  col = col * (1. - a.a) + a.rgb;
  return half4(half3(clamp(col, 0., 1.)), 1);
}`;

const LAUNCH = `
uniform float2 size;  // the picture, in pixels
uniform shader sheet;
uniform float2 R;     // canvas size
uniform float3 box;   // the picture's centre and half size
uniform float ground; // how far under the centre the table begins to mirror
uniform float4 bg, light;
uniform float mirror, glow, land, sheen, shown; // land: seconds since the S stands, under 0 before
float4 plate(float2 p) {
  float2 u = (p - box.xy) / box.z * .5 + .5;
  if (u.x < 0. || u.y < 0. || u.x > 1. || u.y > 1.) return float4(0);
  return float4(sheet.eval(clamp(u * size, float2(.5), size - .5)));
}
half4 main(float2 p) {
  float2 d = p - R * .5;
  float3 col = bg.rgb + light.rgb * .075 * glow * shown * exp(-dot(d / float2(166, 140), d / float2(166, 140)));
  float under = d.y - ground;
  if (under > -60.) {
    // The rings the landing sends over the table, seen from slightly above.
    float r = length(float2(d.x, (under - 17.) / .24));
    for (int i = 0; i < 3; i++) {
      float late = float(i) * .09, q = (land + .03 - late) / .62;
      if (q <= 0. || q >= 1.) continue;
      float out1 = 1. - q, x = (r - (27. + 200. * (1. - out1 * out1 * out1))) / (3.3 + 6. * q);
      col += light.rgb * exp(-x * x) * .34 * pow(out1, 1.6) * (1. - late * 2.5) * shown;
    }
  }
  if (under > 0.) {
    // The mirror image: soft, and gone a little way down.
    float2 m = float2(p.x, 2. * (R.y * .5 + ground) - p.y);
    float4 a = (plate(m) * 2. + plate(m + float2(1.3, .8)) + plate(m - float2(1.3, .8))) * .25;
    a *= .30 * exp(-under / 52.) * mirror * shown;
    col = col * (1. - a.a) + a.rgb;
  }
  float4 a = plate(p);
  // A band of light crosses the glaze; bright glaze has less room for it.
  float x = dot((p - box.xy) / box.z * .5 + .5, float2(.55, .84)) - (.15 + 1.25 * sheen);
  float3 lit = (exp(-x * x / .002) * .30 + exp(-x * x / .017) * .05) * float3(.96, 1., .94);
  a.rgb += lit * max(float3(a.a) - a.rgb, 0.) * step(0., land) * 1.6;
  a *= shown;
  return half4(half3(clamp(col * (1. - a.a) + a.rgb, 0., 1.)), 1);
}`;

const MONEY_BAR = `
uniform float2 R;    // canvas size
uniform float px;    // one device pixel, in dp
uniform float4 ends; // right ends of food, fees, tax and discount, 0..1
uniform float pick;  // the lifted part's index, or -1
uniform float4 food, fees, tax, discount;
half4 main(float2 xy) {
  float2 p = float2(xy.x, R.y - xy.y);
  float H = R.y * .27, cy = R.y * .60, x0 = R.x * .012, x1 = R.x * .988, L = x1 - x0;
  float X = (p.x - x0) / L;
  float gap = 3.5 * R.x / 500.;
  float a = 0., b = ends.x, id = 0.;
  float3 c = food.rgb;
  if (X > ends.x) { a = ends.x; b = ends.y; id = 1.; c = fees.rgb; }
  if (X > ends.y) { a = ends.y; b = ends.z; id = 2.; c = tax.rgb; }
  if (X > ends.z) { a = ends.z; b = ends.w; id = 3.; c = discount.rgb; }
  float l = x0 + a * L + (id > 0. ? gap * .5 : 0.), r = x0 + b * L - (id < 3. ? gap * .5 : 0.);
  float hw = (r - l) * .5, mx = (l + r) * .5, rc = max(min(H * .62, hw), 1e-3);
  float up = step(abs(id - pick), .1);
  float hh = H * (1. + .16 * up);
  float yy = (p.y - cy) / hh;
  float2 q = abs(float2(p.x - mx, p.y - cy)) - float2(hw, hh) + rc;
  float d = length(max(q, 0.)) + min(max(q.x, q.y), 0.) - rc;
  float m = (1. - smoothstep(-px, px, d)) * step(px, hw);
  float ex = clamp((abs(p.x - mx) - (hw - rc)) / rc, 0., 1.);
  ex = ex * ex * sign(p.x - mx);
  float3 N = normalize(float3(ex * .8, yy * .96, sqrt(max(.05, 1. - yy * yy * .92))));
  float3 r3 = reflect(float3(0, 0, -1), N);
  if (id > 2.5) {
    float st = smoothstep(.42, .58, abs(fract((p.x + p.y) / (R.x * .018)) - .5) * 2.);
    c = mix(c * .28, c * 1.35, st);
  }
  float dif = .30 + .70 * max(0., dot(N, normalize(float3(-.2, .75, .6))));
  float3 col = c * c * dif * 1.05;
  float soft = smoothstep(.50, .60, r3.y) * (1. - smoothstep(.84, .93, r3.y));
  col += soft * float3(1., .98, .95) * (.62 + .2 * sin(p.x / R.x * 3.));
  float rim = 1. - smoothstep(-.9, -.72, r3.y);
  col += c * rim * .35;
  col += pow(max(0., dot(r3, normalize(float3(-.3, .62, .72)))), 60.) * .5;
  col = pow(max(col, 0.), float3(.4545));
  // The reflection in the dark surface below.
  float sy = cy - H * 1.16, ry = (sy - p.y) / (R.y * .32), ra = 0.;
  float3 rf = float3(0);
  if (p.y < sy && p.x > x0 && p.x < x0 + ends.w * L) {
    // No edge anywhere: it comes in under the bar, is gone before the canvas ends, and thins out
    // to both sides.
    float side = smoothstep(0., H, min(p.x - x0, x0 + ends.w * L - p.x));
    ra = smoothstep(0., .3, ry) * pow(max(0., 1. - ry / .9), 2.) * side * .22;
    rf = c;
  }
  float A = max(m, ra * .6);
  float3 o = mix(rf * ra, col, m);
  return half4(half3(min(o, float3(A))), A);
}`;

/** The fine grain of paper: a faint random darkening, one speck per pixel. */
const GRAIN = `
${NOISE}
half4 main(float2 xy) { return half4(0, 0, 0, h(floor(xy)) * .035); }`;

/** A token colour as a shader takes it: red, green, blue and alpha, 0 to 1. */
export function unitRgba(color: string): number[] {
  return Array.from(Skia.Color(color));
}

/** Skia compiles each effect once per app run; a null here is a mistake in the source above. */
function compile(name: string, source: string): SkRuntimeEffect {
  const effect = Skia.RuntimeEffect.Make(source);
  if (!effect) throw new Error(`The ${name} shader does not compile.`);
  return effect;
}

export const steamEffect = compile('steam', STEAM);
export const waterEffect = compile('water', WATER);
export const moneyBarEffect = compile('money bar', MONEY_BAR);
export const grainEffect = compile('grain', GRAIN);
export const bowlEffect = compile('bowl', BOWL);
export const launchEffect = compile('launch', LAUNCH);
