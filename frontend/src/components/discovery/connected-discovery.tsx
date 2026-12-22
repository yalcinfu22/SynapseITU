"use client";

import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { DiscoverySection } from "@/components/discovery/discovery-section";
import { ApiRequestError } from "@/lib/api";
import {
  DiscoveryTransportProvider,
  type DiscoveryCapability,
} from "@/lib/discovery-transport";

function retiresAuthorization(error: unknown): boolean {
  return error instanceof ApiRequestError &&
    (error.status === 401 || error.status === 403 ||
      (error.status === 409 && error.code === "browser_session_changed"));
}

function Connection({ studentId, generation }: { studentId: string; generation: number }) {
  const { request, isCurrentIdentity } = useAuth();
  const [enabled, setEnabled] = useState(false);
  const mounted = useRef(false);
  const retired = useRef(false);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const availability = () => request<unknown>("/discovery/availability", {
      method: "POST", signal: controller.signal, timeoutMs: 5_000,
    });
    async function checkAvailability() {
      try {
        let value: unknown;
        try {
          value = await availability();
        } catch (error) {
          // Discovery checks the token again after the main API. A refresh of another
          // request of the page between the two checks makes it answer 401 for a valid
          // session. The check is read-only, so ask once more with a fresh token.
          if (!(error instanceof ApiRequestError && error.status === 401) ||
            controller.signal.aborted || !mounted.current) throw error;
          value = await availability();
        }
        if (!controller.signal.aborted && mounted.current && !retired.current &&
          isCurrentIdentity(studentId, generation, "student") &&
          typeof value === "object" && value !== null &&
          Object.keys(value).length === 1 &&
          (value as { enabled?: unknown }).enabled === true) {
          setEnabled(true);
        }
      } catch {
        // Disabled, unconfigured, unavailable and unauthorized all leave
        // this independent, optional feature hidden. No background retry.
      }
    }
    void checkAvailability();
    return () => { mounted.current = false; controller.abort(); };
  }, [request, isCurrentIdentity, studentId, generation]);

  function retire() {
    retired.current = true;
    if (mounted.current) setEnabled(false);
  }

  const capability: DiscoveryCapability = {
    sessionKey: String(generation),
    async request(path, init) {
      // Only these operations may use this capability. Never forward
      // caller-supplied credentials, URLs, query text or arbitrary bodies.
      if (!enabled || retired.current || !mounted.current ||
          !isCurrentIdentity(studentId, generation, "student")) {
        throw new ApiRequestError(409, "browser_session_changed");
      }
      if ((path !== "/discovery/search" && path !== "/discovery/interests") ||
          init.method !== "POST" || init.cache !== "no-store" ||
          init.redirect !== "error" || !init.signal) {
        throw new Error("Invalid Discovery request.");
      }
      const signal = init.signal;
      signal.throwIfAborted();
      try {
        const value = await request<unknown>(path, {
          method: "POST",
          ...(path === "/discovery/search" ? { body: { limit: 10 } } : {}),
          signal,
          timeoutMs: 28_000,
        });
        signal.throwIfAborted();
        if (!mounted.current || retired.current ||
            !isCurrentIdentity(studentId, generation, "student")) {
          throw new ApiRequestError(409, "browser_session_changed");
        }
        if (typeof value === "object" && value !== null &&
            (value as { outcome?: unknown }).outcome === "switch_off") {
          retire();
        }
        return value;
      } catch (error) {
        if (retiresAuthorization(error)) retire();
        throw error;
      }
    },
  };

  return (
    <DiscoveryTransportProvider capability={enabled ? capability : null}>
      <DiscoverySection />
    </DiscoveryTransportProvider>
  );
}

export function ConnectedDiscoverySection() {
  const { user, ready, unavailable } = useAuth();

  // Preserve the independent component's injection boundary. With no
  // deployment opt-in the normal application makes no Discovery request.
  if (process.env.NEXT_PUBLIC_DISCOVERY_ENABLED !== "true") return <DiscoverySection />;
  if (!ready || unavailable || !user || user.role !== "student" ||
      !user.verified || user.suspended) return null;

  return <Connection key={`${user.sessionGeneration}:${user.id}`}
    studentId={user.id} generation={user.sessionGeneration} />;
}
