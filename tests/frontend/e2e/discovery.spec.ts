import { expect, test } from "@playwright/test";

for (const width of [375, 1366]) {
  test(`Discovery stays inactive for an anonymous visitor at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });

    const searchRequests: string[] = [];

    // Prevent unexpected searches from reaching a real backend.
    await page.route(
      (url) => [
        "/ai-search/runs",
        "/discovery/search",
        "/discovery/interests",
      ].some((path) => url.pathname.endsWith(path)),
      async (route) => {
        searchRequests.push(route.request().url());
        await route.abort();
      },
    );

    await page.goto("/most-fitting");

    const main = page.getByRole("main");

    await expect(main.getByText(
      "Bu sayfayı görmek için giriş yapın.",
    )).toBeVisible();

    await expect(page.locator("html")).toHaveAttribute("lang", "tr");

    await expect(page.getByRole("region", {
      name: "İlginizi çekebilecek diğer fırsatlar",
    })).toHaveCount(0);

    expect(await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    )).toBe(true);

    await page.getByRole("button", { name: "EN English" }).click();

    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(main.getByText("Log in to see this page.")).toBeVisible();

    await expect(page.getByRole("region", {
      name: "Also interesting",
    })).toHaveCount(0);

    expect(await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    )).toBe(true);

    await page.getByRole("button", { name: "TR Türkçe" }).click();

    await expect(page.locator("html")).toHaveAttribute("lang", "tr");

    await expect(main.getByText(
      "Bu sayfayı görmek için giriş yapın.",
    )).toBeVisible();

    expect(searchRequests).toEqual([]);
  });
}
