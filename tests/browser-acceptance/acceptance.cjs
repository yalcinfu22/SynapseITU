/* Test-only. Real Next.js UI, real FastAPI runtime, real PostgreSQL, isolated Chromium. */
const assert = require("node:assert/strict");
const { chromium, request } = require(process.env.SYNAPSEITU_PLAYWRIGHT || "@playwright/test");

const UI = "http://localhost:3000";
const API = "http://localhost:8000";
const PASSWORD = "synthetic browser password";
const BROWSER = { "X-Synapse-Request": "browser", "Content-Type": "application/json" };

// Runs inside the page, so the browser applies real CORS and cookie rules.
async function call(page, method, path, { token, session, body, browser = false } = {}) {
  return page.evaluate(
    async ([api, method, path, token, session, body, browser, marker]) => {
      const headers = { Accept: "application/json" };
      if (body !== undefined) headers["Content-Type"] = "application/json";
      if (token) headers.Authorization = "Bearer " + token;
      if (browser) headers["X-Synapse-Request"] = marker;
      if (session) headers["X-Synapse-Session"] = session;
      const res = await fetch(api + path, {
        method, headers, credentials: browser ? "include" : "omit",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const text = await res.text();
      return { status: res.status, body: text ? JSON.parse(text) : null };
    },
    [API, method, path, token, session, body, browser, "browser"],
  );
}

const login = (page, who) =>
  call(page, "POST", "/auth/sessions", { browser: true, body: { email: `${who}@example.edu`, password: PASSWORD } });

async function newPage(browser) {
  const context = await browser.newContext({ baseURL: UI });
  const page = await context.newPage();
  await page.goto("/login");
  return { context, page };
}

const waitFor = (page, pathname, status) =>
  page.waitForResponse((r) => new URL(r.url()).pathname === pathname && r.url().startsWith(API) && r.status() === status);

// Sanitized diagnostics: API paths and statuses and static UI state only. Never bodies, headers,
// cookies, tokens or the typed credentials.
async function uiLogin(page, who) {
  const trace = [];
  const onResponse = (r) => {
    if (r.url().startsWith(API)) trace.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`);
  };
  page.on("response", onResponse);
  try {
    await page.goto("/login");
    await page.fill("input[name=email]", `${who}@example.edu`);
    await page.fill("input[name=password]", PASSWORD);
    // Register both waits before the click: the identity read follows the login immediately.
    const sessions = page.waitForResponse((r) => r.url() === API + "/auth/sessions" && r.request().method() === "POST", { timeout: 15000 });
    const identity = waitFor(page, "/auth/sessions/me", 200);
    await page.click("button[type=submit]", { timeout: 10000 });
    assert.equal((await sessions).status(), 201);
    await identity;
  } catch (error) {
    const submit = page.locator("button[type=submit]");
    const alerts = await page.locator("[role=alert]").allInnerTexts().catch(() => []);
    console.error("UI login diagnostics:", JSON.stringify({
      user: who, path: new URL(page.url()).pathname, submitDisabled: await submit.isDisabled().catch(() => null),
      alerts, apiResponses: trace,
    }));
    throw error;
  } finally {
    page.off("response", onResponse);
  }
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const results = [];
  const check = (name) => { results.push(name); console.log("PASS:", name); };
  try {
    // 1. Browser CORS and cookie behavior, login, current user.
    const a = await newPage(browser);
    const first = await login(a.page, "student");
    assert.equal(first.status, 201);
    assert.equal(first.body.token_type, "Bearer");
    const token = first.body.access_token;
    const session = first.body.session_id;
    const cookies = (await a.context.cookies(API + "/auth/sessions")).filter((c) => c.name === "synapse-local-refresh");
    assert.equal(cookies.length, 1);
    assert.equal(cookies[0].httpOnly, true);
    assert.equal(cookies[0].path, "/auth/sessions");
    assert.ok(!(await a.page.evaluate(() => document.cookie)).includes("synapse-local-refresh"));
    check("login from the allowed origin sets an HttpOnly path-scoped refresh cookie");
    const me = await call(a.page, "GET", "/auth/sessions/me", { token });
    assert.deepEqual(
      [me.status, me.body.role, me.body.verified, me.body.suspended], [200, "student", true, false]);
    check("current user");

    // 2. Notifications: inbox, unread count, mark read, preferences.
    const inbox = await call(a.page, "GET", "/notifications?limit=20", { token });
    assert.equal(inbox.status, 200);
    assert.equal(inbox.body.items.length, 3);
    assert.deepEqual(Object.keys(inbox.body.items[0]).sort(), ["created_at", "id", "kind", "read_at", "target"]);
    assert.equal((await call(a.page, "GET", "/notifications/unread-count", { token })).body.count, 3);
    const read = await call(a.page, "PUT", `/notifications/${inbox.body.items[0].id}/read`, { token, browser: true });
    assert.equal(read.status, 200);
    assert.equal(read.body.id, inbox.body.items[0].id);
    assert.notEqual(read.body.read_at, null);
    assert.equal((await call(a.page, "GET", "/notifications/unread-count", { token })).body.count, 2);
    check("inbox, unread count and mark-read");
    const prefs = await call(a.page, "GET", "/notifications/preferences", { token });
    assert.equal(prefs.body.items.length, 6);
    assert.ok(prefs.body.items.every((p) => p.enabled === true));
    const put = await call(a.page, "PUT", "/notifications/preferences/answers", { token, browser: true, body: { enabled: false } });
    assert.equal(put.status, 200);
    const after = await call(a.page, "GET", "/notifications/preferences", { token });
    assert.equal(after.body.items.find((p) => p.category === "answers").enabled, false);
    check("notification preferences");

    // 3. Refresh and logout.
    const refreshed = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true, session });
    assert.equal(refreshed.status, 200);
    assert.equal((await call(a.page, "GET", "/auth/sessions/me", { token: refreshed.body.access_token })).status, 200);
    const missing = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true });
    assert.equal(missing.status, 409);
    assert.equal(missing.body.error.code, "browser_session_changed");
    check("refresh rotates the credential; a missing session header answers 409 browser_session_changed");
    const out = await call(a.page, "DELETE", "/auth/sessions/current", { browser: true, session: refreshed.body.session_id });
    assert.equal(out.status, 204);
    const gone = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true, session: refreshed.body.session_id });
    assert.equal(gone.status, 401);
    assert.equal((await call(a.page, "GET", "/auth/sessions/me", { token: refreshed.body.access_token })).status, 401);
    check("logout revokes the session");

    // 4. Unauthorized access.
    const anon = await call(a.page, "GET", "/notifications");
    assert.deepEqual([anon.status, anon.body.error.code], [401, "not_authenticated"]);
    const s2 = await login(a.page, "student");
    const denied = await call(a.page, "GET", "/admin/settings", { token: s2.body.access_token });
    assert.deepEqual([denied.status, denied.body.error.code], [403, "forbidden"]);
    const deniedPatch = await call(a.page, "PATCH", "/admin/settings/ai_feature.ai_search", {
      token: s2.body.access_token, browser: true, body: { value: false },
    });
    assert.equal(deniedPatch.status, 403);
    const suspended = await login(a.page, "suspended");
    assert.deepEqual([suspended.status, suspended.body.error.code], [403, "account_suspended"]);
    check("unauthenticated, non-admin and suspended requests are rejected");

    // 5. Origin enforcement: real HTTP clients bypass CORS, so the server checks must hold.
    const raw = await request.newContext();
    const pre = (origin) => raw.fetch(API + "/auth/sessions", {
      method: "OPTIONS",
      headers: { Origin: origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-synapse-request,content-type" },
    });
    const okPre = await pre(UI);
    assert.equal(okPre.status(), 200);
    assert.equal(okPre.headers()["access-control-allow-origin"], UI);
    assert.equal(okPre.headers()["access-control-allow-credentials"], "true");
    for (const origin of ["http://evil.example", "http://localhost:3001", "https://localhost:3000"]) {
      const bad = await pre(origin);
      assert.equal(bad.status(), 400);
      assert.equal(bad.headers()["access-control-allow-origin"], undefined);
    }
    for (const headers of [
      { ...BROWSER, Origin: "http://evil.example" },
      { "Content-Type": "application/json", Origin: UI },
    ]) {
      const res = await raw.post(API + "/auth/sessions", { headers, data: { email: "student@example.edu", password: PASSWORD } });
      assert.equal(res.status(), 403);
    }
    check("preflight allows only the UI origin; forged origins and missing CSRF markers get 403");
    await a.context.close();

    // 6. Administrator authorization, settings, feature switch and audit.
    const b = await newPage(browser);
    const adminLogin = await login(b.page, "admin");
    assert.equal(adminLogin.status, 201);
    const t = adminLogin.body.access_token;
    const settings = await call(b.page, "GET", "/admin/settings", { token: t });
    assert.equal(settings.status, 200);
    assert.ok(settings.body.items.some((s) => s.key === "ai_feature.ai_search"));
    const patched = await call(b.page, "PATCH", "/admin/settings/ai_feature.ai_search", { token: t, browser: true, body: { value: true } });
    assert.deepEqual([patched.status, patched.body], [200, { key: "ai_feature.ai_search", value: true }]);
    const reread = await call(b.page, "GET", "/admin/settings", { token: t });
    assert.equal(reread.body.items.find((s) => s.key === "ai_feature.ai_search").value, true);
    const audit = await call(b.page, "GET", "/admin/audit-events?limit=20", { token: t });
    assert.equal(audit.status, 200);
    assert.ok(audit.body.items.some((event) => event.action === "settings.update"));
    const users = await call(b.page, "GET", "/admin/users?limit=20", { token: t });
    assert.ok(users.body.items.length >= 3);
    check("administrator settings, feature switch, audit and user list");
    await b.context.close();

    // 7. The real UI against the real runtime. Navigation uses the frontend's own links and every
    // response wait is coordinated with its trigger, so a failure surfaces as its own error.
    const c = await newPage(browser);
    const seen = [];
    c.page.on("response", (r) => { if (r.url().startsWith(API)) seen.push([r.request().method(), new URL(r.url()).pathname, r.status()]); });
    await uiLogin(c.page, "student");
    const main = c.page.locator("main");
    await Promise.all([waitFor(c.page, "/notifications", 200), c.page.click('a[href="/inbox"]')]);
    await c.page.waitForURL("**/inbox");
    await main.locator("ul > li").first().waitFor();
    assert.equal(await main.locator("ul > li").count(), 3);
    await Promise.all([waitFor(c.page, "/notifications/preferences", 200), c.page.click('main a[href="/inbox/preferences"]')]);
    await c.page.waitForURL("**/inbox/preferences");
    await main.locator("[role=switch]").first().waitFor();
    assert.equal(await main.locator("[role=switch]").count(), 6);
    assert.equal(await main.locator('[role=switch][aria-checked="false"]').count(), 1);
    check("student UI login, inbox (3 items) and preferences (6 switches, 1 disabled)");
    // A full load of an administration route: identity is restored, then the shell denies a student.
    await Promise.all([waitFor(c.page, "/auth/sessions/me", 200), c.page.goto("/administration/settings")]);
    await main.locator("[role=alert]").waitFor();
    assert.equal(await main.locator("form").count(), 0);
    assert.ok(!seen.some(([, p]) => p.startsWith("/admin/")), "student UI must not call administration routes");
    await c.context.close();
    const d = await newPage(browser);
    await uiLogin(d.page, "admin");
    await Promise.all([waitFor(d.page, "/admin/settings", 200), d.page.goto("/administration/settings")]);
    await d.page.locator("main section nav").waitFor();
    await d.page.locator("main form").first().waitFor();
    assert.equal(await d.page.locator("main [role=alert]").count(), 0);
    await d.context.close();
    check("administrator UI renders settings forms; a student UI is denied without admin calls");
  } finally {
    page.off("response", onResponse);
  }
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const results = [];
  const check = (name) => { results.push(name); console.log("PASS:", name); };
  try {
    // 1. Browser CORS and cookie behavior, login, current user.
    const a = await newPage(browser);
    const first = await login(a.page, "student");
    assert.equal(first.status, 201);
    assert.equal(first.body.token_type, "Bearer");
    const token = first.body.access_token;
    const session = first.body.session_id;
    const cookies = (await a.context.cookies(API + "/auth/sessions")).filter((c) => c.name === "synapse-local-refresh");
    assert.equal(cookies.length, 1);
    assert.equal(cookies[0].httpOnly, true);
    assert.equal(cookies[0].path, "/auth/sessions");
    assert.ok(!(await a.page.evaluate(() => document.cookie)).includes("synapse-local-refresh"));
    check("login from the allowed origin sets an HttpOnly path-scoped refresh cookie");
    const me = await call(a.page, "GET", "/auth/sessions/me", { token });
    assert.deepEqual(
      [me.status, me.body.role, me.body.verified, me.body.suspended], [200, "student", true, false]);
    check("current user");

    // 2. Notifications: inbox, unread count, mark read, preferences.
    const inbox = await call(a.page, "GET", "/notifications?limit=20", { token });
    assert.equal(inbox.status, 200);
    assert.equal(inbox.body.items.length, 3);
    assert.deepEqual(Object.keys(inbox.body.items[0]).sort(), ["created_at", "id", "kind", "read_at", "target"]);
    assert.equal((await call(a.page, "GET", "/notifications/unread-count", { token })).body.count, 3);
    const read = await call(a.page, "PUT", `/notifications/${inbox.body.items[0].id}/read`, { token, browser: true });
    assert.equal(read.status, 200);
    assert.equal(read.body.id, inbox.body.items[0].id);
    assert.notEqual(read.body.read_at, null);
    assert.equal((await call(a.page, "GET", "/notifications/unread-count", { token })).body.count, 2);
    check("inbox, unread count and mark-read");
    const prefs = await call(a.page, "GET", "/notifications/preferences", { token });
    assert.equal(prefs.body.items.length, 6);
    assert.ok(prefs.body.items.every((p) => p.enabled === true));
    const put = await call(a.page, "PUT", "/notifications/preferences/answers", { token, browser: true, body: { enabled: false } });
    assert.equal(put.status, 200);
    const after = await call(a.page, "GET", "/notifications/preferences", { token });
    assert.equal(after.body.items.find((p) => p.category === "answers").enabled, false);
    check("notification preferences");

    // 3. Refresh and logout.
    const refreshed = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true, session });
    assert.equal(refreshed.status, 200);
    assert.equal((await call(a.page, "GET", "/auth/sessions/me", { token: refreshed.body.access_token })).status, 200);
    const missing = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true });
    assert.equal(missing.status, 409);
    assert.equal(missing.body.error.code, "browser_session_changed");
    check("refresh rotates the credential; a missing session header answers 409 browser_session_changed");
    const out = await call(a.page, "DELETE", "/auth/sessions/current", { browser: true, session: refreshed.body.session_id });
    assert.equal(out.status, 204);
    const gone = await call(a.page, "POST", "/auth/sessions/refresh", { browser: true, session: refreshed.body.session_id });
    assert.equal(gone.status, 401);
    assert.equal((await call(a.page, "GET", "/auth/sessions/me", { token: refreshed.body.access_token })).status, 401);
    check("logout revokes the session");

    // 4. Unauthorized access.
    const anon = await call(a.page, "GET", "/notifications");
    assert.deepEqual([anon.status, anon.body.error.code], [401, "not_authenticated"]);
    const s2 = await login(a.page, "student");
    const denied = await call(a.page, "GET", "/admin/settings", { token: s2.body.access_token });
    assert.deepEqual([denied.status, denied.body.error.code], [403, "forbidden"]);
    const deniedPatch = await call(a.page, "PATCH", "/admin/settings/ai_feature.ai_search", {
      token: s2.body.access_token, browser: true, body: { value: false },
    });
    assert.equal(deniedPatch.status, 403);
    const suspended = await login(a.page, "suspended");
    assert.deepEqual([suspended.status, suspended.body.error.code], [403, "account_suspended"]);
    check("unauthenticated, non-admin and suspended requests are rejected");

    // 5. Origin enforcement: real HTTP clients bypass CORS, so the server checks must hold.
    const raw = await request.newContext();
    const pre = (origin) => raw.fetch(API + "/auth/sessions", {
      method: "OPTIONS",
      headers: { Origin: origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-synapse-request,content-type" },
    });
    const okPre = await pre(UI);
    assert.equal(okPre.status(), 200);
    assert.equal(okPre.headers()["access-control-allow-origin"], UI);
    assert.equal(okPre.headers()["access-control-allow-credentials"], "true");
    for (const origin of ["http://evil.example", "http://localhost:3001", "https://localhost:3000"]) {
      const bad = await pre(origin);
      assert.equal(bad.status(), 400);
      assert.equal(bad.headers()["access-control-allow-origin"], undefined);
    }
    for (const headers of [
      { ...BROWSER, Origin: "http://evil.example" },
      { "Content-Type": "application/json", Origin: UI },
    ]) {
      const res = await raw.post(API + "/auth/sessions", { headers, data: { email: "student@example.edu", password: PASSWORD } });
      assert.equal(res.status(), 403);
    }
    check("preflight allows only the UI origin; forged origins and missing CSRF markers get 403");
    await a.context.close();

    // 6. Administrator authorization, settings, feature switch and audit.
    const b = await newPage(browser);
    const adminLogin = await login(b.page, "admin");
    assert.equal(adminLogin.status, 201);
    const t = adminLogin.body.access_token;
    const settings = await call(b.page, "GET", "/admin/settings", { token: t });
    assert.equal(settings.status, 200);
    assert.ok(settings.body.items.some((s) => s.key === "ai_feature.ai_search"));
    const patched = await call(b.page, "PATCH", "/admin/settings/ai_feature.ai_search", { token: t, browser: true, body: { value: true } });
    assert.deepEqual([patched.status, patched.body], [200, { key: "ai_feature.ai_search", value: true }]);
    const reread = await call(b.page, "GET", "/admin/settings", { token: t });
    assert.equal(reread.body.items.find((s) => s.key === "ai_feature.ai_search").value, true);
    const audit = await call(b.page, "GET", "/admin/audit-events?limit=20", { token: t });
    assert.equal(audit.status, 200);
    assert.ok(audit.body.items.some((event) => event.action === "settings.update"));
    const users = await call(b.page, "GET", "/admin/users?limit=20", { token: t });
    assert.ok(users.body.items.length >= 3);
    check("administrator settings, feature switch, audit and user list");
    await b.context.close();

    // 7. The real UI against the real runtime.
    const c = await newPage(browser);
    const seen = [];
    c.page.on("response", (r) => { if (r.url().startsWith(API)) seen.push([r.request().method(), new URL(r.url()).pathname, r.status()]); });
    await uiLogin(c.page, "student");
    let inboxRead = waitFor(c.page, "/notifications", 200);
    await c.page.goto("/inbox");
    await inboxRead;
    inboxRead = waitFor(c.page, "/notifications/preferences", 200);
    await c.page.goto("/inbox/preferences");
    await inboxRead;
    check("student UI login, identity restoration, inbox and preferences pages");
    await c.page.goto("/administration/settings");
    await c.page.waitForTimeout(1500);
    assert.ok(!seen.some(([, p, s]) => p === "/admin/settings" && s === 200), "student UI must not read admin settings");
    await c.context.close();
    const d = await newPage(browser);
    await uiLogin(d.page, "admin");
    const adminRead = waitFor(d.page, "/admin/settings", 200);
    await d.page.goto("/administration/settings");
    await adminRead;
    await d.context.close();
    check("administrator UI reads settings; a student UI does not");
    // 8. Lost responses. The real backend commits the mutation; only the response is dropped in the
    // browser. The UI must say the outcome is uncertain, never replay, and recover on Reload.
    const e = await newPage(browser);
    await uiLogin(e.page, "student");
    const em = e.page.locator("main");
    const reloadControl = em.locator("div:has(> [role=alert]) > button");
    const lose = async (pattern) => {
      const lost = { attempts: 0, committedStatus: null };
      await e.page.route(pattern, async (route) => {
        if (route.request().method() !== "PUT") return route.fallback(); // CORS preflight stays real
        lost.attempts += 1;
        lost.committedStatus = (await route.fetch()).status(); // the backend commits and answers...
        await route.abort("failed"); // ...but the browser never receives the response
      });
      return lost;
    };
    const apiJson = async (response) => (await response).json();

    // 8a. Mark-read.
    await Promise.all([waitFor(e.page, "/notifications", 200), e.page.click('a[href="/inbox"]')]);
    const unreadButtons = em.locator("ul > li button");
    await em.locator("ul > li").first().waitFor();
    const unreadBefore = await unreadButtons.count();
    assert.ok(unreadBefore >= 1, "the fixture keeps unread notifications");
    const readLost = await lose(new RegExp("^" + API.replace(/[.]/g, "\\.") + "/notifications/[0-9a-f-]+/read$"));
    await unreadButtons.first().click();
    await em.locator("[role=alert]").waitFor();
    assert.deepEqual([readLost.attempts, readLost.committedStatus], [1, 200]);
    assert.equal(await em.locator("ul > li button:not([disabled])").count(), 0, "actions stay locked until Reload");
    const [, , badge] = await Promise.all([
      waitFor(e.page, "/notifications", 200),
      reloadControl.click(),
      waitFor(e.page, "/notifications/unread-count", 200).then(apiJson),
    ]);
    await em.locator("[role=alert]").waitFor({ state: "detached" });
    await em.locator("ul > li").first().waitFor();
    assert.equal(badge.count, unreadBefore - 1);
    assert.equal(await unreadButtons.count(), unreadBefore - 1);
    assert.equal(readLost.attempts, 1, "Reload never replays the mutation");
    const [, afterReloadBadge] = await Promise.all([
      waitFor(e.page, "/notifications", 200),
      waitFor(e.page, "/notifications/unread-count", 200).then(apiJson),
      e.page.reload(),
    ]);
    await em.locator("ul > li").first().waitFor();
    assert.equal(afterReloadBadge.count, unreadBefore - 1);
    assert.equal(await unreadButtons.count(), unreadBefore - 1);
    assert.equal(readLost.attempts, 1);
    await e.page.unroute(new RegExp("^" + API.replace(/[.]/g, "\\.") + "/notifications/[0-9a-f-]+/read$"));
    check("lost mark-read response: uncertain feedback, no replay, Reload and a full reload show the committed read state");

    // 8b. Preference update.
    await Promise.all([waitFor(e.page, "/notifications/preferences", 200), e.page.click('main a[href="/inbox/preferences"]')]);
    const switches = em.locator("[role=switch]");
    await switches.first().waitFor();
    const states = () => switches.evaluateAll((nodes) => nodes.map((n) => n.getAttribute("aria-checked") === "true"));
    const before = await states();
    assert.equal(before.length, 6);
    const prefLost = await lose(new RegExp("^" + API.replace(/[.]/g, "\\.") + "/notifications/preferences/[a-z_]+$"));
    await switches.nth(1).click();
    await em.locator("[role=alert]").waitFor();
    assert.deepEqual([prefLost.attempts, prefLost.committedStatus], [1, 200]);
    assert.equal(await em.locator("[role=switch]:not([disabled])").count(), 0, "switches stay locked until Reload");
    assert.equal(await em.locator("[role=status]").count(), 0, "no saved confirmation for an unconfirmed update");
    const authoritative = (items) => items.map((item) => item.enabled);
    const [, listed] = await Promise.all([
      reloadControl.click(),
      waitFor(e.page, "/notifications/preferences", 200).then(apiJson),
    ]);
    await em.locator("[role=alert]").waitFor({ state: "detached" });
    await switches.first().waitFor();
    const expected = before.map((value, index) => (index === 1 ? !value : value));
    assert.deepEqual(authoritative(listed.items), expected);
    assert.deepEqual(await states(), expected);
    assert.equal(prefLost.attempts, 1, "Reload never replays the mutation");
    const [again] = await Promise.all([
      waitFor(e.page, "/notifications/preferences", 200).then(apiJson),
      e.page.reload(),
    ]);
    await switches.first().waitFor();
    assert.deepEqual(authoritative(again.items), expected);
    assert.deepEqual(await states(), expected);
    assert.equal(prefLost.attempts, 1);
    check("lost preference response: uncertain feedback, no replay, Reload and a full reload show the committed values");
    await e.context.close();
  } finally {
    await browser.close().catch(() => {});
  }
  console.log(`${results.length} checks passed`);
  console.log("ACCEPTANCE COMPLETE");
}

main().catch((error) => { console.error(error); process.exit(1); });
