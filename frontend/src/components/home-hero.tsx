"use client";

// The banner at the top of the home page: a night sky over ice, drawn with plain geometry.
// An astrolabe (rings, ticks, three orbits and an eight-pointed frame around one bright
// four-pointed star), a constellation that leads to it, wire hexagons, a diamond lattice at
// the right edge and ice crystals at the bottom. Decoration only: on a wide screen it sits at
// the right, away from the text; on a narrow screen it is a band above the text.
// Two sizes: "banner" for the student dashboard, "hero" (taller) for visitors.
import { useId, type ReactNode } from "react";

const GOLD = "#c9a96e";
const CX = 960;
const CY = 150;

const round = (value: number) => Math.round(value * 10) / 10;

/** A four-pointed star as a path. `waist` is how thin it is between the points. */
function star(x: number, y: number, r: number, waist = 0.18) {
  const w = round(r * waist);
  return `M${x} ${round(y - r)}L${round(x + w)} ${round(y - w)}L${round(x + r)} ${y}L${round(x + w)} ${round(y + w)}L${x} ${round(y + r)}L${round(x - w)} ${round(y + w)}L${round(x - r)} ${y}L${round(x - w)} ${round(y - w)}Z`;
}

function onRing(r: number, degrees: number): [number, number] {
  const a = (degrees * Math.PI) / 180;
  return [round(CX + r * Math.cos(a)), round(CY + r * Math.sin(a))];
}

/** A regular polygon around a point, as SVG points. */
function polygon(x: number, y: number, r: number, sides: number, turn = 0) {
  return Array.from({ length: sides }, (_, i) => {
    const a = ((turn + (360 / sides) * i) * Math.PI) / 180;
    return `${round(x + r * Math.cos(a))},${round(y + r * Math.sin(a))}`;
  }).join(" ");
}

// The constellation: [x, y, radius].
const STARS: [number, number, number][] = [
  [470, 236, 4], [556, 150, 6], [640, 214, 4.5], [716, 104, 7], [792, 190, 5], [850, 70, 4.5],
];
const LINKS: [number, number][] = [[0, 1], [1, 2], [1, 3], [2, 4], [3, 4], [3, 5]];
// These two stars are joined to the astrolabe.
const TO_CENTRE = [4, 5];

// Far stars: [x, y, radius]. Every third one twinkles.
const DUST: [number, number, number][] = [
  [430, 60, 1], [498, 118, 0.8], [520, 34, 1.2], [590, 76, 0.9], [612, 270, 1], [668, 40, 1.3],
  [700, 160, 0.8], [742, 250, 1.1], [776, 30, 0.9], [808, 128, 1], [836, 262, 0.9], [884, 22, 1.2],
  [1010, 18, 1], [1064, 54, 1.3], [1112, 110, 0.9], [1150, 34, 1.1], [1178, 172, 1], [1130, 236, 0.9],
  [1046, 268, 1.1], [906, 286, 0.9], [460, 176, 0.9], [544, 262, 1.1],
];

// Ice crystals on the bottom edge: [left, width, height, lean].
const ICE: [number, number, number, number][] = [
  [486, 34, 30, 4], [516, 28, 46, -4], [684, 40, 44, 6], [718, 54, 78, -8], [768, 42, 52, 10],
  [1004, 58, 66, -6], [1052, 70, 116, 8], [1114, 50, 86, -10], [1156, 60, 56, 4],
];

// Wire hexagons, as pieces of a honeycomb: [x, y, radius].
const HEXAGONS: [number, number, number][] = [
  [606, 46, 20], [636, 63.3, 20], [636, 28.7, 20], [666, 46, 20],
  [884, 268, 16], [908, 281.9, 16], [884, 295.7, 16],
];

