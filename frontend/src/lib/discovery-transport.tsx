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

  // The owner supplies the authorized, destination-bound transport.
  // The section must validate the returned untrusted JSON.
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
