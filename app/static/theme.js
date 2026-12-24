// Background color and reading font. Loaded before the page is drawn, so both are right from the start.
// Each row is a dark color and the light one that goes with it.
const PAIRS = [
  [["Green", "#185c4c"], ["Mint", "#dcefe5"]],
  [["Blue", "#1c4468"], ["Sky", "#dfebf6"]],
  [["Plum", "#4d315a"], ["Lilac", "#ebe3f3"]],
  [["Burgundy", "#652a37"], ["Blush", "#f7e4e2"]],
  [["Charcoal", "#34393b"], ["Paper", "#f4ecd9"]],
  [["Black", "#101112"], ["White", "#ffffff"]],
];
const BACKGROUNDS = PAIRS.flat();
const DEFAULT_BACKGROUND = "#185c4c";

const channels = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const toHex = rgb => "#" + rgb.map(c => Math.round(Math.min(255, Math.max(0, c))).toString(16).padStart(2, "0")).join("");
const mix = (a, b, share) => { const x = channels(a), y = channels(b); return toHex(x.map((c, i) => c + (y[i] - c) * share)); };
const luminance = hex => channels(hex).map(c => (c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
  .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

/** A deep shade of the same hue, for buttons and the logo on a light background. White and grays have no hue, so they get the icon's green. */
function deepen(color) {
  const rgb = channels(color), max = Math.max(...rgb), min = Math.min(...rgb);
  if (max - min < 6) return "#1f4a3f";
  // Stretch the color to full strength, soften it, then darken it until white text is easy to read on it.
  let deep = mix(toHex(rgb.map(c => (c - min) / (max - min) * 255)), "#808080", 0.52);
  while (contrast(deep, "#ffffff") < 7.5) deep = mix(deep, "#000000", 0.04);
  return deep;
}
const isDark = color => luminance(color) < 0.3;

/** Every color on the page, worked out from the background so that text stays readable on it. */
function themeFor(color) {
  const dark = isDark(color), ink = dark ? "#fbf8ee" : mix(color, "#0c1210", 0.93);
  let top = color;
  // Mid-tones are too close to any text color, so they shift just far enough to read comfortably.
  while (contrast(top, ink) < 7) top = mix(top, dark ? "#000000" : "#ffffff", 0.04);
  if (color === DEFAULT_BACKGROUND) return { dark, top, bg: "#0a3027", panel: "#06211a", ink, soft: "#dcebe2", line: "#3f8271", accent: "#f7f2e4", "on-accent": "#0e4438", mark: "#256f5c" };
  if (dark) {
    let mark = mix(top, "#ffffff", 0.2);
    while (contrast(mark, ink) < 4.5) mark = mix(mark, "#000000", 0.05);
    return { dark, top, bg: mix(top, "#000000", 0.5), panel: mix(top, "#000000", 0.66), ink, soft: mix(ink, top, 0.15),
      line: mix(top, "#ffffff", 0.28), accent: "#f7f2e4", "on-accent": mix(top, "#000000", 0.4), mark };
  }
  return { dark, top, bg: mix(top, "#8a8268", 0.12), panel: mix(top, "#ffffff", 0.65), ink, soft: mix(ink, top, 0.2),
    line: mix(top, "#4a4536", 0.3), accent: deepen(color), "on-accent": "#ffffff", mark: "rgb(0 0 0 / .1)" };  // see-through, so it tints whatever the background is
}

function setBackground(color) {
  const { dark, ...colors } = themeFor(color), root = document.documentElement;
  for (const [name, value] of Object.entries(colors)) root.style.setProperty("--" + name, value);
  root.dataset.mode = dark ? "dark" : "light";
  root.style.colorScheme = dark ? "dark" : "light";
  // The Mac app reads this to color its title bar.
  document.querySelector('meta[name="theme-color"]').content = colors.top;
}

const validColor = (saved, otherwise) => /^#[0-9a-f]{6}$/.test(saved) ? saved : otherwise;
const savedBackground = () => validColor(localStorage.background, DEFAULT_BACKGROUND);
/** The color to switch to for the other mode: this one's partner. A color of your own gets the partner of whichever is closest to it. */
function partner(color) {
  const from = isDark(color) ? 0 : 1, far = hex => Math.hypot(...channels(hex).map((c, i) => c - channels(color)[i]));
  return PAIRS.reduce((best, pair) => far(pair[from][1]) < far(best[from][1]) ? pair : best)[1 - from][1];
}
/** Switches mode. Switching straight back returns to a color of your own, too. */
function otherModeBackground() {
  const now = savedBackground();
  const next = localStorage.switchedTo === now ? validColor(localStorage.switchedFrom, partner(now)) : partner(now);
  localStorage.switchedFrom = now;
  localStorage.switchedTo = next;
  return next;
}
setBackground(savedBackground());

// Name, font, size, style and weight. Sizes differ so that they all look about equally large. Josefin Sans,
// Lexend, Nunito and Quicksand are in the fonts folder; the rest come with macOS.
const FONTS = [
  ["Baskerville", "Baskerville, Georgia, serif", 21.5, "Serif", 400],
  ["Charter", "Charter, Georgia, serif", 19, "Serif", 400],
  ["Georgia", "Georgia, serif", 18.5, "Serif", 400],
  ["Iowan Old Style", '"Iowan Old Style", Georgia, serif', 19.5, "Serif", 400],
  ["New York", 'ui-serif, "New York", Georgia, serif', 19, "Serif", 400],
  ["Palatino", "Palatino, Georgia, serif", 19.5, "Serif", 400],
  ["Avenir Next", '"Avenir Next", system-ui, sans-serif', 18.5, "Sans-serif", 400],
  ["Helvetica Neue", '"Helvetica Neue", Helvetica, sans-serif', 18, "Sans-serif", 400],
  ["Josefin Sans Thin", '"Josefin Sans", system-ui, sans-serif', 22, "Sans-serif", 100],
  ["Josefin Sans", '"Josefin Sans", system-ui, sans-serif', 21, "Sans-serif", 400],
  ["Lexend", "Lexend, system-ui, sans-serif", 17.5, "Sans-serif", 400],
  ["Nunito ExtraLight", "Nunito, system-ui, sans-serif", 19, "Sans-serif", 200],
  ["Nunito", "Nunito, system-ui, sans-serif", 19, "Sans-serif", 400],
  ["Nunito SemiBold", "Nunito, system-ui, sans-serif", 19, "Sans-serif", 600],
  ["Quicksand", "Quicksand, system-ui, sans-serif", 19, "Sans-serif", 400],
  ["San Francisco", "system-ui, sans-serif", 18, "Sans-serif", 400],
  ["Trebuchet", '"Trebuchet MS", system-ui, sans-serif', 18, "Sans-serif", 400],
  ["Verdana", "Verdana, sans-serif", 17, "Sans-serif", 400],
];
const savedFont = () => FONTS.find(f => f[0] === localStorage.font) || FONTS.find(f => f[0] === "Charter");
// The size chosen is Charter's. Other fonts are scaled to match, since some look bigger than others at the same size.
const SMALLEST = 10, LARGEST = 24, USUAL_SIZE = 19;
const savedSize = () => Math.min(LARGEST, Math.max(SMALLEST, Math.round(+localStorage.textSize) || USUAL_SIZE));
function setFont([, family, size, , weight]) {
  const px = +(size * savedSize() / USUAL_SIZE).toFixed(2);
  document.documentElement.style.setProperty("--reading-font", `${weight} ${px}px/1.7 ${family}`);
}
setFont(savedFont());
