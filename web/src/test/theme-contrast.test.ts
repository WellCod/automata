// @vitest-environment node

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const stylesheet = readFileSync(join(import.meta.dirname, "../app/globals.css"), "utf8");

function luminance(hex: string) {
  const [red, green, blue] = hex.match(/[0-9a-f]{2}/gi)!.map((pair) => {
    const channel = Number.parseInt(pair, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

describe.each([
  ["claro", ":root"],
  ["escuro", ".dark"],
])("paleta do tema %s", (_, selector) => {
  const tokens = stylesheet.split(selector + " {")[1]?.split("}")[0] ?? "";

  function color(token: string) {
    const match = tokens.match(new RegExp("--" + token + ": (#[0-9a-f]{6});", "i"));
    if (!match) throw new Error("Cor ausente para " + token);
    return match[1];
  }

  function contrast(foreground: string, background: string) {
    const a = luminance(color(foreground));
    const b = luminance(color(background));
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }

  it.each([
    ["foreground", "background"],
    ["muted-foreground", "background"],
    ["muted-foreground", "card"],
    ["muted-foreground", "muted"],
    ["sidebar-primary", "sidebar-selected"],
    ["accent-foreground", "accent-solid"],
    ["warning", "warning-surface"],
  ])("mantém contraste de texto de 4,5:1 entre %s e %s", (text, surface) => {
    expect(contrast(text, surface)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["ring", "chart-1", "chart-2", "chart-error", "chart-blocked"])(
    "mantém contraste não textual de 3:1 entre %s e os cartões",
    (token) => {
      expect(contrast(token, "card")).toBeGreaterThanOrEqual(3);
    },
  );
});
