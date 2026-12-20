// A small square with the initials of an institution, in place of a logo. Decoration only:
// the institution's name is always written next to it.
const COLOURS = ["#1d5ba8", "#1d6b4f", "#6b3fa0", "#8a4b12", "#3d5a80", "#9b1c2e"];

function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter((w) => /\p{L}|\p{N}/u.test(w.charAt(0)));
  if (words.length === 0) return "?";
  const letters = words.length === 1
    ? words[0].slice(0, 2)
    : words[0].charAt(0) + words[1].charAt(0);
  return letters.toLocaleUpperCase("tr");
}

function colour(name: string): string {
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return COLOURS[hash % COLOURS.length];
}

export function InstitutionTile({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const box = size === "lg" ? "size-14 text-lg" : size === "sm" ? "size-9 text-xs" : "size-12 text-base";

  return (
    <span
      aria-hidden="true"
      style={{ background: colour(name) }}
      className={`flex shrink-0 items-center justify-center rounded-lg font-bold text-white ${box}`}
    >
      {initials(name)}
    </span>
  );
}
