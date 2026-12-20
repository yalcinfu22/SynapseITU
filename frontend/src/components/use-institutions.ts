"use client";

// The institution list for the opportunity form and for showing institution names (FR-25).
import { useEffect, useState } from "react";
import { listInstitutions, type Institution } from "@/lib/opportunities";

/** null while loading; an empty list when the request failed (the form still renders). */
export function useInstitutions(): Institution[] | null {
  const [items, setItems] = useState<Institution[] | null>(null);
  useEffect(() => {
    let live = true;
    listInstitutions()
      .then((result) => { if (live) setItems(result.items); })
      .catch(() => { if (live) setItems([]); });
    return () => { live = false; };
  }, []);
  return items;
}
