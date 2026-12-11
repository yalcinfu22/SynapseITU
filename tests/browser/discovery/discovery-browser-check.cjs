const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const [base, evidence] = process.argv.slice(2);

const ID = "00000000-0000-4000-8000-000000000001";
const SECOND = "00000000-0000-4000-8000-000000000002";

const MAIN = "Synthetic main opportunity";
const LONG = "Synthetic-" + "ResearchEngineering".repeat(10);

const EN = "Also interesting";
const TR = "\u0130lginizi \u00e7ekebilecek di\u011fer f\u0131rsatlar";

const mainResult = {
  outcome: "ok",
  mode: "llm",
  items: [{
    opportunity: {
      id: "synthetic-main",
      title: MAIN,
      institution: "Synthetic University",
      description: "Synthetic result",
      deadline: null,
    },
    reason: "Synthetic ranking explanation",
    missing_plus: [],
  }],
};

const discoveryResult = {
  outcome: "ok",
  mode: "full_text",
  coverage_degraded: true,
  items: [
    {
      opportunity_id: ID,
      title: LONG,
      institution: "Synthetic University",
      status: "closed",
      deadline: "2026-12-31T12:00:00+03:00",
      link: `/opportunities/${ID}`,
    },
    {
      opportunity_id: SECOND,
      title: "Synthetic archived opportunity",
      institution: "Synthetic Research Institute",
      status: "archived",
      deadline: null,
      link: `/opportunities/${SECOND}`,
    },
  ],
};

const switchOff = {
  outcome: "switch_off",
  mode: null,
  coverage_degraded: false,
  items: [],
};

const auditResults = [];

let checks = 0;

function pass(message) {
  checks += 1;
  console.log(`PASS ${checks}: ${message}`);
}

function deferred() {
  let resolve;
  const promise = new Promise((yes) => {
    resolve = yes;
  });
  return { promise, resolve };
}

async function noOverflow(page, label) {
  const sizes = await page.evaluate(() => ({
    viewport: innerWidth,
    document: document.documentElement.scrollWidth,
  }));

  assert.ok(
    sizes.document <= sizes.viewport,
    `${label}: ${JSON.stringify(sizes)}`,
  );

  pass(`${label}: no horizontal overflow`);
}

async function focusIsMain(page) {
  await page.waitForFunction(() =>
    document.activeElement?.id === "main-content"
  );
}

