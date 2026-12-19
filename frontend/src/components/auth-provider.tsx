"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { createBrowserSession, type AuthenticatedRequestOptions } from "@/lib/browser-session";
import type { NotificationWrite } from "@/lib/notifications";
import type { AuthTextKey } from "@/i18n/resources/auth";
import { ApiRequestError, isTransientSessionError } from "@/lib/api";
import { clearAiSearchStorage } from "@/lib/ai-search";

export type User = { id: string; role: "student" | "owner" | "admin"; verified: boolean; suspended: boolean };
type SessionUser = User & { sessionGeneration: number };
type Session = ReturnType<typeof createBrowserSession>;
type Auth = { user: User | null; ready: boolean; unavailable: boolean;
  isCurrentIdentity: (id: string, sessionGeneration: number, role: User["role"]) => boolean;
  get: <T>(path: string) => Promise<T>;
  patch: <T>(path: string, body: object) => Promise<T>;
  updateNotification: <T>(change: NotificationWrite) => Promise<T>;
  run: (operation: (session: Session) => Promise<void>, identify?: boolean) => Promise<User | null>;
  request: <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T> };
const Context = createContext<(Auth & { user: SessionUser | null }) | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const session = useRef<Session | null>(null);
  const generation = useRef(0);
  const identityRef = useRef<SessionUser | null>(null);
  const [user, setUser] = useState<SessionUser | null>(null);
  const [ready, setReady] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  function acceptIdentity(identity: User, sessionGeneration: number) {
    if (!identity.verified || identity.suspended || identity.role !== "student") clearAiSearchStorage();
    const next = { ...identity, sessionGeneration };
    identityRef.current = next;
    setUser(next);
  }
  useEffect(() => {
    let live = true;
    try {
      const client = createBrowserSession({
        localDevelopment: process.env.NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT === "true",
        localDemo: process.env.NEXT_PUBLIC_AUTH_LOCAL_DEMO === "true",
        onInvalidate: () => {
          generation.current++;
          identityRef.current = null;
          if (live) {
            clearAiSearchStorage();
            setUser(null);
          }
        },
      });
      session.current = client;
      async function restore() {
        const started = generation.current;
        try {
          await client.refresh();
          const identity = await client.get<User>("/auth/sessions/me");
          if (live && generation.current === started) acceptIdentity(identity, started);
        } catch (error) {
          if (live && generation.current === started &&
              !(identityRef.current && isTransientSessionError(error))) {
            identityRef.current = null;
            clearAiSearchStorage();
            setUser(null);
          }
        }
        finally { if (live) setReady(true); }
      }
      void restore();
      const timer = window.setInterval(() => { void restore(); }, 10 * 60_000);
      return () => { live = false; clearInterval(timer); client.dispose(); session.current = null; };
    } catch {
      // Render an explicit unavailable state when origin/security configuration fails.
      queueMicrotask(() => { if (live) { clearAiSearchStorage(); setUnavailable(true); setReady(true); } });
      return () => { live = false; };
    }
  }, []);
  async function run(operation: (client: Session) => Promise<void>, identify = false) {
    const client = session.current;
    if (!client) throw new Error("Authentication is unavailable.");
    await operation(client);
    if (!identify) return null;
    const started = generation.current;
    const identity = await client.get<User>("/auth/sessions/me");
    if (generation.current !== started) throw new ApiRequestError(409, "browser_session_changed");
    acceptIdentity(identity, started);
    return identity;
  }
  const request = useCallback(async <T,>(path: string, options?: AuthenticatedRequestOptions): Promise<T> => {
    const client = session.current;
    if (!client) throw new Error("Authentication is unavailable.");
    return client.request<T>(path, options);
  }, []);
  const get = useCallback(<T,>(path: string) => {
    if (!session.current) return Promise.reject(new Error("Authentication is unavailable."));
    return session.current.get<T>(path);
  }, []);
  const patch = useCallback(<T,>(path: string, body: object) => {
    if (!session.current) return Promise.reject(new Error("Authentication is unavailable."));
    return session.current.patch<T>(path, body);
  }, []);
  const updateNotification = useCallback(<T,>(change: NotificationWrite) => {
    if (!session.current) return Promise.reject(new Error("Authentication is unavailable."));
    return session.current.updateNotification<T>(change);
  }, []);
  const isCurrentIdentity = useCallback((id: string, sessionGeneration: number, role: User["role"]) => {
    const current = identityRef.current;
    return !!current && current.id === id && current.role === role && !current.suspended && current.sessionGeneration === sessionGeneration && generation.current === sessionGeneration;
  }, []);
  return <Context.Provider value={{ user, ready, unavailable, run, request, get, patch, updateNotification, isCurrentIdentity }}>{children}</Context.Provider>;
}

export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("Authentication provider is required.");
  return value;
}

export function authMessage(error: unknown): AuthTextKey {
  if (error instanceof ApiRequestError) {
    if (error.code === "account_suspended") return "suspended";
    if (error.code === "registration_conflict") return "registrationConflict";
    if (error.code === "invalid_reset") return "invalidReset";
    if (error.code === "browser_session_changed") return "accountChanged";
    if (error.status === 401) return "credentials";
    if (error.status === 422) return "invalidFields";
  }
  return "error";
}
