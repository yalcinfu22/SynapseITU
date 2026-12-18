import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// The runtime does not serve these routes yet (teammate or policy owned). No page may call them.
it("calls no route that the backend runtime leaves unmounted", () => {
  const unavailable = [
    "/auth/account-deletions", "/admin/verification-requests", "/admin/university-import", "/admin/ai-usage",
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
