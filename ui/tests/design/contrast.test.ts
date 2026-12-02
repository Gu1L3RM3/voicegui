import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Vitest empties imported CSS, hence the direct read (the tests' cwd is ui/).
const tokensCss = readFileSync("src/design/tokens.css", "utf8");
const stylesheets = readdirSync("src", { recursive: true, encoding: "utf8" })
  .filter((path) => path.endsWith(".css"))
  .map((path) => [path, readFileSync(`src/${path}`, "utf8")] as const);

function token(name: string): string {
  const match = tokensCss.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})\\s*;`));
  if (!match) throw new Error(`token --${name} is not a hex color in tokens.css`);
  return match[1]!.toLowerCase();
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(token(a)), luminance(token(b))].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe("palette", () => {
  it("keeps the seven approved base colors", () => {
    expect({
      cabin: token("cabin"),
      panel: token("panel"),
      paper: token("paper"),
      mist: token("mist"),
      original: token("original"),
      clone: token("clone"),
      alert: token("alert"),
    }).toEqual({
      cabin: "#1c1742",
      panel: "#29215c",
      paper: "#f3f1ff",
      mist: "#ada6d6",
      original: "#ffb547",
      clone: "#4fe0d0",
      alert: "#ff6b7a",
    });
  });

  // WCAG 2.1 AA, normal text: 4.5:1.
  const surfaces = ["cabin", "panel", "panel-raised", "well"];
  const inks = ["paper", "mist", "original", "clone", "alert"];
  it.each(surfaces.flatMap((s) => inks.map((i) => [i, s])))("%s on %s is readable (AA)", (ink, surface) => {
    expect(ratio(ink, surface)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["original", "clone", "alert", "paper"])("cabin text on a %s button is readable (AA)", (fill) => {
    expect(ratio("cabin", fill)).toBeGreaterThanOrEqual(4.5);
  });

  // WCAG 2.1 AA, components and graphics: 3:1.
  it.each(["cabin", "panel", "panel-raised", "well"])("focus ring and control outline stand out from %s", (surface) => {
    expect(ratio("paper", surface)).toBeGreaterThanOrEqual(3);
    expect(ratio("outline", surface)).toBeGreaterThanOrEqual(3);
  });

  it("only tokens.css declares colors; the rest uses the variables this test covers", () => {
    const offenders = stylesheets
      .filter(([path]) => !path.endsWith("tokens.css"))
      .filter(([, css]) => /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/.test(css))
      .map(([path]) => path);
    expect(offenders).toEqual([]);
  });
});
