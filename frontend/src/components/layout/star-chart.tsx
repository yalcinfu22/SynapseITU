// A quiet star chart on the navy surfaces: thin orbit rings, a few four-pointed stars and
// the lines that join them. Decoration only: static, low opacity, and it fades out at both
// ends, so it stays in the empty space and never runs behind text or buttons.
const STARS: [number, number, number][] = [
  [30, 40, 3.5], [90, 18, 5], [160, 44, 3], [220, 22, 4], [290, 46, 3.5], [345, 16, 5.5], [390, 38, 3],
];
const LINKS: [number, number][] = [[0, 1], [1, 2], [1, 3], [2, 3], [3, 4], [4, 5], [3, 5], [5, 6]];

function star(x: number, y: number, r: number) {
  const w = r * 0.22;
  return `M${x} ${y - r}L${x + w} ${y - w}L${x + r} ${y}L${x + w} ${y + w}L${x} ${y + r}L${x - w} ${y + w}L${x - r} ${y}L${x - w} ${y - w}Z`;
}

export function StarChart({ className = "" }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 420 64"
      preserveAspectRatio="xMidYMid slice"
      className={`pointer-events-none absolute inset-0 -z-10 size-full [mask-image:linear-gradient(to_right,transparent,#000_18%,#000_82%,transparent)] ${className}`}
    >
      <g fill="none" stroke="#c9a96e" strokeWidth="0.75" vectorEffect="non-scaling-stroke">
        <circle cx="220" cy="22" r="30" opacity="0.14" />
        <circle cx="220" cy="22" r="52" opacity="0.09" />
        <ellipse cx="345" cy="70" rx="110" ry="34" opacity="0.1" />
        {LINKS.map(([a, b]) => (
          <line
            key={`${a}-${b}`}
            x1={STARS[a][0]} y1={STARS[a][1]} x2={STARS[b][0]} y2={STARS[b][1]}
            opacity="0.18"
          />
        ))}
      </g>
      <g fill="#c9a96e" opacity="0.35">
        {STARS.map(([x, y, r]) => <path key={`${x}-${y}`} d={star(x, y, r)} />)}
      </g>
    </svg>
  );
}
