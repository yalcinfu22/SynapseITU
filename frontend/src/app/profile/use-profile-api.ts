"use client";

import { useMemo } from "react";
import { useAuth } from "@/components/auth-provider";
import { createProfileApi } from "@/lib/profile";

export function useProfileApi() {
  const { request } = useAuth();
  return useMemo(() => createProfileApi(request), [request]);
}
