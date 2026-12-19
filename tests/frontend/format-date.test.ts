// Display of API dates in the selected language (NFR-16).
import { describe, expect, it } from "vitest";
import { formatDate, formatDateTime } from "@/lib/format-date";

describe("formatDate", () => {
  it("shows a calendar date as the same day in Turkish and English", () => {
    expect(formatDate("2026-12-31", "tr")).toBe("31 Aralık 2026");
    expect(formatDate("2026-12-31", "en")).toBe("31 December 2026");
    expect(formatDate("2027-01-01", "tr")).toBe("1 Ocak 2027");
  });

  it("keeps text that is not a valid date", () => {
    expect(formatDate("2026-02-30", "en")).toBe("2026-02-30");
    expect(formatDate("soon", "tr")).toBe("soon");
    expect(formatDate("", "en")).toBe("");
  });

  it("shows a time stamp as a day", () => {
    expect(formatDate("2026-06-15T12:00:00Z", "en")).toBe("15 June 2026");
  });
});

describe("formatDateTime", () => {
  it("shows a time stamp as a local date with the time", () => {
    // Noon UTC is the same day in every time zone from UTC-11 to UTC+11.
    const value = "2027-02-15T12:00:00Z";
    const local = new Date(value);
    const time = `${String(local.getHours()).padStart(2, "0")}:${String(local.getMinutes()).padStart(2, "0")}`;

    expect(formatDateTime(value, "tr")).toContain("15 Şubat 2027");
    expect(formatDateTime(value, "tr")).toContain(time);
    expect(formatDateTime(value, "en")).toContain("15 February 2027");
  });

  it("keeps text that is not a valid date", () => {
    expect(formatDateTime("soon", "en")).toBe("soon");
  });
});
