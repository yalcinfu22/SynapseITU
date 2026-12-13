
import type { ReactNode } from "react";

export type StatusTone =
  | "success"
  | "warning"
  | "error"
  | "neutral";

interface StatusBadgeProps {
  tone?: StatusTone;
  children: ReactNode;
}

const TONES: Record<StatusTone, string> = {
  success:
    "bg-[var(--success-background)] text-[var(--success-foreground)]",
  warning:
    "bg-[var(--warning-background)] text-[var(--warning-foreground)]",
  error:
    "bg-[var(--error-background)] text-[var(--error-foreground)]",
  neutral:
    "bg-[var(--surface-hover)] text-[var(--muted)]",
};

export function StatusBadge({
  tone = "neutral",
  children,
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex max-w-full items-center rounded-md px-2.5 py-1 text-xs font-medium ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}
