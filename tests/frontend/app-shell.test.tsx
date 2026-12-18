
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

import {
  AppShell,
  CurrentUserShell,
} from "@/components/layout/app-shell";
import { NotificationProvider } from "@/components/notification-navigation";
import { RoleNavigation } from "@/components/layout/role-navigation";
import { LanguageProvider } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import type { UserRole } from "@/lib/current-user";

const session = vi.hoisted(() => ({
  userId: null as string | null,
  role: null as UserRole | null,
  ready: true,
  verified: true,
  suspended: false,
  get: vi.fn(),
}));

vi.mock("@/components/auth-provider", async original => ({
  ...await original<object>(),
  useAuth: () => ({
    ready: session.ready,
    user: session.role ? {
      id: session.userId, role: session.role, verified: session.verified, suspended: session.suspended,
    } : null,
    get: session.get,
  }),
}));

vi.mock("next/navigation", async (importOriginal) => {
  const original =
    await importOriginal<typeof import("next/navigation")>();

  return {
    ...original,
    usePathname: () => "/search",
  };
});

beforeEach(() => {
  session.userId = null;
  session.role = null;
  session.ready = true;
  session.verified = true;
  session.suspended = false;
  session.get.mockReset().mockResolvedValue({ count: 0 });
});

afterEach(() => {
  cleanup();
  document.documentElement.lang = "";
});

const t = commonTexts.tr;

function renderNavigation(
  role: UserRole | null,
  pathname = "/",
) {
  return render(
    <LanguageProvider>
      <RoleNavigation
        role={role}
        verified
        pathname={pathname}
      />
    </LanguageProvider>,
  );
}

describe("role-aware navigation (WBS-14.4)", () => {
  it("shows visitor navigation when no authenticated user is known", () => {
    render(
      <LanguageProvider>
        <NotificationProvider><CurrentUserShell>
          <main>Content</main>
        </CurrentUserShell></NotificationProvider>
      </LanguageProvider>,
    );

    expect(screen.getByText(t.login)).toBeTruthy();

    expect(
      screen.queryByRole("link", {
        name: t.mostFitting,
      }),
    ).toBeNull();
  });

  it("does not trust a role without an authenticated user ID", () => {
    session.role = "student";

    render(
      <LanguageProvider>
        <NotificationProvider><CurrentUserShell>
          <main>Content</main>
        </CurrentUserShell></NotificationProvider>
      </LanguageProvider>,
    );

    expect(screen.getByText(t.login)).toBeTruthy();

    expect(
      screen.queryByRole("link", {
        name: t.mostFitting,
      }),
    ).toBeNull();
  });

  it("connects the authenticated student role to the shell", () => {
    session.userId = "student-a";
    session.role = "student";

    render(
      <LanguageProvider>
        <NotificationProvider><CurrentUserShell>
          <main>Content</main>
        </CurrentUserShell></NotificationProvider>
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("link", {
        name: t.search,
      }).getAttribute("aria-current"),
    ).toBe("page");

    expect(
      screen.getByRole("link", {
        name: t.mostFitting,
      }).getAttribute("href"),
    ).toBe("/most-fitting");
  });

  it("shows visitor navigation without student or admin links", () => {
    renderNavigation(null);

    expect(
      screen.getByRole("link", { name: t.home }),
    ).toBeTruthy();

    expect(screen.getByText(t.login)).toBeTruthy();

    expect(screen.getByRole("link", { name: t.login }).getAttribute("href")).toBe("/login");
    expect(screen.getByRole("link", { name: t.register }).getAttribute("href")).toBe("/register");

    expect(
      screen.queryByText(t.mostFitting),
    ).toBeNull();

    expect(
      screen.queryByText(t.admin),
    ).toBeNull();
  });

  it("shows the implemented student destinations", () => {
    renderNavigation("student", "/search");

    const search = screen.getByRole("link", {
      name: t.search,
    });

    expect(search.getAttribute("href")).toBe("/search");

    expect(
      search.getAttribute("aria-current"),
    ).toBe("page");

    expect(
      screen.getByRole("link", {
        name: t.mostFitting,
      }).getAttribute("href"),
    ).toBe("/most-fitting");

    expect(screen.getByText(t.profile)).toBeTruthy();

    // The integrated profile route is now implemented.
    expect(
      screen.getByRole("link", { name: t.profile }).getAttribute("href"),
    ).toBe("/profile");

    expect(
      screen.queryByText(t.admin),
    ).toBeNull();
  });

  it("shows owner navigation without student-only destinations", () => {
    renderNavigation("owner");

    expect(
      screen.getByText(t.opportunities),
    ).toBeTruthy();

    expect(
      screen.getByText(t.boards),
    ).toBeTruthy();

    expect(
      screen.queryByText(t.mostFitting),
    ).toBeNull();

    expect(
      screen.queryByText(t.admin),
    ).toBeNull();
  });

  it("shows administration navigation for administrators", () => {
    renderNavigation("admin");

    expect(
      screen.getByText(t.admin),
    ).toBeTruthy();

    expect(
      screen.queryByText(t.mostFitting),
    ).toBeNull();

    expect(
      screen.queryByText(t.opportunities),
    ).toBeNull();
  });
});

describe("application shell", () => {
  it("contains the skip link and the page content", () => {
    render(
      <LanguageProvider>
        <AppShell role={null} pathname="/">
          <main id="main-content" tabIndex={-1}>
            Page content
          </main>
        </AppShell>
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("link", {
        name: t.skipToContent,
      }).getAttribute("href"),
    ).toBe("#main-content");

    expect(
      screen.getByRole("main").getAttribute("id"),
    ).toBe("main-content");
  });

  it("opens and closes the mobile navigation", () => {
    render(
      <LanguageProvider>
        <AppShell role={null} pathname="/">
          <main>Content</main>
        </AppShell>
      </LanguageProvider>,
    );

    const menu = screen.getByRole("button", {
      name: t.menu,
    });

    expect(
      menu.getAttribute("aria-expanded"),
    ).toBe("false");

    fireEvent.click(menu);

    expect(
      menu.getAttribute("aria-expanded"),
    ).toBe("true");

    fireEvent.click(menu);

    expect(
      menu.getAttribute("aria-expanded"),
    ).toBe("false");
  });

  it("translates navigation through the shared language switcher", () => {
    render(
      <LanguageProvider>
        <AppShell
          role="student"
          pathname="/search"
        >
          <main>Content</main>
        </AppShell>
      </LanguageProvider>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "English" }),
    );

    expect(
      screen.getByRole("navigation", {
        name: commonTexts.en.navigation,
      }),
    ).toBeTruthy();

    expect(
      screen.getByRole("link", {
        name: commonTexts.en.search,
      }),
    ).toBeTruthy();

    expect(document.documentElement.lang).toBe("en");
  });
});

describe("common language resources", () => {
  it("provides every shared text in both languages", () => {
    expect(
      Object.keys(commonTexts.tr).sort(),
    ).toEqual(
      Object.keys(commonTexts.en).sort(),
    );

    for (const value of Object.values(commonTexts.tr)) {
      expect(value.trim().length).toBeGreaterThan(0);
    }

    for (const value of Object.values(commonTexts.en)) {
      expect(value.trim().length).toBeGreaterThan(0);
    }
  });
});
