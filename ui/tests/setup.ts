import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, vi } from "vitest";
import { setLocale } from "../src/i18n/locale";

// jsdom does not play media: play/pause here only fire the events a browser would fire.
beforeEach(() => {
  if (typeof HTMLMediaElement === "undefined") return;
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event("play"));
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event("pause"));
  });
});

afterEach(() => {
  setLocale("en");
  if (typeof localStorage !== "undefined") localStorage.clear();
});
