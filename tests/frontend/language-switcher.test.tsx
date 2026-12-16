
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";

afterEach(() => {
  cleanup();
  document.documentElement.lang = "";
});

describe("language switcher (WBS-14.4, NFR-16)", () => {
  it("marks Turkish as the initially selected language", () => {
    render(
      <LanguageProvider>
        <LanguageSwitcher />
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("button", { name: "Türkçe" })
        .getAttribute("aria-pressed"),
    ).toBe("true");

    expect(
      screen.getByRole("button", { name: "English" })
        .getAttribute("aria-pressed"),
    ).toBe("false");
  });

  it("switches the selected language and accessible labels", () => {
    render(
      <LanguageProvider>
        <LanguageSwitcher />
      </LanguageProvider>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "English" }),
    );

    expect(document.documentElement.lang).toBe("en");

    expect(
      screen.getByRole("group", { name: "Language" }),
    ).toBeTruthy();

    expect(
      screen.getByRole("button", { name: "English" })
        .getAttribute("aria-pressed"),
    ).toBe("true");

    fireEvent.click(
      screen.getByRole("button", { name: "Türkçe" }),
    );

    expect(document.documentElement.lang).toBe("tr");

    expect(
      screen.getByRole("group", { name: "Dil" }),
    ).toBeTruthy();
  });
});
