// SPDX-License-Identifier: MIT
// Picks a colour from a cover, and keeps what is written on it readable.

const toLight = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const fromLight = (v) => { const c = Math.max(0, Math.min(1, v)); return Math.round(255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055)); };
const brightness = ([r, g, b]) => 0.2126 * toLight(r) + 0.7152 * toLight(g) + 0.0722 * toLight(b);

function contrast(a, b) {
  const [low, high] = [brightness(a), brightness(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}

// `pixels` is what a canvas gives: red, green, blue, opacity, again and again.
function mainColour(pixels) {
  const groups = new Map();
  for (let i = 0; i < pixels.length; i += 4) {
    if (pixels[i + 3] < 200) continue;
    const [r, g, b] = [pixels[i], pixels[i + 1], pixels[i + 2]];
    const key = (r >> 5) << 6 | (g >> 5) << 3 | b >> 5;
    const group = groups.get(key) || { n: 0, r: 0, g: 0, b: 0 };
    group.n++; group.r += r; group.g += g; group.b += b;
    groups.set(key, group);
  }
  let best = null;
  let bestScore = -1;
  for (const { n, r, g, b } of groups.values()) {
    const colour = [r / n, g / n, b / n];
    const strength = (Math.max(...colour) - Math.min(...colour)) / 255;
    const score = Math.sqrt(n) * (0.05 + strength);
    if (score > bestScore) { bestScore = score; best = colour; }
  }
  return best && best.map(Math.round);
}

const TEXT_ON_DARK = [246, 239, 232];
const TEXT_ON_LIGHT = [36, 28, 23];

// The cover's colour, moved towards black or white until text can be read on it.
function headerColour(colour, dark) {
  const text = dark ? TEXT_ON_DARK : TEXT_ON_LIGHT;
  const towards = dark ? 0 : 255;
  let mix = dark ? 0.25 : 0.35;
  let result;
  do {
    result = colour.map((v) => Math.round(v + (towards - v) * mix));
    mix += 0.04;
  } while (contrast(result, text) < 4.6 && mix < 1);
  return result;
}

// ---- quiet versions, for large areas and many tiles side by side

// All of them equally light and at most this strong, so only the hue differs. Counted in OKLab, where the same
// step looks the same in every colour (https://bottosson.github.io/posts/oklab).
const SOFT = { light: [0.885, 0.042], dark: [0.3, 0.036] };
const GREY = 0.025; // less colour than this is none

function softened(colour, dark) {
  const [r, g, b] = colour.map(toLight);
  const [l, m, s] = [[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]]
    .map((share) => Math.cbrt(share[0] * r + share[1] * g + share[2] * b));
  const red = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s; // towards red, away from green
  const yellow = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s; // towards yellow, away from blue
  const strength = Math.hypot(red, yellow);
  if (strength < GREY) return null;
  const [lightness, most] = dark ? SOFT.dark : SOFT.light;
  const less = Math.min(1, most / strength);
  const [x, y] = [red * less, yellow * less];
  const [l2, m2, s2] = [0.3963377774 * x + 0.2158037573 * y, -0.1055613458 * x - 0.0638541728 * y, -0.0894841775 * x - 1.291485548 * y].map((v) => (lightness + v) ** 3);
  return [4.0767416621 * l2 - 3.3077115913 * m2 + 0.2309699292 * s2, -1.2684380046 * l2 + 2.6097574011 * m2 - 0.3413193965 * s2,
    -0.0041960863 * l2 - 0.7034186147 * m2 + 1.707614701 * s2].map(fromLight);
}
