// The term picker (skills and interests from the catalogue): suggestions in the user's language,
// one item added at a time as a chip, the mark of a text that is not in the list, and the one
// value field of the owner form. The backend here is a small fake of GET /catalogue/terms and
// POST /catalogue/terms/match.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TermField } from "@/components/term-picker/term-field";
import { TermPicker } from "@/components/term-picker/term-picker";
import { SUGGESTION_WAIT_MS } from "@/components/term-picker/use-catalogue";
import { LanguageProvider, useLanguage } from "@/i18n/language-provider";
import { catalogueTexts } from "@/i18n/resources/catalogue";
import { ApiRequestError } from "@/lib/api";

const t = catalogueTexts.tr;
const LABEL = "Beceriler";

const state = vi.hoisted(() => ({ request: vi.fn() }));

vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({ request: state.request }),
}));

const CATALOGUE = [
  { name: "Python", tr: "Python", aliases: ["Python 3"] },
  { name: "PyTorch", tr: "PyTorch", aliases: [] },
  { name: "Machine learning", tr: "Makine öğrenmesi", aliases: ["ML"] },
  { name: "Node.js", tr: "Node.js", aliases: ["Node"] },
];

// Spellings that only the backend knows to be the same (no separators, no Turkish letters).
const SAME_SPELLING: Record<string, string> = {
  nodejs: "Node.js",
  "makine ogrenmesi": "Machine learning",
};

async function backend(path: string, options?: { method?: string; body?: { texts: string[] } }) {
  const url = new URL(path, "http://api.test");
  if (url.pathname === "/catalogue/terms/match" && options?.method === "POST") {
    return {
      items: options.body!.texts.map((text) => ({ text, name: SAME_SPELLING[text] ?? null })),
    };
  }
  if (url.pathname !== "/catalogue/terms") throw new ApiRequestError(404, "not_found");
  const q = url.searchParams.get("q")?.toLowerCase();
  if (q === undefined) return { items: CATALOGUE };
  const items = [];
  for (const { name, tr, aliases } of CATALOGUE) {
    const matched = [name, tr, ...aliases].find((spelling) => spelling.toLowerCase().includes(q));
    if (matched) items.push({ name, tr, matched });
  }
  return { items };
}

function calls(part: string) {
  return state.request.mock.calls.filter(([path]) => String(path).includes(part));
}

function English() {
  const { setLanguage } = useLanguage();
  return <button onClick={() => setLanguage("en")}>English</button>;
}

const changes = vi.fn<(values: string[]) => void>();

function Picker({ initial = [] }: { initial?: string[] }) {
  const [values, setValues] = useState(initial);
  return (
    <TermPicker id="skills" label={LABEL} kind="skill" values={values}
      onChange={(next) => { changes(next); setValues(next); }} />
  );
}

function renderPicker(initial?: string[]) {
  return render(
    <LanguageProvider>
      <English />
      <Picker initial={initial} />
    </LanguageProvider>,
  );
}

function field() {
  return screen.getByRole("combobox") as HTMLInputElement;
}

function type(text: string) {
  fireEvent.focus(field());
  fireEvent.change(field(), { target: { value: text } });
}

function enter() {
  fireEvent.keyDown(field(), { key: "Enter" });
}

function chips(): string[] {
  const list = screen.queryByRole("list", { name: new RegExp(`: ${LABEL}$`) });
  return list ? within(list).getAllByRole("listitem").map((chip) => chip.textContent ?? "") : [];
}

