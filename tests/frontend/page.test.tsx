
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { commonTexts } from "@/i18n/resources/common";

vi.mock("@/components/auth-provider", () => ({ useAuth: () => ({ ready: true, user: null }) }));

afterEach(cleanup);

describe("landing page", () => {
  it("renders the SynapseITU heading", () => {
    render(
      <LanguageProvider>
        <Home />
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "SynapseITU",
      }),
    ).toBeTruthy();
  });

  it("translates the landing page at runtime", () => {
    render(
      <LanguageProvider>
        <LanguageSwitcher />
        <Home />
      </LanguageProvider>,
    );

    expect(
      screen.getByText(commonTexts.tr.homeDescription),
    ).toBeTruthy();

    fireEvent.click(
      screen.getByRole("button", { name: "EN English" }),
    );

    expect(
      screen.getByText(commonTexts.en.homeDescription),
    ).toBeTruthy();
  });
});
