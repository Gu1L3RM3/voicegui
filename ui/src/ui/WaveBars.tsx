import "./wave.css";

interface Props {
  /** One bar per value (0 to 1); `null` is a part that does not exist yet. */
  values: readonly (number | null)[];
  tone: "original" | "clone";
  /** `up` is the original voice; `down` is the clone, its mirror. */
  direction: "up" | "down";
  /** How many bars, from the start, were already played. Without it, all are lit. */
  played?: number;
  boundaries?: readonly number[];
  className?: string;
  testId?: string;
}

const SLOT = 3;
const BAR = 1.9;
const HEIGHT = 100;

export function WaveBars({ values, tone, direction, played, boundaries = [], className, testId }: Props) {
  const paths = { lit: "", dim: "", pending: "" };
  values.forEach((value, i) => {
    const height = value === null ? 3 : Math.max(3, value * (HEIGHT - 2));
    const y = direction === "up" ? HEIGHT - height : 0;
    const kind = value === null ? "pending" : played === undefined || i < played ? "lit" : "dim";
    paths[kind] += `M${i * SLOT} ${y}h${BAR}v${height}h-${BAR}z`;
  });
  return (
    <svg
      className={["wave", `wave-${tone}`, className].filter(Boolean).join(" ")}
      viewBox={`0 0 ${Math.max(1, values.length * SLOT)} ${HEIGHT}`}
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
      data-testid={testId}
      data-prontas={values.filter((v) => v !== null).length}
    >
      {boundaries.map((at) => (
        <rect key={at} className="wave-divider" x={at * SLOT - 0.8} y="0" width="0.5" height={HEIGHT} />
      ))}
      <path className="wave-lit" d={paths.lit} />
      <path className="wave-dim" d={paths.dim} />
      <path className="wave-pending" d={paths.pending} />
    </svg>
  );
}
