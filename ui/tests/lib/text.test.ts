import { describe, expect, it } from "vitest";
import { excerpt, textLength } from "../../src/lib/text";

describe("text", () => {
  it("counts characters like the engine: no surrounding spaces and one emoji counts as one", () => {
    expect(textLength("  hey 👋  ")).toBe(5);
    expect(textLength("   ")).toBe(0);
  });

  it("shortens a long text to one line", () => {
    expect(excerpt("Bom dia,\n\n pessoal", 40)).toBe("Bom dia, pessoal");
    expect(excerpt("abcdefghij", 6)).toBe("abcde…");
  });
});
