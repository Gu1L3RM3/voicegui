import { describe, expect, it } from "vitest";
import { formatBytes, formatCount, formatSeconds, formatSpeed, formatTime, formatWhen } from "../../src/lib/format";

describe("formatting", () => {
  it("shows playback time as minutes and seconds", () => {
    expect(formatTime(0)).toBe("0:00");
    expect(formatTime(7.9)).toBe("0:07");
    expect(formatTime(65)).toBe("1:05");
    expect(formatTime(Number.NaN)).toBe("0:00");
  });

  it("shows short durations with one decimal place", () => {
    expect(formatSeconds(12, "en")).toBe("12.0 s");
    expect(formatSeconds(3.25, "en")).toBe("3.3 s");
    expect(formatSeconds(12, "pt")).toBe("12,0 s");
  });

  it("shows the speed with the locale's decimal separator", () => {
    expect(formatSpeed(1, "en")).toBe("1.0×");
    expect(formatSpeed(1.25, "en")).toBe("1.25×");
    expect(formatSpeed(0.75, "pt")).toBe("0,75×");
  });

  it("shows disk usage in the unit that fits", () => {
    expect(formatBytes(0, "en")).toBe("0 KB");
    expect(formatBytes(300, "en")).toBe("1 KB");
    expect(formatBytes(512 * 1024, "en")).toBe("512 KB");
    expect(formatBytes(48.4 * 1024 ** 2, "en")).toBe("48 MB");
    expect(formatBytes(1.25 * 1024 ** 3, "en")).toBe("1.3 GB");
    expect(formatBytes(1.25 * 1024 ** 3, "pt")).toBe("1,3 GB");
  });

  it("groups thousands", () => {
    expect(formatCount(10000, "en")).toBe("10,000");
    expect(formatCount(10000, "pt")).toBe("10.000");
  });

  it("says when a speech was generated", () => {
    const now = new Date(2026, 10, 26, 15, 0, 0);
    const ago = (ms: number) => new Date(now.getTime() - ms).toISOString();
    expect(formatWhen(ago(20_000), now, "en")).toBe("just now");
    expect(formatWhen(ago(5 * 60_000), now, "en")).toBe("5 min ago");
    expect(formatWhen(ago(3 * 3600_000), now, "en")).toBe("3 h ago");
    expect(formatWhen(new Date(2026, 10, 25, 23, 0).toISOString(), now, "en")).toBe("yesterday");
    expect(formatWhen(new Date(2026, 10, 2, 9, 0).toISOString(), now, "en")).toBe("Nov 2");
    expect(formatWhen(new Date(2025, 0, 2, 9, 0).toISOString(), now, "en")).toBe("Jan 2, 2025");
  });

  it("says when a speech was generated, in Portuguese", () => {
    const now = new Date(2026, 10, 26, 15, 0, 0);
    const ago = (ms: number) => new Date(now.getTime() - ms).toISOString();
    expect(formatWhen(ago(20_000), now, "pt")).toBe("agora");
    expect(formatWhen(ago(5 * 60_000), now, "pt")).toBe("há 5 min");
    expect(formatWhen(new Date(2026, 10, 25, 23, 0).toISOString(), now, "pt")).toBe("ontem");
    expect(formatWhen(new Date(2026, 10, 2, 9, 0).toISOString(), now, "pt")).toBe("2 de nov.");
    expect(formatWhen(new Date(2025, 0, 2, 9, 0).toISOString(), now, "pt")).toBe("2 de jan. de 2025");
  });
});
