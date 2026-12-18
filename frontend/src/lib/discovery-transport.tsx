"use client";

// WBS-8.3 / O12: integration-owned transport boundary.
// No default network route, credentials or synthetic production data.

import {
  createContext,
  useContext,
  type ReactNode,
} from "react";

export type DiscoveryPath =
  | "/discovery/search"
  | "/discovery/interests";

export interface DiscoveryCapability {
  // Non-secret session-generation identifier, not an access token.
  // The integration owner must replace or withdraw the capability
  // on logout, identity replacement or loss of authorization.
  readonly sessionKey: string;

  /**
   * The owner supplies an authorized, destination-bound JSON transport.
   * Honor the supplied AbortSignal, no-store and redirect restrictions.
   * Reject non-2xx responses with the shared ApiRequestError.
   * HTTP 401/403 and HTTP 409 with code browser_session_changed
   * retire this authorization context; never automatically replay them.
   * Withdraw or replace the capability when authorization changes.
   * Other failures produce a localized unavailable state.
   * O12 owns actual routing and credential handling.
   */
  readonly request: (
    path: DiscoveryPath,
    init: RequestInit,
  ) => Promise<unknown>;
}

const DiscoveryContext =
  createContext<DiscoveryCapability | null>(null);

export function DiscoveryTransportProvider({
  capability,
  children,
}: {
  capability: DiscoveryCapability | null;
  children: ReactNode;
}) {
  return (
    <DiscoveryContext.Provider value={capability}>
      {children}
    </DiscoveryContext.Provider>
  );
}

export function useDiscoveryTransport() {
  return useContext(DiscoveryContext);
}
