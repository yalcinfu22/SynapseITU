"use client";

// Titles of the opportunities that applications and interest requests point to. Each
// opportunity is read once; one that cannot be read keeps a generic label.
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { getOpportunity } from "@/lib/opportunities";

export function useOpportunityTitles(ids: string[]): Record<string, string> {
  const { request } = useAuth();
  const [titles, setTitles] = useState<Record<string, string>>({});
  const key = [...new Set(ids)].sort().join(",");

  useEffect(() => {
    if (!key) return;
    let live = true;
    for (const id of key.split(",")) {
      getOpportunity(id, request)
        .then((o) => { if (live) setTitles((t) => ({ ...t, [id]: o.title })); })
        .catch(() => { /* the generic label stays */ });
    }
    return () => { live = false; };
  }, [key, request]);

  return titles;
}
