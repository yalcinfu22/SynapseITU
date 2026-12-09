const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const BASE =
  process.env.PROFILE_CHECK_URL ||
  "http://127.0.0.1:3002";

const API = "http://127.0.0.1:39999";

const VERSION = "a".repeat(64);

const CV_URL = "/profiles/me/cv";

const DOCUMENT = {
  id: "synthetic-document",
  size_bytes: 1024,
  consent_version: VERSION,
  consented_at: "2026-12-08T12:00:00Z",
  uploaded_at: "2026-12-08T12:00:00Z",
};

const PENDING = {
  status: "pending",
  summary: null,
};

const READY = {
  status: "ready",
  summary: {
    skills: ["Synthetic Python skill"],
    interests: ["Synthetic research interest"],
  },
};

function emptyProfile() {
  return {
    education: [],
    skills: [],
    projects: [],
    interests: [],
    preferences: {
      locations: [],
      opportunity_types: [],
    },
    completeness: {
      completed_sections: 0,
      total_sections: 5,
      percentage: 0,
      qualifies_for_reward: false,
    },
  };
}

function calculateCompleteness(profile) {
  const completed = [
    profile.education.length > 0,
    profile.skills.length > 0,
    profile.projects.length > 0,
    profile.interests.length > 0,
    profile.preferences.locations.length > 0 ||
      profile.preferences.opportunity_types.length > 0,
  ].filter(Boolean).length;

  return {
    completed_sections: completed,
    total_sections: 5,
    percentage: completed * 20,
    qualifies_for_reward:
      completed >= 4 &&
      profile.education.length > 0 &&
      profile.skills.length > 0,
  };
}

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

async function installSyntheticApi(page) {
  const state = {
    profile: emptyProfile(),
    document: { ...DOCUMENT },
    summary: PENDING,
    requests: [],
    unexpected: [],
  };

  const cors = {
    "access-control-allow-origin": new URL(BASE).origin,
    "access-control-allow-credentials": "true",
    "access-control-allow-methods":
      "GET, PATCH, POST, DELETE, OPTIONS",
    "access-control-allow-headers": "content-type",
    "cache-control": "no-store",
  };

  await page.route(`${API}/**`, async (route) => {
    const request = route.request();
    const method = request.method();

    const path = new URL(
      request.url(),
    ).pathname;

    if (method === "OPTIONS") {
      await route.fulfill({
        status: 204,
        headers: cors,
      });

      return;
    }

    state.requests.push({
      method,
      path,
    });

    async function json(body, status = 200) {
      await route.fulfill({
        status,
        headers: cors,
        json: body,
      });
    }

    async function missingCv() {
      await json(
        {
          error: {
            code: "cv_not_found",
            message: "No synthetic CV.",
          },
        },
        404,
      );
    }

    if (
      path === "/profiles/me" &&
      method === "GET"
    ) {
      await json(state.profile);
      return;
    }

    if (
      path === "/profiles/me" &&
      method === "PATCH"
    ) {
      const changes = request.postDataJSON();

      state.profile = {
        ...state.profile,
        ...changes,
      };

      state.profile.completeness =
        calculateCompleteness(state.profile);

      await json(state.profile);

      return;
    }

    if (
      path === `${CV_URL}/consent` &&
      method === "GET"
    ) {
      await json({
        consent_version: VERSION,
        external_services: [
          "Synthetic AI recipient",
          "Synthetic tracing recipient",
        ],
      });

      return;
    }

    if (
      path === `${CV_URL}/summary` &&
      method === "GET"
    ) {
      if (!state.document) {
        await missingCv();
      } else {
        await json(state.summary);
      }

      return;
    }

    if (
      path === CV_URL &&
      method === "GET"
    ) {
      if (!state.document) {
        await missingCv();
      } else {
        await json(state.document);
      }

      return;
    }

    if (
      path === CV_URL &&
      method === "POST"
    ) {
      const contentType =
        request.headers()["content-type"] || "";

      assert.match(
        contentType,
        /^multipart\/form-data;\s*boundary=/,
      );

      const body = request.postData() || "";

      assert.match(
        body,
        /name="file"; filename="synthetic\.pdf"/,
      );

      assert.match(
        body,
        /name="accepted"\r\n\r\ntrue/,
      );

      assert.ok(
        body.includes(VERSION),
        "Current consent version missing",
      );

      state.document = {
        ...DOCUMENT,
        id: "synthetic-replacement",
      };

      state.summary = PENDING;

      await json(state.document, 201);

      return;
    }

    if (
      path === CV_URL &&
      method === "DELETE"
    ) {
      state.document = null;
      state.summary = PENDING;

      await route.fulfill({
        status: 204,
        headers: cors,
      });

      return;
    }

    state.unexpected.push(`${method} ${path}`);

    await json(
      {
        error: {
          code: "unexpected_request",
          message: "Unexpected synthetic request.",
        },
      },
      500,
    );
  });

  return state;
}

function countRequests(
  state,
  method,
  path,
) {
  return state.requests.filter(
    (request) =>
      request.method === method &&
      request.path === path,
  ).length;
}

