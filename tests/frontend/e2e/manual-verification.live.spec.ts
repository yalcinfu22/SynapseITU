import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";

const password = "synthetic-browser-password-42";
const approvedEmail = "approve@uc01.example.edu";
const deniedEmail = "deny@uc01.example.edu";
const mailpit = "http://127.0.0.1:8025";

function sql(query: string) {
  return execFileSync("docker", [
    "exec", "uc01-db", "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "synapseitu",
    "-d", "synapseitu", "-Atq", "-c", query,
  ], { encoding: "utf8" }).trim();
}

// Next.js may retain a hidden Suspense shell with a second copy of the page.
// Target the accessible, visible form and wait for session restoration before
// filling it, rather than selecting duplicate document-wide IDs.
async function authForm(page: Page) {
  const form = page.getByRole("main").locator("form:visible");
  await expect(form.locator("button[type=submit]")).toBeEnabled();
  return form;
}

async function register(page: Page, email: string, name: string) {
  await page.goto("/register");
  const form = await authForm(page);
  await form.locator('input[name="name"]').fill(name);
  await form.locator('input[name="email"]').fill(email);
  await form.locator('input[name="password"]').fill(password);
  await form.locator("button[type=submit]").click();
  await expect(page.getByRole("main").getByText(/Hesabınız doğrulama bekliyor/)).toBeVisible();
}

async function login(page: Page, email: string, admin = false) {
  await page.goto("/login");
  const form = await authForm(page);
  await form.locator('input[name="email"]').fill(email);
  await form.locator('input[name="password"]').fill(password);
  await form.locator("button[type=submit]").click();
  await expect(page).toHaveURL(admin ? /\/administration$/ : /localhost:3000\/$/);
}

async function account(page: Page, verified: boolean) {
  await page.goto("/account");
  const main = page.getByRole("main");
  await expect(main.getByText("Hesap türü Öğrenci.")).toBeVisible();
  const pending = main.getByRole("heading", { name: "Kurumsal doğrulama bekleniyor" });
  const destination = main.getByRole("link", { name: "Bana en uygunlar" });
  if (verified) {
    await expect(destination).toBeVisible();
    await expect(pending).toHaveCount(0);
  } else {
    await expect(pending).toBeVisible();
    await expect(destination).toHaveCount(0);
  }
}

test("real SMTP outage, administrator approval/denial, Mailpit recovery and verified access", async ({ browser }) => {
  const a = await browser.newContext({ baseURL: "http://localhost:3000" });
  const d = await browser.newContext({ baseURL: "http://localhost:3000" });
  const adminContext = await browser.newContext({ baseURL: "http://localhost:3000" });
  try {
    const approved = await a.newPage();
    const denied = await d.newPage();
    const admin = await adminContext.newPage();
    await register(approved, approvedEmail, "Synthetic approval student");
    await register(denied, deniedEmail, "Synthetic denial student");
    await login(approved, approvedEmail);
    await login(denied, deniedEmail);
    await account(approved, false);
    await account(denied, false);

    // The live worker executes real failed SMTP attempts. Only the waiting time
    // between completed attempts is advanced in this isolated database.
    await expect.poll(() => {
      sql("UPDATE outbox_events SET available_at=clock_timestamp() WHERE topic='auth.verification_requested' AND outcome IS NULL AND claim_id IS NULL AND attempt_count>0");
      return sql("SELECT count(*) FROM outbox_events WHERE topic='auth.verification_requested' AND outcome='exhausted' AND attempt_count=4 AND subject_id IS NOT NULL AND payload IS NULL");
    }, { timeout: 90_000, intervals: [1000] }).toBe("2");

    await denied.goto("/administration/verification");
    await expect(denied.getByRole("main").getByText("Yönetici erişimi gerekiyor.")).toBeVisible();
    await login(admin, "admin@uc01.example.edu", true);
    await admin.goto("/administration/verification");
    const approveRow = admin.getByRole("listitem").filter({ hasText: approvedEmail });
    const denyRow = admin.getByRole("listitem").filter({ hasText: deniedEmail });
    await expect(approveRow).toBeVisible();
    await expect(denyRow).toBeVisible();

    await approveRow.getByRole("button", { name: "Doğrulamayı onayla" }).click();
    const dialog = admin.getByRole("dialog");
    await expect(dialog.getByText(/bağımsız olarak kontrol ettiğinizi/)).toBeVisible();
    await dialog.getByRole("button", { name: "Değişikliği onayla" }).click();
    await expect(approveRow).toHaveCount(0);
    await expect(denyRow).toBeVisible();
    await denyRow.getByRole("button", { name: "Doğrulamayı reddet" }).click();
    await expect(dialog.getByText(/doğrulanmamış kalır/)).toBeVisible();
    await dialog.getByRole("button", { name: "Değişikliği onayla" }).click();
    await expect(admin.getByRole("main").getByText("Sonuç bulunamadı.")).toBeVisible();
    await admin.goto("/administration/audit");
    await expect(admin.getByRole("heading", { name: "Doğrulama onaylandı" })).toBeVisible();
    await expect(admin.getByRole("heading", { name: "Doğrulama reddedildi" })).toBeVisible();
    await account(approved, true);
    await account(denied, false);

    // Restore a real SMTP server; no email is fabricated or injected.
    execFileSync("docker", ["run", "-d", "--name", "uc01-mailpit", "-p", "127.0.0.1:1025:1025", "-p", "127.0.0.1:8025:8025", "axllent/mailpit:v1.33.1"]);
    await expect.poll(async () => {
      try { return (await fetch(mailpit + "/api/v1/messages")).ok; } catch { return false; }
    }, { timeout: 30_000 }).toBe(true);
    // Advance only the resend cooldown of the synthetic denied account.
    sql("UPDATE auth_tokens SET issued_at=clock_timestamp()-interval '2 minutes' WHERE purpose='verify' AND user_id=(SELECT id FROM users WHERE email='deny@uc01.example.edu')");
    await denied.getByRole("button", { name: "Yeni doğrulama e-postası iste" }).click();
    await expect(denied.getByRole("main").getByText("Yeni doğrulama e-postası sıraya alındı.")).toBeVisible();

    let link: string | undefined;
    await expect.poll(async () => {
      const listing = await (await fetch(mailpit + "/api/v1/messages")).json() as { messages: { ID: string; To: { Address: string }[] }[] };
      const item = (listing.messages ?? []).find(message => message.To.some(to => to.Address === deniedEmail));
      if (!item) return false;
      const message = await (await fetch(mailpit + "/api/v1/message/" + item.ID)).json() as { Text: string };
      link = message.Text.match(/http:\/\/localhost:3000\/verify\?token=[A-Za-z0-9_-]+/)?.[0];
      return Boolean(link);
    }, { timeout: 30_000 }).toBe(true);
    if (!link) throw new Error("Mailpit did not contain a verification link");
    await denied.goto(link);
    await expect(denied.getByRole("main").getByText(/E-posta adresiniz doğrulandı/)).toBeVisible();
    await account(denied, true);
    await admin.goto("/administration/verification");
    await expect(admin.getByRole("main").getByText("Sonuç bulunamadı.")).toBeVisible();
    expect(sql("SELECT count(*) FROM users WHERE email IN ('approve@uc01.example.edu','deny@uc01.example.edu') AND verified_at IS NOT NULL")).toBe("2");
    expect(sql("SELECT count(*) FROM admin_audit_events WHERE action IN ('verification.approve','verification.deny')")).toBe("2");
  } finally {
    await Promise.all([a.close(), d.close(), adminContext.close()]);
  }
});
