import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// The deletion client is intentionally present before the owner-approved backend activation.
it("keeps the disabled deletion route behind its dedicated client and UI switch", () => {
  const route = "/auth/account-deletions";
  const files: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.tsx?$/.test(name)) files.push(path);
    }
  };
  walk(join(process.cwd(), "src"));
  const hits = files.filter((file) => readFileSync(file, "utf8").includes(route));
  expect(hits.map((file) => file.replaceAll("\\", "/").split("/src/")[1])).toEqual([
    "lib/browser-session.ts",
  ]);
  expect(readFileSync(join(process.cwd(), "src/components/account-view.tsx"), "utf8"))
    .toContain('process.env.NEXT_PUBLIC_ACCOUNT_DELETION_ENABLED === "true"');
  expect(readFileSync(join(process.cwd(), "../backend/app/main.py"), "utf8"))
    .toContain("account_deletion_enabled: bool = False");
});
