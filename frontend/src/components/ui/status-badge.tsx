import type { ReactNode } from "react";
import { Icon, type IconName } from "./icons";

export type StatusTone =
  | "success"
  | "warning"
  | "error"
  | "neutral";

interface StatusBadgeProps {
  tone?: StatusTone;
  /** An icon beside the text, so the meaning does not depend on the colour alone. */
  icon?: IconName;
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
  icon,
  children,
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1.5 rounded-full py-1 pr-3 text-xs font-semibold ${icon ? "pl-2" : "pl-3"} ${TONES[tone]}`}
    >
      {icon && <Icon name={icon} className="size-3.5" />}
      {children}
    </span>
  );
}
