import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePolling } from "../../src/lib/usePolling";

describe("usePolling", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  const advance = (ms: number) => vi.advanceTimersByTimeAsync(ms);

  it("repeats the task at the interval while active", async () => {
    const task = vi.fn(async () => {});
    const { rerender } = renderHook(({ active }) => usePolling(task, 500, active), {
      initialProps: { active: true },
    });
    await advance(1600);
    expect(task).toHaveBeenCalledTimes(3);
    rerender({ active: false });
    await advance(2000);
    expect(task).toHaveBeenCalledTimes(3);
  });

  it("never overlaps calls: waits for the previous one to finish", async () => {
    let release = () => {};
    const task = vi.fn(() => new Promise<void>((resolve) => (release = resolve)));
    renderHook(() => usePolling(task, 100, true));
    await advance(1000);
    expect(task).toHaveBeenCalledTimes(1);
    release();
    await advance(100);
    expect(task).toHaveBeenCalledTimes(2);
  });

  it("keeps trying after a failure", async () => {
    const task = vi.fn(() => Promise.reject(new Error("rede")));
    renderHook(() => usePolling(task, 100, true));
    await advance(350);
    expect(task).toHaveBeenCalledTimes(3);
  });

  it("stops on unmount and tells the running task", async () => {
    let alive: () => boolean = () => true;
    let release = () => {};
    const task = vi.fn((isCurrent: () => boolean) => {
      alive = isCurrent;
      return new Promise<void>((resolve) => (release = resolve));
    });
    const { unmount } = renderHook(() => usePolling(task, 100, true));
    await advance(100);
    expect(alive()).toBe(true);
    unmount();
    expect(alive()).toBe(false);
    release();
    await advance(1000);
    expect(task).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });
});
