"use client";

// "Export my data" on the account page, for every logged-in role (#140, first phase).
// The password is asked again; the zip is saved at once. The password is never kept.
import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/data-export";
import { ApiRequestError } from "@/lib/api";
import { requestDataExport, saveExport } from "@/lib/data-export";

type ErrorKey = keyof (typeof texts)["en"]["errors"];

function errorKey(err: unknown): ErrorKey {
  if (!(err instanceof ApiRequestError)) return "general";
  if (err.code === "invalid_password") return "invalid_password";
  if (err.status === 401) return "not_authenticated";
  if (err.code === "export_rate_limited") return "rate_limited";
  if (err.code === "export_too_large") return "too_large";
  if (err.status === 503) return "unavailable";
  return "general";
}

export function DataExport() {
  const { request } = useAuth();
  const t = texts[useLanguage().language];
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [done, setDone] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!password) {
      setError("required");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(false);
    try {
      saveExport(await requestDataExport(request, password));
      setDone(true);
    } catch (err) {
      setError(errorKey(err));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  const fieldError = error === "invalid_password" || error === "required" ? t.errors[error] : undefined;

  return (
    <section aria-labelledby="data-export-title" className="space-y-3 border-t pt-6">
      <h2 id="data-export-title" className="text-xl font-semibold">{t.title}</h2>
      <p>{t.intro}</p>
      <p className="text-sm text-[var(--muted)]">{t.keepSafe}</p>
      <form onSubmit={onSubmit} className="flex max-w-sm flex-col gap-3" noValidate>
        <FormField
          id="data-export-password"
          type="password"
          autoComplete="current-password"
          label={t.password}
          hint={t.passwordHint}
          error={fieldError}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Button type="submit" busy={busy} className="self-start">
          {busy ? t.busy : t.submit}
        </Button>
      </form>
      {error && !fieldError && <p role="alert">{t.errors[error]}</p>}
      {done && <p role="status">{t.done}</p>}
    </section>
  );
}
