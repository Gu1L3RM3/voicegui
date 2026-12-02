import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from "react";

interface Options {
  src: string | null;
  /** Identifies the audio; changes for another speech, not when only the speed changes. */
  trackId: string | null;
  /** Seconds of the original per second played (the speed asked of the engine). */
  rate?: number;
  onError?(): void;
}

/**
 * Controls an <audio>. `position` is measured in the original audio (1.0×), so changing the
 * speed (which changes the URL) keeps the point where the person was.
 */
export function useAudio({ src, trackId, rate = 1, onError }: Options) {
  const element = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const at = useRef(0);
  const isPlaying = useRef(false);
  const loaded = useRef<{ trackId: string | null; src: string | null; rate: number }>({ trackId, src, rate });
  const resume = useRef<{ playing: boolean } | null>(null);

  const mark = useCallback((value: number) => {
    at.current = value;
    setPosition(value);
  }, []);

  const flag = useCallback((value: boolean) => {
    isPlaying.current = value;
    setPlaying(value);
  }, []);

  useEffect(() => {
    const previous = loaded.current;
    loaded.current = { trackId, src, rate };
    if (previous.trackId !== trackId) {
      resume.current = null;
      mark(0);
      flag(false);
    } else if (previous.src !== src) {
      resume.current = { playing: isPlaying.current };
    }
  }, [trackId, src, rate, mark, flag]);

  const read = useCallback(() => {
    if (element.current && !resume.current) mark(element.current.currentTime * loaded.current.rate);
  }, [mark]);

  // timeupdate only arrives ~4 times per second; the cursor follows every frame.
  useEffect(() => {
    if (!playing) return;
    let frame = requestAnimationFrame(function follow() {
      read();
      frame = requestAnimationFrame(follow);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, read]);

  const play = useCallback(() => {
    element.current?.play()?.catch(() => flag(false));
  }, [flag]);

  const toggle = useCallback(() => {
    if (isPlaying.current) element.current?.pause();
    else play();
  }, [play]);

  const seek = useCallback(
    (seconds: number) => {
      if (!element.current) return;
      element.current.currentTime = seconds / loaded.current.rate;
      mark(seconds);
    },
    [mark],
  );

  const props = {
    ref: element,
    src: src ?? undefined,
    preload: "auto" as const,
    onPlay: () => flag(true),
    onPause: () => flag(false),
    onEnded: (event: SyntheticEvent<HTMLAudioElement>) => {
      flag(false);
      event.currentTarget.currentTime = 0;
      mark(0);
    },
    onTimeUpdate: read,
    onLoadedMetadata: (event: SyntheticEvent<HTMLAudioElement>) => {
      const pending = resume.current;
      if (!pending) return;
      resume.current = null;
      event.currentTarget.currentTime = at.current / loaded.current.rate;
      if (pending.playing) play();
      else flag(false);
    },
    onError: () => {
      flag(false);
      if (src) onError?.();
    },
  };

  return { props, playing, position, play, toggle, seek };
}
