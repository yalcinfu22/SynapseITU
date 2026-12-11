import { AuthForm } from "@/components/auth-form";
import type { Metadata } from "next";

export const metadata: Metadata = { referrer: "no-referrer" };

// Runs while parsing this document, before React and other application scripts.
// The server never receives a URL fragment. Store no credential in history or Web Storage.
const extract = `(() => {
  const fragment = location.hash;
  history.replaceState(history.state, "", location.pathname + location.search);
  const params = new URLSearchParams(fragment.slice(1));
  const token = params.get("token");
  if (params.size === 1 && token && /^[A-Za-z0-9_-]{43}$/.test(token)) {
    window.__synapseResetCredential = token;
  }
})();`;

export default function Page() {
  return <><script dangerouslySetInnerHTML={{ __html: extract }} /><AuthForm mode="reset-password" /></>;
}