function NightSky() {
  const id = useId();
  const glow = `${id}glow`;
  const flare = `${id}flare`;
  const gold = `${id}gold`;
  const lattice = `${id}lattice`;
  const fade = `${id}fade`;
  const edge = `${id}edge`;

  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 1200 320"
      preserveAspectRatio="xMaxYMid slice"
      className="pointer-events-none absolute inset-0 size-full"
    >
      <defs>
        <radialGradient id={glow}>
          <stop offset="0" stopColor="#8fb4ea" stopOpacity="0.3" />
          <stop offset="0.55" stopColor="#5f8fd6" stopOpacity="0.1" />
          <stop offset="1" stopColor="#5f8fd6" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={flare} x1="0" x2="1">
          <stop offset="0" stopColor={GOLD} stopOpacity="0" />
          <stop offset="0.5" stopColor="#f4e6c4" stopOpacity="0.8" />
          <stop offset="1" stopColor={GOLD} stopOpacity="0" />
        </linearGradient>
        <linearGradient id={gold} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#f6ebcf" />
          <stop offset="1" stopColor={GOLD} />
        </linearGradient>
        {/* A lattice of diamonds, shown only near the right edge. */}
        <pattern id={lattice} width="36" height="60" patternUnits="userSpaceOnUse">
          <path d="M18 0L36 30L18 60L0 30Z" fill="none" stroke="#bcd6f7" strokeWidth="0.75" />
        </pattern>
        <linearGradient id={fade} x1="0" x2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="1" stopColor="#fff" stopOpacity="1" />
        </linearGradient>
        <mask id={edge} maskUnits="userSpaceOnUse" x="1010" y="0" width="190" height="320">
          <rect x="1010" y="0" width="190" height="320" fill={`url(#${fade})`} />
        </mask>
      </defs>

      <circle cx={CX} cy={CY} r="240" fill={`url(#${glow})`} />

      {/* The diamond lattice and the wire hexagons. */}
      <rect x="1010" y="0" width="190" height="320" fill={`url(#${lattice})`} mask={`url(#${edge})`} opacity="0.2" />
      <g fill="none" stroke="#bcd6f7" strokeWidth="0.75" opacity="0.24" strokeLinejoin="round">
        {HEXAGONS.map(([x, y, radius]) => <polygon key={`${x}-${y}`} points={polygon(x, y, radius, 6)} />)}
      </g>

      {/* Far stars. */}
      <g fill="#dfe9f7">
        {DUST.map(([x, y, r], i) => (
          <circle
            key={`${x}-${y}`}
            cx={x} cy={y} r={r}
            opacity="0.55"
            className={i % 3 === 0 ? "twinkle" : undefined}
            style={i % 3 === 0 ? { animationDelay: `${(i * 0.7) % 5}s` } : undefined}
          />
        ))}
      </g>

      {/* Ice crystals: a light and a dark facet each. */}
      <g stroke="#cfe3fb" strokeWidth="0.75" strokeOpacity="0.28" strokeLinejoin="round">
        {ICE.map(([x, w, h, lean]) => {
          const apex = `${x + w / 2 + lean},${320 - h}`;
          const ridge = round(x + w * 0.45);
          return (
            <g key={x}>
              <polygon points={`${x},320 ${apex} ${ridge},320`} fill="#a9caf2" fillOpacity="0.17" />
              <polygon points={`${ridge},320 ${apex} ${x + w},320`} fill="#5d86c0" fillOpacity="0.15" />
            </g>
          );
        })}
      </g>

      {/* The astrolabe. */}
      <g fill="none" stroke={GOLD} strokeWidth="1">
        <circle cx={CX} cy={CY} r="46" opacity="0.55" />
        <circle cx={CX} cy={CY} r="84" opacity="0.38" />
        <circle cx={CX} cy={CY} r="178" opacity="0.14" />
        {/* Three orbits, 60 degrees apart. */}
        {[-18, 42, 102].map((turn, i) => (
          <ellipse
            key={turn}
            cx={CX} cy={CY} rx={i === 0 ? 214 : 150} ry={i === 0 ? 54 : 40}
            transform={`rotate(${turn} ${CX} ${CY})`}
            opacity={i === 0 ? 0.32 : 0.2}
          />
        ))}
        {/* Two squares make an eight-pointed frame. */}
        <polygon points={polygon(CX, CY, 66, 4)} opacity="0.3" />
        <polygon points={polygon(CX, CY, 66, 4, 45)} opacity="0.3" />
        {/* Spokes of the outer ring. */}
        {Array.from({ length: 12 }, (_, i) => {
          const [x1, y1] = onRing(128, i * 30 + 15);
          const [x2, y2] = onRing(178, i * 30 + 15);
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} opacity="0.12" />;
        })}
        <g className="orbit-slow">
          <circle cx={CX} cy={CY} r="128" opacity="0.34" strokeDasharray="1 7" strokeLinecap="round" />
          {Array.from({ length: 36 }, (_, i) => {
            const [x1, y1] = onRing(84, i * 10);
            const [x2, y2] = onRing(i % 9 === 0 ? 96 : i % 3 === 0 ? 92 : 89, i * 10);
            return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} opacity="0.4" />;
          })}
        </g>
      </g>
      {/* Small stars where the rings meet. */}
      <g fill={GOLD}>
        {[[46, 215], [84, 330], [84, 150], [128, 20], [128, 205], [178, 290]].map(([r, d]) => {
          const [x, y] = onRing(r, d);
          return <path key={`${r}-${d}`} d={star(x, y, 5.5)} opacity="0.8" />;
        })}
      </g>

      {/* The bright star at its centre, with a thin flare. */}
      <rect x={CX - 170} y={CY - 0.5} width="340" height="1" fill={`url(#${flare})`} />
      <rect x={CX - 120} y={CY - 0.5} width="240" height="1" fill={`url(#${flare})`} transform={`rotate(90 ${CX} ${CY})`} />
      <path d={star(CX, CY, 16, 0.2)} fill={GOLD} opacity="0.55" transform={`rotate(45 ${CX} ${CY})`} />
      <path d={star(CX, CY, 34, 0.13)} fill={`url(#${gold})`} />

      {/* The constellation that leads to it. */}
      <g stroke={GOLD} strokeWidth="1" opacity="0.3">
        {LINKS.map(([a, b]) => (
          <line key={`${a}-${b}`} x1={STARS[a][0]} y1={STARS[a][1]} x2={STARS[b][0]} y2={STARS[b][1]} />
        ))}
        {TO_CENTRE.map((a) => {
          const [x, y] = onRing(84, a === 4 ? 150 : 215);
          return <line key={a} x1={STARS[a][0]} y1={STARS[a][1]} x2={x} y2={y} strokeDasharray="3 5" />;
        })}
      </g>
      <g fill={`url(#${gold})`}>
        {STARS.map(([x, y, r], i) => (
          <path
            key={`${x}-${y}`}
            d={star(x, y, r)}
            className="twinkle"
            style={{ animationDelay: `${(i * 1.1) % 5}s`, animationDuration: "7s" }}
          />
        ))}
      </g>
    </svg>
  );
}

