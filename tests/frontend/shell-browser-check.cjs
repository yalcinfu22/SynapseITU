
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const BASE =
  process.env.UI_CHECK_URL || "http://localhost:3001";

const TITLE = "Research Assistant " + "Python".repeat(15);

const opportunity = {
  id: "test-opportunity",
  title: TITLE,
  description: "Synthetic browser test opportunity",
  institution: "ITU",
  deadline: "2026-12-31",
};

async function checkOverflow(page, description) {
  const dimensions = await page.evaluate(() => ({
    viewport: window.innerWidth,
    document: document.documentElement.scrollWidth,
  }));

  assert.ok(
    dimensions.document <= dimensions.viewport,
    `${description}: horizontal overflow (${dimensions.document} > ${dimensions.viewport})`,
  );

  console.log(`PASS: ${description}`);
}

async function main() {
  const browser = await chromium.launch({
    headless: true,
  });

  try {
    for (const width of [375, 1366]) {
      const context = await browser.newContext({
        viewport: {
          width,
          height: 900,
        },
      });

      try {
        const page = await context.newPage();

        let aiRequests = 0;
        let searchRequests = 0;

        const cors = {
          "access-control-allow-origin": "*",
          "access-control-allow-methods":
            "GET, POST, OPTIONS",
          "access-control-allow-headers":
            "content-type",
        };

        // Synthetic responses: never spend real AI credits.
        await page.route(
          /\/eligibility\/opportunities(?:\?.*)?$/,
          async (route) => {
            if (route.request().method() === "OPTIONS") {
              await route.fulfill({
                status: 204,
                headers: cors,
              });
              return;
            }

            searchRequests += 1;

            await route.fulfill({
              headers: cors,
              json: {
                items: [
                  {
                    opportunity,
                    verdict: "eligible",
                    blockers: [],
                    unmet: [],
                    cannot_check: [],
                  },
                ],
                hint: null,
              },
            });
          },
        );

        await page.route(
          /\/ai-search\/runs$/,
          async (route) => {
            if (route.request().method() === "OPTIONS") {
              await route.fulfill({
                status: 204,
                headers: cors,
              });
              return;
            }

            aiRequests += 1;

            await route.fulfill({
              headers: cors,
              json: {
                outcome: "ok",
                mode: "llm",
                items: [
                  {
                    opportunity,
                    reason:
                      "Synthetic ranking explanation",
                    missing_plus: [],
                  },
                ],
              },
            });
          },
        );

        // Landing page.
        await page.goto(`${BASE}/`);

        await page.getByRole("heading", {
          name: "SynapseITU",
          level: 1,
        }).waitFor();

        await checkOverflow(
          page,
          `Home TR at ${width}px`,
        );

        // Skip link keyboard behavior.
        await page.keyboard.press("Tab");

        assert.equal(
          await page.locator(":focus").getAttribute("href"),
          "#main-content",
        );

        await page.keyboard.press("Enter");

        assert.equal(
          await page.evaluate(
            () => document.activeElement?.id,
          ),
          "main-content",
        );

        console.log(
          `PASS: keyboard skip link at ${width}px`,
        );

        if (width === 375) {
          const menu = page.getByRole("button", {
            name: "Menü",
            exact: true,
          });

          await menu.click();

          assert.equal(
            await menu.getAttribute("aria-expanded"),
            "true",
          );

          await checkOverflow(
            page,
            "Expanded mobile navigation",
          );

          await menu.click();
        }

        await page.getByRole("button", {
          name: "EN English",
        }).click();

        await page.getByText(
          "Connecting students with academic and research opportunities.",
          { exact: true },
        ).waitFor();

        await checkOverflow(
          page,
          `Home EN at ${width}px`,
        );

        // Search page with a deliberately long result title.
        await page.goto(`${BASE}/search`);

        await page.getByLabel(
          "Anahtar kelimeler",
        ).fill("Python");

        await page.getByRole("button", {
          name: "Ara",
          exact: true,
        }).click();

        await page.getByText(TITLE, {
          exact: true,
        }).waitFor();

        await checkOverflow(
          page,
          `Search TR at ${width}px`,
        );

        const searchesBeforeSwitch = searchRequests;

        await page.getByRole("button", {
          name: "EN English",
        }).click();

        await page.getByRole("heading", {
          name: "Search opportunities",
          level: 1,
        }).waitFor();

        assert.equal(
          await page.getByLabel("Keywords").inputValue(),
          "Python",
        );

        assert.equal(
          searchRequests,
          searchesBeforeSwitch,
        );

        await checkOverflow(
          page,
          `Search EN at ${width}px`,
        );

        // Most Fitting page.
        await page.goto(`${BASE}/most-fitting`);

        await page.getByText(TITLE, {
          exact: true,
        }).waitFor();

        await checkOverflow(
          page,
          `Most Fitting TR at ${width}px`,
        );

        assert.equal(aiRequests, 1);

        await page.getByRole("button", {
          name: "EN English",
        }).click();

        await page.getByRole("heading", {
          name: "Most fitting for me",
          level: 1,
        }).waitFor();

        assert.equal(aiRequests, 1);

        await checkOverflow(
          page,
          `Most Fitting EN at ${width}px`,
        );

        console.log(
          `PASS: language changes preserve requests at ${width}px`,
        );
      } finally {
        await context.close();
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
