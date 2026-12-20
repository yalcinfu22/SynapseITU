// WBS-1.2 verification page (US-04, FR-02): the link of the verification e-mail opens
// /verify?token=..., the page sends the token once and shows the result. An expired link offers
// a new one. Texts are in i18n/resources/verification.ts (TR and EN).
import { cleanup, fireEvent, render as renderBase, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiRequestError } from "@/lib/api";
import { VerifyView } from "@/app/verify/verify-view";
import { DEFAULT_LANGUAGE, LanguageProvider, useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/verification";

const authRequest = vi.hoisted(() => vi.fn());
vi.mock("@/components/auth-provider", () => ({ useAuth: () => ({ request: authRequest, ready: true }) }));

const t = texts[DEFAULT_LANGUAGE];
const TOKEN = "A".repeat(43);

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function apiError(status: number, code: string): Response {
  return json(status, { error: { code, message: "Developer text that the page must not show." } });
}

let fetchMock: ReturnType<typeof vi.fn>;

function answers(...responses: Array<() => Response>) {
  for (const response of responses) fetchMock.mockImplementationOnce(async () => response());
}

beforeEach(() => {
  authRequest.mockReset();
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("the link of the e-mail", () => {
  it("sends the token once and shows that the account is verified", async () => {
    answers(() => json(200, { status: "verified" }));
    render(<VerifyView token={TOKEN} />);
    expect(screen.getByText(t.checking)).toBeTruthy();
    expect(await screen.findByText(t.verified)).toBeTruthy();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://api.test/auth/verify");
    expect((init as RequestInit).method).toBe("POST");
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ token: TOKEN });
  });

  it("says when the account was verified before", async () => {
    answers(() => json(200, { status: "already_verified" }));
    render(<VerifyView token={TOKEN} />);
    expect(await screen.findByText(t.alreadyVerified)).toBeTruthy();
  });

  it.each([
    [400, "invalid_token", "invalid"],
    [403, "domain_not_allowed", "domainNotAllowed"],
    [503, "not_configured", "unavailable"],
    [500, "internal_error", "unavailable"],
  ] as const)("shows the text for HTTP %i %s", async (status, code, key) => {
    answers(() => apiError(status, code));
    render(<VerifyView token={TOKEN} />);
    expect(await screen.findByText(t[key])).toBeTruthy();
    expect(screen.queryByText("Developer text that the page must not show.")).toBeNull();
  });

  it("does not call the API without a token", () => {
    render(<VerifyView token={null} />);
    expect(screen.getByText(t.invalid)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("a new link (FR-02)", () => {
  it("offers a new link for an expired one", async () => {
    answers(() => apiError(400, "token_expired"));
    authRequest.mockResolvedValue({ status: "queued" });
    render(<VerifyView token={TOKEN} />);
    expect(await screen.findByText(t.expired)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: t.resend }));
    expect(await screen.findByText(t.resent)).toBeTruthy();
    expect(authRequest).toHaveBeenCalledExactlyOnceWith("/auth/verification/resend", { method: "POST" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    [401, "not_authenticated", "loginToResend"],
    [429, "resend_too_soon", "tooSoon"],
  ] as const)("explains a refused new link: HTTP %i", async (status, code, key) => {
    answers(() => apiError(400, "token_expired"));
    authRequest.mockRejectedValue(new ApiRequestError(status, code));
    render(<VerifyView token={TOKEN} />);
    await screen.findByText(t.expired);
    fireEvent.click(screen.getByRole("button", { name: t.resend }));
    expect(await screen.findByText(t[key])).toBeTruthy();
  });
});

describe("runtime language switching (NFR-16)", () => {
  it("shows the result in English after the switch", async () => {
    function English() {
      const { setLanguage } = useLanguage();
      return (
        <button type="button" onClick={() => setLanguage("en")}>
          EN
        </button>
      );
    }
    answers(() => json(200, { status: "verified" }));
    render(
      <>
        <English />
        <VerifyView token={TOKEN} />
      </>,
    );
    await screen.findByText(texts.tr.verified);
    fireEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(screen.getByText(texts.en.verified)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
