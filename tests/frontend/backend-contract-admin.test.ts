import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// The runtime does not serve these routes yet (teammate or policy owned). No page may call them.
it("calls no route that the backend runtime leaves unmounted", () => {
  const unavailable = [
    "/auth/account-deletions", "/admin/university-import", "/admin/ai-usage",
  ];
  const files: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.tsx?$/.test(name)) files.push(path);
    }
  };
  walk(join(process.cwd(), "src"));
  const hits = files.flatMap((file) =>
    unavailable.filter((route) => readFileSync(file, "utf8").includes(route)).map((route) => `${file}: ${route}`));
  expect(hits).toEqual([]);
});

it("manual verification uses the mounted admin router", () => {
  const root = join(process.cwd(), "..", "backend", "app");
  const main = readFileSync(join(root, "main.py"), "utf8");
  const admin = readFileSync(join(root, "admin", "api.py"), "utf8");
  expect(main).toContain("app.include_router(create_admin_router");
  expect(admin).toContain('prefix="/admin"');
  expect(admin).toContain('@router.get("/verification-requests")');
  expect(admin).toContain('@router.patch("/verification-requests/{request_id}"');
});
