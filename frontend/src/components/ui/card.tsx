import type { HTMLAttributes } from "react";

interface CardProps extends HTMLAttributes<HTMLElement> {
  as?: "div" | "article" | "section" | "li";
}

export function Card({
  as: Element = "div",
  className = "",
  children,
  ...props
}: CardProps) {
  return (
    <Element
      {...props}
      className={`min-w-0 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 wrap-break-word ${className}`}
    >
      {children}
    </Element>
  );
}
