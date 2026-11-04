import { readFileSync } from "node:fs";
const css = readFileSync("src/app/globals.css", "utf8");
function luminance(hex) {
  const [r, g, b] = hex
    .match(/[\da-f]{2}/gi)
    .map((n) => parseInt(n, 16) / 255)
    .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const pairs = [
  ["foreground", "surface"],
  ["muted", "surface"],
  ["muted", "surface-subtle"],
  ["primary-foreground", "primary"],
  ["info", "info-bg"],
  ["success", "success-bg"],
  ["warning", "warning-bg"],
  ["danger", "danger-bg"],
  ["neutral", "neutral-bg"],
  ["cancelled", "cancelled-bg"],
  ...["info", "success", "warning", "danger", "neutral", "cancelled", "foreground"].flatMap((tone) => ["surface", "surface-subtle", "background"].map((bg) => [tone, bg])),
  ["sidebar-text", "sidebar"],
  ["sidebar-muted", "sidebar"],
  ["sidebar-text", "sidebar-active"],
];
for (const [theme, pattern] of [
  ["light", /:root\s*\{([^}]+)\}/],
  ["dark", /\[data-theme=["']?dark["']?\]\s*\{([^}]+)\}/],
]) {
  const tokens = Object.fromEntries(
    [...css.match(pattern)[1].matchAll(/--([\w-]+):\s*(#[\da-f]{6})/gi)].map(
      (m) => [m[1], m[2]],
    ),
  );
  let minimum = Infinity;
  for (const [fg, bg] of pairs) {
    const a = luminance(tokens[fg]),
      b = luminance(tokens[bg]);
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < 4.5)
      throw new Error(`${theme}: ${fg}/${bg} = ${ratio.toFixed(2)} < 4.5`);
    minimum = Math.min(minimum, ratio);
  }
  console.log(
    `${theme}: ${pairs.length} text/surface pairs pass WCAG AA; minimum ${minimum.toFixed(2)}:1`,
  );
}
