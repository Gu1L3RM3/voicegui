const HEIGHTS = [0.22, 0.46, 0.8, 0.56, 1, 0.68, 0.9, 0.42, 0.62, 0.3, 0.18];

/** The logo: the same mirrored wave, the original on top and the clone below. */
export function MirrorMark({ className, pulsing = false }: { className?: string; pulsing?: boolean }) {
  return (
    <svg
      className={["mark", pulsing && "mark-pulsing", className].filter(Boolean).join(" ")}
      viewBox="0 0 110 64"
      aria-hidden="true"
      focusable="false"
    >
      {HEIGHTS.map((height, i) => (
        <g key={i} style={{ animationDelay: `${i * 90}ms` }}>
          <rect className="mark-original" x={i * 10 + 2} y={30 - height * 28} width="6" height={height * 28} rx="3" />
          <rect className="mark-clone" x={i * 10 + 2} y="34" width="6" height={height * 28} rx="3" />
        </g>
      ))}
    </svg>
  );
}