async function audit(page, region, width, language) {
  await page.addScriptTag({
    path: require.resolve("axe-core"),
  });

  const result = await region.evaluate(async (element) =>
    window.axe.run(element, {
      runOnly: {
        type: "tag",
        values: [
          "wcag2a",
          "wcag2aa",
          "wcag21a",
          "wcag21aa",
        ],
      },
    })
  );

  const record = {
    width,
    language,
    passes: result.passes.length,
    incomplete: result.incomplete.map((item) => item.id),
    violations: result.violations.map((item) => ({
      id: item.id,
      impact: item.impact,
      targets: item.nodes.map((node) => node.target),
    })),
  };

  auditResults.push(record);

  console.log("AXE:", JSON.stringify(record));

  if (record.violations.length === 0) {
    pass(`${language} at ${width}px: zero Discovery axe violations`);
  }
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
        serviceWorkers: "block",
        timezoneId: "Europe/Istanbul",
      });

      const page = await context.newPage();

      const mainCalls = [];
      const discoveryCalls = [];
      const external = [];
      const pageErrors = [];

      let scenario = "success";
      let gate = null;

      page.on("pageerror", (error) => {
        pageErrors.push(error.message);
      });

      try {
        // Intercept synthetic API requests and block external
        // HTTP destinations. No real account or AI call is used.
        await context.route("**/*", async (route) => {
          const request = route.request();
          const url = new URL(request.url());

          if (url.origin !== base) {
            external.push(url.origin);
            await route.abort();
            return;
          }

          if (url.pathname === "/__review_api/ai-search/runs") {
            mainCalls.push({
              method: request.method(),
              body: request.postDataJSON(),
            });

            await route.fulfill({ json: mainResult });
            return;
          }

          if (url.pathname.startsWith("/__review_api/discovery/")) {
            const currentScenario = scenario;
            const currentGate = gate;

            discoveryCalls.push({
              path: url.pathname,
              method: request.method(),
              body: request.postData(),
            });

            if (currentGate) {
              await currentGate.promise;
            }

            if (currentScenario === "switch_off") {
              await route.fulfill({ json: switchOff });
              return;
            }

            if (currentScenario === "denied") {
              await route.fulfill({
                status: 403,
                json: {
                  error: { code: "synthetic_denial" },
                },
              });
              return;
            }

            if (currentScenario === "unavailable") {
              await route.fulfill({
                status: 503,
                json: {
                  error: { code: "synthetic_private_marker" },
                },
              });
              return;
            }

            await route.fulfill({
              json: discoveryResult,
            });

            return;
          }

          await route.continue();
        });

        console.log(`\n=== Chromium: ${width}px ===`);

        await page.goto(`${base}/most-fitting`);

        await page.getByText(MAIN, {
          exact: true,
        }).waitFor();

        assert.equal(mainCalls.length, 1);
        assert.equal(discoveryCalls.length, 0);

        assert.equal(
          await page.getByRole("region", {
            name: TR,
            exact: true,
          }).count(),
          0,
        );

        pass(`${width}px: actual page remains inactive by default`);

        await page.goto(`${base}/discovery-browser-review`);

        await page.getByText(MAIN, {
          exact: true,
        }).waitFor();

        await page.getByRole("button", {
          name: "English",
          exact: true,
        }).click();

        const region = page.getByRole("region", {
          name: EN,
          exact: true,
        });

        await region.waitFor();

        assert.equal(mainCalls.length, 2);
        assert.equal(discoveryCalls.length, 0);

        pass(`${width}px: capability does not trigger automatic search`);

        const summary = region.getByRole("button", {
          name: "Search with CV summary",
          exact: true,
        });

        const interests = region.getByRole("button", {
          name: "Discover by interests",
          exact: true,
        });

        gate = deferred();

        await summary.focus();
        await page.keyboard.press("Enter");

        await page.waitForFunction(() => {
          const heading = document.activeElement;
          return heading?.tagName === "H2" &&
            heading.textContent === "Also interesting";
        });

        assert.equal(await summary.isDisabled(), true);
        assert.equal(await interests.isDisabled(), true);

        pass(`${width}px: keyboard focus remains stable during loading`);

        gate.resolve();
        gate = null;

        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).waitFor();

        assert.equal(discoveryCalls.length, 1);

        assert.deepEqual(discoveryCalls[0], {
          path: "/__review_api/discovery/search",
          method: "POST",
          body: JSON.stringify({ limit: 10 }),
        });

        assert.equal(mainCalls.length, 2);

        pass(`${width}px: CV-summary request contract and isolation`);

        assert.equal(
          await region.getByRole("link", {
            name: LONG,
            exact: true,
          }).getAttribute("href"),
          `/opportunities/${ID}`,
        );

        await region.getByText("Closed", {
          exact: true,
        }).waitFor();

        await region.getByText("Archived", {
          exact: true,
        }).waitFor();

        await region.getByText("Keyword matching", {
          exact: true,
        }).waitFor();

        await region.getByText(
          "Some opportunities could not be searched safely.",
          { exact: true },
        ).waitFor();

        pass(`${width}px: publication status, mode, links and degraded coverage`);

        await noOverflow(page, `Discovery EN ${width}px`);

        await page.screenshot({
          path: path.join(evidence, `discovery-en-${width}.png`),
          fullPage: true,
        });

        await audit(page, region, width, "EN");

        await page.getByRole("button", {
          name: "T\u00fcrk\u00e7e",
          exact: true,
        }).click();

        const turkish = page.getByRole("region", {
          name: TR,
          exact: true,
        });

        await turkish.getByText("Kapal\u0131", {
          exact: true,
        }).waitFor();

        await turkish.getByText("Ar\u015fivlenmi\u015f", {
          exact: true,
        }).waitFor();

        await turkish.getByText(
          "Anahtar kelime e\u015fle\u015ftirmesi",
          { exact: true },
        ).waitFor();

        await page.waitForFunction(() =>
          document.documentElement.lang === "tr"
        );

        assert.equal(mainCalls.length, 2);
        assert.equal(discoveryCalls.length, 1);

        pass(`${width}px: Turkish translation without replay`);

        await noOverflow(page, `Discovery TR ${width}px`);

        await page.screenshot({
          path: path.join(evidence, `discovery-tr-${width}.png`),
          fullPage: true,
        });

        await audit(page, turkish, width, "TR");

        await page.getByRole("button", {
          name: "English",
          exact: true,
        }).click();

        await region.waitFor();

        scenario = "unavailable";

        await interests.click();

        await region.getByText(
          "Discovery is temporarily unavailable.",
          { exact: true },
        ).waitFor();

        assert.equal(
          await page.getByText(
            /synthetic_private_marker/,
          ).count(),
          0,
        );

        assert.equal(mainCalls.length, 2);
        assert.equal(discoveryCalls.length, 2);

        assert.deepEqual(discoveryCalls[1], {
          path: "/__review_api/discovery/interests",
          method: "POST",
          body: null,
        });

        await page.getByText(MAIN, {
          exact: true,
        }).waitFor();

        pass(`${width}px: sanitized independent service failure`);

        scenario = "success";

        await region.getByRole("button", {
          name: "Retry discovery",
          exact: true,
        }).click();

        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).waitFor();

        assert.equal(discoveryCalls.length, 3);
        assert.equal(mainCalls.length, 2);

        pass(`${width}px: explicit retry affects only Discovery`);

        // Replace the synthetic authorization generation while
        // focus is on a completed result.
        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).focus();

        await page.evaluate(() => {
          window.dispatchEvent(new Event("review-replace"));
        });

        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).waitFor({ state: "detached" });

        await focusIsMain(page);

        assert.equal(discoveryCalls.length, 3);

        pass(`${width}px: session replacement clears results and restores focus`);

        scenario = "switch_off";

        await summary.focus();
        await page.keyboard.press("Enter");

        await region.waitFor({ state: "detached" });

        await focusIsMain(page);

        assert.equal(mainCalls.length, 2);
        assert.equal(discoveryCalls.length, 4);

        await page.getByText(MAIN, {
          exact: true,
        }).waitFor();

        pass(`${width}px: disabled Discovery hides independently`);

        await page.evaluate(() => {
          window.dispatchEvent(new Event("review-replace"));
        });

        await region.waitFor();

        scenario = "denied";

        await summary.focus();
        await page.keyboard.press("Enter");

        await region.waitFor({ state: "detached" });

        await focusIsMain(page);

        assert.equal(discoveryCalls.length, 5);
        assert.equal(mainCalls.length, 2);

        pass(`${width}px: authorization denial withdraws UI and restores focus`);

        await page.evaluate(() => {
          window.dispatchEvent(new Event("review-replace"));
        });

        await region.waitFor();

        scenario = "success";

        await interests.click();

        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).waitFor();

        await region.getByRole("link", {
          name: LONG,
          exact: true,
        }).focus();

        await page.evaluate(() => {
          window.dispatchEvent(new Event("review-withdraw"));
        });

        await region.waitFor({ state: "detached" });

        await focusIsMain(page);

        assert.equal(discoveryCalls.length, 6);
        assert.equal(mainCalls.length, 2);

        pass(`${width}px: capability withdrawal removes completed results`);

        const storage = await page.evaluate(() => ({
          local: localStorage.length,
          session: sessionStorage.length,
        }));

        assert.deepEqual(storage, {
          local: 0,
          session: 0,
        });

        assert.deepEqual(external, []);
        assert.deepEqual(pageErrors, []);

        pass(`${width}px: no storage, external HTTP or uncaught page errors`);

        console.log("Main request count:", mainCalls.length);
        console.log("Discovery request count:", discoveryCalls.length);

      } catch (error) {
        await page.screenshot({
          path: path.join(evidence, `failure-${width}.png`),
          fullPage: true,
        }).catch(() => {});

        throw error;
      } finally {
        gate?.resolve();
        await context.close();
      }
    }
  } finally {
    fs.writeFileSync(
      path.join(evidence, "axe-results.json"),
      JSON.stringify(auditResults, null, 2),
    );

    await browser.close();
  }

  assert.equal(auditResults.length, 4);

  assert.ok(
    auditResults.every((audit) =>
      audit.violations.length === 0
    ),
    "Discovery accessibility violations require inspection.",
  );

  console.log(`BROWSER ACCEPTANCE PASSED: ${checks} checks`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