beforeEach(() => {
  state.request = vi.fn(backend);
  changes.mockClear();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the list picker", () => {
  it("suggests the entries in the user's language and adds the picked one as a chip", async () => {
    renderPicker();
    expect(screen.getByText(t.empty)).toBeTruthy();

    // A match by another spelling shows that spelling beside the names.
    type("ml");
    expect(await screen.findByRole("option", { name: "Makine öğrenmesi (Machine learning, ML)" })).toBeTruthy();

    type("mak");
    const option = await screen.findByRole("option", { name: "Makine öğrenmesi (Machine learning)" });
    expect(field().getAttribute("aria-expanded")).toBe("true");
    expect(calls("q=mak")).toHaveLength(1);

    fireEvent.click(option);
    // The chip shows the Turkish name; the stored text is the English name of the entry.
    expect(chips()).toEqual(["Makine öğrenmesi"]);
    expect(changes).toHaveBeenLastCalledWith(["Machine learning"]);
    expect(field().value).toBe("");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe(t.added("Makine öğrenmesi"));

    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(chips()).toEqual(["Machine learning"]);
    // An entry that is already added is not offered again.
    type("m");
    await waitFor(() => expect(calls("q=m&")).toHaveLength(1));
    expect(screen.queryByRole("option", { name: /Machine learning/ })).toBeNull();
  });

  it("is used with the keyboard: arrows choose, Enter adds, Escape closes", async () => {
    renderPicker();
    type("py");
    const options = await screen.findAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(["Python", "PyTorch"]);
    expect(screen.getByRole("status").textContent).toBe(t.suggestions(2));
    expect(field().getAttribute("aria-activedescendant")).toBeNull();

    fireEvent.keyDown(field(), { key: "ArrowDown" });
    fireEvent.keyDown(field(), { key: "ArrowDown" });
    expect(field().getAttribute("aria-activedescendant")).toBe(options[1].id);
    expect(options[1].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(field(), { key: "ArrowDown" }); // from the last option to the first
    fireEvent.keyDown(field(), { key: "ArrowUp" }); // and back
    expect(field().getAttribute("aria-activedescendant")).toBe(options[1].id);

    enter();
    expect(changes).toHaveBeenLastCalledWith(["PyTorch"]);
    expect(field().getAttribute("aria-expanded")).toBe("false");

    type("py");
    await screen.findByRole("option", { name: "Python" });
    fireEvent.keyDown(field(), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(field().value).toBe("py");
  });

  it("turns a known spelling into the entry", async () => {
    renderPicker();
    await waitFor(() => expect(calls("kind=skill")).toHaveLength(1));
    await act(async () => {});

    // An alias in another case is known from the list: no request, no wait.
    type("ml");
    enter();
    expect(changes).toHaveBeenLastCalledWith(["Machine learning"]);
    expect(calls("/match")).toHaveLength(0);

    // A spelling that only the backend knows: added as typed, then it becomes the entry.
    type("nodejs");
    enter();
    expect(chips()).toEqual(["Makine öğrenmesi", "nodejs"]);
    // The chip shows the name first; the value changes right after it.
    await waitFor(() => expect(changes).toHaveBeenLastCalledWith(["Machine learning", "Node.js"]));
    expect(chips()).toEqual(["Makine öğrenmesi", "Node.js"]);
    expect(calls("/match")).toHaveLength(1);
  });

  it("adds a text that is not in the list, with its mark", async () => {
    renderPicker();
    type("Quantum welding");
    expect(await screen.findByText(t.noMatch)).toBeTruthy();
    // The text waits in the field: the browser does not let the form be saved without it.
    expect(field().validationMessage).toBe(t.pending);

    fireEvent.click(screen.getByRole("button", { name: t.add }));
    expect(changes).toHaveBeenLastCalledWith(["Quantum welding"]);
    expect(field().validity.valid).toBe(true);
    // No mark before the catalogue has answered.
    expect(chips()).toEqual(["Quantum welding"]);
    await waitFor(() => expect(chips()).toEqual([`Quantum welding(${t.unlisted})`]));
    expect(screen.getByText(t.unlistedNote)).toBeTruthy();
  });

  it("refuses a duplicate and removes a chip", async () => {
    renderPicker(["Python"]);
    await waitFor(() => expect(calls("kind=skill")).toHaveLength(1));
    await act(async () => {});

    type("python 3");
    enter();
    expect(screen.getByText(t.duplicate("Python"))).toBeTruthy();
    expect(changes).not.toHaveBeenCalled();
    expect(field().value).toBe("");

    fireEvent.click(screen.getByRole("button", { name: t.remove("Python") }));
    expect(changes).toHaveBeenLastCalledWith([]);
    expect(screen.getByText(t.empty)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(t.removed("Python"));
    expect(document.activeElement).toBe(field());
  });

  it("waits after the last key and asks only for the last text", async () => {
    vi.useFakeTimers();
    renderPicker();
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });

    type("p");
    await act(async () => { await vi.advanceTimersByTimeAsync(SUGGESTION_WAIT_MS - 1); });
    type("py");
    await act(async () => { await vi.advanceTimersByTimeAsync(SUGGESTION_WAIT_MS - 1); });
    expect(calls("q=")).toHaveLength(0);

    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(calls("q=")).toHaveLength(1);
    expect(calls("q=py")).toHaveLength(1);
    expect(screen.getAllByRole("option")).toHaveLength(2);
  });

  it("checks the saved texts with one request and rewrites none of them", async () => {
    renderPicker(["Machine learning", "nodejs", "Kaynak"]);
    await waitFor(() =>
      expect(chips()).toEqual(["Makine öğrenmesi", "Node.js", `Kaynak(${t.unlisted})`]),
    );
    expect(calls("/match")).toHaveLength(1);
    expect(calls("/match")[0][1].body).toEqual({ kind: "skill", texts: ["nodejs", "Kaynak"] });
    expect(changes).not.toHaveBeenCalled();
  });

  it("still adds a text as typed when the catalogue cannot be reached", async () => {
    state.request = vi.fn(async () => { throw new ApiRequestError(404, "not_found"); });
    renderPicker();
    expect(await screen.findByText(t.unavailable)).toBeTruthy();

    type("Python");
    enter();
    await act(async () => {});
    // Nothing was checked, so there is no mark and no search.
    expect(chips()).toEqual(["Python"]);
    expect(changes).toHaveBeenLastCalledWith(["Python"]);
    expect(state.request).toHaveBeenCalledTimes(1);
  });
});

describe("the one value field", () => {
  function Field() {
    const [value, setValue] = useState("");
    return (
      <TermField id="skill" label="Beceri" kind="skill" value={value} required
        onChange={(next) => { changes(next as unknown as string[]); setValue(next); }} />
    );
  }

  it("stores the English name and marks a text that is not in the list", async () => {
    render(<LanguageProvider><Field /></LanguageProvider>);

    type("mak");
    fireEvent.click(await screen.findByRole("option", { name: /Makine öğrenmesi/ }));
    expect(field().value).toBe("Makine öğrenmesi");
    expect(changes).toHaveBeenLastCalledWith("Machine learning");

    // While the owner types, the value is the typed text and there is no note.
    type("Quantum welding");
    expect(changes).toHaveBeenLastCalledWith("Quantum welding");
    expect(screen.queryByText(t.unlistedField)).toBeNull();
    fireEvent.blur(field());
    expect(await screen.findByText(t.unlistedField)).toBeTruthy();
    expect(field().getAttribute("aria-describedby")).toBe("skill-note");

    // A spelling that only the backend knows becomes the entry after the field is left.
    type("nodejs");
    fireEvent.blur(field());
    await waitFor(() => expect(changes).toHaveBeenLastCalledWith("Node.js"));
    expect(field().value).toBe("Node.js");
    expect(screen.queryByText(t.unlistedField)).toBeNull();
  });
});
