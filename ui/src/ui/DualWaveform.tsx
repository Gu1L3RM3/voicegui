import type { KeyboardEvent, PointerEvent, ReactNode } from "react";
import { messages } from "../i18n/locale";
import { formatTime } from "../lib/format";
import { chunkBars, resamplePeaks } from "../lib/peaks";
import { WaveBars } from "./WaveBars";

const BARS = 140;
const STEP_S = 5;
const silence = Array.from({ length: BARS }, () => null);

export interface OriginalTrack {
  peaks: readonly number[] | null;
  /** 0 to 1 while the reference plays; 0 when stopped. */
  progress: number;
}

export type CloneTrack =
  | { kind: "empty"; hint: ReactNode }
  | { kind: "generating"; peaks: readonly number[]; progress: { done: number; total: number } }
  | { kind: "ready"; peaks: readonly number[]; duration: number; position: number };

interface Props {
  original: OriginalTrack;
  clone: CloneTrack;
  onSeek(seconds: number): void;
}

/** The signature element: the original voice on top and the mirrored clone below. */
export function DualWaveform({ original, clone, onSeek }: Props) {
  const top = original.peaks ? resamplePeaks(original.peaks, BARS) : silence;
  return (
    <div className="wave-dual">
      <div className="wave-half">
        <WaveBars
          values={top.length ? top : silence}
          tone="original"
          direction="up"
          played={original.progress > 0 ? Math.round(original.progress * BARS) : undefined}
          testId="wave-original"
        />
      </div>
      <CloneHalf clone={clone} onSeek={onSeek} />
    </div>
  );
}

function CloneHalf({ clone, onSeek }: Pick<Props, "clone" | "onSeek">) {
  const bars = (values: readonly (number | null)[], played?: number, boundaries?: number[]) => (
    <WaveBars
      values={values}
      tone="clone"
      direction="down"
      played={played}
      boundaries={boundaries}
      testId="wave-clone"
    />
  );

  if (clone.kind === "empty") {
    return (
      <div className="wave-half">
        {bars(silence)}
        <p className="wave-hint">{clone.hint}</p>
      </div>
    );
  }

  if (clone.kind === "generating") {
    const { values, boundaries } = chunkBars(clone.peaks, clone.progress, BARS);
    const known = clone.progress.total > 0;
    return (
      <div
        className="wave-half wave-generating"
        role="progressbar"
        aria-label={messages().player.generating}
        aria-valuemin={0}
        aria-valuemax={known ? clone.progress.total : undefined}
        aria-valuenow={known ? clone.progress.done : undefined}
      >
        {bars(values, undefined, boundaries)}
      </div>
    );
  }

  const { duration, position } = clone;
  const seek = (seconds: number) => onSeek(Math.min(duration, Math.max(0, seconds)));
  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width > 0) seek(((event.clientX - box.left) / box.width) * duration);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const target = {
      ArrowLeft: position - STEP_S,
      ArrowDown: position - STEP_S,
      ArrowRight: position + STEP_S,
      ArrowUp: position + STEP_S,
      Home: 0,
      End: duration,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    seek(target);
  };
  const played = duration > 0 ? Math.round((position / duration) * BARS) : 0;

  return (
    <div
      className="wave-half wave-seekable"
      role="slider"
      tabIndex={0}
      aria-label={messages().player.position}
      aria-valuemin={0}
      aria-valuemax={Math.round(duration)}
      aria-valuenow={Math.round(position)}
      aria-valuetext={messages().player.positionText(formatTime(position), formatTime(duration))}
      onKeyDown={onKeyDown}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        point(event);
      }}
      onPointerMove={(event) => {
        if (event.buttons === 1) point(event);
      }}
    >
      {bars(resamplePeaks(clone.peaks, BARS), played)}
    </div>
  );
}
