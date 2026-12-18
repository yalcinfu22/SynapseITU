"use client";

// Everything a page has loaded or typed belongs to the signed-in account. When the user logs
// out or another account signs in, React unmounts the content and starts it fresh, so nothing
// private (a draft, an application, a vote) stays on the screen (review of #166). Renewing the
// same account's session keeps the content, including unsaved input.
import { Fragment, type ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";

export function PerUser({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return <Fragment key={user?.id ?? "visitor"}>{children}</Fragment>;
}
