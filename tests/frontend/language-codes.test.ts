// The language dropdown and the backend accept the same ISO 639-1 codes (#256). It needs the
// whole repository: the CI test images have only the frontend or only the backend, so there
// it is skipped. It runs in a full checkout (npm test from frontend/).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { LANGUAGE_CODES } from "@/lib/languages";

const BACKEND_LIST = join(process.cwd(), "..", "backend", "app", "languages.py");

it.skipIf(!existsSync(BACKEND_LIST))("lists the same language codes as the backend", () => {
  const backend = [...readFileSync(BACKEND_LIST, "utf8").matchAll(/"([a-z]{2})"/g)].map((m) => m[1]);
  expect(new Set(LANGUAGE_CODES).size).toBe(LANGUAGE_CODES.length);
  expect([...backend].sort()).toEqual([...LANGUAGE_CODES].sort());
});
