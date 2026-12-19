import type { ReactNode } from "react";
import { Icon } from "./icons";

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
      className="flex items-center gap-3 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] px-5 py-4"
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
    <div className="flex flex-col items-center gap-3 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] px-6 py-10 text-center">
      <p role="status" className="max-w-prose text-[var(--muted)]">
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
    <div className="flex flex-col gap-3 rounded-[10px] border border-[var(--error-foreground)]/30 bg-[var(--error-background)] px-5 py-4 text-[var(--error-foreground)]">
      <p role="alert" className="flex items-start gap-2.5">
        <Icon name="info" className="mt-0.5 size-5" />
        <span>{message}</span>
      </p>

      {children}
    </div>
  );
}
