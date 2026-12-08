"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { createBrowserSession } from "@/lib/browser-session";
import type { NotificationWrite } from "@/lib/notifications";
import { ApiRequestError } from "@/lib/api";

export type User = { id: string; role: "student" | "owner" | "admin"; verified: boolean; suspended: boolean };
type Session = ReturnType<typeof createBrowserSession>;
type Auth = { user: User | null; ready: boolean; unavailable: boolean;
  get: <T>(path: string) => Promise<T>;
  updateNotification: <T>(change: NotificationWrite) => Promise<T>;
  patch: <T>(path: string, body: object) => Promise<T>;
  run: (operation: (session: Session) => Promise<void>, identify?: boolean) => Promise<User | null> };
const Context = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const session = useRef<Session | null>(null);
  const generation = useRef(0);
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    let live = true;
    try {
      const client = createBrowserSession({
        localDevelopment: process.env.NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT === "true",
        onInvalidate: () => { generation.current++; if (live) setUser(null); },
      });
      session.current = client;
      async function restore() {
        const started = generation.current;
        try {
          await client.refresh();
          const identity = await client.get<User>("/auth/sessions/me");
          if (live && generation.current === started) setUser(identity);
        } catch { if (live && generation.current === started) setUser(null); }
        finally { if (live) setReady(true); }
      }
      void restore();
      const timer = window.setInterval(() => { void restore(); }, 10 * 60_000);
      return () => { live = false; clearInterval(timer); client.dispose(); session.current = null; };
    } catch {
      // Render an explicit unavailable state when origin/security configuration fails.
      queueMicrotask(() => { if (live) { setUnavailable(true); setReady(true); } });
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
    setUser(identity);
    return identity;
  }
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
  return <Context.Provider value={{user,ready,unavailable,run,get,patch,updateNotification}}>{children}</Context.Provider>;
}

export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("Authentication provider is required.");
  return value;
}

export function authMessage(error: unknown) {
  if (error instanceof ApiRequestError) {
    if (error.code === "account_suspended") return "This account is suspended. Contact an administrator.";
    if (error.code === "registration_conflict") return "Registration could not be completed with these details.";
    if (error.code === "invalid_reset") return "This reset credential is invalid or expired. Request a new one.";
    if (error.code === "browser_session_changed") return "The browser account changed. Sign in or explicitly continue with the selected account.";
    if (error.status === 401) return "Check your email and password, or sign in again.";
    if (error.status === 422) return "Check the fields and try again.";
  }
  return "Authentication is temporarily unavailable. Please try again.";
}
