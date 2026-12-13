
import type { ReactNode } from "react";

interface StateProps {
  message: string;
}

interface ActionStateProps extends StateProps {
  children?: ReactNode;
}

export function LoadingState({ message }: StateProps) {
  return (
    <div
      role="status"
      className="flex items-center gap-3 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4"
    >
      <span
        aria-hidden="true"
        className="size-5 shrink-0 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--primary)] motion-reduce:animate-none"
      />

      <p>{message}</p>
    </div>
  );
}

export function EmptyState({
  message,
  children,
}: ActionStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-[var(--border)] bg-[var(--surface)] p-6 text-center">
      <p role="status" className="text-[var(--muted)]">
        {message}
      </p>

      {children}
    </div>
  );
}

export function ErrorState({
  message,
  children,
}: ActionStateProps) {
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-[var(--error-background)] p-4 text-[var(--error-foreground)]">
      <p role="alert">{message}</p>

      {children}
    </div>
  );
}
