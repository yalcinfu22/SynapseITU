// A quiet star chart over the navy surfaces: thin orbit rings, a few four-pointed stars and
// the lines that join them. Decoration only: static, low opacity, on the right side so the
// text on the left stays clean, and it fades out towards the left.
const STARS: [number, number, number][] = [
  [420, 14, 5], [520, 40, 3.5], [610, 18, 4], [690, 46, 3], [770, 22, 5.5], [860, 44, 3.5], [930, 12, 3],
];
const LINKS: [number, number][] = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [2, 4], [5, 6]];

function star(x: number, y: number, r: number) {
  const w = r * 0.22;
  return `M${x} ${y - r}L${x + w} ${y - w}L${x + r} ${y}L${x + w} ${y + w}L${x} ${y + r}L${x - w} ${y + w}L${x - r} ${y}L${x - w} ${y - w}Z`;
}

export function StarChart({ className = "" }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 960 64"
      preserveAspectRatio="xMaxYMid slice"
      className={`pointer-events-none absolute inset-0 -z-10 size-full [mask-image:linear-gradient(to_right,transparent_35%,#000_80%)] ${className}`}
    >
      <g fill="none" stroke="#c9a96e" strokeWidth="0.75" vectorEffect="non-scaling-stroke">
        <circle cx="770" cy="22" r="34" opacity="0.14" />
        <circle cx="770" cy="22" r="58" opacity="0.1" />
        <ellipse cx="560" cy="64" rx="150" ry="40" opacity="0.1" />
        {LINKS.map(([a, b]) => (
          <line
            key={`${a}-${b}`}
            x1={STARS[a][0]} y1={STARS[a][1]} x2={STARS[b][0]} y2={STARS[b][1]}
            opacity="0.16"
          />
        ))}
      </g>
      <g fill="#c9a96e" opacity="0.32">
        {STARS.map(([x, y, r]) => <path key={`${x}-${y}`} d={star(x, y, r)} />)}
      </g>
    </svg>
  );
}
