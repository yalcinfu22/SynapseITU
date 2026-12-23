// The look of one main navigation item: a bottom tab on a phone, an icon over a label
// in the navy header on wider screens.
export function navItemClass(active: boolean): string {
  return [
    "flex h-16 min-w-0 flex-col items-center justify-center gap-0.5 px-1 text-center text-[11px] leading-tight transition-colors",
    "md:min-w-[4.75rem] md:px-2 md:text-xs",
    active
      ? "font-semibold text-[var(--foreground)] shadow-[inset_0_2px_0_currentColor] md:text-white md:shadow-[inset_0_-2px_0_currentColor]"
      : "text-[#4a5a6e] hover:text-[var(--foreground)] md:text-nav md:hover:text-white",
  ].join(" ");
}
