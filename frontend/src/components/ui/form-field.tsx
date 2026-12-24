
import type { ComponentPropsWithoutRef } from "react";

interface FormFieldProps
  extends ComponentPropsWithoutRef<"input"> {
  id: string;
  label: string;
  hint?: string;
  error?: string;
}

export function FormField({
  id,
  label,
  hint,
  error,
  className = "",
  ...props
}: FormFieldProps) {
  const describedBy = [
    props["aria-describedby"],
    hint ? `${id}-hint` : undefined,
    error ? `${id}-error` : undefined,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label
        htmlFor={id}
        className="text-sm font-semibold"
      >
        {label}
        {props.required && (
          <span aria-hidden="true"> *</span>
        )}
      </label>

      <input
        {...props}
        id={id}
        aria-invalid={
          error ? true : props["aria-invalid"]
        }
        aria-describedby={describedBy || undefined}
        className={`min-h-11 w-full min-w-0 rounded-md border bg-[var(--surface)] px-3 py-2 text-[0.95rem] transition-colors hover:border-[var(--foreground)] ${
          error
            ? "border-[var(--error-foreground)]"
            : "border-[var(--input-border)]"
        } ${className}`}
      />

      {hint && (
        <p
          id={`${id}-hint`}
          className="text-sm text-[var(--muted)]"
        >
          {hint}
        </p>
      )}

      {error && (
        <p
          id={`${id}-error`}
          className="text-sm text-[var(--error-foreground)]"
        >
          {error}
        </p>
      )}
    </div>
  );
}
