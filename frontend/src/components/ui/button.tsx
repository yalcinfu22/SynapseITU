import type { ComponentPropsWithoutRef } from "react";

type ButtonVariant =
  | "primary"
  | "secondary"
  | "danger"
  | "quiet";

interface ButtonProps
  extends ComponentPropsWithoutRef<"button"> {
  variant?: ButtonVariant;
  busy?: boolean;
}

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "border border-[var(--primary)] bg-[var(--primary)] px-5 text-[var(--primary-foreground)] hover:border-[var(--primary-hover)] hover:bg-[var(--primary-hover)]",

  secondary:
    "border border-[var(--primary)] bg-[var(--surface)] px-5 text-[var(--primary)] hover:bg-[var(--selected)]",

  danger:
    "border border-[var(--error-foreground)] bg-[var(--surface)] px-5 text-[var(--error-foreground)] hover:bg-[var(--error-background)]",

  /* A quiet action inside a card, without a frame. */
  quiet:
    "px-3 text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--foreground)]",
};

export function Button({
  variant = "primary",
  busy = false,
  disabled = false,
  type = "button",
  className = "",
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      {...props}
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || props["aria-busy"]}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-full py-2 text-[0.95rem] font-semibold transition-colors disabled:opacity-50 ${VARIANTS[variant]} ${className}`}
    >
      {busy && (
        <span
          aria-hidden="true"
          className="size-4 shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent motion-reduce:animate-none"
        />
      )}

      {children}
    </button>
  );
}
