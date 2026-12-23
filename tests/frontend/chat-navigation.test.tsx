import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { RoleNavigation } from "@/components/layout/role-navigation";
import { LanguageProvider } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import type { UserRole } from "@/lib/current-user";

const t = commonTexts.tr;
afterEach(cleanup);

function openMenu(role: UserRole | null, verified: boolean) {
  render(<LanguageProvider>
    <RoleNavigation role={role} verified={verified} pathname="/chat" />
  </LanguageProvider>);
  fireEvent.click(screen.getByRole("button", { name: t.menu }));
}

describe("chat navigation eligibility", () => {
  it("links the university assistant for a verified student", () => {
    openMenu("student", true);
    const link = screen.getByRole("link", { name: t.chat });
    expect(link.getAttribute("href")).toBe("/chat");
    expect(link.getAttribute("aria-current")).toBe("page");
  });

  it.each([["student", false], ["owner", true], ["admin", true], [null, false]] as const)(
    "does not offer the assistant for %s verified=%s",
    (role, verified) => {
      openMenu(role, verified);
      expect(screen.queryByRole("link", { name: t.chat })).toBeNull();
    },
  );
});
