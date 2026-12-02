import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { detectLocale, getLocale } from "../../src/i18n/locale";
import { en, pt } from "../../src/i18n/messages";
import { renderStudio } from "../helpers";

/** Every key path of a message catalog, with the kind of value it holds. */
function shape(value: unknown, path = ""): string[] {
  if (typeof value === "object" && value !== null) {
    return Object.entries(value).flatMap(([key, inner]) => shape(inner, `${path}.${key}`));
  }
  return [`${path}:${typeof value}`];
}

describe("interface language", () => {
  it("has the same messages in English and Portuguese", () => {
    expect(shape(pt)).toEqual(shape(en));
  });

  it("follows the system language the first time, and English otherwise", () => {
    expect(detectLocale(["pt-BR", "en-US"])).toBe("pt");
    expect(detectLocale(["de-DE", "en-GB"])).toBe("en");
    expect(detectLocale(["fr-FR"])).toBe("en");
  });

  it("switches between English and Portuguese and remembers the choice", async () => {
    const { user } = await renderStudio();
    expect(await screen.findByRole("heading", { level: 1, name: "Speak as Narrator" })).toBeInTheDocument();
    const switcher = within(screen.getByRole("group", { name: "Interface language" }));
    await user.click(switcher.getByRole("button", { name: "Português" }));
    expect(screen.getByRole("heading", { level: 1, name: "Falar como Narrator" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Vozes" })).toBeInTheDocument();
    expect(getLocale()).toBe("pt");
    expect(detectLocale(["en-US"])).toBe("pt");
    await user.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByRole("heading", { level: 1, name: "Speak as Narrator" })).toBeInTheDocument();
  });
});