// The class names of each size. On a narrow screen the sky is a band above the text.
const SIZES = {
  banner: {
    frame: "md:flex md:min-h-[16.5rem] md:flex-col md:justify-center",
    sky: "h-28 md:absolute md:inset-0 md:h-auto",
    body: "max-w-xl px-5 pt-2 pb-7 sm:px-9 md:py-11",
    title: "text-3xl sm:text-4xl",
    text: "mt-3 max-w-lg leading-relaxed",
  },
  hero: {
    frame: "lg:flex lg:min-h-[30rem] lg:flex-col lg:justify-center",
    // On a wide screen the sky fades out where the text is.
    sky: "h-40 sm:h-56 lg:absolute lg:inset-0 lg:h-auto lg:[mask-image:linear-gradient(to_right,transparent_38%,#000_52%)]",
    body: "max-w-xl px-5 pt-3 pb-9 sm:px-9 lg:max-w-md lg:px-12 lg:py-16",
    title: "text-4xl sm:text-5xl",
    text: "mt-4 text-lg leading-relaxed",
  },
};

interface HomeHeroProps {
  size?: keyof typeof SIZES;
  title: string;
  text: string;
  /** Links or buttons under the text. */
  children?: ReactNode;
}

export function HomeHero({ size = "banner", title, text, children }: HomeHeroProps) {
  const c = SIZES[size];

  return (
    <header className={`relative isolate overflow-hidden rounded-[14px] bg-[linear-gradient(135deg,#0b1626,#13243b_55%,#17304f)] text-white ${c.frame}`}>
      <div aria-hidden="true" className={`relative ${c.sky}`}>
        <NightSky />
      </div>

      {/* A gold hairline at the top. */}
      <span aria-hidden="true" className="absolute inset-x-0 top-0 h-px bg-[linear-gradient(to_right,transparent,#c9a96e_30%,#f4e6c4_50%,#c9a96e_70%,transparent)] opacity-70" />

      <div className={`relative ${c.body}`}>
        <h1 className={`font-bold tracking-tight ${c.title}`}>{title}</h1>

        <p className={`text-nav ${c.text}`}>{text}</p>

        {children && <div className="mt-7 flex flex-wrap items-center gap-x-4 gap-y-3">{children}</div>}
      </div>
    </header>
  );
}
