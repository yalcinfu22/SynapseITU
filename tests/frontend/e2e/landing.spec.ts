import { expect, test } from "@playwright/test";

test("the public landing page introduces SynapseITU", async ({ page }) => {
  await page.goto("/");

  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { level: 1, name: "SynapseITU" })).toBeVisible();
  await expect(
    main.getByText("Connecting students with academic and research opportunities.", { exact: true }),
  ).toBeVisible();
});