async function checkProfile(browser, width) {
  const context = await browser.newContext({
    viewport: {
      width,
      height: 900,
    },
  });

  try {
    const page = await context.newPage();

    const pageErrors = [];

    page.on("pageerror", (error) => {
      pageErrors.push(error.name);
    });

    const state = await installSyntheticApi(page);

    await page.goto(`${BASE}/profile`);

    await page.getByRole("heading", {
      name: "Profilim",
      level: 1,
    }).waitFor();

    await page.getByText("Özet bekleniyor", {
      exact: true,
    }).waitFor();

    await checkOverflow(
      page,
      `Profile TR at ${width}px`,
    );

    // Keyboard skip link.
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
      `PASS: profile skip link at ${width}px`,
    );

    // Independent profile section save.
    await page.getByRole("textbox", {
      name: "İlgi alanları",
      exact: true,
    }).fill("Unsaved synthetic research interest");

    await page.getByRole("textbox", {
      name: "Beceriler",
      exact: true,
    }).fill("Python\nPostgreSQL");

    await page.getByRole("button", {
      name: "Bölümü kaydet: Beceriler",
      exact: true,
    }).click();

    await page.getByText("Bölüm kaydedildi.", {
      exact: true,
    }).waitFor();

    assert.deepEqual(
      state.profile.skills,
      ["Python", "PostgreSQL"],
    );

    assert.deepEqual(
      state.profile.interests,
      [],
    );

    assert.equal(
      await page.getByRole("progressbar").getAttribute("value"),
      "20",
    );

    assert.equal(
      countRequests(
        state,
        "PATCH",
        "/profiles/me",
      ),
      1,
    );

    console.log(
      `PASS: independent section save at ${width}px`,
    );

    // Language switching does not restart requests
    // or discard the other section's draft.
    const beforeLanguage = state.requests.length;

    await page.getByRole("button", {
      name: "English",
      exact: true,
    }).click();

    await page.getByRole("heading", {
      name: "My profile",
      level: 1,
    }).waitFor();

    assert.equal(
      await page.getByRole("textbox", {
        name: "Interests",
        exact: true,
      }).inputValue(),
      "Unsaved synthetic research interest",
    );

    assert.equal(
      state.requests.length,
      beforeLanguage,
    );

    assert.equal(
      await page.locator("html").getAttribute("lang"),
      "en",
    );

    await checkOverflow(
      page,
      `Profile EN at ${width}px`,
    );

    console.log(
      `PASS: language switch preserves unsaved input at ${width}px`,
    );

    // Refreshing a pending summary only performs reads.
    state.summary = READY;

    await page.getByRole("button", {
      name: "Refresh CV information",
      exact: true,
    }).first().click();

    await page.getByText("Summary ready", {
      exact: true,
    }).waitFor();

    await page.getByText("Synthetic Python skill", {
      exact: true,
    }).waitFor();

    assert.equal(
      countRequests(state, "POST", CV_URL),
      0,
    );

    await checkOverflow(
      page,
      `Ready summary at ${width}px`,
    );

    // Native browser PDF input and explicit consent.
    await page.locator(
      "#profile-cv-file",
    ).setInputFiles({
      name: "synthetic.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from(
        "%PDF-1.7 synthetic browser fixture",
      ),
    });

    const replace = page.getByRole("button", {
      name: "Replace CV",
      exact: true,
    });

    assert.equal(
      await replace.isDisabled(),
      true,
    );

    await page.getByRole("checkbox", {
      name: "I consent to the disclosed CV processing.",
    }).check();

    assert.equal(
      await replace.isEnabled(),
      true,
    );

    await replace.click();

    await page.getByText(
      "Your CV was uploaded successfully.",
      { exact: true },
    ).waitFor();

    await page.getByText(
      "Summary pending",
      { exact: true },
    ).waitFor();

    assert.equal(
      countRequests(state, "POST", CV_URL),
      1,
    );

    assert.equal(
      await page.getByText("Synthetic Python skill", {
        exact: true,
      }).count(),
      0,
    );

    console.log(
      `PASS: explicit consent and replacement at ${width}px`,
    );

    // Native dialog cancellation through Escape.
    await page.getByRole("button", {
      name: "Delete CV",
      exact: true,
    }).click();

    const dialog = page.getByRole("dialog", {
      name: "Delete your private CV?",
    });

    await dialog.waitFor();

    assert.equal(
      countRequests(state, "DELETE", CV_URL),
      0,
    );

    await page.keyboard.press("Escape");

    await dialog.waitFor({
      state: "hidden",
    });

    assert.equal(
      countRequests(state, "DELETE", CV_URL),
      0,
    );

    console.log(
      `PASS: native dialog cancellation at ${width}px`,
    );

    // Explicitly confirmed deletion.
    await page.getByRole("button", {
      name: "Delete CV",
      exact: true,
    }).click();

    await dialog.getByRole("button", {
      name: "Delete CV",
      exact: true,
    }).click();

    await page.getByText(
      "You have not uploaded a CV.",
      { exact: true },
    ).waitFor();

    assert.equal(
      countRequests(state, "DELETE", CV_URL),
      1,
    );

    assert.equal(
      state.document,
      null,
    );

    await checkOverflow(
      page,
      `Deleted CV state at ${width}px`,
    );

    assert.deepEqual(
      pageErrors,
      [],
      "Unexpected browser JavaScript errors",
    );

    assert.deepEqual(
      state.unexpected,
      [],
      "Unexpected API requests",
    );

    console.log(
      `PASS: complete browser workflow at ${width}px`,
    );
  } finally {
    await context.close();
  }
}

async function main() {
  const browser = await chromium.launch({
    headless: true,
  });

  try {
    for (const width of [375, 1366]) {
      await checkProfile(browser, width);
    }

    console.log(
      "ALL PROFILE BROWSER CHECKS PASSED",
    );
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});