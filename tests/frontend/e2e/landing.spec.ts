import { expect, test } from "@playwright/test";

test("the public landing page supports Turkish, English and Turkish again", async ({ page }) => {
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.getByRole("main").getByRole("heading", { level: 1, name: "SynapseITU" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "tr");
  await expect(page.getByText("Öğrencileri akademik ve araştırma fırsatlarıyla buluşturuyoruz.")).toBeVisible();
  await page.getByRole("button", { name: "EN English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("main").getByText("Connecting students with academic and research opportunities.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "TR Türkçe" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "tr");
  await expect(page.getByText("Öğrencileri akademik ve araştırma fırsatlarıyla buluşturuyoruz.")).toBeVisible();
  await expect(page.getByRole("main").getByText("Connecting students with academic and research opportunities.", { exact: true })).toHaveCount(0);
});
