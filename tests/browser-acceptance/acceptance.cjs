/* Test-only. Real Next.js UI, real FastAPI runtime, real PostgreSQL, isolated Chromium. */
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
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

// Reads the synthetic fixture database directly. The connection string is never printed.
function sql(query) {
  try {
    return execFileSync("psql", [process.env.DATABASE_URL, "-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", query], {
      encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 15000,
    }).trim();
  } catch {
    throw new Error("The fixture database query failed.");
  }
}

// Logs in through the real form and returns only when the whole login lifecycle has settled:
// the credential exchange (201), the identity read (200), the form's own full-document redirect to
// the role's landing page (auth-form.tsx calls window.location.replace), the identity restoration
// of that new document, and the role's rendered authenticated state. Callers can then navigate
// without interrupting a redirect that is still in flight.
// Sanitized diagnostics: API paths and statuses and static UI state only. Never bodies, headers,
// cookies, tokens or the typed credentials.
async function uiLogin(page, who) {
  const landing = who === "admin" ? "/administration" : "/search";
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
    const arrived = page.waitForURL((url) => url.pathname === landing, { waitUntil: "load", timeout: 20000 });
    await Promise.all([sessions, identity, arrived, page.click("button[type=submit]", { timeout: 10000 })]).then(([response]) => {
      assert.equal(response.status(), 201);
    });
    // Role-appropriate rendered state of the landing document, which restores the identity itself.
    if (who === "admin") await page.locator("main section nav").waitFor({ timeout: 20000 });
    else await page.locator('a[href="/inbox"]').first().waitFor({ timeout: 20000 });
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

    // 9. Moderation (WBS-2.2) against the pinned boards, posts and reports schema (#71, f461b8d).
    const uid = (n) => "00000000-0000-0000-0000-" + n.toString(16).padStart(12, "0");
    const [AUTHOR, REPORT_HIDE, REPORT_SECOND, REPORT_CLOSED, REPORT_NONE, POST_ONE] =
      [uid(0xa1), uid(0xe1), uid(0xe2), uid(0xe3), uid(0xe4), uid(0xd1)];
    const calls = [];
    const track = (page) => page.on("request", (r) => {
      if (!r.url().startsWith(API)) return;
      const url = new URL(r.url());
      calls.push({ method: r.method(), path: url.pathname, search: url.search, body: r.method() === "PATCH" ? r.postData() : null });
    });
    const moderator = await newPage(browser);
    track(moderator.page);
    await uiLogin(moderator.page, "admin");
    const mp = moderator.page;
    const mm = mp.locator("main");
    const rows = mm.locator("ul.divide-y > li");
    const english = () => mp.locator("main label select").first().selectOption("en");
    const loadQueue = async (trigger) => {
      await Promise.all([waitFor(mp, "/admin/reports", 200), trigger()]);
      await english();
    };
    const openReport = async (index, id) => {
      await Promise.all([waitFor(mp, "/admin/reports/" + id, 200), rows.nth(index).getByRole("button", { name: "Review report" }).click()]);
    };
    const choose = async (action) => {
      await mm.getByRole("button", { name: action }).click();
      return mp.getByRole("dialog");
    };
    const resolve = async (dialog, id) => {
      const [patched] = await Promise.all([
        mp.waitForResponse((r) => r.request().method() === "PATCH" && new URL(r.url()).pathname === `/admin/reports/${id}/resolution`),
        dialog.getByRole("button", { name: "Confirm change" }).click(),
      ]);
      assert.equal(patched.status(), 200);
    };
    const actionButtons = mm.getByRole("button", { name: /^(Hide post|Remove post|Warn account|Suspend account|Dismiss report)$/ });
    const patches = () => calls.filter((c) => c.method === "PATCH" && c.path.startsWith("/admin/reports/"));

    await loadQueue(() => mp.goto("/administration/moderation"));
    await rows.first().waitFor();
    assert.equal(await rows.count(), 3);
    assert.ok(calls.some((c) => c.path === "/admin/reports" && c.search === "?limit=20&status=open"));
    check("moderation queue lists the three open reports by default");

    // Filters and the closed report.
    await mm.locator("select[name=status]").selectOption("resolved");
    await Promise.all([waitFor(mp, "/admin/reports", 200), mm.getByRole("button", { name: "Apply filters" }).click()]);
    await rows.first().waitFor();
    assert.equal(await rows.count(), 1);
    assert.ok(calls.some((c) => c.search === "?limit=20&status=resolved"));
    await openReport(0, REPORT_CLOSED);
    await mm.getByText("This report is closed and read-only.").waitFor();
    assert.equal(await actionButtons.count(), 0);
    assert.equal(patches().length, 0);
    await mm.locator("select[name=status]").selectOption("open");
    await mm.locator("select[name=target]").selectOption("post");
    await Promise.all([waitFor(mp, "/admin/reports", 200), mm.getByRole("button", { name: "Apply filters" }).click()]);
    await rows.first().waitFor();
    assert.equal(await rows.count(), 2);
    assert.ok(calls.some((c) => c.search === "?limit=20&status=open&target=post"));
    await mm.locator("select[name=target]").selectOption("");
    await Promise.all([waitFor(mp, "/admin/reports", 200), mm.getByRole("button", { name: "Apply filters" }).click()]);
    await rows.nth(2).waitFor();
    assert.equal(await rows.count(), 3);
    check("moderation filters and the read-only closed report");

    // Details, cancellation and confirmed resolution of a post report.
    await openReport(0, REPORT_HIDE);
    await mm.getByText("Synthetic reason for hide. <i>plain text</i>").waitFor();
    await mm.getByText("Synthetic body of Synthetic thread one. <b>plain text</b>").waitFor();
    assert.equal(await mm.locator("b, i").count(), 0, "report content is plain text");
    const cancelled = await choose("Hide post");
    await cancelled.getByRole("button", { name: "Cancel" }).click();
    await cancelled.waitFor({ state: "hidden" });
    assert.equal(patches().length, 0);
    assert.equal(sql(`SELECT status FROM reports WHERE id='${REPORT_HIDE}'`), "open");
    check("report details render as plain text and cancellation sends nothing");
    const confirmed = await choose("Hide post");
    await resolve(confirmed, REPORT_HIDE);
    await mm.getByText("This report is closed and read-only.").waitFor();
    assert.deepEqual(patches().map((c) => [c.path, JSON.parse(c.body)]), [
      [`/admin/reports/${REPORT_HIDE}/resolution`, { action: "hide", confirmed: true }],
    ]);
    assert.equal(sql(`SELECT status FROM reports WHERE id='${REPORT_HIDE}'`), "resolved");
    assert.equal(sql(`SELECT visibility FROM posts WHERE id='${POST_ONE}'`), "hidden");
    assert.equal(sql(`SELECT count(*) FROM admin_audit_events WHERE action='moderation.hide' AND target_type='report' AND target_ref='${REPORT_HIDE}'`), "1");
    assert.equal(sql(`SELECT count(*) FROM outbox_events WHERE topic='moderation.outcome' AND subject_id='${AUTHOR}' AND payload->>'report_id'='${REPORT_HIDE}' AND payload->>'outcome'='post_hidden'`), "1");
    await loadQueue(() => mp.reload());
    await rows.nth(1).waitFor();
    assert.equal(await rows.count(), 2);
    check("confirmed hide persists the resolution, the audit entry and the notification intent");

    // A retained report without a target offers only dismissal and creates no notice.
    await openReport(1, REPORT_NONE);
    await mm.getByText(/removed with its account/).waitFor();
    assert.equal(await actionButtons.count(), 1);
    await mm.getByRole("button", { name: "Dismiss report" }).waitFor();
    await resolve(await choose("Dismiss report"), REPORT_NONE);
    await mm.getByText("This report is closed and read-only.").waitFor();
    assert.equal(sql(`SELECT status FROM reports WHERE id='${REPORT_NONE}'`), "dismissed");
    assert.equal(sql(`SELECT count(*) FROM admin_audit_events WHERE action='moderation.dismiss' AND target_ref='${REPORT_NONE}'`), "1");
    assert.equal(sql(`SELECT count(*) FROM outbox_events WHERE topic='moderation.outcome' AND payload->>'report_id'='${REPORT_NONE}'`), "0");
    assert.equal(sql(`SELECT status FROM reports WHERE id='${REPORT_SECOND}'`), "open");
    assert.equal(patches().length, 2);
    check("targetless report offers only dismissal, persists it and sends no notice");
    await moderator.context.close();

    // A student is denied without any moderation or administration request.
    const outsider = await newPage(browser);
    track(outsider.page);
    const callsBefore = calls.length;
    await uiLogin(outsider.page, "student");
    await Promise.all([
      waitFor(outsider.page, "/auth/sessions/me", 200),
      outsider.page.goto("/administration/moderation"),
    ]);
    await outsider.page.locator("main [role=alert]").waitFor();
    assert.equal(await outsider.page.locator("main ul.divide-y").count(), 0);
    assert.equal(calls.slice(callsBefore).filter((c) => c.path.startsWith("/admin/")).length, 0);
    await outsider.context.close();
    check("a student is denied moderation without any administration request");
  } finally {
    await browser.close().catch(() => {});
  }
  console.log(`${results.length} checks passed`);
  console.log("ACCEPTANCE COMPLETE");
}

main().catch((error) => { console.error(error); process.exit(1); });
